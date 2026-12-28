"""Phase 14 reliability stress tests.

Repeated, randomized-schedule checks for the paths that were flaky in CI:
concurrent writes + compaction + backup, session start/end + hooks, backup
pruning and permission checks. Every iteration must keep all records and pass
the integrity check.
"""

from __future__ import annotations

import random
import sqlite3
import sys
import threading
import time
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from fracktal import maintenance
from fracktal.config import check_permission, load_config, prune_backups, save_config
from fracktal.session import hook_session_end, start_session
from fracktal.store import FracktalStore


@pytest.fixture()
def isolated_home(tmp_path, monkeypatch):
    home = tmp_path / "home"
    home.mkdir()
    monkeypatch.setenv("FRACKTAL_HOME", str(home))
    monkeypatch.delenv("FRACKTAL_DB", raising=False)
    monkeypatch.delenv("FRACKTAL_STORAGE_DIR", raising=False)
    return home


def test_repeated_randomized_writers_compaction_and_backup(tmp_path):
    """Writers, compactions and backups interleave with randomized scheduling."""
    rng = random.Random(1401)
    for round_index in range(3):
        db = tmp_path / f"stress-{round_index}.sqlite"
        store = FracktalStore(db_path=db, enable_embeddings=False)
        for i in range(12):
            store.store_memory(
                f"Seed {i}: local SQLite storage must keep checksums verified. " * 3,
                project_id="p",
                summary=f"seed {i}",
            )
        errors: list[BaseException] = []
        written: list[str] = []
        written_lock = threading.Lock()
        start = threading.Barrier(4, timeout=15)

        def writer(name: str) -> None:
            try:
                start.wait()
                for i in range(25):
                    time.sleep(rng.random() * 0.003)
                    worker = FracktalStore(db_path=db, enable_embeddings=False)
                    memory_id = worker.store_memory(
                        f"writer {name} record {i}: persistent memory payload {round_index}-{i}",
                        project_id="p",
                        summary=f"writer {name} {i}",
                    )
                    with written_lock:
                        written.append(memory_id)
            except BaseException as exc:  # pragma: no cover - failure path
                errors.append(exc)

        def compactor() -> None:
            try:
                start.wait()
                for _ in range(3):
                    time.sleep(rng.random() * 0.01)
                    worker = FracktalStore(db_path=db, enable_embeddings=False)
                    worker.compact_project("p", level=2)
            except BaseException as exc:  # pragma: no cover - failure path
                errors.append(exc)

        def backupper() -> None:
            try:
                start.wait()
                for i in range(3):
                    time.sleep(rng.random() * 0.01)
                    target = tmp_path / f"backup-{round_index}-{i}.sqlite"
                    worker = FracktalStore(db_path=db, enable_embeddings=False)
                    worker.backup(target)
                    check = sqlite3.connect(target)
                    try:
                        assert check.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
                    finally:
                        check.close()
            except BaseException as exc:  # pragma: no cover - failure path
                errors.append(exc)

        threads = [
            threading.Thread(target=writer, args=("a",)),
            threading.Thread(target=writer, args=("b",)),
            threading.Thread(target=compactor),
            threading.Thread(target=backupper),
        ]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join(timeout=60)
            assert not thread.is_alive(), "worker thread did not finish"
        assert not errors, errors

        check = FracktalStore(db_path=db, enable_embeddings=False)
        assert len(written) == 50
        for memory_id in written:
            record = check.retrieve_memory(memory_id)
            assert record is not None
            assert "persistent memory payload" in record["content"]
        assert check.verify_integrity()["ok"] is True


