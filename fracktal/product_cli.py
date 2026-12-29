"""Product CLI commands for Phase 13 (setup, connect, sessions, desktop, ...)."""

from __future__ import annotations

import argparse
import json
import os
import shutil
import sqlite3
import sys
import time
from pathlib import Path
from typing import Any, Callable, Dict, Optional

from . import __version__
from .config import (
    backup_dir,
    config_dir,
    config_path,
    load_config,
    prune_backups,
    resolve_db_path,
    validate_config,
)
from .store import FracktalStore


def _dump(data: Any) -> None:
    print(json.dumps(data, indent=2, default=str, ensure_ascii=False))


def _open_store(db: Optional[str]) -> FracktalStore:
    cfg = load_config()
    return FracktalStore(db_path=resolve_db_path(cfg, explicit=db), enable_embeddings=False)


def cmd_setup(args: argparse.Namespace) -> int:
    from .onboarding import setup_project

    agents = []
    for value in args.agent or []:
        agents.extend([a.strip() for a in value.split(",") if a.strip()])
    result = setup_project(
        args.project_dir or os.getcwd(),
        project_id=args.project_id,
        agents=agents,
        db_path=args.db,
        hooks=not args.no_hooks,
        instructions=not args.no_instructions,
    )
    _dump(result)
    return 0


def cmd_connect(args: argparse.Namespace) -> int:
    from .onboarding import AGENTS, configure_agent, test_agent_connection
    from .config import default_project_id, project_for_path, save_config

    cfg = load_config()
    root = Path(args.project_dir or os.getcwd()).expanduser().resolve()
    project_id = args.project_id or project_for_path(root, cfg) or default_project_id(root)
    db_path = resolve_db_path(cfg, explicit=args.db)
    agents = []
    for value in args.agent or []:
        agents.extend([a.strip() for a in value.split(",") if a.strip()])
    if not agents:
        raise SystemExit(f"Pass --agent. Supported: {', '.join(AGENTS)}")
    reports = []
    for agent in agents:
        if args.dry_run:
            reports.append(
                {
                    "agent": agent,
                    "planned": {
                        "mcp_path": AGENTS[agent].get("mcp_path"),
                        "hooks_path": AGENTS[agent].get("hooks_path"),
                        "instructions": AGENTS[agent].get("instructions"),
                    },
                }
            )
            continue
        reports.append(
            configure_agent(
                root, agent, project_id=project_id, db_path=db_path,
                hooks=not args.no_hooks, instructions=not args.no_instructions,
            )
        )
    if not args.dry_run:
        cfg.setdefault("projects", {})[str(root)] = project_id
        save_config(cfg)
    result: Dict[str, Any] = {"project_id": project_id, "db_path": str(db_path), "agents": reports}
    if args.test:
        result["connection_test"] = test_agent_connection(str(db_path))
    _dump(result)
    return 0


def cmd_disconnect(args: argparse.Namespace) -> int:
    from .onboarding import remove_agent_config

    root = Path(args.project_dir or os.getcwd()).expanduser().resolve()
    agents = []
    for value in args.agent or []:
        agents.extend([a.strip() for a in value.split(",") if a.strip()])
    _dump({"removed": [remove_agent_config(root, agent, dry_run=args.dry_run) for agent in agents]})
    return 0


def cmd_onboard(args: argparse.Namespace) -> int:
    from .wizard import run_wizard

    agents = []
    for value in args.agent or []:
        agents.extend([a.strip() for a in value.split(",") if a.strip()])
    result = run_wizard(
        args.project_dir,
        project_id=args.project_id,
        agents=agents,
        db_path=args.db,
        import_docs=bool(args.import_docs),
        patterns=args.patterns,
        max_files=args.max_files,
        assume_yes=bool(args.yes),
        verify_connection=not args.no_verify,
    )
    _dump(result)
    return 0 if result.get("ok", False) else 1


