"""Phase 18B tests: universal integrations, identity, lifecycle contract, AIWG artifacts, interventions, desktop."""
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
    return FracktalStore(db_path=tmp_path / "p18b.db", enable_embeddings=False)


def test_universal_discovery_is_read_only_and_reports_capability_levels(tmp_path):
    from fracktal import integrations

    home = tmp_path / "home"
    for rel in (".codex", ".claude", ".gemini", ".muse", ".freebuff"):
        (home / rel).mkdir(parents=True)
    project = tmp_path / "project"
    project.mkdir()
    out = integrations.discover_clients(project_dir=project, home=home, path_env="")
    assert out["clients"]["codex"]["installed"] is True
    assert out["clients"]["codex"]["state"] == "supported"
    assert out["clients"]["claude_code"]["auto_configurable"] is True
    assert out["clients"]["freebuff"]["installed"] is True
    assert out["clients"]["muse"]["auto_configurable"] is False
    assert out["clients"]["muse"]["state"] == "partial"
    assert out["clients"]["gemini_cli"]["auto_configurable"] is False
    assert out["clients"]["codex"]["tool_invocation_verified"] is False
    assert out["clients"]["codex"]["state"] != "verified"
    assert list(project.iterdir()) == []  # discovery never writes
    contract = integrations.universal_integration_contract()
    assert "mcp_plus_instructions" in contract["capability_levels"]
    assert "aiwg" in contract["clients"]


def test_integrate_preview_confirmation_idempotency_preserves_config_and_removes_cleanly(tmp_path, monkeypatch):
    from fracktal import integrations

    monkeypatch.setenv("FRACKTAL_HOME", str(tmp_path / "home"))
    project = tmp_path / "project"
    (project / ".codex").mkdir(parents=True)
    (project / ".codex" / "config.toml").write_text('model = "keep-me"\n', encoding="utf-8")
    (project / "AGENTS.md").write_text("# Existing rules\nKeep this line.\n", encoding="utf-8")
    db = tmp_path / "db.sqlite"

    preview = integrations.integrate_client("codex", project_dir=project, project_id="p", db_path=db, confirm=False)
    assert preview["requires_confirmation"] is True
    assert preview["dry_run"] is False
    assert "fracktal" not in (project / ".codex" / "config.toml").read_text(encoding="utf-8").lower()

    first = integrations.integrate_client("codex", project_dir=project, project_id="p", db_path=db, confirm=True)
    assert first["ok"] is True and first["hooks"] is True and first["instructions"] is True
    toml = (project / ".codex" / "config.toml").read_text(encoding="utf-8")
    agents = (project / "AGENTS.md").read_text(encoding="utf-8")
    hooks = (project / ".codex" / "hooks.json").read_text(encoding="utf-8")
    assert 'model = "keep-me"' in toml and "mcp_servers.fracktal" in toml
    assert "Keep this line." in agents and "FRACKTAL:BEGIN" in agents
    assert "fracktal" in hooks.lower()

    second = integrations.integrate_client("codex", project_dir=project, project_id="p", db_path=db, confirm=True)
    assert second["ok"] is True
    assert (project / ".codex" / "config.toml").read_text(encoding="utf-8").count("[mcp_servers.fracktal]") == 1
    assert (project / "AGENTS.md").read_text(encoding="utf-8").count("FRACKTAL:BEGIN") == 1
    hooks_doc = json.loads((project / ".codex" / "hooks.json").read_text(encoding="utf-8"))
    starts = [h for g in hooks_doc["hooks"]["SessionStart"] for h in g.get("hooks", []) if "fracktal.hooks session-start --client codex" in h.get("command", "")]
    ends = [h for g in hooks_doc["hooks"]["SessionEnd"] for h in g.get("hooks", []) if "fracktal.hooks session-end --client codex" in h.get("command", "")]
    assert len(starts) == 1 and len(ends) == 1

    status = integrations.integrations_status(project_dir=project, project_id="p", home=tmp_path / "empty-home")
    assert status["clients"]["codex"]["configured"] is True
    assert status["clients"]["codex"]["state"] == "configured"
    assert status["clients"]["codex"]["tool_invocation_verified"] is False

    doctor = integrations.integration_doctor(project_dir=project, project_id="p", db_path=db)
    checks = {c["name"]: c for c in doctor["clients"]["codex"]["checks"]}
    assert checks["configuration_generated"]["ok"] is True
    assert checks["mcp_reachable"]["ok"] is False
    assert doctor["clients"]["codex"]["verified_end_to_end"] is False  # no false connected claim

    removed = integrations.disconnect_client("codex", project_dir=project)
    assert removed["ok"] is True
    toml_after = (project / ".codex" / "config.toml").read_text(encoding="utf-8")
    agents_after = (project / "AGENTS.md").read_text(encoding="utf-8")
    assert 'model = "keep-me"' in toml_after and "mcp_servers.fracktal" not in toml_after
    assert "Keep this line." in agents_after and "FRACKTAL:BEGIN" not in agents_after


