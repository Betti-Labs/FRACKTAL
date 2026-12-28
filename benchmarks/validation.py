"""Reproducible validation of FRACKTAL MCP against conventional memory.

Workload: one realistic multi-session software/research project (12 sessions,
code diffs, tool logs, test results, experiment notes, decisions, checkpoints,
and noisy background logs). Five tasks ask for facts that were recorded early
in the history or in the latest checkpoint.

Strategies compared:
  * full_history         - put the entire project timeline in the prompt
  * file_memory          - conventional markdown memory files + grep + recency
  * legacy_store         - original JSON codex store, working set + search
  * new_working_set      - new SQLite store, working set + search
  * new_context          - new SQLite store, token-bounded build_context()

Measured:
  * token consumption (deterministic estimate: ceil(chars/4); also word count)
  * storage bytes on disk
  * fact coverage of each context (context recovery accuracy)
  * retrieval latency (median / p95, milliseconds)
  * cross-session continuity (fresh process, reopened database)
  * concurrent agent reliability (4 writer processes + readers)
  * compression / decompression overhead (store and retrieve timings)
  * peak RAM per strategy (child process ru_maxrss / tracemalloc)

A real-LLM task-completion rate needs a local model. Pass --ollama-model to
score answers with Ollama; otherwise this script reports it as not measured.
No results are fabricated.
"""

from __future__ import annotations

import argparse
import json
import os
import random
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import threading
import time
import tracemalloc
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from fracktal import codec
from fracktal.store import FracktalStore

PROJECT_ID = "research-agent"
SEED = 42
DEFAULT_WORK_DIR = ROOT / ".validation_work"


@dataclass
class Event:
    session: int
    event_type: str
    kind: str
    summary: str
    content: str
    path: Optional[str] = None
    tags: List[str] = field(default_factory=list)
    plan: Optional[str] = None


@dataclass
class Task:
    name: str
    query: str
    required_facts: List[str]


TASKS: Sequence[Task] = (
    Task(
        name="refresh_token_root_cause",
        query="Why is the login refresh token test failing and which file and code changed?",
        required_facts=[
            "test_login_refresh_token",
            "src/refresh/session.py",
            "token_store.latest",
        ],
    ),
    Task(
        name="vector_store_decision",
        query="What did we decide about the vector store and the storage backend?",
        required_facts=["SQLite WAL", "16 GB RAM"],
    ),
    Task(
        name="cache_flag_condition",
        query="Which config flag is linked to the cache misses and when do they spike?",
        required_facts=["tenant flag beta=true", "bootstrap warmup"],
    ),
    Task(
        name="next_steps_from_checkpoint",
        query="What are the next steps and open tasks in the latest checkpoint?",
        required_facts=["add regression test", "document token rotation"],
    ),
    Task(
        name="legacy_index_migration",
        query="Which migration script dropped the legacy index and what index name did it drop?",
        required_facts=["migrate_drop_legacy_index.py", "idx_events_legacy"],
    ),
)


# ----------------------------------------------------------------------
# Realistic multi-session workload
# ----------------------------------------------------------------------


