"""Regression tests for the four real-world beta.3 operational defects.

1. Client onboarding, launch preflight and explicit approval workflow.
2. Stale blockers: identity, evidence-backed resolution, supersession.
3. Malformed evidence digests rejected; explicit append-only corrections.
4. Restore exposes actionable current evidence with scope and recheck state.
"""
from __future__ import annotations

import hashlib
import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]


def H(label: str) -> str:
    return hashlib.sha256(label.encode("utf-8")).hexdigest()


def _store(tmp_path, name="ops.sqlite"):
    from fracktal.store import FracktalStore

    return FracktalStore(db_path=tmp_path / name, enable_embeddings=False)


# ---------------------------------------------------------------------------
# 1. Client onboarding, launch preflight and explicit approval workflow
# ---------------------------------------------------------------------------

def test_project_scoped_approval_workflow_and_no_global_writes(tmp_path, monkeypatch):
    from fracktal import integrations
    from fracktal.store import FracktalStore

    home = tmp_path / "home"
    home.mkdir()
    monkeypatch.setenv("FRACKTAL_HOME", str(home))
    project = tmp_path / "project"
    project.mkdir()
    db = tmp_path / "client.sqlite"
    store = FracktalStore(db_path=db, enable_embeddings=False)

    # Claude Code: configuration is generated, approval is explicit and project-scoped.
    integrations.integrate_client(
        "claude_code", project_dir=project, project_id="GreyFrame", db_path=db,
        store=store, confirm=True,
    )
    before = integrations.integration_doctor(
        project_dir=project, project_id="GreyFrame", db_path=db, store=store,
        clients=["claude_code"],
    )["clients"]["claude_code"]
    checks = {c["name"]: c for c in before["checks"]}
    assert checks["configuration_generated"]["ok"] is True
    assert checks["approval_status"]["ok"] is False
    assert before["approval"]["requires_user_action"] is True
    assert before["verified_end_to_end"] is False
    assert any("fracktal integrate approve" in s for s in before["next_steps"])

    preview = integrations.approve_client("claude_code", project_dir=project, dry_run=True)
    assert preview["requires_confirmation"] is True
    assert not (project / ".claude" / "settings.local.json").exists()
    assert "mcp__fracktal" not in (project / ".claude" / "settings.json").read_text(encoding="utf-8")

    approved = integrations.approve_client(
        "claude_code", project_dir=project, dry_run=False, confirm=True
    )
    assert approved["ok"] is True and approved["scope"] == "project only"
    settings = json.loads((project / ".claude" / "settings.json").read_text(encoding="utf-8"))
    local = json.loads((project / ".claude" / "settings.local.json").read_text(encoding="utf-8"))
    assert "mcp__fracktal" in settings["permissions"]["allow"]
    assert "fracktal" in local["enabledMcpjsonServers"]
    # No global/home agent configuration was written by approval.
    assert not (home / ".claude").exists()
    assert not (home / ".claude.json").exists()

    after = integrations.integration_doctor(
        project_dir=project, project_id="GreyFrame", db_path=db, store=store,
        clients=["claude_code"],
    )["clients"]["claude_code"]
    after_checks = {c["name"]: c for c in after["checks"]}
    assert after_checks["approval_status"]["ok"] is True
    assert after["approval"]["status"] == "approved"
    # Approval changed no database state and is not a live client call.
    assert after_checks["actual_agent_calls_observed"]["ok"] is False
    assert after["verified_end_to_end"] is False

    # Codex: user approval stays in the client. Fracktal gives instructions only.
    integrations.integrate_client(
        "codex", project_dir=project, project_id="GreyFrame", db_path=db,
        store=store, confirm=True,
    )
    codex_approval = integrations.approve_client(
        "codex", project_dir=project, dry_run=False, confirm=True
    )
    assert codex_approval["written"] == []
    assert codex_approval["requires_user_action"] is True
    instructions = " ".join(codex_approval["approval"]["instructions"]).lower()
    assert "interactive" in instructions
    assert "approval" in instructions and "exec" in instructions
    assert "do not disable approvals or sandboxing" in instructions
    assert not (home / ".codex").exists()

    # AIWG artifact sync has no MCP approval requirement.
    aiwg_state = integrations.approve_client("aiwg", project_dir=project, confirm=True)
    assert aiwg_state["requires_user_action"] is False
    assert aiwg_state["approval"]["status"] == "not_required"


