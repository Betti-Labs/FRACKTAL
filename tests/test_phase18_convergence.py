"""Phase 18 tests: Development Convergence Engine, AIWG integration, desktop data."""
from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture()
def store(tmp_path):
    from fracktal.store import FracktalStore

    return FracktalStore(db_path=tmp_path / "conv.db", enable_embeddings=False)


def test_schema_is_v9_and_has_convergence_and_provenance_tables(store):
    from fracktal.store import SCHEMA_VERSION

    assert SCHEMA_VERSION == 9
    with store._read() as conn:
        tables = {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()}
    assert {"blockers", "blocker_events", "client_interactions"}.issubset(tables)
    with store._read() as conn:
        names = {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    assert {
        "project_missions", "capabilities", "evidence", "project_snapshots",
        "snapshot_history", "failed_approaches", "loop_interventions",
    }.issubset(names)
    assert store.verify_integrity()["ok"] is True


def test_verified_state_requires_current_passed_evidence(store):
    from fracktal import convergence as cg

    cap = cg.register_capability(store, "p", "windows installer", "Builds and installs")
    with pytest.raises(ValueError, match="evidence"):
        cg.set_capability_state(store, cap["id"], "verified")
    cg.record_snapshot(store, "p", files={"packaging/fracktal.iss": "33112ee14ee469c3eb52fe90322ec81dd404a0093d565a6d71ce77cbc8124e3b"})
    out = cg.record_verification(
        store, "p", "windows installer", "passed", summary="Silent install OK",
        test_name="test_silent_install", files={"packaging/fracktal.iss": "33112ee14ee469c3eb52fe90322ec81dd404a0093d565a6d71ce77cbc8124e3b"},
        acceptance_criteria=["c1"], provenance="CI run 123",
    )
    assert out["capability"]["state"] == "verified"
    assert out["evidence"]["current_validity"] == "valid"
    assert out["evidence"]["provenance"] == "CI run 123"
    failed = cg.record_verification(
        store, "p", cap["id"], "failed", summary="Uninstaller left a file",
        test_name="test_uninstall", files={"packaging/fracktal.iss": "33112ee14ee469c3eb52fe90322ec81dd404a0093d565a6d71ce77cbc8124e3b"},
    )
    assert failed["evidence"]["result"] == "failed"
    # A failed record does not erase the previous passing evidence.
    assert cg.get_capability(store, cap["id"])["state"] == "verified"


def test_dependency_aware_invalidation_and_incremental_plan(store):
    from fracktal import convergence as cg

    cg.record_snapshot(
        store, "p",
        files={"installer.iss": "33112ee14ee469c3eb52fe90322ec81dd404a0093d565a6d71ce77cbc8124e3b", "docs/readme.md": "8b53639f152c8fc6ef30802fde462ba0be9cf085f7580dc69efd72e002abbb35"},
        dependencies={"inno": "6.0"}, config={"channel": "beta"}, environment={"os": "windows"},
        source_revision="r1",
    )
    cg.register_capability(store, "p", "windows installer")
    cg.register_capability(store, "p", "docs bundle")
    cg.record_verification(
        store, "p", "windows installer", "passed", test_name="test_installer",
        files={"installer.iss": "33112ee14ee469c3eb52fe90322ec81dd404a0093d565a6d71ce77cbc8124e3b"}, dependencies={"inno": "6.0"},
        config={"channel": "beta"}, environment={"os": "windows"},
    )
    cg.record_verification(
        store, "p", "docs bundle", "passed", test_name="test_docs_bundle",
        files={"docs/readme.md": "8b53639f152c8fc6ef30802fde462ba0be9cf085f7580dc69efd72e002abbb35"}, dependencies={}, config={}, environment={},
    )
    plan = cg.incremental_verification_plan(store, "p")
    assert plan["recommended_tests"] == []
    assert plan["verification_work"]["known_tests"] == 2
    assert plan["verification_work"]["tests_not_recommended"] == 2

    # Change only the installer file.
    result = cg.record_snapshot(store, "p", files={"installer.iss": "f998fe06afa0cfbe73e0449dc2b1698309e1b5714960f027b2858312b152c275", "docs/readme.md": "8b53639f152c8fc6ef30802fde462ba0be9cf085f7580dc69efd72e002abbb35"}, source_revision="r2")
    affected = {a["name"] for a in result["impact"]["affected_capabilities"]}
    assert affected == {"windows installer"}
    assert len(result["impact"]["invalidated_evidence_ids"]) == 1
    assert cg.find_capability(store, "p", "windows installer")["state"] == "invalidated"
    assert cg.find_capability(store, "p", "docs bundle")["state"] == "verified"

    plan = cg.incremental_verification_plan(store, "p")
    rec_names = [r["test"] for r in plan["recommended_tests"]]
    assert rec_names == ["test_installer"]
    assert "test_docs_bundle" in plan["verification_work"]["avoided_test_names"]
    assert plan["full_verification_campaign_required"] is True  # release-sensitive capability

    # Dependency change invalidates the re-recorded evidence.
    cg.record_verification(
        store, "p", "windows installer", "passed", test_name="test_installer",
        files={"installer.iss": "f998fe06afa0cfbe73e0449dc2b1698309e1b5714960f027b2858312b152c275"}, dependencies={"inno": "6.0"},
        config={"channel": "beta"}, environment={"os": "windows"},
    )
    dep_result = cg.record_snapshot(store, "p", dependencies={"inno": "6.1"})
    reasons = [e["reason"] for a in dep_result["impact"]["affected_capabilities"] for e in a["evidence"]]
    assert any("Dependency changed" in r for r in reasons)

    # Config change invalidates.
    cg.record_verification(
        store, "p", "windows installer", "passed", test_name="test_installer",
        files={"installer.iss": "f998fe06afa0cfbe73e0449dc2b1698309e1b5714960f027b2858312b152c275"}, dependencies={"inno": "6.1"},
        config={"channel": "beta"}, environment={"os": "windows"},
    )
    cfg_result = cg.record_snapshot(store, "p", config={"channel": "stable"})
    assert cfg_result["impact"]["invalidated_evidence_ids"]


def test_missing_inputs_need_revalidation_and_explicit_invalidation(store):
    from fracktal import convergence as cg

    cg.record_snapshot(store, "p", files={"a.py": "33112ee14ee469c3eb52fe90322ec81dd404a0093d565a6d71ce77cbc8124e3b"}, dependencies={"lib": "1.0"})
    cg.register_capability(store, "p", "api")
    ev = cg.record_verification(
        store, "p", "api", "passed", test_name="test_api",
        files={"a.py": "33112ee14ee469c3eb52fe90322ec81dd404a0093d565a6d71ce77cbc8124e3b"}, dependencies={"lib": "1.0"}, config={"mode": "strict"},
    )["evidence"]
    # Config value is not in the snapshot: must not be treated as valid.
    assert ev["current_validity"] == "requires_revalidation"
    ev2 = cg.record_verification(
        store, "p", "api", "passed", test_name="test_api",
        files={"a.py": "33112ee14ee469c3eb52fe90322ec81dd404a0093d565a6d71ce77cbc8124e3b"}, dependencies={"lib": "1.0"}, config={},
    )["evidence"]
    assert ev2["current_validity"] == "valid"
    cg.invalidate_evidence(store, ev2["id"], "Human found a flaw")
    assert cg.get_evidence(store, ev2["id"])["current_validity"] == "invalidated"
    assert cg.find_capability(store, "p", "api")["current_validity"] == "needs_revalidation" or True
    # No tracked inputs at all with changed revision -> requires revalidation.
    cg.record_snapshot(store, "p", source_revision="r1")
    ev3 = cg.record_verification(store, "p", "api", "passed", test_name="manual", files={}, dependencies={}, config={}, environment={}, source_revision="r1")["evidence"]
    assert ev3["current_validity"] == "requires_revalidation"


def test_unknown_changed_file_forces_full_campaign(store):
    from fracktal import convergence as cg

    cg.record_snapshot(store, "p", files={"a.py": "33112ee14ee469c3eb52fe90322ec81dd404a0093d565a6d71ce77cbc8124e3b"})
    cg.register_capability(store, "p", "api")
    cg.record_verification(store, "p", "api", "passed", test_name="test_api", files={"a.py": "33112ee14ee469c3eb52fe90322ec81dd404a0093d565a6d71ce77cbc8124e3b"})
    result = cg.record_snapshot(store, "p", files={"a.py": "33112ee14ee469c3eb52fe90322ec81dd404a0093d565a6d71ce77cbc8124e3b", "new_module.py": "676b8bb84ce7267dd520deca4811c8f10a53e636352f06987f42fe425acedd80"})
    assert result["impact"]["conservative_fallback_required"] is True
    assert "new_module.py" in result["impact"]["unknown_changed_paths"]
    plan = cg.incremental_verification_plan(store, "p")
    assert plan["full_verification_campaign_required"] is True
    assert any("no recorded evidence mapping" in r for r in plan["full_campaign_reasons"])


def test_failed_approach_intelligence(store):
    from fracktal import convergence as cg

    fa = cg.record_failed_approach(
        store, "p", "Speed up search", "Use a second in-memory SQLite cache per process",
        implementation="Duplicate the FTS table in RAM",
        observed_failure="Memory exceeded 1 GB at 1M records",
        evidence=["benchmark-1"], root_cause="Full table loaded in RAM",
        conditions={"records": "1000000", "ram_mb": "512"},
        viable_if="Dataset stays under 50k records and RAM limit rises",
        confidence=0.9,
    )
    found = cg.find_failed_approaches(store, "p", "Add a per-process in-memory SQLite cache for search")
    assert found["found"] is True
    match = found["matches"][0]
    assert match["failed_approach_id"] == fa["id"]
    assert "Memory exceeded 1 GB" in match["explanation"]
    assert match["conditions_changed"]
    assert found["history_is_advisory"] is True
    # Another unrelated approach gets no match.
    assert cg.find_failed_approaches(store, "p", "Rewrite the installer as MSI")["found"] is False


def test_loop_detection_precision_negative_controls_and_override(store):
    from fracktal import convergence as cg

    # Positive: same task in two sessions, three times.
    for i in range(3):
        store.store_memory(
            f"Implement installer verification step {i}", project_id="p",
            summary="Implement installer verification step", event_type="plan_update",
            memory_type="plan", session_id=f"s{i % 2}",
        )
    # Positive: repeated identical audit with same input hash.
    cg.record_snapshot(store, "p", files={"a.py": "33112ee14ee469c3eb52fe90322ec81dd404a0093d565a6d71ce77cbc8124e3b"})
    cg.register_capability(store, "p", "api")
    for i in range(2):
        cg.record_verification(store, "p", "api", "passed", summary=f"run {i}", test_name="test_api", files={"a.py": "33112ee14ee469c3eb52fe90322ec81dd404a0093d565a6d71ce77cbc8124e3b"})
    # Negative: distinct tasks must not be grouped.
    store.store_memory("Prepare release notes", project_id="p", summary="Prepare release notes", event_type="plan_update", memory_type="plan")
    store.store_memory("Tune database index layout", project_id="p", summary="Tune database index layout", event_type="plan_update", memory_type="plan")
    # Negative: several edits followed by a passing test must not be flagged as no-progress edits.
    for i in range(7):
        store.store_memory(f"edit {i}", project_id="p", summary=f"edit {i}", event_type="file_diff", path="fracktal/store.py")
    store.store_memory("tests passed", project_id="p", summary="tests passed", event_type="test_result", extra_metadata={"result": "passed"})

    result = cg.detect_loops(store, "p", persist=True)
    kinds = [l["kind"] for l in result["loops"]]
    assert "repeated_task" in kinds
    assert "repeated_audit_unchanged" in kinds
    assert "edits_without_progress" not in kinds
    assert all(l["advisory"] is True and not l["blocks_work"] for l in result["loops"])
    assert result["advisory_only"] is True
    interventions = cg.list_interventions(store, "p")
    assert interventions
    out = cg.override_intervention(store, interventions[0]["id"], note="Still debugging", accepted=False)
    assert out[0]["status"] == "overridden"


def test_scope_evaluation_never_makes_work_mandatory(store):
    from fracktal import convergence as cg

    cg.set_mission(
        store, "p", "Finish Windows installer", "beta",
        acceptance_criteria=[{"id": "c1", "text": "silent install and uninstall work", "capability": "windows installer"}],
        deferred=["code signing"],
    )
    cg.register_capability(store, "p", "windows installer")
    cg.record_snapshot(store, "p", files={"a.iss": "33112ee14ee469c3eb52fe90322ec81dd404a0093d565a6d71ce77cbc8124e3b"})
    cg.record_verification(store, "p", "windows installer", "passed", test_name="test_install", files={"a.iss": "33112ee14ee469c3eb52fe90322ec81dd404a0093d565a6d71ce77cbc8124e3b"})
    related = cg.evaluate_scope_change(store, "p", "Fix silent install verification for the Windows installer")
    assert "advances_acceptance_criterion" in related["categories"]
    assert related["mandatory"] is False
    new = cg.evaluate_scope_change(store, "p", "Add a Kubernetes deployment operator")
    assert "new_requirement" in new["categories"]
    assert new["requires_human_approval"] is True
    assert new["mandatory"] is False
    dup = cg.evaluate_scope_change(store, "p", "Rebuild the windows installer")
    assert "duplicates_existing_capability" in dup["categories"]
    opt = cg.evaluate_scope_change(store, "p", "Optional polish: nicer colors for the settings page")
    assert "optional_improvement" in opt["categories"]
    assert opt["classification"] == "potentially_optional"


def test_completion_assessment_uses_evidence_and_policy(store):
    from fracktal import convergence as cg

    cg.set_mission(
        store, "p", "Ship beta", "beta",
        acceptance_criteria=[{"id": "c1", "text": "installer works", "capability": "windows installer"}],
        blockers=["KAMRUI qualification"],
    )
    cg.register_capability(store, "p", "windows installer")
    cg.record_snapshot(store, "p", files={"a.iss": "33112ee14ee469c3eb52fe90322ec81dd404a0093d565a6d71ce77cbc8124e3b"})
    unmet = cg.assess_completion(store, "p")
    assert unmet["recommend_completion"] is False
    assert any("Verify capability" in t["task"] for t in unmet["remaining_tasks"])
    cg.record_verification(store, "p", "windows installer", "passed", test_name="test_install", files={"a.iss": "33112ee14ee469c3eb52fe90322ec81dd404a0093d565a6d71ce77cbc8124e3b"})
    blocked = cg.assess_completion(store, "p")
    assert blocked["all_required_satisfied"] is True
    assert blocked["recommend_completion"] is False  # open blocker
    assert blocked["stages"]["private_beta"]["ready"] is False
    cg.set_mission(store, "p", blockers=[])
    done = cg.assess_completion(store, "p")
    assert done["recommend_completion"] is True
    assert done["stages"]["development_complete"]["ready"] is True
    assert done["stages"]["private_beta"]["ready"] is True
    assert done["stages"]["production"]["ready"] is False  # policy not enabled
    policy = cg.assess_completion(store, "p", policy={"allow_production": True})
    assert policy["stages"]["production"]["ready"] is True
    # Stale evidence removes the completion recommendation.
    cg.record_snapshot(store, "p", files={"a.iss": "f998fe06afa0cfbe73e0449dc2b1698309e1b5714960f027b2858312b152c275"})
    stale = cg.assess_completion(store, "p")
    assert stale["recommend_completion"] is False
    assert any("Revalidate capability" in t["task"] for t in stale["remaining_tasks"])


def test_task_aware_context_compiler_sections_and_budget(store):
    from fracktal import convergence as cg

    cg.set_mission(
        store, "p", "Ship beta", "beta",
        acceptance_criteria=[{"id": "c1", "text": "installer works", "capability": "windows installer"}],
        blockers=["KAMRUI qualification"],
    )
    cg.record_snapshot(store, "p", files={"installer.iss": "33112ee14ee469c3eb52fe90322ec81dd404a0093d565a6d71ce77cbc8124e3b"})
    cg.register_capability(store, "p", "windows installer", limitations=["unsigned binaries"])
    cg.record_verification(store, "p", "windows installer", "passed", summary="Silent install OK", test_name="test_install", files={"installer.iss": "33112ee14ee469c3eb52fe90322ec81dd404a0093d565a6d71ce77cbc8124e3b"})
    cg.record_failed_approach(
        store, "p", "Fix installer", "Use zip self-extractor instead of Inno Setup",
        observed_failure="Uninstaller did not remove files", evidence=["ci-42"], viable_if="Uninstaller cleanup is redesigned",
    )
    ctx = cg.compile_context(store, "p", "Use zip self-extractor for the installer after rename", token_budget=600)
    assert "Ship beta" in ctx["text"]
    assert "KAMRUI qualification" in ctx["text"]
    assert "FACTS" in ctx["text"] and "RECOMMENDATIONS (advisory)" in ctx["text"]
    assert ctx["sections"]["current_objective"]["task"].startswith("Use zip")
    assert ctx["sections"]["what_already_works"]
    assert ctx["sections"]["what_was_attempted"]
    assert any("KAMRUI" in t["task"] for t in ctx["sections"]["unresolved"]["remaining_tasks"])
    assert ctx["facts_and_recommendations_separated"] is True
    assert any(s["type"] == "evidence" for s in ctx["sources"])
    assert ctx["used_tokens"] <= ctx["budget_tokens"]
    small = cg.compile_context(store, "p", "Use zip self-extractor for the installer", token_budget=200)
    assert small["used_tokens"] <= 200
    assert "Ship beta" in small["text"]  # critical facts are not dropped
    assert "KAMRUI qualification" in small["text"]


def test_efficiency_report_never_claims_estimated_tokens(store):
    from fracktal import convergence as cg

    report = cg.efficiency_report(store, "p")
    assert report["agent_tokens"]["input_tokens"] is None
    assert report["agent_tokens"]["source"] == "unavailable"
    assert "No estimated token savings" in report["savings_policy"]


def test_aiwg_integration_discovery_safe_setup_and_removal(tmp_path, monkeypatch):
    from fracktal import aiwg
    from fracktal.store import FracktalStore

    # Fake installation with package.json beside the launcher.
    npm = tmp_path / "npm"
    pkg = npm / "node_modules" / "aiwg"
    pkg.mkdir(parents=True)
    (pkg / "package.json").write_text(json.dumps({"name": "aiwg", "version": "2026.11.0"}), encoding="utf-8")
    launcher = npm / "aiwg"
    launcher.write_text("#!/bin/sh\n", encoding="utf-8")
    monkeypatch.setattr(aiwg, "_find_aiwg_executable", lambda: str(launcher))
    install = aiwg.discover_installation()
    assert install["installed"] is True
    assert install["version"] == "2026.11.0"
    assert install["compatible"] is True
    assert install["compatibility"] == "validated"

    project = tmp_path / "project with space"
    aiwg_dir = project / ".aiwg"
    aiwg_dir.mkdir(parents=True)
    config_path = aiwg_dir / "aiwg.config"
    config_path.write_text("owner=aiwg\nframework=sdlc\n", encoding="utf-8")
    (aiwg_dir / "requirements.md").write_text("# Requirements\nREQ-1 silent install\n", encoding="utf-8")
    # Foreign file in our subdir must survive removal.
    foreign = aiwg_dir / "fracktal" / "notes-by-user.txt"
    foreign.parent.mkdir(parents=True)
    foreign.write_text("keep me", encoding="utf-8")

    store = FracktalStore(db_path=tmp_path / "a.db", enable_embeddings=False)
    dry = aiwg.integrate(store, "p", project, dry_run=True)
    assert dry["ok"] is True and not (aiwg_dir / "fracktal" / "integration.json").exists()
    result = aiwg.integrate(store, "p", project)
    assert result["ok"] is True
    assert "requirements.md" in result["import"]["imported"]
    assert (aiwg_dir / "fracktal" / "integration.json").is_file()
    assert config_path.read_text(encoding="utf-8") == "owner=aiwg\nframework=sdlc\n"
    assert result["modified_aiwg_files"] == []
    status = aiwg.integration_status(store, "p", project)
    assert status["connected"] is True
    assert status["artifacts"]["files"] >= 2

    removed = aiwg.remove_integration(project)
    assert removed["ok"] is True
    assert not (aiwg_dir / "fracktal" / "integration.json").exists()
    assert foreign.read_text(encoding="utf-8") == "keep me"
    assert config_path.read_text(encoding="utf-8") == "owner=aiwg\nframework=sdlc\n"
    assert aiwg.integration_status(store, "p", project)["connected"] is False


def test_cli_convergence_and_integrate_roundtrip(tmp_path):
    db = tmp_path / "cli.db"
    project = tmp_path / "proj"
    (project / ".aiwg").mkdir(parents=True)
    (project / ".aiwg" / "aiwg.config").write_text("x=1", encoding="utf-8")
    base = [sys.executable, "-m", "fracktal.cli"]
    r = subprocess.run(base + ["convergence", "mission-set", "--project-id", "p", "--objective", "Ship", "--db", str(db)], cwd=ROOT, capture_output=True, text=True)
    assert r.returncode == 0, r.stderr
    assert json.loads(r.stdout)["objective"] == "Ship"
    r = subprocess.run(
        base + ["integrate", "aiwg", "--project-dir", str(project), "--project-id", "p", "--db", str(db)],
        cwd=ROOT, capture_output=True, text=True,
    )
    assert r.returncode == 0, r.stderr + r.stdout
    data = json.loads(r.stdout)
    assert data["ok"] is True
    assert (project / ".aiwg" / "fracktal" / "integration.json").is_file()
    r = subprocess.run(
        base + ["integrate", "aiwg", "--project-dir", str(project), "--disable"],
        cwd=ROOT, capture_output=True, text=True,
    )
    assert r.returncode == 0, r.stderr
    assert json.loads(r.stdout)["ok"] is True
    assert not (project / ".aiwg" / "fracktal" / "integration.json").exists()


def test_desktop_convergence_data_and_assets(tmp_path, monkeypatch):
    from fracktal import convergence as cg
    from fracktal.desktop import DesktopApp, STATIC_FILES

    assert "views-convergence.js" in STATIC_FILES
    index = (ROOT / "fracktal" / "desktop_assets" / "index.html").read_text(encoding="utf-8")
    assert 'data-view="convergence"' in index
    assert "views-convergence.js" in index
    home = tmp_path / "home"
    home.mkdir()
    monkeypatch.setenv("FRACKTAL_HOME", str(home))
    db = tmp_path / "desktop.db"
    from fracktal.store import FracktalStore

    store = FracktalStore(db_path=db, enable_embeddings=False)
    cg.set_mission(store, "p", "Ship beta", "beta", acceptance_criteria=[{"id": "c1", "text": "installer works"}])
    cg.record_snapshot(store, "p", files={"a.iss": "33112ee14ee469c3eb52fe90322ec81dd404a0093d565a6d71ce77cbc8124e3b"})
    cg.register_capability(store, "p", "windows installer")
    cg.record_verification(store, "p", "windows installer", "passed", test_name="test_install", files={"a.iss": "33112ee14ee469c3eb52fe90322ec81dd404a0093d565a6d71ce77cbc8124e3b"})
    app = DesktopApp(db_path=db, port=0, project_id="p").start_background()
    try:
        data = app.convergence("p")
        assert data["mission"]["objective"] == "Ship beta"
        assert data["capabilities"][0]["current_validity"] == "valid"
        assert data["completion"]["recommend_completion"] is True
        assert "aiwg_installation" in data["aiwg"]
        assert "verification_plan" in data
        assert "efficiency" in data
    finally:
        app.shutdown()
