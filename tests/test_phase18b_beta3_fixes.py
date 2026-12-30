"""Regression tests for the four beta.3 QA defects.

1. CLI crashes on Unicode output when stdout is redirected on Windows.
2. Integration doctor labels a generic MCP probe as a live agent call.
3. Universal AIWG integration ignores an explicit --no-import opt-out.
4. Encrypted transfer drops structured convergence intelligence.
"""
from __future__ import annotations

import copy
import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
UNICODE_TEXT = "ACE-QA alpha before \u2192 after, caf\u00e9, \u65e5\u672c\u8a9e"


def _store(tmp_path, name="fixes.sqlite"):
    from fracktal.store import FracktalStore

    return FracktalStore(db_path=tmp_path / name, enable_embeddings=False)


# ---------------------------------------------------------------------------
# 1. Unicode CLI output
# ---------------------------------------------------------------------------

def test_cli_restore_session_unicode_under_redirected_cp1252_stdout(tmp_path, monkeypatch):
    from fracktal import lifecycle_contract as lc

    monkeypatch.setenv("FRACKTAL_HOME", str(tmp_path / "home"))
    db = tmp_path / "unicode.db"
    store = _store(tmp_path, "unicode.db")
    lc.create_handoff(store, "QA-alpha", summary=UNICODE_TEXT, agent_id="qa", next_action=UNICODE_TEXT)

    env = {**os.environ, "FRACKTAL_HOME": str(tmp_path / "home"), "PYTHONIOENCODING": "cp1252", "PYTHONUTF8": "0"}
    proc = subprocess.run(
        [sys.executable, "-m", "fracktal.cli", "lifecycle", "restore-session",
         "--project-id", "QA-alpha", "--db", str(db), "--task", "QA alpha", "--agent-id", "qa-new"],
        cwd=ROOT, capture_output=True, env=env,
    )
    assert proc.returncode == 0, proc.stderr.decode("utf-8", "replace")
    payload = json.loads(proc.stdout.decode("utf-8"))
    assert payload["has_checkpoint"] is True
    assert UNICODE_TEXT in payload["latest_checkpoint"]["summary"]
    assert UNICODE_TEXT in payload["working_set"]["checkpoint"]["summary"]


def test_cli_export_and_integrate_unicode_output(tmp_path, monkeypatch):
    from fracktal import lifecycle_contract as lc

    monkeypatch.setenv("FRACKTAL_HOME", str(tmp_path / "home"))
    db = tmp_path / "unicode2.db"
    store = _store(tmp_path, "unicode2.db")
    lc.create_handoff(store, "QA-alpha", summary=UNICODE_TEXT, agent_id="qa")
    env = {**os.environ, "FRACKTAL_HOME": str(tmp_path / "home"), "PYTHONIOENCODING": "cp1252", "PYTHONUTF8": "0"}

    arec = subprocess.run(
        [sys.executable, "-m", "fracktal.cli", "export", "--project-id", "QA-alpha", "--db", str(db)],
        cwd=ROOT, capture_output=True, env=env,
    )
    assert arec.returncode == 0, arec.stderr.decode("utf-8", "replace")
    exported = json.loads(arec.stdout.decode("utf-8"))
    assert any(UNICODE_TEXT in (r.get("content") or "") for r in exported["records"])

    project = tmp_path / "project"
    (project / ".codex").mkdir(parents=True)
    brec = subprocess.run(
        [sys.executable, "-m", "fracktal.cli", "integrate", "discover",
         "--project-dir", str(project), "--project-id", "QA-alpha"],
        cwd=ROOT, capture_output=True, env=env,
    )
    assert brec.returncode == 0, brec.stderr.decode("utf-8", "replace")
    assert "clients" in json.loads(brec.stdout.decode("utf-8"))


# ---------------------------------------------------------------------------
# 2. Doctor never treats a generic probe as a live client call
# ---------------------------------------------------------------------------

