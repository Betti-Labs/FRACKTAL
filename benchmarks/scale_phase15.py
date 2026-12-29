#!/usr/bin/env python3
"""Phase 15 scalability benchmark: 1,000 / 10,000 / 100,000 stored memories.

Measures real search, context retrieval, session restoration, Atlas graph
construction, health/retention maintenance, storage size and peak RSS.
Each size runs in its own subprocess so memory numbers are not cumulative.

Usage: python benchmarks/scale_phase15.py [--sizes 1000,10000,100000]
Output: docs/beta/performance_scalability.json
"""

from __future__ import annotations

import argparse
import gc
import hashlib
import json
import os
import resource
import shutil
import subprocess
import sys
import time
import uuid
import zlib
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

PROJECT = "scale-project"


def ms(t0: float) -> float:
    return round((time.perf_counter() - t0) * 1000.0, 2)


def make_record(i: int) -> tuple:
    now = time.time() - (100000 - i) * 0.001
    project = PROJECT
    session = f"session-{i // 50:05d}"
    agent = ("freebuff", "codex", "claude_code")[i % 3]
    r = i % 100
    if r == 0:
        memory_type, event_type, summary = "constraint", "note", f"Constraint {i}: local memory must stay on this machine and desktop binds to loopback."
        content = f"Constraint {i}: local-first storage must stay on this machine. Desktop binds to loopback with per-run token. " * 3
    elif r == 10:
        memory_type, event_type, summary = "failed_approach", "note", f"Failed approach {i}: automatic LAN sync daemon rejected for safety."
        content = f"Failed approach {i}: unsafe automatic database sync over LAN. Rejected because explicit permissions and conflict detection are required. " * 3
    elif r == 20:
        memory_type, event_type, summary = "verified_fact", "note", f"Verified discovery {i}: batched retrieval kept context build bounded."
        content = f"Verified discovery {i}: batched retrieval and single read connection kept latency low. Evidence hash and timestamp recorded. " * 3
    elif r % 5 == 0:
        memory_type, event_type, summary = "plan", "note", f"Task {i}: finish scalability pass and capture verification output."
        content = f"Task {i}: finish scalability pass, inspect p95 latency and keep graph rendering bounded. " * 3
    else:
        memory_type, event_type, summary = "note", "note", f"Session note {i}: implementation progress on module {i % 37}."
        content = (
            f"Session note {i}: implementation progress on module {i % 37}. "
            f"The shift changed file_{i % 61}.py and verified behavior with test batch {i % 97}. "
            f"Token marker unique_{i} appears only in this record. "
        ) * 2
    tags = ["scale", memory_type] + (["verified"] if memory_type == "verified_fact" else [])
    text = content
    search_text = f"{summary}\n{' '.join(tags)}\n{text}"
    blob = zlib.compress(text.encode("utf-8"), 3)
    digest = hashlib.sha256(text.encode("utf-8")).hexdigest()
    return (
        str(uuid.uuid4()), project, session, agent, "shared", event_type, "text",
        json.dumps(tags), None, None, summary, "{}", search_text, zlib.compress(text.encode("utf-8"), 3),
        digest, "", b"[]", len(text.encode("utf-8")), len(blob), None, memory_type,
        0.5, "active", now, now,
    )


