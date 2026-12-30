"""Verify the four beta.3 operational fixes against a packaged fracktal.exe.

Usage:
    python scripts/verify_packaged_operational.py --exe <path-to-fracktal.exe> --work-dir <empty-dir>
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import sqlite3
import subprocess
import sys
from pathlib import Path


def H(label: str) -> str:
    return hashlib.sha256(label.encode("utf-8")).hexdigest()


def run(exe: list[str], args: list[str], env: dict[str, str], expect: int = 0):
    proc = subprocess.run(exe + args, capture_output=True, text=True, env=env)
    if proc.returncode != expect:
        raise AssertionError(
            f"exit {proc.returncode} (expected {expect}) for {args}\nstdout={proc.stdout}\nstderr={proc.stderr}"
        )
    return proc


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--exe", required=True)
    ap.add_argument("--work-dir", required=True)
    args = ap.parse_args()
    exe_path = str(Path(args.exe).resolve())
    work = Path(args.work_dir).resolve()
    work.mkdir(parents=True, exist_ok=True)
    home = work / "home"
    home.mkdir(exist_ok=True)
    env = {**os.environ, "FRACKTAL_HOME": str(home), "PYTHONUTF8": "0", "PYTHONIOENCODING": "cp1252"}
    exe = [exe_path]
    db = str(work / "verify.sqlite")
    project = work / "project"
    (project / ".codex").mkdir(parents=True, exist_ok=True)
    (project / ".claude").mkdir(parents=True, exist_ok=True)
    receipt: dict = {}

    version = run(exe, ["version"], env).stdout.strip()
    receipt["version"] = version
    receipt["exe"] = exe_path
    receipt["exe_sha256"] = hashlib.sha256(Path(exe_path).read_bytes()).hexdigest()

    # Issue 3: malformed digest rejected before state change at CLI boundary.
    bad = run(
        exe,
        ["lifecycle", "record-outcome", "--project-id", "GreyFrame", "--db", db,
         "--capability", "group64", "--result", "passed", "--summary", "malformed",
         "--files", "group64.py=abc123 def456", "--agent-id", "codex"],
        env, expect=2,
    )
    err = json.loads(bad.stderr.strip().splitlines()[-1])
    assert "Malformed evidence digest" in err["error"]
    with sqlite3.connect(db) as conn:
        ev_count = conn.execute("SELECT COUNT(*) FROM evidence").fetchone()[0]
        cap_count = conn.execute("SELECT COUNT(*) FROM capabilities").fetchone()[0]
    assert ev_count == 0 and cap_count == 0
    receipt["issue3_cli_reject"] = {"exit": 2, "error": err["error"], "evidence_rows": ev_count, "capability_rows": cap_count}

    # Seed valid project state through the packaged CLI.
    h1 = H("group64-v1")
    hw = H("hardware-v1")
    criteria = [{"id": "c1", "text": "group 64/65 passes", "capability": "group64"}]
    blockers = [
        {"id": "blk-checkpoint", "text": "Need an authoritative checkpoint before proceeding",
         "scope": {"capability": "group64", "files": {"group64.py": h1}}},
        {"id": "blk-hardware", "text": "KAMRUI hardware qualification", "scope": {"capability": "hardware"}},
    ]
    run(exe, ["convergence", "mission-set", "--project-id", "GreyFrame", "--db", db,
              "--objective", "Finish group 64/65", "--milestone", "S041",
              "--criteria", json.dumps(criteria), "--blockers", json.dumps(blockers)], env)
    run(exe, ["convergence", "snapshot", "--project-id", "GreyFrame", "--db", db,
              "--files", f"group64.py={h1}", "--deps", "fixture=r1",
              "--config", "mode=strict", "--env", "os=windows", "--source-revision", "rev-104"], env)
    group = json.loads(run(exe, [
        "lifecycle", "record-outcome", "--project-id", "GreyFrame", "--db", db,
        "--capability", "group64", "--result", "passed", "--summary", "Group 64/65 receipt",
        "--test-name", "test_group64", "--files", f"group64.py={h1}",
        "--deps", "fixture=r1", "--config", "mode=strict", "--env", "os=windows",
        "--criteria", json.dumps(["c1"]), "--source-revision", "rev-104",
        "--provenance", "CI receipt", "--agent-id", "codex",
    ], env).stdout)
    ev_group = group["evidence"]
    assert ev_group["current_validity"] == "valid" and group["capability"]["state"] == "verified"
    hw_out = json.loads(run(exe, [
        "lifecycle", "record-outcome", "--project-id", "GreyFrame", "--db", db,
        "--capability", "hardware", "--result", "passed", "--summary", "KAMRUI hardware trial passed",
        "--test-name", "test_kamrui_hw", "--files", f"group64.py={h1}",
        "--deps", "fixture=r1", "--kind", "hardware", "--provenance", "physical KAMRUI trial",
        "--agent-id", "codex",
    ], env).stdout)
    ev_hw = hw_out["evidence"]
    assert ev_hw["current_validity"] == "valid"

    # Issue 2: checkpoint alone does not resolve; matching evidence resolves one blocker; unrelated remains.
    handoff = json.loads(run(exe, [
        "lifecycle", "create-handoff", "--project-id", "GreyFrame", "--db", db,
        "--summary", "Authoritative checkpoint recorded for group 64/65",
        "--next-action", "Proceed to group 66", "--agent-id", "codex",
    ], env).stdout)
    active_before = json.loads(run(exe, ["convergence", "blocker-list", "--project-id", "GreyFrame", "--db", db], env).stdout)["active"]
    assert {b["id"] for b in active_before} == {"blk-checkpoint", "blk-hardware"}
    false_res = run(exe, [
        "convergence", "blocker-resolve", "--project-id", "GreyFrame", "--db", db,
        "--blocker-id", "blk-hardware", "--evidence-ids", ev_group["id"], "--reason", "wrong evidence",
    ], env, expect=2)
    assert "Blocker resolution rejected" in json.loads(false_res.stderr.strip().splitlines()[-1])["error"]
    active_after_false = json.loads(run(exe, ["convergence", "blocker-list", "--project-id", "GreyFrame", "--db", db], env).stdout)["active"]
    assert {b["id"] for b in active_after_false} == {"blk-checkpoint", "blk-hardware"}
    resolved_one = json.loads(run(exe, [
        "convergence", "blocker-resolve", "--project-id", "GreyFrame", "--db", db,
        "--blocker-id", "blk-checkpoint", "--evidence-ids", ev_group["id"],
        "--reason", "Checkpoint and group 64/65 verification receipt recorded", "--agent-id", "codex",
    ], env).stdout)
    assert resolved_one["blocker"]["status"] == "resolved"
    active_mid = json.loads(run(exe, ["convergence", "blocker-list", "--project-id", "GreyFrame", "--db", db], env).stdout)
    assert [b["id"] for b in active_mid["active"]] == ["blk-hardware"]
    assert any(b["id"] == "blk-checkpoint" and b["resolution"]["evidence_ids"] == [ev_group["id"]] for b in active_mid["resolved"])
    resolved_hw = json.loads(run(exe, [
        "convergence", "blocker-resolve", "--project-id", "GreyFrame", "--db", db,
        "--blocker-id", "blk-hardware", "--evidence-ids", ev_hw["id"],
        "--reason", "Physical KAMRUI qualification passed", "--agent-id", "codex",
    ], env).stdout)
    assert resolved_hw["remaining_active_blockers"] == []
    receipt["issue2_blockers"] = {
        "checkpoint_alone_active": [b["id"] for b in active_before],
        "checkpoint_created": bool(handoff.get("checkpoint_id")),
        "false_resolution_rejected": True,
        "after_resolving_one": [b["id"] for b in active_mid["active"]],
        "resolved_history_evidence_ids": [ev_group["id"]],
        "after_resolving_hardware_active": [],
    }

    # Issue 4: restore exposes latest concrete evidence, scope, hashes and recheck state.
    restored = json.loads(run(exe, [
        "lifecycle", "restore-session", "--project-id", "GreyFrame", "--db", db,
        "--task", "Continue group 65", "--token-budget", "600", "--agent-id", "claude",
    ], env).stdout)
    refs = {r["evidence_id"]: r for r in restored["current_evidence"]}
    sw = refs[ev_group["id"]]
    assert sw["inputs_sha256"] == ev_group["content_sha256"]
    assert sw["files"] == {"group64.py": h1} and sw["dependencies"] == {"fixture": "r1"}
    assert sw["verification_status"] == "valid" and sw["scope"] == "software"
    assert sw["software_only"] is True and sw["hardware_verified"] is False and sw["fresh_result"] is True
    hw_ref = refs[ev_hw["id"]]
    assert hw_ref["scope"] == "hardware" and hw_ref["hardware_verified"] is True
    assert ev_group["id"] in restored["intelligence"]["text"]
    assert ev_group["content_sha256"][:16] in restored["intelligence"]["text"]
    assert restored["acceptance_criteria"][0]["text"] == "group 64/65 passes"
    assert restored["latest_checkpoint"]["state"]["current_evidence"]
    assert restored["intelligence"]["used_tokens"] <= 600
    # Changed dependency negative control invalidates stale evidence and requires recheck.
    run(exe, ["convergence", "snapshot", "--project-id", "GreyFrame", "--db", db,
              "--files", f"group64.py={h1}", "--deps", "fixture=r2",
              "--config", "mode=strict", "--env", "os=windows", "--source-revision", "rev-104"], env)
    restored_after = json.loads(run(exe, [
        "lifecycle", "restore-session", "--project-id", "GreyFrame", "--db", db,
        "--task", "Continue group 65", "--token-budget", "600", "--agent-id", "claude",
    ], env).stdout)
    sw_after = {r["evidence_id"]: r for r in restored_after["current_evidence"]}[ev_group["id"]]
    assert sw_after["verification_status"] in {"invalidated", "requires_revalidation"}
    assert sw_after["fresh_result"] is False and "Dependency changed" in sw_after["validity_reason"]
    assert any(r["evidence_id"] == ev_group["id"] for r in restored_after["requires_recheck"])
    assert "RECHECK REQUIRED" in restored_after["intelligence"]["text"]
    receipt["issue4_restore"] = {
        "used_tokens": restored["intelligence"]["used_tokens"],
        "budget_tokens": 600,
        "current_evidence_count": len(restored["current_evidence"]),
        "software_scope": sw["scope"],
        "hardware_scope": hw_ref["scope"],
        "evidence_id_in_text": ev_group["id"] in restored["intelligence"]["text"],
        "inputs_sha_prefix_in_text": ev_group["content_sha256"][:16] in restored["intelligence"]["text"],
        "after_dependency_change_status": sw_after["verification_status"],
        "after_dependency_change_reason": sw_after["validity_reason"],
        "recheck_ids": [r["evidence_id"] for r in restored_after["requires_recheck"]],
    }

    # Issue 1: generated project config, launch preflight, approval diagnostics and explicit project-scoped approval.
    run(exe, ["integrate", "claude_code", "--project-dir", str(project), "--project-id", "GreyFrame",
              "--db", db, "--yes"], env)
    run(exe, ["integrate", "codex", "--project-dir", str(project), "--project-id", "GreyFrame",
              "--db", db, "--yes"], env)
    doc_before = json.loads(run(exe, [
        "integrate", "doctor", "--project-dir", str(project), "--project-id", "GreyFrame",
        "--db", db, "--clients", "claude_code,codex",
    ], env, expect=2).stdout)["clients"]
    cc_checks = {c["name"]: c for c in doc_before["claude_code"]["checks"]}
    assert cc_checks["approval_status"]["ok"] is False
    assert cc_checks["mcp_launch_preflight"]["ok"] is True
    assert doc_before["claude_code"]["verified_end_to_end"] is False
    assert any("fracktal integrate approve" in s for s in doc_before["claude_code"]["next_steps"])
    codex_checks = {c["name"]: c for c in doc_before["codex"]["checks"]}
    assert codex_checks["approval_status"]["ok"] is False
    assert any("interactive" in s.lower() and "exec" in s.lower() for s in doc_before["codex"]["next_steps"])
    preview = json.loads(run(exe, [
        "integrate", "approve", "--clients", "claude_code", "--project-dir", str(project), "--dry-run",
    ], env).stdout)["reports"][0]
    assert preview["requires_confirmation"] is True
    assert not (project / ".claude" / "settings.local.json").exists()
    approved = json.loads(run(exe, [
        "integrate", "approve", "--clients", "claude_code", "--project-dir", str(project), "--yes",
    ], env).stdout)["reports"][0]
    assert approved["ok"] is True and approved["scope"] == "project only"
    settings = json.loads((project / ".claude" / "settings.json").read_text(encoding="utf-8"))
    local = json.loads((project / ".claude" / "settings.local.json").read_text(encoding="utf-8"))
    assert "mcp__fracktal" in settings["permissions"]["allow"]
    assert "fracktal" in local["enabledMcpjsonServers"]
    assert not (home / ".claude").exists() and not (home / ".codex").exists()
    doc_after = json.loads(run(exe, [
        "integrate", "doctor", "--project-dir", str(project), "--project-id", "GreyFrame",
        "--db", db, "--clients", "claude_code",
    ], env, expect=2).stdout)["clients"]["claude_code"]
    after_checks = {c["name"]: c for c in doc_after["checks"]}
    assert after_checks["approval_status"]["ok"] is True
    assert after_checks["actual_agent_calls_observed"]["ok"] is False
    assert doc_after["verified_end_to_end"] is False
    codex_report = json.loads(run(exe, [
        "integrate", "approve", "--clients", "codex", "--project-dir", str(project), "--yes",
    ], env).stdout)["reports"][0]
    assert codex_report["requires_user_action"] is True and codex_report["written"] == []
    receipt["issue1_clients"] = {
        "doctor_checks": sorted(cc_checks),
        "launch_preflight_ok": cc_checks["mcp_launch_preflight"]["ok"],
        "claude_approval_before": doc_before["claude_code"]["approval"]["status"],
        "claude_approval_after": doc_after["approval"]["status"],
        "project_scoped_files": approved["written"],
        "global_claude_or_codex_files_written": False,
        "codex_requires_user_action": codex_report["requires_user_action"],
        "verified_end_to_end": doc_after["verified_end_to_end"],
        "real_agent_call_verified": False,
    }

    print(json.dumps(receipt, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
