"""Regression tests for live-client provenance and false verified reports.

Claimed agent_id strings, direct CLI records, imported history and generic MCP
probes must never establish native client integration by themselves.
"""
from __future__ import annotations

import asyncio
import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]


def _store(tmp_path, name="provenance.sqlite"):
    from fracktal.store import FracktalStore

    return FracktalStore(db_path=tmp_path / name, enable_embeddings=False)


def _cli(env, *args, expect=0):
    proc = subprocess.run(
        [sys.executable, "-m", "fracktal.cli", *args],
        cwd=ROOT, capture_output=True, text=True, env=env,
    )
    if proc.returncode != expect:
        raise AssertionError(
            f"exit {proc.returncode} (expected {expect}) for {args}\nstdout={proc.stdout}\nstderr={proc.stderr}"
        )
    return proc


def _mcp_calls(db, home, calls, *, client_name="codex-mcp-client", client_version="1.2.3", title=None):
    pytest.importorskip("mcp")
    from mcp import ClientSession, StdioServerParameters
    from mcp.client.stdio import stdio_client
    from mcp.types import Implementation

    env = {
        **os.environ,
        "FRACKTAL_HOME": str(home),
        "FRACKTAL_DB": str(db),
        "PYTHONPATH": str(ROOT) + os.pathsep + os.environ.get("PYTHONPATH", ""),
    }

    async def run():
        params = StdioServerParameters(
            command=sys.executable, args=["-m", "mcp_server.server"], env=env,
            cwd=str(ROOT),
        )
        out = []
        async with stdio_client(params) as (read, write):
            async with ClientSession(
                read, write,
                client_info=Implementation(name=client_name, version=client_version, title=title),
            ) as session:
                await session.initialize()
                for tool, arguments in calls:
                    result = await session.call_tool(tool, arguments)
                    text = getattr(result.content[0], "text", "") if getattr(result, "content", None) else ""
                    try:
                        out.append(json.loads(text))
                    except ValueError:
                        out.append({"raw": text})
        return out

    return asyncio.run(run())


def _doctor(integrations, project, db, store, client="codex", probe=False):
    return integrations.integration_doctor(
        project_dir=project, project_id=project, db_path=db, store=store,
        clients=[client], probe=probe,
    )["clients"][client]


def _checks(report):
    return {c["name"]: c for c in report["checks"]}


def test_exact_cli_only_handoff_never_verifies_codex(tmp_path, monkeypatch):
    home = tmp_path / "home"
    home.mkdir()
    monkeypatch.setenv("FRACKTAL_HOME", str(home))
    project = tmp_path / "project"
    (project / ".codex").mkdir(parents=True)
    db = tmp_path / "scratch.sqlite"
    env = {**os.environ, "FRACKTAL_HOME": str(home)}

    _cli(env, "integrate", "codex", "--project-dir", str(project), "--project-id", "QA-no-client",
         "--db", str(db), "--yes", "--no-hooks", "--no-instructions")
    before = json.loads(_cli(env, "integrate", "doctor", "--project-dir", str(project),
                             "--project-id", "QA-no-client", "--db", str(db), "--clients", "codex",
                             expect=2).stdout)["clients"]["codex"]
    assert before["verified_end_to_end"] is False
    assert _checks(before)["actual_agent_calls_observed"]["ok"] is False
    assert before["provenance"]["stages"]["direct_cli_or_claimed_identity_activity"] is False

    _cli(env, "lifecycle", "create-handoff", "--project-id", "QA-no-client", "--db", str(db),
         "--summary", "Synthetic CLI-only control; no actual Codex process",
         "--next-action", "None", "--agent-id", "codex")
    after = json.loads(_cli(env, "integrate", "doctor", "--project-dir", str(project),
                            "--project-id", "QA-no-client", "--db", str(db), "--clients", "codex",
                            expect=2).stdout)["clients"]["codex"]
    checks = _checks(after)
    assert checks["actual_agent_calls_observed"]["ok"] is False
    assert checks["tool_invocation_verified"]["ok"] is False
    assert after["verified_end_to_end"] is False
    assert after["provenance"]["identity"]["status"] == "unverified"
    assert after["provenance"]["stages"]["direct_cli_or_claimed_identity_activity"] is True
    assert after["provenance"]["stages"]["actual_agent_initiated_mcp_call_succeeded"] is False
    assert after["provenance"]["verified_interactions"] == []
    assert after["provenance"]["claimed_identity_records"]["total_rows"] >= 1
    assert "direct CLI calls" in checks["actual_agent_calls_observed"]["detail"]


