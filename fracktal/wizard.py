"""Interactive onboarding wizard for daily-driver use.

Seven steps:

1. Check the installation.
2. Select an existing project.
3. Select the AI agent.
4. Import relevant project knowledge (dry run first; never automatic).
5. Connect the agent (backed-up config merge).
6. Verify the connection with a real MCP stdio handshake.
7. Begin working.

Run non-interactively with ``--yes`` for scripts and CI. Existing repositories
are never modified for import unless the user asks for it (``--import-docs``).
"""

from __future__ import annotations

import sys
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Sequence

from .config import load_config, resolve_db_path
from .onboarding import (
    AGENTS,
    configure_agent,
    run_diagnostics,
    setup_project,
    test_agent_connection,
)
from .store import FracktalStore

STEP_NAMES = (
    "check_install",
    "select_project",
    "select_agent",
    "import_knowledge",
    "connect_agent",
    "verify_connection",
    "begin_work",
)


def _ask(prompt: str, default: str = "") -> str:
    if not sys.stdin.isatty():
        return default
    try:
        answer = input(f"{prompt} [{default}]: " if default else f"{prompt}: ")
    except EOFError:
        return default
    return answer.strip() or default


def _ask_yes(prompt: str, default: bool = False) -> bool:
    if not sys.stdin.isatty():
        return default
    suffix = "Y/n" if default else "y/N"
    answer = _ask(f"{prompt} ({suffix})", "y" if default else "n").lower()
    return answer in {"y", "yes"}