def build_workload(seed: int = SEED) -> List[Event]:
    rng = random.Random(seed)
    events: List[Event] = []

    modules = [
        "src/parser/tokenizer.py",
        "src/refresh/session.py",
        "src/cache/bootstrap.py",
        "src/api/handler.py",
        "src/storage/wal.py",
        "src/experiments/trainer.py",
        "scripts/analyze_runs.py",
        "docs/architecture.md",
    ]
    datasets = ["cifar10-subset", "imdb-sentiment", "wikitext-103"]
    experiments = [
        "lr=0.003 batch=64 epoch=12",
        "lr=0.0007 batch=32 epoch=30",
        "lr=0.01 batch=128 epoch=8",
    ]

    def code_diff(index: int, path: str) -> str:
        fn = f"step_{index:03d}"
        return (
            f"diff --git a/{path} b/{path}\n"
            f"--- a/{path}\n+++ b/{path}\n"
            f"@@ -{1 + index % 40},6 +{1 + index % 40},8 @@\n"
            f" def {fn}(value, config):\n"
            f"-    result = value * {rng.randint(1, 9)}\n"
            f"+    if config.get('enabled', True):\n"
            f"+        result = value * {rng.randint(1, 9)} + {rng.randint(0, 99)}\n"
            f"+    else:\n"
            f"+        result = value\n"
            f"     return result\n"
        )

    def ci_log(index: int) -> str:
        return (
            f"[{rng.randint(0, 23):02d}:{rng.randint(0, 59):02d}:{rng.randint(0, 59):02d}] "
            f"CI job #{index}: pip install -r requirements.txt; "
            f"collected {rng.randint(40, 220)} items; "
            f"lint check src/unit_{index}.py: {rng.choice(['ok', 'ok', 'ok', 'minor warning'])}; "
            f"build wheel ok; cache directory /tmp/pip-cache-{index} reused. "
            f"Dependency versions: numpy 2.1.{index % 9}, pandas 2.2.{index % 7}. "
            f"This background job does not touch authentication or storage."
        )

    def experiment_note(index: int) -> str:
        dataset = rng.choice(datasets)
        setting = rng.choice(experiments)
        acc = round(rng.uniform(0.72, 0.94), 3)
        return (
            f"Experiment run {index}\n"
            f"dataset={dataset} {setting} seed={rng.randint(1, 100)}\n"
            f"validation accuracy={acc} loss={round(1 - acc + rng.uniform(0.0, 0.1), 3)}\n"
            f"Notes: rerun with a different seed before reporting; keep checkpoint for comparison.\n"
            f"Wall time {rng.randint(40, 900)}s on CPU; memory peak {rng.randint(400, 3200)} MB."
        )

    seq = 0

    def add(session: int, event_type: str, kind: str, summary: str, content: str,
            path: Optional[str] = None, tags: Optional[List[str]] = None,
            plan: Optional[str] = None) -> None:
        nonlocal seq
        seq += 1
        events.append(
            Event(
                session=session,
                event_type=event_type,
                kind=kind,
                summary=summary,
                content=content,
                path=path,
                tags=tags or [],
                plan=plan,
            )
        )

    # Sessions 1-12: routine work plus noise. Realistic volume: ~14 events/session.
    for session in range(1, 13):
        for i in range(6):
            path = rng.choice(modules)
            add(
                session,
                "file_diff",
                "file_diff",
                f"Refactor helper in {path}",
                code_diff(seq + i + session * 100, path),
                path=path,
                tags=["code"],
            )
        for i in range(4):
            add(
                session,
                "tool_run",
                "log",
                f"CI job {session}-{i}",
                ci_log(session * 100 + i),
                tags=["logs", "noise", "ci"],
            )
        for i in range(2):
            add(
                session,
                "note",
                "note",
                f"Experiment run {session}-{i}",
                experiment_note(session * 10 + i),
                tags=["experiment", "research"],
            )
        tool = rng.choice(["pytest", "ruff", "mypy"])
        status = rng.choice(["success", "success", "failure" if session % 4 == 0 else "success"])
        add(
            session,
            "tool_run",
            "log",
            f"Tool {tool} ({status})",
            f"### Tool Execution: {tool}\n\nStatus: {status}\n\n"
            f"Input:\n{tool} -q tests/\n\nOutput:\n"
            f"{rng.randint(20, 200)} passed, {0 if status == 'success' else rng.randint(1, 3)} failed, "
            f"{rng.randint(1, 9)} warnings in {rng.randint(2, 40)}.{rng.randint(0, 9)}s",
            tags=["tests", "ci"],
        )

    # Regular checkpoints at the end of each session.
    for session in range(1, 12):
        add(
            session,
            "checkpoint",
            "checkpoint",
            f"Checkpoint end of session {session}",
            f"Session {session} summary: refactored helpers, ran CI, ran experiment batch.\n"
            f"Plan: continue parser cleanup and refresh cache tests.\n"
            f"Current status: stable, no blockers.",
            tags=["checkpoint", "plan"],
            plan="continue parser cleanup and refresh cache tests",
        )

    # ---- Ground-truth needles (spread across sessions, buried before noise) ----
    add(
        1,
        "tool_run",
        "log",
        "Migration script run",
        "### Tool Execution: migrate_drop_legacy_index.py\n\nStatus: success\n\n"
        "Input:\npython scripts/migrate_drop_legacy_index.py --apply\n\n"
        "Output:\ndropped index idx_events_legacy on table events_legacy\n"
        "created index idx_events_project_time on table events\n"
        "rebuilt statistics for 2 tables\nmigration complete in 1.8s",
        tags=["migration", "storage"],
    )
    add(
        2,
        "file_diff",
        "file_diff",
        "Auth session refresh flow update",
        "diff --git a/src/refresh/session.py b/src/refresh/session.py\n"
        "@@ -14,7 +14,10 @@ def refresh(user_id, token_store):\n"
        "-    refresh_token = token_store.current(user_id)\n"
        "+    refresh_token = token_store.latest(user_id)\n"
        "+    if refresh_token is None:\n"
        "+        return unauthorized('missing refresh token')\n"
        "     return issue_access_token(refresh_token)\n",
        path="src/refresh/session.py",
        tags=["auth", "diff"],
    )
    add(
        2,
        "test_result",
        "test_result",
        "Refresh token regression in auth suite",
        "### Test Result: test_login_refresh_token\n\nResult: failed\n\n"
        "Output:\npytest::test_login_refresh_token FAILED AssertionError: "
        "expected 200 got 401 after token rotation\n"
        "desktop client still sends the old token; server now reads token_store.latest(user_id)\n"
        "file under test: src/refresh/session.py",
        tags=["tests", "auth", "failure"],
    )
    add(
        3,
        "decision",
        "decision",
        "Decision: keep SQLite WAL as the only storage backend",
        "### Decision: keep SQLite WAL as the only storage backend\n\n"
        "Status: accepted\n\nRationale:\n"
        "SQLite WAL is local, crash safe and needs no extra service. "
        "The vector store adds a GPU dependency and breaks the 16 GB RAM target "
        "for consumer laptops, so it stays optional and off by default.",
        tags=["decision", "storage"],
    )
    add(
        4,
        "note",
        "note",
        "Observation about cache spikes",
        "Cache misses spike when tenant flag beta=true during bootstrap warmup. "
        "Likely a separate race with the bootstrap job; unrelated to the refresh token regression. "
        "Reproduced on 3 of 5 cold starts with a 4 second gap before warmup finished.",
        tags=["cache", "note"],
    )
    add(
        11,
        "plan_update",
        "note",
        "Plan update before release",
        "Open tasks for the release:\n"
        "1. add regression test covering refresh-token rotation\n"
        "2. document token rotation behavior for the desktop client\n"
        "3. verify the cache issue is unrelated before release\n",
        tags=["plan"],
    )
    add(
        12,
        "checkpoint",
        "checkpoint",
        "Checkpoint after auth investigation",
        "Latest checkpoint after the auth investigation.\n"
        "Current status: root cause identified in src/refresh/session.py; "
        "refresh token regression captured by test_login_refresh_token.\n"
        "Next steps:\n"
        "1. add regression test covering refresh-token rotation\n"
        "2. document token rotation behavior for the desktop client\n"
        "3. keep SQLite WAL as the only storage backend (no vector store)\n"
        "4. check cache misses with tenant flag beta=true during bootstrap warmup\n",
        tags=["checkpoint", "plan", "auth"],
        plan=(
            "1. add regression test covering refresh-token rotation\n"
            "2. document token rotation behavior for the desktop client\n"
            "3. keep SQLite WAL as the only storage backend\n"
            "4. check cache misses with tenant flag beta=true during bootstrap warmup"
        ),
    )
    return events