def test_generic_probe_claimed_identity_and_unknown_client_do_not_verify(tmp_path, monkeypatch):
    from fracktal import integrations, onboarding

    home = tmp_path / "home"
    home.mkdir()
    monkeypatch.setenv("FRACKTAL_HOME", str(home))
    project = tmp_path / "project"
    project.mkdir()
    db = tmp_path / "probe.sqlite"
    store = _store(tmp_path, "probe.sqlite")
    integrations.integrate_client("codex", project_dir=project, project_id="QA-probe", db_path=db,
                                  store=store, confirm=True)

    probe = onboarding.test_agent_connection(str(db), timeout=20.0)
    assert probe["connected"] is True
    after_probe = integrations.integration_doctor(
        project_dir=project, project_id="QA-probe", db_path=db, store=store,
        clients=["codex"], probe=False,
    )["clients"]["codex"]
    assert _checks(after_probe)["actual_agent_calls_observed"]["ok"] is False
    assert after_probe["verified_end_to_end"] is False
    rows = store.list_client_interactions(limit=20)
    assert any(r["is_generic_probe"] and r["operation"] == "get_memory_stats" for r in rows)

    # A generic MCP client calling restore_session is still a probe/unnamed call.
    generic = _mcp_calls(
        db, home,
        [("restore_session", {"project_id": "QA-probe", "agent_id": "codex"})],
        client_name="mcp",
    )
    assert "current_evidence" in generic[0]
    anonymous = _mcp_calls(
        db, home,
        [("assess_work", {"project_id": "QA-probe", "proposal": "do work", "agent_id": "codex"})],
        client_name="some-unrecognised-client",
    )
    assert anonymous[0]["operation"] == "assess_work"
    after_generic = integrations.integration_doctor(
        project_dir=project, project_id="QA-probe", db_path=db, store=store,
        clients=["codex"], probe=False,
    )["clients"]["codex"]
    assert _checks(after_generic)["actual_agent_calls_observed"]["ok"] is False
    assert after_generic["verified_end_to_end"] is False
    unverified = after_generic["provenance"]["unverified_or_failed_interactions"]
    assert {row["identity_status"] for row in unverified} >= {"generic_probe", "unknown"}
    assert after_generic["provenance"]["verified_interactions"] == []
    # Direct claimed records also do not verify.
    store.store_memory("claimed codex activity", project_id="QA-probe", agent_id="codex")
    store.record_tool_run("project", "shell", "cmd", "out", agent_id="codex")
    assert _checks(integrations.integration_doctor(
        project_dir=project, project_id="QA-probe", db_path=db, store=store,
        clients=["codex"], probe=False,
    )["clients"]["codex"])["actual_agent_calls_observed"]["ok"] is False


def test_imported_history_and_legacy_records_do_not_verify(tmp_path, monkeypatch):
    from fracktal import integrations, transfer

    home = tmp_path / "home"
    home.mkdir()
    monkeypatch.setenv("FRACKTAL_HOME", str(home))
    src = _store(tmp_path, "src.sqlite")
    src.store_memory("Historical codex-looking record", project_id="QA-import", agent_id="codex")
    src.create_checkpoint("QA-import", "Historical checkpoint", summary="History", agent_id="codex")
    with src._write() as conn:
        conn.execute(
            "INSERT INTO audit_log(action, target_id, project_id, agent_id, detail, created_at) "
            "VALUES ('session_start', NULL, 'QA-import', 'codex', '{}', 1.0)"
        )
    payload = transfer.open_envelope(transfer.seal_working_set(src, "QA-import", passphrase=None, machine="src"))
    dst = _store(tmp_path, "dst.sqlite")
    report = transfer.import_working_set(dst, payload, project_id="QA-import", on_conflict="skip")
    assert report["imported"] >= 2
    project = tmp_path / "project"
    project.mkdir()
    db = tmp_path / "dst.sqlite"
    integrations.integrate_client("codex", project_dir=project, project_id="QA-import", db_path=db,
                                  store=dst, confirm=True)
    report = integrations.integration_doctor(
        project_dir=project, project_id="QA-import", db_path=db, store=dst,
        clients=["codex"], probe=False,
    )["clients"]["codex"]
    assert _checks(report)["actual_agent_calls_observed"]["ok"] is False
    assert report["verified_end_to_end"] is False
    assert report["provenance"]["claimed_identity_records"]["total_rows"] >= 1
    assert report["provenance"]["identity"]["status"] == "unverified"
    assert dst.list_client_interactions(limit=10) == []


