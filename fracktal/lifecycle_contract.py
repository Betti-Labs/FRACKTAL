"""Consolidated agent-facing intelligence contract.

Eight operations reuse existing Fracktal convergence, session and store APIs so
an agent makes few calls and receives bounded, provenance-tagged intelligence.
"""

from __future__ import annotations

import hashlib
import json
import time
from typing import Any, Dict, Optional

from . import convergence as cg


def _task_id(project_id: str, task: str) -> str:
    digest = hashlib.sha256(f"{project_id}\n{task}".encode("utf-8")).hexdigest()[:16]
    return f"task-{digest}"


def scoped_project_id(
    project_id: str,
    *,
    project_dir: Optional[str] = None,
    isolate_branch: bool = False,
) -> str:
    """Resolve branch-scoped project id when a workspace path is supplied.

    Without project_dir the caller's explicit project_id is kept unchanged.
    With isolate_branch=true, Git branch state is separated as
    ``<project_id>::<branch>`` so experimental work cannot invalidate stable
    branch evidence.
    """
    if not project_dir:
        return project_id
    from . import identity

    resolved = identity.resolve_project_identity(
        project_dir, explicit_id=project_id or None, isolate_branch=bool(isolate_branch)
    )
    return resolved["branch_project_id"] if isolate_branch else resolved["project_id"]


def begin_task(
    store,
    project_id: str,
    task: str,
    *,
    token_budget: int = 900,
    agent_id: Optional[str] = None,
    session_id: Optional[str] = None,
    project_dir: Optional[str] = None,
    isolate_branch: bool = False,
) -> Dict[str, Any]:
    """Before work begins: bounded task-specific intelligence package."""
    project_id = scoped_project_id(project_id, project_dir=project_dir, isolate_branch=isolate_branch)
    context = cg.compile_context(store, project_id, task, token_budget=token_budget)
    return {
        "contract": "fracktal.lifecycle/1",
        "operation": "begin_task",
        "task_id": _task_id(project_id, task),
        "project_id": project_id,
        "task": task,
        "agent_id": agent_id,
        "session_id": session_id,
        "objective": context["sections"]["current_objective"]["mission"],
        "milestone": context["sections"]["current_objective"]["milestone"],
        "constraints": context["sections"]["constraints"],
        "verified_work": context["sections"]["what_already_works"],
        "failed_approaches": context["sections"]["what_was_attempted"],
        "changed": context["sections"]["what_changed"],
        "unresolved": context["sections"]["unresolved"],
        "loop_warnings": context["sections"]["loop_warnings"],
        "recommended_next_action": context["sections"]["recommended_next_action"],
        "text": context["text"],
        "used_tokens": context["used_tokens"],
        "budget_tokens": context["budget_tokens"],
        "sources": context["sources"],
        "provenance": context["provenance"],
        "state": cg.get_mission(store, project_id).get("milestone"),
        "generated_at": time.time(),
    }