def test_doctor_probe_only_is_not_verified_end_to_end(tmp_path, monkeypatch):
    from fracktal import integrations
    from fracktal.store import FracktalStore

    monkeypatch.setenv("FRACKTAL_HOME", str(tmp_path / "home"))
    project = tmp_path / "project"
    project.mkdir()
    db = tmp_path / "doctor.db"
    FracktalStore(db_path=db, enable_embeddings=False)
    integrations.integrate_client("codex", project_dir=project, project_id="QA-alpha", db_path=db, confirm=True)

    monkeypatch.setattr(integrations, "_which_any", lambda names, path_env=None: "/opt/fake/codex")
    monkeypatch.setattr(
        "fracktal.onboarding.test_agent_connection",
        lambda *a, **k: {"connected": True, "tool_count": 51, "tools": ["get_memory_stats"]},
    )
    doctor = integrations.integration_doctor(
        project_dir=project, project_id="QA-alpha", db_path=db,
        store=FracktalStore(db_path=db, enable_embeddings=False), clients=["codex"], probe=True,
    )
    result = doctor["clients"]["codex"]
    checks = {c["name"]: c for c in result["checks"]}
    assert checks["mcp_reachable"]["ok"] is True
    assert "not probed" not in checks["mcp_reachable"]["detail"]
    assert checks["generic_probe_invocation"]["ok"] is True
    assert "not evidence" in checks["generic_probe_invocation"]["detail"]
    assert checks["tool_invocation_verified"]["ok"] is False
    assert checks["actual_agent_calls_observed"]["ok"] is False
    assert result["verified_end_to_end"] is False
    assert any("generic server probe is not client evidence" in item for item in result["limitations"])


def test_doctor_config_only_and_positive_client_activity(tmp_path, monkeypatch):
    from fracktal import integrations
    from fracktal.store import FracktalStore

    monkeypatch.setenv("FRACKTAL_HOME", str(tmp_path / "home"))
    project = tmp_path / "project"
    project.mkdir()
    db = tmp_path / "doctor2.db"
    store = FracktalStore(db_path=db, enable_embeddings=False)
    integrations.integrate_client("codex", project_dir=project, project_id="QA-alpha", db_path=db, confirm=True)

    monkeypatch.setattr(integrations, "_which_any", lambda names, path_env=None: "/opt/fake/codex")
    config_only = integrations.integration_doctor(
        project_dir=project, project_id="QA-alpha", db_path=db, store=store, clients=["codex"], probe=False,
    )["clients"]["codex"]
    assert config_only["verified_end_to_end"] is False

    # A claimed agent_id record is not client evidence.
    store.store_memory(
        "Codex recorded project checkpoint", project_id="QA-alpha", agent_id="codex",
        summary="Codex activity", memory_type="note",
    )
    claimed_only = integrations.integration_doctor(
        project_dir=project, project_id="QA-alpha", db_path=db, store=store, clients=["codex"], probe=False,
    )["clients"]["codex"]
    assert {c["name"]: c for c in claimed_only["checks"]}["actual_agent_calls_observed"]["ok"] is False
    assert claimed_only["provenance"]["claimed_identity_records"]["total_rows"] >= 1

    # Transport-observed successful MCP call with matching initialize clientInfo.
    store.record_client_interaction(
        project_id="QA-alpha", operation="restore_session", transport="stdio",
        outcome="succeeded", client="codex", client_name="codex-mcp-client",
        client_version="test-1", identity_status="declared_client_info_match",
        claimed_agent_id="codex",
    )
    active = integrations.integration_doctor(
        project_dir=project, project_id="QA-alpha", db_path=db, store=store, clients=["codex"], probe=False,
    )["clients"]["codex"]
    checks = {c["name"]: c for c in active["checks"]}
    assert checks["actual_agent_calls_observed"]["ok"] is True
    assert checks["tool_invocation_verified"]["ok"] is True
    assert active["verified_end_to_end"] is True

    # Activity in another project must not count as this project's client evidence.
    store.record_client_interaction(
        project_id="other", operation="restore_session", transport="stdio",
        outcome="succeeded", client="codex", client_name="codex-mcp-client",
        client_version="test-1", identity_status="declared_client_info_match",
    )
    other = FracktalStore(db_path=tmp_path / "doctor3.db", enable_embeddings=False)
    project2 = tmp_path / "project2"
    project2.mkdir()
    integrations.integrate_client("codex", project_dir=project2, project_id="QA-beta", db_path=tmp_path / "doctor3.db", confirm=True)
    store2 = other
    store2.store_memory("Codex only in other", project_id="other", agent_id="codex")
    beta = integrations.integration_doctor(
        project_dir=project2, project_id="QA-beta", db_path=tmp_path / "doctor3.db", store=store2, clients=["codex"], probe=False,
    )["clients"]["codex"]
    assert {c["name"]: c for c in beta["checks"]}["actual_agent_calls_observed"]["ok"] is False


# ---------------------------------------------------------------------------
# 3. AIWG --no-import opt-out is respected on every path
# ---------------------------------------------------------------------------

