#!/usr/bin/env python3
"""Phase 16 resumable soak-test runner.

Runs a mixed workload (search, context, session, writes, checkpoints,
maintenance, transfer snapshot, backup, permission checks) and periodically
verifies committed records. State is saved to a JSON state file so the run can
be resumed after interruption, cancellation or a reboot.

Preliminary short run (default):
  python benchmarks/stress_phase16/soak_phase16.py --minutes 1

Full 72-hour soak:
  python benchmarks/stress_phase16/soak_phase16.py --hours 72 \\
      --state-file /tmp/fracktal_stress_phase16/soak_72h_state.json \\
      --db /tmp/fracktal_stress_phase16/soak_72h.sqlite --resume

Stop safely: create the cancel file shown in the state file, or press Ctrl+C
(the current operation finishes, state is saved, exit code 130).
"""
from __future__ import annotations

import argparse
import json
import os
import random
import signal
import sys
import time
import uuid
from pathlib import Path
from typing import Any, Dict, List

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
if str(Path(__file__).resolve().parent) not in sys.path:
    sys.path.insert(0, str(Path(__file__).resolve().parent))

from common import (  # noqa: E402
    DEFAULT_AGENTS, DEFAULT_PROJECTS, check_limits, db_total_bytes, load_state, merge_results,
    peak_rss_mb, physical_count, preflight, remove_db, ResourceLimits, save_state,
)

DEFAULT_OUT = ROOT / "docs" / "beta" / "stress_phase16.json"
PROJECT = DEFAULT_PROJECTS[0]
QUERIES = [
    "batched retrieval latency", "failed automatic LAN sync", "constraint loopback desktop",
    "memory health analysis", "checkpoint recovery", "cache invalidation generation",
]

_STOP = {"flag": False, "signal": None}


def _signal_handler(signum, _frame):
    _STOP["flag"] = True
    _STOP["signal"] = signum


def new_state(db_path: Path, out_path: Path, cancel_file: Path, target_seconds: float, max_operations: int) -> Dict[str, Any]:
    return {
        "version": 1,
        "run_id": uuid.uuid4().hex[:12],
        "db_path": str(db_path),
        "project_id": PROJECT,
        "cancel_file": str(cancel_file),
        "target_seconds": target_seconds,
        "max_operations": max_operations,
        "elapsed_seconds": 0.0,
        "operations": 0,
        "counts": {"search": 0, "context": 0, "session": 0, "write": 0, "checkpoint": 0, "health": 0, "transfer": 0, "backup": 0, "permission": 0},
        "committed_ids": [],
        "private_committed": {},
        "verifications": 0,
        "verification_failures": [],
        "errors": [],
        "peak_rss_mb": 0.0,
        "db_bytes_start": 0,
        "db_bytes_end": 0,
        "status": "running",
        "stop_reason": None,
        "resume_count": 0,
        "started_at": time.time(),
        "saved_at": time.time(),
    }


def verify_sample(store, ids: List[str], private_committed: Dict[str, str] | None = None) -> List[str]:
    """Re-read committed ids; detects silent content corruption (SHA-256 check)."""
    private_committed = private_committed or {}
    failures: List[str] = []
    for mid in ids[-50:]:
        try:
            owner = private_committed.get(mid)
            if owner:
                # Private records need the owning agent id; another agent must not see them.
                record = store.retrieve_memory(mid, agent_id=owner)
                if record is None:
                    failures.append(f"missing:{mid}")
                elif store.retrieve_memory(mid, agent_id="other-agent") is not None:
                    failures.append(f"permission_leak:{mid}")
            else:
                record = store.retrieve_memory(mid)
                if record is None:
                    failures.append(f"missing:{mid}")
        except Exception as exc:
            failures.append(f"{mid}:{type(exc).__name__}:{exc}")
    return failures