def run_wizard(
    project_dir: Optional[str] = None,
    *,
    project_id: Optional[str] = None,
    agents: Sequence[str] = (),
    db_path: Optional[str] = None,
    import_docs: bool = False,
    patterns: Optional[str] = None,
    max_files: int = 200,
    interactive: Optional[bool] = None,
    assume_yes: bool = False,
    verify_connection: bool = True,
    connection_test: Optional[Callable[[str], Dict[str, Any]]] = None,
    config: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """Run the seven-step onboarding flow and return a step-by-step report."""
    if interactive is None:
        interactive = sys.stdin.isatty() and not assume_yes
    steps: List[Dict[str, Any]] = []

    def record(step: str, ok: bool, detail: Any) -> None:
        steps.append({"step": step, "ok": bool(ok), "detail": detail})

    # 1. Installation check -------------------------------------------------
    cfg = config if config is not None else load_config()
    resolved_db = resolve_db_path(cfg, explicit=db_path)
    probe_dir = Path(project_dir or Path.cwd()).expanduser()
    if not probe_dir.exists():
        probe_dir = Path.cwd()
    diagnostics = run_diagnostics(str(resolved_db))
    install_checks = [
        {"check": c["check"], "ok": c["ok"]}
        for c in diagnostics.get("checks", [])
        if c["check"] in {"python", "mcp_sdk", "server_import", "config"}
    ]
    install_info = {
        "db_path": str(resolved_db),
        "config_path": diagnostics.get("config_path"),
        # A missing database is expected before onboarding; the runtime checks decide.
        "ok": bool(install_checks) and all(c["ok"] for c in install_checks),
        "checks": install_checks,
    }
    record("check_install", install_info["ok"], install_info)

    # 2. Select project -----------------------------------------------------
    default_dir = str(probe_dir.resolve())
    if interactive and not project_dir:
        chosen = _ask("Project directory to onboard", default_dir)
    else:
        chosen = project_dir or default_dir
    root = Path(chosen).expanduser().resolve()
    if not root.exists() or not root.is_dir():
        raise ValueError(f"Project directory does not exist: {root}")
    default_id = project_id or root.name
    if interactive and project_id is None and not assume_yes:
        default_id = _ask("Project id", default_id).strip() or default_id
    record("select_project", True, {"project_dir": str(root), "project_id": default_id})

    # 3. Select agent -------------------------------------------------------
    valid = [a for a in agents if a]
    if not valid and interactive:
        answer = _ask(
            "Agent to connect (" + ", ".join(AGENTS) + "); comma-separated for several",
            "freebuff",
        )
        valid = [a.strip() for a in answer.split(",") if a.strip()]
    if not valid:
        valid = ["freebuff"]
    unknown = [a for a in valid if a not in AGENTS]
    if unknown:
        raise ValueError(f"Unknown agent: {', '.join(unknown)}. Supported: {', '.join(AGENTS)}")
    record("select_agent", True, {"agents": valid})

    # 4. Import relevant project knowledge (optional, dry run first) --------
    store_result: Dict[str, Any] = {}
    if interactive and not assume_yes and not import_docs:
        import_docs = _ask_yes("Import Markdown/text project documents into Fracktal memory?", False)
    import_report: Optional[Dict[str, Any]] = None
    if import_docs:
        store = FracktalStore(db_path=resolved_db, enable_embeddings=False)
        from .importer import import_project_documents

        chosen_patterns = tuple(p.strip() for p in (patterns or "").split(",") if p.strip()) or (
            "*.md", "*.markdown", "*.txt", "*.rst"
        )
        dry = import_project_documents(
            store, default_id, root, patterns=chosen_patterns, dry_run=True, max_files=max_files
        )
        if interactive and not assume_yes:
            proceed = _ask_yes(
                f"Import {dry.get('planned', 0)} section(s) from {dry.get('files_scanned', 0)} file(s)?",
                True,
            )
        else:
            proceed = True
        if proceed:
            real = import_project_documents(
                store, default_id, root, patterns=chosen_patterns, dry_run=False, max_files=max_files
            )
            import_report = {"dry_run": dry, "applied": real}
        else:
            import_report = {"dry_run": dry, "applied": None, "skipped": True}
    record(
        "import_knowledge",
        True,
        import_report or {"skipped": True, "reason": "not requested; run `fracktal onboard-project` to import docs later"},
    )

    # 5. Connect agent(s) ---------------------------------------------------
    setup = setup_project(
        root,
        project_id=default_id,
        agents=valid,
        db_path=str(resolved_db),
        hooks=True,
        instructions=True,
    )
    record(
        "connect_agent",
        True,
        {
            "agents": [
                {
                    "agent": a.get("agent"),
                    "label": a.get("label"),
                    "files": a.get("files", []),
                    "backups": a.get("backups", []),
                    "hooks": a.get("hooks"),
                    "auto_session_start": a.get("auto_session_start"),
                    "auto_session_end": a.get("auto_session_end"),
                    "limitation": a.get("limitation", ""),
                }
                for a in setup.get("agents", [])
            ]
        },
    )

    # 6. Verify connection --------------------------------------------------
    if verify_connection:
        tester = connection_test or (lambda db: test_agent_connection(db, timeout=40.0))
        connection = tester(str(resolved_db))
        verified = bool(connection.get("connected"))
        record("verify_connection", verified, connection)
    else:
        verified = False
        record("verify_connection", True, {"skipped": True, "note": "connection verification was not requested"})

    # 7. Begin work ---------------------------------------------------------
    next_steps = list(setup.get("next_steps", []))
    if valid == ["freebuff"] or "freebuff" in valid:
        next_steps.insert(
            0,
            "Freebuff: in the first message of the project, ask the agent to call "
            f"session_start(project_id=\"{default_id}\", agent_id=\"freebuff\"). "
            "Freebuff has no session-start/end hook; AGENTS.md tells the agent to use the tools.",
        )
    record("begin_work", True, {"next_steps": next_steps})

    return {
        "product": "Fracktal",
        "publisher": "Larity Labs",
        "ok": all(s["ok"] for s in steps),
        "project_id": default_id,
        "project_dir": str(root),
        "db_path": str(resolved_db),
        "steps": steps,
        "setup": setup,
    }