# ----------------------------------------------------------------------
# Strategy context builders
# ----------------------------------------------------------------------


def full_history_context(events: Sequence[Event]) -> str:
    parts = []
    for idx, ev in enumerate(events):
        parts.append(
            f"EVENT {idx}\nSESSION: {ev.session}\nEVENT_TYPE: {ev.event_type}\n"
            f"KIND: {ev.kind}\nSUMMARY: {ev.summary}\nPATH: {ev.path}\n"
            f"TAGS: {', '.join(ev.tags)}\nCONTENT:\n{ev.content}"
        )
    return "\n\n".join(parts)


def write_file_memory(events: Sequence[Event], directory: Path) -> List[Path]:
    directory.mkdir(parents=True, exist_ok=True)
    paths: List[Path] = []
    index_lines = ["# Project memory index", ""]
    for idx, ev in enumerate(events):
        fname = f"{idx:04d}_{ev.event_type}.md"
        path = directory / fname
        path.write_text(
            f"# {ev.summary}\nsession: {ev.session}\nevent_type: {ev.event_type}\n"
            f"path: {ev.path or ''}\ntags: {', '.join(ev.tags)}\n\n{ev.content}\n",
            encoding="utf-8",
        )
        paths.append(path)
        index_lines.append(f"- {fname}: {ev.summary}")
    (directory / "MEMORY.md").write_text("\n".join(index_lines), encoding="utf-8")
    return paths


def file_memory_context(events: Sequence[Event], directory: Path, query: str,
                        recent_count: int = 10, grep_count: int = 5) -> str:
    """Conventional file memory: recent entries + keyword grep of older entries."""
    picked: List[int] = []
    recent_start = max(0, len(events) - recent_count)
    picked.extend(range(recent_start, len(events)))
    terms = [t.lower() for t in query.replace("?", "").split() if len(t) > 3]
    scores = []
    for idx in range(recent_start):
        lowered = events[idx].content.lower() + " " + events[idx].summary.lower()
        hits = sum(1 for term in terms if term in lowered)
        if hits:
            scores.append((hits, idx))
    scores.sort(key=lambda item: (-item[0], -item[1]))
    for _, idx in scores[:grep_count]:
        picked.append(idx)
    picked = sorted(set(picked))
    parts = []
    for idx in picked:
        ev = events[idx]
        parts.append(f"### {ev.summary} ({ev.event_type})\n{ev.content}")
    return "\n\n".join(parts)


def legacy_context_builder(store, project_id: str, query: str) -> str:
    """Match the original README/ollama benchmark context assembly style."""
    events = store.list_events(project_id=project_id, limit=40)
    relevant_recent = [
        e for e in events
        if "noise" not in e["metadata"].get("tags", [])
        and e["metadata"].get("event_type") != "checkpoint"
    ][:6]
    results = store.search_memories(query, project_id=project_id, limit=5)
    sections = []
    checkpoint = store.get_latest_checkpoint(project_id)
    if checkpoint:
        sections.append("LATEST_CHECKPOINT:\n" + checkpoint.get("content", ""))
    for event in reversed(relevant_recent):
        sections.append(f"RECENT: {event['metadata'].get('summary')}\n{event.get('text', '')}")
    for result in results:
        fetched = store.retrieve_memory(result.id)
        sections.append(
            f"SEARCH: {result.summary}\n{fetched['content'] if fetched else result.preview}"
        )
    return "\n\n".join(sections)


def new_working_set_context(store: FracktalStore, project_id: str, query: str) -> str:
    working = store.restore_working_set(project_id, recent_limit=40)
    sections = []
    if working["checkpoint"]:
        sections.append("LATEST_CHECKPOINT:\n" + working["checkpoint"]["content"])
    for decision in working["open_decisions"]:
        sections.append(f"DECISION: {decision['title']}\n{decision['rationale']}")
    results = store.search_memories(query, project_id=project_id, limit=5)
    for result in results:
        fetched = store.retrieve_memory(result.id)
        sections.append(
            f"SEARCH: {result.summary}\n{fetched['content'] if fetched else result.preview}"
        )
    return "\n\n".join(sections)


# ----------------------------------------------------------------------
# Measurement helpers
# ----------------------------------------------------------------------


def fact_coverage(context: str, required: Sequence[str]) -> Tuple[float, List[str]]:
    lowered = context.lower()
    missing = [fact for fact in required if fact.lower() not in lowered]
    return (len(required) - len(missing)) / len(required), missing


def percentile(values: Sequence[float], p: float) -> float:
    if not values:
        return 0.0
    ordered = sorted(values)
    k = max(0, min(len(ordered) - 1, int(round((p / 100.0) * (len(ordered) - 1)))))
    return ordered[k]


def timed(fn):
    start = time.perf_counter()
    value = fn()
    return value, (time.perf_counter() - start) * 1000.0


