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


def configure_utf8_stdio() -> None:
    """Make standard streams use UTF-8 so redirected Windows stdout never fails on Unicode."""
    for name in ("stdout", "stderr"):
        stream = getattr(sys, name, None)
        if stream is None or not hasattr(stream, "reconfigure"):
            continue
        try:
            stream.reconfigure(encoding="utf-8", errors="backslashreplace")
        except (AttributeError, OSError, ValueError):
            pass


def _write_utf8(text: str, stream: Any = None) -> None:
    """Write UTF-8 bytes directly so output does not depend on the console code page."""
    target = sys.stdout if stream is None else stream
    if target is None:
        return
    data = text.encode("utf-8", errors="backslashreplace")
    buffer = getattr(target, "buffer", None)
    if buffer is not None:
        try:
            target.flush()
        except Exception:
            pass
        buffer.write(data)
        buffer.flush()
        return
    target.write(data.decode("utf-8"))


def _dump(data: Any) -> None:
    _write_utf8(json.dumps(data, indent=2, default=str, ensure_ascii=False) + "\n")


def _dump_error(data: Any) -> None:
    _write_utf8(json.dumps(data, default=str, ensure_ascii=False) + "\n", sys.stderr)


def _open_store(db: Optional[str]) -> FracktalStore:
    cfg = load_config()
    return FracktalStore(db_path=resolve_db_path(cfg, explicit=db), enable_embeddings=False)


def _resolve_store_path(db: Optional[str]) -> Path:
    cfg = load_config()
    return resolve_db_path(cfg, explicit=db)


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
        _dump({"exported": payload["count"], "output": str(out), "project_id": args.project_id})
    else:
        _dump(payload)
    return 0


