#!/usr/bin/env python3
"""Phase 16 performance benchmark.

Measures the optimized store at 1,000 / 10,000 / 100,000 physically stored
records. Each size is seeded in one subprocess and measured in a fresh
subprocess, so memory numbers are not cumulative.

For every metric it reports cold-cache and warm-cache latencies with
min / median / p95 / p99 / max, plus peak RSS. Cold = retrieval cache cleared
before the call (real SQLite work). Warm = repeated call in the same process
(result cache hit). Streaming export writes to a temporary file and measures
peak RSS before and after.

Usage:
    .venv/bin/python benchmarks/phase16_perf.py --sizes 1000,10000,100000
Output: docs/beta/phase16_performance.json
"""
from __future__ import annotations

import argparse
import gc
import json
import os
import platform
import resource
import shutil
import statistics
import subprocess
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

PROJECT = "scale-project"
DEFAULT_OUT = ROOT / "docs" / "beta" / "phase16_performance.json"
BASELINE = ROOT / "docs" / "beta" / "performance_scalability.json"
QUERIES = [
    "batched retrieval latency",
    "failed automatic LAN sync",
    "constraint loopback desktop",
    "unique_12345",
    "checkpoint scalability state",
    "latency",
]


def summary_ms(values):
    values = sorted(float(v) for v in values if v is not None)
    if not values:
        return {"count": 0}
    def pct(p):
        if len(values) == 1:
            return values[0]
        index = min(len(values) - 1, max(0, int(round((p / 100.0) * (len(values) - 1)))))
        return values[index]
    return {
        "count": len(values),
        "min_ms": round(values[0], 2),
        "median_ms": round(statistics.median(values), 2),
        "p95_ms": round(pct(95), 2),
        "p99_ms": round(pct(99), 2),
        "max_ms": round(values[-1], 2),
        "mean_ms": round(statistics.fmean(values), 2),
    }


def rss_mb() -> float:
    return round(resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024.0, 1)


def seed_worker(size: int, work_dir: Path) -> None:
    from benchmarks.scale_phase15 import bulk_seed
    from fracktal.store import FracktalStore

    db = work_dir / f"perf_{size}.sqlite"
    for suffix in ("", "-wal", "-shm"):
        path = Path(str(db) + suffix)
        if path.exists():
            path.unlink()
    store = FracktalStore(db_path=db, enable_embeddings=False)
    started = time.perf_counter()
    seed_seconds = bulk_seed(store, size)
    store.close()
    print(json.dumps({
        "size": size,
        "seed_seconds": seed_seconds,
        "wall_seconds": round(time.perf_counter() - started, 2),
        "db_bytes": db.stat().st_size,
    }))