def cmd_onboard_project(args: argparse.Namespace) -> int:
    from .config import default_project_id, project_for_path

    cfg = load_config()
    root = Path(args.path or os.getcwd()).expanduser().resolve()
    project_id = args.project_id or project_for_path(root, cfg) or default_project_id(root)
    store = _open_store(args.db)
    patterns = tuple(p.strip() for p in args.patterns.split(",") if p.strip()) if args.patterns else (
        "*.md", "*.markdown", "*.txt", "*.rst"
    )
    from .importer import import_project_documents

    result = import_project_documents(
        store, project_id, root, patterns=patterns, dry_run=args.dry_run, max_files=args.max_files
    )
    _dump(result)
    return 0


def cmd_hooks(args: argparse.Namespace) -> int:
    from .hooks import main as hooks_main

    return hooks_main(list(args.hook_args))


def cmd_export(args: argparse.Namespace) -> int:
    store = _open_store(args.db)
    payload = store.export_memories(
        project_id=args.project_id, include_private=not args.shared_only, agent_id=args.agent_id
    )
    if args.output:
        out = Path(args.output).expanduser()
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(json.dumps(payload, indent=2, ensure_ascii=False), encoding="utf-8")
        print(json.dumps({"exported": payload["count"], "output": str(out), "project_id": args.project_id}))
    else:
        print(json.dumps(payload, indent=2, ensure_ascii=False))
    return 0


