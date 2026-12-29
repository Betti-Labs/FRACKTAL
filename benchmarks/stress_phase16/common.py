#!/usr/bin/env python3
"""Shared helpers for the Phase 16 stress-testing campaign.

Contents:
* resource preflight (RAM, disk, CPU) and hard resource limits,
* deterministic, diverse synthetic record generation,
* fast physical bulk seeding (raw SQL matching the store schema + FTS),
* resumable state files and atomic JSON result merging.

Nothing here fabricates measurements. All numbers come from the running
process or the filesystem.
"""

from __future__ import annotations

import hashlib
import json
import os
import random
import shutil
import string
import sys
import time
import uuid
import zlib
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any, Callable, Dict, Iterable, Iterator, List, Optional, Sequence, Tuple

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

DEFAULT_PROJECTS = (
    "fracktal-core",
    "lari-runtime",
    "greyframe-ui",
    "symgo-engine",
    "fracktal-os",
    "memory-atlas",
    "transfer-layer",
)
DEFAULT_AGENTS = ("freebuff", "codex", "claude_code", "cursor", "local-agent")
MEMORY_TYPES = (
    "note",
    "plan",
    "verified_fact",
    "failed_approach",
    "constraint",
    "discovery",
    "question",
    "decision",
    "error_resolution",
    "idea",
    "assumption",
)


# ----------------------------------------------------------------------
# Preflight and resource limits
# ----------------------------------------------------------------------

def _win_rss_mb(peak: bool = False) -> float:
    """Working set (or peak working set) of this process on Windows, in MB."""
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
                    value = counters.PeakWorkingSetSize if peak else counters.WorkingSetSize
                    return round(value / (1024 * 1024), 2)
            except Exception:
                continue
    except Exception:
        pass
    return 0.0


def rss_mb() -> float:
    """Current process resident set size in MB (best effort)."""
    if sys.platform == "win32":
        return _win_rss_mb(peak=False)
    try:
        with open("/proc/self/statm", "r", encoding="utf-8") as fh:
            pages = int(fh.read().split()[1])
        return round(pages * os.sysconf("SC_PAGE_SIZE") / (1024 * 1024), 2)
    except Exception:
        pass
    try:
        import resource

        value = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
        if sys.platform == "darwin":
            return round(value / (1024 * 1024), 2)
        return round(value / 1024.0, 2)
    except Exception:
        return 0.0


def peak_rss_mb() -> float:
    if sys.platform == "win32":
        peak = _win_rss_mb(peak=True)
        return peak if peak > 0 else rss_mb()
    try:
        import resource

        value = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
        if sys.platform == "darwin":
            return round(value / (1024 * 1024), 2)
        return round(value / 1024.0, 2)
    except Exception:
        return rss_mb()


def _meminfo() -> Dict[str, float]:
    info: Dict[str, float] = {}
    if sys.platform == "win32":
        try:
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
            status.dwLength = ctypes.sizeof(status)
            if ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(status)):
                info["MemTotal"] = round(status.ullTotalPhys / (1024 ** 2), 1)
                info["MemAvailable"] = round(status.ullAvailPhys / (1024 ** 2), 1)
        except Exception:
            pass
        return info
    try:
        with open("/proc/meminfo", "r", encoding="utf-8") as fh:
            for line in fh:
                parts = line.split()
                if len(parts) >= 2 and parts[0].endswith(":"):
                    key = parts[0][:-1]
                    info[key] = round(int(parts[1]) / 1024.0, 1)
    except Exception:
        pass
    return info


def preflight(work_dir: os.PathLike | str, *, min_free_disk_mb: float = 1024.0) -> Dict[str, Any]:
    """Inspect host resources before a major test."""
    work = Path(work_dir)
    work.mkdir(parents=True, exist_ok=True)
    usage = shutil.disk_usage(str(work))
    mem = _meminfo()
    info: Dict[str, Any] = {
        "platform": sys.platform,
        "machine": os.uname().machine if hasattr(os, "uname") else os.environ.get("PROCESSOR_ARCHITECTURE", ""),
        "cpu_count": os.cpu_count(),
        "python": sys.version.split()[0],
        "work_dir": str(work),
        "disk_total_gb": round(usage.total / (1024 ** 3), 2),
        "disk_free_gb": round(usage.free / (1024 ** 3), 2),
        "disk_free_mb": round(usage.free / (1024 ** 2), 1),
        "mem_total_mb": mem.get("MemTotal"),
        "mem_available_mb": mem.get("MemAvailable"),
        "rss_mb": rss_mb(),
        "min_free_disk_mb": min_free_disk_mb,
        "timestamp": time.time(),
    }
    info["disk_ok"] = info["disk_free_mb"] >= min_free_disk_mb
    info["ram_ok"] = (info["mem_available_mb"] is None) or (info["mem_available_mb"] >= 256.0)
    return info


