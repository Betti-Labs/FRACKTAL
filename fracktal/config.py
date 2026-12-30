"""Local configuration for Fracktal (``~/.fracktal/config.json``).

Environment variables still win for the database location
(``FRACKTAL_DB`` / ``FRACKTAL_STORAGE_DIR``). Everything in this file is
optional: a missing or partial config file merges over the defaults.
"""

from __future__ import annotations

import copy
import json
import os
import tempfile
import time
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from .store import default_db_path

CONFIG_VERSION = 1

DEFAULT_CONFIG: Dict[str, Any] = {
    "version": CONFIG_VERSION,
    "storage": {
        "db_path": None,
        "backup_dir": None,
        "backup_keep": 7,
        "backup_on_upgrade": True,
    },
    "compression": {
        "auto_compact": False,
        "level": 3,
        "use_repair": True,
        "use_templates": True,
        "adaptive": True,
    },
    "retention": {
        "archive_noise_days": 90,
        "archive_low_importance_days": 180,
        "min_importance_keep": 0.35,
        "stale_decision_days": 90,
        "stale_question_days": 30,
        "protect_types": [
            "decision",
            "checkpoint",
            "constraint",
            "verified_fact",
            "failed_approach",
            "plan",
            "error_resolution",
        ],
    },
    "context": {
        "token_budget": 1500,
        "builder": "fractal",
        "wrap_untrusted": True,
    },
    "agent_permissions": {
        "allowed_projects": ["*"],
        "read_only": False,
        "allow_delete": False,
    },
    "projects": {},
    "identity": {
        "isolate_branches": False,
    },
    "desktop": {
        "host": "127.0.0.1",
        "port": 8787,
    },
}


def config_dir() -> Path:
    override = os.getenv("FRACKTAL_HOME")
    return Path(override).expanduser() if override else Path.home() / ".fracktal"


def config_path() -> Path:
    return config_dir() / "config.json"


def _deep_merge(base: Dict[str, Any], override: Dict[str, Any]) -> Dict[str, Any]:
    merged = copy.deepcopy(base)
    for key, value in (override or {}).items():
        if isinstance(value, dict) and isinstance(merged.get(key), dict):
            merged[key] = _deep_merge(merged[key], value)
        else:
            merged[key] = value
    return merged


def load_config(path: Optional[os.PathLike | str] = None) -> Dict[str, Any]:
    target = Path(path).expanduser() if path else config_path()
    data: Dict[str, Any] = {}
    if target.exists():
        try:
            loaded = json.loads(target.read_text(encoding="utf-8"))
            if isinstance(loaded, dict):
                data = loaded
        except (OSError, ValueError):
            data = {}
    return _deep_merge(DEFAULT_CONFIG, data)


def validate_config(config: Dict[str, Any]) -> List[str]:
    """Return a list of human-readable problems (empty when valid)."""
    problems: List[str] = []
    if not isinstance(config, dict):
        return ["config is not a JSON object"]
    for section in ("storage", "compression", "retention", "context", "agent_permissions", "projects", "identity", "desktop"):
        if section in config and not isinstance(config[section], dict):
            problems.append(f"'{section}' must be an object")
    identity_cfg = config.get("identity") or {}
    if "isolate_branches" in identity_cfg and not isinstance(identity_cfg.get("isolate_branches"), bool):
        problems.append("identity.isolate_branches must be true or false")
    compression = config.get("compression") or {}
    level = compression.get("level", 3)
    if not isinstance(level, int) or not 1 <= level <= 22:
        problems.append("compression.level must be an integer between 1 and 22")
    context = config.get("context") or {}
    budget = context.get("token_budget", 1500)
    if not isinstance(budget, int) or not 100 <= budget <= 100_000:
        problems.append("context.token_budget must be an integer between 100 and 100000")
    retention = config.get("retention") or {}
    for key in ("archive_noise_days", "archive_low_importance_days", "stale_decision_days", "stale_question_days"):
        value = retention.get(key)
        if value is not None and (not isinstance(value, (int, float)) or value < 0):
            problems.append(f"retention.{key} must be a non-negative number")
    min_keep = retention.get("min_importance_keep", 0.35)
    if not isinstance(min_keep, (int, float)) or not 0 <= min_keep <= 1:
        problems.append("retention.min_importance_keep must be between 0 and 1")
    perms = config.get("agent_permissions") or {}
    allowed = perms.get("allowed_projects", ["*"])
    if not isinstance(allowed, list) or not all(isinstance(p, str) for p in allowed):
        problems.append("agent_permissions.allowed_projects must be a list of strings")
    desktop = config.get("desktop") or {}
    host = desktop.get("host", "127.0.0.1")
    if host not in {"127.0.0.1", "localhost", "::1"}:
        problems.append("desktop.host must stay on loopback (127.0.0.1, localhost or ::1)")
    port = desktop.get("port", 8787)
    if not isinstance(port, int) or not 1024 <= port <= 65535:
        problems.append("desktop.port must be between 1024 and 65535")
    return problems


