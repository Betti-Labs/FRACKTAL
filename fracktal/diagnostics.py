"""Diagnostics and Performance Center backend (Phase 16).

All values are measured on this machine from real stored data or real local
benchmarks. Nothing here is simulated in the UI, and no extreme workload runs
without an explicit user action.

Benchmarks run against an **isolated temporary database** under
``FRACKTAL_HOME/diagnostics`` so the user's project memory is never modified.
Presets are bounded (records, disk, memory) and cancellable. The quick preset
is safe to run at any time.
"""

from __future__ import annotations

import json
import os
import platform
import shutil
import statistics
import sqlite3
import sys
import threading
import time
import uuid
from pathlib import Path
from typing import Any, Dict, List, Optional

from . import intelligence
from .config import load_config
from .codec import estimate_tokens

try:  # POSIX only; Windows uses the process working set below.
    import resource
except Exception:  # pragma: no cover - platform dependent
    resource = None  # type: ignore[assignment]

# Hard resource limits enforced for every preset.
MAX_RECORDS = 50_000
MIN_FREE_DISK_BYTES = 64 * 1024 * 1024
BYTES_PER_RECORD_ESTIMATE = 2_200  # measured average for Fracktal records
BENCH_PROJECT = "diagnostics-benchmark"

PRESETS: Dict[str, Dict[str, Any]] = {
    "quick": {
        "preset": "quick",
        "label": "Quick Test",
        "description": "Small synthetic dataset on an isolated database. Safe to run at any time.",
        "records": 60,
        "search_requests": 24,
        "context_builds": 5,
        "session_restores": 3,
        "requires_confirmation": False,
        "estimated_duration": "under 5 seconds",
        "estimated_peak_rss_mb": 80,
        "resource_note": "Writes about 60 synthetic records to a temporary database, then removes it.",
    },
    "standard": {
        "preset": "standard",
        "label": "Standard Qualification",
        "description": "Representative synthetic project (2,000 records) to measure retrieval and maintenance latency.",
        "records": 2_000,
        "search_requests": 60,
        "context_builds": 10,
        "session_restores": 5,
        "requires_confirmation": False,
        "estimated_duration": "10 to 60 seconds",
        "estimated_peak_rss_mb": 140,
        "resource_note": "Writes 2,000 synthetic records to a temporary database. Uses little CPU while running.",
    },
    "advanced": {
        "preset": "advanced",
        "label": "Advanced Stress Test",
        "description": "Larger synthetic project (20,000 records) for sustained latency measurement.",
        "records": 20_000,
        "search_requests": 100,
        "context_builds": 20,
        "session_restores": 10,
        "requires_confirmation": True,
        "estimated_duration": "1 to 4 minutes",
        "estimated_peak_rss_mb": 320,
        "resource_note": "Writes 20,000 synthetic records. Expect noticeable CPU and disk activity for a few minutes. Requires explicit confirmation.",
    },
}

_REGISTRY: Dict[str, Dict[str, Any]] = {}
_REGISTRY_LOCK = threading.Lock()


class _Cancelled(Exception):
    pass


# ----------------------------------------------------------------------
# Small helpers
# ----------------------------------------------------------------------

def _home_dir() -> Path:
    override = os.getenv("FRACKTAL_HOME")
    if override:
        return Path(override).expanduser()
    return Path.home() / ".fracktal"


def _bench_dir() -> Path:
    path = _home_dir() / "diagnostics"
    path.mkdir(parents=True, exist_ok=True)
    return path


def _rss_mb() -> Optional[float]:
    if resource is not None:
        try:
            usage = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
        except Exception:
            return None
        if sys.platform == "darwin":
            return round(usage / (1024.0 * 1024.0), 1)
        # Linux (and other Unix) report kilobytes.
        return round(usage / 1024.0, 1)
    if sys.platform == "win32":
        try:
            import ctypes
            from ctypes import wintypes

            class PROCESS_MEMORY_COUNTERS(ctypes.Structure):
                _fields_ = [
                    ("cb", wintypes.DWORD),
                    ("PageFaultCount", wintypes.DWORD),
                    ("PeakWorkingSetSize", ctypes.c_size_t),
                    ("WorkingSetSize", ctypes.c_size_t),
                    ("QuotaPeakPagedPoolUsage", ctypes.c_size_t),
                    ("QuotaPagedPoolUsage", ctypes.c_size_t),
                    ("QuotaPeakNonPagedPoolUsage", ctypes.c_size_t),
                    ("QuotaNonPagedPoolUsage", ctypes.c_size_t),
                    ("PagefileUsage", ctypes.c_size_t),
                    ("PeakPagefileUsage", ctypes.c_size_t),
                ]

            counters = PROCESS_MEMORY_COUNTERS()
            counters.cb = ctypes.sizeof(counters)
            kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
            kernel32.GetCurrentProcess.restype = wintypes.HANDLE
            handle = kernel32.GetCurrentProcess()
            for dll, name in (("kernel32", "K32GetProcessMemoryInfo"), ("psapi", "GetProcessMemoryInfo")):
                try:
                    lib = ctypes.WinDLL(dll, use_last_error=True)
                    fn = getattr(lib, name)
                    fn.argtypes = [wintypes.HANDLE, ctypes.POINTER(PROCESS_MEMORY_COUNTERS), wintypes.DWORD]
                    fn.restype = wintypes.BOOL
                    if fn(handle, ctypes.byref(counters), counters.cb):
                        return round(counters.PeakWorkingSetSize / (1024.0 * 1024.0), 1)
                except Exception:
                    continue
        except Exception:
            return None
    return None


