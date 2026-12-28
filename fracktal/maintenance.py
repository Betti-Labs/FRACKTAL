"""Worker entry point for background maintenance jobs.

Run indirectly by :func:`fracktal.background.start_compaction_job`:

    python -m fracktal.maintenance --job <job_id> --db <path>
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import traceback
from pathlib import Path

from .background import get_job
from .store import FracktalStore


def _update(store, job_id: str, **fields) -> None:
    sets = ", ".join(f"{key} = ?" for key in fields)
    with store._write() as conn:
        conn.execute(
            f"UPDATE maintenance_jobs SET {sets}, updated_at = ? WHERE id = ?",
            (*fields.values(), __import__("time").time(), job_id),
        )


def run_job(db_path: str, job_id: str) -> int:
    store = FracktalStore(db_path=db_path, enable_embeddings=False)
    job = get_job(store, job_id)
    if job is None:
        print(json.dumps({"error": f"Job not found: {job_id}"}))
        return 1
    if job["status"] != "queued":
        return 0
    my_pid = os.getpid()
    with store._write() as conn:
        cursor = conn.execute(
            "UPDATE maintenance_jobs SET status = 'running', progress = 0.05, message = ?, pid = ?, updated_at = ? "
            "WHERE id = ? AND status = 'queued'",
            ("starting", my_pid, __import__("time").time(), job_id),
        )
        if cursor.rowcount == 0:
            return 0
    try:
        _update(store, job_id, progress=0.15, message="encoding project records (reads snapshot; writes stay usable)")
        options = job["options"] or {}
        result = store.compact_project(job["project_id"], **options)
        _update(
            store,
            job_id,
            status="completed",
            progress=1.0,
            message="compaction finished" if result.get("compacted") else f"skipped: {result.get('reason', 'no change')}",
            result=json.dumps(result, default=str),
        )
        return 0
    except BaseException as exc:  # includes KeyboardInterrupt when terminated
        current = get_job(store, job_id)
        if current and current["status"] == "cancel_requested":
            _update(store, job_id, status="cancelled", message="cancelled")
        else:
            _update(
                store,
                job_id,
                status="failed",
                message="compaction failed; stored data is unchanged",
                error=f"{type(exc).__name__}: {exc}",
                result=json.dumps({"traceback": traceback.format_exc(limit=5)}),
            )
        return 1


def main() -> None:
    parser = argparse.ArgumentParser(description="Fracktal background maintenance worker")
    parser.add_argument("--job", required=True)
    parser.add_argument("--db", default=None)
    args = parser.parse_args()
    from .config import resolve_db_path

    db_path = str(resolve_db_path(explicit=args.db))
    sys.exit(run_job(db_path, args.job))


if __name__ == "__main__":
    main()
