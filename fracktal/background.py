"""Background maintenance jobs (compaction) in a separate process.

Normal writes are never blocked: compaction runs in its own worker process,
encodes from a snapshot and applies the archive in one short transaction.
Jobs report progress in SQLite, can be cancelled, and interrupted jobs are
marked and cleaned up on the next maintenance call.
"""

from __future__ import annotations

import json
import os
import signal
import subprocess
import sys
import time
import uuid
from pathlib import Path
from typing import Any, Dict, List, Optional


def _connect(store):
    return store._connect()


def _pid_alive(pid: Optional[int]) -> bool:
    if not pid:
        return False
    try:
        if os.name == "nt":
            import ctypes

            PROCESS_QUERY_LIMITED_INFORMATION = 0x1000
            handle = ctypes.windll.kernel32.OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION, False, int(pid))
            if not handle:
                return False
            code = ctypes.c_ulong()
            alive = bool(ctypes.windll.kernel32.GetExitCodeProcess(handle, ctypes.byref(code))) and code.value == 259
            ctypes.windll.kernel32.CloseHandle(handle)
            return alive
        os.kill(int(pid), 0)
        return True
    except Exception:
        return False


def _terminate(pid: int) -> bool:
    try:
        if os.name == "nt":
            os.kill(int(pid), signal.SIGTERM)
        else:
            os.kill(int(pid), signal.SIGTERM)
        return True
    except Exception:
        return False


def _job_row(row) -> Dict[str, Any]:
    return {
        "id": row["id"],
        "kind": row["kind"],
        "project_id": row["project_id"],
        "status": row["status"],
        "progress": row["progress"],
        "message": row["message"],
        "options": json.loads(row["options"] or "{}"),
        "result": json.loads(row["result"]) if row["result"] else None,
        "error": row["error"],
        "pid": row["pid"],
        "created_at": row["created_at"],
        "updated_at": row["updated_at"],
    }


def get_job(store, job_id: str) -> Optional[Dict[str, Any]]:
    with store._read() as conn:
        row = conn.execute("SELECT * FROM maintenance_jobs WHERE id = ?", (job_id,)).fetchone()
    return _job_row(row) if row else None


def list_jobs(store, limit: int = 30) -> List[Dict[str, Any]]:
    with store._read() as conn:
        rows = conn.execute(
            "SELECT * FROM maintenance_jobs ORDER BY created_at DESC LIMIT ?", (limit,)
        ).fetchall()
    return [_job_row(row) for row in rows]


def recover_jobs(store) -> Dict[str, Any]:
    """Mark jobs whose worker died as interrupted, and refresh running jobs."""
    recovered: List[str] = []
    running: List[str] = []
    now = time.time()
    with store._read() as conn:
        rows = conn.execute(
            "SELECT id, status, pid FROM maintenance_jobs WHERE status IN ('queued', 'running', 'cancel_requested')"
        ).fetchall()
    for row in rows:
        if row["status"] == "running" and not _pid_alive(row["pid"]):
            with store._write() as conn:
                conn.execute(
                    "UPDATE maintenance_jobs SET status = 'interrupted', message = ?, error = ?, updated_at = ? "
                    "WHERE id = ? AND status = 'running'",
                    (
                        "Worker process exited before finishing. Stored data is unchanged; start compaction again to retry.",
                        "worker process not running",
                        now,
                        row["id"],
                    ),
                )
            recovered.append(row["id"])
        elif row["status"] == "running":
            running.append(row["id"])
    return {"recovered": recovered, "running": running}