def _percentile(sorted_values: List[float], pct: float) -> float:
    if not sorted_values:
        return 0.0
    n = len(sorted_values)
    import math

    idx = max(0, min(n - 1, int(math.ceil((pct / 100.0) * n)) - 1))
    return float(sorted_values[idx])


def _ms_stats(values: List[float]) -> Dict[str, Any]:
    clean = [float(v) for v in values if v is not None]
    if not clean:
        return {"samples": 0, "median_ms": None, "p95_ms": None, "p99_ms": None, "max_ms": None}
    ordered = sorted(clean)
    return {
        "samples": len(ordered),
        "median_ms": round(statistics.median(ordered), 2),
        "p95_ms": round(_percentile(ordered, 95), 2),
        "p99_ms": round(_percentile(ordered, 99), 2),
        "max_ms": round(max(ordered), 2),
        "min_ms": round(min(ordered), 2),
    }


# ----------------------------------------------------------------------
# Hardware
# ----------------------------------------------------------------------

def _memory_info() -> Dict[str, Any]:
    info: Dict[str, Any] = {"total_mb": None, "available_mb": None}
    try:
        meminfo = Path("/proc/meminfo").read_text(encoding="utf-8", errors="replace")
        for line in meminfo.splitlines():
            if line.startswith("MemTotal:"):
                info["total_mb"] = round(int(line.split()[1]) / 1024.0, 1)
            elif line.startswith("MemAvailable:"):
                info["available_mb"] = round(int(line.split()[1]) / 1024.0, 1)
    except OSError:
        pass
    if info["total_mb"] is None and sys.platform.startswith("win"):
        try:  # pragma: no cover - Windows only
            import ctypes

            class MEMORYSTATUSEX(ctypes.Structure):
                _fields_ = [
                    ("dwLength", ctypes.c_ulong),
                    ("dwMemoryLoad", ctypes.c_ulong),
                    ("ullTotalPhys", ctypes.c_ulonglong),
                    ("ullAvailPhys", ctypes.c_ulonglong),
                    ("ullTotalPageFile", ctypes.c_ulonglong),
                    ("ullAvailPageFile", ctypes.c_ulonglong),
                    ("ullTotalVirtual", ctypes.c_ulonglong),
                    ("ullAvailVirtual", ctypes.c_ulonglong),
                    ("ullAvailExtendedVirtual", ctypes.c_ulonglong),
                ]

            status = MEMORYSTATUSEX()
            status.dwLength = ctypes.sizeof(MEMORYSTATUSEX)
            if ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(status)):
                info["total_mb"] = round(status.ullTotalPhys / (1024.0 * 1024.0), 1)
                info["available_mb"] = round(status.ullAvailPhys / (1024.0 * 1024.0), 1)
        except Exception:
            pass
    return info


def _cpu_model() -> Optional[str]:
    try:
        text = Path("/proc/cpuinfo").read_text(encoding="utf-8", errors="replace")
        for line in text.splitlines():
            if line.lower().startswith("model name"):
                return line.split(":", 1)[1].strip()
    except OSError:
        pass
    value = platform.processor()
    return value or None


def hardware_info(db_dir: Optional[Path] = None) -> Dict[str, Any]:
    """Return real hardware and runtime information for this machine."""
    mem = _memory_info()
    disk: Dict[str, Any] = {"total_bytes": None, "free_bytes": None, "used_bytes": None, "path": None}
    try:
        target = Path(db_dir) if db_dir else _home_dir()
        if not target.exists():
            target = target.parent if target.parent.exists() else Path.cwd()
        usage = shutil.disk_usage(str(target))
        disk = {
            "path": str(target),
            "total_bytes": int(usage.total),
            "free_bytes": int(usage.free),
            "used_bytes": int(usage.used),
        }
    except OSError:
        pass
    return {
        "measured_at": time.time(),
        "os": platform.system(),
        "os_release": platform.release(),
        "platform": platform.platform(),
        "machine": platform.machine(),
        "hostname": platform.node(),
        "cpu_count": os.cpu_count(),
        "cpu_model": _cpu_model(),
        "memory_total_mb": mem["total_mb"],
        "memory_available_mb": mem["available_mb"],
        "python_version": platform.python_version(),
        "python_executable": sys.executable,
        "process_rss_mb": _rss_mb(),
        "disk": disk,
        "note": "Values read from the operating system at the time of the request.",
    }


# ----------------------------------------------------------------------
# Database / operations / agents / cache
# ----------------------------------------------------------------------