def assess_work(store, project_id: str, proposal: str, *, agent_id: Optional[str] = None, project_dir: Optional[str] = None, isolate_branch: bool = False) -> Dict[str, Any]:
    """Before significant implementation: duplicates, decisions, failures, scope."""
    project_id = scoped_project_id(project_id, project_dir=project_dir, isolate_branch=isolate_branch)
    scope = cg.evaluate_scope_change(store, project_id, proposal, requested_by=agent_id or "agent")
    failed = cg.find_failed_approaches(store, project_id, proposal)
    loops = cg.detect_loops(store, project_id, persist=False)["loops"]
    related_loops = [
        l for l in loops
        if any(tok in (l["subject"] + " " + l["diagnosis"]).lower() for tok in cg._tokens(proposal)[:8])
    ]
    duplicates = scope.get("duplicates") or []
    severity = "informational"
    if duplicates and all(c == "duplicates_existing_capability" for c in scope["categories"]) and failed["found"]:
        severity = "strong_evidence_of_repeated_work"
    elif duplicates or failed["found"]:
        severity = "possible_redundant_work"
    elif "new_requirement" in scope["categories"] or "optional_improvement" in scope["categories"]:
        severity = "potential_scope_expansion"
    recommendation = "Proceed with normal development checks."
    if severity == "strong_evidence_of_repeated_work":
        recommendation = "Existing capability evidence and a previous failed approach exist. Reuse evidence or state exactly what changed before implementation."
    elif severity == "possible_redundant_work":
        recommendation = "Check the listed existing capability or failed approach before rebuilding."
    elif severity == "potential_scope_expansion":
        recommendation = "Confirm with a human whether this is necessary to finish or optional."
    return {
        "contract": "fracktal.lifecycle/1", "operation": "assess_work", "project_id": project_id,
        "proposal": proposal, "severity": severity, "advisory": True, "blocks_work": False,
        "scope": scope, "related_failed_approaches": failed["matches"][:5],
        "duplicates": duplicates, "related_loops": related_loops[:5],
        "recommendation": recommendation, "mandatory": False,
    }