@dataclass
class ResourceLimits:
    """Hard ceilings for one stress run. ``None`` means no limit."""

    max_records: Optional[int] = None
    max_operations: Optional[int] = None
    max_seconds: Optional[float] = None
    max_db_bytes: Optional[int] = None
    max_rss_mb: Optional[float] = None
    min_free_disk_mb: float = 1024.0
    max_archive_mutations: Optional[int] = None
    work_dir: str = "/tmp/fracktal_stress_phase16"

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


class LimitReached(Exception):
    """Raised when a configured safety limit is reached."""

    def __init__(self, reason: str, detail: Optional[Dict[str, Any]] = None) -> None:
        super().__init__(reason)
        self.reason = reason
        self.detail = detail or {}


def disk_free_mb(path: os.PathLike | str) -> float:
    try:
        return shutil.disk_usage(str(path)).free / (1024 ** 2)
    except Exception:
        return float("inf")


def check_limits(
    limits: ResourceLimits,
    *,
    started: float,
    work_dir: os.PathLike | str,
    operations: int = 0,
    records: int = 0,
    db_path: Optional[os.PathLike | str] = None,
) -> None:
    """Raise ``LimitReached`` when a limit is exceeded. Call often."""
    now = time.monotonic()
    if limits.max_seconds is not None and (now - started) >= float(limits.max_seconds):
        raise LimitReached("max_seconds", {"elapsed": round(now - started, 2)})
    if limits.max_operations is not None and operations >= int(limits.max_operations):
        raise LimitReached("max_operations", {"operations": operations})
    if limits.max_records is not None and records >= int(limits.max_records):
        raise LimitReached("max_records", {"records": records})
    if limits.max_rss_mb is not None:
        current = rss_mb()
        if current >= float(limits.max_rss_mb):
            raise LimitReached("max_rss_mb", {"rss_mb": current})
    free = disk_free_mb(work_dir)
    if free < float(limits.min_free_disk_mb):
        raise LimitReached("min_free_disk_mb", {"disk_free_mb": round(free, 1)})
    if db_path is not None and limits.max_db_bytes is not None:
        size = db_total_bytes(db_path)
        if size >= int(limits.max_db_bytes):
            raise LimitReached("max_db_bytes", {"db_bytes": size})


def db_total_bytes(db_path: os.PathLike | str) -> int:
    total = 0
    for suffix in ("", "-wal", "-shm"):
        p = Path(str(db_path) + suffix)
        if p.exists():
            total += p.stat().st_size
    return total


def estimate_db_bytes(records: int) -> int:
    """Conservative estimate for physical SQLite growth (2 KB/record observed)."""
    return int(records * 2300)


def remove_db(db_path: os.PathLike | str) -> None:
    for suffix in ("", "-wal", "-shm", "-journal"):
        p = Path(str(db_path) + suffix)
        try:
            if p.exists():
                p.unlink()
        except OSError:
            pass


# ----------------------------------------------------------------------
# Deterministic, diverse synthetic records
# ----------------------------------------------------------------------

_MODULES = (
    "retrieval", "context", "session", "atlas", "transfer", "lifecycle", "storage",
    "index", "cache", "diagnostics", "packaging", "desktop", "hooks", "onboarding",
)
_ADJECTIVES = ("bounded", "incremental", "local-first", "crash-safe", "lossless", "streaming", "deterministic")
_NOUNS = ("working set", "retrieval cache", "checkpoint state", "memory atlas", "transfer bundle", "session pack")
_TOPICS = (
    "batched retrieval latency", "failed automatic LAN sync", "constraint loopback desktop",
    "memory health analysis", "fractal context reconstruction", "checkpoint recovery",
    "cross-machine transfer conflict", "cache invalidation generation", "streaming export memory",
)


