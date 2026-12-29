#!/usr/bin/env python3
"""Phase 16 simulated client concurrency runner.

Threads act as simulated agent clients calling the real Fracktal store API.
They are NOT LLM agents. Each level opens a fresh isolated SQLite database
seeded with a small realistic corpus, then runs concurrent workloads:

  read_search, read_context, read_session, write, mixed, permission

The mixed workload also runs shared maintenance tasks (backup, checkpoint,
transfer snapshot, memory health) beside the clients so contention between
maintenance and interactive traffic is measured.

Usage:
  python benchmarks/stress_phase16/concurrency_phase16.py --clients 1,10,50,100,500,1000
"""
from __future__ import annotations

import argparse
import json
import random
import sys
import threading
import time
import traceback
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any, Dict, List

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
if str(Path(__file__).resolve().parent) not in sys.path:
    sys.path.insert(0, str(Path(__file__).resolve().parent))

from common import (  # noqa: E402
    DEFAULT_AGENTS, DEFAULT_PROJECTS, bulk_seed, latency_summary, load_json, merge_results,
    peak_rss_mb, physical_count, preflight, remove_db,
)

DEFAULT_OUT = ROOT / "docs" / "beta" / "stress_phase16.json"
PROJECT = DEFAULT_PROJECTS[0]
QUERY = "batched retrieval latency constraints"
OPS_BY_CLIENTS = {1: 200, 10: 20, 50: 8, 100: 5, 500: 3, 1000: 2}


def _prepare_db(db_path: Path, seed_records: int) -> None:
    from fracktal.store import FracktalStore

    remove_db(db_path)
    store = FracktalStore(db_path=db_path, enable_embeddings=False)
    bulk_seed(store, seed_records, seed=1700, projects=[PROJECT])
    # One shared decision and checkpoint so context/session work has content.
    store.record_decision(
        PROJECT, "Keep memory local and conflict aware",
        "No unauthenticated network memory server; explicit transfer only.",
        status="accepted", agent_id="freebuff",
    )
    store.create_checkpoint(
        PROJECT, content="Summary: concurrency baseline checkpoint.\nOpen tasks:\n- measure mixed workload",
        summary="Concurrency baseline", plan="1. Measure\n2. Verify", agent_id="freebuff",
        state={"open_tasks": ["measure mixed workload"], "next_action": "verify"},
    )


def _one_op(store, mode: str, client_id: int, project: str, rng: random.Random) -> str:
    agent = DEFAULT_AGENTS[client_id % len(DEFAULT_AGENTS)]
    if mode in {"read_search", "mixed"}:
        if mode == "read_search" or rng.random() < 0.35:
            store.search_memories(QUERY, limit=5, project_id=project)
            return "search"
    if mode in {"read_context", "mixed"}:
        if mode == "read_context" or rng.random() < 0.25:
            store.build_context(project, query=QUERY, token_budget=1200, record_stat=False)
            return "context"
    if mode in {"read_session", "mixed"}:
        if mode == "read_session" or rng.random() < 0.15:
            from fracktal.session import start_session

            start_session(store, project_id=project, agent_id=agent, query=QUERY, token_budget=1200, config={})
            return "session"
    if mode == "write" or mode == "mixed":
        store.store_memory(
            content=f"Concurrent note client={client_id} agent={agent} marker={rng.randrange(10**9)} "
                    f"retrieval latency working set update for {project}.",
            tags=["stress", "concurrency", agent], project_id=project, agent_id=agent,
            memory_type="note", summary=f"Concurrent note {client_id}",
        )
        return "write"
    if mode == "permission":
        # Each client records a private memory then confirms another agent cannot read it.
        mid = store.store_memory(
            content=f"Private working note for client {client_id} agent {agent}.",
            tags=["stress", "private"], project_id=project, agent_id=agent,
            visibility="private", memory_type="note", summary=f"Private note {client_id}",
        )
        other = DEFAULT_AGENTS[(client_id + 1) % len(DEFAULT_AGENTS)] if agent != DEFAULT_AGENTS[0] else "codex"
        hidden = store.retrieve_memory(mid, agent_id=other if other != agent else "cursor") is None
        own = store.retrieve_memory(mid, agent_id=agent) is not None
        if not hidden or not own:
            raise AssertionError(f"permission enforcement failed for client {client_id}")
        return "permission"
    store.search_memories(QUERY, limit=3, project_id=project)
    return "search"