def test_integrate_all_requires_confirmation_and_muse_is_not_fake_connected(tmp_path, monkeypatch):
    from fracktal import integrations

    monkeypatch.setenv("FRACKTAL_HOME", str(tmp_path / "home"))
    home = tmp_path / "home"
    (home / ".codex").mkdir(parents=True)
    project = tmp_path / "project"
    project.mkdir()
    db = tmp_path / "db.sqlite"
    preview = integrations.integrate_all(project_dir=project, project_id="p", db_path=db, home=home, dry_run=True)
    assert preview["preview"] is True and preview["requires_confirmation"] is True
    assert not (project / ".codex").exists()
    muse = integrations.integrate_client("muse", project_dir=project, project_id="p", db_path=db, confirm=True)
    assert muse["ok"] is False
    assert "No supported Muse" in muse["error"]
    all_result = integrations.integrate_all(
        project_dir=project, project_id="p", db_path=db, home=home,
        dry_run=False, confirm=True, clients=["codex"],
    )
    assert all_result["ok"] is True
    assert (project / ".codex" / "config.toml").is_file()


def test_aiwg_root_instructions_incremental_changes_rename_delete_and_config_preservation(tmp_path, monkeypatch):
    from fracktal import aiwg

    monkeypatch.setenv("FRACKTAL_HOME", str(tmp_path / "home"))
    project = tmp_path / "project"
    aiwg_dir = project / ".aiwg"
    aiwg_dir.mkdir(parents=True)
    config = aiwg_dir / "aiwg.config"
    config.write_text("owner=aiwg\n", encoding="utf-8")
    (aiwg_dir / "requirements.md").write_text("# Requirements\nREQ-1\n", encoding="utf-8")
    (project / "AIWG.md").write_text("# AIWG instruction\nUse SDLC flow.\n", encoding="utf-8")
    (project / "WORKSPACE.md").write_text("# Workspace\n", encoding="utf-8")
    store = __import__("fracktal.store", fromlist=["FracktalStore"]).FracktalStore(
        db_path=tmp_path / "a.db", enable_embeddings=False
    )
    result = aiwg.import_aiwg(store, "p", aiwg_dir)
    assert "project-root/AIWG.md" in result["imported"]
    assert "project-root/WORKSPACE.md" in result["imported"]
    assert "requirements.md" in result["imported"]
    assert set(result["root_instructions"]) == {"project-root/AIWG.md", "project-root/WORKSPACE.md"}
    assert (project / "AIWG.md").read_text(encoding="utf-8").startswith("# AIWG instruction")  # read-only

    # Unchanged rerun is incremental.
    again = aiwg.import_aiwg(store, "p", aiwg_dir)
    assert again["imported"] == [] and again["skipped"] == 4
    # Modify root instruction and an artifact.
    (project / "AIWG.md").write_text("# AIWG instruction\nUpdated flow.\n", encoding="utf-8")
    (aiwg_dir / "requirements.md").write_text("# Requirements\nREQ-1\nREQ-2\n", encoding="utf-8")
    st = aiwg.status(store, "p", aiwg_dir)
    assert "project-root/AIWG.md" in st["changed"]
    assert "requirements.md" in st["changed"]
    assert set(st["root_instructions_tracked"]) == {"project-root/AIWG.md", "project-root/WORKSPACE.md"}
    changed = aiwg.import_aiwg(store, "p", aiwg_dir)
    assert "project-root/AIWG.md" in changed["imported"]
    # Rename an artifact: same content at a new path is reported as renamed.
    (aiwg_dir / "requirements.md").rename(aiwg_dir / "requirements-v2.md")
    st2 = aiwg.status(store, "p", aiwg_dir)
    assert {"from": "requirements.md", "to": "requirements-v2.md"} in st2["renamed"]
    # Deleted artifact.
    (aiwg_dir / "requirements-v2.md").unlink()
    st3 = aiwg.status(store, "p", aiwg_dir)
    assert "requirements.md" in st3["deleted"] or "requirements-v2.md" in st3["deleted"]
    # Integration writes only under .aiwg/fracktal and removal preserves AIWG config/docs.
    (aiwg_dir / "requirements.md").write_text("# Requirements\nREQ-1\n", encoding="utf-8")
    integrated = aiwg.integrate(store, "p", project)
    assert integrated["ok"] is True
    assert config.read_text(encoding="utf-8") == "owner=aiwg\n"
    assert integrated["modified_aiwg_files"] == []
    removed = aiwg.remove_integration(project)
    assert removed["ok"] is True
    assert config.read_text(encoding="utf-8") == "owner=aiwg\n"
    assert (project / "AIWG.md").is_file()


