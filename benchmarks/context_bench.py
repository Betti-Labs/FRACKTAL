#!/usr/bin/env python3
"""Compare current Fracktal context builder with the Phase 9 fractal builder.

This measures context construction quality/token use on a synthetic but
realistic project history. It is NOT an agent performance measurement; see
benchmarks/agent_eval/ for the real-agent harness (requires a local model).
"""

from __future__ import annotations

import hashlib
import json
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from fracktal.context import build_fractal_context  # noqa: E402
from fracktal.store import FracktalStore  # noqa: E402


def seed(store: FracktalStore, project: str = "ctx-bench") -> dict:
    ids = {"critical": [], "decisions": [], "events": []}
    # Checkpoint with plan.
    cp = store.create_checkpoint(
        project,
        content="Project memory store uses SQLite WAL. Next: finish context builder, fix failing parser test, and add Windows CI.",
        summary="Architecture checkpoint",
        plan="1) fix parser test 2) add Windows CI 3) benchmark context",
        state={"open_tasks": ["fix parser", "windows CI"], "files": ["fracktal/store.py"]},
        session_id="s-main",
    )
    ids["checkpoint"] = cp
    # Constraints / failures (including duplicates that differ only in numbers).
    ids["critical"].append(
        store.store_memory(
            "Constraint: backward compatibility must be preserved for every existing MCP tool. Do not rename tools or change response fields.",
            project_id=project,
            summary="Backward compatibility constraint",
            tags=["constraint"],
        )
    )
    ids["critical"].append(
        store.store_memory(
            "Constraint: all storage must remain local-first; no mandatory cloud service or paid API.",
            project_id=project,
            summary="Local-first constraint",
            tags=["constraint"],
        )
    )
    ids["critical"].append(
        store.store_memory(
            "Unresolved: Windows PowerShell install script has not been executed on a Windows runner yet.",
            project_id=project,
            summary="Windows CI unresolved",
            tags=["unresolved"],
        )
    )
    for i in range(4):
        ids["critical"].append(
            store.record_test_result(
                project,
                f"test_parser_case_{i % 2}",
                "failed",
                f"AssertionError: token {700 + i} mismatch at 2026-12-28T10:0{i}:00Z worker={i} checksum="
                + "ab" * 16,
            )
        )
    # Decisions including supersession chain.
    d1 = store.record_decision(
        project,
        "Store memory as JSON files",
        rationale="First implementation was simple to inspect.",
        status="accepted",
        session_id="s-old",
    )
    d2 = store.record_decision(
        project,
        "Use SQLite WAL single-file store",
        rationale="JSON files were slow and unsafe under concurrent writers.",
        status="accepted",
        supersedes=d1,
        session_id="s-main",
    )
    d3 = store.record_decision(
        project,
        "Use Brotli quality 11 for every record",
        rationale="Best ratio in an early micro-benchmark.",
        status="rejected",
        session_id="s-main",
    )
    ids["decisions"] = [d1, d2, d3]
    # Many varied events, including near-duplicates and a private note.
    for i in range(90):
        et = "file_diff" if i % 3 == 0 else "tool_run" if i % 3 == 1 else "note"
        content = (
            f"Step {i}: updated module_{i % 7}.py for parser refactor. "
            f"Worker-{i % 4} processed job {i * 13} with status={'retry' if i % 9 == 0 else 'ok'}. "
            f"checksum={hashlib.sha256(str(i).encode()).hexdigest()}"
        )
        if i in (20, 30, 40):
            content = (
                "Repeated failure: AssertionError parser token mismatch in test_parser. "
                "Root cause is the off-by-one boundary in the window loop."
            )
        ids["events"].append(
            store.store_memory(
                content,
                project_id=project,
                event_type=et,
                summary=f"Parser refactor step {i}",
                path=f"src/module_{i % 7}.py" if et == "file_diff" else None,
                tags=["parser", "refactor"],
                session_id=f"s-{i // 30}",
            )
        )
    ids["private"] = store.store_memory(
        "Agent-a private scratchpad: sqlite refactor parser plan draft.",
        project_id=project,
        agent_id="agent-a",
        visibility="private",
        summary="Private parser notes",
    )
    return ids


