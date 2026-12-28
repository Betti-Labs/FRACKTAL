"""Regression tests for defects found during the independent final review."""

from __future__ import annotations

import hashlib
import importlib.util
import json
import struct
from pathlib import Path

import pytest

from fracktal.context import build_fractal_context
from fracktal.fractal import (
    BROTLI,
    MAGIC,
    VERSION,
    FractalConfig,
    FractalDecodeError,
    FractalReader,
    FractalWriter,
    compress_bytes,
    compress_records,
    decompress_bytes,
)
from fracktal.store import FracktalStore


def _raw_archive(header: dict, body: bytes = b"") -> bytes:
    header_bytes = json.dumps(header, separators=(",", ":")).encode("utf-8")
    return MAGIC + struct.pack("<BBI", VERSION, 0, len(header_bytes)) + header_bytes + body


def test_reader_clamps_untrusted_header_limits():
    header = {
        "v": VERSION,
        "cfg": {},
        "nodes": [],
        "templates": [],
        "records": [],
        "blocks": [],
        "stream_bytes": 0,
        "limits": {
            "max_block_bytes": 100 * 1024 * 1024,
            "max_stream_bytes": 1024 * 1024 * 1024,
            "max_expand_bytes": 1024 * 1024 * 1024,
            "max_expand_nodes": 999_999_999,
            "max_rule_depth": 9999,
        },
    }
    reader = FractalReader(_raw_archive(header))
    defaults = FractalConfig()
    assert reader.limits["max_block_bytes"] == defaults.max_block_bytes
    assert reader.limits["max_stream_bytes"] == defaults.max_stream_bytes
    assert reader.limits["max_expand_bytes"] == defaults.max_expand_bytes
    assert reader.limits["max_expand_nodes"] == defaults.max_expand_nodes
    assert reader.limits["max_rule_depth"] == defaults.max_rule_depth


def test_reader_rejects_oversized_block_even_if_header_raises_limit():
    header = {
        "v": VERSION,
        "cfg": {},
        "nodes": [],
        "templates": [],
        "records": [],
        "blocks": [[0, 0, 9 * 1024 * 1024]],
        "stream_bytes": 9 * 1024 * 1024,
        "limits": {"max_block_bytes": 100 * 1024 * 1024},
    }
    with pytest.raises(FractalDecodeError, match="invalid block size"):
        FractalReader(_raw_archive(header))


def test_reader_rejects_non_object_and_bad_limits_headers():
    non_object = MAGIC + struct.pack("<BBI", VERSION, 0, 2) + b"[]"
    with pytest.raises(FractalDecodeError, match="JSON object"):
        FractalReader(non_object)
    bad_limits = {
        "v": VERSION,
        "cfg": {},
        "nodes": [],
        "templates": [],
        "records": [],
        "blocks": [],
        "stream_bytes": 0,
        "limits": {"max_block_bytes": "huge"},
    }
    with pytest.raises(FractalDecodeError, match="invalid limit"):
        FractalReader(_raw_archive(bad_limits))


def test_brotli_decompression_output_is_bounded():
    blob = compress_bytes(BROTLI, b"a" * 200_000, level=6)
    with pytest.raises(FractalDecodeError, match="brotli output exceeds limit"):
        decompress_bytes(BROTLI, blob, 1024)
    assert decompress_bytes(BROTLI, blob, 200_000) == b"a" * 200_000