def bulk_seed(store, count: int) -> float:
    insert_sql = """
        INSERT INTO events (
            id, project_id, session_id, agent_id, scope, event_type, kind,
            tags, source, path, summary, extra, search_text, content_zlib,
            content_sha256, symbol_fingerprint, symbols, raw_bytes,
            stored_bytes, embedding, memory_type, importance, status,
            updated_at, created_at
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
    """
    started = time.perf_counter()
    now = time.time()
    with store._write() as conn:
        batch = []
        for i in range(count):
            batch.append(make_record(i))
            if len(batch) >= 2000:
                conn.executemany(insert_sql, batch)
                conn.executemany("INSERT INTO events_fts(event_id, text) VALUES (?, ?)", [(r[0], r[12]) for r in batch])
                batch = []
        if batch:
            conn.executemany(insert_sql, batch)
            conn.executemany("INSERT INTO events_fts(event_id, text) VALUES (?, ?)", [(r[0], r[12]) for r in batch])
        # Decisions, checkpoints and a few extra context stats for realistic retrieval.
        for j in range(12):
            dec_id = str(uuid.uuid4())
            conn.execute(
                "INSERT INTO decisions (id, project_id, session_id, agent_id, title, rationale, status, tags, created_at, updated_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (dec_id, PROJECT, f"session-{j:05d}", "freebuff", f"Decision {j}: keep local-first architecture", f"Rationale {j}: safety, privacy and predictable behavior.", "accepted" if j % 4 else "superseded", "[]", now - 1000 + j, now - 1000 + j),
            )
        for k in range(5):
            cp_id = str(uuid.uuid4())
            cp_event = str(uuid.uuid4())
            content = f"Summary: Checkpoint {k} for scale project.\nOpen tasks:\n- Finish scalability pass {k}\nVerification: {count} records stored."
            blob = zlib.compress(content.encode("utf-8"), 3)
            conn.execute(
                "INSERT INTO events (id, project_id, session_id, agent_id, scope, event_type, kind, tags, summary, extra, search_text, content_zlib, content_sha256, symbol_fingerprint, symbols, raw_bytes, stored_bytes, memory_type, importance, status, updated_at, created_at) VALUES (?, ?, ?, ?, 'shared', 'checkpoint', 'text', '[\"checkpoint\"]', ?, '{}', ?, ?, ?, '', '[]', ?, ?, 'checkpoint', 0.8, 'active', ?, ?)",
                (cp_event, PROJECT, f"session-{k:05d}", "freebuff", f"Checkpoint {k}: scalability state", content, blob, hashlib.sha256(content.encode("utf-8")).hexdigest(), len(content.encode("utf-8")), len(blob), now - 500 + k, now - 500 + k),
            )
            conn.execute(
                "INSERT INTO checkpoints (id, project_id, session_id, agent_id, summary, plan, state, content_event_id, parent_id, created_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (cp_id, PROJECT, f"session-{k:05d}", "freebuff", f"Checkpoint {k}: scalability state", f"1. Finish scalability pass {k}\n2. Review benchmark output", json.dumps({"open_tasks": [f"Finish scalability pass {k}"], "next_action": "review benchmark", "verification": "benchmark recorded"}), cp_event, None, now - 500 + k),
            )
    return round(time.perf_counter() - started, 3)


