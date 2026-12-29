#!/usr/bin/env python3
"""Phase 16 record-scale runner (physically stored records).

Each size runs in isolated subprocesses:
1. ``--mode seed`` writes the records with raw batched SQL (physically stored
   rows in SQLite + FTS) and commits in bounded chunks.
2. ``--mode measure`` opens the finished database in a fresh process and
   measures real operations, storage bytes and process RSS.

Sizes above 2,000,000 require ``--allow-large``. A disk estimate check runs
before any seeding: if the expected database does not fit with the free-disk
reserve, the size is skipped and the limiting factor is recorded instead of
filling the host disk.

Usage:
  python benchmarks/stress_phase16/scale_phase16.py --records 100000
  python benchmarks/stress_phase16/scale_phase16.py --records 100000,1000000
"""
from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
if str(Path(__file__).resolve().parent) not in sys.path:
    sys.path.insert(0, str(Path(__file__).resolve().parent))

from common import (  # noqa: E402
    DEFAULT_PROJECTS, atomic_write_json, bulk_seed, check_limits, db_total_bytes, estimate_db_bytes,
    latency_summary, load_json, merge_results, peak_rss_mb, physical_count, preflight, remove_db,
    rss_mb,
)

SEED = 1600
DEFAULT_OUT = ROOT / "docs" / "beta" / "stress_phase16.json"
QUERIES = [
    "batched retrieval latency",
    "failed automatic LAN sync",
    "constraint loopback desktop",
    "memory health analysis",
    "fractal context reconstruction",
    "checkpoint recovery",
    "cross-machine transfer conflict",
    "cache invalidation generation",
    "streaming export memory",
]


def _marker_for(index: int) -> str:
    import random

    from common import make_record

    return make_record(index, random.Random(SEED * 1_000_003 + index), now=0.0)["marker"]


def run_seed(records: int, db_path: Path, seed: int) -> dict:
    from fracktal.store import FracktalStore

    remove_db(db_path)
    store = FracktalStore(db_path=db_path, enable_embeddings=False)
    started = time.perf_counter()
    inserted = bulk_seed(store, records, seed=seed)
    elapsed = time.perf_counter() - started
    count = physical_count(store)
    return {
        "inserted": inserted,
        "physical_count": count,
        "seed_seconds": round(elapsed, 3),
        "records_per_second": round(count / elapsed, 1) if elapsed > 0 else None,
        "db_bytes_after_seed": db_total_bytes(db_path),
    }