def test_launch_preflight_reports_windows_shim_and_access_denied_with_guidance(tmp_path, monkeypatch):
    from fracktal import onboarding

    db = tmp_path / "preflight.sqlite"
    # .cmd shims are a common native-client startup failure on Windows.
    monkeypatch.setattr(
        onboarding, "resolve_mcp_command",
        lambda: {"command": r"C:\fake\npm\fracktal.cmd", "args": ["serve-mcp"], "warnings": []},
    )
    shim = onboarding.mcp_launch_preflight(db, execute=False)
    assert shim["ok"] is False
    assert "shim" in shim["error"].lower()
    assert any("real .exe" in g for g in shim["guidance"])

    # Simulated Windows OS error 5 from process creation.
    class AccessDenied(OSError):
        winerror = 5

    monkeypatch.setattr(
        onboarding, "resolve_mcp_command",
        lambda: {"command": sys.executable, "args": [], "warnings": []},
    )

    def fake_popen(*args, **kwargs):
        raise AccessDenied(13, "Access is denied")

    monkeypatch.setattr(onboarding.subprocess, "Popen", fake_popen)
    denied = onboarding.mcp_launch_preflight(db, execute=True)
    assert denied["ok"] is False
    assert denied["winerror"] == 5
    assert "Access is denied" in denied["error"]
    joined = " ".join(denied["guidance"]).lower()
    assert "permission or sandbox block" in joined
    assert "do not disable client sandboxing or approvals" in joined


@pytest.mark.skipif(os.name != "nt", reason="Windows Store alias behavior is Windows-specific")
def test_windows_store_executable_alias_is_avoided_or_reported(monkeypatch):
    import shutil as real_shutil

    from fracktal import onboarding

    alias = r"C:\Users\me\AppData\Local\Microsoft\WindowsApps\python.exe"
    monkeypatch.setattr(onboarding.sys, "executable", alias)
    monkeypatch.setattr(onboarding.sys, "_base_executable", alias, raising=False)
    monkeypatch.setattr(real_shutil, "which", lambda *a, **k: None)
    resolved = onboarding.resolve_mcp_command()
    assert resolved["warnings"]
    assert "app execution alias" in resolved["warnings"][0].lower()
    assert "os error 5" in resolved["warnings"][0].lower()


# ---------------------------------------------------------------------------
# 2. Stale blockers, matching evidence, supersession and false resolution
# ---------------------------------------------------------------------------

def _blocker_fixture(tmp_path):
    from fracktal import convergence as cg

    store = _store(tmp_path, "blockers.sqlite")
    h1 = H("group64-v1")
    cg.set_mission(
        store, "GreyFrame", "Finish group 64/65", "S041",
        acceptance_criteria=[{"id": "c1", "text": "group 64/65 passes", "capability": "group64"}],
        blockers=[
            {
                "id": "blk-checkpoint",
                "text": "Need an authoritative checkpoint before proceeding",
                "scope": {"capability": "group64", "files": {"group64.py": h1}},
            },
            {
                "id": "blk-hardware",
                "text": "KAMRUI hardware qualification",
                "scope": {"capability": "hardware"},
            },
        ],
    )
    cg.record_snapshot(
        store, "GreyFrame",
        files={"group64.py": h1}, dependencies={"fixture": "r1"},
    )
    cg.register_capability(store, "GreyFrame", "group64")
    cg.register_capability(store, "GreyFrame", "hardware")
    ev_group = cg.record_verification(
        store, "GreyFrame", "group64", "passed", summary="Group 64/65 receipt",
        test_name="test_group64", files={"group64.py": h1}, dependencies={"fixture": "r1"},
        acceptance_criteria=["c1"], source_revision="rev-checkpoint", provenance="group receipt",
    )["evidence"]
    ev_hw_failed = cg.record_verification(
        store, "GreyFrame", "hardware", "failed", summary="Hardware trial failed",
        test_name="test_hardware", files={"group64.py": h1}, dependencies={"fixture": "r1"},
    )["evidence"]
    ev_hw_passed = cg.record_verification(
        store, "GreyFrame", "hardware", "passed", summary="KAMRUI hardware trial passed",
        test_name="test_hardware", files={"group64.py": h1}, dependencies={"fixture": "r1"},
        kind="hardware", provenance="physical KAMRUI run",
    )["evidence"]
    return store, h1, ev_group, ev_hw_failed, ev_hw_passed