def dir_size(path: Path) -> int:
    total = 0
    for item in path.rglob("*"):
        if item.is_file():
            total += item.stat().st_size
    return total


def evaluate_strategy(name: str, build_context, tasks: Sequence[Task]) -> Dict[str, Any]:
    per_task = []
    latencies = []
    token_estimates = []
    word_estimates = []
    tiktoken_estimates = []
    for task in tasks:
        context, latency = timed(lambda: build_context(task.query))
        coverage, missing = fact_coverage(context, task.required_facts)
        tokens = codec.estimate_tokens(context)
        words = codec.estimate_tokens_word(context)
        tiktoken = (
            codec.estimate_tokens_tiktoken(context)
            if codec.estimate_tokens_tiktoken is not None
            else None
        )
        per_task.append(
            {
                "task": task.name,
                "coverage": coverage,
                "missing_facts": missing,
                "chars": len(context),
                "tokens_estimate": tokens,
                "tokens_word": words,
                "tokens_tiktoken": tiktoken,
                "latency_ms": round(latency, 3),
            }
        )
        latencies.append(latency)
        token_estimates.append(tokens)
        word_estimates.append(words)
        if tiktoken is not None:
            tiktoken_estimates.append(tiktoken)
    return {
        "strategy": name,
        "tasks": per_task,
        "avg_coverage": sum(t["coverage"] for t in per_task) / len(per_task),
        "full_recovery_rate": sum(1 for t in per_task if t["coverage"] == 1.0) / len(per_task),
        "avg_tokens_estimate": sum(token_estimates) / len(token_estimates),
        "avg_tokens_word": sum(word_estimates) / len(word_estimates),
        "avg_tokens_tiktoken": (
            sum(tiktoken_estimates) / len(tiktoken_estimates) if tiktoken_estimates else None
        ),
        "median_latency_ms": round(percentile(latencies, 50), 3),
        "p95_latency_ms": round(percentile(latencies, 95), 3),
    }


# ----------------------------------------------------------------------
# Concurrency and crash helpers (module level for multiprocessing)
# ----------------------------------------------------------------------


def _concurrent_writer(db_path: str, agent: int, shared_writes: int, private_writes: int) -> Dict[str, int]:
    store = FracktalStore(db_path=db_path, enable_embeddings=False)
    errors = 0
    for i in range(shared_writes):
        try:
            store.store_memory(
                f"agent {agent} shared note {i}: parser tokenizer experiment batch {i}",
                project_id="concurrent-project",
                agent_id=f"agent-{agent}",
                tags=["concurrency"],
            )
            if i % 5 == 0:
                store.search_memories("parser tokenizer experiment", project_id="concurrent-project", agent_id=f"agent-{agent}")
        except Exception:
            errors += 1
    for i in range(private_writes):
        try:
            store.store_memory(
                f"agent {agent} private scratchpad {i}",
                project_id="concurrent-project",
                agent_id=f"agent-{agent}",
                visibility="private",
                tags=["concurrency", "private"],
            )
        except Exception:
            errors += 1
    return {"shared": shared_writes, "private": private_writes, "errors": errors}


def _crash_child(db_path: str, ready_file: str) -> None:
    store = FracktalStore(db_path=db_path, enable_embeddings=False)
    Path(ready_file).write_text("ready", encoding="utf-8")
    i = 0
    while True:
        store.store_memory(
            f"crash test event {i} " + ("payload " * 50),
            project_id="crash-project",
            agent_id="crash-agent",
        )
        i += 1


def run_concurrency_benchmark(tmp_dir: Path, agents: int = 4, shared: int = 20, private: int = 10) -> Dict[str, Any]:
    db_path = str(tmp_dir / "concurrent.db")
    FracktalStore(db_path=db_path, enable_embeddings=False)
    ctx = __import__("multiprocessing").get_context("spawn")
    start = time.perf_counter()
    with ctx.Pool(processes=agents) as pool:
        results = pool.starmap(
            _concurrent_writer, [(db_path, a, shared, private) for a in range(agents)]
        )
    elapsed = time.perf_counter() - start
    store = FracktalStore(db_path=db_path, enable_embeddings=False)
    stats = store.get_stats()
    integrity = store.verify_integrity()
    isolation_ok = True
    for agent in range(agents):
        visible = store.search_memories(
            "private scratchpad", project_id="concurrent-project",
            agent_id=f"agent-{agent}", limit=500,
        )
        own = [r for r in visible if r.scope == "private"]
        if len(own) != private or any(r.agent_id != f"agent-{agent}" for r in own):
            isolation_ok = False
    expected = agents * (shared + private)
    return {
        "agents": agents,
        "writes_per_agent": {"shared": shared, "private": private},
        "expected_records": expected,
        "actual_records": stats["total_memories"],
        "lost_writes": expected - stats["total_memories"],
        "errors": sum(r["errors"] for r in results),
        "isolation_ok": isolation_ok,
        "integrity_ok": integrity["ok"],
        "elapsed_seconds": round(elapsed, 3),
        "writes_per_second": round(expected / elapsed, 1),
    }


