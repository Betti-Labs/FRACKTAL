#!/usr/bin/env python3
"""Measure interactive context-retrieval latency on a representative project.

Uses the same 12-session validation workload as benchmarks/validation.py and
reports median / p95 / min / max latency for:
  * build_context (800 and 1500 token budgets)
  * build_fractal_context (expanded and outline, 1500 budget)
  * session_start (with a focused query and without)

Numbers are local measurements on the build machine. They are not agent
task results.

    python benchmarks/interactive_perf.py [--iterations 30]
"""

from __future__ import annotations

import argparse
import json
import statistics
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "benchmarks"))

import validation  # noqa: E402
from fracktal import codec  # noqa: E402

QUERY = "Why is the login refresh token test failing and which file and code changed?"
WARMUP = 3


def percentile(values, p):
    ordered = sorted(values)
    index = max(0, min(len(ordered) - 1, int(round((p / 100.0) * (len(ordered) - 1)))))
    return ordered[index]


def measure(fn, iterations):
    for _ in range(WARMUP):
        fn()
    times = []
    for _ in range(iterations):
        start = time.perf_counter()
        result = fn()
        times.append((time.perf_counter() - start) * 1000.0)
    return {
        "iterations": iterations,
        "median_ms": round(statistics.median(times), 2),
        "p95_ms": round(percentile(times, 95), 2),
        "min_ms": round(min(times), 2),
        "max_ms": round(max(times), 2),
        "last_result": result,
    }


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--iterations", type=int, default=30)
    parser.add_argument("--output", default=str(ROOT / "docs" / "beta" / "interactive_perf_results.json"))
    args = parser.parse_args()

    events = validation.build_workload()
    work = Path(tempfile.mkdtemp(prefix="fracktal_perf_"))
    db_path = work / "perf.db"
    info = validation.build_new_store(events, db_path, enable_embeddings=False)
    store = info.pop("store")
    project = validation.PROJECT_ID
    full_history_tokens = sum(codec.estimate_tokens(ev.content) for ev in events)

    results = {"workload": {"events": len(events), "sessions": 12, "full_history_token_estimate": full_history_tokens}, "query": QUERY}

    def record(name, fn, summary_fn):
        data = measure(fn, args.iterations)
        result = data.pop("last_result")
        data["summary"] = summary_fn(result)
        results[name] = data
        print(f"{name}: median={data['median_ms']} ms p95={data['p95_ms']} ms  {data['summary']}")

    record(
        "build_context_800",
        lambda: store.build_context(project, query=QUERY, token_budget=800),
        lambda r: {"used_tokens": r["used_tokens"], "included_items": len(r.get("included_ids", []))},
    )
    record(
        "build_context_1500",
        lambda: store.build_context(project, query=QUERY, token_budget=1500),
        lambda r: {"used_tokens": r["used_tokens"], "included_items": len(r.get("included_ids", []))},
    )
    record(
        "build_fractal_context_1500",
        lambda: store.build_fractal_context(project, query=QUERY, token_budget=1500),
        lambda r: {
            "used_tokens": r["used_tokens"],
            "included_items": len(r.get("included_ids", [])),
            "full_items": r["counts"]["full_items"],
            "references": r["counts"]["references"],
        },
    )
    record(
        "build_fractal_context_outline_1500",
        lambda: store.build_fractal_context(project, query=QUERY, token_budget=1500, mode="outline"),
        lambda r: {"used_tokens": r["used_tokens"], "included_items": len(r.get("included_ids", []))},
    )
    record(
        "session_start_with_query",
        lambda: store.session_start(project, query=QUERY, token_budget=1500, agent_id="claude_code"),
        lambda r: {
            "used_tokens": r["used_tokens"],
            "counts": r["counts"],
            "context_builder": "fractal (default config)",
        },
    )
    record(
        "session_start_no_query",
        lambda: store.session_start(project, token_budget=1500, agent_id="claude_code"),
        lambda r: {"used_tokens": r["used_tokens"], "counts": r["counts"]},
    )

    results["environment"] = {
        "python": sys.version.split()[0],
        "platform": sys.platform,
        "store": "SQLite WAL, synchronous=FULL",
        "measurement": "wall-clock perf_counter around the public store call; includes durability writes",
    }
    results["note"] = (
        "Local latency measurements only. Token values are Fracktal estimates (ceil(chars/4)), "
        "not measured end-to-end agent token savings."
    )
    output = Path(args.output)
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(results, indent=2) + "\n", encoding="utf-8")
    print("Wrote", output)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