def test_universal_project_identity_worktree_branch_and_mapping(tmp_path, monkeypatch):
    from fracktal import identity

    monkeypatch.setenv("FRACKTAL_HOME", str(tmp_path / "home"))
    repo = tmp_path / "repo"
    repo.mkdir()
    git = ["git", "-C", str(repo)]
    subprocess.run(git + ["init", "-q"], check=True)
    subprocess.run(git + ["config", "user.email", "test@example.com"], check=True)
    subprocess.run(git + ["config", "user.name", "Test"], check=True)
    (repo / "a.txt").write_text("a\n", encoding="utf-8")
    subprocess.run(git + ["add", "a.txt"], check=True)
    subprocess.run(git + ["commit", "-q", "-m", "initial"], check=True)
    subprocess.run(git + ["remote", "add", "origin", "git@github.com:LarityLabs/FRACKTAL.git"], check=True)

    main = identity.resolve_project_identity(repo, isolate_branch=True)
    assert main["is_git"] is True
    assert main["canonical_remote"] == "github.com/laritylabs/fracktal"
    assert main["project_id"] == "repo"
    assert main["branch"] in {"main", "master"}
    assert main["branch_project_id"].startswith("repo::")
    assert identity.normalize_remote("https://github.com/LarityLabs/FRACKTAL.git") == "github.com/laritylabs/fracktal"

    # Worktree shares the repository stable id.
    wt = tmp_path / "wt"
    subprocess.run(git + ["worktree", "add", "-q", "-b", "experiment", str(wt)], check=True)
    ex = identity.resolve_project_identity(wt, isolate_branch=True)
    assert ex["stable_id"] == main["stable_id"]
    assert ex["branch"] == "experiment"
    assert ex["branch_project_id"] != main["branch_project_id"]
    assert any("worktree" in w.lower() for w in ex["warnings"])

    # Explicit mapping overrides a folder-derived id and isolates non-Git creative project.
    creative = tmp_path / "Scene Project"
    creative.mkdir()
    assert identity.resolve_project_identity(creative)["project_id"] == "Scene-Project"
    mapped = identity.register_identity_mapping(creative, "muse-intro")
    assert mapped["project_id"] == "muse-intro"
    assert identity.identity_diagnostics(mapped)["ok"] is True