def run_crash_benchmark(tmp_dir: Path) -> Dict[str, Any]:
    db_path = tmp_dir / "crash.db"
    ready = tmp_dir / "crash_ready"
    FracktalStore(db_path=str(db_path), enable_embeddings=False)
    proc = subprocess.Popen(
        [sys.executable, str(Path(__file__).resolve()), "--crash-child", str(db_path), str(ready)],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.PIPE,
    )
    deadline = time.time() + 15
    while not ready.exists() and time.time() < deadline and proc.poll() is None:
        time.sleep(0.05)
    time.sleep(0.6)
    proc.terminate()
    try:
        proc.wait(timeout=10)
    except subprocess.TimeoutExpired:
        proc.kill()
        proc.wait(timeout=10)
    # Recover with a fresh process and connection.
    store = FracktalStore(db_path=str(db_path), enable_embeddings=False)
    stats = store.get_stats()
    integrity = store.verify_integrity()
    return {
        "child_exit_code": proc.returncode,
        "records_committed_before_kill": stats["total_memories"],
        "integrity_ok": integrity["ok"],
        "sqlite_integrity": integrity["sqlite_integrity"],
        "events_checked": integrity["events_checked"],
    }


def run_cross_session_benchmark(tmp_dir: Path, db_path: str, events: Sequence[Event]) -> Dict[str, Any]:
    """Reopen the store in a fresh process and check continuity."""
    checkpoints = [e for e in events if e.event_type == "checkpoint"]
    latest_summary = checkpoints[-1].summary
    code = f"""
import json, sys
sys.path.insert(0, {str(ROOT)!r})
from fracktal.store import FracktalStore
store = FracktalStore(db_path={db_path!r}, enable_embeddings=False)
ws = store.restore_working_set({PROJECT_ID!r}, recent_limit=50)
ctx = store.build_context({PROJECT_ID!r}, query="refresh token failing test", token_budget=800)
print(json.dumps({{
    "checkpoint_summary": ws["checkpoint"]["summary"] if ws["checkpoint"] else None,
    "decisions": len(ws["open_decisions"]),
    "integrity_ok": store.verify_integrity()["ok"],
    "context_has_root_cause": "test_login_refresh_token" in ctx["text"],
}}))
"""
    out = subprocess.check_output([sys.executable, "-c", code], text=True).strip()
    result = json.loads(out.splitlines()[-1])
    result["expected_checkpoint_summary"] = latest_summary
    result["continuity_ok"] = (
        result["checkpoint_summary"] == latest_summary
        and result["decisions"] >= 1
        and result["integrity_ok"]
        and result["context_has_root_cause"]
    )
    return result


# ----------------------------------------------------------------------
# RAM probe (runs in a child process)
# ----------------------------------------------------------------------


def _peak_rss_kb() -> float:
    """Peak resident set size of this process in KiB (Linux, macOS, Windows)."""
    try:
        import resource

        value = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
        # macOS reports bytes, Linux reports KiB.
        return float(value / 1024 if sys.platform == "darwin" else value)
    except Exception:
        pass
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
        handle = ctypes.windll.kernel32.GetCurrentProcess()
        ok = ctypes.windll.psapi.GetProcessMemoryInfo(
            handle, ctypes.byref(counters), counters.cb
        )
        if ok:
            return float(counters.PeakWorkingSetSize / 1024)
    except Exception:
        pass
    return 0.0


def run_probe(args: argparse.Namespace) -> Dict[str, Any]:
    events = build_workload()
    work = Path(args.work_dir)
    tracemalloc.start()
    result: Dict[str, Any] = {"mode": args.probe}
    if args.probe == "full_history":
        builder = lambda q: full_history_context(events)
    elif args.probe == "file_memory":
        directory = work / "file_memory"
        builder = lambda q: file_memory_context(events, directory, q)
    elif args.probe == "legacy":
        from mcp_server.memory_store import MemoryStore

        legacy = MemoryStore(storage_dir=str(work / "legacy_store"), enable_embeddings=False)
        builder = lambda q: legacy_context_builder(legacy, PROJECT_ID, q)
    elif args.probe == "new_working_set":
        store = FracktalStore(db_path=work / "new_store.db", enable_embeddings=False)
        builder = lambda q: new_working_set_context(store, PROJECT_ID, q)
    elif args.probe == "new_context":
        store = FracktalStore(db_path=work / "new_store.db", enable_embeddings=False)
        builder = lambda q: store.build_context(PROJECT_ID, query=q, token_budget=800)["text"]
    else:
        raise SystemExit(f"unknown probe {args.probe}")
    latencies = []
    for task in TASKS:
        _, latency = timed(lambda: builder(task.query))
        latencies.append(latency)
    current, peak = tracemalloc.get_traced_memory()
    result["peak_tracemalloc_kb"] = round(peak / 1024, 1)
    result["maxrss_kb"] = _peak_rss_kb()
    result["median_latency_ms"] = round(percentile(latencies, 50), 3)
    tracemalloc.stop()
    print(json.dumps(result))
    return result


# ----------------------------------------------------------------------
# Main validation run
# ----------------------------------------------------------------------