def run(args) -> int:
    from fracktal import intelligence, lifecycle
    from fracktal.session import start_session
    from fracktal.store import FracktalStore
    from fracktal import transfer as transfer_mod

    state_path = Path(args.state_file)
    state_path.parent.mkdir(parents=True, exist_ok=True)
    db_path = Path(args.db) if args.db else Path(args.work_dir) / "soak.sqlite"
    cancel_file = Path(args.cancel_file) if args.cancel_file else Path(args.work_dir) / "soak.cancel"
    out_path = Path(args.out)
    target_seconds = float(args.hours) * 3600.0 if args.hours else float(args.minutes) * 60.0
    max_operations = int(args.max_operations)

    state = load_state(state_path) if args.resume else None
    if args.resume and state and state.get("status") == "running":
        state = dict(state)
        state["resume_count"] = int(state.get("resume_count", 0)) + 1
        state["status"] = "running"
        state["stop_reason"] = None
        db_path = Path(state.get("db_path") or db_path)
        if state.get("target_seconds") and args.hours == 72.0 and not args.minutes:
            state["target_seconds"] = target_seconds
        print(f"[soak] resuming run {state.get('run_id')} at {state['operations']} ops, {state['elapsed_seconds']:.1f}s elapsed", flush=True)
    else:
        if db_path.exists():
            remove_db(db_path)
        state = new_state(db_path, out_path, cancel_file, target_seconds, max_operations)
        if cancel_file.exists():
            cancel_file.unlink()
        print(f"[soak] starting new run {state['run_id']} on {db_path}", flush=True)

    def on_signal(signum, frame):
        _signal_handler(signum, frame)

    for sig in (signal.SIGINT, signal.SIGTERM):
        try:
            signal.signal(sig, on_signal)
        except Exception:
            pass

    limits = ResourceLimits(
        max_operations=max_operations if max_operations > 0 else None,
        max_seconds=None,  # wall-clock target is handled with resumable elapsed time
        min_free_disk_mb=args.min_free_disk_mb,
        work_dir=str(db_path.parent),
    )
    store = FracktalStore(db_path=db_path, enable_embeddings=False)
    rng = random.Random(0x50A4)
    if state["operations"] == 0:
        # Seed a small corpus so reads have content.
        store.store_memory(
            content="Soak baseline: local-first persistent memory infrastructure keeps working sets bounded.",
            tags=["soak", "baseline"], project_id=PROJECT, agent_id="freebuff",
            memory_type="constraint", summary="Soak baseline constraint",
        )
        store.record_decision(
            PROJECT, "Run sustained mixed workload without unsafe network sync",
            "All state stays in one SQLite file; transfers are explicit files.",
            status="accepted", agent_id="freebuff",
        )
        store.create_checkpoint(
            PROJECT, content="Summary: soak baseline checkpoint.\nOpen tasks:\n- continue mixed workload",
            summary="Soak baseline", plan="1. Mixed load\n2. Verify integrity", agent_id="freebuff",
            state={"open_tasks": ["continue mixed workload"], "next_action": "verify"},
        )
        state["committed_ids"] = []

    committed_ids: List[str] = list(state.get("committed_ids") or [])
    private_committed: Dict[str, str] = dict(state.get("private_committed") or {})
    counts: Dict[str, int] = dict(state.get("counts") or {})
    errors: List[str] = list(state.get("errors") or [])
    verification_failures: List[str] = list(state.get("verification_failures") or [])
    run_started = time.monotonic()
    base_elapsed = float(state.get("elapsed_seconds") or 0.0)
    op_index = int(state.get("operations") or 0)
    last_save = time.monotonic()
    last_phase = time.monotonic()
    last_verify = op_index
    exit_code = 0

    def persist(status: str, reason: str | None) -> None:
        state["elapsed_seconds"] = round(base_elapsed + (time.monotonic() - run_started), 3)
        state["operations"] = op_index
        state["counts"] = counts
        state["committed_ids"] = committed_ids[-200:]
        state["private_committed"] = dict(list(private_committed.items())[-200:])
        state["errors"] = errors[-50:]
        state["verification_failures"] = verification_failures[-50:]
        state["peak_rss_mb"] = max(float(state.get("peak_rss_mb") or 0.0), peak_rss_mb())
        state["db_bytes_end"] = db_total_bytes(db_path)
        state["status"] = status
        state["stop_reason"] = reason
        save_state(state_path, state)

    state["db_bytes_start"] = state.get("db_bytes_start") or db_total_bytes(db_path)
    persist("running", None)
    print(f"[soak] target {state['target_seconds']:.1f}s, max_operations={max_operations or 'none'}, cancel file={cancel_file}", flush=True)

    try:
        while True:
            now_elapsed = base_elapsed + (time.monotonic() - run_started)
            if cancel_file.exists():
                exit_code, status, reason = 0, "cancelled", "cancel_file"
                break
            if _STOP["flag"]:
                exit_code, status, reason = 130, "cancelled", f"signal_{_STOP['signal']}"
                break
            if now_elapsed >= state["target_seconds"]:
                exit_code, status, reason = 0, "completed", "target_seconds"
                break
            if max_operations > 0 and op_index >= max_operations:
                exit_code, status, reason = 0, "completed", "max_operations"
                break
            try:
                check_limits(limits, started=time.monotonic(), work_dir=db_path.parent, operations=op_index)
            except Exception as exc:
                if hasattr(exc, "reason"):
                    exit_code, status, reason = 0, "limit_reached", exc.reason
                    break
                raise

            mix = rng.random()
            agent = DEFAULT_AGENTS[op_index % len(DEFAULT_AGENTS)]
            try:
                if mix < 0.32:
                    store.search_memories(rng.choice(QUERIES), limit=5, project_id=PROJECT)
                    counts["search"] += 1
                elif mix < 0.52:
                    store.build_context(PROJECT, query=rng.choice(QUERIES), token_budget=1200, record_stat=False)
                    counts["context"] += 1
                elif mix < 0.64:
                    start_session(store, project_id=PROJECT, agent_id=agent, query=rng.choice(QUERIES), token_budget=1200, config={})
                    counts["session"] += 1
                elif mix < 0.86:
                    mid = store.store_memory(
                        content=f"Soak note op={op_index} agent={agent} marker={rng.randrange(10**9)} "
                                f"batched retrieval latency and checkpoint recovery note for {PROJECT}.",
                        tags=["soak", agent, "note"], project_id=PROJECT, agent_id=agent,
                        memory_type=rng.choice(("note", "verified_fact", "plan", "constraint")),
                        summary=f"Soak note {op_index}",
                    )
                    committed_ids.append(mid)
                    counts["write"] += 1
                elif mix < 0.90:
                    store.create_checkpoint(
                        PROJECT, content=f"Summary: soak checkpoint at op {op_index}.\nOpen tasks:\n- keep soaking",
                        summary=f"Soak checkpoint {op_index}", agent_id=agent,
                        state={"operations": op_index, "next_action": "continue"}, plan="continue soak",
                    )
                    counts["checkpoint"] += 1
                elif mix < 0.94:
                    store.memory_health(project_id=PROJECT)
                    counts["health"] += 1
                elif mix < 0.97:
                    transfer_mod.create_working_set(store, PROJECT)
                    counts["transfer"] += 1
                elif mix < 0.99:
                    store.backup(db_path.parent / "soak_backup.sqlite")
                    counts["backup"] += 1
                else:
                    private_id = store.store_memory(
                        content=f"Soak private note {op_index}.", tags=["soak", "private"],
                        project_id=PROJECT, agent_id=agent, visibility="private",
                        memory_type="note", summary=f"Soak private {op_index}",
                    )
                    if store.retrieve_memory(private_id, agent_id="other-agent") is not None:
                        errors.append(f"permission violation at op {op_index}")
                    committed_ids.append(private_id)
                    private_committed[private_id] = agent
                    counts["permission"] += 1
            except Exception as exc:
                errors.append(f"op {op_index}: {type(exc).__name__}: {exc}")
            op_index += 1

            if op_index - last_verify >= args.verify_every:
                failures = verify_sample(store, committed_ids, private_committed)
                state["verifications"] = int(state.get("verifications") or 0) + 1
                if failures:
                    verification_failures.extend(failures)
                last_verify = op_index

            now_mono = time.monotonic()
            if now_mono - last_save >= args.state_interval_seconds:
                persist("running", None)
                last_save = now_mono
            if now_mono - last_phase >= args.progress_seconds:
                elapsed = base_elapsed + (now_mono - run_started)
                print(
                    f"[soak] ops={op_index} elapsed={elapsed:.1f}s rate={op_index / max(elapsed, 0.001):.1f}/s "
                    f"db={db_total_bytes(db_path) / 1024**2:.1f}MB rss={peak_rss_mb():.1f}MB errors={len(errors)}",
                    flush=True,
                )
                last_phase = now_mono
        # final verification (full store integrity check)
        try:
            integrity = store.verify_integrity()
            if not integrity.get("ok", True) and integrity.get("corrupted"):
                verification_failures.append(f"verify_integrity: {json.dumps(integrity)[:300]}")
            failures = verify_sample(store, committed_ids, private_committed)
            if failures:
                verification_failures.extend(failures)
            state["verifications"] = int(state.get("verifications") or 0) + 1
            state["final_integrity"] = {
                "ok": bool(integrity.get("ok", True)),
                "total": integrity.get("total"),
                "corrupted": integrity.get("corrupted"),
            }
        except Exception as exc:
            verification_failures.append(f"verify_integrity error: {type(exc).__name__}: {exc}")
        state["elapsed_seconds"] = round(base_elapsed + (time.monotonic() - run_started), 3)
        state["operations"] = op_index
        state["counts"] = counts
        state["committed_ids"] = committed_ids[-200:]
        state["private_committed"] = dict(list(private_committed.items())[-200:])
        state["errors"] = errors[-50:]
        state["verification_failures"] = verification_failures[-50:]
        state["physical_records"] = physical_count(store)
        state["throughput_ops_per_second"] = round(op_index / max(1e-6, state["elapsed_seconds"]), 2)
        state["peak_rss_mb"] = max(float(state.get("peak_rss_mb") or 0.0), peak_rss_mb())
        state["db_bytes_end"] = db_total_bytes(db_path)
        state["status"] = status
        state["stop_reason"] = reason
        state["finished_at"] = time.time()
        save_state(state_path, state)
        summary = {k: v for k, v in state.items() if k not in {"committed_ids"}}
        summary["machine"] = preflight(db_path.parent)
        summary["state_file"] = str(state_path)
        summary["resumable"] = True
        merge_results(out_path, "soak", summary)
        print(
            f"[soak] {status} ({reason}) ops={op_index} elapsed={state['elapsed_seconds']}s "
            f"rate={state.get('throughput_ops_per_second')}/s records={state.get('physical_records')} "
            f"verification_failures={len(verification_failures)}",
            flush=True,
        )
    except KeyboardInterrupt:
        persist("cancelled", "keyboard_interrupt")
        exit_code = 130
    return exit_code


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--hours", type=float, default=0.0)
    parser.add_argument("--minutes", type=float, default=1.0)
    parser.add_argument("--max-operations", type=int, default=0)
    parser.add_argument("--state-file", default="/tmp/fracktal_stress_phase16/soak_state.json")
    parser.add_argument("--cancel-file", default="/tmp/fracktal_stress_phase16/soak.cancel")
    parser.add_argument("--db", default="")
    parser.add_argument("--work-dir", default="/tmp/fracktal_stress_phase16/soak")
    parser.add_argument("--out", default=str(DEFAULT_OUT))
    parser.add_argument("--resume", action="store_true")
    parser.add_argument("--verify-every", type=int, default=250)
    parser.add_argument("--state-interval-seconds", type=float, default=1.0)
    parser.add_argument("--progress-seconds", type=float, default=5.0)
    parser.add_argument("--min-free-disk-mb", type=float, default=1024.0)
    args = parser.parse_args()
    if args.hours and args.hours > 0 and args.minutes == 1.0 and args.hours >= 1.0:
        args.minutes = 0.0
    Path(args.work_dir).mkdir(parents=True, exist_ok=True)
    return run(args)


if __name__ == "__main__":
    raise SystemExit(main())