def _b64_blob(rng: random.Random, length: int) -> str:
    raw = bytes(rng.getrandbits(8) for _ in range(max(32, length)))
    import base64

    return base64.b64encode(raw).decode("ascii")


def make_record(i: int, rng: random.Random, *, now: Optional[float] = None,
                projects: Sequence[str] = DEFAULT_PROJECTS) -> Dict[str, Any]:
    """Build one realistic, diverse record. Deterministic for a fixed RNG state."""
    now = time.time() if now is None else now
    project = projects[(i + rng.randrange(len(projects))) % len(projects)]
    module = _MODULES[(i * 7 + rng.randrange(len(_MODULES))) % len(_MODULES)]
    agent = DEFAULT_AGENTS[i % len(DEFAULT_AGENTS)]
    session = f"{project}/session-{i // 40:06d}"
    topic = _TOPICS[(i + rng.randrange(len(_TOPICS))) % len(_TOPICS)]
    marker = f"token_{i:08d}_{rng.randrange(10**9):09d}"

    roll = rng.random()
    if roll < 0.05:
        # Repetitive data (near-duplicate style notes).
        body = (
            f"Repeated project note for module {module}. "
            f"The {_ADJECTIVES[i % len(_ADJECTIVES)]} {_NOUNS[i % len(_NOUNS)]} stays inside budget. " * 6
        )
        memory_type = "note"
        summary = f"Repeated note {i}: {module} budget check"
    elif roll < 0.13:
        # Incompressible payload (base64 of random bytes).
        blob = _b64_blob(rng, rng.choice((256, 768, 1536, 3072)))
        body = (
            f"Binary artifact digest capture for {module} (record {i}).\n"
            f"marker={marker}\npayload_base64:\n{blob}\nend_payload"
        )
        memory_type = rng.choice(("note", "discovery", "artifact_note"))
        if memory_type == "artifact_note":
            memory_type = "note"
        summary = f"Artifact payload {i} for {module}"
    elif roll < 0.55:
        # Typical development notes.
        choices = rng.choice((1, 2, 3))
        parts = [f"Session note {i}: work on {module} in {project}."]
        for _ in range(choices):
            parts.append(
                f"{rng.choice(_ADJECTIVES).capitalize()} {rng.choice(_NOUNS)} change for {topic} "
                f"touched file_{rng.randrange(80)}.py and verified test batch {rng.randrange(200)}."
            )
        parts.append(f"Marker {marker} appears only in this record.")
        body = " ".join(parts)
        memory_type = "note"
        summary = f"Progress note {i}: {module} {topic.split()[0]}"
    elif roll < 0.70:
        memory_type = "constraint"
        body = (
            f"Constraint {i} ({project}/{module}): {topic}. "
            f"All memory must stay local on this machine. Desktop binds to loopback with a per-run token. "
            f"Never add telemetry or unauthenticated network memory access. Marker {marker}."
        )
        summary = f"Constraint {i}: {topic} must stay local"
    elif roll < 0.80:
        memory_type = "failed_approach"
        body = (
            f"Failed approach {i}: attempted unsafe automatic database sync over LAN for {module}. "
            f"Rejected because explicit user action, encryption and conflict detection are required. "
            f"Reason code: sync-permission-missing. Marker {marker}."
        )
        summary = f"Failed approach {i}: automatic LAN sync rejected"
    elif roll < 0.88:
        memory_type = rng.choice(("plan", "question", "idea", "assumption"))
        body = (
            f"{memory_type.capitalize()} {i}: finish {topic} for {module} and capture verification output. "
            f"Open step: inspect p95 latency and keep graph rendering bounded. Marker {marker}."
        )
        summary = f"{memory_type.capitalize()} {i}: {topic}"
    elif roll < 0.94:
        memory_type = "verified_fact"
        body = (
            f"Verified discovery {i}: batched retrieval kept context build bounded for {module}. "
            f"Evidence hash and timestamp were recorded with test batch {rng.randrange(200)}. Marker {marker}."
        )
        summary = f"Verified discovery {i}: batched retrieval latency"
    else:
        memory_type = "decision"
        body = (
            f"Decision {i} for {project}: keep {rng.choice(_ADJECTIVES)} {rng.choice(_NOUNS)} in {module}. "
            f"Rationale: predictable behavior, privacy and crash recovery. Supersedes draft decision {i - 1}. "
            f"Marker {marker}."
        )
        summary = f"Decision {i}: adopt {topic}"

    # Occasional larger code-diff / tool-output style record (2-8 KB).
    if rng.random() < 0.10:
        lines = [
            f"diff --git a/src/{module}/file_{i % 61}.py b/src/{module}/file_{i % 61}.py",
            f"# record {i} marker {marker}",
        ]
        rows = rng.randint(20, 90)
        for row in range(rows):
            lines.append(
                f"+    value_{row % 17} = compute_{module}(input_{i % 43}, scale={rng.choice(_ADJECTIVES)!r})"
            )
        lines.append(f"-    legacy_path_{i % 13}.disable()")
        body = "\n".join(lines)
        memory_type = rng.choice(("discovery", "note"))
        summary = f"File change {i}: src/{module}/file_{i % 61}.py"
        event_type = "file_diff"
        kind = "file_diff"
    else:
        event_type = "note"
        kind = "text"
        if memory_type in {"verified_fact", "discovery"} and rng.random() < 0.2:
            event_type = "test_result"
            kind = "test_result"
            body = f"### Test Result: test_{module}_{i % 97}\n\nResult: {'passed' if i % 11 else 'failed'}\n\nOutput:\n{body}"
            summary = f"Test {module}_{i % 97}: {'passed' if i % 11 else 'failed'}"

    # Some records carry paths and noise tags.
    path = f"src/{module}/file_{i % 61}.py" if event_type == "file_diff" or rng.random() < 0.18 else None
    tags = [project, module, memory_type]
    if memory_type == "verified_fact":
        tags.append("verified")
    if rng.random() < 0.06:
        tags.append("noise")
    created_at = now - (100_000 - (i % 100_000)) * 0.05 - rng.randint(0, 3) * 0.001
    return {
        "id": str(uuid.UUID(int=rng.getrandbits(128))),
        "project_id": project,
        "session_id": session,
        "agent_id": agent,
        "scope": "shared",
        "event_type": event_type,
        "kind": kind,
        "tags": tags,
        "source": "stress-generator",
        "path": path,
        "summary": summary[:200],
        "search_text": "\n".join(x for x in (body, summary, path or "", " ".join(tags)) if x),
        "content": body,
        "memory_type": memory_type,
        "importance": round(0.2 + rng.random() * 0.75, 3),
        "status": "active",
        "created_at": created_at,
        "updated_at": created_at,
        "marker": marker,
    }