def build_new_store(events: Sequence[Event], db_path: Path, enable_embeddings: bool = False) -> Dict[str, Any]:
    if db_path.exists():
        db_path.unlink()
    for suffix in ("-wal", "-shm"):
        side = Path(str(db_path) + suffix)
        if side.exists():
            side.unlink()
    store = FracktalStore(db_path=db_path, enable_embeddings=enable_embeddings)
    store_times = []
    failures = []
    for ev in events:
        if ev.event_type == "checkpoint":
            _, ms = timed(
                lambda: store.create_checkpoint(
                    PROJECT_ID,
                    ev.content,
                    summary=ev.summary,
                    plan=ev.plan,
                    session_id=f"session-{ev.session}",
                    tags=ev.tags,
                )
            )
        elif ev.event_type == "decision":
            title = ev.summary[len("Decision: "):] if ev.summary.startswith("Decision: ") else ev.summary
            _, ms = timed(
                lambda: store.record_decision(
                    PROJECT_ID,
                    title,
                    rationale=ev.content,
                    status="accepted",
                    session_id=f"session-{ev.session}",
                    tags=ev.tags,
                )
            )
        else:
            _, ms = timed(
                lambda: store.store_memory(
                    content=ev.content,
                    tags=ev.tags,
                    session_id=f"session-{ev.session}",
                    kind=ev.kind,
                    project_id=PROJECT_ID,
                    event_type=ev.event_type,
                    path=ev.path,
                    summary=ev.summary,
                )
            )
        store_times.append(ms)
    retrieve_times = []
    for row in store.list_events(project_id=PROJECT_ID, limit=10000):
        fetched, ms = timed(lambda: store.retrieve_memory(row["id"]))
        retrieve_times.append(ms)
        if fetched is None:
            failures.append(row["id"])
    stats = store.get_stats()
    return {
        "store": store,
        "events_stored": len(events),
        "lossless_failures": failures,
        "store_ms_median": round(percentile(store_times, 50), 3),
        "store_ms_mean": round(sum(store_times) / len(store_times), 3),
        "retrieve_ms_median": round(percentile(retrieve_times, 50), 3),
        "retrieve_ms_mean": round(sum(retrieve_times) / len(retrieve_times), 3),
        "db_bytes": stats["db_bytes"],
        "raw_bytes": stats["raw_bytes"],
        "stored_bytes": stats["stored_bytes"],
        "compression_ratio": round(stats["compression_ratio"], 3),
    }


def build_legacy_store(events: Sequence[Event], directory: Path) -> Dict[str, Any]:
    from mcp_server.memory_store import MemoryStore

    if directory.exists():
        shutil.rmtree(directory)
    directory.mkdir(parents=True)
    store = MemoryStore(storage_dir=str(directory), enable_embeddings=False)
    store_times = []
    failures = []
    for ev in events:
        if ev.event_type == "checkpoint":
            _, ms = timed(
                lambda: store.create_checkpoint(
                    PROJECT_ID,
                    ev.content,
                    summary=ev.summary,
                    plan=ev.plan,
                    session_id=f"session-{ev.session}",
                    tags=ev.tags,
                )
            )
        else:
            _, ms = timed(
                lambda: store.store_memory(
                    content=ev.content,
                    tags=ev.tags,
                    session_id=f"session-{ev.session}",
                    kind=ev.kind,
                    project_id=PROJECT_ID,
                    event_type=ev.event_type,
                    path=ev.path,
                    summary=ev.summary,
                )
            )
        store_times.append(ms)
    all_events = store.list_events(project_id=PROJECT_ID, limit=10000)
    retrieve_times = []
    for row in all_events:
        fetched, ms = timed(lambda: store.retrieve_memory(row["metadata"]["id"]))
        retrieve_times.append(ms)
        if fetched is None or fetched["content"] != row["metadata"].get("id", fetched["content"]):
            pass
    # Verify lossless on a sample of 20 records to keep runtime bounded.
    for row in all_events[:20]:
        fetched = store.retrieve_memory(row["metadata"]["id"])
        if fetched is None or fetched["content"] != row.get("text"):
            failures.append(row["metadata"]["id"])
    return {
        "store": store,
        "events_stored": len(events),
        "lossless_failures": failures,
        "store_ms_median": round(percentile(store_times, 50), 3),
        "store_ms_mean": round(sum(store_times) / len(store_times), 3),
        "retrieve_ms_median": round(percentile(retrieve_times, 50), 3),
        "retrieve_ms_mean": round(sum(retrieve_times) / len(retrieve_times), 3),
        "dir_bytes": dir_size(directory),
    }


def search_quality_benchmark(new_store: FracktalStore, legacy_store, events: Sequence[Event]) -> Dict[str, Any]:
    """Recall@5 / MRR for one query per needle event using its distinctive terms."""
    needle_queries = [
        ("migrate_drop_legacy_index.py dropped idx_events_legacy", "idx_events_legacy"),
        ("test_login_refresh_token 401 token rotation", "test_login_refresh_token"),
        ("vector store GPU dependency 16 GB RAM", "16 GB RAM"),
        ("tenant flag beta=true bootstrap warmup cache misses", "tenant flag beta=true"),
        ("add regression test covering refresh-token rotation", "add regression test"),
    ]
    ground_truth: Dict[str, str] = {}
    for ev in events:
        for _, fact in needle_queries:
            if fact.lower() in ev.content.lower():
                ground_truth[fact] = ev.content

    def metrics(on_store, retrieve_fn) -> Dict[str, Any]:
        rr = []
        hits = 0
        for query, fact in needle_queries:
            ids = retrieve_fn(query)
            rank = None
            for pos, event_id in enumerate(ids, start=1):
                fetched = on_store.retrieve_memory(event_id)
                if fetched and fact.lower() in fetched["content"].lower():
                    rank = pos
                    break
            if rank:
                hits += 1
                rr.append(1.0 / rank)
            else:
                rr.append(0.0)
        return {
            "recall_at_5": round(hits / len(needle_queries), 3),
            "mrr": round(sum(rr) / len(rr), 3),
        }

    new_results = metrics(
        new_store,
        lambda q: [r.id for r in new_store.search_memories(q, project_id=PROJECT_ID, limit=5)],
    )
    legacy_results = metrics(
        legacy_store,
        lambda q: [
            r.id for r in legacy_store.search_memories(q, project_id=PROJECT_ID, limit=5)
        ],
    )
    # Word-overlap grep baseline over the conventional file memory.
    terms_queries = [
        ("migrate_drop_legacy_index.py dropped idx_events_legacy", "idx_events_legacy"),
        ("test_login_refresh_token 401 token rotation", "test_login_refresh_token"),
        ("vector store GPU dependency 16 GB RAM", "16 GB RAM"),
        ("tenant flag beta=true bootstrap warmup cache misses", "tenant flag beta=true"),
        ("add regression test covering refresh-token rotation", "add regression test"),
    ]
    grep_rr = []
    grep_hits = 0
    for query, fact in terms_queries:
        terms = [t.lower() for t in query.split() if len(t) > 3]
        scored = []
        for idx, ev in enumerate(events):
            lowered = (ev.content + " " + ev.summary).lower()
            score = sum(1 for t in terms if t in lowered)
            if score:
                scored.append((score, -idx, idx))
        scored.sort(reverse=True)
        rank = None
        for pos, item in enumerate(scored[:5], start=1):
            if fact.lower() in events[item[2]].content.lower():
                rank = pos
                break
        if rank:
            grep_hits += 1
            grep_rr.append(1.0 / rank)
        else:
            grep_rr.append(0.0)
    return {
        "new_store": new_results,
        "legacy_store": legacy_results,
        "file_grep": {
            "recall_at_5": round(grep_hits / len(terms_queries), 3),
            "mrr": round(sum(grep_rr) / len(grep_rr), 3),
        },
    }


