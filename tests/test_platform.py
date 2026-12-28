"""Platform-neutral tests covering Windows/Linux concerns (Phase 11/12).

These tests use only cross-platform APIs (pathlib, sqlite3, subprocess) so the
same checks run on Linux locally and on windows-latest in CI.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
import time
from pathlib import Path

import pytest

from fracktal.store import FracktalStore


def test_unicode_and_space_paths(tmp_path):
    db_dir = tmp_path / "Fracktal Prüfung — проект"
    db_dir.mkdir()
    db_path = db_dir / "память store.sqlite"
    store = FracktalStore(db_path)
    content = "Unicode content: café, 日本語, emoji 🚀\r\nCRLF line"
    mid = store.store_memory(content, project_id="проект", summary="unicode ✓")
    record = store.retrieve_memory(mid)
    assert record is not None
    assert record["content"] == content
    stats = store.get_stats()
    assert stats["total_memories"] == 1
    assert store.verify_integrity()["ok"] is True


def test_wal_mode_and_clean_reopen(tmp_path):
    db_path = tmp_path / "wal.sqlite"
    store = FracktalStore(db_path)
    store.store_memory("durable", project_id="p")
    # WAL mode is reported in sqlite pragma and survives reopening.
    import sqlite3

    conn = sqlite3.connect(db_path)
    try:
        mode = conn.execute("PRAGMA journal_mode").fetchone()[0]
    finally:
        conn.close()
    assert str(mode).lower() == "wal"
    reopened = FracktalStore(db_path)
    assert reopened.get_stats()["total_memories"] == 1
    assert reopened.verify_integrity()["ok"] is True
    # Connections are opened per operation and closed; the reopened store is
    # self-contained and passes integrity checks.
    assert reopened.get_stats()["total_memories"] == 1


def test_backup_restore_roundtrip(tmp_path):
    src_path = tmp_path / "src.sqlite"
    backup_path = tmp_path / "backup.sqlite"
    restored_path = tmp_path / "restored.sqlite"
    store = FracktalStore(src_path)
    content = "checkpoint payload " * 100
    mid = store.store_memory(content, project_id="p", summary="payload")
    result = store.backup(backup_path)
    assert str(result) == str(backup_path)
    assert backup_path.is_file() and backup_path.stat().st_size > 0
    # Restore = copy the consistent SQLite backup into place and reopen it.
    import shutil
    shutil.copy2(backup_path, restored_path)
    restored = FracktalStore(restored_path)
    record = restored.retrieve_memory(mid)
    assert record is not None and record["content"] == content
    assert restored.verify_integrity()["ok"] is True


def test_concurrent_processes_writes(tmp_path):
    """Two independent Python processes write to the same DB concurrently."""
    db_path = tmp_path / "multi.sqlite"
    FracktalStore(db_path)  # initialize schema
    worker = (
        "import sys; sys.path.insert(0, %r); "
        "from fracktal.store import FracktalStore; "
        "s = FracktalStore(sys.argv[1]); "
        "[s.store_memory(f'proc {sys.argv[2]} rec {i}', project_id='mp') for i in range(15)]; "
        "print('OK')"
    ) % str(Path(__file__).resolve().parents[1])
    procs = [
        subprocess.Popen(
            [sys.executable, "-c", worker, str(db_path), str(n)],
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
        )
        for n in range(3)
    ]
    outputs = [p.communicate(timeout=60) for p in procs]
    assert all(p.returncode == 0 for p in procs), outputs
    store = FracktalStore(db_path)
    stats = store.get_stats()
    assert stats["total_memories"] == 45
    assert store.verify_integrity()["ok"] is True


def test_cli_init_is_idempotent(tmp_path):
    db_path = tmp_path / "cli init.sqlite"
    cmd = [
        sys.executable,
        "-m",
        "fracktal.cli",
        "init",
        "--project-id",
        "cli-proj",
        "--db",
        str(db_path),
    ]
    first = subprocess.run(cmd, capture_output=True, text=True, timeout=60)
    assert first.returncode == 0, first.stderr
    data = json.loads(first.stdout)
    assert data["project_id"] == "cli-proj"
    assert data["created"] is True and data["records"] == 1
    second = subprocess.run(cmd, capture_output=True, text=True, timeout=60)
    assert second.returncode == 0, second.stderr
    data2 = json.loads(second.stdout)
    assert data2["created"] is False and data2["records"] == 1
