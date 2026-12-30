"""Reproduce the four real-world beta.3 operational issues.

Run BEFORE the fix to see the observed behavior; run AFTER the fix with
``--expect-fixed`` to verify the corrected behavior.
"""
from __future__ import annotations

import hashlib
import json
import os
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))


def digest(label: str) -> str:
    return hashlib.sha256(label.encode("utf-8")).hexdigest()


def run(expect_fixed: bool) -> int:
    from fracktal import convergence as cg
    from fracktal import integrations
    from fracktal import lifecycle_contract as lc
    from fracktal import onboarding
    from fracktal.store import FracktalStore

    out: dict = {"expect_fixed": expect_fixed}
    with tempfile.TemporaryDirectory(prefix="fracktal-repro-", ignore_cleanup_errors=True) as td:
        tmp = Path(td)
        os.environ["FRACKTAL_HOME"] = str(tmp / "home")

        # 1. Client onboarding and approval guidance.
        project = tmp / "project"
        (project / ".codex").mkdir(parents=True)
        db = tmp / "repro.sqlite"
        FracktalStore(db_path=db, enable_embeddings=False)
        cfg = onboarding.configure_agent(project, "codex", project_id="GreyFrame", db_path=db)
        toml_text = (project / ".codex" / "config.toml").read_text(encoding="utf-8")
        doctor = integrations.integration_doctor(
            project_dir=project, project_id="GreyFrame", db_path=db, clients=["codex"]
        )["clients"]["codex"]
        check_names = {c["name"] for c in doctor["checks"]}
        out["issue1"] = {
            "configured_files": cfg["files"],
            "mcp_config_has_command": "command" in toml_text,
            "doctor_check_names": sorted(check_names),
            "has_launch_preflight": "mcp_launch_preflight" in check_names,
            "has_approval_workflow": "approval_status" in check_names,
            "has_next_steps": bool(doctor.get("next_steps") or doctor.get("approval")),
            "verified_end_to_end": doctor["verified_end_to_end"],
        }

        # 2. Stale blocker survives matching evidence and checkpoint.
        store = FracktalStore(db_path=tmp / "blockers.sqlite", enable_embeddings=False)
        cg.set_mission(
            store, "GreyFrame", "Finish group 64/65", "S041",
            acceptance_criteria=[{"id": "c1", "text": "group 64/65 passes", "capability": "group64"}],
            blockers=["Need an authoritative checkpoint before proceeding"],
        )
        h1 = digest("group64-v1")
        cg.record_snapshot(store, "GreyFrame", files={"group64.py": h1}, dependencies={"fixture": "r1"})
        cg.register_capability(store, "GreyFrame", "group64")
        ev = cg.record_verification(
            store, "GreyFrame", "group64", "passed", summary="Group 64/65 receipt",
            test_name="test_group64", files={"group64.py": h1}, dependencies={"fixture": "r1"},
            acceptance_criteria=["c1"], source_revision="rev-checkpoint", provenance="group receipt",
        )
        handoff = lc.create_handoff(
            store, "GreyFrame", summary="Authoritative checkpoint recorded for group 64/65",
            next_action="Proceed to group 66", agent_id="codex",
        )
        completion = cg.assess_completion(store, "GreyFrame")
        resolved_api = hasattr(cg, "resolve_blocker")
        out["issue2"] = {
            "checkpoint_created": bool(handoff.get("checkpoint_id")),
            "matching_evidence_id": ev["evidence"]["id"],
            "valid_evidence": ev["evidence"]["current_validity"] == "valid",
            "unresolved_blockers": [cg._criterion_text(b) for b in completion["unresolved_blockers"]],
            "has_resolve_blocker_api": resolved_api,
            "has_blocker_history": "blocker_history" in completion,
        }

        # 3. Malformed SHA-256 digest accepted.
        bad_store = FracktalStore(db_path=tmp / "digest.sqlite", enable_embeddings=False)
        malformed = "abc123 def456"
        accepted_malformed = False
        malformed_error = None
        try:
            res = cg.record_verification(
                bad_store, "GreyFrame", "group64", "passed", summary="malformed digest",
                test_name="test_group64", files={"group64.py": malformed},
            )
            accepted_malformed = res["capability"]["state"] == "verified"
        except Exception as exc:  # noqa: BLE001
            malformed_error = f"{type(exc).__name__}: {exc}"
        out["issue3"] = {
            "malformed_value": malformed,
            "accepted_without_error": malformed_error is None,
            "accepted_and_marked_verified": accepted_malformed,
            "error": malformed_error,
            "has_validation_helper": hasattr(cg, "validate_file_digest"),
            "has_correction_api": hasattr(cg, "correct_verification"),
        }

        # 4. Restore does not expose current evidence references.
        restored = lc.restore_session(store, "GreyFrame", task="Continue group 65", token_budget=500)
        restored_json = json.dumps(restored, default=str)
        out["issue4"] = {
            "has_current_evidence_key": "current_evidence" in restored,
            "evidence_id_in_restore": ev["evidence"]["id"] in restored_json,
            "inputs_sha_in_restore": ev["evidence"]["content_sha256"] in restored_json,
            "used_tokens": restored["intelligence"]["used_tokens"],
            "budget_tokens": 500,
        }

    print(json.dumps(out, indent=2))
    if expect_fixed:
        ok = (
            out["issue1"]["has_launch_preflight"]
            and out["issue1"]["has_approval_workflow"]
            and out["issue1"]["has_next_steps"]
            and out["issue2"]["has_resolve_blocker_api"]
            and out["issue2"]["has_blocker_history"]
            and not out["issue3"]["accepted_and_marked_verified"]
            and out["issue3"]["has_validation_helper"]
            and out["issue3"]["has_correction_api"]
            and out["issue4"]["has_current_evidence_key"]
            and out["issue4"]["evidence_id_in_restore"]
            and out["issue4"]["inputs_sha_in_restore"]
        )
        return 0 if ok else 1
    return 0


if __name__ == "__main__":
    raise SystemExit(run("--expect-fixed" in sys.argv))
