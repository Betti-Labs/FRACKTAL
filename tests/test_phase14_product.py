"""Phase 14 product tests: onboarding wizard, frozen-exe routing, brand identity."""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from fracktal import onboarding
from fracktal.wizard import STEP_NAMES, run_wizard


def _stub_connection(db_path: str):
    return {"connected": True, "tool_count": 35, "db_path": db_path}


def test_wizard_runs_all_seven_steps_non_interactively(tmp_path, monkeypatch):
    home = tmp_path / "home"
    monkeypatch.setenv("FRACKTAL_HOME", str(home))
    monkeypatch.delenv("FRACKTAL_DB", raising=False)
    project = tmp_path / "demo-project"
    project.mkdir()
    (project / "README.md").write_text(
        "# Demo\n\n## Architecture\n\nWe use SQLite WAL for local persistent memory.\n",
        encoding="utf-8",
    )
    result = run_wizard(
        str(project),
        project_id="demo",
        agents=["freebuff"],
        db_path=str(home / "memory.db"),
        interactive=False,
        assume_yes=True,
        connection_test=_stub_connection,
    )
    assert result["ok"] is True
    assert result["product"] == "Fracktal" and result["publisher"] == "Larity Labs"
    assert [s["step"] for s in result["steps"]] == list(STEP_NAMES)
    assert all(s["ok"] for s in result["steps"])
    assert (project / ".agents" / "mcp.json").exists()
    instructions = (project / "AGENTS.md").read_text(encoding="utf-8")
    assert "session_start" in instructions and "session_end" in instructions
    # Import is skipped unless requested.
    imported = next(s for s in result["steps"] if s["step"] == "import_knowledge")
    assert imported["detail"].get("skipped") is True
    begin = next(s for s in result["steps"] if s["step"] == "begin_work")
    assert any("Freebuff" in step for step in begin["detail"]["next_steps"])


def test_wizard_import_docs_dry_run_then_import(tmp_path, monkeypatch):
    """Import runs a dry run first and reports planned/applied section counts."""
    home = tmp_path / "home"
    monkeypatch.setenv("FRACKTAL_HOME", str(home))
    project = tmp_path / "docs-project"
    project.mkdir()
    (project / "README.md").write_text(
        "# Project\n\n## Decision\n\nUse SQLite WAL as the only store.\n\n## Failure\n\nRedis failed on Windows.\n",
        encoding="utf-8",
    )
    result = run_wizard(
        str(project),
        project_id="docsproj",
        agents=["generic"],
        db_path=str(home / "memory.db"),
        import_docs=True,
        interactive=False,
        assume_yes=True,
        verify_connection=False,
    )
    imported = next(s for s in result["steps"] if s["step"] == "import_knowledge")
    assert imported["detail"]["dry_run"]["planned"] >= 2
    applied = imported["detail"]["applied"]
    assert applied["imported"] >= 2
    assert result["ok"] is True


def test_frozen_exe_uses_serve_mcp_and_hook_routing(monkeypatch):
    monkeypatch.setattr(sys, "frozen", True, raising=False)
    entry = onboarding.mcp_server_entry(Path("C:/Fracktal/fracktal.exe"))
    assert entry["args"] == ["serve-mcp"]
    toml = onboarding._codex_toml_block(Path("C:/Users/me/.fracktal/memory.db"))
    assert 'args = ["serve-mcp"]' in toml
    monkeypatch.delattr(sys, "frozen", raising=False)
    normal = onboarding.mcp_server_entry(Path("/home/me/.fracktal/memory.db"))
    assert normal["args"] == ["-m", "mcp_server.server"]


def test_product_cli_imports_without_pandas_or_numpy():
    """The standalone exe excludes pandas/numpy; the product CLI must still import."""
    code = (
        "import sys; sys.modules['pandas'] = None; sys.modules['numpy'] = None; "
        "sys.argv = ['fracktal', 'version']; "
        "import fracktal.cli as cli; import fracktal.product_cli; "
        "cli.main()"
    )
    proc = subprocess.run(
        [sys.executable, "-c", code], capture_output=True, text=True,
        env={**__import__("os").environ, "PYTHONPATH": str(ROOT)}, timeout=60,
    )
    assert proc.returncode == 0, proc.stderr
    assert proc.stdout.strip() == "0.1.0b3"


def test_cli_onboard_non_interactive(tmp_path, monkeypatch):
    home = tmp_path / "home"
    project = tmp_path / "cli-project"
    project.mkdir()
    env = {
        **__import__("os").environ,
        "FRACKTAL_HOME": str(home),
        "PYTHONPATH": str(ROOT),
    }
    env.pop("FRACKTAL_DB", None)
    proc = subprocess.run(
        [
            sys.executable, "-m", "fracktal.cli", "onboard",
            "--project-dir", str(project), "--project-id", "cliproj",
            "--agent", "freebuff", "--yes", "--no-verify",
            "--db", str(home / "memory.db"),
        ],
        capture_output=True, text=True, env=env, timeout=90,
    )
    assert proc.returncode == 0, proc.stderr
    data = json.loads(proc.stdout)
    assert data["ok"] is True
    assert [s["step"] for s in data["steps"]] == list(STEP_NAMES)
    assert (project / "AGENTS.md").exists()
    assert (project / ".agents" / "mcp.json").exists()
    config = json.loads((project / ".agents" / "mcp.json").read_text(encoding="utf-8"))
    assert config["mcpServers"]["fracktal"]["env"]["FRACKTAL_DB"] == str(home / "memory.db")