def database_health(store) -> Dict[str, Any]:
    """Read-only database health snapshot using bounded queries."""
    db_path = Path(store.db_path)
    db_bytes = 0
    wal_bytes = 0
    try:
        if db_path.exists():
            db_bytes = db_path.stat().st_size
        wal = Path(str(db_path) + "-wal")
        if wal.exists():
            wal_bytes = wal.stat().st_size
    except OSError:
        pass
    counts: Dict[str, Any] = {}
    settings: Dict[str, Any] = {}
    quick_check = "not checked"
    schema_version = None
    fts_rows = None
    error = None
    try:
        with store._read() as conn:
            for table in ("events", "decisions", "checkpoints", "maintenance_jobs", "context_stats", "audit_log"):
                try:
                    counts[table] = int(conn.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0])
                except sqlite3.Error:
                    counts[table] = None
            try:
                schema_version = conn.execute("SELECT value FROM meta WHERE key = 'schema_version'").fetchone()
                schema_version = int(schema_version[0]) if schema_version else None
            except (sqlite3.Error, ValueError, TypeError):
                schema_version = None
            try:
                row = conn.execute("PRAGMA quick_check(1)").fetchone()
                quick_check = str(row[0]) if row else "unknown"
            except sqlite3.Error as exc:
                quick_check = f"error: {exc}"
            for pragma in ("journal_mode", "page_size", "page_count", "freelist_count", "synchronous", "cache_size"):
                try:
                    row = conn.execute(f"PRAGMA {pragma}").fetchone()
                    settings[pragma] = row[0] if row else None
                except sqlite3.Error:
                    settings[pragma] = None
            if getattr(store, "_fts_available", False):
                try:
                    fts_rows = int(conn.execute("SELECT COUNT(*) FROM events_fts").fetchone()[0])
                except sqlite3.Error:
                    fts_rows = None
    except Exception as exc:  # pragma: no cover - defensive
        error = f"{type(exc).__name__}: {exc}"
    return {
        "path": str(db_path),
        "exists": db_path.exists(),
        "db_bytes": int(db_bytes),
        "wal_bytes": int(wal_bytes),
        "total_bytes": int(db_bytes + wal_bytes),
        "schema_version": schema_version,
        "fts_available": bool(getattr(store, "_fts_available", False)),
        "fts_rows": fts_rows,
        "row_counts": counts,
        "settings": settings,
        "quick_check": quick_check,
        "integrity_ok": quick_check == "ok",
        "error": error,
        "note": "quick_check verifies SQLite page structure quickly. Full content verification is available with `fracktal doctor`.",
    }


def active_operations(store, limit: int = 20) -> Dict[str, Any]:
    """List maintenance jobs (queued/running and recent) from the database."""
    jobs: List[Dict[str, Any]] = []
    error = None
    try:
        with store._read() as conn:
            rows = conn.execute(
                "SELECT id, kind, project_id, status, progress, message, created_at, updated_at "
                "FROM maintenance_jobs ORDER BY created_at DESC LIMIT ?",
                (limit,),
            ).fetchall()
            jobs = [
                {
                    "id": row["id"],
                    "kind": row["kind"],
                    "project_id": row["project_id"],
                    "status": row["status"],
                    "progress": row["progress"],
                    "message": row["message"],
                    "created_at": row["created_at"],
                    "updated_at": row["updated_at"],
                }
                for row in rows
            ]
    except Exception as exc:
        error = f"{type(exc).__name__}: {exc}"
    running = [j for j in jobs if j.get("status") in {"running", "queued"}]
    return {"jobs": jobs, "active_count": len(running), "error": error}


def agent_connection_health(agents_payload: Optional[Dict[str, Any]]) -> Dict[str, Any]:
    """Truthful agent connection status from recorded configuration and tests."""
    payload = agents_payload or {}
    reports = payload.get("agents") or []
    rows = []
    for agent in reports:
        status = agent.get("status") or {}
        rows.append(
            {
                "id": agent.get("id"),
                "label": agent.get("label") or agent.get("id"),
                "configured": bool(status.get("configured")),
                "verified": bool(status.get("verified")),
                "active": bool(status.get("active")),
                "reported_ever": bool(status.get("reported_ever")),
                "last_connection_test": agent.get("last_connection_test"),
                "limitation": agent.get("limitation") or "",
            }
        )
    return {
        "agents": rows,
        "connected_configs": len(payload.get("connected") or []),
        "last_connection_test": payload.get("last_connection_test"),
        "note": (
            "Configured means an agent config file contains Fracktal. Verified means the last real MCP "
            "stdio handshake passed. Active means the agent reported activity in the last 7 days. "
            "Fracktal never reports an unverified agent as connected."
        ),
    }


def cache_stats(store) -> Dict[str, Any]:
    """Report retrieval cache statistics when the store exposes them."""
    fn = getattr(store, "cache_stats", None)
    if callable(fn):
        try:
            data = fn()
            if isinstance(data, dict):
                return {"available": True, **data}
        except Exception as exc:
            return {"available": False, "reason": f"Cache stats failed: {exc}"}
    return {
        "available": False,
        "reason": "This store build does not expose a retrieval cache statistics method.",
    }