def iter_records(count: int, *, seed: int = 1600, start: int = 0,
                 projects: Sequence[str] = DEFAULT_PROJECTS,
                 now: Optional[float] = None) -> Iterator[Dict[str, Any]]:
    rng = random.Random(seed)
    # Fast-forward RNG state only when resuming is requested; deterministic
    # per index is simpler: reseed per record index for resume consistency.
    for i in range(start, start + count):
        yield make_record(i, random.Random(seed * 1_000_003 + i), now=now, projects=projects)


# ----------------------------------------------------------------------
# Fast physical seeding
# ----------------------------------------------------------------------

_EVENT_COLUMNS = (
    "id", "project_id", "session_id", "agent_id", "scope", "event_type", "kind",
    "tags", "source", "path", "summary", "extra", "search_text", "content_zlib",
    "content_sha256", "symbol_fingerprint", "symbols", "raw_bytes", "stored_bytes",
    "embedding", "memory_type", "importance", "status", "updated_at", "created_at",
)


def _event_row(rec: Dict[str, Any]) -> Tuple[Any, ...]:
    text = rec["content"]
    raw = text.encode("utf-8")
    blob = zlib.compress(raw, 3)
    digest = hashlib.sha256(raw).hexdigest()
    return (
        rec["id"], rec["project_id"], rec["session_id"], rec["agent_id"], rec.get("scope", "shared"),
        rec["event_type"], rec["kind"], json.dumps(rec["tags"]), rec.get("source"), rec.get("path"),
        rec["summary"], "{}", rec["search_text"], sqlite_binary(blob), digest, "", sqlite_binary(b""),
        len(raw), len(blob), None, rec["memory_type"], float(rec["importance"]), rec.get("status", "active"),
        rec["updated_at"], rec["created_at"],
    )


def sqlite_binary(blob: bytes):
    import sqlite3

    return sqlite3.Binary(blob)