def test_checkpoint_alone_does_not_resolve_blocker_and_matching_evidence_does(tmp_path):
    from fracktal import convergence as cg
    from fracktal import lifecycle_contract as lc

    store, h1, ev_group, ev_hw_failed, ev_hw_passed = _blocker_fixture(tmp_path)

    # A new checkpoint by itself must not resolve any blocker.
    lc.create_handoff(
        store, "GreyFrame", summary="Authoritative checkpoint recorded for group 64/65",
        next_action="Proceed to group 66", agent_id="codex",
    )
    open_before = cg.active_blockers(store, "GreyFrame")
    assert {b["id"] for b in open_before} == {"blk-checkpoint", "blk-hardware"}

    # False resolutions are rejected without changing blocker state or history.
    history_before = cg.blocker_history(store, "GreyFrame")
    with pytest.raises(ValueError, match="does not match blocker capability"):
        cg.resolve_blocker(store, "GreyFrame", "blk-hardware", [ev_group["id"]], reason="wrong evidence")
    with pytest.raises(ValueError, match="not 'passed'"):
        cg.resolve_blocker(store, "GreyFrame", "blk-hardware", [ev_hw_failed["id"]], reason="failed run")
    with pytest.raises(ValueError, match="at least one"):
        cg.resolve_blocker(store, "GreyFrame", "blk-checkpoint", [], reason="no evidence")
    with pytest.raises(ValueError, match="reason"):
        cg.resolve_blocker(store, "GreyFrame", "blk-checkpoint", [ev_group["id"]], reason="")
    history_after_rejects = cg.blocker_history(store, "GreyFrame")
    assert history_after_rejects == history_before

    # Resolve only the checkpoint blocker with matching current valid evidence.
    resolved = cg.resolve_blocker(
        store, "GreyFrame", "blk-checkpoint", [ev_group["id"]],
        reason="Checkpoint and group 64/65 verification receipt recorded", agent_id="codex",
    )
    assert resolved["blocker"]["status"] == "resolved"
    assert resolved["blocker"]["resolution"]["evidence_ids"] == [ev_group["id"]]
    assert "checkpoint" in resolved["blocker"]["resolution"]["reason"].lower()
    assert resolved["evidence"][0]["id"] == ev_group["id"]
    # The unrelated blocker genuinely remains active.
    remaining = cg.active_blockers(store, "GreyFrame")
    assert [b["id"] for b in remaining] == ["blk-hardware"]
    completion = cg.assess_completion(store, "GreyFrame")
    assert completion["unresolved_blockers"] == ["KAMRUI hardware qualification"]
    assert any("KAMRUI hardware qualification" in t["task"] for t in completion["remaining_tasks"])
    # Historical blocker record stays available with why it was resolved.
    hist = cg.blocker_history(store, "GreyFrame")
    resolved_ids = {b["id"] for b in hist["resolved"]}
    assert "blk-checkpoint" in resolved_ids
    assert len(hist["active"]) == 1

    # Stale evidence cannot resolve a blocker: changed inputs invalidate it.
    stale_store = _store(tmp_path, "stale.sqlite")
    cg.set_mission(stale_store, "GreyFrame", "Ship", "m", blockers=["Needs fresh dependency proof"])
    cg.record_snapshot(stale_store, "GreyFrame", files={"a.py": h1}, dependencies={"dep": "1.0"})
    ev = cg.record_verification(
        stale_store, "GreyFrame", "api", "passed", files={"a.py": h1}, dependencies={"dep": "1.0"},
    )["evidence"]
    cg.record_snapshot(stale_store, "GreyFrame", dependencies={"dep": "2.0"})
    with pytest.raises(ValueError, match="invalidated|requires_revalidation|not 'passed'"):
        cg.resolve_blocker(stale_store, "GreyFrame", "Needs fresh dependency proof", [ev["id"]], reason="stale")
    assert len(cg.active_blockers(stale_store, "GreyFrame")) == 1

    # Hardware resolution requires passed hardware-scoped evidence; the failed run cannot resolve it.
    with pytest.raises(ValueError, match="not 'passed'"):
        cg.resolve_blocker(store, "GreyFrame", "blk-hardware", [ev_hw_failed["id"]], reason="failed")
    hw = cg.resolve_blocker(
        store, "GreyFrame", "blk-hardware", [ev_hw_passed["id"]],
        reason="Physical KAMRUI qualification passed", agent_id="codex",
    )
    assert hw["remaining_active_blockers"] == []
    assert cg.assess_completion(store, "GreyFrame")["recommend_completion"] is True