def test_consolidated_lifecycle_contract_and_idempotency(tmp_path):
    from fracktal import convergence as cg
    from fracktal import lifecycle_contract as lc
    from fracktal.store import FracktalStore

    store = FracktalStore(db_path=tmp_path / "life.sqlite", enable_embeddings=False)
    cg.set_mission(
        store, "p", "Ship installer", "beta",
        acceptance_criteria=[{"id": "c1", "text": "installer works", "capability": "installer"}],
    )
    cg.record_snapshot(store, "p", files={"a.iss": "33112ee14ee469c3eb52fe90322ec81dd404a0093d565a6d71ce77cbc8124e3b"})
    began = lc.begin_task(store, "p", "Verify installer", token_budget=500, agent_id="codex")
    assert began["objective"] == "Ship installer"
    assert began["used_tokens"] <= 500
    assert "verified_work" in began and "constraints" in began

    rec1 = lc.record_outcome(
        store, "p", capability="installer", result="passed", summary="Silent install passed",
        test_name="test_install", files={"a.iss": "33112ee14ee469c3eb52fe90322ec81dd404a0093d565a6d71ce77cbc8124e3b"}, acceptance_criteria=["c1"],
        source_revision="r1", idempotency_key="ci-100", agent_id="codex",
    )
    rec2 = lc.record_outcome(
        store, "p", capability="installer", result="passed", summary="Silent install passed",
        test_name="test_install", files={"a.iss": "33112ee14ee469c3eb52fe90322ec81dd404a0093d565a6d71ce77cbc8124e3b"}, acceptance_criteria=["c1"],
        source_revision="r1", idempotency_key="ci-100", agent_id="codex",
    )
    assert rec1["deduplicated"] is False and rec2["deduplicated"] is True
    assert rec2["evidence"]["id"] == rec1["evidence"]["id"]

    assessed = lc.assess_work(store, "p", "Verify installer", agent_id="claude")
    assert assessed["advisory"] is True and assessed["blocks_work"] is False
    impact = lc.assess_change_impact(store, "p")
    assert impact["operation"] == "assess_change_impact"
    plan = lc.recommend_verification(store, "p")
    assert plan["operation"] == "recommend_verification"
    completion = lc.assess_completion(store, "p")
    assert completion["recommend_completion"] is True

    handoff = lc.create_handoff(
        store, "p", summary="Installer verified. Remaining: docs.", session_id="s1",
        agent_id="codex", unfinished_tasks=["Update release notes"], next_action="Update release notes",
    )
    assert handoff["checkpoint_id"]
    restored = lc.restore_session(store, "p", task="Update release notes", agent_id="claude")
    assert restored["has_checkpoint"] is True
    assert restored["latest_checkpoint"]["summary"].startswith("Installer verified")
    assert restored["working_set"]["checkpoint"]["id"] == handoff["checkpoint_id"]
    assert restored["intelligence"]["used_tokens"] <= 900
    assert restored["working_set"]["project_id"] == "p"


def test_lifecycle_idempotency_never_hides_changed_inputs(tmp_path):
    from fracktal import convergence as cg
    from fracktal import lifecycle_contract as lc
    from fracktal.store import FracktalStore

    store = FracktalStore(db_path=tmp_path / "life2.sqlite", enable_embeddings=False)
    cg.record_snapshot(store, "p", files={"a.py": "33112ee14ee469c3eb52fe90322ec81dd404a0093d565a6d71ce77cbc8124e3b"})
    first = lc.record_outcome(
        store, "p", capability="api", result="passed", summary="api verified", test_name="test_api",
        idempotency_key="same-key", agent_id="codex",
    )
    assert first["deduplicated"] is False
    # Changed snapshot with the same explicit key must record new evidence, not dedup old evidence.
    cg.record_snapshot(store, "p", files={"a.py": "f998fe06afa0cfbe73e0449dc2b1698309e1b5714960f027b2858312b152c275"})
    second = lc.record_outcome(
        store, "p", capability="api", result="passed", summary="api verified", test_name="test_api",
        idempotency_key="same-key", agent_id="claude",
    )
    assert second["deduplicated"] is False
    assert second["evidence"]["id"] != first["evidence"]["id"]
    assert second["evidence"]["current_validity"] == "valid"
    # A decision recorded through the contract enters the decisions table (loop detection sees it).
    d1 = lc.record_outcome(store, "p", outcome_type="decision", summary="Keep SQLite as local store", idempotency_key="d1")
    d2 = lc.record_outcome(store, "p", outcome_type="decision", summary="Keep SQLite as local store", idempotency_key="d1")
    assert d1["deduplicated"] is False and d2["deduplicated"] is True
    assert any(d["title"].startswith("Keep SQLite") for d in store.list_decisions("p"))


