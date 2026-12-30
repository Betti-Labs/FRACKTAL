"""Universal Fracktal integration layer.

One adapter contract over the existing onboarding configuration writers, AIWG
adapter and lifecycle contract. Adapters declare their real capability level;
configuration generation is never reported as a verified live connection.
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import time
from pathlib import Path
from typing import Any, Dict, List, Optional

from . import aiwg
from .client_provenance import interaction_is_verified
from .onboarding import (
    AGENTS,
    configure_agent,
    detect_environment,
    remove_agent_config,
)

CAPABILITY_LEVELS = [
    "mcp_only",
    "mcp_plus_instructions",
    "mcp_plus_skills",
    "lifecycle_hooks",
    "artifact_sync",
    "native_sdk",
    "api_integration",
]

# Client definitions. Only mechanisms present in this repository's verified
# writers are marked auto_configurable. Additional clients are detected and
# reported without writing guessed configuration formats.
CLIENT_SPECS: Dict[str, Dict[str, Any]] = {
    "codex": {
        "label": "OpenAI Codex CLI", "onboarding": "codex",
        "detect_dirs": [".codex"], "executables": ["codex"],
        "capabilities": ["mcp_plus_instructions", "lifecycle_hooks"],
        "hooks": "SessionStart/SessionEnd hook files (.codex/hooks.json); depends on Codex loading project hooks",
        "skills": False, "auto_configurable": True,
        "status_note": "MCP config, AGENTS.md and hook files are generated. Live reachability and tool invocation need separate verification.",
    },
    "claude_code": {
        "label": "Anthropic Claude Code", "onboarding": "claude_code",
        "detect_dirs": [".claude"], "executables": ["claude"],
        "capabilities": ["mcp_plus_instructions", "lifecycle_hooks"],
        "hooks": "SessionStart/SessionEnd commands in .claude/settings.json",
        "skills": False, "auto_configurable": True,
        "status_note": "MCP config, CLAUDE.md and hooks are generated. Live reachability and tool invocation need separate verification.",
    },
    "freebuff": {
        "label": "Freebuff", "onboarding": "freebuff",
        "detect_dirs": [".freebuff", ".codebuff", ".agents"], "executables": ["freebuff"],
        "capabilities": ["mcp_plus_instructions"],
        "hooks": "No automatic session-start/session-end hook is claimed; MCP tools plus AGENTS.md instructions.",
        "skills": False, "auto_configurable": True,
        "status_note": "MCP config and AGENTS.md are generated. Freebuff does not expose automatic session-start/session-end hooks through this adapter.",
    },
    "cursor": {
        "label": "Cursor", "onboarding": "cursor",
        "detect_dirs": [".cursor"], "executables": ["cursor", "cursor-agent"],
        "capabilities": ["mcp_plus_instructions", "lifecycle_hooks"],
        "hooks": "sessionStart/sessionEnd commands in .cursor/hooks.json",
        "skills": False, "auto_configurable": True,
    },
    "aiwg": {
        "label": "AIWG", "onboarding": None,
        "detect_dirs": [".aiwg"], "executables": ["aiwg"],
        "capabilities": ["artifact_sync", "mcp_plus_instructions"],
        "hooks": "No AIWG lifecycle hook API is assumed; integration uses artifact sync and working-set export.",
        "skills": False, "auto_configurable": True, "artifact_owned": True,
    },
    "muse": {
        "label": "Muse", "onboarding": None,
        "detect_dirs": [".muse", "Muse"], "executables": ["muse"],
        "capabilities": [],
        "hooks": "No supported Muse lifecycle hook interface is assumed or claimed.",
        "skills": False, "auto_configurable": False,
        "status_note": "Creative intelligence is available through Fracktal CLI/MCP and project files; no Muse connector is claimed unless a supported interface is verified.",
    },
    "gemini_cli": {
        "label": "Gemini CLI", "onboarding": None,
        "detect_dirs": [".gemini"], "executables": ["gemini"],
        "capabilities": [], "auto_configurable": False,
        "hooks": "Not verified.", "skills": False,
        "status_note": "Config directory detected. MCP format not written until verified for the installed version.",
    },
    "opencode": {
        "label": "OpenCode", "onboarding": None,
        "detect_dirs": [".config/opencode", ".opencode"], "executables": ["opencode"],
        "capabilities": [], "auto_configurable": False,
        "hooks": "Not verified.", "skills": False,
        "status_note": "Not configured automatically; use the generic MCP entry until its config format is verified.",
    },
    "cline": {
        "label": "Cline", "onboarding": None,
        "detect_dirs": [".cline"], "executables": ["cline"],
        "capabilities": [], "auto_configurable": False,
        "hooks": "Not verified.", "skills": False,
        "status_note": "Config directory detected. Extension settings are not modified automatically.",
    },
    "roo_code": {
        "label": "Roo Code", "onboarding": None,
        "detect_dirs": [".roo"], "executables": ["roo"],
        "capabilities": [], "auto_configurable": False,
        "hooks": "Not verified.", "skills": False,
        "status_note": "Not configured automatically; use the generic MCP entry.",
    },
    "continue": {
        "label": "Continue", "onboarding": None,
        "detect_dirs": [".continue"], "executables": ["continue"],
        "capabilities": [], "auto_configurable": False,
        "hooks": "Not verified.", "skills": False,
        "status_note": "Not configured automatically; use the generic MCP entry.",
    },
    "github_copilot": {
        "label": "GitHub Copilot / VS Code agent", "onboarding": None,
        "detect_dirs": [".vscode", "AppData/Roaming/Code/User/globalStorage"],
        "executables": ["code", "copilot"],
        "capabilities": [], "auto_configurable": False,
        "hooks": "Not verified.", "skills": False,
        "status_note": "VS Code directory detected. Workspace settings are not modified automatically.",
    },
    "generic": {
        "label": "Generic MCP client", "onboarding": "generic",
        "detect_dirs": [], "executables": [],
        "capabilities": ["mcp_only", "mcp_plus_instructions"],
        "hooks": "Depends on the client.", "skills": False, "auto_configurable": True,
        "status_note": "MCP server entry and instruction file for any MCP-compatible client.",
    },
}

STATE_LABELS = {
    "not_installed": "Not installed",
    "detected": "Detected",
    "supported": "Supported",
    "configured": "Configured",
    "reachable": "Reachable",
    "verified": "Verified",
    "actively_used": "Actively used",
    "partial": "Partially supported",
    "attention": "Requires attention",
}


def _which_any(names: List[str], path_env: Optional[str] = None) -> Optional[str]:
    search_path = path_env if path_env is not None else os.environ.get("PATH", "")
    for name in names:
        for candidate in (name, name + ".cmd", name + ".exe", name + ".bat"):
            found = shutil.which(candidate, path=search_path)
            if found:
                return found
    return None


def _read_project_json(path: Path) -> Dict[str, Any]:
    if not path.is_file():
        return {}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def _approval_state(client: str, project_dir: os.PathLike | str, spec: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """Report what explicit client approval is still required for this project.

    Fracktal never bypasses sandboxing, permissions or tool approvals. Project
    scoped Claude Code approvals can be previewed and, with explicit user
    confirmation, written by ``approve_client``. Codex/Freebuff/generic client
    approvals stay in the client and are returned as actionable instructions.
    """
    spec = spec or CLIENT_SPECS.get(client) or {}
    root = Path(project_dir).expanduser().resolve()
    if client == "claude_code":
        settings = _read_project_json(root / ".claude" / "settings.json")
        local = _read_project_json(root / ".claude" / "settings.local.json")
        allow = ((settings.get("permissions") or {}).get("allow") or []) if isinstance(settings.get("permissions"), dict) else []
        patterns = {str(p) for p in allow if isinstance(p, str)}
        server_allowed = any(
            p in {"mcp__fracktal", "mcp__fracktal__*"} or p.startswith("mcp__fracktal__")
            for p in patterns
        )
        enabled = local.get("enabledMcpjsonServers")
        server_enabled = isinstance(enabled, list) and "fracktal" in enabled
        approved = bool(server_allowed and server_enabled)
        return {
            "client": client,
            "status": "approved" if approved else "user_approval_required",
            "requires_user_action": not approved,
            "project_scoped": True,
            "can_grant_project_scope": True,
            "config_files": [str(root / ".claude" / "settings.json"), str(root / ".claude" / "settings.local.json")],
            "details": [
                f"permissions.allow Fracktal entry: {'present' if server_allowed else 'missing'}",
                f"enabledMcpjsonServers contains 'fracktal': {'yes' if server_enabled else 'no'}",
            ],
            "instructions": [] if approved else [
                "Project-scoped MCP tools need an explicit allow entry (mcp__fracktal) and the project server enabled.",
                "Preview with: fracktal integrate approve --clients claude_code --project-dir <dir> --dry-run",
                "Approve for this project only with: fracktal integrate approve --clients claude_code --project-dir <dir> --yes",
                "Non-interactive `claude -p` runs deny unpermitted tools; approve the project scope or pass --allowedTools explicitly yourself.",
            ],
        }
    if client == "codex":
        return {
            "client": client,
            "status": "user_approval_required",
            "requires_user_action": True,
            "project_scoped": True,
            "can_grant_project_scope": False,
            "details": [
                "Codex loads project .codex/config.toml only after the project is trusted.",
                "MCP tool calls still follow Codex's approval policy and sandbox settings.",
                "Fracktal cannot grant Codex approval for you; approval stays in the Codex client.",
            ],
            "instructions": [
                f"1. Configure this project only: fracktal integrate codex --project-dir {root} --project-id <project-id> --db <db-path> --yes. This writes only project .codex/config.toml, hooks and AGENTS.md; no global Codex config is changed.",
                f"2. Check the launch command: fracktal integrate doctor --project-dir {root} --project-id <project-id> --db <db-path> --clients codex --probe. Confirm mcp_launch_preflight is ok. On Windows use the real fracktal.exe path, not a WindowsApps alias or .cmd shim. If startup shows Access is denied (OS error 5), follow the preflight guidance for permissions, sandbox, ACL, antivirus or alias; do not disable client sandboxing or approvals.",
                f"3. Open {root} in an interactive Codex session: cd {root} then run codex (do not use codex exec for this step). Trust this project when Codex prompts; project config is loaded only after trust.",
                "4. Open Codex's MCP server/tool approval prompt or server list if your Codex version shows one, and approve the project fracktal server and restore_session/assess_work tools for this session. Do not disable approvals or sandboxing to skip this.",
                f"5. In that same interactive session, ask Codex to call the fracktal MCP tool restore_session with project_id=<project-id>, then assess_work with project_id=<project-id>. Approve each tool call when Codex asks.",
                "6. Run fracktal integrate doctor with the same project and database. actual_agent_calls_observed becomes true only after the MCP server records a successful restore_session or assess_work call whose MCP clientInfo matches codex for this exact project.",
                "In `codex exec` (non-interactive), interactive approval is unavailable and tool calls can be cancelled. Use an interactive session to approve, or ask your administrator for an approval policy your environment permits; never bypass approvals or sandboxing.",
            ],
        }
    if client == "freebuff":
        return {
            "client": client,
            "status": "user_approval_required",
            "requires_user_action": True,
            "project_scoped": True,
            "can_grant_project_scope": False,
            "details": ["Freebuff MCP/agent approval is controlled in the Freebuff client; Fracktal does not write global agent config."],
            "instructions": [
                f"Open {root} in Freebuff and enable or approve the project MCP server fracktal when prompted.",
                "If Freebuff asks for tool approval, approve only the Fracktal tools you intend to use.",
            ],
        }
    if client == "cursor":
        return {
            "client": client,
            "status": "user_approval_required",
            "requires_user_action": True,
            "project_scoped": True,
            "can_grant_project_scope": False,
            "details": ["Cursor controls MCP tool approvals in its own UI/settings."],
            "instructions": [f"Open {root} in Cursor and approve the fracktal MCP server/tools when prompted."],
        }
    if client == "aiwg":
        return {
            "client": client,
            "status": "not_required",
            "requires_user_action": False,
            "project_scoped": True,
            "can_grant_project_scope": False,
            "details": ["AIWG integration uses read-only artifact sync and working-set export; no MCP tool approval is involved."],
            "instructions": [],
        }
    if client == "generic":
        return {
            "client": client,
            "status": "user_approval_required",
            "requires_user_action": True,
            "project_scoped": True,
            "can_grant_project_scope": False,
            "details": ["Approval depends on the generic MCP client."],
            "instructions": ["Approve the fracktal MCP server/tools in your MCP client's own permission UI or policy."],
        }
    return {
        "client": client,
        "status": "not_applicable",
        "requires_user_action": False,
        "project_scoped": True,
        "can_grant_project_scope": False,
        "details": [spec.get("status_note") or "No automatic client approval mechanism is claimed for this client."],
        "instructions": [],
    }


def _client_version(executable: Optional[str], client: str) -> Dict[str, Any]:
    if not executable:
        return {"version": None, "source": "not detected"}
    # Package metadata for npm-style CLIs.
    pkg = Path(executable).parent / "node_modules"
    try:
        for name in (client, client.replace("_", "-")):
            meta = pkg / name / "package.json"
            if meta.is_file():
                data = json.loads(meta.read_text(encoding="utf-8"))
                if data.get("version"):
                    return {"version": str(data["version"]), "source": "package.json"}
    except (OSError, ValueError):
        pass
    try:
        proc = subprocess.run([executable, "--version"], capture_output=True, text=True, timeout=4, check=False)
        text = (proc.stdout or proc.stderr or "").strip().splitlines()
        if proc.returncode == 0 and text:
            return {"version": text[0][:80], "source": "cli --version"}
    except (OSError, subprocess.TimeoutExpired):
        pass
    return {"version": None, "source": "unknown"}


def _has_mcp_entry(text: str, fmt: str) -> bool:
    if fmt == "codex-toml":
        return bool(__import__("re").search(r"(?m)^\[mcp_servers\.fracktal\]", text))
    try:
        data = json.loads(text)
    except ValueError:
        return False
    servers = data.get("mcpServers") if isinstance(data, dict) else None
    return isinstance(servers, dict) and "fracktal" in servers and bool(servers.get("fracktal"))


def _project_config_state(client: str, spec: Dict[str, Any], project_dir: Path, store=None, project_id: Optional[str] = None) -> Dict[str, Any]:
    onboarding_name = spec.get("onboarding")
    configured = False
    details: List[str] = []
    if onboarding_name and onboarding_name in AGENTS:
        agent_spec = AGENTS[onboarding_name]
        mcp_rel = agent_spec.get("mcp_path")
        if mcp_rel:
            path = project_dir / mcp_rel
            if path.is_file():
                try:
                    text = path.read_text(encoding="utf-8", errors="replace")
                    if _has_mcp_entry(text, agent_spec.get("mcp_format") or "json-mcp"):
                        configured = True
                        details.append(f"{mcp_rel} has mcpServers.fracktal / [mcp_servers.fracktal] entry")
                except OSError:
                    pass
        ins_rel = agent_spec.get("instructions")
        if ins_rel:
            path = project_dir / ins_rel
            if path.is_file():
                try:
                    text = path.read_text(encoding="utf-8", errors="replace")
                    if "FRACKTAL:BEGIN" in text:
                        details.append(f"{ins_rel} has Fracktal instruction block")
                        if not mcp_rel:
                            configured = True
                except OSError:
                    pass
        hooks_rel = agent_spec.get("hooks_path")
        if hooks_rel and (project_dir / hooks_rel).is_file():
            try:
                if "fracktal.hooks" in (project_dir / hooks_rel).read_text(encoding="utf-8", errors="replace"):
                    details.append(f"{hooks_rel} has Fracktal lifecycle hooks")
            except OSError:
                pass
    if client == "aiwg":
        manifest = project_dir / ".aiwg" / "fracktal" / "integration.json"
        if manifest.is_file():
            try:
                mdata = json.loads(manifest.read_text(encoding="utf-8"))
                if mdata.get("enabled") and mdata.get("fracktal_integration") == "aiwg":
                    configured = True
                    details.append(".aiwg/fracktal/integration.json present and enabled")
            except (OSError, ValueError):
                pass
    last_seen = None
    last_interaction = None
    if store is not None and project_id:
        try:
            # Only transport-observed MCP calls with matched initialize clientInfo
            # for the exact project count. Claimed agent_id records never count.
            last_interaction = store.latest_verified_client_interaction(project_id, client)
            last_seen = last_interaction.get("created_at") if last_interaction else None
        except Exception:
            last_seen = None
            last_interaction = None
    return {
        "configured": configured,
        "details": details,
        "last_observed_interaction": last_seen,
        "last_interaction": last_interaction,
    }


def discover_clients(
    *,
    project_dir: Optional[os.PathLike | str] = None,
    home: Optional[os.PathLike | str] = None,
    store=None,
    project_id: Optional[str] = None,
    path_env: Optional[str] = None,
) -> Dict[str, Any]:
    root = Path(project_dir).expanduser().resolve() if project_dir else Path.cwd().resolve()
    home_path = Path(home).expanduser().resolve() if home else Path.home()
    clients: Dict[str, Any] = {}
    for client, spec in CLIENT_SPECS.items():
        if client == "aiwg":
            install = aiwg.discover_installation()
            executable = install.get("executable")
            installed = bool(install.get("installed"))
            version = install.get("version")
            version_source = install.get("source")
        else:
            executable = _which_any(spec.get("executables") or [], path_env)
            vinfo = _client_version(executable, client)
            version, version_source = vinfo["version"], vinfo["source"]
            dirs = []
            for rel in spec.get("detect_dirs") or []:
                candidate = Path(rel)
                dirs.append(candidate if candidate.is_absolute() else home_path / candidate)
                if rel in (".agents", ".cursor", ".config", ".vscode"):
                    dirs.append(root / rel)
            installed = bool(executable) or any(d.exists() for d in dirs)
            if client == "freebuff":
                # .agents is a shared agents directory; require a Freebuff-specific
                # marker or an MCP config inside it to avoid claiming installation.
                if any((home_path / d).exists() for d in (".freebuff", ".codebuff")):
                    installed = True
                if (home_path / ".agents" / "mcp.json").is_file() or (home_path / ".agents" / "fracktal").exists():
                    installed = True
                if not installed and executable:
                    installed = True
        cfg_state = _project_config_state(client, spec, root, store=store, project_id=project_id)
        supported = bool(spec.get("auto_configurable"))
        if client == "generic":
            state = "configured" if cfg_state["configured"] else "supported"
        elif cfg_state["configured"]:
            # A project-level config can exist even when the executable is not on
            # this host's PATH; report the generated configuration honestly.
            state = "configured"
        elif not installed:
            state = "not_installed"
        elif supported:
            state = "supported"
        else:
            state = "detected"
        if installed and not supported and client != "generic":
            state = "partial" if state not in {"configured"} else state
        clients[client] = {
            "client": client,
            "label": spec["label"],
            "installed": installed,
            "executable": executable,
            "version": version,
            "version_source": version_source,
            "state": state,
            "state_label": STATE_LABELS.get(state, state),
            "supported": supported,
            "auto_configurable": supported,
            "capabilities": list(spec.get("capabilities") or []),
            "hooks": spec.get("hooks"),
            "skills": bool(spec.get("skills")),
            "configured": cfg_state["configured"],
            "config_details": cfg_state["details"],
            "last_observed_interaction": cfg_state["last_observed_interaction"],
            "last_interaction": cfg_state.get("last_interaction"),
            "reachable": None,
            "client_observed_interaction": cfg_state["last_observed_interaction"] is not None,
            "tool_invocation_verified": cfg_state["last_observed_interaction"] is not None,
            "approval": _approval_state(client, root, spec),
            "status_note": spec.get("status_note", ""),
            "limitation": spec.get("limitation", "") or (
                "" if supported else "Automatic configuration is disabled because the format is not verified for this installation. Use the generic MCP entry or diagnostics."
            ),
        }
    return {
        "project_dir": str(root),
        "home": str(home_path),
        "clients": clients,
        "installed": [c for c, v in clients.items() if v["installed"]],
        "configurable": [c for c, v in clients.items() if v["auto_configurable"]],
        "generated_at": time.time(),
        "note": "Detected/configured does not mean reachable or verified. No config is written by discovery.",
    }


def _cfg_path() -> Path:
    from .config import config_path
    return config_path()


def _record_integration(project_dir: str, client: str, record: Dict[str, Any], project_id: Optional[str] = None) -> None:
    from .config import load_config, save_config
    cfg = load_config()
    cfg.setdefault("integrations", {}).setdefault(project_dir, {})[client] = record
    if project_id:
        cfg.setdefault("projects", {})[project_dir] = project_id
    save_config(cfg)


def integrate_client(
    client: str,
    *,
    project_dir: os.PathLike | str,
    project_id: str,
    db_path: Path,
    store=None,
    agent_id: Optional[str] = None,
    hooks: bool = True,
    instructions: bool = True,
    dry_run: bool = False,
    confirm: bool = True,
    import_artifacts: bool = True,
) -> Dict[str, Any]:
    """Configure one client. Requires confirm for any configuration write."""
    if client not in CLIENT_SPECS:
        raise ValueError(f"Unknown client: {client}. Use: {', '.join(CLIENT_SPECS)}")
    spec = CLIENT_SPECS[client]
    root = Path(project_dir).expanduser().resolve()
    if not root.exists() or not root.is_dir():
        raise ValueError(f"Project directory does not exist: {root}")
    if dry_run or not confirm:
        return {
            "ok": not dry_run or True,
            "client": client, "label": spec["label"], "project_dir": str(root),
            "project_id": project_id, "dry_run": bool(dry_run), "requires_confirmation": not confirm,
            "planned": {
                "configurable": bool(spec.get("auto_configurable")),
                "capabilities": spec.get("capabilities") or [],
                "hooks": bool(spec.get("auto_configurable") and client not in {"aiwg", "muse", "generic"}),
                "instructions": bool(spec.get("onboarding")),
                "import_artifacts": bool(import_artifacts) if client == "aiwg" else None,
            },
            "note": "Preview only. Re-run with --yes or confirm=true to write configuration." if not dry_run else "Dry run only.",
        }
    if client == "aiwg":
        result = aiwg.integrate(
            store, project_id, root, dry_run=False,
            import_artifacts=bool(import_artifacts), export_working_set=True,
        )
        result["client"] = "aiwg"
        if result.get("ok"):
            _record_integration(str(root), "aiwg", {
                "configured_at": time.time(), "project_id": project_id,
                "manifest": result.get("manifest_path"),
            }, project_id=project_id)
        return result
    if client == "muse":
        return {
            "ok": False, "client": "muse", "error": "No supported Muse integration mechanism was detected.",
            "guidance": "Use Fracktal's creative mission/evidence/context APIs via CLI or MCP, or export/import files. Do not configure Muse with guessed formats.",
            "capabilities": [], "written": [],
        }
    if not spec.get("auto_configurable"):
        return {
            "ok": False, "client": client, "error": spec.get("status_note") or "Automatic configuration is not verified for this client.",
            "generic_mcp_entry": _mcp_entry(db_path),
            "capabilities": spec.get("capabilities") or [],
        }
    onboarding_name = spec.get("onboarding")
    result = configure_agent(
        root, onboarding_name, project_id=project_id, db_path=db_path,
        agent_id=agent_id or client, hooks=hooks, instructions=instructions, dry_run=dry_run,
    )
    result["client"] = client
    result["capabilities"] = spec.get("capabilities") or []
    result["ok"] = True
    if not dry_run:
        result["configured_at"] = time.time()
        _record_integration(str(root), client, {
            "configured_at": time.time(), "project_id": project_id,
            "files": result.get("files"), "hooks": result.get("hooks"),
            "instructions": result.get("instructions"),
        }, project_id=project_id)
    return result


def _mcp_entry(db_path: Path) -> Dict[str, Any]:
    from .onboarding import mcp_server_entry
    return mcp_server_entry(db_path)


def disconnect_client(
    client: str,
    *,
    project_dir: os.PathLike | str,
    dry_run: bool = False,
) -> Dict[str, Any]:
    if client not in CLIENT_SPECS:
        raise ValueError(f"Unknown client: {client}")
    spec = CLIENT_SPECS[client]
    root = Path(project_dir).expanduser().resolve()
    if client == "aiwg":
        if dry_run:
            out_dir = root / ".aiwg" / "fracktal"
            planned = [str(out_dir / name) for name in (aiwg.INTEGRATION_FILE, "working-set.md") if (out_dir / name).is_file()]
            result = {"ok": True, "client": "aiwg", "dry_run": True, "removed_from": [], "planned_removal": planned,
                      "note": "Dry run only; nothing was removed."}
        else:
            result = aiwg.remove_integration(root)
            result["client"] = "aiwg"
    elif spec.get("onboarding"):
        result = remove_agent_config(root, spec["onboarding"], dry_run=dry_run)
        result["client"] = client
        result["ok"] = True
    else:
        result = {"ok": True, "client": client, "removed_from": [], "note": "No Fracktal-managed configuration exists for this client."}
    if not dry_run:
        from .config import load_config, save_config
        cfg = load_config()
        clients = (cfg.get("integrations") or {}).get(str(root)) or {}
        if client in clients:
            clients.pop(client, None)
            save_config(cfg)
    return result


def integrations_status(
    *,
    project_dir: Optional[os.PathLike | str] = None,
    project_id: Optional[str] = None,
    store=None,
    home: Optional[os.PathLike | str] = None,
) -> Dict[str, Any]:
    discovered = discover_clients(project_dir=project_dir, home=home, store=store, project_id=project_id)
    return {
        "project_dir": discovered["project_dir"],
        "project_id": project_id,
        "clients": discovered["clients"],
        "installed": discovered["installed"],
        "configured": [c for c, v in discovered["clients"].items() if v["configured"]],
        "state_legend": STATE_LABELS,
        "note": "Status is based on installed files, generated configuration and transport-observed MCP client interactions for the exact project. Claimed agent_id records, imports and generic probes do not verify a native client. Live reachability requires diagnostics with a probe.",
    }


def integration_doctor(
    *,
    project_dir: os.PathLike | str,
    project_id: str,
    db_path: Path,
    store=None,
    clients: Optional[List[str]] = None,
    probe: bool = False,
    home: Optional[os.PathLike | str] = None,
) -> Dict[str, Any]:
    discovered = discover_clients(project_dir=project_dir, home=home, store=store, project_id=project_id)
    wanted = clients or list(discovered["clients"])
    results: Dict[str, Any] = {}
    mcp_probe = None
    if probe:
        from .onboarding import test_agent_connection
        mcp_probe = test_agent_connection(str(db_path), timeout=15.0)
    from .onboarding import mcp_launch_preflight
    launch_preflight = mcp_launch_preflight(db_path, execute=bool(probe), timeout=2.0)
    for client in wanted:
        info = discovered["clients"].get(client)
        if info is None:
            results[client] = {"ok": False, "error": "Unknown client"}
            continue
        spec = CLIENT_SPECS[client]
        probe_connected = bool(mcp_probe and mcp_probe.get("connected"))
        probe_tools = int(mcp_probe.get("tool_count") or 0) if probe_connected else 0
        if mcp_probe is None:
            reachable_detail = "not probed; pass --probe to run the generic MCP server probe"
        elif probe_connected:
            reachable_detail = f"generic MCP server probe connected; {probe_tools} tools listed"
        else:
            reachable_detail = str(mcp_probe.get("error") or "generic MCP server probe failed")
        interaction_rows = store.list_client_interactions(project_id=project_id, limit=100) if store is not None else []
        verified_rows = [row for row in interaction_rows if interaction_is_verified(row, client)]
        unverified_rows = [
            row for row in interaction_rows
            if not interaction_is_verified(row, client)
            and (row.get("client") == client or row.get("client") is None)
        ]
        verified_latest = verified_rows[0] if verified_rows else None
        observed = verified_latest.get("created_at") if verified_latest else None
        if verified_latest is not None:
            identity = ((verified_latest.get("detail") or {}).get("client_identity") or {})
            observed_detail = (
                f"{client} MCP call succeeded for this project at "
                f"{time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime(observed))}: "
                f"operation={verified_latest.get('operation')}, transport={verified_latest.get('transport')}, "
                f"clientInfo={verified_latest.get('client_name')} {verified_latest.get('client_version')} "
                f"(declared in MCP initialize, not authenticated; exact project scope)"
            )
            if not identity:
                observed_detail += "; identity basis missing"
        else:
            observed_detail = (
                f"no verified {client} MCP call recorded for this project; direct CLI calls, "
                f"claimed agent_id values, imports and generic probes do not count"
            )
        claimed_activity = (
            store.claimed_agent_activity(project_id, client) if store is not None else
            {"event_rows": 0, "audit_rows": 0, "total_rows": 0, "latest_at": None,
             "note": "Recorded records with claimed agent_id text are never client proof."}
        )
        compact = lambda row: {
            "id": row.get("id"), "operation": row.get("operation"), "transport": row.get("transport"),
            "outcome": row.get("outcome"), "client": row.get("client"),
            "client_name": row.get("client_name"), "client_version": row.get("client_version"),
            "identity_status": row.get("identity_status"), "project_id": row.get("project_id"),
            "claimed_agent_id": row.get("claimed_agent_id"), "session_id": row.get("session_id"),
            "error": ((row.get("detail") or {}).get("result") or {}).get("error"),
            "created_at": row.get("created_at"),
        }
        approval = info.get("approval") or _approval_state(client, discovered["project_dir"], spec)
        preflight_ok = bool(launch_preflight.get("ok"))
        preflight_detail = launch_preflight.get("error") or (
            f"{launch_preflight.get('command')} {' '.join(launch_preflight.get('args') or [])}; "
            f"{launch_preflight.get('detail', 'command exists')}"
        )
        next_steps: List[str] = []
        if not info["installed"]:
            next_steps.append(f"Install or expose {spec['label']} on PATH, then rerun discovery.")
        if not info["configured"] and spec.get("auto_configurable"):
            next_steps.append(
                f"Configure this project explicitly: fracktal integrate {client} --project-dir {discovered['project_dir']} "
                f"--project-id {project_id} --db {db_path} --yes"
            )
        if not preflight_ok:
            next_steps.extend(launch_preflight.get("guidance") or [])
        if approval.get("requires_user_action"):
            next_steps.extend(approval.get("instructions") or [])
        if observed is None:
            next_steps.append(
                f"After starting {spec['label']} interactively in this project, call the Fracktal MCP tools restore_session and assess_work there and approve them in the client. "
                f"Only a successful MCP server request whose initialize clientInfo matches {client} for this exact project counts; direct CLI calls, claimed agent_id values, imports and generic MCP probes do not."
            )
        checks = [
            {"name": "application_installed", "ok": bool(info["installed"]), "detail": info["executable"] or "no executable/config dir found"},
            {"name": "version_detected", "ok": bool(info["version"]), "detail": f"{info['version'] or 'unknown'} ({info['version_source']})"},
            {"name": "project_detected", "ok": Path(discovered["project_dir"]).is_dir(), "detail": discovered["project_dir"]},
            {"name": "configuration_generated", "ok": bool(info["configured"]), "detail": "; ".join(info["config_details"]) or "no Fracktal config found in project"},
            {"name": "mcp_launch_preflight", "ok": preflight_ok, "detail": preflight_detail},
            {"name": "approval_status", "ok": not approval.get("requires_user_action"), "detail": approval.get("status", "unknown") + ": " + "; ".join(approval.get("details") or [])},
            {"name": "mcp_reachable", "ok": probe_connected, "detail": reachable_detail},
            {"name": "generic_probe_invocation", "ok": bool(probe_connected and probe_tools > 0), "detail": (f"generic server probe listed {probe_tools} tools and called get_memory_stats; this is not evidence that {client} invoked a tool" if probe_connected else "not probed")},
            {"name": "tool_invocation_verified", "ok": observed is not None, "detail": observed_detail if observed is not None else observed_detail + "; a generic server probe is not client evidence"},
            {"name": "instructions_installed", "ok": bool(spec.get("onboarding") and any("AGENTS.md" in d or "CLAUDE.md" in d or "fracktal.mdc" in d or "FRACKTAL_AGENT_INSTRUCTIONS.md" in d or "references fracktal" in d for d in info["config_details"])), "detail": "; ".join(info["config_details"]) or "not installed"},
            {"name": "skills_installed", "ok": False, "detail": "No client-specific skill installation in this release; agent_packs exist separately."},
            {"name": "lifecycle_hooks", "ok": bool(spec.get("hooks") and info["configured"] and any("hooks" in d for d in info["config_details"])), "detail": spec.get("hooks") or ""},
            {"name": "actual_agent_calls_observed", "ok": observed is not None, "detail": observed_detail},
        ]
        if client == "aiwg":
            aiwg_status = aiwg.integration_status(store, project_id, project_dir)
            artifacts = aiwg_status.get("artifacts") or {}
            manifest = aiwg_status.get("manifest") or {}
            root_dir = Path(discovered["project_dir"])
            expected_root = [f"project-root/{name}" for name in aiwg.ROOT_INSTRUCTION_FILES if (root_dir / name).is_file()]
            tracked_root = artifacts.get("root_instructions_tracked") or []
            root_ok = bool(info["configured"] and store is not None and "error" not in artifacts and set(expected_root).issubset(set(tracked_root)))
            owned = manifest.get("owned_paths") or []
            fracktal_dir = str((root_dir / ".aiwg" / "fracktal").resolve()).lower()
            preserve_ok = bool(manifest) and bool(owned) and all(str(Path(p).resolve()).lower().startswith(fracktal_dir) for p in owned)
            config_file = root_dir / ".aiwg" / "aiwg.config"
            checks.extend([
                {"name": "artifact_sync", "ok": bool(info["configured"] and store is not None and "error" not in artifacts), "detail": (artifacts.get("error") or f"{artifacts.get('files', 0)} artifact(s) tracked, {artifacts.get('imported', 0)} imported")},
                {"name": "root_instructions_synced", "ok": root_ok, "detail": (f"expected {expected_root or ['none present']}; tracked {tracked_root or ['none']}")},
                {"name": "existing_config_preserved", "ok": preserve_ok, "detail": ("manifest owned paths are inside .aiwg/fracktal/" if preserve_ok else "no valid Fracktal manifest ownership to verify") + (f"; aiwg.config present" if config_file.is_file() else "")},
            ])
        mcp_process_launched = bool(
            (launch_preflight.get("executed") and launch_preflight.get("started"))
            or verified_latest is not None
        )
        results[client] = {
            "client": client, "label": spec["label"], "state": info["state"],
            "checks": checks, "ok": all(c["ok"] for c in checks if c["name"] not in {"skills_installed", "mcp_reachable", "generic_probe_invocation", "tool_invocation_verified", "actual_agent_calls_observed", "approval_status"}),
            "verified_end_to_end": all(c["ok"] for c in checks if c["name"] in {"application_installed", "configuration_generated", "actual_agent_calls_observed"}),
            "limitations": [c["detail"] for c in checks if not c["ok"] and c["name"] in {"application_installed", "mcp_reachable", "tool_invocation_verified", "skills_installed", "actual_agent_calls_observed", "mcp_launch_preflight", "approval_status"}],
            "approval": approval,
            "launch_preflight": launch_preflight,
            "provenance": {
                "stages": {
                    "application_discovered": bool(info["installed"]),
                    "configuration_installed": bool(info["configured"]),
                    "approval_status": approval.get("status", "unknown"),
                    "approval_granted": not bool(approval.get("requires_user_action")),
                    "mcp_process_launched": mcp_process_launched,
                    "generic_server_probe_passed": bool(probe_connected),
                    "direct_cli_or_claimed_identity_activity": bool(claimed_activity.get("total_rows")),
                    "actual_agent_initiated_mcp_call_succeeded": verified_latest is not None,
                },
                "identity": {
                    "status": "verified" if verified_latest is not None else "unverified",
                    "basis": (
                        verified_latest.get("detail", {}).get("client_identity", {}).get("basis")
                        if verified_latest is not None else
                        "No successful MCP interaction for this exact project matched this client family. "
                        "Claimed agent_id text, legacy events, imports, generic probes and direct CLI calls are not client identity proof."
                    ),
                    "authenticated": False,
                },
                "verified_interactions": [compact(row) for row in verified_rows[:5]],
                "unverified_or_failed_interactions": [compact(row) for row in unverified_rows[:5]],
                "claimed_identity_records": claimed_activity,
            },
            "next_steps": next_steps,
        }
    return {
        "project_dir": discovered["project_dir"], "project_id": project_id,
        "mcp_probe": mcp_probe, "mcp_launch_preflight": launch_preflight, "clients": results,
        "ok": all(v.get("ok") for v in results.values()),
        "note": "Discovery, generated configuration, approval, launch preflight, generic server probe, direct CLI or claimed agent_id activity and real client calls are separate. verified_end_to_end is true only when the client application and configuration exist and the MCP server recorded a successful call whose initialize clientInfo matches that client family for this exact project. MCP clientInfo is self-declared, not authenticated. Approval prompts and sandboxing are never bypassed.",
    }


def approve_client(
    client: str,
    *,
    project_dir: os.PathLike | str,
    dry_run: bool = False,
    confirm: bool = False,
) -> Dict[str, Any]:
    """Preview or grant a strictly project-scoped client approval.

    Only Claude Code has a verified project-scoped approval file format here.
    Other clients return the exact user action required and are never modified
    in global configuration.
    """
    if client not in CLIENT_SPECS:
        raise ValueError(f"Unknown client: {client}")
    root = Path(project_dir).expanduser().resolve()
    state = _approval_state(client, root, CLIENT_SPECS.get(client))
    if not state.get("can_grant_project_scope"):
        return {
            "ok": True,
            "client": client,
            "dry_run": bool(dry_run),
            "requires_confirmation": False,
            "requires_user_action": bool(state.get("requires_user_action")),
            "approval": state,
            "written": [],
            "note": "This client keeps approval in its own UI/policy. Fracktal did not change global configuration or bypass approvals.",
        }
    if state.get("requires_user_action") is False:
        return {
            "ok": True, "client": client, "dry_run": bool(dry_run),
            "already_approved": True, "approval": state, "written": [],
            "note": "Project-scoped approval already present.",
        }
    if dry_run or not confirm:
        return {
            "ok": True,
            "client": client,
            "dry_run": bool(dry_run),
            "requires_confirmation": not confirm,
            "planned": {
                "scope": "project only",
                "files": state.get("config_files"),
                "changes": [
                    "Add mcp__fracktal to permissions.allow in .claude/settings.json",
                    "Add fracktal to enabledMcpjsonServers in .claude/settings.local.json",
                ],
            },
            "approval": state,
            "note": "Preview only. Re-run with --yes to grant this project-scoped approval." if not dry_run else "Dry run only.",
        }
    from .onboarding import _read_json, _write_json

    settings_path = root / ".claude" / "settings.json"
    local_path = root / ".claude" / "settings.local.json"
    settings = _read_json(settings_path) if settings_path.exists() else {}
    perms = settings.get("permissions") if isinstance(settings.get("permissions"), dict) else {}
    allow = perms.get("allow") if isinstance(perms.get("allow"), list) else []
    if "mcp__fracktal" not in allow:
        allow.append("mcp__fracktal")
    perms["allow"] = allow
    settings["permissions"] = perms
    backup1 = _write_json(settings_path, settings)
    local = _read_json(local_path) if local_path.exists() else {}
    enabled = local.get("enabledMcpjsonServers") if isinstance(local.get("enabledMcpjsonServers"), list) else []
    if "fracktal" not in enabled:
        enabled.append("fracktal")
    local["enabledMcpjsonServers"] = enabled
    backup2 = _write_json(local_path, local)
    updated = _approval_state(client, root, CLIENT_SPECS.get(client))
    return {
        "ok": True,
        "client": client,
        "dry_run": False,
        "requires_confirmation": False,
        "requires_user_action": bool(updated.get("requires_user_action")),
        "approval": updated,
        "written": [str(settings_path), str(local_path)],
        "backups": [str(p) for p in (backup1, backup2) if p],
        "scope": "project only",
        "note": "Project-scoped Claude Code approval written after explicit confirmation. Global agent config was not changed.",
    }


def integrate_all(
    *,
    project_dir: os.PathLike | str,
    project_id: str,
    db_path: Path,
    store=None,
    dry_run: bool = True,
    confirm: bool = False,
    clients: Optional[List[str]] = None,
    hooks: bool = True,
    instructions: bool = True,
    home: Optional[os.PathLike | str] = None,
    import_artifacts: bool = True,
) -> Dict[str, Any]:
    discovered = discover_clients(project_dir=project_dir, home=home, store=store, project_id=project_id)
    selected = clients or [
        c for c, info in discovered["clients"].items()
        if info["installed"] and info["auto_configurable"]
    ]
    preview = [{c: discovered["clients"][c]["state"] for c in selected}]
    if dry_run or not confirm:
        return {
            "ok": True, "preview": True, "requires_confirmation": True,
            "selected": selected, "clients": preview,
            "note": "Preview only. Re-run with --yes to write configuration for the selected detected clients.",
        }
    reports = []
    for client in selected:
        try:
            reports.append(integrate_client(
                client, project_dir=project_dir, project_id=project_id, db_path=db_path,
                store=store, hooks=hooks, instructions=instructions, dry_run=False, confirm=True,
                import_artifacts=import_artifacts,
            ))
        except Exception as exc:
            reports.append({"client": client, "ok": False, "error": str(exc)})
    return {"ok": all(r.get("ok") for r in reports), "preview": False, "selected": selected, "reports": reports}


def repair_client(
    client: str,
    *,
    project_dir: os.PathLike | str,
    project_id: str,
    db_path: Path,
    store=None,
    dry_run: bool = False,
    confirm: bool = True,
    import_artifacts: bool = True,
) -> Dict[str, Any]:
    return integrate_client(
        client, project_dir=project_dir, project_id=project_id, db_path=db_path,
        store=store, dry_run=dry_run, confirm=confirm, import_artifacts=import_artifacts,
    )


def universal_integration_contract() -> Dict[str, Any]:
    """Describe adapter contract and capability levels for docs/diagnostics."""
    return {
        "version": 1,
        "capability_levels": CAPABILITY_LEVELS,
        "operations": [
            "discover", "status", "doctor", "connect", "disconnect", "repair",
            "begin_task", "assess_work", "record_outcome", "assess_change_impact",
            "recommend_verification", "assess_completion", "create_handoff", "restore_session",
        ],
        "clients": {
            k: {
                "label": v["label"],
                "capabilities": v.get("capabilities") or [],
                "auto_configurable": bool(v.get("auto_configurable")),
                "hooks": v.get("hooks"),
                "skills": bool(v.get("skills")),
            }
            for k, v in CLIENT_SPECS.items()
        },
        "note": "Fracktal remains independently usable; each adapter reports its real capability level.",
    }
