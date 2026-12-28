"""Tests for the fractal codec, safety limits and store compaction."""

import hashlib
import json
import os
import struct
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from fracktal.fractal import (
    MAGIC,
    VERSION,
    FractalConfig,
    FractalDecodeError,
    FractalReader,
    FractalWriter,
    cdc_chunks,
    compress_records,
    extract_template,
)
from fracktal.store import FracktalStore


def make_records():
    records = {
        "empty": b"",
        "unicode": ("héllo 世界 🌍\n" * 20).encode("utf-8"),
        "random": bytes((i * 37 + 11) % 256 for i in range(4000)),
        "code-a": ("def handler(req):\n    return req.value * 3\n" * 60).encode(),
        "code-b": ("def handler(req):\n    return req.value * 3\n" * 60 + "# tail\n").encode(),
    }
    for i in range(15):
        records[f"log-{i}"] = (
            f"2026-12-28T10:00:{i:02d}Z [INFO] worker-{i} job {i * 3} "
            f"hash={hashlib.sha256(str(i).encode()).hexdigest()} status=ok\n" * 10
        ).encode()
    return records


def test_roundtrip_mixed_records():
    records = make_records()
    archive, stats = compress_records(records)
    reader = FractalReader(archive)
    assert reader.record_ids() == sorted(records)
    for rid, data in records.items():
        assert reader.decode_record(rid) == data
        assert hashlib.sha256(reader.decode_record(rid)).hexdigest() == hashlib.sha256(data).hexdigest()
    assert stats["records"] == len(records)
    assert stats["archive_bytes"] < stats["raw_bytes"]


def test_deterministic_archive():
    records = make_records()
    a, _ = compress_records(records)
    b, _ = compress_records(records)
    assert a == b


def test_repair_builds_recursive_rules():
    records = {}
    for i in range(12):
        body = "".join(
            f"line {j // 7} block {j % 7} payload token alpha beta gamma {j}\n"
            for j in range(600)
        )
        records[f"doc-{i}"] = f"session {i}\n{body}".encode()
    archive, stats = compress_records(records)
    reader = FractalReader(archive)
    for rid, data in records.items():
        assert reader.decode_record(rid) == data
    assert stats["rules"] > 0
    assert stats["max_rule_depth"] >= 2
    assert stats["rules_referencing_rules"] > 0
    raw = sum(len(v) for v in records.values())
    assert stats["archive_bytes"] < raw / 10


def test_templates_extract_and_reuse():
    masked, values = extract_template(b"job 42 took 3.5s at 2026-12-28T10:00:00Z\n")
    assert values == [b"42", b"3.5", b"2026-12-28T10:00:00Z"]
    assert masked.count(b"\x00") == 3
    records = make_records()
    archive, stats = compress_records(records)
    assert stats["templates"] >= 1
    assert stats["template_instances"] >= 10


def test_adaptive_keeps_incompressible_records_small():
    records = {"rand": os.urandom(0) + bytes(range(256)) * 16}
    archive, stats = compress_records(records, FractalConfig(adaptive=True))
    reader = FractalReader(archive)
    assert reader.decode_record("rand") == records["rand"]
    # Header and chunk metadata are small relative to 4 KB of random data.
    assert len(archive) < stats["raw_bytes"] + 1024


def test_cdc_chunking_is_deterministic_and_bounded():
    data = ("alpha beta gamma " * 3000).encode()
    a = cdc_chunks(data, avg=256, min_size=64, max_size=1024)
    b = cdc_chunks(data, avg=256, min_size=64, max_size=1024)
    assert a == b
    assert b"".join(a) == data
    assert all(64 <= len(c) <= 1024 for c in a)


def _raw_archive(header, body=b""):
    header_bytes = json.dumps(header, separators=(",", ":")).encode()
    return MAGIC + struct.pack("<BBI", VERSION, 0, len(header_bytes)) + header_bytes + body


def test_rejects_cyclic_or_forward_rule_reference():
    # Node 0 references node 1 (a forward reference), which could form a cycle.
    header = {
        "v": VERSION,
        "cfg": {},
        "nodes": [["r", 1, 0], ["c", 0, 0, 0, ""]],
        "templates": [],
        "records": [],
        "limits": {"max_rule_depth": 32, "max_expand_bytes": 1000, "max_expand_nodes": 100},
    }
    with pytest.raises(FractalDecodeError, match="cyclic|forward"):
        FractalReader(_raw_archive(header))


def test_rejects_out_of_range_reference():
    records = {"a": b"hello world " * 50}
    archive, _ = compress_records(records)
    reader = FractalReader(archive)
    reader.records["a"] = ["g", [999999], 600, hashlib.sha256(records["a"]).hexdigest()]
    with pytest.raises(FractalDecodeError, match="out of range"):
        reader.decode_record("a")


def test_rejects_excessive_depth():
    # Rule 1 -> chunk 0 twice; header limit says max depth 0.
    chunk = b"abc"
    header = {
        "v": VERSION,
        "cfg": {},
        "nodes": [
            ["c", 3, 0],
            ["r", 0, 0],
        ],
        "templates": [],
        "records": [],
        "blocks": [[0, 3, 3]],
        "stream_bytes": 3,
        "limits": {"max_rule_depth": 0, "max_expand_bytes": 1000, "max_expand_nodes": 100},
    }
    with pytest.raises(FractalDecodeError, match="depth"):
        FractalReader(_raw_archive(header, chunk))