def test_branch_isolation_wired_through_lifecycle_contract(tmp_path):
    from fracktal import lifecycle_contract as lc
    from fracktal.store import FracktalStore

    repo = tmp_path / "repo"
    repo.mkdir()
    git = ["git", "-C", str(repo)]
    subprocess.run(git + ["init", "-q"], check=True)
    subprocess.run(git + ["config", "user.email", "test@example.com"], check=True)
    subprocess.run(git + ["config", "user.name", "Test"], check=True)
    (repo / "a.py").write_text("a\n", encoding="utf-8")
    subprocess.run(git + ["add", "a.py"], check=True)
    subprocess.run(git + ["commit", "-q", "-m", "initial"], check=True)
    branch = subprocess.run(git + ["rev-parse", "--abbrev-ref", "HEAD"], capture_output=True, text=True).stdout.strip()

    store = FracktalStore(db_path=tmp_path / "branch.sqlite", enable_embeddings=False)
    stable_pid = lc.scoped_project_id("proj", project_dir=str(repo), isolate_branch=False)
    branch_pid = lc.scoped_project_id("proj", project_dir=str(repo), isolate_branch=True)
    assert stable_pid == "proj"
    assert branch_pid == f"proj::{branch}"
    stable = lc.record_outcome(
        store, stable_pid, capability="api", result="passed", summary="stable verified", test_name="test_api",
    )
    # Experimental branch records a different snapshot in its own namespace.
    lc.record_outcome(
        store, branch_pid, capability="api", result="passed", summary="experiment verified", test_name="test_api",
    )
    from fracktal import convergence as cg
    cg.record_snapshot(store, branch_pid, files={"a.py": "748be63c87c9fad252fbd0a2e16d0bdd446d2f7acb456b820ed417e9b1f451df"}, source_revision="exp")
    # Stable branch evidence is untouched and still valid.
    stable_ev = cg.get_evidence(store, stable["evidence"]["id"])
    assert stable_ev["current_validity"] == "valid"


def test_intervention_severity_fatigue_and_override_cooldown(store):
    from fracktal import convergence as cg

    cg.record_snapshot(store, "p", files={"a.py": "33112ee14ee469c3eb52fe90322ec81dd404a0093d565a6d71ce77cbc8124e3b"})
    cg.register_capability(store, "p", "api")
    for _ in range(2):
        cg.record_verification(store, "p", "api", "passed", test_name="test_api", files={"a.py": "33112ee14ee469c3eb52fe90322ec81dd404a0093d565a6d71ce77cbc8124e3b"})
    first = cg.detect_loops(store, "p", persist=True)
    assert first["count"] >= 1
    loop = first["loops"][0]
    assert loop["severity"] in {
        "strong_evidence_of_repeated_work", "possible_redundant_work",
        "potential_architectural_contradiction", "potential_scope_expansion", "informational",
    }
    iid = loop["intervention_id"]
    cg.override_intervention(store, iid, note="Reviewed manually; inputs are intentionally fixed", accepted=False)
    second = cg.detect_loops(store, "p", persist=False)
    assert second["suppressed_count"] >= 1
    assert not any(l["intervention_id"] == iid for l in second["loops"])
    included = cg.detect_loops(store, "p", persist=False, include_suppressed=True)
    suppressed = included["suppressed"][0]
    assert suppressed["suppressed"] is True
    assert "Reviewed manually" in suppressed["suppression_reason"]
    # Cooldown expiry brings the finding back without blocking work.
    expired = cg.detect_loops(store, "p", persist=False, override_suppression_seconds=0)
    assert any(l["kind"] == "repeated_audit_unchanged" for l in expired["loops"])
    # Severity is exposed on stored interventions too.
    assert all("severity" in i for i in cg.list_interventions(store, "p"))