def test_v8_database_upgrade_creates_provenance_table_without_upgrading_legacy_records(tmp_path, monkeypatch):
    import sqlite3

    from fracktal import integrations

    home = tmp_path / "home"
    home.mkdir()
    monkeypatch.setenv("FRACKTAL_HOME", str(home))
    project = tmp_path / "project"
    project.mkdir()
    db = tmp_path / "v8.sqlite"
    old = _store(tmp_path, "v8.sqlite")
    old.store_memory("legacy codex-looking record", project_id="QA-v8", agent_id="codex")
    old.close()
    with sqlite3.connect(db) as conn:
        conn.execute("DROP TABLE client_interactions")
        conn.execute("UPDATE meta SET value = '8' WHERE key = 'schema_version'")
        conn.commit()
    upgraded = _store(tmp_path, "v8.sqlite")
    with upgraded._read() as conn:
        assert conn.execute(
            "SELECT COUNT(*) FROM sqlite_master WHERE type='table' AND name='client_interactions'"
        ).fetchone()[0] == 1
        assert conn.execute(
            "SELECT COUNT(*) FROM events WHERE project_id='QA-v8' AND agent_id='codex'"
        ).fetchone()[0] == 1
    integrations.integrate_client("codex", project_dir=project, project_id="QA-v8", db_path=db,
                                  store=upgraded, confirm=True)
    report = integrations.integration_doctor(
        project_dir=project, project_id="QA-v8", db_path=db, store=upgraded,
        clients=["codex"], probe=False,
    )["clients"]["codex"]
    assert _checks(report)["actual_agent_calls_observed"]["ok"] is False
    assert report["verified_end_to_end"] is False
    assert upgraded.list_client_interactions(limit=10) == []


def test_wrong_project_scope_does_not_verify(tmp_path, monkeypatch):
    from fracktal import integrations

    home = tmp_path / "home"
    home.mkdir()
    monkeypatch.setenv("FRACKTAL_HOME", str(home))
    project = tmp_path / "project"
    project.mkdir()
    db = tmp_path / "scope.sqlite"
    store = _store(tmp_path, "scope.sqlite")
    integrations.integrate_client("codex", project_dir=project, project_id="QA-alpha", db_path=db,
                                  store=store, confirm=True)
    monkeypatch.setattr(integrations, "_which_any", lambda names, path_env=None: "/opt/fake/codex")
    _mcp_calls(
        db, home,
        [("restore_session", {"project_id": "QA-other", "agent_id": "codex"})],
        client_name="codex-mcp-client",
    )
    alpha = integrations.integration_doctor(
        project_dir=project, project_id="QA-alpha", db_path=db, store=store,
        clients=["codex"], probe=False,
    )["clients"]["codex"]
    assert _checks(alpha)["actual_agent_calls_observed"]["ok"] is False
    assert alpha["verified_end_to_end"] is False
    assert store.list_client_interactions(project_id="QA-alpha", verified_only=True) == []
    other_rows = store.list_client_interactions(project_id="QA-other", verified_only=True)
    assert len(other_rows) == 1 and other_rows[0]["operation"] == "restore_session"

    project2 = tmp_path / "project-other"
    project2.mkdir()
    integrations.integrate_client("codex", project_dir=project2, project_id="QA-other", db_path=db,
                                  store=store, confirm=True)
    other = integrations.integration_doctor(
        project_dir=project2, project_id="QA-other", db_path=db, store=store,
        clients=["codex"], probe=False,
    )["clients"]["codex"]
    assert other["verified_end_to_end"] is True