def test_compaction_does_not_lose_concurrent_inserts(tmp_path, monkeypatch):
    db_path = tmp_path / "concurrent_compact.sqlite"
    store = FracktalStore(db_path)
    for i in range(60):
        lines = []
        for j in range(20):
            lines.append(
                f"2026-12-28T10:{(i * 7 + j) % 60:02d}:{j % 60:02d}Z worker-{j % 8} "
                f"job={i * 100 + j} status={'ok' if j % 5 else 'retry'} "
                f"checksum={hashlib.sha256(f'{i}-{j}'.encode()).hexdigest()}\n"
            )
        store.store_memory("".join(lines), project_id="p", summary=f"log {i}")

    late: dict = {}
    original_encode = FractalWriter.encode

    def encode_and_insert(self, records):
        result = original_encode(self, records)
        other = FracktalStore(db_path)
        late["id"] = other.store_memory(
            "late concurrent record that must stay inline",
            project_id="p",
            summary="late concurrent insert",
        )
        return result

    monkeypatch.setattr(FractalWriter, "encode", encode_and_insert)
    result = store.compact_project("p", level=9)
    assert result["compacted"] is True
    assert result["record_count"] == 60
    assert result["archived_inline_events"] == 60
    late_record = store.retrieve_memory(late["id"])
    assert late_record is not None
    assert late_record["content"] == "late concurrent record that must stay inline"
    integrity = store.verify_integrity()
    assert integrity["ok"] is True
    stats = store.get_stats()
    assert stats["fractal_events"] == 60
    assert stats["projects"]["p"] == 61
    # The late record stayed inline (not fractal-coded).
    with store._read() as conn:
        row = conn.execute("SELECT codec FROM events WHERE id = ?", (late["id"],)).fetchone()
    assert row["codec"] != "fractal"


def test_context_dependency_references_are_expandable_evidence(tmp_path):
    store = FracktalStore(tmp_path / "ctx.sqlite")
    old = store.record_decision(
        "p",
        "Use JSON file store",
        rationale="Simplest to start with",
        status="accepted",
    )
    new = store.record_decision(
        "p",
        "Use SQLite WAL store",
        rationale="Crash-safe and concurrent",
        status="accepted",
        supersedes=old,
    )
    old_event = store.get_decision(old)["event_id"]
    new_event = store.get_decision(new)["event_id"]
    ctx = build_fractal_context(store, "p", query="sqlite concurrent refactor", token_budget=800)
    # Active decision is present; old decision event is not mixed into the
    # generic evidence pool without a superseded marker.
    item_ids = [i["id"] for i in ctx["items"]]
    assert new_event in item_ids
    assert old_event not in item_ids
    dep_refs = [r for r in ctx["references"] if r["role"] == "dependency"]
    assert any(r["id"] == old_event for r in dep_refs), ctx["references"]
    expanded = store.expand_evidence([old_event])
    assert expanded["items"], expanded
    assert "JSON file store" in expanded["items"][0]["content"]
    assert "Simplest to start with" in expanded["items"][0]["content"]


def _load_agent_eval_module():
    path = Path(__file__).resolve().parents[1] / "benchmarks" / "agent_eval" / "run_agent_eval.py"
    spec = importlib.util.spec_from_file_location("run_agent_eval_test", path)
    module = importlib.util.module_from_spec(spec)
    assert spec and spec.loader
    spec.loader.exec_module(module)
    return module


class _StubProvider:
    """Deterministic stub used only to test harness plumbing (not an LLM)."""

    def __init__(self):
        self.calls = 0

    def chat(self, messages):
        self.calls += 1
        if self.calls == 1:
            text = json.dumps(
                {
                    "action": "write_file",
                    "path": "calc.py",
                    "content": "def add(a, b):\n    return a + b\n",
                }
            )
        else:
            text = json.dumps({"action": "done", "summary": "fixed"})
        return text, 10, 5


def test_agent_eval_parses_acceptance_tests_and_counts_tools(tmp_path):
    mod = _load_agent_eval_module()
    task = {
        "id": "stub_task",
        "split": "calibration",
        "category": "bug_fix",
        "title": "Fix add",
        "prompt": "Fix add in calc.py",
        "files": {"calc.py": "def add(a, b):\n    return a - b\n"},
        "acceptance_tests": {
            "tests/test_acceptance.py": (
                "import calc\n\ndef test_add():\n    assert calc.add(2, 3) == 5\n"
            )
        },
        "memory": {"events": [], "decisions": [], "checkpoints": []},
    }
    result = mod.run_agent_condition(
        "B", task, _StubProvider(), 500, 5, tmp_path, 0.0, 0.0
    )
    assert result["completion"] is True
    assert result["acceptance_failed"] == []
    assert any(name.endswith("test_add") for name in result["acceptance_passed"])
    assert result["tool_calls"] == 1
    assert result["model_turns"] == 2
    assert result["interrupted"] is False