def _aiwg_fixture(tmp_path):
    project = tmp_path / "project"
    aiwg_dir = project / ".aiwg"
    aiwg_dir.mkdir(parents=True)
    (aiwg_dir / "aiwg.config").write_text("owner=aiwg\n", encoding="utf-8")
    (aiwg_dir / "requirements.md").write_text("# Requirements\nNOIMPORT_CANARY_771\n", encoding="utf-8")
    (project / "AIWG.md").write_text("# AIWG\nNOIMPORT_CANARY_771\n", encoding="utf-8")
    return project


def _contains_canary(store, project_id):
    exported = store.export_memories(project_id=project_id, include_private=True)
    return any("NOIMPORT_CANARY_771" in (r.get("content") or "") for r in exported.get("records") or [])


def test_aiwg_no_import_respected_for_single_all_and_repair(tmp_path, monkeypatch):
    from fracktal import integrations
    from fracktal.store import FracktalStore

    monkeypatch.setenv("FRACKTAL_HOME", str(tmp_path / "home"))
    project = _aiwg_fixture(tmp_path)
    db = tmp_path / "aiwg.db"
    store = FracktalStore(db_path=db, enable_embeddings=False)

    single = integrations.integrate_client(
        "aiwg", project_dir=project, project_id="QA-aiwg", db_path=db, store=store,
        confirm=True, import_artifacts=False,
    )
    assert single["ok"] is True
    assert _contains_canary(store, "QA-aiwg") is False
    assert (project / ".aiwg" / "fracktal" / "integration.json").is_file()
    assert (project / ".aiwg" / "aiwg.config").read_text(encoding="utf-8") == "owner=aiwg\n"

    all_opt_out = integrations.integrate_all(
        project_dir=project, project_id="QA-aiwg", db_path=db, store=store,
        clients=["aiwg"], dry_run=False, confirm=True, import_artifacts=False,
    )
    assert all_opt_out["ok"] is True
    assert _contains_canary(store, "QA-aiwg") is False

    repair = integrations.repair_client(
        "aiwg", project_dir=project, project_id="QA-aiwg", db_path=db, store=store,
        confirm=True, import_artifacts=False,
    )
    assert repair["ok"] is True
    assert _contains_canary(store, "QA-aiwg") is False

    # Explicit positive control: default import still ingests the artifacts.
    positive = integrations.integrate_client(
        "aiwg", project_dir=project, project_id="QA-aiwg", db_path=db, store=store, confirm=True,
    )
    assert positive["ok"] is True
    assert _contains_canary(store, "QA-aiwg") is True


def test_cli_integrate_all_no_import_does_not_ingest_canary(tmp_path):
    project = _aiwg_fixture(tmp_path)
    home = tmp_path / "home"
    home.mkdir()
    db = tmp_path / "cli-aiwg.db"
    env = {**os.environ, "FRACKTAL_HOME": str(home)}
    proc = subprocess.run(
        [sys.executable, "-m", "fracktal.cli", "integrate", "all", "--clients", "aiwg",
         "--project-dir", str(project), "--project-id", "QA-aiwg", "--db", str(db),
         "--yes", "--no-import", "--no-hooks", "--no-instructions"],
        cwd=ROOT, capture_output=True, text=True, env=env,
    )
    assert proc.returncode == 0, proc.stderr + proc.stdout
    assert _contains_canary(_store(tmp_path, "cli-aiwg.db"), "QA-aiwg") is False
    assert (project / ".aiwg" / "fracktal" / "integration.json").is_file()


# ---------------------------------------------------------------------------
# 4. Transfer carries structured convergence intelligence
# ---------------------------------------------------------------------------

def _seed_convergence(store, project_id, files_value="33112ee14ee469c3eb52fe90322ec81dd404a0093d565a6d71ce77cbc8124e3b"):
    from fracktal import convergence as cg

    cg.set_mission(
        store, project_id, "Ship installer", "beta",
        acceptance_criteria=[
            {"id": "c1", "text": "installer works", "capability": "installer"},
            {"id": "c2", "text": "docs match", "capability": "docs"},
        ],
    )
    cg.record_snapshot(store, project_id, files={"installer.iss": files_value})
    cg.register_capability(store, project_id, "installer", description="Silent installer")
    cg.register_capability(store, project_id, "docs", description="Release docs")
    cg.record_verification(
        store, project_id, "installer", "passed", summary="Silent install verified",
        test_name="test_install", files={"installer.iss": files_value}, acceptance_criteria=["c1"],
    )
    cg.record_verification(
        store, project_id, "docs", "passed", summary="Docs verified", test_name="test_docs",
        files={"installer.iss": files_value}, acceptance_criteria=["c2"],
    )
    fa = cg.record_failed_approach(
        store, project_id, "Ship installer", "Rewrite the installer as MSI",
        observed_failure="MSI toolchain missing", root_cause="No WiX", viable_if="WiX installed",
    )
    cg.detect_loops(store, project_id, persist=True)
    return fa