def run_level(clients: int, mode: str, work_dir: Path, seed_records: int, max_seconds: float) -> Dict[str, Any]:
    from fracktal.store import FracktalStore
    from fracktal import intelligence, transfer as transfer_mod

    db_path = work_dir / f"concurrency_{mode}_{clients}.sqlite"
    _prepare_db(db_path, seed_records)
    start_count = 0
    store0 = FracktalStore(db_path=db_path, enable_embeddings=False)
    start_count = physical_count(store0)
    ops_target = OPS_BY_CLIENTS.get(clients, max(2, 2000 // max(1, clients)))
    ops_target = max(2, min(ops_target, int(max_seconds * 20 / max(1, clients)) or 2))
    barrier = threading.Barrier(clients + 1)
    stop_event = threading.Event()
    results: List[Dict[str, Any]] = []
    lock = threading.Lock()
    maintenance_stats = {"backups": 0, "checkpoints": 0, "transfers": 0, "health_runs": 0, "errors": []}

    def client(idx: int) -> None:
        rng = random.Random(9000 + clients * 100 + idx)
        latency: List[float] = []
        kinds: Dict[str, int] = {}
        kinds_latency: Dict[str, List[float]] = {}
        errors: List[str] = []
        locked = 0
        try:
            store = FracktalStore(db_path=db_path, enable_embeddings=False)
            barrier.wait(timeout=60)
            for _ in range(ops_target):
                if stop_event.is_set():
                    break
                t0 = time.perf_counter()
                try:
                    kind = _one_op(store, mode, idx, PROJECT, rng)
                    kinds[kind] = kinds.get(kind, 0) + 1
                    kinds_latency.setdefault(kind, []).append((time.perf_counter() - t0) * 1000.0)
                except Exception as exc:  # record and continue bounded work
                    message = f"{type(exc).__name__}: {exc}"
                    errors.append(message)
                    if "locked" in message.lower() or "busy" in message.lower() or "queue is busy" in message.lower():
                        locked += 1
                latency.append((time.perf_counter() - t0) * 1000.0)
        except Exception as exc:
            with lock:
                errors.append(f"client {idx} fatal: {type(exc).__name__}: {exc}")
        finally:
            try:
                stats = store.write_stats()
            except Exception:
                stats = {}
            try:
                store.close()
            except Exception:
                pass
        with lock:
            results.append({"latency": latency, "kinds": kinds, "kinds_latency": kinds_latency,
                            "errors": errors, "locked": locked, "write_stats": stats})

    def maintenance() -> None:
        try:
            store = FracktalStore(db_path=db_path, enable_embeddings=False)
            barrier.wait(timeout=60)
            round_no = 0
            while not stop_event.is_set():
                try:
                    store.backup(work_dir / f"backup_{mode}_{clients}.sqlite")
                    maintenance_stats["backups"] += 1
                    store.create_checkpoint(
                        PROJECT, content=f"Summary: checkpoint during {mode} workload round {round_no}.",
                        summary=f"Concurrency checkpoint {round_no}", agent_id="maintenance",
                        state={"round": round_no}, plan="continue",
                    )
                    maintenance_stats["checkpoints"] += 1
                    transfer_mod.create_working_set(store, PROJECT)
                    maintenance_stats["transfers"] += 1
                    if round_no % 3 == 0:
                        store.memory_health(project_id=PROJECT)
                        maintenance_stats["health_runs"] += 1
                    round_no += 1
                except Exception as exc:
                    maintenance_stats["errors"].append(f"{type(exc).__name__}: {exc}")
                time.sleep(0.25)
        except Exception as exc:
            maintenance_stats["errors"].append(f"maintenance fatal: {type(exc).__name__}: {exc}")

    started = time.perf_counter()
    pool = ThreadPoolExecutor(max_workers=clients + 1)
    futures = [pool.submit(client, i) for i in range(clients)]
    mfuture = pool.submit(maintenance)
    barrier.wait(timeout=120)
    deadline = started + max_seconds
    while time.perf_counter() < deadline:
        if all(f.done() for f in futures):
            break
        time.sleep(0.05)
    stop_event.set()
    for f in futures:
        try:
            f.result(timeout=30)
        except Exception as exc:
            with lock:
                results.append({"latency": [], "kinds": {}, "errors": [f"future: {exc}"], "locked": 0})
    try:
        mfuture.result(timeout=60)
    except Exception:
        pass
    pool.shutdown(wait=False, cancel_futures=True)
    elapsed = time.perf_counter() - started

    total_ops = sum(len(r["latency"]) for r in results)
    all_latency = [ms for r in results for ms in r["latency"]]
    kinds: Dict[str, int] = {}
    kinds_latency: Dict[str, List[float]] = {}
    errors: List[str] = []
    locked_total = 0
    rejected_total = 0
    for r in results:
        for k, v in r["kinds"].items():
            kinds[k] = kinds.get(k, 0) + v
        for k, vals in (r.get("kinds_latency") or {}).items():
            kinds_latency.setdefault(k, []).extend(vals)
        errors.extend(r["errors"])
        locked_total += r["locked"]
    rejected_total = sum(1 for e in errors if "queue is busy" in e.lower())
    errors.extend(maintenance_stats["errors"])
    store_end = FracktalStore(db_path=db_path, enable_embeddings=False)
    write_stats = store_end.write_stats()
    end_count = physical_count(store_end)
    out = {
        "simulated_clients": clients,
        "workload": mode,
        "note": "Simulated client threads calling the real Store API. Not LLM agents.",
        "operations_per_client_target": ops_target,
        "total_operations": total_ops,
        "elapsed_seconds": round(elapsed, 3),
        "throughput_ops_per_second": round(total_ops / elapsed, 2) if elapsed > 0 else 0.0,
        "latency": latency_summary(all_latency),
        "operation_mix": kinds,
        "errors_total": len(errors),
        "lock_busy_errors": locked_total,
        "rejected_overload_operations": rejected_total,
        "latency_by_operation": {
            k: latency_summary(v) for k, v in sorted(kinds_latency.items())
        },
        "write_queue": write_stats,
        "error_samples": errors[:8],
        "records_start": start_count,
        "records_end": end_count,
        "maintenance": maintenance_stats,
        "rss_mb_peak": peak_rss_mb(),
    }
    remove_db(db_path)
    backup = work_dir / f"backup_{mode}_{clients}.sqlite"
    remove_db(backup)
    return out


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--clients", default="1,10,50,100")
    parser.add_argument("--modes", default="mixed")
    parser.add_argument("--seed-records", type=int, default=1500)
    parser.add_argument("--max-seconds-per-level", type=float, default=8.0)
    parser.add_argument("--work-dir", default="/tmp/fracktal_stress_phase16/concurrency")
    parser.add_argument("--out", default=str(DEFAULT_OUT))
    args = parser.parse_args()
    work = Path(args.work_dir)
    work.mkdir(parents=True, exist_ok=True)
    out = Path(args.out)
    current = load_json(out, {}) or {}
    section = (current.get("sections") or {}).get("concurrency") or {}
    levels: List[Dict[str, Any]] = section.get("levels") or []
    section["machine"] = preflight(work)
    section["note"] = (
        "Simulated agent clients are threads calling the real Fracktal Store API. They are not LLM agents. "
        "Each level uses a fresh isolated database seeded with a small realistic corpus. Mixed levels run shared "
        "maintenance (backup, checkpoint, transfer snapshot, memory health) beside the clients."
    )

    client_counts = [int(x) for x in args.clients.split(",") if x.strip()]
    modes = [m.strip() for m in args.modes.split(",") if m.strip()]
    for clients in client_counts:
        for mode in modes:
            print(f"[concurrency] clients={clients} workload={mode} ...", flush=True)
            try:
                result = run_level(clients, mode, work, args.seed_records, args.max_seconds_per_level)
                print(
                    f"  ops={result['total_operations']} throughput={result['throughput_ops_per_second']}/s "
                    f"p95={result['latency']['p95_ms']} ms errors={result['errors_total']} locked={result['lock_busy_errors']}",
                    flush=True,
                )
            except Exception as exc:
                result = {
                    "simulated_clients": clients, "workload": mode, "status": "failed",
                    "error": f"{type(exc).__name__}: {exc}", "trace": traceback.format_exc()[-1500:],
                }
                print("  failed:", result["error"], flush=True)
            levels = [lvl for lvl in levels if not (lvl.get("simulated_clients") == clients and lvl.get("workload") == mode)]
            levels.append(result)
            section["levels"] = levels
            merge_results(out, "concurrency", section)
    section["levels"] = levels
    section["max_clients_tested"] = max(
        [lvl.get("simulated_clients", 0) for lvl in levels if lvl.get("status") != "failed" and lvl.get("total_operations", 0) > 0],
        default=0,
    )
    best = max([lvl for lvl in levels if lvl.get("throughput_ops_per_second")], key=lambda x: x["throughput_ops_per_second"], default=None)
    if best:
        section["max_verified_throughput_ops_per_second"] = best["throughput_ops_per_second"]
        section["max_throughput_level"] = {"simulated_clients": best["simulated_clients"], "workload": best["workload"]}
    merge_results(out, "concurrency", section)
    print("Wrote", out)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
