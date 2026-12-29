"""Phase 17 tests: repository migration, version source, write gate, overload."""
from __future__ import annotations

import threading
import time
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]


def test_repository_migration_metadata_points_to_laritylabs():
    setup_py = (ROOT / "setup.py").read_text(encoding="utf-8")
    assert "https://github.com/LarityLabs/FRACKTAL" in setup_py
    assert "Betti-Labs/FRACKTAL" not in setup_py
    readme = (ROOT / "README.md").read_text(encoding="utf-8")
    assert "git clone https://github.com/LarityLabs/FRACKTAL.git" in readme
    assert "git clone https://github.com/Betti-Labs/FRACKTAL.git" not in readme
    # The old URL may appear only in the note that says it redirects.
    iss = (ROOT / "packaging" / "fracktal.iss").read_text(encoding="utf-8")
    assert "LarityLabs/FRACKTAL" in iss
    assert "#define MyAppVersion" not in iss  # derived from packaging/version.iss


def test_ci_workflow_has_no_hardcoded_beta_version():
    ci = (ROOT / ".github" / "workflows" / "ci.yml").read_text(encoding="utf-8")
    assert "fracktal import __version__" in ci
    assert "scripts.version_info import display_version" in ci
    assert "0.1.0b3" not in ci
    assert "0.1.0-beta.3" not in ci


def test_version_info_derives_all_forms_from_package_version():
    from fracktal import __version__
    from scripts.version_info import display_version, numeric_version, package_version

    assert package_version() == __version__
    assert display_version() == "0.1.0-beta.3"
    assert numeric_version() == "0.1.0.3"
    assert display_version("1.2.3b4") == "1.2.3-beta.4"
    assert numeric_version("1.2.3b4") == "1.2.3.4"


def test_iss_version_script_matches_package(tmp_path):
    import subprocess
    import sys

    subprocess.run([sys.executable, str(ROOT / "scripts" / "write_iss_version.py")],
                   cwd=ROOT, check=True, capture_output=True)
    text = (ROOT / "packaging" / "version.iss").read_text(encoding="utf-8")
    from fracktal import __version__

    assert __version__ in text
    assert "MyAppVersion" in text and "MyAppFileVersion" in text


def test_write_gate_serializes_threads_and_keeps_durability(tmp_path):
    from fracktal.store import FracktalStore

    db = tmp_path / "gate.sqlite"
    store = FracktalStore(db_path=db, busy_timeout=10.0)
    store.store_memory(content="initial", project_id="p", agent_id="a")
    stores = [FracktalStore(db_path=db, busy_timeout=10.0) for _ in range(8)]
    errors = []

    def worker(i: int) -> None:
        try:
            stores[i].store_memory(content=f"parallel-{i}", project_id="p", agent_id="a")
        except Exception as exc:  # pragma: no cover - failure detail
            errors.append(repr(exc))

    threads = [threading.Thread(target=worker, args=(i,)) for i in range(8)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert not errors
    stats = stores[0].write_stats()
    assert stats["acquired"] >= 9
    assert stats["rejected"] == 0
    assert stats["max_queue_depth"] >= 1
    for i in range(8):
        found = store.search_memories(f"parallel-{i}", project_id="p")
        assert found, f"missing parallel-{i}"
    store.close()
    for s in stores:
        s.close()


def test_write_gate_rejects_with_retryable_error_under_overload(tmp_path):
    from fracktal.store import FracktalStore, StoreBusyError

    db = tmp_path / "overload.sqlite"
    holder = FracktalStore(db_path=db, busy_timeout=1.0)
    holder.store_memory(content="seed", project_id="p", agent_id="a")
    other = FracktalStore(db_path=db, busy_timeout=0.15)
    started = threading.Event()
    release = threading.Event()

    # Hold the process-wide write gate for this path via a long write transaction.
    def hold() -> None:
        with holder._write() as conn:
            started.set()
            release.wait(5)
            conn.execute("UPDATE meta SET value = value WHERE key = 'write_generation'")

    t = threading.Thread(target=hold)
    t.start()
    assert started.wait(2)
    t0 = time.perf_counter()
    with pytest.raises(StoreBusyError):
        other.store_memory(content="zzxxyy rejected overload", project_id="p", agent_id="a")
    elapsed = time.perf_counter() - t0
    assert elapsed < 2.0
    release.set()
    t.join(5)
    # Nothing was acknowledged or written for the rejected call.
    assert not holder.search_memories("zzxxyy", project_id="p")
    # After load subsides, the same call succeeds.
    other.store_memory(content="after load", project_id="p", agent_id="a")
    assert holder.search_memories("after load", project_id="p")
    holder.close()
    other.close()


def test_schema_fast_path_keeps_fts_and_data(tmp_path):
    from fracktal.store import FracktalStore

    db = tmp_path / "fast.sqlite"
    first = FracktalStore(db_path=db)
    first.store_memory(content="fast path marker", project_id="p", agent_id="a")
    first.close()
    second = FracktalStore(db_path=db)
    assert second.search_memories("fast path marker", project_id="p")
    second.store_memory(content="second marker", project_id="p", agent_id="a")
    assert second.search_memories("second marker", project_id="p")
    second.close()