# ----------------------------------------------------------------------
# Benchmark worker
# ----------------------------------------------------------------------

_BUILD_QUERIES = [
    "constraint loopback desktop",
    "failed automatic sync approach",
    "verified discovery batching",
    "checkpoint open tasks progress",
    "unique token marker",
]


def _synthetic_record(index: int) -> Dict[str, Any]:
    """Build one realistic synthetic memory for the isolated benchmark DB."""
    kinds = ("note", "constraint", "failed_approach", "verified_fact", "plan", "question")
    memory_type = kinds[index % len(kinds)]
    module = index % 41
    test_batch = index % 97
    summary = f"Benchmark record {index}: {memory_type} on module {module}"
    if memory_type == "constraint":
        content = (
            f"Constraint {index}: memory stays on this machine and the desktop server binds to loopback only. "
            f"Module {module} must keep project isolation and explicit permissions. "
        ) * 2
    elif memory_type == "failed_approach":
        content = (
            f"Failed approach {index}: automatic LAN database sync was rejected because it lacks explicit "
            f"user control, conflict detection and authentication. Module {module}. "
        ) * 2
    elif memory_type == "verified_fact":
        content = (
            f"Verified discovery {index}: batched retrieval and one read connection kept context construction "
            f"predictable. Evidence hash and timestamp recorded for module {module}. "
        ) * 2
    elif memory_type == "plan":
        content = f"Plan {index}: finish module {module}, inspect p95 latency and keep graph rendering bounded."
    elif memory_type == "question":
        content = f"Open question {index}: how should module {module} handle retention when budget is tight?"
    else:
        content = (
            f"Session note {index}: implementation progress on module {module}. "
            f"Changed file_{index % 53}.py and ran test batch {test_batch}. "
            f"Marker diag_unique_{index} appears only in this record."
        )
    return {
        "content": content,
        "summary": summary,
        "memory_type": memory_type,
        "tags": ["diagnostics", memory_type],
    }


