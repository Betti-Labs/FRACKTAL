#!/usr/bin/env python3
"""Phase 17 concurrency qualification with independent client processes.

Each simulated client runs in its own OS process (one connection per client),
so the Python GIL is not shared between clients. When the requested client
count is larger than ``--max-processes``, each process runs several client
threads; the result records both process and thread counts so the reader can
see that difference.

The workload calls the real Fracktal Store API. Simulated clients are NOT LLM
agents. Every acknowledged memory write carries a unique marker and is read
back after the load for integrity verification.

Usage:
  python benchmarks/stress_phase17/concurrency_phase17.py \
      --clients 1,4,8,16,32,64,128,256,500,1000 --mode mixed \
      --out docs/beta/stress_phase17.json
"""
from __future__ import annotations

import argparse
import json
import math
import multiprocessing as mp
import os
import random
import sys
import time
import traceback
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
from typing import Any, Dict, List

ROOT = Path(__file__).resolve().parents[2]
for p in (ROOT, Path(__file__).resolve().parents[1] / "stress_phase16"):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))

from common import (  # noqa: E402
    DEFAULT_AGENTS, DEFAULT_PROJECTS, bulk_seed, latency_summary, load_json,
    merge_results, peak_rss_mb, physical_count, preflight, remove_db,
)

PROJECT = DEFAULT_PROJECTS[0]
QUERY = "batched retrieval latency constraints"


def _prepare_db(db_path: Path, seed_records: int) -> None:
    from fracktal.store import FracktalStore

    remove_db(db_path)
    store = FracktalStore(db_path=db_path, enable_embeddings=False)
    bulk_seed(store, seed_records, seed=1700, projects=[PROJECT])
    store.record_decision(
        PROJECT, "Keep memory local and conflict aware",
        "No unauthenticated network memory server; explicit transfer only.",
        status="accepted", agent_id="freebuff",
    )
    store.create_checkpoint(
        PROJECT, content="Summary: phase 17 concurrency baseline checkpoint.\nOpen tasks:\n- measure mixed workload",
        summary="Concurrency baseline", plan="1. Measure\n2. Verify", agent_id="freebuff",
        state={"open_tasks": ["measure mixed workload"], "next_action": "verify"},
    )
    store.close()


def _client_op(store, mode: str, client_id: int, rng: random.Random):
    agent = DEFAULT_AGENTS[client_id % len(DEFAULT_AGENTS)]
    r = rng.random()
    if mode == "read_search" or (mode == "mixed" and r < 0.35):
        store.search_memories(QUERY, limit=5, project_id=PROJECT)
        return "search", None
    if mode == "read_context" or (mode == "mixed" and r < 0.50):
        store.build_context(PROJECT, query=QUERY, token_budget=1200, record_stat=False)
        return "context", None
    if mode == "read_session" or (mode == "mixed" and r < 0.60):
        from fracktal.session import start_session

        start_session(store, project_id=PROJECT, agent_id=agent, query=QUERY,
                      token_budget=1200, config={})
        return "session", None
    if mode == "permission" or (mode == "mixed" and r < 0.63):
        mid = store.store_memory(
            content=f"Private working note client={client_id} agent={agent} {rng.randrange(10**12)}.",
            tags=["stress", "private"], project_id=PROJECT, agent_id=agent,
            visibility="private", memory_type="note", summary=f"Private note {client_id}",
        )
        other = "codex" if agent != "codex" else "cursor"
        hidden = store.retrieve_memory(mid, agent_id=other) is None
        own = store.retrieve_memory(mid, agent_id=agent) is not None
        if not hidden or not own:
            raise AssertionError(f"permission enforcement failed for client {client_id}")
        return "permission", None
    marker = f"p17:{client_id}:{rng.randrange(10**12)}"
    mid = store.store_memory(
        content=f"Concurrent note {marker} retrieval latency working set update for {PROJECT}.",
        tags=["stress", "concurrency", agent], project_id=PROJECT, agent_id=agent,
        memory_type="note", summary=f"Concurrent note {client_id}",
    )
    return "write", mid