def start_compaction_job(store, project_id: str, **options: Any) -> Dict[str, Any]:
    if not project_id:
        raise ValueError("project_id is required")
    recover_jobs(store)
    job_id = str(uuid.uuid4())
    now = time.time()
    allowed = {"use_repair", "use_templates", "adaptive", "level"}
    clean_options = {k: v for k, v in options.items() if k in allowed and v is not None}
    with store._write() as conn:
        # Serialize job creation for one project: two overlapping hooks or
        # requests must not start two workers for the same snapshot.
        active = conn.execute(
            "SELECT id FROM maintenance_jobs WHERE project_id = ? AND kind = 'compact' "
            "AND status IN ('queued', 'running', 'cancel_requested') "
            "ORDER BY created_at DESC LIMIT 1",
            (project_id,),
        ).fetchone()
        if active is not None:
            existing_id = active["id"]
        else:
            existing_id = None
            conn.execute(
                "INSERT INTO maintenance_jobs (id, kind, project_id, status, progress, message, options, created_at, updated_at) "
                "VALUES (?, 'compact', ?, 'queued', 0.0, 'queued', ?, ?, ?)",
                (job_id, project_id, json.dumps(clean_options), now, now),
            )
    if existing_id is not None:
        job = get_job(store, existing_id)
        if job is not None:
            return {**job, "already_active": True}
    env = dict(os.environ)
    package_root = str(Path(__file__).resolve().parents[1])
    env["PYTHONPATH"] = package_root + (os.pathsep + env["PYTHONPATH"] if env.get("PYTHONPATH") else "")
    command = [
        sys.executable,
        "-m",
        "fracktal.maintenance",
        "--job",
        job_id,
        "--db",
        str(store.db_path),
    ]
    kwargs: Dict[str, Any] = {
        "stdin": subprocess.DEVNULL,
        "stdout": subprocess.DEVNULL,
        "stderr": subprocess.DEVNULL,
        "env": env,
        "close_fds": True,
    }
    if os.name == "nt":
        flags = getattr(subprocess, "DETACHED_PROCESS", 0) | getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)
        kwargs["creationflags"] = flags
    else:
        kwargs["start_new_session"] = True
    try:
        proc = subprocess.Popen(command, **kwargs)
    except Exception as exc:
        with store._write() as conn:
            conn.execute(
                "UPDATE maintenance_jobs SET status = 'failed', error = ?, message = ?, updated_at = ? WHERE id = ?",
                (f"could not start worker: {exc}", "worker start failed", time.time(), job_id),
            )
        return get_job(store, job_id) or {"id": job_id, "status": "failed", "error": str(exc)}
    with store._write() as conn:
        conn.execute(
            "UPDATE maintenance_jobs SET pid = ?, updated_at = ? WHERE id = ?",
            (proc.pid, time.time(), job_id),
        )
    return get_job(store, job_id) or {"id": job_id, "status": "queued", "pid": proc.pid}


def maybe_auto_compact(store, project_id: str, config: Optional[Dict[str, Any]] = None,
                       min_records: int = 100, cooldown_seconds: int = 6 * 3600) -> Dict[str, Any]:
    """Start one background compaction when compression.auto_compact is enabled.

    Called from session hooks. Never blocks the agent: the job only runs when a
    project has at least ``min_records`` active records, no job is active for
    the project, and no job was started recently.
    """
    if config is None:
        from .config import load_config

        config = load_config()
    compression = config.get("compression") or {}
    if not compression.get("auto_compact"):
        return {"scheduled": False, "reason": "auto_compact disabled"}
    with store._read() as conn:
        count = conn.execute(
            "SELECT COUNT(*) FROM events WHERE project_id = ? AND status = 'active'",
            (project_id,),
        ).fetchone()[0]
    if count < min_records:
        return {"scheduled": False, "reason": f"project has {count} active records (< {min_records})"}
    recover_jobs(store)
    now = time.time()
    for job in list_jobs(store, limit=50):
        if job["project_id"] != project_id:
            continue
        if job["status"] in {"queued", "running", "cancel_requested"}:
            return {"scheduled": False, "reason": "job already active", "job_id": job["id"]}
        if now - float(job["created_at"] or 0) < cooldown_seconds and job["status"] in {"completed", "failed", "cancelled", "interrupted"}:
            return {"scheduled": False, "reason": "recent job cooldown", "job_id": job["id"]}
    job = start_compaction_job(
        store,
        project_id,
        level=int(compression.get("level", 3)),
        use_repair=bool(compression.get("use_repair", True)),
        use_templates=bool(compression.get("use_templates", True)),
        adaptive=bool(compression.get("adaptive", True)),
    )
    return {"scheduled": True, "job_id": job.get("id"), "job": job}


def cancel_job(store, job_id: str) -> Dict[str, Any]:
    job = get_job(store, job_id)
    if job is None:
        raise ValueError(f"Job not found: {job_id}")
    now = time.time()
    if job["status"] in {"completed", "failed", "cancelled", "interrupted"}:
        return {"id": job_id, "status": job["status"], "cancelled": False, "reason": "job already finished"}
    with store._write() as conn:
        cursor = conn.execute(
            "UPDATE maintenance_jobs SET status = 'cancel_requested', message = 'cancel requested', updated_at = ? "
            "WHERE id = ? AND status IN ('queued', 'running', 'cancel_requested')",
            (now, job_id),
        )
        if cursor.rowcount == 0:
            # The worker finished between the read and the cancel request.
            current = get_job(store, job_id) or job
            return {
                "id": job_id,
                "status": current.get("status"),
                "cancelled": False,
                "reason": "job already finished",
            }
    pid = job.get("pid")
    if pid and _pid_alive(int(pid)):
        _terminate(int(pid))
    with store._write() as conn:
        # Never overwrite a result the worker already committed.
        conn.execute(
            "UPDATE maintenance_jobs SET status = 'cancelled', message = 'cancelled', updated_at = ? "
            "WHERE id = ? AND status IN ('queued', 'running', 'cancel_requested')",
            (time.time(), job_id),
        )
    if job.get("project_id"):
        store.audit("cancel_job", target_id=job_id, project_id=job["project_id"])
    return {"id": job_id, "status": "cancelled", "cancelled": True}
