#!/usr/bin/env python3
"""Daily-driver demonstration: record Phase 15 work in Fracktal and recover it in a fresh session.

Writes docs/beta/daily_driver_demo.json. The database lives in /tmp so the
repository stays clean; this script reproduces the records at any time.
--fresh runs only the recovery (session_start) in a new process, proving that
recovery does not depend on the writing process.
"""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from fracktal.session import start_session  # noqa: E402
from fracktal.store import FracktalStore  # noqa: E402

PROJECT = "fracktal"
DB = Path("/tmp/fracktal_phase15_daily_driver.sqlite")


def fresh_session(db: Path) -> dict:
    store = FracktalStore(db_path=db, enable_embeddings=False)
    pack = start_session(store, project_id=PROJECT, agent_id="freebuff", query="Phase 15 progress, constraints, failures and next actions", token_budget=1400)
    return {
        "used_tokens": pack.get("used_tokens"),
        "budget": pack.get("token_budget"),
        "method": pack.get("method"),
        "sections_present": sorted((pack.get("sections") or {}).keys()),
        "section_counts": {k: (len(v) if isinstance(v, list) else (1 if v else 0)) for k, v in (pack.get("sections") or {}).items()},
        "text_excerpt": (pack.get("text") or "")[:1800],
        "pack_text_length": len(pack.get("text") or ""),
        "latency_ms": pack.get("latency_ms"),
    }


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--fresh", action="store_true")
    parser.add_argument("--out", default=str(ROOT / "docs" / "beta" / "daily_driver_demo.json"))
    args = parser.parse_args()
    if args.fresh:
        print(json.dumps(fresh_session(DB)))
        return 0

    for suffix in ("", "-wal", "-shm"):
        p = Path(str(DB) + suffix)
        if p.exists():
            p.unlink()
    store = FracktalStore(db_path=DB, enable_embeddings=False)
    started = time.time()
    records = []

    def record(content, summary, memory_type, tags, agent="freebuff", session="phase15-dev", importance=0.8):
        mid = store.store_memory(content, project_id=PROJECT, session_id=session, agent_id=agent, summary=summary, memory_type=memory_type, tags=tags, importance=importance)
        records.append({"id": mid, "summary": summary, "memory_type": memory_type})
        return mid

    # Architectural decisions
    d1 = store.record_decision(PROJECT, "Split Command Center frontend into core.js, views-ops.js, views-intel.js and app.js", "Keeps files maintainable, offline, and each view owns its rendering with no external requests.", status="accepted", session_id="phase15-dev", agent_id="freebuff")
    d2 = store.record_decision(PROJECT, "Reject automatic LAN database sync and unauthenticated memory server", "Explicit user-controlled encrypted working-set transfer with versioned records, conflict detection and integrity checks is safe for beta.", status="accepted", session_id="phase15-dev", agent_id="freebuff")
    d3 = store.record_decision(PROJECT, "Project Intelligence Briefing uses deterministic assembly only", "No external LLM. Every factual statement links to stored memory evidence; recommendations are marked inferred.", status="accepted", session_id="phase15-dev", agent_id="codex")
    d4 = store.record_decision(PROJECT, "Context Inspector labels token counts as estimates and never claims measured end-to-end savings", "Fracktal has no provider token telemetry. Estimated context-size reduction must remain distinct from real token usage.", status="accepted", session_id="phase15-dev", agent_id="freebuff")

    # Verified progress
    record("Implemented Memory Atlas, Context Inspector, Fractal Explorer, Project Briefing, Session Replay and Memory Time Machine views. Browser automation captured 15 screenshots with 0 console or page errors at 1440x980 and mobile 430x900.", "Progress: Command Center views implemented and inspected in browser", "verified_fact", ["phase15", "ui", "verified"])
    record("Verified Fractal Explorer record reconstruction against real FRK3 archives: inline, template and graph representations all decoded with SHA-256 matching the stored event hash. Fixed a verification bug where inline records compared against the offset instead of the digest.", "Progress: Fractal Explorer SHA-256 reconstruction verified", "verified_fact", ["phase15", "fractal", "verified"], agent="codex")
    record("Added Phase 15 regression tests: 10 new tests cover Atlas real edges and filters, Context Inspector budgets and side effects, Fractal archive structures and SHA verification, deterministic briefing, replay, checkpoint preview/restore backup, agent center statuses, transfer crypto/conflicts and desktop routes. Full suite: 155 passed, 1 skipped (with optional brotli/zstandard installed).", "Tests: Phase 15 suite 10 passed; full suite 155 passed, 1 skipped", "verified_fact", ["phase15", "tests", "verified"], agent="freebuff")
    record("Scalability benchmark measured 1k/10k/100k synthetic memories. After optimizing near-duplicate health checks from difflib all-pairs to precomputed token-set Jaccard, memory_health dropped from about 17 seconds to 0.51 seconds at 1k records. Atlas stays bounded (441 nodes, truncated flag true) at all sizes.", "Benchmark: health check optimized; Atlas bounded at 100k", "verified_fact", ["phase15", "benchmark", "performance", "verified"], agent="freebuff")
    record("Cross-machine transfer workflow tested with two independent local stores as a labelled simulation (not physical machines): encrypted export, inspect, import, hash matching, progress on B, return transfer, duplicate/interrupted/corrupted rejection, and conflict policies skip/keep-both/fail all passed 9/9 steps.", "Progress: cross-machine transfer simulated two-node demo passed", "verified_fact", ["phase15", "transfer", "verified"], agent="codex")

    # Failed approaches and explicit limits
    record("Failed approach: automatic database sync daemon over LAN. Rejected because it is unsafe without explicit permissions, versioned records and conflict handling. Do not retry for beta.", "Failed approach: unsafe automatic LAN sync", "failed_approach", ["phase15", "sync", "security"], agent="codex")
    record("Failed approach: using an LLM to generate project briefings. Rejected because it adds a model dependency and can invent unsupported facts. Use deterministic assembly instead.", "Failed approach: LLM-generated briefings", "failed_approach", ["phase15", "briefing"], agent="codex")
    record("Unresolved: physical CyberGeek (Windows) and KAMRUI (Linux) are not reachable from the cloud VM: no SSH keys or config, no host resolution for cybergeek or kamrui, and no remote environment variables. Executable qualification scripts were written; physical results are still missing.", "Outstanding blocker: physical hardware inaccessible from VM", "question", ["phase15", "hardware", "blocked"], agent="freebuff")
    record("Unresolved: real-agent evaluation (24 scenarios including 11 held-out) has not run because no Freebuff CLI, Codex, Claude Code, Cursor, Ollama or model API keys exist in this VM. Token telemetry is unavailable; do not substitute estimates.", "Outstanding blocker: real-agent evaluation unavailable", "question", ["phase15", "agents", "blocked"], agent="freebuff")
    record("Unresolved: repository transfer to https://github.com/laritylabs is blocked without admin transfer authorization on Betti-Labs/FRACKTAL. Keep existing URLs until transfer completes.", "Outstanding blocker: GitHub repository transfer not authorized", "question", ["phase15", "repository", "blocked"], agent="freebuff")
    record("Constraint: keep product name Fracktal, developer/publisher Larity Labs, tagline 'Infinite projects. Finite context.', technical package name fracktal-mcp and existing MCP configs. No telemetry, cloud accounts, payments or subscriptions.", "Constraint: product identity and local-first boundaries", "constraint", ["phase15", "product"], agent="freebuff", importance=0.92)

    # Outstanding tasks
    record("Task: rebuild beta.2 release artifacts, update documentation and push the Phase 15 branch for Windows and Linux CI verification.", "Task: rebuild beta.2 packages and run CI", "plan", ["phase15", "release"], agent="freebuff")
    record("Task: run scripts/qualify_cybergeek.ps1 on CyberGeek and scripts/qualify_kamrui.sh on KAMRUI, then attach the JSON results.", "Task: run physical qualification scripts on real machines", "plan", ["phase15", "hardware"], agent="freebuff")
    record("Task: run the 24-scenario real-agent suite with Freebuff first, then Codex/Claude Code/Cursor where authorized, and record actual provider token usage.", "Task: run real-agent evaluation with real tokens", "plan", ["phase15", "agents"], agent="freebuff")

    store.record_test_result(PROJECT, "tests/test_phase15_intelligence.py", "passed", "10 passed", session_id="phase15-dev", agent_id="freebuff")
    store.record_test_result(PROJECT, "full pytest suite", "passed", "155 passed, 1 skipped", session_id="phase15-dev", agent_id="freebuff")
    store.record_tool_run(PROJECT, "playwright chromium", "scripts/capture_phase15_screenshots.py", "15 screenshots captured; 0 console errors", session_id="phase15-dev", agent_id="freebuff", status="success")
    store.record_tool_run(PROJECT, "benchmark", "benchmarks/scale_phase15.py --sizes 1000,10000,100000", "100k: search median 61.6 ms, atlas 15.5 ms, health 1.95 s; atlas bounded 441 nodes", session_id="phase15-dev", agent_id="freebuff", status="success")
    store.record_tool_run(PROJECT, "demo", "scripts/demo_cross_machine.py", "9/9 cross-machine transfer steps passed (simulated two-node local demo)", session_id="phase15-dev", agent_id="codex", status="success")

    checkpoint = store.create_checkpoint(
        PROJECT,
        "Summary: Phase 15 Command Center implemented, tested and benchmarked; beta.2 release packaging remains.\n\nOpen tasks:\n- Rebuild beta.2 packages and run CI\n- Run physical qualification scripts on CyberGeek and KAMRUI\n- Run real-agent evaluation with real token telemetry\nUnfinished verification: physical hardware, real-agent evaluation and repository transfer are blocked and must not be claimed as done.",
        summary="Phase 15 checkpoint: Command Center verified, release packaging and external qualification remain",
        plan="1. Rebuild beta.2 packages and run CI\n2. Update docs and push branch\n3. Run scripts/qualify_cybergeek.ps1 on CyberGeek and scripts/qualify_kamrui.sh on KAMRUI\n4. Run real-agent evaluation with actual provider token usage",
        session_id="phase15-dev", agent_id="freebuff",
        state={
            "open_tasks": [
                "Rebuild beta.2 packages and run CI",
                "Run physical qualification scripts on CyberGeek and KAMRUI",
                "Run real-agent evaluation with real token telemetry",
            ],
            "next_action": "Rebuild beta.2 packages and run CI",
            "verification": "155 passed, 1 skipped; 15 browser screenshots; 9/9 transfer demo steps; 1k/10k/100k benchmark measured",
            "modified_files": ["fracktal/intelligence.py", "fracktal/transfer.py", "fracktal/desktop.py", "fracktal/desktop_assets/*", "tests/test_phase15_intelligence.py"],
            "blocked": ["physical hardware inaccessible", "real agents unavailable", "repository transfer not authorized"],
        },
    )

    # Fresh process recovery: run this script with --fresh in a new Python process.
    proc = subprocess.run([sys.executable, str(Path(__file__).resolve()), "--fresh"], cwd=str(ROOT), capture_output=True, text=True, timeout=60)
    if proc.returncode != 0:
        print(proc.stdout, proc.stderr, file=sys.stderr)
        return 1
    fresh = json.loads(proc.stdout.strip().splitlines()[-1])
    pack_text = fresh.pop("text_excerpt")
    recovered_ok = (
        fresh["used_tokens"] <= fresh["budget"] + 100  # small untrusted-header/estimate overhead is expected
        and "latest_checkpoint" in fresh["sections_present"]
        and ("constraints" in fresh["sections_present"] or "failed_approaches" in fresh["sections_present"])
        and "Rebuild beta.2 packages" in pack_text
        and "physical" in pack_text.lower()
    )
    report = {
        "demo": "Daily-driver: record Phase 15 decisions, progress, failures, benchmarks, tests and checkpoint in Fracktal; recover in a fresh process",
        "database": str(DB),
        "project_id": PROJECT,
        "records_written": records,
        "decisions": [{"id": d1, "title": "Split Command Center frontend assets"}, {"id": d2, "title": "Reject unsafe auto-sync; use explicit encrypted transfer"}, {"id": d3, "title": "Deterministic briefings only"}, {"id": d4, "title": "Label token values as estimates"}],
        "checkpoint": {"id": checkpoint, "summary": "Phase 15 checkpoint: Command Center verified, release packaging and external qualification remain"},
        "fresh_session_recovery": fresh,
        "recovered_text_excerpt": pack_text,
        "recovery_ok": recovered_ok,
        "note": "Recovery ran in a separate Python process against the same SQLite database. Token counts are Fracktal estimates, not provider usage.",
        "elapsed_seconds": round(time.time() - started, 2),
        "generated_at": time.time(),
    }
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(report, indent=2), encoding="utf-8")
    print("Wrote", out, "recovery_ok:", recovered_ok)
    return 0 if recovered_ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