def bulk_seed(
    store,
    count: int,
    *,
    seed: int = 1600,
    start: int = 0,
    projects: Sequence[str] = DEFAULT_PROJECTS,
    batch_size: int = 2000,
    commit_every: int = 100_000,
    progress: Optional[Callable[[int, int], None]] = None,
) -> int:
    """Insert ``count`` physically stored records in bounded transactions.

    Returns the number of records inserted. Commits every ``commit_every``
    records so the WAL stays bounded and a crash loses at most one chunk.
    Counts are verified by the caller with ``SELECT COUNT(*)``.
    """
    insert_sql = f"INSERT INTO events ({', '.join(_EVENT_COLUMNS)}) VALUES ({', '.join('?' for _ in _EVENT_COLUMNS)})"
    now = time.time()
    inserted = 0
    pending = 0
    batch: List[Tuple[Any, ...]] = []
    fts_batch: List[Tuple[str, str]] = []

    def flush(conn) -> None:
        nonlocal inserted, pending, batch, fts_batch
        if batch:
            conn.executemany(insert_sql, batch)
            conn.executemany("INSERT INTO events_fts(event_id, text) VALUES (?, ?)", fts_batch)
            inserted += len(batch)
            pending += len(batch)
            batch, fts_batch = [], []
            if progress is not None:
                progress(inserted, count)

    conn = None
    for rec in iter_records(count, seed=seed, start=start, projects=projects, now=now):
        if conn is None:
            cm = store._write()
            conn = cm.__enter__()
        batch.append(_event_row(rec))
        fts_batch.append((rec["id"], rec["search_text"]))
        if len(batch) >= batch_size:
            flush(conn)
            if pending >= commit_every:
                cm.__exit__(None, None, None)
                conn = None
                pending = 0
    if conn is not None:
        flush(conn)
        cm.__exit__(None, None, None)
    return inserted


def physical_count(store, project_id: Optional[str] = None) -> int:
    with store._read() as conn:
        if project_id:
            return int(conn.execute("SELECT COUNT(*) FROM events WHERE project_id = ?", (project_id,)).fetchone()[0])
        return int(conn.execute("SELECT COUNT(*) FROM events").fetchone()[0])


def percentile(values: Sequence[float], p: float) -> float:
    if not values:
        return 0.0
    ordered = sorted(values)
    idx = min(len(ordered) - 1, max(0, int(round((p / 100.0) * (len(ordered) - 1)))))
    return round(ordered[idx], 3)


def latency_summary(values: Sequence[float]) -> Dict[str, float]:
    ordered = sorted(values) if values else [0.0]
    return {
        "count": len(values),
        "min_ms": round(ordered[0], 3),
        "median_ms": percentile(values, 50),
        "p95_ms": percentile(values, 95),
        "p99_ms": percentile(values, 99),
        "max_ms": round(ordered[-1], 3),
        "mean_ms": round(sum(values) / max(1, len(values)), 3),
    }


# ----------------------------------------------------------------------
# State files and result merging
# ----------------------------------------------------------------------

def atomic_write_json(path: os.PathLike | str, data: Any) -> None:
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    tmp = target.with_name(target.name + f".tmp-{os.getpid()}")
    tmp.write_text(json.dumps(data, indent=2, ensure_ascii=False, default=str), encoding="utf-8")
    tmp.replace(target)


def load_json(path: os.PathLike | str, default: Any = None) -> Any:
    target = Path(path)
    if not target.exists():
        return default
    try:
        return json.loads(target.read_text(encoding="utf-8"))
    except Exception:
        return default


def save_state(path: os.PathLike | str, state: Dict[str, Any]) -> None:
    state["saved_at"] = time.time()
    atomic_write_json(path, state)


def load_state(path: os.PathLike | str) -> Optional[Dict[str, Any]]:
    data = load_json(path, None)
    return data if isinstance(data, dict) else None


def merge_results(path: os.PathLike | str, section: str, payload: Any, *, metadata: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """Merge a section into the campaign JSON file atomically."""
    current = load_json(path, {}) or {}
    if not isinstance(current, dict):
        current = {}
    current.setdefault("campaign", "Fracktal Phase 16 extreme stress testing")
    if metadata:
        current.update(metadata)
    current.setdefault("sections", {})
    current["sections"][section] = payload
    current["updated_at"] = time.time()
    atomic_write_json(path, current)
    return current