def record_outcome(
    store,
    project_id: str,
    *,
    outcome_type: str = "verification",
    capability: Optional[str] = None,
    result: str = "passed",
    summary: str = "",
    test_name: Optional[str] = None,
    files: Optional[Dict[str, str]] = None,
    dependencies: Optional[Dict[str, Any]] = None,
    config: Optional[Dict[str, Any]] = None,
    environment: Optional[Dict[str, Any]] = None,
    acceptance_criteria: Optional[list] = None,
    source_revision: Optional[str] = None,
    provenance: str = "",
    idempotency_key: Optional[str] = None,
    agent_id: Optional[str] = None,
    approach: Optional[str] = None,
    observed_failure: Optional[str] = None,
    viable_if: str = "",
    evidence: Optional[list] = None,
    root_cause: str = "",
    kind: Optional[str] = None,
    project_dir: Optional[str] = None,
    isolate_branch: bool = False,
) -> Dict[str, Any]:
    """During development: capture a verified outcome, with input-aware idempotency.

    Idempotency deduplicates only an identical payload whose evidence is still
    current. Changed files/config/environment/criteria or a reused explicit key
    with different inputs records new evidence instead of hiding re-verification.
    """
    project_id = scoped_project_id(project_id, project_dir=project_dir, isolate_branch=isolate_branch)
    # Reject malformed digests before deduplication checks or any state change.
    if files is not None:
        files = cg.validate_files_map(files, "lifecycle files")
    if outcome_type == "verification":
        snap = cg.get_snapshot(store, project_id) or {}
        eff_files = files if files is not None else dict(snap.get("files") or {})
        eff_deps = dependencies if dependencies is not None else dict(snap.get("dependencies") or {})
        eff_config = config if config is not None else dict(snap.get("config") or {})
        eff_env = environment if environment is not None else dict(snap.get("environment") or {})
        eff_rev = source_revision if source_revision is not None else snap.get("source_revision")
        payload = {
            "project": project_id, "capability": capability, "result": result,
            "test": test_name, "summary": summary, "files": eff_files,
            "dependencies": eff_deps, "config": eff_config, "environment": eff_env,
            "acceptance_criteria": list(acceptance_criteria or []), "source_revision": eff_rev,
        }
        payload_hash = hashlib.sha256(json.dumps(payload, sort_keys=True, default=str).encode("utf-8")).hexdigest()[:24]
        key = idempotency_key or payload_hash
        provenance_token = f"idempotency:{key}:{payload_hash}"
        existing = None
        for ev in cg.list_evidence(store, project_id=project_id, limit=2000):
            if provenance_token in ev["provenance"] and ev["result"] == result and ev["current_validity"] != "invalidated":
                existing = ev
                break
        if existing is not None:
            return {"contract": "fracktal.lifecycle/1", "operation": "record_outcome", "deduplicated": True, "evidence": existing, "idempotency_key": key}
        out = cg.record_verification(
            store, project_id, capability or "unnamed capability", result=result, summary=summary,
            test_name=test_name, files=eff_files, dependencies=eff_deps, config=eff_config,
            environment=eff_env, acceptance_criteria=acceptance_criteria,
            source_revision=eff_rev,
            provenance=(f"{provenance} [{provenance_token}]" if provenance else provenance_token),
            kind=kind or "test",
            agent_id=agent_id,
        )
        out["contract"] = "fracktal.lifecycle/1"
        out["operation"] = "record_outcome"
        out["deduplicated"] = False
        out["idempotency_key"] = key
        return out
    if outcome_type == "failed_approach":
        key = idempotency_key or hashlib.sha256(
            json.dumps({"project": project_id, "capability": capability, "approach": approach, "summary": summary, "failure": observed_failure}, sort_keys=True).encode("utf-8")
        ).hexdigest()[:24]
        existing_fa = None
        for fa in cg.list_failed_approaches(store, project_id):
            meta = (fa.get("conditions") or {}).get("idempotency_key")
            if meta == key and fa.get("approach") == (approach or summary or "unnamed approach"):
                existing_fa = fa
                break
        if existing_fa is not None:
            return {"contract": "fracktal.lifecycle/1", "operation": "record_outcome", "outcome_type": "failed_approach", "failed_approach": existing_fa, "deduplicated": True, "idempotency_key": key}
        out = cg.record_failed_approach(
            store, project_id, capability or summary or "objective", approach or summary or "unnamed approach",
            observed_failure=observed_failure or summary, evidence=evidence or [],
            root_cause=root_cause, viable_if=viable_if, conditions={"idempotency_key": key},
        )
        return {"contract": "fracktal.lifecycle/1", "operation": "record_outcome", "outcome_type": "failed_approach", "failed_approach": out, "deduplicated": False, "idempotency_key": key}
    text = summary or approach or "recorded outcome"
    key = idempotency_key or hashlib.sha256(
        json.dumps({"project": project_id, "outcome_type": outcome_type, "capability": capability, "summary": text}, sort_keys=True).encode("utf-8")
    ).hexdigest()[:24]
    with store._read() as conn:
        row = conn.execute(
            "SELECT id FROM events WHERE project_id = ? AND source = 'lifecycle_contract' AND extra LIKE ? LIMIT 1",
            (project_id, f'%"idempotency_key": "{key}"%'),
        ).fetchone()
    if row is not None:
        return {"contract": "fracktal.lifecycle/1", "operation": "record_outcome", "outcome_type": outcome_type, "memory_id": row["id"], "deduplicated": True, "idempotency_key": key}
    if outcome_type == "decision":
        with store._read() as conn:
            existing_decision = conn.execute(
                "SELECT id FROM decisions WHERE project_id = ? AND title = ? AND rationale = ? ORDER BY created_at DESC LIMIT 1",
                (project_id, text[:200], text),
            ).fetchone()
        if existing_decision is not None:
            return {"contract": "fracktal.lifecycle/1", "operation": "record_outcome", "outcome_type": "decision", "decision_id": existing_decision["id"], "deduplicated": True, "idempotency_key": key}
        decision_id = store.record_decision(
            project_id, text[:200], rationale=text, status="open", agent_id=agent_id,
        )
        return {"contract": "fracktal.lifecycle/1", "operation": "record_outcome", "outcome_type": "decision", "decision_id": decision_id, "deduplicated": False, "idempotency_key": key}
    memory_type = {"constraint": "constraint", "progress": "plan"}.get(outcome_type, "note")
    mem_id = store.store_memory(
        text, project_id=project_id,
        summary=text[:180], event_type="note",
        source="lifecycle_contract", memory_type=memory_type,
        extra_metadata={"outcome_type": outcome_type, "idempotency_key": key, "capability": capability},
        agent_id=agent_id,
    )
    return {"contract": "fracktal.lifecycle/1", "operation": "record_outcome", "outcome_type": outcome_type, "memory_id": mem_id, "deduplicated": False, "idempotency_key": key}