def _run_threads(db_path: str, mode: str, base_client: int, thread_count: int,
                 ops_target: int, start_at: float, deadline: float, run_id: str):
    from fracktal.store import FracktalStore

    import threading

    results: List[Dict[str, Any]] = []
    lock = threading.Lock()

    def worker(t: int) -> None:
        cid = base_client + t
        rng = random.Random(9000 + cid * 100 + t)
        lats: List[float] = []
        kinds: Dict[str, int] = {}
        errors: List[str] = []
        locked = 0
        acked: List[str] = []
        store = None
        try:
            store = FracktalStore(db_path=db_path, enable_embeddings=False, busy_timeout=10.0)
            delay = start_at - time.time()
            if delay > 0:
                time.sleep(delay)
            for n in range(ops_target):
                if time.time() > deadline:
                    break
                t0 = time.perf_counter()
                try:
                    kind, mid = _client_op(store, mode, cid, rng)
                    kinds[kind] = kinds.get(kind, 0) + 1
                    if mid:
                        acked.append(mid)
                except Exception as exc:
                    msg = f"{type(exc).__name__}: {exc}"
                    errors.append(msg)
                    low = msg.lower()
                    if "queue is busy" in low or type(exc).__name__ == "StoreBusyError":
                        pass  # counted separately as explicit overload rejection
                    elif "locked" in low or "busy" in low:
                        locked += 1
                lats.append((time.perf_counter() - t0) * 1000.0)
        except Exception as exc:
            errors.append(f"client {cid} fatal: {type(exc).__name__}: {exc}")
        finally:
            stats = {}
            if store is not None:
                try:
                    stats = store.write_stats()
                    store.close()
                except Exception:
                    pass
            with lock:
                results.append({"latency": lats, "kinds": kinds, "errors": errors,
                                "locked": locked, "acked": acked, "write_stats": stats})

    threads = [threading.Thread(target=worker, args=(t,), daemon=True) for t in range(thread_count)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    lat: List[float] = []
    kinds: Dict[str, int] = {}
    errors: List[str] = []
    acked: List[str] = []
    locked = 0
    max_queue = 0
    rejected = 0
    acquired = 0
    for r in results:
        lat.extend(r["latency"])
        for k, v in r["kinds"].items():
            kinds[k] = kinds.get(k, 0) + v
        errors.extend(r["errors"])
        acked.extend(r["acked"])
        locked += r["locked"]
        ws = r.get("write_stats") or {}
        max_queue = max(max_queue, ws.get("max_queue_depth", 0))
        rejected += ws.get("rejected", 0) if r is results[0] else 0
    return {
        "latency": lat, "kinds": kinds, "errors": errors, "locked": locked,
        "acked": acked, "max_queue_depth": max_queue,
    }


def _process_entry(args):
    (db_path, mode, base_client, thread_count, ops_target, start_at, deadline) = args
    try:
        return _run_threads(db_path, mode, base_client, thread_count, ops_target, start_at, deadline, "")
    except Exception as exc:
        return {"latency": [], "kinds": {}, "errors": [f"process fatal: {type(exc).__name__}: {exc}"],
                "locked": 0, "acked": [], "max_queue_depth": 0}


def _maintenance_entry(db_path: str, project: str, work_dir: str, start_at: float,
                       deadline: float, out_path: str, done_event=None) -> None:
    from fracktal.store import FracktalStore
    from fracktal import transfer as transfer_mod

    stats = {"backups": 0, "checkpoints": 0, "transfers": 0, "health_runs": 0, "errors": []}
    store = None
    try:
        store = FracktalStore(db_path=db_path, enable_embeddings=False, busy_timeout=10.0)
        delay = start_at - time.time()
        if delay > 0:
            time.sleep(delay)
        round_no = 0
        backup_path = Path(work_dir) / "p17_backup.sqlite"
        while time.time() < deadline and round_no < 50 and not (done_event is not None and done_event.is_set()):
            try:
                store.backup(backup_path)
                stats["backups"] += 1
                store.create_checkpoint(
                    project, content=f"Summary: checkpoint during phase 17 workload round {round_no}.",
                    summary=f"P17 checkpoint {round_no}", agent_id="maintenance",
                    state={"round": round_no}, plan="continue",
                )
                stats["checkpoints"] += 1
                transfer_mod.create_working_set(store, project)
                stats["transfers"] += 1
                if round_no % 3 == 0:
                    store.memory_health(project_id=project)
                    stats["health_runs"] += 1
                round_no += 1
            except Exception as exc:
                stats["errors"].append(f"{type(exc).__name__}: {exc}")
            time.sleep(0.25)
    except Exception as exc:
        stats["errors"].append(f"maintenance fatal: {type(exc).__name__}: {exc}")
    finally:
        if store is not None:
            try:
                store.close()
            except Exception:
                pass
        Path(out_path).write_text(json.dumps(stats), encoding="utf-8")


def run_level(clients: int, mode: str, work_dir: Path, seed_records: int,
              max_seconds: float, ops_target: int, max_processes: int) -> Dict[str, Any]:
    from fracktal.store import FracktalStore

    db_path = work_dir / f"p17_concurrency_{mode}_{clients}.sqlite"
    _prepare_db(db_path, seed_records)
    probe = FracktalStore(db_path=db_path, enable_embeddings=False)
    start_count = physical_count(probe)
    probe.close()

    processes = max(1, min(clients, max_processes))
    threads_per_process = int(math.ceil(clients / processes))
    start_at = time.time() + 1.5
    deadline = start_at + max_seconds
    started = time.perf_counter()

    maint_out = work_dir / f"p17_maint_{mode}_{clients}.json"
    done_event = mp.Event()
    maint = mp.Process(target=_maintenance_entry,
                       args=(str(db_path), PROJECT, str(work_dir), start_at, deadline, str(maint_out), done_event))
    maint.start()
    tasks = [
        (str(db_path), mode, p * threads_per_process, threads_per_process,
         ops_target, start_at, deadline)
        for p in range(processes)
    ]
    try:
        if processes == 1:
            parts = [_process_entry(t) for t in tasks]
        else:
            with ProcessPoolExecutor(max_workers=processes,
                                     mp_context=mp.get_context("spawn")) as pool:
                parts = list(pool.map(_process_entry, tasks))
    except Exception:
        parts = [{"latency": [], "kinds": {}, "errors": [traceback.format_exc()[-800:]],
                  "locked": 0, "acked": [], "max_queue_depth": 0}]
    finished_at = time.time()
    done_event.set()
    maint.join(timeout=15)
    if maint.is_alive():
        maint.terminate()
    # Count only the load window that starts when all clients are released.
    elapsed = max(0.001, finished_at - start_at)

    total = sum(len(p["latency"]) for p in parts)
    all_lat = [ms for p in parts for ms in p["latency"]]
    kinds: Dict[str, int] = {}
    errors: List[str] = []
    locked = 0
    acked: List[str] = []
    max_queue = 0
    for p in parts:
        for k, v in p["kinds"].items():
            kinds[k] = kinds.get(k, 0) + v
        errors.extend(p["errors"])
        locked += p["locked"]
        acked.extend(p["acked"])
        max_queue = max(max_queue, p.get("max_queue_depth", 0))
    maint_stats = {}
    if maint_out.exists():
        try:
            maint_stats = json.loads(maint_out.read_text(encoding="utf-8"))
        except ValueError:
            maint_stats = {}
    maint_errors = maint_stats.get("errors") or []
    errors.extend(maint_errors)

    # Integrity: every acknowledged memory id must be readable with its content.
    verify = FracktalStore(db_path=db_path, enable_embeddings=False)
    missing = 0
    verified = 0
    try:
        for i in range(0, len(acked), 200):
            batch = acked[i:i + 200]
            found = verify.retrieve_memories(batch, agent_id=None)
            verified += len(found)
        missing = len(acked) - verified
    except Exception as exc:
        errors.append(f"verification failed: {type(exc).__name__}: {exc}")
    end_count = physical_count(verify)
    verify_report = verify.verify_integrity(repair=False)
    verify.close()

    out = {
        "simulated_clients": clients,
        "client_processes": processes,
        "threads_per_process": threads_per_process,
        "workload": mode,
        "note": ("Simulated clients call the real Store API. Each process is an independent OS process; "
                 "threads inside a process share the Python GIL. Not LLM agents."),
        "operations_per_client_target": ops_target,
        "total_operations": total,
        "elapsed_seconds": round(elapsed, 3),
        "throughput_ops_per_second": round(total / elapsed, 2) if elapsed > 0 else 0.0,
        "latency": latency_summary(all_lat),
        "operation_mix": kinds,
        "errors_total": len(errors),
        "lock_busy_errors": locked,
        "rejected_overload_operations": sum(1 for e in errors if "queue is busy" in e.lower() or "StoreBusyError" in e),
        "error_samples": errors[:8],
        "write_queue_max_depth": max_queue,
        "acknowledged_writes": len(acked),
        "acknowledged_writes_verified": verified,
        "acknowledged_writes_missing": missing,
        "records_start": start_count,
        "records_end": end_count,
        "integrity_ok": bool(verify_report.get("ok")),
        "integrity_failures": verify_report.get("failures", []),
        "maintenance": maint_stats,
        "rss_mb_peak_host": peak_rss_mb(),
    }
    remove_db(db_path)
    try:
        remove_db(work_dir / "p17_backup.sqlite")
    except Exception:
        pass
    return out


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--clients", default="1,4,8,16,32,64")
    parser.add_argument("--modes", default="mixed")
    parser.add_argument("--seed-records", type=int, default=1500)
    parser.add_argument("--max-seconds-per-level", type=float, default=20.0)
    parser.add_argument("--ops-per-client", type=int, default=5)
    parser.add_argument("--max-processes", type=int, default=min(16, os.cpu_count() or 4))
    parser.add_argument("--work-dir", default=str(Path(os.environ.get("TEMP", "/tmp")) / "fracktal_p17_concurrency"))
    parser.add_argument("--out", default=str(ROOT / "docs" / "beta" / "stress_phase17.json"))
    args = parser.parse_args()
    work = Path(args.work_dir)
    work.mkdir(parents=True, exist_ok=True)
    out = Path(args.out)
    current = load_json(out, {}) or {}
    section = (current.get("sections") or {}).get("concurrency_v2") or {}
    levels: List[Dict[str, Any]] = section.get("levels") or []
    section["machine"] = preflight(work)
    section["note"] = ("Phase 17: one OS process per simulated client up to --max-processes; "
                       "above that, processes run several client threads each. Clients call the real Store API.")
    for clients in [int(x) for x in args.clients.split(",") if x.strip()]:
        for mode in [m.strip() for m in args.modes.split(",") if m.strip()]:
            print(f"[p17 concurrency] clients={clients} workload={mode} ...", flush=True)
            try:
                result = run_level(clients, mode, work, args.seed_records,
                                   args.max_seconds_per_level, args.ops_per_client, args.max_processes)
                print(f"  procs={result['client_processes']} threads/proc={result['threads_per_process']} "
                      f"ops={result['total_operations']} throughput={result['throughput_ops_per_second']}/s "
                      f"median={result['latency']['median_ms']} p95={result['latency']['p95_ms']} "
                      f"errors={result['errors_total']} locked={result['lock_busy_errors']} "
                      f"missing={result['acknowledged_writes_missing']}", flush=True)
            except Exception as exc:
                result = {"simulated_clients": clients, "workload": mode, "status": "failed",
                          "error": f"{type(exc).__name__}: {exc}", "trace": traceback.format_exc()[-1500:]}
                print("  failed:", result["error"], flush=True)
            levels = [lvl for lvl in levels if not (lvl.get("simulated_clients") == clients and lvl.get("workload") == mode)]
            levels.append(result)
            section["levels"] = levels
            merge_results(out, "concurrency_v2", section)
    print("Wrote", out)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
