"""Agent lifecycle hook bridge.

Agents such as Claude Code, Codex and Cursor run a shell command at session
start/end and pass one JSON object on stdin. This module turns that payload
into a Fracktal session pack (start) or a recovery checkpoint (end).

    python -m fracktal.hooks session-start [--client claude|codex|cursor] [--project-id X]
    python -m fracktal.hooks session-end
    python -m fracktal.hooks prompt --project-id X --agent-id Y

Hooks fail open: if anything goes wrong they exit 0 silently so the agent is
never blocked by a memory problem. Pass ``--strict`` to see errors.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path
from typing import Any, Dict, Optional

from .config import default_project_id, load_config, project_for_path, resolve_db_path
from .session import hook_session_end, start_session
from .store import FracktalStore


def _read_payload() -> Dict[str, Any]:
    if sys.stdin.isatty():
        return {}
    try:
        raw = sys.stdin.read()
    except Exception:
        return {}
    if not raw.strip():
        return {}
    try:
        data = json.loads(raw)
        return data if isinstance(data, dict) else {}
    except ValueError:
        return {}


def _resolve_project(payload: Dict[str, Any], explicit: Optional[str], cfg: Dict[str, Any]) -> str:
    if explicit:
        return explicit
    cwd = payload.get("cwd") or payload.get("workspace") or str(Path.cwd())
    mapped = project_for_path(cwd, cfg)
    base = mapped or default_project_id(cwd)
    isolate = bool((cfg.get("identity") or {}).get("isolate_branches")) or os.getenv("FRACKTAL_ISOLATE_BRANCH", "").lower() in {"1", "true", "yes"}
    if isolate:
        try:
            from .identity import resolve_project_identity
            ident = resolve_project_identity(cwd, explicit_id=base, isolate_branch=True, config=cfg)
            return ident["branch_project_id"]
        except Exception:
            return base
    return base


def _format_start_output(client: str, text: str) -> str:
    if client == "cursor":
        return json.dumps({"additional_context": text}, ensure_ascii=False)
    if client in {"claude", "codex"}:
        return json.dumps(
            {
                "hookSpecificOutput": {
                    "hookEventName": "SessionStart",
                    "additionalContext": text,
                }
            },
            ensure_ascii=False,
        )
    return text


def main(argv: Optional[list] = None) -> int:
    try:
        from .product_cli import configure_utf8_stdio

        configure_utf8_stdio()
    except Exception:
        pass
    parser = argparse.ArgumentParser(prog="fracktal.hooks", description="Fracktal agent hook bridge")
    sub = parser.add_subparsers(dest="command", required=True)

    start = sub.add_parser("session-start", help="Inject the session memory pack")
    start.add_argument("--client", choices=["claude", "codex", "cursor", "plain"], default="claude")
    start.add_argument("--project-id")
    start.add_argument("--agent-id")
    start.add_argument("--db")
    start.add_argument("--token-budget", type=int)
    start.add_argument("--strict", action="store_true")

    end = sub.add_parser("session-end", help="Save a recovery checkpoint if the agent did not")
    end.add_argument("--project-id")
    end.add_argument("--agent-id")
    end.add_argument("--db")
    end.add_argument("--reason")
    end.add_argument("--strict", action="store_true")

    prompt = sub.add_parser("prompt", help="Print a session pack for plain-text clients")
    prompt.add_argument("--project-id")
    prompt.add_argument("--agent-id")
    prompt.add_argument("--query")
    prompt.add_argument("--db")
    prompt.add_argument("--token-budget", type=int)
    prompt.add_argument("--strict", action="store_true")

    args = parser.parse_args(argv)
    try:
        cfg = load_config()
        payload = _read_payload()
        cwd = payload.get("cwd") or str(Path.cwd())
        project_id = getattr(args, "project_id", None) or _resolve_project(payload, None, cfg)
        store = FracktalStore(db_path=resolve_db_path(cfg, explicit=args.db), enable_embeddings=False)
        if args.command == "session-start":
            session_id = payload.get("session_id") or payload.get("conversation_id")
            source = payload.get("source") or payload.get("reason") or "startup"
            pack = start_session(
                store,
                project_id=project_id,
                agent_id=getattr(args, "agent_id", None),
                session_id=session_id,
                token_budget=args.token_budget,
                cwd=cwd,
                config=cfg,
            )
            if pack["has_checkpoint"] or pack["counts"]["decisions"] or pack["sections"]:
                print(_format_start_output(args.client, pack["text"]))
            return 0
        if args.command == "session-end":
            reason = args.reason or payload.get("reason") or "other"
            session_id = payload.get("session_id") or payload.get("conversation_id")
            result = hook_session_end(
                store,
                project_id,
                session_id=session_id,
                agent_id=getattr(args, "agent_id", None),
                reason=str(reason),
                cwd=cwd,
            )
            try:
                from .background import maybe_auto_compact

                result["auto_compaction"] = maybe_auto_compact(store, project_id, cfg)
            except Exception:
                pass
            if args.strict:
                print(json.dumps(result))
            return 0
        if args.command == "prompt":
            pack = start_session(
                store,
                project_id=project_id,
                agent_id=args.agent_id,
                query=args.query,
                token_budget=args.token_budget,
                cwd=cwd,
                config=cfg,
            )
            print(pack["text"])
            return 0
    except Exception as exc:
        if getattr(args, "strict", False):
            print(json.dumps({"error": f"{type(exc).__name__}: {exc}"}), file=sys.stderr)
            return 1
        return 0
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
