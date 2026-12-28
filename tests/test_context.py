"""Tests for the Phase 9 fractal context builder."""

from __future__ import annotations

import hashlib

import pytest

from fracktal.store import FracktalStore


@pytest.fixture()
def store(tmp_path):
    return FracktalStore(tmp_path / "context.sqlite")


def _seed(store: FracktalStore, project: str = "p1"):
    """Seed a realistic project history with decisions, failures and duplicates."""
    ids = {}
    ids["constraint"] = store.store_memory(
        "Constraint: public API must stay backward compatible.",
        project_id=project,
        event_type="note",
        summary="API compatibility constraint",
        tags=["constraint"],
    )
    ids["failed_old"] = store.record_test_result(
        project,
        "test_parser",
        "failed",
        "AssertionError: token 42 mismatch at 2026-12-28T10:00:00Z worker=7 checksum="
        + "a" * 32,
    )
    # Near-duplicate of the same failure (different numbers/timestamp).
    ids["failed_dup"] = store.record_test_result(
        project,
        "test_parser",
        "failed",
        "AssertionError: token 43 mismatch at 2026-12-28T10:01:00Z worker=8 checksum="
        + "a" * 32,
    )
    ids["old_decision"] = store.record_decision(
        project,
        title="Use JSON file store",
        rationale="Simplest to start with",
        status="accepted",
    )
    ids["new_decision"] = store.record_decision(
        project,
        title="Use SQLite WAL store",
        rationale="Crash-safe and concurrent",
        status="accepted",
        supersedes=ids["old_decision"],
    )
    ids["unresolved"] = store.store_memory(
        "Unresolved: Windows path locking still needs CI coverage.",
        project_id=project,
        event_type="note",
        summary="Windows lock unresolved",
        tags=["unresolved"],
    )
    for i in range(12):
        ids[f"ev{i}"] = store.store_memory(
            f"Refactor module_{i % 3}.py step {i}: context detail {i * 7}",
            project_id=project,
            summary=f"Refactor step {i}",
            path=f"src/module_{i % 3}.py",
        )
    ids["private"] = store.store_memory(
        "secret agent-a scratchpad about sqlite refactor",
        project_id=project,
        agent_id="agent-a",
        visibility="private",
        summary="Private sqlite notes",
    )
    ids["checkpoint"] = store.create_checkpoint(
        project,
        content="Parser refactor in progress; compatibility constraint applies.",
        summary="Parser checkpoint",
        plan="Next: fix parser failure and add Windows CI",
        state={"open_tasks": ["fix parser"], "files": ["src/module_0.py"]},
        session_id="s1",
    )
    return ids


def test_fractal_context_structure_and_budget(store):
    ids = _seed(store)
    ctx = store.build_fractal_context(
        "p1", query="parser sqlite refactor", token_budget=900
    )
    assert ctx["mode"] == "fractal"
    assert ctx["used_tokens"] <= 900
    # Checkpoint, active decision and critical constraints are represented.
    included = set(ctx["included_ids"])
    checkpoint_event = store.get_checkpoint(ids["checkpoint"])["content_event_id"]
    new_decision_event = store.get_decision(ids["new_decision"])["event_id"]
    assert ids["constraint"] in included
    assert checkpoint_event in included
    assert new_decision_event in included
    # Every included item is traceable to its event id.
    for item in ctx["items"]:
        assert item["id"] in included
        assert item["id"] in item["evidence_ids"]
    # Sectioned output contains the actual model-readable text.
    assert "Backward compatible" in ctx["text"] or "backward compatible" in ctx["text"]
    # No private record of another agent leaks into unknown agent context.
    other = store.build_fractal_context("p1", query="secret scratchpad", agent_id="agent-b")
    assert ids["private"] not in other["included_ids"]
    assert "secret agent-a scratchpad" not in other["text"]


def test_duplicate_context_elimination(store):
    ids = _seed(store)
    ctx = store.build_fractal_context("p1", query="AssertionError parser failed", token_budget=1200)
    # Both near-identical failure events are represented by one card with an
    # occurrence link; neither id is silently lost.
    groups = ctx["duplicates"]["groups"]
    assert ctx["duplicates"]["merged_count"] >= 1
    merged_ids = {g["id"] for g in groups} | {
        occ for g in groups for occ in g["occurrences"]
    }
    assert ids["failed_old"] in merged_ids and ids["failed_dup"] in merged_ids