def test_blocker_supersession_requires_evidence_and_keeps_history(tmp_path):
    from fracktal import convergence as cg

    store = _store(tmp_path, "supersede.sqlite")
    h1 = H("v1")
    cg.set_mission(
        store, "GreyFrame", "Ship", "m",
        blockers=[{"id": "blk-old", "text": "Old blocker", "scope": {"capability": "api"}}],
    )
    cg.record_snapshot(store, "GreyFrame", files={"a.py": h1})
    ev = cg.record_verification(
        store, "GreyFrame", "api", "passed", files={"a.py": h1},
    )["evidence"]
    with pytest.raises(ValueError, match="reason"):
        cg.supersede_blocker(store, "GreyFrame", "blk-old", "New blocker", [ev["id"]], reason="")
    out = cg.supersede_blocker(
        store, "GreyFrame", "blk-old", "New blocker after scope change", [ev["id"]],
        reason="Old blocker changed scope", agent_id="codex",
    )
    assert out["superseded"]["status"] == "superseded"
    assert out["superseded"]["resolution"]["superseded_by"] == out["replacement"]["id"]
    assert out["replacement"]["status"] == "open"
    active = cg.active_blockers(store, "GreyFrame")
    assert [b["text"] for b in active] == ["New blocker after scope change"]
    # Historical old row and event remain.
    hist = cg.blocker_history(store, "GreyFrame")
    assert any(b["id"] == "blk-old" and b["status"] == "superseded" for b in hist["resolved"])
    assert len(hist["active"]) == 1


# ---------------------------------------------------------------------------
# 3. Malformed evidence digest validation and explicit corrections
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("bad", [
    "abc123 def456",
    "h" * 63,
    "h" * 65,
    " " + H("x"),
    H("x") + " ",
    H("x")[:10] + " " + H("x")[10:],
    "z" * 64,
    "md5:" + H("x"),
    "sha1:" + H("x"),
    "sha256-" + H("x"),
    "sha256: " + H("x"),
])
def test_malformed_digest_rejected_before_any_state_change(tmp_path, bad):
    from fracktal import convergence as cg

    store = _store(tmp_path, f"bad-{abs(hash(bad))}.sqlite")
    cg.record_snapshot(store, "GreyFrame", files={"group64.py": H("good")})
    with store._read() as conn:
        ev_before = conn.execute("SELECT COUNT(*) FROM evidence").fetchone()[0]
        cap_before = conn.execute("SELECT COUNT(*) FROM capabilities").fetchone()[0]
    with pytest.raises(ValueError, match="Malformed evidence digest"):
        cg.record_verification(
            store, "GreyFrame", "group64", "passed", test_name="test_group64",
            files={"group64.py": bad},
        )
    with store._read() as conn:
        assert conn.execute("SELECT COUNT(*) FROM evidence").fetchone()[0] == ev_before
        assert conn.execute("SELECT COUNT(*) FROM capabilities").fetchone()[0] == cap_before
        assert conn.execute("SELECT COUNT(*) FROM events WHERE event_type = 'test_result'").fetchone()[0] == 0