def cmd_import(args: argparse.Namespace) -> int:
    store = _open_store(args.db)
    try:
        if args.input == "-":
            payload = json.load(sys.stdin)
        else:
            payload = json.loads(Path(args.input).expanduser().read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        _dump_error({"error": f"Cannot read export file: {exc}"})
        return 1
    try:
        result = store.import_memories(payload, project_id=args.project_id, dedupe=not args.no_dedupe)
    except Exception as exc:
        _dump_error({"error": str(exc)})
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
        _dump_error({"error": f"Database not found: {db_path}"})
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
        _dump_error({"error": f"Backup not found: {source}"})
        return 1
    # Validate the backup before replacing anything.
    try:
        with sqlite3.connect(f"file:{source}?mode=ro", uri=True) as conn:
            check = conn.execute("PRAGMA integrity_check").fetchone()[0]
            events = conn.execute("SELECT COUNT(*) FROM events").fetchone()[0]
    except sqlite3.Error as exc:
        _dump_error({"error": f"Backup is not a valid Fracktal database: {exc}"})
        return 1
    if check != "ok":
        _dump_error({"error": f"Backup failed integrity check: {check}"})
        return 1
    if db_path.exists() and not args.force:
        _dump_error({"error": f"{db_path} exists. Pass --force to replace it (a safety copy is made first)."})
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
        _dump_error({"error": str(exc)})
        return 2
    return 0


def cmd_serve_mcp(args: argparse.Namespace) -> int:
    """Run the MCP server over stdio (used by standalone executables)."""
    from mcp_server.server import main as server_main

    server_main()
    return 0


def _parse_map(value: Optional[str]) -> Dict[str, Any]:
    if not value:
        return {}
    text = value.strip()
    if text.startswith("{"):
        data = json.loads(text)
        if not isinstance(data, dict):
            raise ValueError("Expected a JSON object")
        return data
    result: Dict[str, Any] = {}
    for part in text.split(","):
        if not part.strip():
            continue
        if "=" not in part:
            raise ValueError(f"Expected key=value in: {part}")
        key, val = part.split("=", 1)
        result[key.strip()] = val.strip()
    return result


def cmd_integrate(args: argparse.Namespace) -> int:
    from . import aiwg, integrations
    from .config import default_project_id, project_for_path

    cfg = load_config()
    root = Path(args.project_dir or os.getcwd()).expanduser().resolve()
    project_id = args.project_id or project_for_path(root, cfg) or default_project_id(root)
    target = getattr(args, "target", "aiwg") or "aiwg"
    if target == "claude":
        target = "claude_code"
    if target == "discover":
        _dump(integrations.discover_clients(project_dir=root, project_id=project_id))
        return 0
    if target in {"approve", "approval"}:
        clients = [c.strip() for c in (getattr(args, "clients", None) or "").split(",") if c.strip()]
        reports = [
            integrations.approve_client(
                c, project_dir=root, dry_run=bool(args.dry_run), confirm=bool(getattr(args, "yes", False)),
            )
            for c in clients
        ]
        _dump({"ok": all(r.get("ok") for r in reports), "reports": reports})
        return 0 if all(r.get("ok") for r in reports) else 2
    if target == "status":
        store = None if args.status else _open_store(args.db)
        _dump(integrations.integrations_status(project_dir=root, project_id=project_id, store=store))
        return 0
    if target == "doctor":
        db = _resolve_store_path(args.db)
        store = _open_store(args.db)
        client_list = [c.strip() for c in (getattr(args, "clients", None) or "").split(",") if c.strip()] or None
        result = integrations.integration_doctor(
            project_dir=root, project_id=project_id, db_path=db, store=store,
            clients=client_list, probe=bool(getattr(args, "probe", False)),
        )
        _dump(result)
        return 0 if result.get("ok") else 2
    if target == "all":
        store = None if args.dry_run else _open_store(args.db)
        db = _resolve_store_path(args.db)
        client_list = [c.strip() for c in (getattr(args, "clients", None) or "").split(",") if c.strip()] or None
        result = integrations.integrate_all(
            project_dir=root, project_id=project_id, db_path=db, store=store,
            dry_run=bool(args.dry_run), confirm=bool(getattr(args, "yes", False)),
            clients=client_list, hooks=not bool(getattr(args, "no_hooks", False)),
            instructions=not bool(getattr(args, "no_instructions", False)),
            import_artifacts=not bool(getattr(args, "no_import", False)),
        )
        _dump(result)
        return 0 if result.get("ok") else 1
    if target == "repair":
        clients = [c.strip() for c in (getattr(args, "clients", None) or "").split(",") if c.strip()]
        if not clients:
            discovered = integrations.discover_clients(project_dir=root, project_id=project_id)
            clients = [c for c, v in discovered["clients"].items() if v["configured"] and v["auto_configurable"]]
        if args.dry_run or not getattr(args, "yes", False):
            _dump({"preview": True, "requires_confirmation": True, "selected": clients,
                   "note": "Run with --yes to repair the selected configured clients."})
            return 0
        store = _open_store(args.db)
        db = _resolve_store_path(args.db)
        reports = [integrations.repair_client(c, project_dir=root, project_id=project_id, db_path=db, store=store, dry_run=False, confirm=True, import_artifacts=not bool(getattr(args, "no_import", False))) for c in clients]
        _dump({"ok": all(r.get("ok") for r in reports), "reports": reports})
        return 0 if all(r.get("ok") for r in reports) else 1
    if target in integrations.CLIENT_SPECS and target != "aiwg":
        if args.disable:
            _dump(integrations.disconnect_client(target, project_dir=root, dry_run=bool(args.dry_run)))
            return 0
        store = None if args.dry_run else _open_store(args.db)
        db = _resolve_store_path(args.db)
        result = integrations.integrate_client(
            target, project_dir=root, project_id=project_id, db_path=db, store=store,
            dry_run=bool(args.dry_run), confirm=bool(getattr(args, "yes", False)),
            hooks=not bool(getattr(args, "no_hooks", False)),
            instructions=not bool(getattr(args, "no_instructions", False)),
            import_artifacts=not bool(getattr(args, "no_import", False)),
        )
        _dump(result)
        return 0 if (result.get("ok") or result.get("requires_confirmation") or result.get("dry_run")) else 1
    if args.disable:
        if args.dry_run:
            _dump(integrations.disconnect_client("aiwg", project_dir=root, dry_run=True))
            return 0
        _dump(aiwg.remove_integration(root, aiwg_dir=args.aiwg_dir))
        return 0
    store = None if args.status else _open_store(args.db)
    if args.status:
        _dump(aiwg.integration_status(store, project_id, root, aiwg_dir=args.aiwg_dir))
        return 0
    result = aiwg.integrate(
        store, project_id, root, aiwg_dir=args.aiwg_dir,
        dry_run=bool(args.dry_run), import_artifacts=not args.no_import,
        export_working_set=bool(args.export), query=args.query,
        token_budget=args.token_budget,
    )
    if not result.get("ok"):
        _dump(result)
        return 1
    _dump(result)
    return 0


def cmd_lifecycle(args: argparse.Namespace) -> int:
    from . import lifecycle_contract as lc
    from .config import default_project_id

    store = _open_store(args.db)
    project_id = args.project_id or default_project_id()
    if getattr(args, "project_dir", None):
        from .identity import resolve_project_identity
        ident = resolve_project_identity(
            args.project_dir, explicit_id=args.project_id or None,
            isolate_branch=bool(getattr(args, "isolate_branch", False)),
        )
        project_id = ident["branch_project_id"] if getattr(args, "isolate_branch", False) else ident["project_id"]
    action = args.action
    if action == "begin-task":
        result = lc.begin_task(store, project_id, args.task, token_budget=args.token_budget, agent_id=args.agent_id, session_id=args.session_id)
    elif action == "assess-work":
        result = lc.assess_work(store, project_id, args.proposal or args.task, agent_id=args.agent_id)
    elif action == "record-outcome":
        result = lc.record_outcome(
            store, project_id, outcome_type=args.outcome_type, capability=args.capability,
            result=args.result, summary=args.summary or args.task or "",
            test_name=args.test_name, files=_parse_map(args.files) or None,
            dependencies=_parse_map(args.deps) or None,
            config=_parse_map(args.config) or None,
            environment=_parse_map(args.env) or None,
            acceptance_criteria=json.loads(args.criteria) if getattr(args, "criteria", None) else None,
            source_revision=getattr(args, "source_revision", None),
            provenance=getattr(args, "provenance", None) or "",
            kind=getattr(args, "kind", None),
            idempotency_key=args.idempotency_key, agent_id=args.agent_id,
            approach=args.proposal, observed_failure=args.observed_failure,
            viable_if=args.viable_if or "",
        )
    elif action == "assess-change-impact":
        result = lc.assess_change_impact(store, project_id, apply=args.apply)
    elif action == "recommend-verification":
        result = lc.recommend_verification(store, project_id)
    elif action == "assess-completion":
        result = lc.assess_completion(store, project_id)
    elif action == "create-handoff":
        result = lc.create_handoff(
            store, project_id, summary=args.summary or args.task or "Session handoff",
            session_id=args.session_id, agent_id=args.agent_id,
            unfinished_tasks=[t for t in (args.tasks or "").split("|") if t.strip()],
            modified_files=[f for f in (args.files or "").split(",") if f.strip()],
            next_action=args.next_action or "",
        )
    elif action == "restore-session":
        result = lc.restore_session(store, project_id, task=args.task or "", token_budget=args.token_budget, agent_id=args.agent_id)
    else:
        raise SystemExit(f"Unknown lifecycle action: {action}")
    _dump(result)
    return 0


def cmd_convergence(args: argparse.Namespace) -> int:
    from . import convergence as cg
    from .config import default_project_id

    project_id = args.project_id or default_project_id()
    store = _open_store(args.db)
    action = args.action
    if action == "mission-set":
        criteria = json.loads(args.criteria) if args.criteria else None
        deferred = json.loads(args.deferred) if args.deferred else None
        blockers = json.loads(args.blockers) if args.blockers else None
        policy = json.loads(args.policy) if args.policy else None
        result = cg.set_mission(
            store, project_id, objective=args.objective, milestone=args.milestone,
            acceptance_criteria=criteria, deferred=deferred, blockers=blockers,
            acceptance_policy=policy,
        )
    elif action == "mission-show":
        result = cg.get_mission(store, project_id)
    elif action == "capability-add":
        result = cg.register_capability(
            store, project_id, args.name, description=args.description or "",
            state=args.state or "proposed",
        )
    elif action == "capability-list":
        result = cg.list_capabilities(store, project_id)
    elif action == "verify":
        if not args.name:
            raise ValueError("--name is required (capability name or id)")
        result = cg.record_verification(
            store, project_id, args.name, result=args.result or "passed",
            summary=args.summary or "", test_name=args.test,
            files=_parse_map(args.files), dependencies=_parse_map(args.deps),
            config=_parse_map(args.config), environment=_parse_map(args.env),
            source_revision=args.source_revision, provenance=args.provenance or "",
        )
    elif action == "snapshot":
        result = cg.record_snapshot(
            store, project_id, files=_parse_map(args.files),
            dependencies=_parse_map(args.deps), config=_parse_map(args.config),
            environment=_parse_map(args.env), source_revision=args.source_revision,
        )
    elif action == "impact":
        result = cg.change_impact(store, project_id, apply=False)
    elif action == "plan":
        result = cg.incremental_verification_plan(store, project_id)
    elif action == "failed-add":
        evidence = json.loads(args.evidence) if args.evidence else []
        result = cg.record_failed_approach(
            store, project_id, args.objective or "", args.approach or "",
            implementation=args.implementation or "", observed_failure=args.failure or "",
            evidence=evidence, root_cause=args.root_cause or "",
            conditions=_parse_map(args.condition), viable_if=args.viable_if or "",
            confidence=args.confidence if args.confidence is not None else 0.5,
        )
    elif action == "failed-find":
        result = cg.find_failed_approaches(store, project_id, args.proposal or "")
    elif action == "loops":
        result = cg.detect_loops(store, project_id, persist=False)
    elif action == "override":
        if not args.intervention_id:
            raise ValueError("--intervention-id is required")
        result = cg.override_intervention(store, args.intervention_id, note=args.note or "", accepted=bool(args.accept))
    elif action == "scope":
        result = cg.evaluate_scope_change(store, project_id, args.proposal or "")
    elif action == "completion":
        result = cg.assess_completion(store, project_id)
    elif action == "blocker-list":
        result = cg.blocker_history(store, project_id)
    elif action == "blocker-resolve":
        raw = args.evidence_ids or ""
        evidence_ids = json.loads(raw) if raw.strip().startswith("[") else [x.strip() for x in raw.split(",") if x.strip()]
        result = cg.resolve_blocker(
            store, project_id, args.blocker_id or args.name or "", evidence_ids,
            reason=args.reason or "", agent_id=args.agent_id,
        )
    elif action == "blocker-supersede":
        raw = args.evidence_ids or ""
        evidence_ids = json.loads(raw) if raw.strip().startswith("[") else [x.strip() for x in raw.split(",") if x.strip()]
        result = cg.supersede_blocker(
            store, project_id, args.blocker_id or args.name or "",
            args.new_blocker or args.superseded_by or "", evidence_ids,
            reason=args.reason or "", agent_id=args.agent_id,
        )
    elif action == "correct-verify":
        result = cg.correct_verification(
            store, project_id, args.evidence_id or "", reason=args.reason or "",
            result=args.result, summary=args.summary, test_name=args.test,
            files=_parse_map(args.files) if args.files else None,
            dependencies=_parse_map(args.deps) if args.deps else None,
            config=_parse_map(args.config) if args.config else None,
            environment=_parse_map(args.env) if args.env else None,
            source_revision=args.source_revision, provenance=args.provenance or "",
            agent_id=args.agent_id,
        )
    elif action == "context":
        result = cg.compile_context(store, project_id, args.task or "", token_budget=args.token_budget)
    elif action == "efficiency":
        result = cg.efficiency_report(store, project_id)
    elif action == "summary":
        result = cg.project_convergence_summary(store, project_id)
    else:
        raise ValueError(f"Unknown action: {action}")
    _dump(result)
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

    p = subparsers.add_parser("integrate", help="Universal agent integration: discover, connect and diagnose supported clients")
    p.add_argument("target", nargs="?", default="aiwg", choices=[
        "aiwg", "discover", "status", "doctor", "repair", "all", "approve", "approval",
        "codex", "claude", "claude_code", "freebuff", "cursor", "muse", "generic",
        "gemini_cli", "opencode", "cline", "roo_code", "continue", "github_copilot",
    ])
    p.add_argument("--project-dir", help="Project directory (default: current directory)")
    p.add_argument("--project-id")
    p.add_argument("--aiwg-dir")
    p.add_argument("--db")
    p.add_argument("--dry-run", action="store_true")
    p.add_argument("--status", action="store_true")
    p.add_argument("--disable", action="store_true", help="Remove only Fracktal-owned entries/files")
    p.add_argument("--yes", action="store_true", help="Confirm configuration writes for integrate all/repair/client")
    p.add_argument("--clients", help="Comma-separated client ids for all/repair/doctor")
    p.add_argument("--probe", action="store_true", help="Doctor: run real MCP stdio handshake probe")
    p.add_argument("--no-hooks", action="store_true", help="Do not install lifecycle hooks")
    p.add_argument("--no-instructions", action="store_true", help="Do not install agent instructions")
    p.add_argument("--no-import", action="store_true", help="Do not import AIWG artifacts during setup")
    p.add_argument("--export", action="store_true", help="Write .aiwg/fracktal/working-set.md")
    p.add_argument("--query")
    p.add_argument("--token-budget", type=int, default=1500)
    handlers["integrate"] = cmd_integrate

    p = subparsers.add_parser("lifecycle", help="Consolidated agent lifecycle contract (begin, assess, record, verify, complete, handoff, restore)")
    p.add_argument("--project-dir", help="Workspace path for identity resolution")
    p.add_argument("--isolate-branch", action="store_true", help="Use branch-scoped project id (<project>::<branch>)")
    p.add_argument("action", choices=[
        "begin-task", "assess-work", "record-outcome", "assess-change-impact",
        "recommend-verification", "assess-completion", "create-handoff", "restore-session",
    ])
    p.add_argument("--project-id")
    p.add_argument("--db")
    p.add_argument("--task")
    p.add_argument("--proposal")
    p.add_argument("--outcome-type", default="verification")
    p.add_argument("--capability")
    p.add_argument("--result", default="passed")
    p.add_argument("--summary")
    p.add_argument("--test-name")
    p.add_argument("--files")
    p.add_argument("--idempotency-key")
    p.add_argument("--agent-id")
    p.add_argument("--session-id")
    p.add_argument("--observed-failure")
    p.add_argument("--viable-if")
    p.add_argument("--tasks")
    p.add_argument("--next-action")
    p.add_argument("--apply", action="store_true")
    p.add_argument("--deps", help="JSON object or key=value dependency identity")
    p.add_argument("--config", help="JSON object or key=value configuration identity")
    p.add_argument("--env", help="JSON object or key=value environment identity")
    p.add_argument("--criteria", help="JSON list of acceptance criterion ids")
    p.add_argument("--source-revision")
    p.add_argument("--provenance")
    p.add_argument("--kind", help="Evidence kind, for example test or hardware")
    p.add_argument("--token-budget", type=int, default=900)
    handlers["lifecycle"] = cmd_lifecycle

    p = subparsers.add_parser("convergence", help="Development Convergence Engine: evidence, invalidation, loops, completion, context")
    p.add_argument("action", choices=[
        "mission-set", "mission-show", "capability-add", "capability-list", "verify",
        "snapshot", "impact", "plan", "failed-add", "failed-find", "loops", "override",
        "scope", "completion", "context", "efficiency", "summary",
        "blocker-list", "blocker-resolve", "blocker-supersede", "correct-verify",
    ])
    p.add_argument("--project-id")
    p.add_argument("--db")
    p.add_argument("--objective")
    p.add_argument("--milestone")
    p.add_argument("--criteria", help="JSON list of acceptance criteria")
    p.add_argument("--deferred", help="JSON list")
    p.add_argument("--blockers", help="JSON list")
    p.add_argument("--policy", help="JSON object")
    p.add_argument("--name", help="Capability name or id")
    p.add_argument("--description")
    p.add_argument("--state")
    p.add_argument("--result")
    p.add_argument("--summary")
    p.add_argument("--test")
    p.add_argument("--files", help="JSON object or path=sha pairs")
    p.add_argument("--deps", help="JSON object or key=value pairs")
    p.add_argument("--config", help="JSON object or key=value pairs")
    p.add_argument("--env", help="JSON object or key=value pairs")
    p.add_argument("--source-revision")
    p.add_argument("--provenance")
    p.add_argument("--proposal")
    p.add_argument("--approach")
    p.add_argument("--implementation")
    p.add_argument("--failure")
    p.add_argument("--evidence", help="JSON list of evidence ids")
    p.add_argument("--root-cause")
    p.add_argument("--condition", help="JSON object or key=value pairs")
    p.add_argument("--viable-if")
    p.add_argument("--confidence", type=float)
    p.add_argument("--intervention-id")
    p.add_argument("--note")
    p.add_argument("--accept", action="store_true")
    p.add_argument("--task")
    p.add_argument("--blocker-id")
    p.add_argument("--evidence-ids", help="JSON list or comma-separated evidence ids")
    p.add_argument("--reason")
    p.add_argument("--agent-id")
    p.add_argument("--new-blocker", help="Replacement blocker text for blocker-supersede")
    p.add_argument("--superseded-by", help="Alias for --new-blocker")
    p.add_argument("--evidence-id", help="Target evidence id for correct-verify")
    p.add_argument("--token-budget", type=int, default=1200)
    handlers["convergence"] = cmd_convergence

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