def test_superseded_decision_history(store):
    ids = _seed(store)
    ctx = store.build_fractal_context("p1", query="JSON file store", token_budget=1500)
    new_event = store.get_decision(ids["new_decision"])["event_id"]
    old_event = store.get_decision(ids["old_decision"])["event_id"]
    active = [i for i in ctx["items"] if i["id"] == new_event]
    assert active and active[0]["supersedes"] == ids["old_decision"]
    assert "Previous rationale" in ctx["text"] or "Supersedes" in ctx["text"]
    # Superseded decision is marked as history, never as current.
    hist = [i for i in ctx["items"] if i["id"] == old_event]
    assert hist, "superseded decision matching the query should be shown as history"
    assert hist[0]["role"] == "decision_history"
    assert "[superseded]" in hist[0]["summary"]


def test_references_expand_to_exact_evidence(store):
    ids = _seed(store)
    ctx = store.build_fractal_context(
        "p1", query="refactor module", token_budget=250, mode="outline"
    )
    assert ctx["representation"] == "outline"
    assert ctx["references"], "outline mode must expose references for expansion"
    ref_ids = [r["id"] for r in ctx["references"]]
    valid_ids = set(ids.values()) | {
        store.get_checkpoint(ids["checkpoint"])["content_event_id"],
        store.get_decision(ids["old_decision"])["event_id"],
        store.get_decision(ids["new_decision"])["event_id"],
    }
    assert set(ref_ids) <= valid_ids
    expanded = store.expand_evidence(ref_ids, token_budget=600)
    for item in expanded["items"]:
        original = store.retrieve_memory(item["id"], agent_id="agent-b")
        assert item["content"] == original["content"] or item["content"].endswith("[truncated]")
        assert item["sha256"] == original["integrity"]["sha256"]
    full = store.expand_evidence([ids["constraint"]])
    assert "public API must stay backward compatible" in full["items"][0]["content"]
    # Deferred ids are reported, not dropped.
    assert full["missing_ids"] == []


def test_private_evidence_not_expandable_by_other_agent(store):
    ids = _seed(store)
    hidden = store.expand_evidence([ids["private"]], agent_id="agent-b")
    assert hidden["items"] == [] and ids["private"] in hidden["missing_ids"]
    visible = store.expand_evidence([ids["private"]], agent_id="agent-a")
    assert visible["items"] and "scratchpad" in visible["items"][0]["content"]


def test_tight_budget_reports_critical_overflow(store):
    ids = _seed(store)
    ctx = store.build_fractal_context("p1", token_budget=60)
    assert ctx["used_tokens"] <= 60
    assert ctx["critical"]["total"] >= 3
    # Anything critical that did not fit is explicitly accounted for.
    represented = set(ctx["included_ids"]) | set(ctx["critical"]["represented_by_reference"])
    checkpoint_event = store.get_checkpoint(ids["checkpoint"])["content_event_id"]
    new_decision_event = store.get_decision(ids["new_decision"])["event_id"]
    for event_id in [ids["constraint"], ids["unresolved"], checkpoint_event, new_decision_event]:
        assert event_id in represented


def test_invalid_mode_and_budget(store):
    with pytest.raises(ValueError):
        store.build_fractal_context("p1", mode="opaque")
    with pytest.raises(ValueError):
        store.build_fractal_context("p1", token_budget=0)


def test_fractal_context_after_compaction(store):
    ids = _seed(store)
    # Force compaction with a structured log project where the fractal
    # archive (shared template + residuals) is smaller than per-record zlib.
    for i in range(60):
        lines = []
        for j in range(30):
            lines.append(
                f"2026-12-28T10:{(i * 7 + j) % 60:02d}:{j % 60:02d}Z worker-{j % 8} "
                f"job={i * 100 + j} status={'ok' if j % 5 else 'retry'} "
                f"checksum={hashlib.sha256(f'{i}-{j}'.encode()).hexdigest()}\n"
            )
        store.store_memory("".join(lines), project_id="p2", summary=f"log {i}")
    result = store.compact_project("p2", level=9)
    assert result["compacted"] is True
    ctx = store.build_fractal_context("p2", query="checksum status", token_budget=800)
    assert ctx["used_tokens"] <= 800
    assert ctx["included_ids"]
    expanded = store.expand_evidence(ctx["references"][0]["id"])
    assert expanded["items"] and "checksum=" in expanded["items"][0]["content"]