def measure_worker(size: int, work_dir: Path) -> None:
    from fracktal import intelligence
    from fracktal.context import build_fractal_context
    from fracktal.lifecycle import write_export_json
    from fracktal.session import start_session
    from fracktal.store import FracktalStore

    db = work_dir / f"perf_{size}.sqlite"
    result = {"size": size, "python": platform.python_version(), "platform": platform.platform()}
    started_open = time.perf_counter()
    store = FracktalStore(db_path=db, enable_embeddings=False)
    result["open_ms"] = round((time.perf_counter() - started_open) * 1000.0, 2)
    gc.collect()
    result["rss_after_open_mb"] = rss_mb()

    def timed(fn):
        t0 = time.perf_counter()
        value = fn()
        return value, round((time.perf_counter() - t0) * 1000.0, 2)

    # Search: cold (cache cleared) and warm (cache kept) samples.
    cold_times, warm_times, hit_counts = [], [], []
    per_query = {}
    warmup = store.search_memories(QUERIES[0], limit=10)
    store.clear_cache()
    for query in QUERIES:
        q_cold, q_warm = [], []
        for _ in range(5):
            store.clear_cache()
            res, ms = timed(lambda q=query: store.search_memories(q, limit=10))
            q_cold.append(ms)
            res2, ms2 = timed(lambda q=query: store.search_memories(q, limit=10))
            q_warm.append(ms2)
        per_query[query] = {"hits": len(res), "cold": summary_ms(q_cold), "warm": summary_ms(q_warm)}
        cold_times.extend(q_cold)
        warm_times.extend(q_warm)
    result["search"] = {
        "limit": 10,
        "cold_cache": summary_ms(cold_times),
        "warm_cache": summary_ms(warm_times),
        "per_query": per_query,
        "cache": store.cache_stats(),
    }

    # Context/session metrics: cold (cache cleared) and warm (cached).
    def context_metrics(label, fn):
        cold, warm = [], []
        for _ in range(3):
            store.clear_cache()
            _, ms = timed(fn)
            cold.append(ms)
            _, ms = timed(fn)
            warm.append(ms)
        return {"cold_cache": summary_ms(cold), "warm_cache": summary_ms(warm)}

    result["standard_context"] = context_metrics(
        "standard_context",
        lambda: store.build_context(PROJECT, query=QUERIES[0], token_budget=1500),
    )
    result["fractal_context"] = context_metrics(
        "fractal_context",
        lambda: build_fractal_context(store, PROJECT, query=QUERIES[0], token_budget=1500),
    )
    result["session_restore"] = context_metrics(
        "session_restore",
        lambda: start_session(store, project_id=PROJECT, query=QUERIES[0]),
    )
    _, atlas_ms = timed(lambda: intelligence.build_atlas(store, project_id=PROJECT))
    result["atlas"] = {"cold_ms": atlas_ms}

    # Memory health: cold (cache row removed) and warm (persistent cache hit).
    with store._telemetry_write() as conn:
        conn.execute("DELETE FROM memory_health_cache")
    health_cold, ms_cold = timed(lambda: store.memory_health(project_id=PROJECT))
    health_warm, ms_warm = timed(lambda: store.memory_health(project_id=PROJECT))
    _, retention_ms = timed(lambda: store.apply_retention(project_id=PROJECT, dry_run=True))
    result["memory_health"] = {
        "cold_ms": ms_cold,
        "warm_ms": ms_warm,
        "health_score": health_cold["health_score"],
        "cached_flag_on_second_call": health_warm["cached"],
    }
    result["retention_dry_run_ms"] = retention_ms

    gc.collect()
    result["rss_interactive_mb"] = rss_mb()

    # Bounded streaming export; peak RSS must not grow with record count.
    rss_before = rss_mb()
    fd, tmp_path = tempfile.mkstemp(prefix="fracktal-phase16-export-", suffix=".json")
    os.close(fd)
    try:
        with open(tmp_path, "w", encoding="utf-8") as handle:
            t0 = time.perf_counter()
            count = write_export_json(store, handle)
            export_ms = round((time.perf_counter() - t0) * 1000.0, 2)
        export_bytes = os.path.getsize(tmp_path)
    finally:
        try:
            os.unlink(tmp_path)
        except OSError:
            pass
    result["streaming_export"] = {
        "records": count,
        "ms": export_ms,
        "bytes": export_bytes,
        "rss_before_mb": rss_before,
        "rss_peak_after_mb": rss_mb(),
        "rss_delta_mb": round(rss_mb() - rss_before, 1),
    }
    result["db_bytes"] = db.stat().st_size
    result["db_mb"] = round(result["db_bytes"] / 1048576.0, 1)
    store.close()
    print("P16_RESULT " + json.dumps(result))


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--sizes", default="1000,10000,100000")
    parser.add_argument("--out", default=str(DEFAULT_OUT))
    parser.add_argument("--work-dir", default="/tmp/fracktal_phase16_perf")
    parser.add_argument("--worker", choices=("seed", "measure"))
    parser.add_argument("--size", type=int)
    args = parser.parse_args()
    work = Path(args.work_dir)
    work.mkdir(parents=True, exist_ok=True)
    if args.worker == "seed":
        seed_worker(args.size, work)
        return 0
    if args.worker == "measure":
        measure_worker(args.size, work)
        return 0

    sizes = [int(s) for s in args.sizes.split(",") if s.strip()]
    py = sys.executable
    out_data = {
        "phase": "Phase 16",
        "methodology": (
            "Each size is seeded in its own subprocess and measured in a fresh subprocess. "
            "Cold cache = retrieval cache cleared before the call (real SQLite work). "
            "Warm cache = repeated identical call in the same process (in-process result cache, "
            "or persistent memory health cache for health). Memory health cold deletes the "
            "cache row first. Streaming export writes the full fracktal-export JSON to a "
            "temporary file in 500-row keyset batches. All numbers are measured on this machine."
        ),
        "machine": {
            "platform": platform.platform(),
            "cpu_count": os.cpu_count(),
            "python": platform.python_version(),
            "rss_mb_of_benchmark_driver": rss_mb(),
        },
        "queries": QUERIES,
        "sizes": {},
    }
    if BASELINE.exists():
        try:
            out_data["phase15_baseline_file"] = str(BASELINE.relative_to(ROOT))
            baseline = json.loads(BASELINE.read_text(encoding="utf-8"))
            out_data["phase15_baseline_available"] = True
            out_data["phase15_baseline_sizes"] = sorted(
                str(k) for k in ((baseline.get("sizes") or baseline.get("results") or {}).keys())
            )
        except Exception:
            out_data["phase15_baseline_available"] = False
    for size in sizes:
        print(f"=== seeding {size} ===", flush=True)
        seed = subprocess.run(
            [py, str(Path(__file__).resolve()), "--worker", "seed", "--size", str(size), "--work-dir", str(work)],
            cwd=str(ROOT), capture_output=True, text=True, timeout=900,
        )
        if seed.returncode != 0:
            print(seed.stdout[-2000:], seed.stderr[-2000:], flush=True)
            out_data["sizes"][str(size)] = {"status": "seed_failed", "stderr": seed.stderr[-1000:]}
            continue
        seed_info = json.loads(seed.stdout.strip().splitlines()[-1])
        print(f"=== measuring {size} ===", flush=True)
        measured = subprocess.run(
            [py, str(Path(__file__).resolve()), "--worker", "measure", "--size", str(size), "--work-dir", str(work)],
            cwd=str(ROOT), capture_output=True, text=True, timeout=900,
        )
        if measured.returncode != 0:
            print(measured.stdout[-2000:], measured.stderr[-2000:], flush=True)
            out_data["sizes"][str(size)] = {"status": "measure_failed", "seed": seed_info, "stderr": measured.stderr[-1000:]}
            continue
        line = next((l for l in measured.stdout.splitlines() if l.startswith("P16_RESULT ")), None)
        if line is None:
            out_data["sizes"][str(size)] = {"status": "no_result", "stdout": measured.stdout[-1000:]}
            continue
        worker = json.loads(line[len("P16_RESULT "):])
        worker["status"] = "completed"
        worker["seed"] = seed_info
        out_data["sizes"][str(size)] = worker
        print(f"=== done {size} ===", flush=True)
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    tmp = out.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(out_data, indent=2), encoding="utf-8")
    os.replace(tmp, out)
    print(f"Wrote {out}", flush=True)
    # Remove seeded DBs to keep /tmp small.
    for size in sizes:
        for suffix in ("", "-wal", "-shm"):
            path = work / f"perf_{size}.sqlite{suffix}"
            if path.exists():
                path.unlink()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
