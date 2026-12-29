"""Fast unit tests for the Phase 16 stress-testing toolkit."""
from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
BENCH = ROOT / "benchmarks"
for path in (str(ROOT), str(BENCH)):
    if path not in sys.path:
        sys.path.insert(0, path)

from stress_phase16 import common  # noqa: E402
from stress_phase16 import failure_phase16  # noqa: E402
from stress_phase16 import soak_phase16  # noqa: E402


def test_preflight_reports_resources(tmp_path):
    info = common.preflight(tmp_path, min_free_disk_mb=1)
    assert info["cpu_count"] >= 1
    assert info["disk_free_mb"] > 0
    assert info["disk_ok"] is True
    assert info["platform"]
    assert info["rss_mb"] >= 0


def test_resource_limits_raise_on_time_memory_disk_records(tmp_path):
    limits = common.ResourceLimits(
        max_records=5, max_operations=3, max_seconds=0.001, max_rss_mb=0.0001,
        min_free_disk_mb=10 ** 12, max_db_bytes=1, work_dir=str(tmp_path),
    )
    import time

    with pytest.raises(common.LimitReached) as exc:
        common.check_limits(limits, started=time.monotonic() - 1, work_dir=tmp_path)
    assert exc.value.reason == "max_seconds"
    limits2 = common.ResourceLimits(max_records=1, work_dir=str(tmp_path))
    with pytest.raises(common.LimitReached) as exc:
        common.check_limits(limits2, started=time.monotonic(), work_dir=tmp_path, records=2)
    assert exc.value.reason == "max_records"
    limits3 = common.ResourceLimits(max_operations=2, work_dir=str(tmp_path))
    with pytest.raises(common.LimitReached) as exc:
        common.check_limits(limits3, started=time.monotonic(), work_dir=tmp_path, operations=2)
    assert exc.value.reason == "max_operations"
    db = tmp_path / "tiny.sqlite"
    db.write_bytes(b"0" * 64)
    limits4 = common.ResourceLimits(max_db_bytes=10, work_dir=str(tmp_path))
    with pytest.raises(common.LimitReached) as exc:
        common.check_limits(limits4, started=time.monotonic(), work_dir=tmp_path, db_path=db)
    assert exc.value.reason == "max_db_bytes"
    limits5 = common.ResourceLimits(max_rss_mb=0.00001, work_dir=str(tmp_path))
    with pytest.raises(common.LimitReached) as exc:
        common.check_limits(limits5, started=time.monotonic(), work_dir=tmp_path)
    assert exc.value.reason == "max_rss_mb"


def test_record_generator_is_deterministic_and_diverse():
    first = list(common.iter_records(120, seed=7))
    second = list(common.iter_records(120, seed=7))
    assert [r["id"] for r in first] == [r["id"] for r in second]
    assert [r["content"] for r in first] == [r["content"] for r in second]
    lengths = [len(r["content"]) for r in first]
    assert min(lengths) < 400
    assert max(lengths) > 1500
    types = {r["memory_type"] for r in first}
    assert len(types) >= 5
    projects = {r["project_id"] for r in first}
    assert len(projects) >= 3
    # Incompressible base64 payloads and repetitive notes both appear across the set.
    blob_count = sum(1 for r in first if "payload_base64:" in r["content"])
    repetitive = sum(1 for r in first if r["content"].startswith("Repeated project note"))
    assert blob_count > 0
    assert repetitive > 0
    # Distinct content, not repeated trivial strings.
    assert len({r["content"] for r in first}) == len(first)
    assert all(r["search_text"] and r["summary"] for r in first)
    # Different seeds produce different identifiers.
    other = list(common.iter_records(5, seed=8))
    assert other[0]["id"] != first[0]["id"]


def test_resumable_state_roundtrip(tmp_path):
    state_file = tmp_path / "nested" / "soak_state.json"
    state = soak_phase16.new_state(tmp_path / "soak.sqlite", tmp_path / "out.json", tmp_path / "cancel", 60.0, 100)
    state["operations"] = 42
    state["counts"]["search"] = 7
    common.save_state(state_file, state)
    loaded = common.load_state(state_file)
    assert loaded["operations"] == 42
    assert loaded["counts"]["search"] == 7
    assert loaded["run_id"] == state["run_id"]
    assert loaded["status"] == "running"
    assert "saved_at" in loaded
    # Corrupt state file is treated as absent, not a crash.
    state_file.write_text("{not json", encoding="utf-8")
    assert common.load_state(state_file) is None


def test_merge_results_is_atomic_and_preserves_sections(tmp_path):
    out = tmp_path / "campaign.json"
    common.merge_results(out, "scale", {"largest_completed": 1000})
    common.merge_results(out, "concurrency", {"max_clients_tested": 10})
    data = json.loads(out.read_text(encoding="utf-8"))
    assert data["sections"]["scale"]["largest_completed"] == 1000
    assert data["sections"]["concurrency"]["max_clients_tested"] == 10
    assert "updated_at" in data
    assert not list(tmp_path.glob("*.tmp-*"))


def test_envelope_mutations_are_nonempty_and_change_payload():
    envelope = {
        "format": "fracktal-transfer", "version": 2, "encrypted": True,
        "project_id": "p", "created_at": 1.0,
        "kdf": {"name": "scrypt", "salt": "ab" * 16, "n": 16384, "r": 8, "p": 1},
        "nonce": "cd" * 12, "ciphertext": "QUJDREVGR0g=", "mac": "ef" * 16,
    }
    import random

    rng = random.Random(3)
    for operator in (
        "ciphertext_char", "ciphertext_truncate", "mac_char", "nonce_char", "kdf_salt",
        "kdf_iterations", "header_project", "header_created", "version", "format",
        "drop_ciphertext", "drop_mac", "empty", "truncate_dict", "type_confusion",
    ):
        mutated = failure_phase16._mutate_envelope(envelope, rng, operator)
        assert mutated != envelope, operator
        assert envelope["ciphertext"] == "QUJDREVGR0g="  # original not mutated in place


def test_latency_summary_percentiles():
    values = [1.0, 2.0, 3.0, 4.0, 100.0]
    summary = common.latency_summary(values)
    assert summary["count"] == 5
    assert summary["median_ms"] == 3.0
    assert summary["min_ms"] == 1.0
    assert summary["max_ms"] == 100.0
    assert summary["p95_ms"] >= 4.0
    assert common.latency_summary([])["count"] == 0