def cmd_import(args: argparse.Namespace) -> int:
    store = _open_store(args.db)
    try:
        if args.input == "-":
            payload = json.load(sys.stdin)
        else:
            payload = json.loads(Path(args.input).expanduser().read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        print(json.dumps({"error": f"Cannot read export file: {exc}"}), file=sys.stderr)
        return 1
    try:
        result = store.import_memories(payload, project_id=args.project_id, dedupe=not args.no_dedupe)
    except Exception as exc:
        print(json.dumps({"error": str(exc)}), file=sys.stderr)
        return 1
    _dump(result)
    return 0


def cmd_health(args: argparse.Namespace) -> int:
    store = _open_store(args.db)
    _dump(store.memory_health(project_id=args.project_id))
    return 0


def cmd_retain(args: argparse.Namespace) -> int:
    store = _open_store(args.db)
    _dump(store.apply_retention(project_id=args.project_id, dry_run=args.dry_run))
    return 0


def cmd_backup(args: argparse.Namespace) -> int:
    cfg = load_config()
    db_path = resolve_db_path(cfg, explicit=args.db)
    if not db_path.exists():
        print(json.dumps({"error": f"Database not found: {db_path}"}), file=sys.stderr)
        return 1
    store = FracktalStore(db_path=db_path, enable_embeddings=False)
    if args.output:
        target = Path(args.output).expanduser()
    else:
        directory = backup_dir(cfg)
        directory.mkdir(parents=True, exist_ok=True)
        stamp = time.strftime("%Y%m%d-%H%M%S", time.gmtime())
        target = directory / f"manual-{stamp}.sqlite"
    store.backup(target)
    keep = int((cfg.get("storage") or {}).get("backup_keep", 7))
    removed = prune_backups(target.parent, keep=max(1, keep)) if not args.output else []
    _dump({
        "backup": str(target),
        "bytes": target.stat().st_size,
        "db_path": str(db_path),
        "pruned": [str(p) for p in removed],
    })
    return 0


def cmd_restore(args: argparse.Namespace) -> int:
    cfg = load_config()
    db_path = resolve_db_path(cfg, explicit=args.db)
    source = Path(args.backup).expanduser()
    if not source.exists():
        print(json.dumps({"error": f"Backup not found: {source}"}), file=sys.stderr)
        return 1
    # Validate the backup before replacing anything.
    try:
        with sqlite3.connect(f"file:{source}?mode=ro", uri=True) as conn:
            check = conn.execute("PRAGMA integrity_check").fetchone()[0]
            events = conn.execute("SELECT COUNT(*) FROM events").fetchone()[0]
    except sqlite3.Error as exc:
        print(json.dumps({"error": f"Backup is not a valid Fracktal database: {exc}"}), file=sys.stderr)
        return 1
    if check != "ok":
        print(json.dumps({"error": f"Backup failed integrity check: {check}"}), file=sys.stderr)
        return 1
    if db_path.exists() and not args.force:
        print(
            json.dumps({"error": f"{db_path} exists. Pass --force to replace it (a safety copy is made first)."}),
            file=sys.stderr,
        )
        return 1
    safety = None
    if db_path.exists():
        safety = db_path.with_name(db_path.name + f".pre-restore-{int(time.time())}")
        shutil.copy2(db_path, safety)
    db_path.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(source, db_path)
    for suffix in ("-wal", "-shm"):
        side = Path(str(db_path) + suffix)
        if side.exists():
            side.unlink()
    _dump({"restored": str(db_path), "from": str(source), "events": events, "safety_copy": str(safety) if safety else None})
    return 0


def cmd_upgrade(args: argparse.Namespace) -> int:
    from .onboarding import upgrade_check

    _dump(upgrade_check(args.db))
    return 0


def cmd_desktop(args: argparse.Namespace) -> int:
    from .desktop import run_desktop

    return run_desktop(
        db_path=args.db,
        host=args.host,
        port=args.port,
        project_id=args.project_id,
        open_browser=not args.no_browser,
        allow_public=False,
    )


def cmd_test_connection(args: argparse.Namespace) -> int:
    from .onboarding import test_agent_connection

    cfg = load_config()
    result = test_agent_connection(str(resolve_db_path(cfg, explicit=args.db)))
    _dump(result)
    return 0 if result.get("connected") else 1


def cmd_jobs(args: argparse.Namespace) -> int:
    store = _open_store(args.db)
    if args.action == "list":
        _dump(store.list_jobs())
    elif args.action == "start":
        if not args.project_id:
            raise SystemExit("Pass --project-id")
        level = int((load_config().get("compression") or {}).get("level", 3))
        _dump(store.start_compaction(args.project_id, level=args.level or level))
    elif args.action == "status":
        if not args.job_id:
            raise SystemExit("Pass --job-id")
        _dump(store.get_job(args.job_id) or {"error": "job not found"})
    elif args.action == "cancel":
        if not args.job_id:
            raise SystemExit("Pass --job-id")
        _dump(store.cancel_job(args.job_id))
    elif args.action == "recover":
        _dump(store.recover_jobs())
    return 0


def cmd_doctor(args: argparse.Namespace) -> int:
    from .onboarding import run_diagnostics

    result = run_diagnostics(args.db)
    if args.repair:
        store = _open_store(args.db)
        result["repair"] = store.verify_integrity(repair=True)
    _dump(result)
    return 0 if result.get("ok", True) else 1


def cmd_version(args: argparse.Namespace) -> int:
    print(__version__)
    return 0


def _transfer_passphrase(args: argparse.Namespace) -> Optional[str]:
    if getattr(args, "passphrase_file", None):
        return Path(args.passphrase_file).expanduser().read_text(encoding="utf-8").rstrip("\r\n")
    if getattr(args, "passphrase", None) is not None:
        return args.passphrase
    env_value = os.getenv("FRACKTAL_TRANSFER_PASSPHRASE")
    return env_value if env_value else None


def cmd_transfer(args: argparse.Namespace) -> int:
    """User-controlled project transfer: export, inspect, import a working set."""
    from .transfer import TransferError, export_to_file, import_from_file, inspect_transfer

    passphrase = _transfer_passphrase(args)
    try:
        if args.action == "export":
            if not args.project_id:
                raise SystemExit("Pass --project-id")
            if not args.output:
                raise SystemExit("Pass --output")
            store = _open_store(args.db)
            result = export_to_file(
                store, args.project_id, args.output, passphrase=passphrase, machine=args.machine,
            )
            _dump(result)
            return 0
        if args.action == "inspect":
            if not args.input:
                raise SystemExit("Pass --input")
            _dump(inspect_transfer(args.input, passphrase=passphrase))
            return 0
        if args.action == "import":
            if not args.input:
                raise SystemExit("Pass --input")
            store = _open_store(args.db)
            result = import_from_file(
                store, args.input, passphrase=passphrase,
                project_id=args.project_id, on_conflict=args.on_conflict,
            )
            _dump(result)
            return 0 if not result.get("rejected_count") else 1
    except TransferError as exc:
        print(json.dumps({"error": str(exc)}), file=sys.stderr)
        return 2
    return 0


def cmd_serve_mcp(args: argparse.Namespace) -> int:
    """Run the MCP server over stdio (used by standalone executables)."""
    from mcp_server.server import main as server_main

    server_main()
    return 0


def register(subparsers: Any) -> Dict[str, Callable[[argparse.Namespace], int]]:
    """Register product commands; returns handlers keyed by command name."""
    handlers: Dict[str, Callable[[argparse.Namespace], int]] = {}

    p = subparsers.add_parser("setup", help="One-step project setup: storage, config and optional agents")
    p.add_argument("--project-dir", help="Project directory (default: current directory)")
    p.add_argument("--project-id")
    p.add_argument("--agent", action="append", help="Agent(s) to configure: claude_code, codex, cursor, freebuff, generic")
    p.add_argument("--db")
    p.add_argument("--no-hooks", action="store_true")
    p.add_argument("--no-instructions", action="store_true")
    handlers["setup"] = cmd_setup

    p = subparsers.add_parser("connect", help="Connect an agent to Fracktal (backup + merge its config)")
    p.add_argument("--agent", action="append", required=True)
    p.add_argument("--project-dir")
    p.add_argument("--project-id")
    p.add_argument("--db")
    p.add_argument("--dry-run", action="store_true")
    p.add_argument("--no-hooks", action="store_true")
    p.add_argument("--no-instructions", action="store_true")
    p.add_argument("--test", action="store_true", help="Run a real MCP stdio handshake after writing config")
    handlers["connect"] = cmd_connect

    p = subparsers.add_parser("disconnect", help="Remove Fracktal entries from an agent's config")
    p.add_argument("--agent", action="append", required=True)
    p.add_argument("--project-dir")
    p.add_argument("--dry-run", action="store_true")
    handlers["disconnect"] = cmd_disconnect

    p = subparsers.add_parser("onboard", help="Interactive onboarding wizard: project, agent, import, connect, verify")
    p.add_argument("--project-dir", help="Project directory (default: current directory)")
    p.add_argument("--project-id")
    p.add_argument("--agent", action="append", help="Agent(s): claude_code, codex, cursor, freebuff, generic")
    p.add_argument("--import-docs", action="store_true", help="Import project docs into memory (dry run first)")
    p.add_argument("--patterns", help="Comma-separated file globs for --import-docs")
    p.add_argument("--max-files", type=int, default=200)
    p.add_argument("--yes", action="store_true", help="Non-interactive; use defaults for prompts")
    p.add_argument("--no-verify", action="store_true", help="Skip the MCP connection handshake")
    p.add_argument("--db")
    handlers["onboard"] = cmd_onboard

    p = subparsers.add_parser("onboard-project", help="Safely import existing project docs into memory")
    p.add_argument("--project-id")
    p.add_argument("--path", help="Project directory (default: current directory)")
    p.add_argument("--patterns", help="Comma-separated file globs (default: *.md,*.markdown,*.txt,*.rst)")
    p.add_argument("--max-files", type=int, default=200)
    p.add_argument("--dry-run", action="store_true")
    p.add_argument("--db")
    handlers["onboard-project"] = cmd_onboard_project

    p = subparsers.add_parser("hooks", help="Agent lifecycle hook bridge (session-start / session-end)")
    p.add_argument("hook_args", nargs=argparse.REMAINDER)
    handlers["hooks"] = cmd_hooks

    p = subparsers.add_parser("export", help="Export project memories as JSON")
    p.add_argument("--project-id")
    p.add_argument("--output", "-o", help="Output file (default: stdout)")
    p.add_argument("--agent-id")
    p.add_argument("--shared-only", action="store_true")
    p.add_argument("--db")
    handlers["export"] = cmd_export

    p = subparsers.add_parser("import", help="Import memories from a Fracktal export (JSON)")
    p.add_argument("--input", "-i", required=True, help="Export file, or - for stdin")
    p.add_argument("--project-id", help="Override target project")
    p.add_argument("--no-dedupe", action="store_true")
    p.add_argument("--db")
    handlers["import"] = cmd_import

    p = subparsers.add_parser("health", help="Memory health, duplicates, contradictions, stale items")
    p.add_argument("--project-id")
    p.add_argument("--db")
    handlers["health"] = cmd_health

    p = subparsers.add_parser("retain", help="Apply retention policy (archive only, never delete)")
    p.add_argument("--project-id")
    p.add_argument("--dry-run", action="store_true")
    p.add_argument("--db")
    handlers["retain"] = cmd_retain

    p = subparsers.add_parser("backup", help="Create a consistent SQLite backup")
    p.add_argument("--output", "-o")
    p.add_argument("--db")
    handlers["backup"] = cmd_backup

    p = subparsers.add_parser("restore", help="Restore a backup (makes a safety copy first)")
    p.add_argument("--backup", required=True)
    p.add_argument("--force", action="store_true")
    p.add_argument("--db")
    handlers["restore"] = cmd_restore

    p = subparsers.add_parser("upgrade", help="Back up and migrate the database schema")
    p.add_argument("--db")
    handlers["upgrade"] = cmd_upgrade

    p = subparsers.add_parser("desktop", help="Start the local Fracktal Desktop web app")
    p.add_argument("--host", default="127.0.0.1")
    p.add_argument("--port", type=int, default=None)
    p.add_argument("--project-id")
    p.add_argument("--db")
    p.add_argument("--no-browser", action="store_true")
    handlers["desktop"] = cmd_desktop

    p = subparsers.add_parser("test-connection", help="Test the MCP server with a real stdio handshake")
    p.add_argument("--db")
    handlers["test-connection"] = cmd_test_connection

    p = subparsers.add_parser("jobs", help="Background maintenance jobs")
    p.add_argument("action", choices=["list", "start", "status", "cancel", "recover"])
    p.add_argument("--project-id")
    p.add_argument("--job-id")
    p.add_argument("--level", type=int)
    p.add_argument("--db")
    handlers["jobs"] = cmd_jobs

    p = subparsers.add_parser("diagnostics", help="Full installation diagnostics")
    p.add_argument("--db")
    p.add_argument("--repair", action="store_true")
    handlers["diagnostics"] = cmd_doctor

    p = subparsers.add_parser("version", help="Print the Fracktal version")
    handlers["version"] = cmd_version

    p = subparsers.add_parser("serve-mcp", help="Run the Fracktal MCP server over stdio")
    handlers["serve-mcp"] = cmd_serve_mcp

    p = subparsers.add_parser("transfer", help="User-controlled cross-machine project transfer (working set export/import)")
    p.add_argument("action", choices=["export", "inspect", "import"])
    p.add_argument("--project-id")
    p.add_argument("--output", "-o", help="Output transfer archive path (export)")
    p.add_argument("--input", "-i", help="Input transfer archive path (inspect/import)")
    p.add_argument("--passphrase", help="Optional passphrase for authentication and encryption (prefer --passphrase-file or env)")
    p.add_argument("--passphrase-file", help="Read the passphrase from a file")
    p.add_argument("--machine", help="Label the source machine in the transfer bundle")
    p.add_argument("--on-conflict", choices=["skip", "keep-both", "fail"], default="skip")
    p.add_argument("--db")
    handlers["transfer"] = cmd_transfer

    return handlers