def test_denied_failed_and_cancelled_calls_do_not_verify(tmp_path, monkeypatch):
    from fracktal import integrations
    from fracktal.config import load_config, save_config

    home = tmp_path / "home"
    home.mkdir()
    monkeypatch.setenv("FRACKTAL_HOME", str(home))
    project = tmp_path / "project"
    project.mkdir()
    db = tmp_path / "denied.sqlite"
    store = _store(tmp_path, "denied.sqlite")
    integrations.integrate_client("codex", project_dir=project, project_id="QA-denied", db_path=db,
                                  store=store, confirm=True)
    cfg = load_config()
    cfg.setdefault("agent_permissions", {})["allowed_projects"] = ["allowed-only"]
    save_config(cfg)
    denied = _mcp_calls(
        db, home,
        [("restore_session", {"project_id": "QA-denied", "agent_id": "codex"})],
        client_name="codex-mcp-client",
    )
    assert denied[0]["permission_denied"] is True
    report = integrations.integration_doctor(
        project_dir=project, project_id="QA-denied", db_path=db, store=store,
        clients=["codex"], probe=False,
    )["clients"]["codex"]
    assert _checks(report)["actual_agent_calls_observed"]["ok"] is False
    denied_rows = store.list_client_interactions(project_id="QA-denied", operation="restore_session")
    assert len(denied_rows) == 1
    assert denied_rows[0]["outcome"] == "denied"
    assert denied_rows[0]["identity_status"] == "declared_client_info_match"
    assert report["provenance"]["unverified_or_failed_interactions"][0]["outcome"] == "denied"

    # A failed tool result is recorded as failed, not verified.
    cfg = load_config()
    cfg["agent_permissions"]["allowed_projects"] = ["*"]
    save_config(cfg)
    failed = _mcp_calls(
        db, home,
        [("record_outcome", {"project_id": "QA-denied", "capability": "x", "result": "passed",
                             "files": {"a.py": "bad digest with space"}, "agent_id": "codex"})],
        client_name="codex-mcp-client",
    )
    assert failed[0]["ok"] is False
    failed_row = store.list_client_interactions(project_id="QA-denied", operation="record_outcome")[0]
    assert failed_row["outcome"] == "failed"

    # An explicit cancelled/failed/cancelled outcome row is never counted.
    store.record_client_interaction(
        project_id="QA-denied", operation="restore_session", transport="stdio",
        outcome="cancelled", client="codex", client_name="codex-mcp-client",
        client_version="1.2.3", identity_status="declared_client_info_match",
    )
    after = integrations.integration_doctor(
        project_dir=project, project_id="QA-denied", db_path=db, store=store,
        clients=["codex"], probe=False,
    )["clients"]["codex"]
    assert _checks(after)["actual_agent_calls_observed"]["ok"] is False
    assert after["verified_end_to_end"] is False
    outcomes = {row["outcome"] for row in after["provenance"]["unverified_or_failed_interactions"]}
    assert {"denied", "failed", "cancelled"} <= outcomes


def test_genuine_client_restore_and_assess_calls_verify_exact_project(tmp_path, monkeypatch):
    pytest.importorskip("mcp")
    from fracktal import integrations

    home = tmp_path / "home"
    home.mkdir()
    monkeypatch.setenv("FRACKTAL_HOME", str(home))
    project = tmp_path / "project"
    project.mkdir()
    db = tmp_path / "live.sqlite"
    store = _store(tmp_path, "live.sqlite")
    integrations.integrate_client("codex", project_dir=project, project_id="QA-live", db_path=db,
                                  store=store, confirm=True)
    results = _mcp_calls(
        db, home,
        [
            ("restore_session", {"project_id": "QA-live", "task": "Continue", "agent_id": "claude"}),
            ("assess_work", {"project_id": "QA-live", "proposal": "Add group 65", "agent_id": "codex"}),
        ],
        client_name="codex-mcp-client", client_version="9.9.9", title="Codex Test Client",
    )
    assert results[0]["operation"] == "restore_session"
    assert results[1]["operation"] == "assess_work"
    monkeypatch.setattr(integrations, "_which_any", lambda names, path_env=None: "/opt/fake/codex")
    report = integrations.integration_doctor(
        project_dir=project, project_id="QA-live", db_path=db, store=store,
        clients=["codex"], probe=False,
    )["clients"]["codex"]
    checks = _checks(report)
    assert checks["actual_agent_calls_observed"]["ok"] is True
    assert checks["tool_invocation_verified"]["ok"] is True
    assert report["verified_end_to_end"] is True
    assert report["provenance"]["identity"]["status"] == "verified"
    assert "self-declared, not authenticated" in report["provenance"]["identity"]["basis"]
    operations = [row["operation"] for row in report["provenance"]["verified_interactions"]]
    assert operations[:2] == ["assess_work", "restore_session"]
    verified = report["provenance"]["verified_interactions"][0]
    assert verified["transport"] == "stdio"
    assert verified["client_name"] == "codex-mcp-client"
    assert verified["client_version"] == "9.9.9"
    assert verified["project_id"] == "QA-live"
    assert "operation=assess_work" in checks["actual_agent_calls_observed"]["detail"]
    # The claimed agent_id="claude" in the first call did not create Claude evidence.
    assert store.list_client_interactions(project_id="QA-live", client="claude", verified_only=True) == []
    claude = integrations.integration_doctor(
        project_dir=project, project_id="QA-live", db_path=db, store=store,
        clients=["claude_code"], probe=False,
    )["clients"]["claude_code"]
    assert _checks(claude)["actual_agent_calls_observed"]["ok"] is False
    assert claude["verified_end_to_end"] is False