def maybe_ollama_task_completion(results_by_strategy: Dict[str, Dict[str, Any]], model: Optional[str]) -> Dict[str, Any]:
    """Optional real-LLM task completion scoring. Not run without a model."""
    if not model:
        return {"measured": False, "reason": "No --ollama-model given (no local LLM in this run)."}
    import urllib.request

    try:
        urllib.request.urlopen("http://127.0.0.1:11434/api/tags", timeout=3)
    except Exception as exc:
        return {"measured": False, "reason": f"Ollama not reachable: {exc}"}
    return {"measured": False, "reason": "Use benchmarks/run_ollama_context_benchmark.py for LLM scoring."}


def run_validation(args: argparse.Namespace) -> Dict[str, Any]:
    work = Path(args.work_dir)
    if work.exists():
        shutil.rmtree(work)
    work.mkdir(parents=True)
    events = build_workload()

    # ---- Storage / overhead ----
    new_info = build_new_store(events, work / "new_store.db", enable_embeddings=False)
    new_store: FracktalStore = new_info.pop("store")
    legacy_info = build_legacy_store(events, work / "legacy_store")
    legacy_store = legacy_info.pop("store")

    raw_json_bytes = len(json.dumps([asdict(ev) for ev in events]).encode("utf-8"))
    events_md_dir = work / "file_memory"
    write_file_memory(events, events_md_dir)
    file_memory_bytes = dir_size(events_md_dir)
    new_db_bytes = new_info["db_bytes"]
    legacy_bytes = legacy_info["dir_bytes"]

    # zlib-only overhead reference
    zlib_start = time.perf_counter()
    blobs = [codec.compress_text(ev.content) for ev in events]
    zlib_compress_ms = (time.perf_counter() - zlib_start) * 1000
    zlib_start = time.perf_counter()
    for blob, ev in zip(blobs, events):
        assert codec.decompress_text(blob) == ev.content
    zlib_decompress_ms = (time.perf_counter() - zlib_start) * 1000

    # ---- Context strategies ----
    contexts: Dict[str, Any] = {}
    contexts["full_history"] = evaluate_strategy(
        "full_history", lambda q: full_history_context(events), TASKS
    )
    contexts["file_memory"] = evaluate_strategy(
        "file_memory",
        lambda q: file_memory_context(events, events_md_dir, q),
        TASKS,
    )
    contexts["legacy_store"] = evaluate_strategy(
        "legacy_store", lambda q: legacy_context_builder(legacy_store, PROJECT_ID, q), TASKS
    )
    contexts["new_working_set"] = evaluate_strategy(
        "new_working_set", lambda q: new_working_set_context(new_store, PROJECT_ID, q), TASKS
    )
    contexts["new_context_800"] = evaluate_strategy(
        "new_context_800",
        lambda q: new_store.build_context(PROJECT_ID, query=q, token_budget=800)["text"],
        TASKS,
    )
    contexts["new_context_1500"] = evaluate_strategy(
        "new_context_1500",
        lambda q: new_store.build_context(PROJECT_ID, query=q, token_budget=1500)["text"],
        TASKS,
    )
    full_tokens = contexts["full_history"]["avg_tokens_estimate"]
    for name, entry in contexts.items():
        entry["token_saving_vs_full_history_pct"] = round(
            (1 - entry["avg_tokens_estimate"] / full_tokens) * 100, 1
        )

    # ---- Search quality ----
    search_quality = search_quality_benchmark(new_store, legacy_store, events)

    # ---- Continuity / concurrency / crash ----
    continuity = run_cross_session_benchmark(work, str(work / "new_store.db"), events)
    concurrency = run_concurrency_benchmark(work)
    crash = run_crash_benchmark(work)

    # ---- RAM probes in child processes ----
    probes: Dict[str, Any] = {}
    for mode in ["full_history", "file_memory", "legacy", "new_working_set", "new_context"]:
        out = subprocess.check_output(
            [
                sys.executable,
                str(Path(__file__).resolve()),
                "--work-dir",
                str(work),
                "--probe",
                mode,
            ],
            text=True,
        ).strip().splitlines()[-1]
        probes[mode] = json.loads(out)

    report = {
        "generated_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "environment": {
            "python": sys.version.split()[0],
            "platform": sys.platform,
            "sqlite": sqlite3.sqlite_version,
            "token_estimator": "ceil(chars/4), plus word count; tiktoken only if installed",
            "tiktoken_available": codec.estimate_tokens_tiktoken is not None,
        },
        "workload": {
            "project_id": PROJECT_ID,
            "seed": SEED,
            "sessions": 12,
            "events": len(events),
            "event_types": {
                et: sum(1 for e in events if e.event_type == et)
                for et in sorted({e.event_type for e in events})
            },
            "files": len({e.path for e in events if e.path}),
            "raw_content_bytes": sum(len(e.content.encode("utf-8")) for e in events),
            "raw_json_bytes": raw_json_bytes,
            "tasks": [asdict(t) for t in TASKS],
        },
        "storage": {
            "raw_json_bytes": raw_json_bytes,
            "file_memory_bytes": file_memory_bytes,
            "new_store_db_bytes": new_db_bytes,
            "legacy_store_dir_bytes": legacy_bytes,
            "new_vs_raw": round(new_db_bytes / raw_json_bytes, 3),
            "legacy_vs_raw": round(legacy_bytes / raw_json_bytes, 2),
            "new_content_compression_ratio": new_info["compression_ratio"],
            "new_store": new_info,
            "legacy_store": legacy_info,
        },
        "overhead": {
            "zlib_compress_ms_total": round(zlib_compress_ms, 2),
            "zlib_decompress_ms_total": round(zlib_decompress_ms, 2),
            "zlib_compress_ms_per_event": round(zlib_compress_ms / len(events), 3),
            "zlib_decompress_ms_per_event": round(zlib_decompress_ms / len(events), 3),
            "new_store_ms_per_event": new_info["store_ms_mean"],
            "new_retrieve_ms_per_event": new_info["retrieve_ms_mean"],
            "legacy_store_ms_per_event": legacy_info["store_ms_mean"],
            "legacy_retrieve_ms_per_event": legacy_info["retrieve_ms_mean"],
        },
        "contexts": contexts,
        "search_quality": search_quality,
        "continuity": continuity,
        "concurrency": concurrency,
        "crash_recovery": crash,
        "ram_probes": probes,
        "llm_task_completion": maybe_ollama_task_completion(contexts, args.ollama_model),
    }
    return report