def evaluate(project: str, budget: int) -> dict:
    tmp = Path(tempfile.mkdtemp(prefix="fracktal_ctx_bench_"))
    store = FracktalStore(tmp / "ctx.sqlite")
    ids = seed(store, project)
    query = "parser refactor failure sqlite decision windows"
    start = time.perf_counter()
    old = store.build_context(project, query=query, token_budget=budget, max_items=12)
    old_s = time.perf_counter() - start
    start = time.perf_counter()
    new = build_fractal_context(store, project, query=query, token_budget=budget)
    new_s = time.perf_counter() - start
    start = time.perf_counter()
    outline = build_fractal_context(
        store, project, query=query, token_budget=budget, mode="outline"
    )
    outline_s = time.perf_counter() - start

    def critical_ids(ids):
        return {
            ids["critical"][0], ids["critical"][1], ids["critical"][2],
            store.get_checkpoint(ids["checkpoint"])["content_event_id"],
            store.get_decision(ids["decisions"][1])["event_id"],
        }

    must = critical_ids(ids)
    old_included = set(old.get("included_ids", []))
    old_text = old.get("text", "")
    new_included = set(new["included_ids"])
    new_text = new["text"]
    # A critical item counts as represented if its event id is included or it
    # is explicitly listed as a critical reference (not silently dropped).
    new_represented = new_included | set(new["critical"]["represented_by_reference"])
    old_represented = old_included

    def present_in_text(event_ids, text):
        n = 0
        for eid in event_ids:
            rec = store.retrieve_memory(eid)
            if rec and rec["content"][:60] in text:
                n += 1
        return n

    # Count critical semantics present in text (constraints + failed test + checkpoint + active decision).
    crit_text_checks = [
        "backward compatibility must be preserved",
        "local-first",
        "Windows PowerShell install script",
        "Architecture checkpoint",
        "Use SQLite WAL single-file store",
    ]
    old_semantic = sum(1 for phrase in crit_text_checks if phrase.lower() in old_text.lower())
    new_semantic = sum(1 for phrase in crit_text_checks if phrase.lower() in new_text.lower())

    refs = [r["id"] for r in new.get("references", [])]
    expandable = 0
    if refs:
        exp = store.expand_evidence(refs[:10])
        expandable = len(exp["items"])

    return {
        "budget_tokens": budget,
        "current_builder": {
            "used_tokens": old["used_tokens"],
            "included_items": len(old.get("included_ids", [])),
            "critical_ids_represented": len(must & old_represented),
            "critical_semantics_present": old_semantic,
            "duplicate_occurrences_reported": 0,
            "references_expandable": 0,
            "seconds": round(old_s, 4),
        },
        "fractal_expanded": {
            "used_tokens": new["used_tokens"],
            "included_items": len(new["included_ids"]),
            "critical_ids_represented": len(must & new_represented),
            "critical_semantics_present": new_semantic,
            "full_items": new["counts"]["full_items"],
            "partial_items": new["counts"]["partial_items"],
            "duplicates_merged": new["duplicates"]["merged_count"],
            "references": len(new["references"]),
            "references_expandable_first10": expandable,
            "seconds": round(new_s, 4),
        },
        "fractal_outline": {
            "used_tokens": outline["used_tokens"],
            "included_items": len(outline["included_ids"]),
            "references": len(outline["references"]),
            "seconds": round(outline_s, 4),
        },
    }


def main() -> int:
    results = []
    for budget in (300, 800, 1500, 3000):
        res = evaluate(f"ctx-{budget}", budget)
        results.append(res)
        print(
            f"budget={budget:5d} | old tokens={res['current_builder']['used_tokens']:4d} "
            f"crit_sem={res['current_builder']['critical_semantics_present']}/5 "
            f"| fractal tokens={res['fractal_expanded']['used_tokens']:4d} "
            f"crit_sem={res['fractal_expanded']['critical_semantics_present']}/5 "
            f"dups={res['fractal_expanded']['duplicates_merged']} "
            f"refs={res['fractal_expanded']['references']} "
            f"outline_tokens={res['fractal_outline']['used_tokens']}"
        )
    output = {
        "description": "Context-builder comparison on a seeded 100+ record project history. Token counts use estimate_tokens (ceil(chars/4)); these are context-quality/token measurements, not LLM task results.",
        "dataset_events": 100,
        "results": results,
    }
    out_path = ROOT / "docs" / "context_bench_results.json"
    out_path.write_text(json.dumps(output, indent=2), encoding="utf-8")
    print(f"Wrote {out_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
