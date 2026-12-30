"""Universal project identity for Fracktal.

Resolves a workspace to a stable project id using explicit user mappings first,
then Git repository identity (canonical remote or common git directory + root
commit), then the folder name for non-Git or creative projects.

Branch-specific state can be isolated with ``branch_project_id`` so an
experimental branch does not invalidate stable-branch evidence.
"""

from __future__ import annotations

import hashlib
import os
import re
import subprocess
from pathlib import Path
from typing import Any, Dict, Optional

from .config import load_config, save_config


def _git(root: Path, args: list[str]) -> Optional[str]:
    try:
        proc = subprocess.run(
            ["git", "-C", str(root), *args],
            capture_output=True, text=True, timeout=5, check=False,
        )
    except (OSError, subprocess.TimeoutExpired):
        return None
    if proc.returncode != 0:
        return None
    return proc.stdout.strip() or None


def normalize_remote(url: str) -> str:
    """Normalize HTTPS, SSH and scp-style Git remotes to host/owner/repo."""
    value = url.strip()
    if not value:
        return ""
    value = re.sub(r"^[a-zA-Z][a-zA-Z0-9+.-]*://", "", value)
    value = re.sub(r"^[^@]+@", "", value)
    value = value.replace(":", "/", 1) if ":" in value and "/" not in value.split(":", 1)[0] else value
    value = value.rstrip("/")
    if value.endswith(".git"):
        value = value[:-4]
    parts = [p for p in value.split("/") if p]
    if len(parts) >= 3:
        return "/".join(parts[:3]).lower()
    return value.lower()


def _clean_project_id(value: str) -> str:
    cleaned = "".join(ch if ch.isalnum() or ch in "-_." else "-" for ch in value).strip("-.")
    return cleaned or "default"


def resolve_project_identity(
    root: os.PathLike | str,
    *,
    explicit_id: Optional[str] = None,
    isolate_branch: bool = False,
    config: Optional[Dict[str, Any]] = None,
    home: Optional[os.PathLike | str] = None,
) -> Dict[str, Any]:
    """Return stable project identity for a workspace."""
    path = Path(root).expanduser().resolve()
    cfg = config if config is not None else load_config()
    warnings = []
    if not path.exists():
        return {
            "exists": False, "root": str(path), "project_id": explicit_id or _clean_project_id(path.name),
            "stable_id": None, "branch": None, "branch_project_id": None,
            "is_git": False, "warnings": [f"Path does not exist: {path}"],
        }
    toplevel = _git(path, ["rev-parse", "--show-toplevel"])
    common_dir = _git(path, ["rev-parse", "--git-common-dir"])
    branch = _git(path, ["rev-parse", "--abbrev-ref", "HEAD"])
    remote = _git(path, ["remote", "get-url", "origin"])
    root_commit = _git(path, ["rev-list", "--max-parents=0", "HEAD"])
    is_git = bool(toplevel)
    repo_name = Path(toplevel).name if toplevel else path.name
    normalized_remote = normalize_remote(remote) if remote else ""
    canonical_remote = normalized_remote or None
    if is_git and common_dir:
        common_path = Path(common_dir)
        if not common_path.is_absolute():
            common_path = (Path(toplevel) / common_path).resolve()
        repo_anchor = str(common_path).lower() if os.name == "nt" else str(common_path)
    else:
        repo_anchor = str(path).lower() if os.name == "nt" else str(path)
    stable_source = canonical_remote or f"{repo_anchor}|{root_commit or ''}"
    stable_id = hashlib.sha256(stable_source.encode("utf-8")).hexdigest()[:24]
    if branch == "HEAD":
        warnings.append("Detached HEAD: branch-specific state cannot be named.")
        branch = root_commit[:12] if root_commit else "detached"

    # Explicit mappings: config projects (existing) and identity_mappings.
    project_id = explicit_id
    mappings_used = []
    if not project_id:
        projects = cfg.get("projects") or {}
        for key in sorted(projects, key=len, reverse=True):
            try:
                mapped_path = Path(key).expanduser().resolve()
            except OSError:
                continue
            if path == mapped_path or mapped_path in path.parents or (toplevel and Path(toplevel).resolve() == mapped_path):
                project_id = str(projects[key])
                mappings_used.append({"source": "config.projects", "path": str(mapped_path)})
                break
    if not project_id:
        identity_map = cfg.get("identity_mappings") or {}
        for key in (canonical_remote, stable_id, repo_name):
            if key and key in identity_map:
                project_id = str(identity_map[key])
                mappings_used.append({"source": "config.identity_mappings", "key": key})
                break
    if not project_id:
        project_id = _clean_project_id(repo_name)
    project_id = _clean_project_id(project_id) if not explicit_id else explicit_id

    branch_clean = _clean_project_id(branch or "detached")
    branch_project_id = f"{project_id}::{branch_clean}" if isolate_branch else project_id
    worktrees = _git(path, ["worktree", "list", "--porcelain"])
    worktree_count = worktrees.count("worktree ") if worktrees else 1
    if is_git and worktree_count > 1:
        warnings.append("Multiple Git worktrees share this repository identity.")
    return {
        "exists": True,
        "root": str(path),
        "git_toplevel": toplevel,
        "git_common_dir": common_dir,
        "project_id": project_id,
        "branch_project_id": branch_project_id,
        "stable_id": stable_id,
        "stable_source": canonical_remote or ("git-common-dir+root-commit" if is_git else "canonical-path"),
        "branch": branch,
        "isolate_branch": isolate_branch,
        "is_git": is_git,
        "remote": remote,
        "canonical_remote": canonical_remote,
        "root_commit": root_commit,
        "repo_name": repo_name,
        "worktree_count": worktree_count,
        "mappings_used": mappings_used,
        "warnings": warnings,
        "note": (
            "Same repository/worktree resolves to the same stable_id. Use "
            "isolate_branch=true or branch_project_id for branch-local evidence."
        ),
    }


def register_identity_mapping(
    root: os.PathLike | str,
    project_id: str,
    *,
    scope: str = "path",
    config_path: Optional[os.PathLike | str] = None,
) -> Dict[str, Any]:
    """Persist a user-approved mapping without touching other projects."""
    path = Path(root).expanduser().resolve()
    cfg = load_config(config_path)
    if scope == "remote":
        identity = resolve_project_identity(path, config=cfg)
        key = identity.get("canonical_remote") or identity.get("stable_id")
        if not key:
            raise ValueError("No Git remote or stable id to map for this path")
        cfg.setdefault("identity_mappings", {})[key] = project_id
    else:
        cfg.setdefault("projects", {})[str(path)] = project_id
    save_config(cfg, config_path)
    return resolve_project_identity(path, explicit_id=project_id, config=cfg)


def identity_diagnostics(
    mapping: Dict[str, Any],
) -> Dict[str, Any]:
    problems = list(mapping.get("warnings") or [])
    if not mapping.get("exists"):
        problems.append("Workspace path does not exist.")
    return {
        "ok": not problems,
        "project_id": mapping.get("project_id"),
        "stable_id": mapping.get("stable_id"),
        "branch": mapping.get("branch"),
        "branch_project_id": mapping.get("branch_project_id"),
        "mappings_used": mapping.get("mappings_used") or [],
        "problems": problems,
        "identity": mapping,
    }