def _run_benchmark(run: Dict[str, Any], cancel: threading.Event, db_path: Path) -> Dict[str, Any]:
    """Execute one benchmark and return measured results. Raises _Cancelled."""
    from .session import start_session
    from .store import FracktalStore

    preset_name = run["preset"]
    spec = PRESETS[preset_name]
    records = int(spec["records"])
    search_requests = int(spec["search_requests"])
    context_builds = int(spec["context_builds"])
    session_restores = int(spec["session_restores"])

    def tick(progress: float, stage: str) -> None:
        if cancel.is_set():
            raise _Cancelled()
        with _REGISTRY_LOCK:
            run["progress"] = round(max(0.0, min(1.0, progress)), 3)
            run["stage"] = stage

    for suffix in ("", "-wal", "-shm"):
        candidate = Path(str(db_path) + suffix)
        if candidate.exists():
            candidate.unlink()
    started = time.perf_counter()
    started_wall = time.time()
    cpu_start = time.process_time()
    store = FracktalStore(db_path=db_path, enable_embeddings=False)
    run["_bench_store"] = store

    # ---- Writes (measured one committed transaction per record) --------
    write_samples: List[float] = []
    for index in range(records):
        if index % 10 == 0:
            tick(0.05 + 0.45 * (index / max(1, records)), f"Writing synthetic record {index + 1}/{records}")
        item = _synthetic_record(index)
        t0 = time.perf_counter()
        store.store_memory(
            item["content"],
            tags=item["tags"],
            project_id=BENCH_PROJECT,
            summary=item["summary"],
            memory_type=item["memory_type"],
            agent_id="diagnostics",
            importance=0.6,
        )
        write_samples.append((time.perf_counter() - t0) * 1000.0)
    store.create_checkpoint(
        BENCH_PROJECT,
        "Summary: diagnostics benchmark checkpoint.\nOpen tasks:\n- Measured retrieval",
        summary="Diagnostics benchmark checkpoint",
        plan="1. Measure retrieval\n2. Measure context",
        state={"open_tasks": ["Measure retrieval"], "next_action": "review benchmark"},
        agent_id="diagnostics",
    )
    store.record_decision(
        BENCH_PROJECT,
        "Keep benchmark database isolated",
        "Benchmarks must not modify user project memory.",
        status="accepted",
        agent_id="diagnostics",
    )

    # ---- Search --------------------------------------------------------
    tick(0.52, "Measuring retrieval latency")
    search_samples: List[float] = []
    search_hits: List[int] = []
    for index in range(search_requests):
        if cancel.is_set():
            raise _Cancelled()
        query = _BUILD_QUERIES[index % len(_BUILD_QUERIES)]
        if "unique" in query:
            query = f"diag_unique_{index % max(1, records)}"
        t0 = time.perf_counter()
        hits = store.search_memories(query, limit=10, project_id=BENCH_PROJECT)
        search_samples.append((time.perf_counter() - t0) * 1000.0)
        search_hits.append(len(hits))

    # ---- Context and session restore -----------------------------------
    tick(0.68, "Measuring context construction")
    standard_samples: List[float] = []
    for _ in range(max(1, context_builds)):
        if cancel.is_set():
            raise _Cancelled()
        t0 = time.perf_counter()
        store.build_context(
            BENCH_PROJECT,
            query="batched retrieval and constraints",
            token_budget=1200,
            record_stat=False,
        )
        standard_samples.append((time.perf_counter() - t0) * 1000.0)

    fractal_samples: List[float] = []
    for _ in range(max(1, min(context_builds, 10))):
        if cancel.is_set():
            raise _Cancelled()
        t0 = time.perf_counter()
        store.build_fractal_context(
            BENCH_PROJECT,
            query="batched retrieval and constraints",
            token_budget=1200,
            mode="expanded",
            record_stat=False,
        )
        fractal_samples.append((time.perf_counter() - t0) * 1000.0)

    tick(0.8, "Measuring session restoration")
    session_samples: List[float] = []
    for _ in range(max(1, session_restores)):
        if cancel.is_set():
            raise _Cancelled()
        t0 = time.perf_counter()
        pack = start_session(
            store,
            project_id=BENCH_PROJECT,
            agent_id="diagnostics",
            query="batched retrieval and constraints",
            token_budget=1200,
        )
        session_samples.append((time.perf_counter() - t0) * 1000.0)
        del pack

    # ---- Atlas and health ----------------------------------------------
    tick(0.88, "Measuring Atlas payload and memory health")
    t0 = time.perf_counter()
    atlas = intelligence.build_atlas(store, project_id=BENCH_PROJECT, max_nodes=200, max_events=100)
    atlas_ms = (time.perf_counter() - t0) * 1000.0
    tick(0.94, "Running memory health analysis")
    t0 = time.perf_counter()
    health = store.memory_health(project_id=BENCH_PROJECT)
    health_ms = (time.perf_counter() - t0) * 1000.0

    # ---- Storage and resources -----------------------------------------
    db_bytes = 0
    try:
        for suffix in ("", "-wal"):
            candidate = Path(str(db_path) + suffix)
            if candidate.exists():
                db_bytes += candidate.stat().st_size
    except OSError:
        pass
    duration_ms = (time.perf_counter() - started) * 1000.0
    cpu_seconds = max(0.0, time.process_time() - cpu_start)
    peak_rss = _rss_mb()

    writes = _ms_stats(write_samples)
    searches = _ms_stats(search_samples)
    standard = _ms_stats(standard_samples)
    fractal = _ms_stats(fractal_samples)
    sessions = _ms_stats(session_samples)

    metrics = [
        {"key": "write", "label": "Memory write", **writes, "scope": "per committed record"},
        {"key": "search", "label": "Search", **searches, "scope": "query to ranked result list"},
        {"key": "context_standard", "label": "Standard context", **standard, "scope": "token-bounded context pack"},
        {"key": "context_fractal", "label": "Fractal context", **fractal, "scope": "fractal context pack"},
        {"key": "session_restore", "label": "Session restore", **sessions, "scope": "session start pack"},
        {
            "key": "atlas", "label": "Memory Atlas", "samples": 1,
            "median_ms": round(atlas_ms, 2), "p95_ms": round(atlas_ms, 2),
            "p99_ms": round(atlas_ms, 2), "max_ms": round(atlas_ms, 2),
            "min_ms": round(atlas_ms, 2), "scope": "bounded graph payload",
        },
        {
            "key": "memory_health", "label": "Memory health", "samples": 1,
            "median_ms": round(health_ms, 2), "p95_ms": round(health_ms, 2),
            "p99_ms": round(health_ms, 2), "max_ms": round(health_ms, 2),
            "min_ms": round(health_ms, 2), "scope": "full project health analysis",
        },
    ]
    result: Dict[str, Any] = {
        "preset": preset_name,
        "label": spec["label"],
        "records": records,
        "started_at": started_wall,
        "finished_at": time.time(),
        "duration_ms": round(duration_ms, 2),
        "metrics": metrics,
        "timings_ms": {
            "write": [round(v, 3) for v in write_samples[:80]],
            "search": [round(v, 3) for v in search_samples],
        },
        "search": {
            "queries": search_requests,
            "samples_ms": [round(v, 3) for v in search_samples],
            "hits": search_hits,
            **searches,
        },
        "writes": writes,
        "context_standard": standard,
        "context_fractal": fractal,
        "session_restore": sessions,
        "atlas": {
            "latency_ms": round(atlas_ms, 2),
            "nodes": len(atlas.get("nodes") or []),
            "edges": len(atlas.get("edges") or []),
            "truncated": bool(atlas.get("truncated")),
        },
        "memory_health": {
            "latency_ms": round(health_ms, 2),
            "health_score": health.get("health_score"),
            "total": health.get("total"),
        },
        "storage": {
            "db_bytes": int(db_bytes),
            "records": records,
            "bytes_per_record": round(db_bytes / records, 1) if records else None,
        },
        "resources": {
            "peak_rss_mb": peak_rss,
            "cpu_seconds": round(cpu_seconds, 3),
            "cpu_utilization_percent": round((cpu_seconds / (duration_ms / 1000.0)) * 100.0, 1) if duration_ms > 0 else None,
        },
        "notes": [
            "Synthetic records on an isolated temporary database; your project memory was not modified.",
            "Latencies are wall-clock milliseconds measured on this machine in this process.",
            "Token counts elsewhere in Fracktal are estimates (ceil(chars/4)); no provider token usage is measured here.",
        ],
    }
    result["explanation"] = explain_results(result)
    return result