def test_context_cache_invalidates_on_writes_and_meets_warm_target(store):
    import time
    from fracktal import convergence as cg

    cg.record_snapshot(store, "p", files={"a.py": "33112ee14ee469c3eb52fe90322ec81dd404a0093d565a6d71ce77cbc8124e3b"})
    cg.register_capability(store, "p", "api")
    cg.set_mission(store, "p", "Ship API", "beta", acceptance_criteria=[{"id": "c1", "text": "api works", "capability": "api"}])
    cg.record_verification(store, "p", "api", "passed", test_name="test_api", files={"a.py": "33112ee14ee469c3eb52fe90322ec81dd404a0093d565a6d71ce77cbc8124e3b"}, acceptance_criteria=["c1"])
    cg.clear_context_cache()
    c1 = cg.compile_context(store, "p", "Check API", token_budget=600)
    # Warm cache hit returns equivalent copy quickly.
    t0 = time.perf_counter()
    c2 = cg.compile_context(store, "p", "Check API", token_budget=600)
    assert (time.perf_counter() - t0) * 1000 < 25.0
    assert c2["text"] == c1["text"]
    c2["sections"]["current_objective"]["mission"] = "mutated"
    assert cg.compile_context(store, "p", "Check API", token_budget=600)["sections"]["current_objective"]["mission"] == "Ship API"
    # Write invalidates cache.
    cg.record_snapshot(store, "p", files={"a.py": "f998fe06afa0cfbe73e0449dc2b1698309e1b5714960f027b2858312b152c275"})
    c3 = cg.compile_context(store, "p", "Check API", token_budget=600)
    assert c3["sections"]["what_changed"]["changed_paths"] == ["a.py"]


def test_docs_only_unknown_change_does_not_force_full_campaign(store):
    from fracktal import convergence as cg

    cg.record_snapshot(store, "p", files={"src/a.py": "33112ee14ee469c3eb52fe90322ec81dd404a0093d565a6d71ce77cbc8124e3b", "README.md": "8b53639f152c8fc6ef30802fde462ba0be9cf085f7580dc69efd72e002abbb35"})
    cg.register_capability(store, "p", "api")
    cg.record_verification(store, "p", "api", "passed", test_name="test_api", files={"src/a.py": "33112ee14ee469c3eb52fe90322ec81dd404a0093d565a6d71ce77cbc8124e3b"})
    result = cg.record_snapshot(store, "p", files={"src/a.py": "33112ee14ee469c3eb52fe90322ec81dd404a0093d565a6d71ce77cbc8124e3b", "README.md": "e788103ee15318fcd2af9b73b4ebbb33a903b020de7b307d71f5fed0f433e548", "docs/guide.md": "11507a0e2f5e69d5dfa40a62a1bd7b6ee57e6bcd85c67c9b8431b36fff21c437"})
    assert result["impact"]["conservative_fallback_required"] is False
    plan = cg.incremental_verification_plan(store, "p")
    assert plan["full_verification_campaign_required"] is False
    assert plan["recommended_tests"] == []
    # A source unknown file still forces conservative fallback.
    # Root requirements.txt is a dependency/config file, not documentation.
    result_req = cg.record_snapshot(store, "p", files={"src/a.py": "33112ee14ee469c3eb52fe90322ec81dd404a0093d565a6d71ce77cbc8124e3b", "README.md": "e788103ee15318fcd2af9b73b4ebbb33a903b020de7b307d71f5fed0f433e548", "requirements.txt": "172ea11a41b90c53d84172cef655268fbee0bd156e5673d51e51c8080b711cc8"})
    assert result_req["impact"]["conservative_fallback_required"] is True
    result2 = cg.record_snapshot(store, "p", files={"src/a.py": "33112ee14ee469c3eb52fe90322ec81dd404a0093d565a6d71ce77cbc8124e3b", "README.md": "e788103ee15318fcd2af9b73b4ebbb33a903b020de7b307d71f5fed0f433e548", "requirements.txt": "172ea11a41b90c53d84172cef655268fbee0bd156e5673d51e51c8080b711cc8", "src/new.py": "1b16b1df538ba12dc3f97edbb85caa7050d46c148134290feba80f8236c83db9"})
    assert result2["impact"]["conservative_fallback_required"] is True


def test_aiwg_dry_run_disconnect_removes_nothing_and_unrelated_mention_is_not_configured(tmp_path, monkeypatch):
    from fracktal import integrations

    monkeypatch.setenv("FRACKTAL_HOME", str(tmp_path / "home"))
    project = tmp_path / "project"
    (project / ".aiwg").mkdir(parents=True)
    (project / ".aiwg" / "aiwg.config").write_text("owner=aiwg", encoding="utf-8")
    manifest = project / ".aiwg" / "fracktal" / "integration.json"
    manifest.parent.mkdir(parents=True)
    manifest.write_text(json.dumps({"enabled": True, "fracktal_integration": "aiwg"}), encoding="utf-8")
    dry = integrations.disconnect_client("aiwg", project_dir=project, dry_run=True)
    assert dry["dry_run"] is True and dry["planned_removal"]
    assert manifest.is_file()
    real = integrations.disconnect_client("aiwg", project_dir=project, dry_run=False)
    assert real["ok"] is True and not manifest.exists()
    assert (project / ".aiwg" / "aiwg.config").read_text(encoding="utf-8") == "owner=aiwg"

    # A random mention of fracktal in AGENTS.md does not count as configured for Codex.
    (project / "AGENTS.md").write_text("Do not confuse fracktal notes with config.", encoding="utf-8")
    status = integrations.integrations_status(project_dir=project, project_id="p")
    assert status["clients"]["codex"]["configured"] is False