def test_transfer_preserves_structured_convergence_and_invalidates_after_transfer(tmp_path):
    from fracktal import convergence as cg
    from fracktal import transfer

    src = _store(tmp_path, "src.sqlite")
    _seed_convergence(src, "QA-alpha")
    # Second source project must never leak into the transfer.
    cg.set_mission(src, "secret-other", "Secret objective", "x")
    src_caps = cg.list_capabilities(src, "QA-alpha")
    src_evidence = cg.list_evidence(src, project_id="QA-alpha")
    src_mission = cg.get_mission(src, "QA-alpha")
    src_snapshot = cg.get_snapshot(src, "QA-alpha")
    src_failed = cg.list_failed_approaches(src, "QA-alpha")
    src_interventions = cg.list_interventions(src, "QA-alpha")
    src_completion = cg.assess_completion(src, "QA-alpha")

    env = transfer.seal_working_set(src, "QA-alpha", passphrase="correct horse battery staple", machine="machine-a")
    payload = transfer.open_envelope(env, passphrase="correct horse battery staple")
    assert payload["convergence"]["version"] == transfer.CONVERGENCE_TRANSFER_VERSION

    dst = _store(tmp_path, "dst.sqlite")
    report = transfer.import_working_set(dst, payload, project_id="QA-alpha", on_conflict="skip")
    assert report["integrity_verified"] is True
    assert report["structured_intelligence_included"] is True
    conv = report["convergence"]
    assert conv["mission_imported"] == 1
    assert conv["capabilities_imported"] == len(src_caps)
    assert conv["evidence_imported"] == len(src_evidence)
    assert conv["failed_approaches_imported"] == len(src_failed)
    assert conv["interventions_imported"] == len(src_interventions)
    assert conv["snapshot_imported"] == 1

    # Parity of scoped structured intelligence.
    dst_mission = cg.get_mission(dst, "QA-alpha")
    assert dst_mission["objective"] == src_mission["objective"]
    assert dst_mission["acceptance_criteria"] == src_mission["acceptance_criteria"]
    dst_caps = cg.list_capabilities(dst, "QA-alpha")
    assert {c["name"] for c in dst_caps} == {c["name"] for c in src_caps}
    dst_evidence = cg.list_evidence(dst, project_id="QA-alpha")
    assert len(dst_evidence) == len(src_evidence)
    assert {e["summary"] for e in dst_evidence} == {e["summary"] for e in src_evidence}
    assert all(e["capability_id"] for e in dst_evidence)
    assert cg.get_snapshot(dst, "QA-alpha")["files"] == src_snapshot["files"]
    assert [f["approach"] for f in cg.list_failed_approaches(dst, "QA-alpha")] == [f["approach"] for f in src_failed]
    assert len(cg.list_interventions(dst, "QA-alpha")) == len(src_interventions)
    dst_completion = cg.assess_completion(dst, "QA-alpha")
    assert dst_completion["satisfied_count"] == src_completion["satisfied_count"] == 2
    assert dst_completion["all_required_satisfied"] == src_completion["all_required_satisfied"] is True
    assert dst_completion["recommend_completion"] == src_completion["recommend_completion"] is True

    # Repeated import is idempotent and reports no conflicts.
    counts_before = (
        len(cg.list_capabilities(dst, "QA-alpha")),
        len(cg.list_evidence(dst, project_id="QA-alpha")),
        len(cg.list_failed_approaches(dst, "QA-alpha")),
    )
    again = transfer.import_working_set(dst, payload, project_id="QA-alpha", on_conflict="skip")
    assert again["conflict_count"] == 0
    assert again["convergence"]["capabilities_imported"] == 0
    assert again["convergence"]["evidence_imported"] == 0
    assert again["convergence"]["mission_imported"] == 0
    assert again["convergence"]["capabilities_duplicates_skipped"] == len(src_caps)
    assert counts_before == (
        len(cg.list_capabilities(dst, "QA-alpha")),
        len(cg.list_evidence(dst, project_id="QA-alpha")),
        len(cg.list_failed_approaches(dst, "QA-alpha")),
    )

    # Changed dependency after transfer invalidates the transferred verification.
    cg.record_snapshot(dst, "QA-alpha", files={"installer.iss": "f998fe06afa0cfbe73e0449dc2b1698309e1b5714960f027b2858312b152c275"})
    after = cg.assess_completion(dst, "QA-alpha")
    assert after["recommend_completion"] is False
    assert after["satisfied_count"] < 2
    ev = cg.list_evidence(dst, project_id="QA-alpha")
    assert any(e["current_validity"] in {"invalidated", "invalid", "stale"} or e["status"] != "active" for e in ev)

    # Re-importing the old bundle after local change reports conflicts and never overwrites local state.
    stale = transfer.import_working_set(dst, payload, project_id="QA-alpha", on_conflict="skip")
    assert stale["conflict_count"] >= 1
    assert all(e["status"] != "active" or e["current_validity"] != "valid" for e in cg.list_evidence(dst, project_id="QA-alpha"))

    # No cross-project disclosure: the other project stays absent in the destination.
    assert cg.get_mission(dst, "secret-other")["exists"] is False
    assert cg.list_capabilities(dst, "secret-other") == []


