#!/usr/bin/env python3
"""Seed a realistic demo database for Phase 15 screenshots and manual checks.

Usage: python scripts/seed_phase15_demo.py /path/to/demo.sqlite

This is a demo helper. It is not used by the product at runtime.
"""

from __future__ import annotations

import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from fracktal.session import end_session, start_session  # noqa: E402
from fracktal.store import FracktalStore  # noqa: E402


def seed(db_path: Path) -> None:
    if db_path.exists():
        db_path.unlink()
    for suffix in ("-wal", "-shm"):
        side = Path(str(db_path) + suffix)
        if side.exists():
            side.unlink()
    store = FracktalStore(db_path=db_path, enable_embeddings=False)
    now = time.time()
    project = "fracktal"
    s1, s2, s3 = "sess-2026-12-27-arch", "sess-2026-12-28-compaction", "sess-2026-12-29-command-center"

    def mem(content, summary, memory_type="note", tags=None, session_id=s1, agent_id="freebuff", importance=None, created_offset=0):
        mid = store.store_memory(
            content, project_id=project, session_id=session_id, agent_id=agent_id,
            summary=summary, memory_type=memory_type, tags=tags or [], importance=importance,
        )
        if created_offset:
            with store._write() as conn:
                conn.execute("UPDATE events SET created_at = created_at - ? WHERE id = ?", (created_offset, mid))
        return mid

    # Session 1: architecture decisions and first failures.
    mem("Fracktal uses a single SQLite database in WAL mode. All writes use BEGIN IMMEDIATE with a busy timeout. Crash recovery replays the WAL.", "Storage backend: SQLite WAL only", "decision", ["architecture", "sqlite", "verified"], s1, "freebuff", 0.92, 3600 * 26)
    store.record_decision(project, "Use SQLite WAL as the only storage backend", "Single file, crash safe, local first, no server process for users to manage.", status="accepted", session_id=s1, agent_id="freebuff")
    store.record_decision(project, "Use PostgreSQL for shared team storage", "Rejected for beta: requires a server, contradicts local-first privacy promise.", status="superseded", session_id=s1, agent_id="freebuff")
    store.record_decision(project, "Use an automatic CRDT sync daemon", "Rejected: unsafe without explicit user control and permission model.", status="rejected", session_id=s1, agent_id="codex")
    store.record_decision(project, "Desktop app binds to loopback only with a per-run token", "Prevents network exposure. Every API route checks token, Host and Origin; writes need CSRF header.", status="accepted", session_id=s1, agent_id="freebuff")
    mem("Constraint: Fracktal Desktop must never bind to a public interface by default. Non-loopback bind requires an explicit override and warning.", "Constraint: local-only desktop bind", "constraint", ["security", "must"], s1, "freebuff", 0.9, 3600 * 25)
    mem("Constraint: token counts use ceil(chars / 4) as a deterministic estimate. Never present them as measured provider token usage.", "Constraint: token values are estimates", "constraint", ["measurement", "honesty"], s1, "freebuff", 0.88, 3600 * 24)
    mem("Tried automatic LLM summaries for briefings. Rejected: adds a model dependency and can invent facts. Use deterministic assembly with evidence ids instead.", "Failed approach: LLM-generated briefings", "failed_approach", ["briefing", "llm"], s1, "codex", 0.84, 3600 * 24)
    mem("Redis cache failed on Windows during Phase 12: extra service dependency and port conflicts. Do not retry for local cache.", "Failed approach: Redis cache on Windows", "failed_approach", ["cache", "windows"], s1, "codex", 0.82, 3600 * 23)
    mem("Verified discovery: batched retrieve_memories and a single read connection cut context retrieval median latency from 199 ms to 36 ms.", "Discovery: batched retrieval cut latency to 36 ms", "verified_fact", ["performance", "verified"], s1, "freebuff", 0.9, 3600 * 23)
    mem("Question: should Context Inspector compare fractal and conventional builders by default? Unresolved until user feedback arrives.", "Open question: default comparison view", "question", ["unresolved", "ux"], s1, "freebuff", 0.6, 3600 * 22)
    store.record_test_result(project, "tests/test_reliability_phase14.py", "passed", "145 passed, 1 skipped", session_id=s1, agent_id="freebuff")
    store.record_tool_run(project, "pytest", "pytest -q tests/test_reliability_phase14.py", "all reliability tests passed", session_id=s1, agent_id="freebuff", status="success")
    store.record_test_result(project, "tests/test_desktop.py", "passed", "16 passed", session_id=s1, agent_id="freebuff")
    store.record_tool_run(project, "npx playwright", "capture screenshots", "screenshots generated", session_id=s1, agent_id="freebuff", status="success")
    store.record_file_change(project, "fracktal/store.py", "diff --git a/fracktal/store.py ...", session_id=s1, agent_id="freebuff")
    mem("Checkpoint 1: architecture settled. Next: fix intermittent compaction race and build desktop sections.", "Checkpoint 1: architecture settled", "checkpoint", ["checkpoint"], s1, "freebuff", 0.8, 3600 * 22)

    cp1 = store.create_checkpoint(
        project,
        "Summary: Architecture decisions locked.\n\nOpen tasks:\n- Fix intermittent compaction race\n- Build command center sections\nVerification: 145 tests passed on branch.",
        summary="Checkpoint 1: architecture settled",
        plan="1. Fix compaction CAS race\n2. Build Command Center views\n3. Run real-agent qualification",
        session_id=s1, agent_id="freebuff",
        state={"open_tasks": ["Fix compaction CAS race", "Build Command Center views"], "next_action": "Fix compaction CAS race", "verification": "145 tests passed", "evidence_ids": [s1]},
    )
    with store._write() as conn:
        conn.execute("UPDATE checkpoints SET created_at = created_at - ? WHERE id = ?", (3600 * 22, cp1))

    # Session 2: compaction fix and fractal archive.
    mem("Root cause of intermittent CI compaction failure: the CAS loser re-read inline bytes after encoding and returned 'archive is not smaller than inline storage' instead of a CAS conflict. Fixed by computing sizes from snapshot rows.", "Discovery: compaction CAS race root cause", "discovery", ["ci", "compaction", "root-cause"], s2, "codex", 0.9, 3600 * 12)
    mem("Constraint: compaction must be compare-and-swap. Concurrent inserts stay inline so no record becomes fractal-coded without being in the archive.", "Constraint: compaction CAS safety", "constraint", ["storage", "concurrency"], s2, "codex", 0.86, 3600 * 11)
    store.record_tool_run(project, "pytest", "pytest tests/test_reliability_phase14.py", "concurrency randomized tests passed", session_id=s2, agent_id="codex", status="success")
    store.record_test_result(project, "windows-standalone", "passed", "exe setup/version/diagnostics/test-connection passed", session_id=s2, agent_id="codex")
    store.record_file_change(project, "fracktal/desktop.py", "diff --git a/fracktal/desktop.py ...", session_id=s2, agent_id="codex")

    # Repetitive but meaningful records so FRK3 finds shared chunks, rules and templates.
    template = (
        "Phase 15 verification note: project={project} check={check} result={result}. "
        "The record confirms that local-first memory operations stay deterministic, evidence linked and offline capable. "
        "Evidence includes stored hashes, test output and timestamps so a later agent can audit the claim. "
    )
    for i in range(1, 18):
        body = "".join(
            template.format(project=project, check=f"check-{i:02d}-{j}", result="passed" if (i + j) % 4 else "review")
            for j in range(10)
        ) + f" Record sequence {i:02d}. Unique tail: {i * 7919}."
        mem(body, f"Verification batch {i:02d}", "verified_fact", ["verification", "batch", "verified"], s2, "codex", 0.72, 3600 * 10 - i * 60)

    # Duplicate content for duplicate elimination in Context Inspector.
    mem("Retrieval policy: always include the latest checkpoint, constraints and active decisions before recent evidence.", "Retrieval policy summary", "plan", ["context", "plan"], s2, "freebuff", 0.7, 3600 * 9)
    store.store_memory(
        "Retrieval policy: always include the latest checkpoint, constraints and active decisions before recent evidence.",
        project_id=project, session_id=s2, agent_id="codex", summary="Retrieval policy duplicate", memory_type="plan", tags=["context", "duplicate"],
    )

    cp2 = store.create_checkpoint(
        project,
        "Summary: Compaction race fixed and fractal archive verified.\n\nUnfinished tasks:\n- Run physical hardware qualification\n- Finish real-agent evaluation\nVerification: Windows CI 5/5 jobs passed.",
        summary="Checkpoint 2: compaction fixed",
        plan="1. Build Command Center UI\n2. Run physical qualification scripts\n3. Collect real-agent token numbers",
        session_id=s2, agent_id="codex",
        parent_id=cp1,
        state={"open_tasks": ["Run physical hardware qualification", "Finish real-agent evaluation"], "next_action": "Collect real-agent token numbers", "verification": "5/5 CI jobs passed", "modified_files": ["fracktal/store.py", "fracktal/desktop.py"]},
    )
    with store._write() as conn:
        conn.execute("UPDATE checkpoints SET created_at = created_at - ? WHERE id = ?", (3600 * 8, cp2))

    # Session 3: Command Center design and daily-driver notes.
    mem("Design direction: black and charcoal surfaces, cool blue accents, restrained white text, recursive geometric motif. No neon, pink, purple or generic AI brain graphics.", "Design direction: Command Center", "decision", ["ux", "branding"], s3, "freebuff", 0.88, 3600 * 3)
    store.record_decision(project, "Command Center uses real measured data only", "Decorative visualisations that pretend to represent data are forbidden. Charts read stored values or state that no data exists.", status="accepted", session_id=s3, agent_id="freebuff")
    mem("Task: verify all Phase 15 views in a real browser and capture screenshots for the acceptance report.", "Task: browser verification and screenshots", "plan", ["phase15", "verification"], s3, "freebuff", 0.74, 3600 * 2)
    mem("Task: provide exact executable qualification scripts for CyberGeek (Windows) and KAMRUI (Linux) when remote access is unavailable.", "Task: physical qualification scripts", "plan", ["phase15", "hardware"], s3, "freebuff", 0.74, 3600 * 2)
    mem("Daily-driver usage: record decisions, verified progress, failed approaches and checkpoints in Fracktal while developing Fracktal itself.", "Daily-driver: record Phase 15 work in Fracktal", "discovery", ["dogfood"], s3, "freebuff", 0.8, 3600 * 1)
    store.record_tool_run(project, "node --check", "node --check fracktal/desktop_assets/*.js", "syntax OK", session_id=s3, agent_id="freebuff", status="success")
    store.record_test_result(project, "tests/test_desktop.py", "passed", "16 passed", session_id=s3, agent_id="freebuff")
    cp3 = store.create_checkpoint(
        project,
        "Summary: Command Center implementation ready for browser review.\n\nUnfinished tasks:\n- Capture screenshots\n- Run full test suite and CI\nVerification: desktop API tests passed.",
        summary="Checkpoint 3: Command Center ready",
        plan="1. Capture browser screenshots\n2. Run full suite and CI\n3. Rebuild beta.2 packages",
        session_id=s3, agent_id="freebuff",
        parent_id=cp2,
        state={"open_tasks": ["Capture screenshots", "Run full suite and CI"], "next_action": "Capture screenshots", "verification": "desktop API tests passed", "plan_items": ["Capture screenshots", "Run full suite and CI"]},
    )

    # Agent session start/end for realistic session handoff and context stats.
    start_session(store, project_id=project, agent_id="freebuff", session_id=s3, query="Command Center verification", token_budget=1500, cwd=str(ROOT))
    end_session(store, project, session_id=s3, agent_id="freebuff", summary="Command Center implementation checkpoint", unfinished_tasks=["Capture screenshots", "Run full CI"], modified_files=["fracktal/desktop.py"], verification="desktop tests passed", next_action="Capture browser screenshots")

    # Compact project so Fractal Explorer and Atlas have real archive data.
    result = store.compact_project(project, level=6)
    # Second, smaller project to show multi-project isolation.
    p2 = "larity-gateway"
    store.store_memory("Larity Gateway routes local model requests and never stores prompts on disk.", project_id=p2, session_id="gw-1", agent_id="codex", summary="Gateway storage policy", memory_type="constraint", tags=["privacy"])
    store.record_decision(p2, "No prompt logging", "Customer trust and local-first privacy", status="accepted", session_id="gw-1", agent_id="codex")
    store.create_checkpoint(p2, "Gateway baseline", summary="Gateway baseline", plan="Add request budget", session_id="gw-1", agent_id="codex", state={"open_tasks": ["Add request budget"]})
    print({"db": str(db_path), "project": project, "compacted": result.get("compacted"), "archive_bytes": result.get("archive_bytes"), "records": store.get_stats()["total_memories"]})


if __name__ == "__main__":
    target = Path(sys.argv[1]) if len(sys.argv) > 1 else Path("/tmp/fracktal_phase15_demo.sqlite")
    seed(target.expanduser())