def assess_change_impact(store, project_id: str, *, apply: bool = False, project_dir: Optional[str] = None, isolate_branch: bool = False) -> Dict[str, Any]:
    project_id = scoped_project_id(project_id, project_dir=project_dir, isolate_branch=isolate_branch)
    return {"contract": "fracktal.lifecycle/1", "operation": "assess_change_impact", **cg.change_impact(store, project_id, apply=apply)}


def recommend_verification(store, project_id: str, *, project_dir: Optional[str] = None, isolate_branch: bool = False) -> Dict[str, Any]:
    project_id = scoped_project_id(project_id, project_dir=project_dir, isolate_branch=isolate_branch)
    return {"contract": "fracktal.lifecycle/1", "operation": "recommend_verification", **cg.incremental_verification_plan(store, project_id)}


def assess_completion(store, project_id: str, *, policy: Optional[Dict[str, Any]] = None, project_dir: Optional[str] = None, isolate_branch: bool = False) -> Dict[str, Any]:
    project_id = scoped_project_id(project_id, project_dir=project_dir, isolate_branch=isolate_branch)
    return {"contract": "fracktal.lifecycle/1", "operation": "assess_completion", **cg.assess_completion(store, project_id, policy=policy)}


def create_handoff(
    store,
    project_id: str,
    *,
    summary: str,
    session_id: Optional[str] = None,
    agent_id: Optional[str] = None,
    unfinished_tasks: Optional[list] = None,
    modified_files: Optional[list] = None,
    next_action: str = "",
    source_revision: Optional[str] = None,
    project_dir: Optional[str] = None,
    isolate_branch: bool = False,
) -> Dict[str, Any]:
    """At session termination: preserve compact handoff and checkpoint."""
    project_id = scoped_project_id(project_id, project_dir=project_dir, isolate_branch=isolate_branch)
    mission = cg.get_mission(store, project_id)
    completion = cg.assess_completion(store, project_id)
    caps = [c for c in cg.list_capabilities(store, project_id) if c["current_validity"] == "valid" and c["state"] in cg.TERMINAL_GOOD_STATES]
    failed = cg.list_failed_approaches(store, project_id)[:5]
    plan = cg.incremental_verification_plan(store, project_id)
    evidence_refs = cg.current_evidence_refs(store, project_id)
    tasks = list(unfinished_tasks or [])
    for t in completion.get("remaining_tasks") or []:
        if t["task"] not in tasks:
            tasks.append(t["task"])
    snap = cg.get_snapshot(store, project_id) or {}
    checkpoint = store.create_checkpoint(
        project_id,
        content=summary,
        summary=summary[:180],
        plan="\n".join(tasks[:10]),
        session_id=session_id,
        agent_id=agent_id,
        tags=["handoff", "lifecycle"],
        state={
            "mission": mission.get("objective"),
            "milestone": mission.get("milestone"),
            "verified_capabilities": [c["name"] for c in caps],
            "remaining_acceptance_criteria": [r["text"] for r in completion.get("criteria") or [] if not r["satisfied"]],
            "blockers": completion.get("unresolved_blockers") or [],
            "failed_approaches": [f.get("approach") for f in failed],
            "modified_files": list(modified_files or []),
            "source_revision": source_revision or snap.get("source_revision"),
            "next_action": next_action or (tasks[0] if tasks else "Review completion readiness."),
            "verification_recommended": [r["test"] for r in plan.get("recommended_tests") or []],
            "resolved_blockers": [
                {"id": b["id"], "text": b["text"], "status": b["status"],
                 "resolution": b.get("resolution")}
                for b in completion.get("resolved_blockers") or []
            ],
            "current_evidence": [
                {
                    "evidence_id": r["evidence_id"], "capability": r["capability"],
                    "test_name": r["test_name"], "result": r["result"],
                    "verification_status": r["verification_status"],
                    "inputs_sha256": r["inputs_sha256"],
                    "recorded_at_iso": r["recorded_at_iso"],
                    "source_revision": r["source_revision"],
                    "scope": r["scope"], "fresh_result": r["fresh_result"],
                    "file_paths": r["file_paths"],
                }
                for r in evidence_refs[:10]
            ],
        },
    )
    cp = store.get_checkpoint(checkpoint)
    return {
        "contract": "fracktal.lifecycle/1", "operation": "create_handoff", "project_id": project_id,
        "checkpoint_id": checkpoint, "session_id": session_id, "agent_id": agent_id,
        "objective": mission.get("objective"), "verified_capabilities": [c["name"] for c in caps],
        "remaining_tasks": tasks[:10],         "blockers": completion.get("unresolved_blockers") or [],
        "resolved_blockers": completion.get("resolved_blockers") or [],
        "current_evidence": evidence_refs[:10],
        "next_action": next_action or (tasks[0] if tasks else "Review completion readiness."),
        "state": (cp or {}).get("state") or {},
        "generated_at": time.time(),
    }