def test_cli_integrate_and_lifecycle_commands_work(tmp_path, monkeypatch):
    home = tmp_path / "home"
    home.mkdir()
    project = tmp_path / "project"
    (project / ".codex").mkdir(parents=True)
    db = tmp_path / "cli.db"
    env = {**__import__("os").environ, "FRACKTAL_HOME": str(home)}
    base = [sys.executable, "-m", "fracktal.cli"]
    r = subprocess.run(base + ["integrate", "discover", "--project-dir", str(project), "--project-id", "p"], cwd=ROOT, capture_output=True, text=True, env=env)
    assert r.returncode == 0, r.stderr + r.stdout
    assert "clients" in json.loads(r.stdout)
    r = subprocess.run(base + ["integrate", "codex", "--project-dir", str(project), "--project-id", "p", "--db", str(db)], cwd=ROOT, capture_output=True, text=True, env=env)
    assert r.returncode == 0, r.stderr
    assert json.loads(r.stdout)["requires_confirmation"] is True
    assert not (project / ".codex" / "config.toml").exists()
    r = subprocess.run(base + ["integrate", "codex", "--project-dir", str(project), "--project-id", "p", "--db", str(db), "--yes"], cwd=ROOT, capture_output=True, text=True, env=env)
    assert r.returncode == 0, r.stderr + r.stdout
    assert (project / ".codex" / "config.toml").is_file()
    r = subprocess.run(base + ["integrate", "status", "--project-dir", str(project), "--project-id", "p", "--db", str(db)], cwd=ROOT, capture_output=True, text=True, env=env)
    assert r.returncode == 0, r.stderr
    assert json.loads(r.stdout)["clients"]["codex"]["configured"] is True
    r = subprocess.run(base + ["lifecycle", "begin-task", "--project-id", "p", "--task", "Verify installer", "--db", str(db)], cwd=ROOT, capture_output=True, text=True, env=env)
    assert r.returncode == 0, r.stderr + r.stdout
    assert json.loads(r.stdout)["operation"] == "begin_task"


def test_desktop_integration_center_data_assets_and_routes(tmp_path, monkeypatch):
    from fracktal.desktop import DesktopApp, STATIC_FILES

    assert "views-integrations.js" in STATIC_FILES
    index = (ROOT / "fracktal" / "desktop_assets" / "index.html").read_text(encoding="utf-8")
    assert 'data-view="integrations"' in index and "views-integrations.js" in index
    monkeypatch.setenv("FRACKTAL_HOME", str(tmp_path / "home"))
    project = tmp_path / "project"
    (project / ".codex").mkdir(parents=True)
    db = tmp_path / "desktop.db"
    from fracktal.store import FracktalStore
    FracktalStore(db_path=db, enable_embeddings=False)
    app = DesktopApp(db_path=db, port=0, project_id="p").start_background()
    try:
        view = app.integrations_view("p", str(project))
        assert view["discovery_is_read_only"] is True
        assert view["project_dir"] == str(project.resolve())
        assert "clients" in view and "identity" in view
        assert view["clients"]["codex"]["tool_invocation_verified"] is False
        preview = app.integrations_action("connect", {"client": "codex", "project_id": "p", "project_dir": str(project), "confirm": False})
        assert preview["requires_confirmation"] is True
        result = app.integrations_action("connect", {"client": "codex", "project_id": "p", "project_dir": str(project), "confirm": True})
        assert result["ok"] is True
        assert (project / ".codex" / "config.toml").is_file()
        converged = app.convergence("p")
        assert "identity" in converged and "activity_timeline" in converged
    finally:
        app.shutdown()