def save_config(config: Dict[str, Any], path: Optional[os.PathLike | str] = None) -> Path:
    target = Path(path).expanduser() if path else config_path()
    target.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(prefix="config.", suffix=".tmp", dir=str(target.parent))
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            json.dump(config, handle, indent=2, sort_keys=False)
            handle.write("\n")
        os.replace(tmp_name, target)
    finally:
        if os.path.exists(tmp_name):
            os.unlink(tmp_name)
    return target


def update_config(patch: Dict[str, Any], path: Optional[os.PathLike | str] = None) -> Dict[str, Any]:
    current = load_config(path)
    merged = _deep_merge(current, patch)
    problems = validate_config(merged)
    if problems:
        raise ValueError("; ".join(problems))
    save_config(merged, path)
    return merged


def resolve_db_path(config: Optional[Dict[str, Any]] = None, explicit: Optional[str] = None) -> Path:
    if explicit:
        return Path(explicit).expanduser()
    if os.getenv("FRACKTAL_DB"):
        return Path(os.environ["FRACKTAL_DB"]).expanduser()
    cfg = config if config is not None else load_config()
    configured = (cfg.get("storage") or {}).get("db_path")
    if configured:
        return Path(configured).expanduser()
    return default_db_path()


def backup_dir(config: Optional[Dict[str, Any]] = None) -> Path:
    cfg = config if config is not None else load_config()
    configured = (cfg.get("storage") or {}).get("backup_dir")
    if configured:
        return Path(configured).expanduser()
    return config_dir() / "backups"


def project_for_path(cwd: os.PathLike | str, config: Optional[Dict[str, Any]] = None) -> Optional[str]:
    """Return the configured project id for a directory (exact or parent match)."""
    cfg = config if config is not None else load_config()
    projects = cfg.get("projects") or {}
    candidate = Path(cwd).expanduser().resolve()
    for key in sorted(projects, key=len, reverse=True):
        try:
            project_path = Path(key).expanduser().resolve()
        except OSError:
            continue
        if candidate == project_path or project_path in candidate.parents:
            return projects[key]
    return None


def default_project_id(cwd: Optional[os.PathLike | str] = None) -> str:
    folder = Path(cwd or Path.cwd()).expanduser().resolve().name
    cleaned = "".join(ch if ch.isalnum() or ch in "-_." else "-" for ch in folder).strip("-.")
    return cleaned or "default"


def check_permission(config: Dict[str, Any], project_id: Optional[str], action: str) -> Tuple[bool, str]:
    """Check agent permissions for an MCP action ('read', 'write', 'delete')."""
    perms = config.get("agent_permissions") or {}
    allowed = perms.get("allowed_projects") or ["*"]
    if "*" not in allowed:
        if project_id is None:
            return False, "project_id is required when agent_permissions.allowed_projects is restricted."
        if project_id not in allowed:
            return False, f"Project '{project_id}' is not in agent_permissions.allowed_projects."
    if action == "write" and perms.get("read_only"):
        return False, "Agent permissions are read-only (agent_permissions.read_only=true)."
    if action == "delete" and not perms.get("allow_delete", False):
        return False, "Deletion is disabled (agent_permissions.allow_delete=false)."
    return True, ""


def prune_backups(directory: Path, keep: int = 7) -> List[Path]:
    """Keep the newest ``keep`` Fracktal backup files, return removed paths.

    Only files named by Fracktal (pre-upgrade-*, manual-*, auto-*) are pruned;
    unrelated files in a user-chosen backup folder are never touched.
    """
    if not directory.exists():
        return []
    import re

    name_re = re.compile(r"^(pre-upgrade|manual|auto)-.*\.sqlite$")
    files = sorted(
        [p for p in directory.iterdir() if p.is_file() and name_re.match(p.name)],
        key=lambda p: p.stat().st_mtime, reverse=True,
    )
    removed = []
    for old in files[keep:]:
        try:
            old.unlink()
            removed.append(old)
        except OSError:
            pass
    return removed


def write_upgrade_backup(db_path: Path, config: Optional[Dict[str, Any]] = None) -> Optional[Path]:
    """Copy a consistent SQLite backup before an upgrade; returns the new file."""
    if not db_path.exists():
        return None
    directory = backup_dir(config)
    directory.mkdir(parents=True, exist_ok=True)
    stamp = time.strftime("%Y%m%d-%H%M%S", time.gmtime())
    target = directory / f"pre-upgrade-{stamp}.sqlite"
    import sqlite3

    with sqlite3.connect(str(db_path)) as src:
        with sqlite3.connect(str(target)) as dest:
            src.backup(dest)
    keep = int(((config or load_config()).get("storage") or {}).get("backup_keep", 7))
    prune_backups(directory, keep=max(1, keep))
    return target