def restore_session(
    store,
    project_id: str,
    *,
    task: str = "",
    token_budget: int = 900,
    agent_id: Optional[str] = None,
    project_dir: Optional[str] = None,
    isolate_branch: bool = False,
) -> Dict[str, Any]:
    """At session restoration: minimal sufficient intelligence to continue."""
    project_id = scoped_project_id(project_id, project_dir=project_dir, isolate_branch=isolate_branch)
    working = store.restore_working_set(project_id, agent_id=agent_id)
    context = cg.compile_context(store, project_id, task or "continue the current milestone", token_budget=token_budget)
    checkpoints = store.list_checkpoints(project_id, limit=1)
    latest = checkpoints[0] if checkpoints else None
    if latest is not None and not working.get("checkpoint"):
        working["checkpoint"] = latest
    evidence_refs = cg.current_evidence_refs(store, project_id)
    completion = cg.assess_completion(store, project_id)
    requires_recheck = [
        {
            "evidence_id": r["evidence_id"], "capability": r["capability"],
            "test_name": r["test_name"], "status": r["verification_status"],
            "reason": r["validity_reason"],
        }
        for r in evidence_refs if r["verification_status"] != "valid"
    ]
    return {
        "contract": "fracktal.lifecycle/1", "operation": "restore_session", "project_id": project_id,
        "has_checkpoint": latest is not None,
        "latest_checkpoint": {
            "id": latest.get("id"), "summary": latest.get("summary"),
            "plan": latest.get("plan"), "state": latest.get("state"), "created_at": latest.get("created_at"),
        } if latest else None,
        "working_set": working,
        "current_evidence": evidence_refs,
        "evidence_retrieval": [
            {"evidence_id": r["evidence_id"], "tool": "expand_evidence",
             "args": {"ids": [r["evidence_id"]]}}
            for r in evidence_refs
        ],
        "requires_recheck": requires_recheck,
        "blockers": {
            "active": completion.get("active_blockers") or [],
            "resolved": completion.get("resolved_blockers") or [],
            "unresolved": completion.get("unresolved_blockers") or [],
        },
        "acceptance_criteria": completion.get("criteria") or [],
        "intelligence": {
            "text": context["text"], "used_tokens": context["used_tokens"],
            "sources": context["sources"], "recommended_next_action": context["sections"]["recommended_next_action"],
            "evidence_omitted_for_budget": context.get("evidence_omitted_for_budget", False),
        },
        "scope_notes": [
            "software tests are not hardware passes: scope is reported per evidence item",
            "seeded or historical evidence is marked fresh_result=false",
            "changed inputs invalidate stale evidence; see requires_recheck",
        ],
        "generated_at": time.time(),
    }
