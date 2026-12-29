#!/usr/bin/env python3
"""Phase 16 stress campaign orchestrator.

Runs the safe bounded default campaign and merges every section into
``docs/beta/stress_phase16.json``:

1. Record scale (100,000 and 1,000,000 physically stored records)
2. Simulated client concurrency (1 ... 1,000 clients, mixed workload)
3. Sustained mixed operations (short preliminary soak; full 72h command below)
4. Failure injection (quick mode)

Full 72-hour soak (run separately, resumable):
  python benchmarks/stress_phase16/soak_phase16.py --hours 72 \\
      --state-file /tmp/fracktal_stress_phase16/soak_72h_state.json \\
      --db /tmp/fracktal_stress_phase16/soak_72h.sqlite --resume

Usage:
  python benchmarks/stress_phase16/run_phase16_campaign.py
  python benchmarks/stress_phase16/run_phase16_campaign.py --scale-records 100000 --skip-soak
"""
from __future__ import annotations

import argparse
import json
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
HERE = Path(__file__).resolve().parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

from common import atomic_write_json, load_json, preflight  # noqa: E402

DEFAULT_OUT = ROOT / "docs" / "beta" / "stress_phase16.json"
WORK = "/tmp/fracktal_stress_phase16"


def run_step(name: str, command: list, timeout: int, out_file: Path) -> dict:
    print(f"\n=== campaign step: {name} ===", flush=True)
    started = time.time()
    try:
        proc = subprocess.run(command, cwd=str(ROOT), capture_output=True, text=True, timeout=timeout)
        code = proc.returncode
        stdout_tail = proc.stdout[-2500:]
        stderr_tail = proc.stderr[-1500:]
    except subprocess.TimeoutExpired as exc:
        code = -9
        stdout_tail = (exc.stdout or "")[-2500:] if isinstance(exc.stdout, str) else ""
        stderr_tail = "timeout"
    print(stdout_tail, flush=True)
    if code != 0:
        print(stderr_tail, flush=True)
    data = load_json(out_file, {}) or {}
    data.setdefault("campaign_runs", []).append({
        "step": name, "command": command, "returncode": code,
        "seconds": round(time.time() - started, 1), "stdout_tail": stdout_tail,
        "stderr_tail": stderr_tail,
    })
    atomic_write_json(out_file, data)
    return {"step": name, "returncode": code, "seconds": round(time.time() - started, 1)}


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--out", default=str(DEFAULT_OUT))
    parser.add_argument("--work-dir", default=WORK)
    parser.add_argument("--scale-records", default="100000,1000000")
    parser.add_argument("--concurrency-clients", default="1,10,50,100,500,1000")
    parser.add_argument("--concurrency-seconds", type=float, default=6.0)
    parser.add_argument("--soak-minutes", type=float, default=1.0)
    parser.add_argument("--failure-cycles", type=int, default=12)
    parser.add_argument("--failure-mutations", type=int, default=60)
    parser.add_argument("--quick", action="store_true")
    parser.add_argument("--skip-scale", action="store_true")
    parser.add_argument("--skip-concurrency", action="store_true")
    parser.add_argument("--skip-soak", action="store_true")
    parser.add_argument("--skip-failure", action="store_true")
    args = parser.parse_args()

    out = Path(args.out)
    work = Path(args.work_dir)
    work.mkdir(parents=True, exist_ok=True)
    # Fresh campaign metadata, preserving the file as the single campaign output.
    base = load_json(out, {}) or {}
    base["campaign"] = "Fracktal Phase 16 extreme stress testing"
    base["machine"] = preflight(work)
    base["methodology"] = (
        "Isolated SQLite databases under /tmp. Physical record counts verified with SELECT COUNT(*). "
        "Simulated clients are worker threads calling the real Store API (not LLM agents). "
        "Failure injection is bounded; disk exhaustion uses SQLite max_page_count and low memory uses RLIMIT_AS. "
        "Extreme targets (10M/100M/1B records, 72h soak) require explicit commands and sufficient hardware."
    )
    base["started_at"] = time.time()
    base["command"] = " ".join([sys.executable, str(Path(__file__).resolve())] + sys.argv[1:])
    base["campaign_runs"] = []
    base.setdefault("sections", {})
    atomic_write_json(out, base)

    py = sys.executable
    steps = []
    if not args.skip_scale:
        records = "100000" if args.quick else args.scale_records
        steps.append(("scale", [
            py, str(HERE / "scale_phase16.py"), "--records", records,
            "--work-dir", str(work / "scale"), "--out", str(out),
        ], 1200))
    if not args.skip_concurrency:
        clients = "1,10,50,100" if args.quick else args.concurrency_clients
        steps.append(("concurrency", [
            py, str(HERE / "concurrency_phase16.py"), "--clients", clients, "--modes", "mixed",
            "--max-seconds-per-level", str(args.concurrency_seconds),
            "--work-dir", str(work / "concurrency"), "--out", str(out),
        ], 900))
    if not args.skip_soak:
        minutes = 0.25 if args.quick else args.soak_minutes
        steps.append(("soak", [
            py, str(HERE / "soak_phase16.py"), "--minutes", str(minutes),
            "--state-file", str(work / "soak_state.json"), "--cancel-file", str(work / "soak.cancel"),
            "--work-dir", str(work / "soak"), "--out", str(out),
        ], int(minutes * 60) + 180))
    if not args.skip_failure:
        failure_cmd = [
            py, str(HERE / "failure_phase16.py"),
            "--crash-cycles", str(4 if args.quick else args.failure_cycles),
            "--archive-mutations", str(30 if args.quick else args.failure_mutations),
            "--work-dir", str(work / "failure"), "--out", str(out),
        ]
        if args.quick:
            failure_cmd.append("--quick")
        steps.append(("failure_injection", failure_cmd, 600))

    results = []
    for name, command, timeout in steps:
        results.append(run_step(name, command, timeout, out))
    final = load_json(out, {}) or {}
    final["finished_at"] = time.time()
    final["steps"] = results
    final["all_steps_ok"] = all(r["returncode"] == 0 for r in results)
    atomic_write_json(out, final)
    print("\n=== campaign summary ===", flush=True)
    for r in results:
        print(f"  {r['step']}: rc={r['returncode']} {r['seconds']}s", flush=True)
    print(f"Wrote {out}", flush=True)
    return 0 if final["all_steps_ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