def run_measure(records: int, db_path: Path, out_path: Path) -> dict:
    from fracktal import intelligence
    from fracktal.session import start_session
    from fracktal.store import FracktalStore

    store = FracktalStore(db_path=db_path, enable_embeddings=False)
    started = time.perf_counter()
    progress: dict = {"records": records, "steps": {}, "status": "measuring"}

    def mark(step: str, ms: float) -> None:
        progress["steps"][step] = round(ms, 3)
        try:
            if out_path:
                out_path.write_text(json.dumps(progress), encoding="utf-8")
        except OSError:
            pass
        print(f"[measure] {records:,} {step}: {ms:.1f} ms", file=sys.stderr, flush=True)

    t0 = time.perf_counter()
    count = physical_count(store)
    mark("physical_count", (time.perf_counter() - t0) * 1000.0)
    if count != records:
        return {"requested_records": records, "physical_count": count, "status": "count_mismatch"}
    project = DEFAULT_PROJECTS[0]
    rss_before = rss_mb()

    def timed(fn):
        t0 = time.perf_counter()
        result = fn()
        return (time.perf_counter() - t0) * 1000.0, result

    # Cold process first calls, then warm repeats.
    marker = _marker_for(max(0, records - 7))
    all_queries = QUERIES + [marker]
    cold_search_ms, first_hits = timed(lambda: store.search_memories(all_queries[0], limit=10, project_id=None))
    mark("search_cold_first", cold_search_ms)
    search_times = []
    hit_counts = []
    for idx_q, q in enumerate(all_queries):
        ms, res = timed(lambda q=q: store.search_memories(q, limit=10, project_id=None))
        search_times.append(round(ms, 3))
        hit_counts.append(len(res))
        mark(f"search_{idx_q}", ms)
    # Project-scoped search warm.
    project_search_times = []
    for q in QUERIES:
        ms, _ = timed(lambda q=q: store.search_memories(q, limit=10, project_id=project))
        project_search_times.append(round(ms, 3))

    cold_ctx_ms, ctx = timed(
        lambda: store.build_context(project, query="batched retrieval and constraints", token_budget=1500, record_stat=False)
    )
    mark("context_standard_cold", cold_ctx_ms)
    warm_ctx = []
    for idx_c in range(3):
        ms, ctx = timed(
            lambda: store.build_context(project, query="batched retrieval and constraints", token_budget=1500, record_stat=False)
        )
        warm_ctx.append(round(ms, 3))
        mark(f"context_standard_warm_{idx_c}", ms)

    cold_fractal_ms, fractal = timed(
        lambda: intelligence.inspect_context(
            store, project, query="batched retrieval and constraints", token_budget=1500,
            mode="expanded", include_conventional=False,
        )
    )
    mark("context_fractal_cold", cold_fractal_ms)
    warm_fractal = []
    for idx_f in range(3):
        ms, fractal = timed(
            lambda: intelligence.inspect_context(
                store, project, query="batched retrieval and constraints", token_budget=1500,
                mode="expanded", include_conventional=False,
            )
        )
        warm_fractal.append(round(ms, 3))
        mark(f"context_fractal_warm_{idx_f}", ms)

    cold_session_ms, session_pack = timed(
        lambda: start_session(
            store, project_id=project, agent_id="freebuff",
            query="batched retrieval and constraints", token_budget=1500, config={},
        )
    )
    mark("session_cold", cold_session_ms)
    warm_session = []
    for idx_s in range(2):
        ms, session_pack = timed(
            lambda: start_session(
                store, project_id=project, agent_id="freebuff",
                query="batched retrieval and constraints", token_budget=1500, config={},
            )
        )
        warm_session.append(round(ms, 3))
        mark(f"session_warm_{idx_s}", ms)

    cold_atlas_ms, atlas = timed(lambda: intelligence.build_atlas(store, project_id=project, max_nodes=600, max_events=400))
    mark("atlas", cold_atlas_ms)
    cold_health_ms, health = timed(lambda: store.memory_health(project_id=project))
    mark("memory_health", cold_health_ms)
    cold_retention_ms, retention = timed(lambda: store.apply_retention(project_id=project, dry_run=True))
    mark("retention_dry_run", cold_retention_ms)
    rss_after_ops = rss_mb()
    peak_rss = peak_rss_mb()

    # Streaming vs full export note: avoid materialising the full export for
    # large sizes unless requested. Report only what ran.
    db_bytes = db_total_bytes(db_path)
    result = {
        "requested_records": records,
        "physical_count": count,
        "status": "completed",
        "project_count": len(DEFAULT_PROJECTS),
        "seed": {"seed": SEED, "note": "Diverse deterministic records: notes, constraints, failed approaches, plans, decisions, code diffs, base64 incompressible payloads and repetitive notes."},
        "search": {
            "scope": "all projects",
            "cold_first_ms": round(cold_search_ms, 3),
            "latency_ms": search_times,
            "summary": latency_summary(search_times),
            "hits": hit_counts,
            "project_scoped_summary": latency_summary(project_search_times),
        },
        "context_standard": {
            "cold_ms": round(cold_ctx_ms, 3),
            "warm_ms": warm_ctx,
            "used_tokens": ctx.get("used_tokens"),
            "items": len(ctx.get("sections", {}).get("relevant", [])) + len(ctx.get("sections", {}).get("recent", [])),
        },
        "context_fractal": {
            "cold_ms": round(cold_fractal_ms, 3),
            "warm_ms": warm_fractal,
            "used_tokens": fractal["fractal"]["used_tokens"],
            "items": len(fractal["fractal"]["items"]),
        },
        "session_restoration": {
            "cold_ms": round(cold_session_ms, 3),
            "warm_ms": warm_session,
            "used_tokens": session_pack.get("used_tokens"),
            "has_checkpoint_section": "latest_checkpoint" in (session_pack.get("sections") or {}),
            "sections": sorted((session_pack.get("sections") or {}).keys()),
        },
        "atlas": {
            "cold_ms": round(cold_atlas_ms, 3),
            "nodes_returned": len(atlas["nodes"]),
            "edges_returned": len(atlas["edges"]),
            "truncated": atlas["truncated"],
            "counts": atlas["counts"],
        },
        "background_maintenance": {
            "memory_health_ms": round(cold_health_ms, 3),
            "health_score": health.get("health_score"),
            "retention_dry_run_ms": round(cold_retention_ms, 3),
            "retention_candidate_count": retention.get("candidate_count"),
        },
        "storage": {
            "db_bytes": db_bytes,
            "db_mb": round(db_bytes / (1024 ** 2), 2),
            "bytes_per_record": round(db_bytes / max(1, count), 1),
        },
        "memory": {
            "rss_mb_before_ops": rss_before,
            "rss_mb_after_ops": rss_after_ops,
            "peak_rss_mb": peak_rss,
        },
        "elapsed_measure_seconds": round(time.perf_counter() - started, 2),
        "machine": preflight(Path(db_path).parent),
    }
    return result


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--records", default="100000", help="Comma-separated physical record counts")
    parser.add_argument("--work-dir", default="/tmp/fracktal_stress_phase16/scale")
    parser.add_argument("--out", default=str(DEFAULT_OUT))
    parser.add_argument("--keep", action="store_true", help="Keep databases after measuring")
    parser.add_argument("--allow-large", action="store_true", help="Allow sizes above 2,000,000 records")
    parser.add_argument("--min-free-disk-mb", type=float, default=1024.0)
    parser.add_argument("--seed-timeout", type=int, default=900)
    parser.add_argument("--measure-timeout", type=int, default=600)
    parser.add_argument("--mode", choices=["orchestrate", "seed", "measure"], default="orchestrate")
    parser.add_argument("--db", default="")
    parser.add_argument("--single-size", type=int, default=0)
    args = parser.parse_args()

    if args.mode == "seed":
        print(json.dumps(run_seed(args.single_size, Path(args.db), SEED)))
        return 0
    if args.mode == "measure":
        print(json.dumps(run_measure(args.single_size, Path(args.db), Path(args.out))))
        return 0

    work = Path(args.work_dir)
    work.mkdir(parents=True, exist_ok=True)
    sizes = [int(x) for x in args.records.split(",") if x.strip()]
    out = Path(args.out)
    current = load_json(out, {}) or {}
    scale_section = (current.get("sections") or {}).get("scale") or {}
    pre = preflight(work, min_free_disk_mb=args.min_free_disk_mb)
    scale_section.setdefault("machine", pre)
    scale_section.setdefault("methodology", (
        "Isolated SQLite DB per size under /tmp. Seed runs in its own subprocess; measurement runs in a fresh "
        "process against the finished database. Search uses mixed diverse data across all projects. Cold = first "
        "call in the fresh process; warm = repeated calls in the same process. Token counts are Fracktal estimates."
    ))
    scale_section["sizes"] = scale_section.get("sizes") or {}
    scale_section["limits"] = {"min_free_disk_mb": args.min_free_disk_mb, "allow_large": args.allow_large}

    for size in sizes:
        print(f"[scale] {size:,} records: preflight ...", flush=True)
        pre = preflight(work, min_free_disk_mb=args.min_free_disk_mb)
        estimate = estimate_db_bytes(size)
        if size > 2_000_000 and not args.allow_large:
            entry = {
                "requested_records": size,
                "status": "skipped_limit",
                "reason": "Sizes above 2,000,000 records require --allow-large and enough free disk.",
                "estimated_db_bytes": estimate,
                "host": pre,
            }
            scale_section["sizes"][str(size)] = entry
            merge_results(out, "scale", scale_section)
            print(f"  skipped: requires --allow-large (estimated {estimate / 1024**3:.2f} GB)", flush=True)
            continue
        usable_free = int((pre["disk_free_mb"] - args.min_free_disk_mb) * 1024 * 1024)
        if estimate * 1.20 > usable_free:
            entry = {
                "requested_records": size,
                "status": "skipped_limit",
                "reason": "Estimated physical database growth exceeds usable free disk with reserve kept.",
                "estimated_db_bytes": estimate,
                "usable_free_bytes": max(0, usable_free),
                "host": pre,
            }
            scale_section["sizes"][str(size)] = entry
            merge_results(out, "scale", scale_section)
            print(f"  skipped: disk limit (estimate {estimate / 1024**3:.2f} GB, usable {max(0, usable_free) / 1024**3:.2f} GB)", flush=True)
            continue

        db_path = work / f"scale_{size}.sqlite"
        print(f"  seeding {size:,} physical records ...", flush=True)
        try:
            proc = subprocess.run(
                [sys.executable, str(Path(__file__).resolve()), "--mode", "seed",
                 "--single-size", str(size), "--db", str(db_path)],
                cwd=str(ROOT), capture_output=True, text=True, timeout=args.seed_timeout,
            )
        except subprocess.TimeoutExpired:
            remove_db(db_path)
            scale_section["sizes"][str(size)] = {"requested_records": size, "status": "seed_timeout"}
            merge_results(out, "scale", scale_section)
            continue
        if proc.returncode != 0:
            scale_section["sizes"][str(size)] = {
                "requested_records": size, "status": "seed_failed",
                "stderr_tail": proc.stderr[-1500:],
            }
            merge_results(out, "scale", scale_section)
            print("  seed failed:", proc.stderr[-500:], flush=True)
            remove_db(db_path)
            continue
        seed_info = json.loads(proc.stdout.strip().splitlines()[-1])
        actual_bytes = db_total_bytes(db_path)
        if actual_bytes > usable_free:
            remove_db(db_path)
            scale_section["sizes"][str(size)] = {
                "requested_records": size, "status": "skipped_limit",
                "reason": "Seed produced a database larger than the safe limit; removed.",
                "db_bytes": actual_bytes,
            }
            merge_results(out, "scale", scale_section)
            continue
        print(f"  seeded {seed_info['physical_count']:,} in {seed_info['seed_seconds']}s ({seed_info['records_per_second']}/s, {actual_bytes/1024**2:.1f} MB); measuring ...", flush=True)
        partial_path = work / f"measure_{size}.json"
        try:
            if partial_path.exists():
                partial_path.unlink()
        except OSError:
            pass
        try:
            mproc = subprocess.run(
                [sys.executable, str(Path(__file__).resolve()), "--mode", "measure",
                 "--single-size", str(size), "--db", str(db_path), "--out", str(partial_path)],
                cwd=str(ROOT), capture_output=True, text=True, timeout=args.measure_timeout,
            )
        except subprocess.TimeoutExpired:
            mproc = None
        if mproc is None or mproc.returncode != 0:
            partial = None
            try:
                if partial_path.exists():
                    partial = json.loads(partial_path.read_text(encoding="utf-8"))
            except (OSError, ValueError):
                partial = None
            entry = {
                "requested_records": size,
                "status": "measure_timeout" if mproc is None else "measure_failed",
                "seed": seed_info,
                "timeout_seconds": args.measure_timeout if mproc is None else None,
                "partial_progress": partial,
                "stderr_tail": (mproc.stderr[-1500:] if mproc is not None else ""),
            }
            print("  measure failed/timeout", flush=True)
        else:
            entry = json.loads(mproc.stdout.strip().splitlines()[-1])
            entry["seed"] = seed_info
            entry["db_bytes_measured_at_end"] = db_total_bytes(db_path)
            print(
                f"  done: search median {entry.get('search', {}).get('summary', {}).get('median_ms')} ms, "
                f"context {entry.get('context_standard', {}).get('cold_ms')} ms, "
                f"fractal {entry.get('context_fractal', {}).get('cold_ms')} ms, "
                f"session {entry.get('session_restoration', {}).get('cold_ms')} ms, "
                f"RSS {entry.get('memory', {}).get('peak_rss_mb')} MB",
                flush=True,
            )
        scale_section["sizes"][str(size)] = entry
        merge_results(out, "scale", scale_section)
        if not args.keep:
            remove_db(db_path)
    scale_section["largest_completed"] = max(
        [int(k) for k, v in scale_section["sizes"].items() if isinstance(v, dict) and v.get("status") == "completed"],
        default=0,
    )
    merge_results(out, "scale", scale_section)
    print("Wrote", out)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