# ----------------------------------------------------------------------
# Run management / persistence
# ----------------------------------------------------------------------

def _snapshot(run: Dict[str, Any]) -> Dict[str, Any]:
    out = {k: v for k, v in run.items() if not k.startswith("_")}
    return out


def get_run(run_id: str) -> Optional[Dict[str, Any]]:
    with _REGISTRY_LOCK:
        run = _REGISTRY.get(run_id)
        return _snapshot(run) if run else None


def active_run() -> Optional[Dict[str, Any]]:
    with _REGISTRY_LOCK:
        for run in _REGISTRY.values():
            if run.get("status") in {"queued", "running"}:
                return _snapshot(run)
    return None


def cancel_run(run_id: str) -> Optional[Dict[str, Any]]:
    with _REGISTRY_LOCK:
        run = _REGISTRY.get(run_id)
        if run is None:
            return None
        event = run.get("_cancel")
        if event is not None:
            event.set()
        if run.get("status") == "queued":
            run["status"] = "cancelled"
            run["stage"] = "Cancelled before start"
            run["finished_at"] = time.time()
        return _snapshot(run)


def _ensure_table(store) -> None:
    try:
        with store._write() as conn:
            conn.execute(
                "CREATE TABLE IF NOT EXISTS diagnostic_runs ("
                "id TEXT PRIMARY KEY, preset TEXT NOT NULL, status TEXT NOT NULL, "
                "created_at REAL NOT NULL, duration_ms REAL, records INTEGER, "
                "peak_rss_mb REAL, search_median_ms REAL, context_median_ms REAL, "
                "payload TEXT NOT NULL)"
            )
    except Exception:
        pass


def _persist_run(db_path: Path, run: Dict[str, Any]) -> None:
    try:
        from .store import FracktalStore

        store = FracktalStore(db_path=db_path, enable_embeddings=False)
        _ensure_table(store)
        result = run.get("results") or {}
        search = result.get("search") or {}
        context = result.get("context_standard") or {}
        resources = result.get("resources") or {}
        with store._write() as conn:
            conn.execute(
                "INSERT OR REPLACE INTO diagnostic_runs "
                "(id, preset, status, created_at, duration_ms, records, peak_rss_mb, search_median_ms, context_median_ms, payload) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (
                    run["id"],
                    run.get("preset") or "quick",
                    run.get("status") or "complete",
                    float(run.get("started_at") or time.time()),
                    float((result.get("duration_ms") or run.get("duration_ms") or 0.0)),
                    int(run.get("records") or 0),
                    resources.get("peak_rss_mb"),
                    search.get("median_ms"),
                    context.get("median_ms"),
                    json.dumps(result, ensure_ascii=False, default=str),
                ),
            )
    except Exception:
        # History persistence is best effort and must never fail a benchmark.
        pass