def test_valid_digest_forms_changed_inputs_idempotency_and_explicit_correction(tmp_path):
    from fracktal import convergence as cg
    from fracktal import lifecycle_contract as lc

    store = _store(tmp_path, "digest.sqlite")
    good = H("group64-v1")
    cg.record_snapshot(store, "GreyFrame", files={"group64.py": good})
    first = lc.record_outcome(
        store, "GreyFrame", capability="group64", result="passed", summary="Group 64/65 receipt",
        test_name="test_group64", files={"group64.py": "sha256:" + good.upper()},
        idempotency_key="receipt-key", agent_id="codex", provenance="CI receipt",
    )
    assert first["deduplicated"] is False
    ev1 = first["evidence"]
    assert ev1["files"] == {"group64.py": good}  # normalized lowercase, prefix removed
    assert ev1["current_validity"] == "valid"
    assert first["capability"]["state"] == "verified"

    # Same input and key deduplicates; changed input records new evidence.
    same = lc.record_outcome(
        store, "GreyFrame", capability="group64", result="passed", summary="Group 64/65 receipt",
        test_name="test_group64", files={"group64.py": good},
        idempotency_key="receipt-key", agent_id="codex", provenance="CI receipt",
    )
    assert same["deduplicated"] is True and same["evidence"]["id"] == ev1["id"]
    lc.record_outcome(
        store, "GreyFrame", capability="group64", result="passed", summary="Group 64/65 receipt",
        test_name="test_group64", files={"group64.py": H("group64-v2")},
        idempotency_key="receipt-key", agent_id="codex", provenance="CI receipt",
    )
    changed = cg.list_evidence(store, project_id="GreyFrame")
    assert len(changed) == 2
    # Malformed digest with the same key is rejected and changes nothing.
    with pytest.raises(ValueError, match="Malformed evidence digest"):
        lc.record_outcome(
            store, "GreyFrame", capability="group64", result="passed", summary="Group 64/65 receipt",
            test_name="test_group64", files={"group64.py": "abc123 def456"},
            idempotency_key="receipt-key", agent_id="codex", provenance="CI receipt",
        )
    assert len(cg.list_evidence(store, project_id="GreyFrame")) == 2

    # A syntactically valid digest is not a verified byte match: wrong file cannot verify.
    wrong_store = _store(tmp_path, "wrong.sqlite")
    cg.record_snapshot(wrong_store, "GreyFrame", files={"group64.py": good})
    wrong = cg.record_verification(
        wrong_store, "GreyFrame", "group64", "passed", files={"group64.py": H("other-bytes")},
    )
    assert wrong["evidence"]["current_validity"] == "invalidated"
    assert wrong["capability"]["state"] != "verified"

    # Explicit correction appends a new row and invalidates the old one; history is preserved.
    correction = cg.correct_verification(
        store, "GreyFrame", ev1["id"], reason="Receipt summary corrected",
        summary="Corrected Group 64/65 receipt", files={"group64.py": good}, agent_id="codex",
    )
    assert correction["history_preserved"] is True
    assert correction["replacement"]["id"] != ev1["id"]
    assert correction["corrected"]["status"] == "invalidated"
    assert "Receipt summary corrected" in correction["corrected"]["invalidated_reason"]
    assert correction["replacement"]["current_validity"] == "valid"
    all_ids = {e["id"] for e in cg.list_evidence(store, project_id="GreyFrame")}
    assert ev1["id"] in all_ids and correction["replacement"]["id"] in all_ids