def run_worker(size: int, work_dir: Path) -> dict:
    from fracktal import intelligence
    from fracktal.session import start_session
    from fracktal.store import FracktalStore

    db_path = work_dir / f"scale_{size}.sqlite"
    for suffix in ("", "-wal", "-shm"):
        p = Path(str(db_path) + suffix)
        if p.exists():
            p.unlink()
    store = FracktalStore(db_path=db_path, enable_embeddings=False)
    t0 = time.perf_counter()
    seed_seconds = bulk_seed(store, size)
    gc.collect()

    queries = ["batched retrieval latency", "failed automatic LAN sync", "constraint loopback desktop", "unique_12345", "checkpoint scalability state"]
    search_times = []
    search_hits = []
    for q in queries * 2:
        t = time.perf_counter()
        results = store.search_memories(q, limit=10, project_id=PROJECT)
        search_times.append(ms(t))
        search_hits.append(len(results))
    search_sorted = sorted(search_times)

    t = time.perf_counter()
    standard = store.build_context(PROJECT, query="batched retrieval and constraints", token_budget=1500, record_stat=False)
    standard_ms = ms(t)
    t = time.perf_counter()
    fractal = intelligence.inspect_context(store, PROJECT, query="batched retrieval and constraints", token_budget=1500, mode="expanded", include_conventional=False)
    fractal_ctx_ms = ms(t)
    t = time.perf_counter()
    session_pack = start_session(store, project_id=PROJECT, agent_id="freebuff", query="batched retrieval and constraints", token_budget=1500)
    session_ms = ms(t)
    t = time.perf_counter()
    atlas = intelligence.build_atlas(store, project_id=PROJECT, max_nodes=600, max_events=400)
    atlas_ms = ms(t)
    t = time.perf_counter()
    sessions = intelligence.list_sessions(store, project_id=PROJECT, limit=100)
    sessions_ms = ms(t)
    t = time.perf_counter()
    latest_cp = store.list_checkpoints(PROJECT, limit=1)
    preview = intelligence.preview_restore(store, latest_cp[0]["id"])
    preview_ms = ms(t)
    t = time.perf_counter()
    health = store.memory_health(project_id=PROJECT)
    health_ms = ms(t)
    t = time.perf_counter()
    retention = store.apply_retention(project_id=PROJECT, dry_run=True)
    retention_ms = ms(t)
    # A bounded page of memories, as the desktop uses for pagination.
    rss_before_full_export_mb = round(resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024.0, 1)
    t = time.perf_counter()
    page = store.export_memories(project_id=PROJECT)
    export_all_ms = ms(t)
    page_len = len(page.get("records") or [])

    with store._read() as conn:
        event_count = conn.execute("SELECT COUNT(*) FROM events WHERE project_id = ?", (PROJECT,)).fetchone()[0]
    db_bytes = db_path.stat().st_size if db_path.exists() else 0
    wal_bytes = Path(str(db_path) + "-wal").stat().st_size if Path(str(db_path) + "-wal").exists() else 0
    peak_rss_mb = round(resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024.0, 1)
    total_seconds = round(time.perf_counter() - t0, 2)
    result = {
        "requested_memories": size,
        "stored_events_total": event_count,
        "seed_seconds": seed_seconds,
        "seed_records_per_second": round(size / seed_seconds, 1) if seed_seconds else None,
        "search": {
            "queries": len(search_times), "latency_ms": search_times,
            "median_ms": round(search_sorted[len(search_sorted) // 2], 2),
            "p95_ms": round(search_sorted[max(0, int(len(search_sorted) * 0.95) - 1)], 2),
            "hits": search_hits,
        },
        "context_standard": {"latency_ms": standard_ms, "used_tokens": standard.get("used_tokens"), "items": len(standard.get("items") or [])},
        "context_fractal": {"latency_ms": fractal_ctx_ms, "used_tokens": fractal["fractal"]["used_tokens"], "items": len(fractal["fractal"]["items"]), "latency_reported_ms": fractal["fractal"]["latency_ms"]},
        "session_restoration": {"latency_ms": session_ms, "used_tokens": session_pack.get("used_tokens"), "has_checkpoint_section": "checkpoint" in (session_pack.get("sections") or {})},
        "atlas": {"latency_ms": atlas_ms, "nodes_returned": len(atlas["nodes"]), "edges_returned": len(atlas["edges"]), "truncated": atlas["truncated"], "counts": atlas["counts"]},
        "sessions": {"latency_ms": sessions_ms, "returned": len(sessions)},
        "checkpoint_preview": {"latency_ms": preview_ms, "is_latest": preview["is_latest"], "records_after_count": preview["records_after"]["count"]},
        "background_maintenance": {
            "memory_health_latency_ms": health_ms,
            "retention_dry_run_latency_ms": retention_ms,
            "retention_candidate_count": retention.get("candidate_count", retention.get("candidates", 0) if isinstance(retention, dict) else 0),
        },
        "pagination_note": "export_all_ms measures the full legacy export endpoint once for reference; the desktop Memories UI uses limit/offset pages, and Atlas is bounded by max_nodes.",
        "export_all_latency_ms": export_all_ms,
        "export_records": page_len,
        "storage": {"db_bytes": db_bytes, "wal_bytes": wal_bytes, "total_bytes": db_bytes + wal_bytes},
        "memory": {
            "peak_rss_mb_before_full_history_export": rss_before_full_export_mb,
            "peak_rss_mb": peak_rss_mb,
            "note": "peak_rss_mb includes the optional full-history JSON export. Interactive operations (search, context, session, Atlas, health, retention) ran before it and stay near the first value.",
        },
        "total_seconds": total_seconds,
    }
    return result


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--sizes", default="1000,10000,100000")
    parser.add_argument("--work-dir", default="/tmp/fracktal_scale_phase15")
    parser.add_argument("--out", default=str(ROOT / "docs" / "beta" / "performance_scalability.json"))
    parser.add_argument("--worker", action="store_true")
    parser.add_argument("--size", type=int, default=0)
    args = parser.parse_args()
    work_dir = Path(args.work_dir)
    work_dir.mkdir(parents=True, exist_ok=True)
    if args.worker:
        result = run_worker(args.size, work_dir)
        print(json.dumps(result))
        return 0
    sizes = [int(s) for s in args.sizes.split(",") if s.strip()]
    results = []
    for size in sizes:
        print(f"Running scale worker for {size:,} memories ...", flush=True)
        proc = subprocess.run(
            [sys.executable, str(Path(__file__).resolve()), "--worker", "--size", str(size), "--work-dir", str(work_dir)],
            cwd=str(ROOT), capture_output=True, text=True, timeout=280,
        )
        if proc.returncode != 0:
            print(proc.stdout[-2000:])
            print(proc.stderr[-3000:], file=sys.stderr)
            return 1
        line = proc.stdout.strip().splitlines()[-1]
        data = json.loads(line)
        results.append(data)
        print(f"  done: seed {data['seed_seconds']}s, search median {data['search']['median_ms']} ms, atlas {data['atlas']['latency_ms']} ms, RSS {data['memory']['peak_rss_mb']} MB", flush=True)
        # Keep disk use bounded: remove the large database after measuring it.
        for suffix in ("", "-wal", "-shm"):
            p = Path(str(work_dir / f"scale_{size}.sqlite") + suffix)
            if p.exists():
                p.unlink()
    report = {
        "benchmark": "Phase 15 scalability",
        "machine": {"platform": sys.platform, "python": sys.version.split()[0], "cpu_count": os.cpu_count()},
        "note": "Synthetic representative project. Each size ran in a fresh subprocess. Token counts are Fracktal estimates, not provider token usage. Atlas output is bounded by max_nodes/max_events. Full-history features such as compaction/fractal archive were not run at 100k because records are stored inline in this benchmark.",
        "results": results,
        "generated_at": time.time(),
    }
    out_path = Path(args.out)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(report, indent=2), encoding="utf-8")
    print("Wrote", out_path)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