def test_repeated_session_lifecycle_is_idempotent_and_fast(tmp_path):
    """Repeated session start/end + hook dedupe keeps exactly one saved checkpoint per session."""
    db = tmp_path / "sessions.sqlite"
    store = FracktalStore(db_path=db, enable_embeddings=False)
    for i in range(20):
        store.store_memory(
            f"Constraint {i}: never delete project knowledge automatically.",
            project_id="p",
            memory_type="constraint",
            summary=f"constraint {i}",
        )
    for i in range(12):
        started = time.perf_counter()
        pack = start_session(
            store, project_id="p", agent_id="claude_code",
            session_id=f"s-{i}", query="project knowledge constraint", token_budget=1200,
        )
        elapsed_ms = (time.perf_counter() - started) * 1000.0
        assert pack["used_tokens"] <= 1200 + 120
        assert "<memory>" in pack["text"]
        assert elapsed_ms < 2000.0
        saved = store.session_end(
            "p", summary=f"Session {i} summary", session_id=f"s-{i}",
            agent_id="claude_code", next_action="continue",
        )
        assert saved["saved"] is True
        hooked = hook_session_end(store, "p", session_id=f"s-{i}", agent_id="claude_code")
        assert hooked["saved"] is False
        assert hooked["checkpoint_id"] == saved["checkpoint_id"]
    assert store.verify_integrity()["ok"] is True


def test_repeated_permission_checks_and_pruning(tmp_path, isolated_home):
    cfg = load_config()
    cfg["agent_permissions"] = {
        "allowed_projects": ["p"],
        "read_only": False,
        "allow_delete": False,
    }
    save_config(cfg)
    loaded = load_config()
    for _ in range(25):
        assert check_permission(loaded, None, "read")[0] is False
        assert check_permission(loaded, "p", "read")[0] is True
        assert check_permission(loaded, "other", "read")[0] is False
        assert check_permission(loaded, "p", "delete")[0] is False
    backup_dir = tmp_path / "backups"
    backup_dir.mkdir()
    for i in range(8):
        item = backup_dir / f"auto-{i}.sqlite"
        item.write_text("x", encoding="utf-8")
        import os

        os.utime(item, (2000 + i, 2000 + i))
    keep = backup_dir / "user-notes.sqlite"
    keep.write_text("mine", encoding="utf-8")
    removed = prune_backups(backup_dir, keep=2)
    assert len(removed) == 6
    assert keep.exists()
    assert len(list(backup_dir.glob("auto-*.sqlite"))) == 2


def test_cancelled_job_status_is_not_overwritten_by_worker(tmp_path):
    """A worker finishing after cancel must not overwrite the cancelled status."""
    db = tmp_path / "job.sqlite"
    store = FracktalStore(db_path=db, enable_embeddings=False)
    store.store_memory("data " * 200, project_id="p")
    with store._write() as conn:
        conn.execute(
            "INSERT INTO maintenance_jobs(id, kind, project_id, status, progress, message, options, pid, created_at, updated_at) "
            "VALUES ('cancel-race', 'compact', 'p', 'running', 0.2, 'encoding', '{}', 999999, ?, ?)",
            (time.time(), time.time()),
        )
    cancelled = store.cancel_job("cancel-race")
    assert cancelled["cancelled"] is True
    # Late worker updates are ignored once the job is cancelled.
    maintenance._update(
        store, "cancel-race", guard="expected", expected=("running",),
        status="completed", progress=1.0, message="should not apply",
    )
    maintenance._update(
        store, "cancel-race", guard="not_cancelled",
        status="failed", message="should not apply",
    )
    assert store.get_job("cancel-race")["status"] == "cancelled"
    # An active job for the project is returned instead of starting a second worker.
    store.store_memory("other project data " * 100, project_id="q")
    with store._write() as conn:
        conn.execute(
            "INSERT INTO maintenance_jobs(id, kind, project_id, status, progress, message, options, created_at, updated_at) "
            "VALUES ('already-active', 'compact', 'q', 'queued', 0.0, 'queued', '{}', ?, ?)",
            (time.time(), time.time()),
        )
    duplicate = store.start_compaction("q", level=1)
    assert duplicate["id"] == "already-active"
    assert duplicate.get("already_active") is True
    first = store.start_compaction("p", level=1)
    deadline = time.time() + 60
    while time.time() < deadline:
        job = store.get_job(first["id"])
        if job["status"] in {"completed", "failed", "cancelled", "interrupted"}:
            break
        time.sleep(0.1)
    assert store.get_job(first["id"])["status"] == "completed"
    assert store.verify_integrity()["ok"] is True