def test_cli_rejects_malformed_digest_without_state_change(tmp_path):
    db = tmp_path / "cli-digest.sqlite"
    home = tmp_path / "home"
    home.mkdir()
    env = {**os.environ, "FRACKTAL_HOME": str(home)}
    base = [sys.executable, "-m", "fracktal.cli"]
    from fracktal import convergence as cg

    store = _store(tmp_path, "cli-digest.sqlite")
    cg.set_mission(store, "GreyFrame", "Ship", "m", acceptance_criteria=[{"id": "c1", "text": "passes"}])
    proc = subprocess.run(
        base + ["lifecycle", "record-outcome", "--project-id", "GreyFrame", "--db", str(db),
                "--capability", "group64", "--result", "passed", "--summary", "receipt",
                "--files", "group64.py=abc123 def456", "--agent-id", "codex"],
        cwd=ROOT, capture_output=True, text=True, env=env,
    )
    assert proc.returncode == 2, proc.stderr + proc.stdout
    err = json.loads(proc.stderr.strip().splitlines()[-1])
    assert "Malformed evidence digest" in err["error"]
    with store._read() as conn:
        assert conn.execute("SELECT COUNT(*) FROM evidence").fetchone()[0] == 0
        assert conn.execute("SELECT COUNT(*) FROM capabilities").fetchone()[0] == 0

    proc2 = subprocess.run(
        base + ["convergence", "verify", "--project-id", "GreyFrame", "--db", str(db),
                "--name", "group64", "--result", "passed",
                "--files", '{"group64.py":"' + H("ok")[:32] + '"}'],
        cwd=ROOT, capture_output=True, text=True, env=env,
    )
    assert proc2.returncode == 2
    assert "Malformed evidence digest" in json.loads(proc2.stderr.strip().splitlines()[-1])["error"]
    with store._read() as conn:
        assert conn.execute("SELECT COUNT(*) FROM evidence").fetchone()[0] == 0


# ---------------------------------------------------------------------------
# 4. Current evidence actionable on restore, scope and budget
# ---------------------------------------------------------------------------