def test_transfer_convergence_backwards_compatible_and_tamper_checks(tmp_path):
    from fracktal import transfer

    src = _store(tmp_path, "src2.sqlite")
    _seed_convergence(src, "QA-alpha")
    plain = transfer.seal_working_set(src, "QA-alpha", passphrase=None, machine="machine-a")
    payload = transfer.open_envelope(plain)

    # Tampering with the convergence section is rejected by the manifest hash.
    tampered = copy.deepcopy(plain)
    tampered["payload"]["convergence"]["capabilities"][0]["description"] = "tampered"
    with pytest.raises(transfer.TransferError):
        transfer.open_envelope(tampered)
    # Dropping convergence while the manifest lists it is rejected.
    stripped = copy.deepcopy(plain)
    stripped["payload"].pop("convergence")
    with pytest.raises(transfer.TransferError):
        transfer.open_envelope(stripped)

    # A legacy v2 payload without a convergence section still imports records/decisions/checkpoints.
    legacy = copy.deepcopy(payload)
    legacy.pop("convergence")
    legacy["manifest"].pop("convergence")
    legacy_bytes = transfer._canonical(legacy)
    import hashlib

    legacy_env = {
        "format": transfer.TRANSFER_FORMAT, "version": transfer.TRANSFER_VERSION,
        "created_at": legacy["created_at"], "project_id": "QA-alpha", "source": legacy["source"],
        "encrypted": False, "integrity": {"payload_sha256": hashlib.sha256(legacy_bytes).hexdigest()},
        "payload": legacy,
    }
    dst = _store(tmp_path, "dst2.sqlite")
    report = transfer.import_working_set(dst, transfer.open_envelope(legacy_env), project_id="QA-alpha")
    assert report["structured_intelligence_included"] is False
    assert report["convergence"]["capabilities_imported"] == 0

    # Cross-project id reuse remaps instead of overwriting another project's data.
    from fracktal import convergence as cg

    other = _store(tmp_path, "dst3.sqlite")
    first = transfer.import_working_set(other, payload, project_id="other-project")
    assert first["convergence"]["capabilities_imported"] > 0
    other_caps_before = sorted(c["id"] for c in cg.list_capabilities(other, "other-project"))
    other_evidence_before = sorted(e["id"] for e in cg.list_evidence(other, project_id="other-project"))
    second = transfer.import_working_set(other, payload, project_id="QA-alpha")
    assert second["convergence"]["capabilities_imported"] > 0
    assert sorted(c["id"] for c in cg.list_capabilities(other, "other-project")) == other_caps_before
    assert sorted(e["id"] for e in cg.list_evidence(other, project_id="other-project")) == other_evidence_before
    dest_caps = cg.list_capabilities(other, "QA-alpha")
    assert len(dest_caps) > 0
    assert set(c["id"] for c in dest_caps).isdisjoint(set(other_caps_before))


def test_transfer_convergence_wrong_key_and_truncated_file_rejected(tmp_path):
    from fracktal import transfer

    src = _store(tmp_path, "src3.sqlite")
    _seed_convergence(src, "QA-alpha")
    env = transfer.seal_working_set(src, "QA-alpha", passphrase="correct horse battery staple")
    with pytest.raises(transfer.TransferError):
        transfer.open_envelope(env, passphrase="wrong")
    tampered = copy.deepcopy(env)
    tampered["ciphertext"] = ("A" if tampered["ciphertext"][0] != "A" else "B") + tampered["ciphertext"][1:]
    with pytest.raises(transfer.TransferError):
        transfer.open_envelope(tampered, passphrase="correct horse battery staple")
    path = tmp_path / "truncated.json"
    path.write_text(json.dumps(env)[:200], encoding="utf-8")
    with pytest.raises(transfer.TransferError):
        transfer.inspect_transfer(path, passphrase="correct horse battery staple")