def start_run(store, preset: str = "quick", *, confirm: bool = False) -> Dict[str, Any]:
    """Start a local benchmark on an isolated database. Never touches user data."""
    preset_name = str(preset or "quick").strip().lower()
    if preset_name not in PRESETS:
        raise ValueError(f"Unknown preset: {preset!r}. Choose one of {sorted(PRESETS)}.")
    spec = PRESETS[preset_name]
    if spec["requires_confirmation"] and not confirm:
        raise ValueError(
            f"Preset '{preset_name}' is a heavy test. Confirm it explicitly (confirm=true) after reviewing "
            "the resource estimates."
        )
    records = int(spec["records"])
    if records > MAX_RECORDS:
        raise ValueError(f"Preset exceeds the hard limit of {MAX_RECORDS} records.")
    estimated_bytes = records * BYTES_PER_RECORD_ESTIMATE
    bench_dir = _bench_dir()
    try:
        free = shutil.disk_usage(str(bench_dir)).free
    except OSError:
        free = None
    if free is not None and free < max(MIN_FREE_DISK_BYTES, estimated_bytes * 3):
        raise ValueError(
            "Not enough free disk space for this benchmark. "
            f"Estimated need: {estimated_bytes * 3 // (1024 * 1024)} MB; free: {free // (1024 * 1024)} MB."
        )
    with _REGISTRY_LOCK:
        for existing in _REGISTRY.values():
            if existing.get("status") in {"queued", "running"}:
                raise ValueError(
                    f"Benchmark {existing['id']} ({existing['preset']}) is already running. Cancel it or wait."
                )
        run_id = uuid.uuid4().hex[:12]
        run: Dict[str, Any] = {
            "id": run_id,
            "preset": preset_name,
            "label": spec["label"],
            "status": "queued",
            "stage": "Queued",
            "progress": 0.0,
            "records": records,
            "started_at": time.time(),
            "finished_at": None,
            "duration_ms": None,
            "results": None,
            "error": None,
            "estimates": {
                "records": records,
                "estimated_db_bytes": estimated_bytes,
                "estimated_duration": spec["estimated_duration"],
                "estimated_peak_rss_mb": spec["estimated_peak_rss_mb"],
                "disk_free_bytes": free,
                "note": spec["resource_note"],
            },
            "_cancel": threading.Event(),
        }
        _REGISTRY[run_id] = run
        for stale in list(_REGISTRY):
            stale_run = _REGISTRY[stale]
            if stale_run.get("status") not in {"queued", "running"} and _REGISTRY[stale] is run:
                continue
            if stale_run.get("status") not in {"queued", "running"} and len(_REGISTRY) > 25:
                _REGISTRY.pop(stale, None)

    db_path = bench_dir / f"bench-{run_id}.sqlite"
    db_dir = store.db_path if hasattr(store, "db_path") else None

    def worker() -> None:
        if run["_cancel"].is_set():
            run["status"] = "cancelled"
            run["stage"] = "Cancelled"
            run["finished_at"] = time.time()
            return
        run["status"] = "running"
        run["stage"] = "Starting isolated benchmark database"
        try:
            result = _run_benchmark(run, run["_cancel"], db_path)
            run["results"] = result
            run["duration_ms"] = result.get("duration_ms")
            run["status"] = "complete"
            run["stage"] = "Complete"
            run["progress"] = 1.0
            run["finished_at"] = time.time()
            _persist_run(Path(db_dir), run) if db_dir else None
        except _Cancelled:
            run["status"] = "cancelled"
            run["stage"] = "Cancelled by user"
            run["finished_at"] = time.time()
        except Exception as exc:
            run["status"] = "failed"
            run["stage"] = "Failed"
            run["error"] = f"{type(exc).__name__}: {exc}"
            run["finished_at"] = time.time()
        finally:
            bench_store = run.pop("_bench_store", None)
            if bench_store is not None:
                try:
                    bench_store.close()
                except Exception:
                    pass
            import gc

            gc.collect()
            for suffix in ("", "-wal", "-shm"):
                candidate = Path(str(db_path) + suffix)
                for _attempt in range(40):
                    try:
                        if candidate.exists():
                            candidate.unlink()
                        break
                    except OSError:
                        # Windows releases SQLite file handles slightly after close.
                        time.sleep(0.05)

    thread = threading.Thread(target=worker, name=f"fracktal-diagnostics-{run_id}", daemon=True)
    run["_thread"] = thread
    thread.start()
    return {
        "id": run_id,
        "preset": preset_name,
        "label": spec["label"],
        "status": run["status"],
        "estimates": run["estimates"],
        "started_at": run["started_at"],
    }


def history(store, limit: int = 50) -> List[Dict[str, Any]]:
    """Return persisted completed benchmark runs (newest first)."""
    limit = max(1, min(200, int(limit)))
    try:
        _ensure_table(store)
        with store._read() as conn:
            rows = conn.execute(
                "SELECT id, preset, status, created_at, duration_ms, records, peak_rss_mb, "
                "search_median_ms, context_median_ms, payload FROM diagnostic_runs "
                "ORDER BY created_at DESC LIMIT ?",
                (limit,),
            ).fetchall()
    except Exception:
        return []
    runs: List[Dict[str, Any]] = []
    for row in rows:
        try:
            payload = json.loads(row["payload"]) if row["payload"] else {}
        except Exception:
            payload = {}
        runs.append(
            {
                "id": row["id"],
                "preset": row["preset"],
                "status": row["status"],
                "created_at": row["created_at"],
                "duration_ms": row["duration_ms"],
                "records": row["records"],
                "peak_rss_mb": row["peak_rss_mb"],
                "search_median_ms": row["search_median_ms"],
                "context_median_ms": row["context_median_ms"],
                "result": payload,
            }
        )
    return runs


# ----------------------------------------------------------------------
# Explanations / overview / report
# ----------------------------------------------------------------------

def explain_results(result: Dict[str, Any]) -> List[str]:
    """Plain-language explanation of measured benchmark values."""
    if not result:
        return ["No benchmark has run yet. Run the Quick Test to measure this machine."]
    search = result.get("search") or {}
    context = result.get("context_standard") or {}
    fractal = result.get("context_fractal") or {}
    session = result.get("session_restore") or {}
    writes = result.get("writes") or {}
    storage = result.get("storage") or {}
    resources = result.get("resources") or {}
    lines = [
        f"Dataset: {result.get('records')} synthetic records in an isolated temporary database (preset: {result.get('label')}).",
        "Median is the middle sample. p95 and p99 show the slow tail. Max is the slowest single sample observed.",
        f"Memory write median {writes.get('median_ms')} ms: one record stored with SHA-256, compression, full-text index update and a committed transaction.",
        f"Search median {search.get('median_ms')} ms (p95 {search.get('p95_ms')} ms): full query-to-ranked-results latency.",
        f"Standard context median {context.get('median_ms')} ms and fractal context median {fractal.get('median_ms')} ms: token-bounded pack construction for the synthetic project.",
        f"Session restore median {session.get('median_ms')} ms: session-start recovery pack construction.",
        f"Memory health took {(result.get('memory_health') or {}).get('latency_ms')} ms for this dataset size.",
        f"Isolated database size {storage.get('db_bytes')} bytes and peak process RSS {resources.get('peak_rss_mb')} MB during the run.",
        "These are local synthetic measurements, not a guarantee for your project data. Provider token usage is not measured.",
    ]
    return lines