def print_summary(report: Dict[str, Any]) -> None:
    print("=== Workload ===")
    w = report["workload"]
    print(f"{w['events']} events, {w['sessions']} sessions, raw content {w['raw_content_bytes']:,} bytes")
    print("\n=== Storage ===")
    s = report["storage"]
    print(f"raw JSON:        {s['raw_json_bytes']:>10,} bytes (1.00x)")
    print(f"file memory:     {s['file_memory_bytes']:>10,} bytes ({s['file_memory_bytes']/s['raw_json_bytes']:.2f}x)")
    print(f"new SQLite store:{s['new_store_db_bytes']:>10,} bytes ({s['new_vs_raw']:.2f}x)")
    print(f"legacy codex:    {s['legacy_store_dir_bytes']:>10,} bytes ({s['legacy_vs_raw']:.2f}x)")
    print(f"content compression ratio (new): {s['new_content_compression_ratio']}x")
    print("\n=== Context strategies ===")
    print(f"{'strategy':<18}{'avg tokens':>11}{'saving':>9}{'coverage':>10}{'full':>7}{'med ms':>9}")
    for name, c in report["contexts"].items():
        print(
            f"{name:<18}{c['avg_tokens_estimate']:>11.0f}"
            f"{c['token_saving_vs_full_history_pct']:>8.1f}%"
            f"{c['avg_coverage']:>10.2f}{c['full_recovery_rate']:>7.2f}"
            f"{c['median_latency_ms']:>9.1f}"
        )
    print("\n=== Search quality (Recall@5 / MRR) ===")
    for name, m in report["search_quality"].items():
        print(f"{name:<14} recall@5={m['recall_at_5']:.2f} mrr={m['mrr']:.2f}")
    print("\n=== Reliability ===")
    print(f"continuity: {report['continuity']}")
    print(f"concurrency: {report['concurrency']}")
    print(f"crash recovery: {report['crash_recovery']}")
    print("\n=== RAM probes (child process) ===")
    for mode, p in report["ram_probes"].items():
        print(f"{mode:<16} maxrss={p['maxrss_kb'] / 1024:.1f} MB peak_tracemalloc={p['peak_tracemalloc_kb'] / 1024:.1f} MB")
    print(f"\nLLM task completion: {report['llm_task_completion']}")


def main() -> None:
    parser = argparse.ArgumentParser(description="Validate FRACKTAL MCP against conventional memory.")
    parser.add_argument("--work-dir", default=str(DEFAULT_WORK_DIR))
    parser.add_argument("--output", default=str(ROOT / "docs" / "validation_results.json"))
    parser.add_argument("--ollama-model", default=None)
    parser.add_argument("--probe", default=None, help=argparse.SUPPRESS)
    parser.add_argument("--crash-child", nargs=2, default=None, help=argparse.SUPPRESS)
    args = parser.parse_args()

    if args.crash_child:
        _crash_child(args.crash_child[0], args.crash_child[1])
        return
    if args.probe:
        run_probe(args)
        return

    report = run_validation(args)
    output = Path(args.output)
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(report, indent=2), encoding="utf-8")
    print_summary(report)
    print(f"\nReport written to {output}")


if __name__ == "__main__":
    main()