def test_rejects_expansion_bomb_and_truncation():
    records = {"big": b"A" * 5000}
    archive, _ = compress_records(records, FractalConfig(max_expand_bytes=100))
    reader = FractalReader(archive)
    with pytest.raises(FractalDecodeError, match="expansion limit"):
        reader.decode_record("big")
    # Truncated archive body must fail.
    with pytest.raises(FractalDecodeError):
        FractalReader(archive[:-3])
    # Corrupted chunk bytes must fail the digest or decompression check.
    archive2, _ = compress_records({"a": b"repeat me " * 500})
    bad = bytearray(archive2)
    bad[-5] ^= 0xFF
    try:
        FractalReader(bytes(bad)).decode_record("a")
    except FractalDecodeError:
        pass
    else:
        # The flipped byte may land in padding-free compressed data; if decode
        # still succeeds, SHA-256 verification must have caught nothing only
        # when the original bytes were unchanged, which is not possible here.
        raise AssertionError("corruption was not detected")


def test_corrupted_digest_is_detected():
    records = {"a": b"integrity check " * 100}
    archive, _ = compress_records(records)
    reader = FractalReader(archive)
    # Change expected digest in the record entry -> decode must fail verification.
    reader.records["a"] = list(reader.records["a"])
    digest_index = 2 if reader.records["a"][0] == "i" else 3
    reader.records["a"][digest_index] = "0" * 64
    with pytest.raises(FractalDecodeError, match="SHA-256"):
        reader.decode_record("a")


def test_store_compaction_roundtrip_and_safety(tmp_path):
    db = tmp_path / "fractal.db"
    store = FracktalStore(db_path=db, enable_embeddings=False)
    originals = {}
    system_prompt = "You are a careful coding agent. Follow the project rules.\n" * 20
    for i in range(30):
        content = system_prompt + "".join(
            f"2026-12-28T10:00:{i % 60:02d}Z worker-{i} job={i * 5} checksum="
            f"{hashlib.sha256(str(i).encode()).hexdigest()} status=ok\n"
            for _ in range(40)
        )
        originals[store.store_memory(content, project_id="p1", summary=f"log {i}")] = content
    private_content = "agent-a private note " * 500
    private = store.store_memory(
        private_content, project_id="p1", agent_id="agent-a", visibility="private"
    )
    originals[private] = private_content
    other_content = "other project data " * 500
    other_project = store.store_memory(other_content, project_id="p2")
    before = store.get_stats()

    result = store.compact_project("p1")
    assert result["compacted"] is True
    after = store.get_stats()
    assert after["fractal_events"] >= 30
    assert after["stored_bytes"] < before["stored_bytes"]
    assert after["archive_bytes"] > 0

    # Every record still reconstructs exactly.
    for mid, content in originals.items():
        fetched = store.retrieve_memory(mid, agent_id="agent-a" if mid == private else None)
        assert fetched is not None and fetched["content"] == content
    # Agent isolation still works after compaction.
    assert store.retrieve_memory(private, agent_id="agent-b") is None
    assert store.retrieve_memory(private, agent_id="agent-a") is not None
    # Other project is untouched and still readable.
    assert store.retrieve_memory(other_project)["content"] == other_content
    assert store.verify_integrity()["ok"] is True

    # New inline records after compaction read fine, and a second compaction
    # merges them into the archive.
    new_content = "fresh inline memory " * 600
    new_id = store.store_memory(new_content, project_id="p1")
    assert store.retrieve_memory(new_id)["content"] == new_content
    second = store.compact_project("p1")
    assert second["compacted"] is True
    assert store.retrieve_memory(new_id)["content"] == new_content
    for mid, content in originals.items():
        fetched = store.retrieve_memory(mid, agent_id="agent-a" if mid == private else None)
        assert fetched is not None and fetched["content"] == content
    assert store.verify_integrity()["ok"] is True

    # Backup after compaction restores readable content.
    backup_path = store.backup(tmp_path / "backup.db")
    restored = FracktalStore(db_path=backup_path, enable_embeddings=False)
    assert restored.retrieve_memory(new_id)["content"] == new_content
    assert restored.verify_integrity()["ok"] is True

    # Search still works on compacted records.
    assert store.search_memories("careful coding agent", project_id="p1")


def test_store_compaction_handles_incompressible_project(tmp_path):
    store = FracktalStore(db_path=tmp_path / "rand.db", enable_embeddings=False)
    content = os.urandom(4096).hex()
    mid = store.store_memory(content, project_id="rand")
    result = store.compact_project("rand")
    assert "compacted" in result
    assert store.retrieve_memory(mid)["content"] == content
    assert store.verify_integrity()["ok"] is True


def _fractal_friendly_project(tmp_path):
    store = FracktalStore(db_path=tmp_path / "tamper.db", enable_embeddings=False)
    ids = []
    system_prompt = "You are a careful coding agent. Always read the checkpoint first.\n" * 20
    for i in range(40):
        body = system_prompt + "".join(
            f"2026-12-28T10:{i % 60:02d}:{(i * 7) % 60:02d}Z [INFO] worker-{i} "
            f"processed job {i * 13} with status ok and checksum {hashlib.sha256(str(i).encode()).hexdigest()}\n"
            for _ in range(60)
        )
        ids.append(store.store_memory(body, project_id="p", summary=f"session {i}"))
    return store, ids


def test_store_compacted_archive_tamper_is_detected(tmp_path):
    import sqlite3

    store, ids = _fractal_friendly_project(tmp_path)
    result = store.compact_project("p")
    assert result["compacted"] is True
    assert store.compact_project("p")["compacted"] is True
    db = tmp_path / "tamper.db"
    conn = sqlite3.connect(str(db))
    conn.execute("UPDATE fractal_archives SET archive_sha256 = ? WHERE project_id = 'p'", ("0" * 64,))
    conn.commit()
    conn.close()
    store._archive_cache = {}
    with pytest.raises(Exception) as excinfo:
        store.retrieve_memory(ids[0])
    assert "SHA-256" in str(excinfo.value) or "integrity" in str(excinfo.value).lower()