def overview(app, *, installation: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """Diagnostics overview payload for the desktop center."""
    import sqlite3 as _sqlite3  # noqa: F401  (kept for type checkers)

    store = app.store()
    cfg = app.config() if hasattr(app, "config") else load_config()
    db_path = Path(store.db_path)
    try:
        agents_payload = app.agents() if hasattr(app, "agents") else {}
    except Exception:
        agents_payload = {}
    hardware = hardware_info(db_path.parent)
    database = database_health(store)
    operations = active_operations(store)
    agents = agent_connection_health(agents_payload)
    caches = cache_stats(store)
    runs = history(store, limit=50)
    active = active_run()
    payload: Dict[str, Any] = {}
    if installation:
        payload.update(installation)
    payload.update(
        {
            "generated_at": time.time(),
            "hardware": hardware,
            "database": database,
            "agents": agents,
            "operations": operations,
            "cache": caches,
            "presets": [PRESETS[key] for key in ("quick", "standard", "advanced")],
            "limits": {
                "max_records": MAX_RECORDS,
                "min_free_disk_bytes": MIN_FREE_DISK_BYTES,
                "isolated_database_dir": str(_bench_dir()),
                "note": "Benchmarks run on an isolated temporary database and never modify project memory.",
            },
            "active_run": active,
            "history": runs,
            "explanation": explain_results((runs[0].get("result") if runs else {}) or {}),
            "config_db_path": str(resolve_db(cfg)),
        }
    )
    payload["desktop"] = payload.get("desktop") or {}
    return payload


def resolve_db(cfg: Dict[str, Any]) -> str:
    try:
        from .config import resolve_db_path

        return str(resolve_db_path(cfg))
    except Exception:
        return ""


def diagnostic_report(app) -> Dict[str, Any]:
    """Build a self-contained, downloadable diagnostic report."""
    store = app.store()
    cfg = app.config() if hasattr(app, "config") else load_config()
    try:
        agents_payload = app.agents() if hasattr(app, "agents") else {}
    except Exception:
        agents_payload = {}
    runs = history(store, limit=50)
    report = {
        "format": "fracktal-diagnostic-report",
        "version": 1,
        "generated_at": time.time(),
        "product": getattr(app, "product", None) or {
            "name": "Fracktal",
            "publisher": "Larity Labs",
        },
        "hardware": hardware_info(Path(store.db_path).parent),
        "database": database_health(store),
        "agents": agent_connection_health(agents_payload),
        "operations": active_operations(store),
        "cache": cache_stats(store),
        "benchmark_runs": [
            {
                "id": r["id"],
                "preset": r["preset"],
                "created_at": r["created_at"],
                "duration_ms": r["duration_ms"],
                "records": r["records"],
                "result": r["result"],
            }
            for r in runs
        ],
        "presets": [PRESETS[key] for key in ("quick", "standard", "advanced")],
        "explanation": explain_results((runs[0].get("result") if runs else {}) or {}),
        "notes": [
            "All values are local measurements from this machine.",
            "No project memory content is included in this report.",
            "No provider token usage or telemetry is collected.",
        ],
    }
    return report


def worker_main(argv: List[str]) -> int:
    """Hidden CLI mode for running a benchmark in a separate process (used by runners)."""
    import argparse

    try:
        from .product_cli import configure_utf8_stdio

        configure_utf8_stdio()
    except Exception:
        pass
    parser = argparse.ArgumentParser()
    parser.add_argument("--preset", default="quick")
    parser.add_argument("--output", default=None)
    parser.add_argument("--confirm", action="store_true")
    args = parser.parse_args(argv)
    if args.preset not in PRESETS:
        print(json.dumps({"error": f"Unknown preset: {args.preset}"}))
        return 2
    if PRESETS[args.preset]["requires_confirmation"] and not args.confirm:
        print(json.dumps({"error": "Heavy preset requires --confirm"}))
        return 2
    from .store import FracktalStore

    home = _home_dir()
    db_path = home / "diagnostics-worker.sqlite"
    store = FracktalStore(db_path=db_path, enable_embeddings=False)
    begun = start_run(store, args.preset, confirm=args.confirm)
    run_id = begun["id"]
    deadline = time.time() + 600
    while time.time() < deadline:
        run = get_run(run_id)
        if run and run.get("status") not in {"queued", "running"}:
            break
        time.sleep(0.1)
    final = get_run(run_id) or {}
    text = json.dumps(final, indent=2, ensure_ascii=False, default=str)
    if args.output:
        Path(args.output).write_text(text, encoding="utf-8")
    else:
        from .product_cli import _write_utf8

        _write_utf8(text + "\n")
    return 0 if final.get("status") == "complete" else 1


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(worker_main(sys.argv[1:]))