def test_restore_session_returns_current_evidence_scope_hashes_and_recheck(tmp_path):
    from fracktal import convergence as cg
    from fracktal import lifecycle_contract as lc

    store = _store(tmp_path, "restore.sqlite")
    h1 = H("group64-v1")
    cg.set_mission(
        store, "GreyFrame", "Finish group 64/65", "S041",
        acceptance_criteria=[{"id": "c1", "text": "group 64/65 passes", "capability": "group64"}],
        blockers=["KAMRUI hardware qualification"],
    )
    # Seeded historical evidence recorded before any snapshot is not a fresh result.
    seeded = cg.record_verification(
        store, "GreyFrame", "group64", "passed", summary="Seeded historical receipt",
        test_name="seeded_receipt", files={"group64.py": h1},
        provenance="seeded historical replay",
    )["evidence"]
    cg.record_snapshot(
        store, "GreyFrame",
        files={"group64.py": h1}, dependencies={"fixture": "r1"},
        config={"mode": "strict"}, environment={"os": "windows"}, source_revision="rev-104",
    )
    software = cg.record_verification(
        store, "GreyFrame", "group64", "passed", summary="Group 64/65 receipt",
        test_name="test_group64", files={"group64.py": h1}, dependencies={"fixture": "r1"},
        config={"mode": "strict"}, environment={"os": "windows"},
        acceptance_criteria=["c1"], source_revision="rev-104", provenance="CI receipt",
    )["evidence"]
    hardware = cg.record_verification(
        store, "GreyFrame", "hardware", "passed", summary="KAMRUI hardware trial passed",
        test_name="test_kamrui_hw", files={"group64.py": h1}, dependencies={"fixture": "r1"},
        kind="hardware", provenance="physical KAMRUI trial",
    )["evidence"]
    handoff = lc.create_handoff(
        store, "GreyFrame", summary="Checkpoint after group 64/65", next_action="Start group 66",
        agent_id="codex",
    )
    assert handoff["state"]["current_evidence"]

    restored = lc.restore_session(
        store, "GreyFrame", task="Continue group 65", token_budget=600, agent_id="claude",
    )
    refs = {r["evidence_id"]: r for r in restored["current_evidence"]}
    assert software["id"] in refs
    sw = refs[software["id"]]
    assert sw["inputs_sha256"] == software["content_sha256"]
    assert sw["capability"] == "group64"
    assert sw["test_name"] == "test_group64"
    assert sw["result"] == "passed"
    assert sw["verification_status"] == "valid"
    assert sw["files"] == {"group64.py": h1}
    assert sw["dependencies"] == {"fixture": "r1"}
    assert sw["config"] == {"mode": "strict"}
    assert sw["source_revision"] == "rev-104"
    assert sw["recorded_at_iso"] and sw["recorded_at"]
    assert sw["scope"] == "software" and sw["software_only"] is True
    assert sw["hardware_verified"] is False
    assert sw["fresh_result"] is True
    assert sw["retrieval"] == {"tool": "expand_evidence", "args": {"ids": [software["id"]]}}
    hw = refs[hardware["id"]]
    assert hw["scope"] == "hardware" and hw["hardware_verified"] is True
    seeded_ref = refs[seeded["id"]]
    assert seeded_ref["fresh_result"] is False
    assert seeded_ref["historical_only"] is True
    assert restored["acceptance_criteria"][0]["text"] == "group 64/65 passes"
    assert restored["blockers"]["unresolved"] == ["KAMRUI hardware qualification"]
    assert restored["intelligence"]["used_tokens"] <= 600
    # The compact text exposes the concrete receipt id and inputs digest.
    assert software["id"] in restored["intelligence"]["text"]
    assert software["content_sha256"][:16] in restored["intelligence"]["text"]
    assert any(r["evidence_id"] == software["id"] for r in restored["evidence_retrieval"])

    # Changed dependency invalidates the stale result and marks it for recheck.
    cg.record_snapshot(store, "GreyFrame", files={"group64.py": h1}, dependencies={"fixture": "r2"})
    restored_after = lc.restore_session(
        store, "GreyFrame", task="Continue group 65", token_budget=600, agent_id="claude",
    )
    refs_after = {r["evidence_id"]: r for r in restored_after["current_evidence"]}
    sw_after = refs_after[software["id"]]
    assert sw_after["verification_status"] in {"invalidated", "requires_revalidation"}
    assert sw_after["fresh_result"] is False
    assert "Dependency changed" in sw_after["validity_reason"]
    assert any(r["evidence_id"] == software["id"] for r in restored_after["requires_recheck"])
    assert "RECHECK REQUIRED" in restored_after["intelligence"]["text"]


def test_mcp_convergence_verify_and_record_outcome_reject_malformed_digest(tmp_path):
    pytest.importorskip("mcp")
    import asyncio

    from mcp import ClientSession, StdioServerParameters
    from mcp.client.stdio import stdio_client

    db = tmp_path / "mcp-digest.sqlite"
    home = tmp_path / "home"
    home.mkdir()
    env = {**os.environ, "FRACKTAL_HOME": str(home), "FRACKTAL_DB": str(db)}

    async def call_tools():
        params = StdioServerParameters(
            command=sys.executable, args=["-m", "mcp_server.server"], env=env,
        )
        out = {}
        async with stdio_client(params) as (read, write):
            async with ClientSession(read, write) as session:
                await session.initialize()
                res1 = await session.call_tool(
                    "convergence_verify",
                    {"project_id": "GreyFrame", "capability": "group64", "result": "passed",
                     "files": {"group64.py": "abc123 def456"}},
                )
                out["verify"] = json.loads(res1.content[0].text)
                res2 = await session.call_tool(
                    "record_outcome",
                    {"project_id": "GreyFrame", "capability": "group64", "result": "passed",
                     "files": {"group64.py": "not-a-valid-digest"}},
                )
                out["outcome"] = json.loads(res2.content[0].text)
        return out

    result = asyncio.run(call_tools())
    assert result["verify"]["ok"] is False
    assert "Malformed evidence digest" in result["verify"]["error"]
    assert result["verify"]["changed_state"] is False
    assert result["outcome"]["ok"] is False
    assert "Malformed evidence digest" in result["outcome"]["error"]
    assert result["outcome"]["changed_state"] is False
    from fracktal import convergence as cg

    assert cg.list_evidence(_store(tmp_path, "mcp-digest.sqlite"), project_id="GreyFrame") == []


def test_transfer_preserves_resolved_blocker_history_and_active_set(tmp_path):
    from fracktal import convergence as cg
    from fracktal import transfer

    src = _store(tmp_path, "src-blockers.sqlite")
    h1 = H("v1")
    cg.set_mission(
        src, "GreyFrame", "Ship", "m",
        acceptance_criteria=[{"id": "c1", "text": "passes", "capability": "api"}],
        blockers=[{"id": "blk-a", "text": "Old resolved blocker", "scope": {"capability": "api"}},
                  {"id": "blk-b", "text": "Still open blocker", "scope": {"capability": "api"}}],
    )
    cg.record_snapshot(src, "GreyFrame", files={"a.py": h1})
    ev = cg.record_verification(
        src, "GreyFrame", "api", "passed", files={"a.py": h1}, acceptance_criteria=["c1"],
    )["evidence"]
    cg.resolve_blocker(src, "GreyFrame", "blk-a", [ev["id"]], reason="Resolved with receipt")
    env = transfer.seal_working_set(src, "GreyFrame", passphrase=None, machine="machine-a")
    payload = transfer.open_envelope(env)
    dst = _store(tmp_path, "dst-blockers.sqlite")
    report = transfer.import_working_set(dst, payload, project_id="GreyFrame", on_conflict="skip")
    assert report["convergence"]["blockers_imported"] >= 2
    assert report["convergence"]["blocker_events_imported"] >= 1
    active = cg.active_blockers(dst, "GreyFrame")
    assert [b["text"] for b in active] == ["Still open blocker"]
    hist = cg.blocker_history(dst, "GreyFrame")
    resolved = [b for b in hist["resolved"] if b["text"] == "Old resolved blocker"]
    assert len(resolved) == 1
    assert resolved[0]["resolution"]["reason"] == "Resolved with receipt"
    assert resolved[0]["resolution"]["evidence_ids"] == [ev["id"]]
    # Repeated import is idempotent and keeps the same active/resolved split.
    again = transfer.import_working_set(dst, payload, project_id="GreyFrame", on_conflict="skip")
    assert again["conflict_count"] == 0
    assert [b["text"] for b in cg.active_blockers(dst, "GreyFrame")] == ["Still open blocker"]


def test_restore_never_drops_critical_blockers_or_criteria_under_small_budget(tmp_path):
    from fracktal import convergence as cg
    from fracktal import lifecycle_contract as lc

    store = _store(tmp_path, "budget.sqlite")
    h1 = H("v1")
    cg.set_mission(
        store, "GreyFrame", "Finish group 64/65", "S041",
        acceptance_criteria=[{"id": "c1", "text": "group 64/65 passes", "capability": "group64"}],
        blockers=["Need authoritative checkpoint"],
    )
    cg.record_snapshot(store, "GreyFrame", files={"group64.py": h1})
    for i in range(12):
        cg.record_verification(
            store, "GreyFrame", f"cap-{i}", "passed", summary=f"Receipt {i}",
            test_name=f"test_{i}", files={"group64.py": h1},
            provenance=f"group receipt number {i} with extra wording for token pressure",
        )
    lc.create_handoff(store, "GreyFrame", summary="Handoff", agent_id="codex")
    restored = lc.restore_session(store, "GreyFrame", task="Continue", token_budget=200)
    text = restored["intelligence"]["text"]
    assert restored["intelligence"]["used_tokens"] <= 200
    assert "group 64/65 passes" in text
    assert "Need authoritative checkpoint" in text
    assert restored["current_evidence"]
    assert restored["evidence_retrieval"]
    if restored["intelligence"].get("evidence_omitted_for_budget"):
        # Explicit retrieval references remain available outside the clipped text.
        assert any(r["tool"] == "expand_evidence" for r in restored["evidence_retrieval"])
