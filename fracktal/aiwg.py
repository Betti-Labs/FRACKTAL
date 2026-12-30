"""Optional AIWG interoperability.

AIWG (https://github.com/jmagly/aiwg) manages agent workflows and project
governance. Its durable project artifacts live in a ``.aiwg/`` directory.
FRACKTAL stores compressed, verifiable memory and builds bounded context
packs. This module connects the two without importing or installing AIWG:

* ``import_aiwg`` reads ``.aiwg/`` markdown/JSON files into the FRACKTAL store
  as verified artifacts, so they can be searched and packed with context.
* ``export_context`` writes a FRACKTAL working-set snapshot to
  ``.aiwg/fracktal/working-set.md`` for AIWG workflows to read.
* ``status`` reports which artifacts are imported, changed or missing.

AIWG stays the owner of workflow documents and governance. FRACKTAL never
modifies an existing AIWG artifact; it only reads ``.aiwg/`` and writes inside
``.aiwg/fracktal/``.
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import time
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional

from .codec import sha256_text
from .store import FracktalStore

TRACKED_SUFFIXES = {".md", ".markdown", ".txt", ".json", ".yaml", ".yml", ".rst"}
# Real `aiwg init` writes extensionless config files such as .aiwg/aiwg.config.
TRACKED_NAMES = {"aiwg.config", "storage.config"}
MAX_ARTIFACT_BYTES = 5 * 1024 * 1024
EXPORT_SUBDIR = "fracktal"


def discover_aiwg(root: Path | str) -> Optional[Path]:
    """Return the nearest ``.aiwg`` directory at or above ``root``."""
    current = Path(root).expanduser().resolve()
    for candidate in (current, *current.parents):
        aiwg_dir = candidate / ".aiwg"
        if aiwg_dir.is_dir():
            return aiwg_dir
    return None


ROOT_INSTRUCTION_FILES = ("AIWG.md", "WORKSPACE.md")


def _iter_artifact_paths(aiwg_dir: Path) -> Iterable[tuple[str, Path]]:
    """Yield (stable relative id, path) for .aiwg artifacts and root instructions.

    Root AIWG.md/WORKSPACE.md are read-only project instructions owned by the
    project/AIWG, not by Fracktal. They get a project-root/ prefix so their
    identity cannot collide with files inside .aiwg/.
    """
    for path in sorted(aiwg_dir.rglob("*")):
        if not path.is_file():
            continue
        rel = path.relative_to(aiwg_dir)
        # Never re-import our own export directory.
        if rel.parts and rel.parts[0] == EXPORT_SUBDIR:
            continue
        if path.suffix.lower() not in TRACKED_SUFFIXES and path.name not in TRACKED_NAMES:
            continue
        if path.stat().st_size > MAX_ARTIFACT_BYTES:
            continue
        yield rel.as_posix(), path
    project_root = aiwg_dir.parent
    for name in ROOT_INSTRUCTION_FILES:
        candidate = project_root / name
        if candidate.is_file() and candidate.stat().st_size <= MAX_ARTIFACT_BYTES:
            yield f"project-root/{name}", candidate


def _iter_artifacts(aiwg_dir: Path) -> Iterable[Path]:
    for _rel, path in _iter_artifact_paths(aiwg_dir):
        yield path


def _imported_index(store: FracktalStore, project_id: str) -> Dict[str, Dict[str, Any]]:
    index: Dict[str, Dict[str, Any]] = {}
    for event in store.list_events(project_id=project_id, event_type="artifact", limit=100000):
        meta = event.get("metadata", {})
        if meta.get("source") != "aiwg":
            continue
        path = meta.get("path")
        # Events are newest first: keep the first (latest) record per path.
        if path and path not in index:
            index[path] = {
                "id": event["id"],
                "sha256": (meta.get("extra") or {}).get("aiwg_sha256"),
            }
    return index


def import_aiwg(
    store: FracktalStore,
    project_id: str,
    aiwg_dir: Path | str,
    session_id: Optional[str] = None,
    agent_id: Optional[str] = None,
) -> Dict[str, Any]:
    """Import new or changed ``.aiwg/`` artifacts into the store.

    Unchanged files (same path and SHA-256) are skipped, so repeated runs are
    cheap. Existing AIWG files are only read, never modified.
    """
    directory = Path(aiwg_dir).expanduser()
    if not directory.is_dir():
        return {
            "aiwg_dir": str(directory),
            "error": "AIWG directory not found",
            "imported": [],
            "skipped": 0,
            "missing": [],
        }
    existing = _imported_index(store, project_id)
    imported: List[str] = []
    skipped = 0
    seen: set = set()
    for rel, path in _iter_artifact_paths(directory):
        seen.add(rel)
        try:
            content = path.read_text(encoding="utf-8", errors="replace")
        except OSError:
            continue
        digest = sha256_text(content)
        before = existing.get(rel)
        if before and before.get("sha256") == digest:
            skipped += 1
            continue
        is_root = rel.startswith("project-root/")
        tags = ["aiwg", "root-instruction" if is_root else "artifact"] + [part for part in Path(rel).parts[:-1]]
        owner = "aiwg-root-instructions" if is_root else "aiwg"
        store.store_memory(
            content=content,
            tags=tags,
            session_id=session_id,
            kind="document",
            project_id=project_id,
            event_type="artifact",
            source="aiwg",
            path=rel,
            summary=f"AIWG {'root instruction' if is_root else 'artifact'}: {rel}",
            extra_metadata={
                "aiwg_path": rel, "aiwg_sha256": digest, "owner": owner,
                "ownership": "read-only imported project state; AIWG/project owns the source file",
                "revision": digest[:16],
            },
            agent_id=agent_id,
        )
        imported.append(rel)
    missing = [rel for rel in existing if rel not in seen]
    current_hashes: Dict[str, str] = {}
    for rel, path in _iter_artifact_paths(directory):
        try:
            current_hashes[rel] = sha256_text(path.read_text(encoding="utf-8", errors="replace"))
        except OSError:
            continue
    renamed = []
    for old_rel in missing:
        old_sha = (existing.get(old_rel) or {}).get("sha256")
        for new_rel, new_sha in current_hashes.items():
            if new_rel in existing:
                continue
            if old_sha and old_sha == new_sha:
                renamed.append({"from": old_rel, "to": new_rel})
                break
    deleted = [old for old in missing if old not in {r["from"] for r in renamed}]
    return {
        "aiwg_dir": str(directory),
        "imported": imported,
        "skipped": skipped,
        "missing_since_last_import": missing,
        "renamed": renamed,
        "deleted": deleted,
        "root_instructions": [rel for rel in seen if rel.startswith("project-root/")],
        "total_scanned": len(seen),
        "pending_new": sorted(r for r in current_hashes if r not in existing),
    }


def status(
    store: FracktalStore,
    project_id: str,
    aiwg_dir: Path | str,
) -> Dict[str, Any]:
    directory = Path(aiwg_dir).expanduser()
    existing = _imported_index(store, project_id)
    current: Dict[str, str] = {}
    if directory.is_dir():
        for rel, path in _iter_artifact_paths(directory):
            try:
                current[rel] = sha256_text(path.read_text(encoding="utf-8", errors="replace"))
            except OSError:
                continue
    unchanged = sum(1 for rel, digest in current.items() if existing.get(rel, {}).get("sha256") == digest)
    changed = [rel for rel, digest in current.items() if rel in existing and existing[rel].get("sha256") != digest]
    new = [rel for rel in current if rel not in existing]
    missing = [rel for rel in existing if rel not in current]
    renamed = []
    remaining_missing = []
    for old_rel in missing:
        old_sha = (existing.get(old_rel) or {}).get("sha256")
        match = next((rel for rel in new if old_sha and current.get(rel) == old_sha), None)
        if match:
            renamed.append({"from": old_rel, "to": match})
        else:
            remaining_missing.append(old_rel)
    return {
        "aiwg_dir": str(directory),
        "exists": directory.is_dir(),
        "files": len(current),
        "imported": len(existing),
        "unchanged": unchanged,
        "changed": changed,
        "new": new,
        "missing": remaining_missing,
        "deleted": remaining_missing,
        "renamed": renamed,
        "root_instructions_tracked": [rel for rel in current if rel.startswith("project-root/")],
        "ownership": "AIWG owns .aiwg artifacts and root AIWG.md/WORKSPACE.md; Fracktal imports read-only copies and writes only .aiwg/fracktal/",
    }


INTEGRATION_FILE = "integration.json"


def _package_version_near(executable: Path) -> Optional[Dict[str, str]]:
    candidates = [
        executable.parent / "node_modules" / "aiwg" / "package.json",
        executable.parent / ".." / "node_modules" / "aiwg" / "package.json",
        executable.parent / ".." / "lib" / "node_modules" / "aiwg" / "package.json",
    ]
    try:
        real = executable.resolve()
        candidates.extend([
            real.parent / "node_modules" / "aiwg" / "package.json",
            real.parent / ".." / "node_modules" / "aiwg" / "package.json",
        ])
    except OSError:
        pass
    for candidate in candidates:
        try:
            if candidate.is_file():
                data = json.loads(candidate.read_text(encoding="utf-8"))
                if data.get("name") == "aiwg" and data.get("version"):
                    return {
                        "version": str(data["version"]),
                        "name": str(data.get("name")),
                        "source": "package.json",
                        "package_path": str(candidate.parent),
                    }
        except (OSError, ValueError):
            continue
    return None


def _find_aiwg_executable() -> Optional[str]:
    """Find the AIWG launcher across Windows and POSIX install locations."""
    for name in ("aiwg", "aiwg.cmd", "aiwg.exe", "aiwg.ps1", "aiwg.bat"):
        found = shutil.which(name)
        if found and not found.lower().endswith(".ps1"):
            return found
    candidates: List[Path] = [
        Path.home() / ".npm-global" / "aiwg.cmd",
        Path.home() / ".npm-global" / "aiwg",
        Path.home() / ".local" / "bin" / "aiwg",
    ]
    appdata = os.getenv("APPDATA")
    if appdata:
        candidates.append(Path(appdata) / "npm" / "aiwg.cmd")
    localappdata = os.getenv("LOCALAPPDATA")
    if localappdata:
        candidates.append(Path(localappdata) / "npm" / "aiwg.cmd")
    for entry in (os.getenv("PATH") or "").split(os.pathsep):
        if not entry:
            continue
        base = Path(entry)
        candidates.extend([base / "aiwg", base / "aiwg.cmd", base / "aiwg.exe"])
    for candidate in candidates:
        try:
            if candidate.is_file():
                return str(candidate)
        except OSError:
            continue
    return None


def discover_installation() -> Dict[str, Any]:
    """Find an installed AIWG CLI and detect its version without modifying it."""
    executable = _find_aiwg_executable()
    if not executable:
        return {
            "installed": False,
            "executable": None,
            "version": None,
            "compatible": False,
            "source": None,
            "troubleshooting": "AIWG was not found on PATH. Install Node.js 18+ and run: npm install -g aiwg",
        }
    info: Dict[str, Any] = {
        "installed": True,
        "executable": executable,
        "version": None,
        "source": None,
        "compatible": False,
    }
    pkg = _package_version_near(Path(executable))
    if not pkg:
        # Common global npm layouts (npm-global / APPDATA npm).
        for base in (Path.home() / ".npm-global", Path.home() / ".local"):
            candidate = base / "node_modules" / "aiwg" / "package.json"
            if candidate.is_file():
                pkg = _package_version_near(base / "aiwg")
                if pkg:
                    break
    if pkg:
        info.update({"version": pkg["version"], "source": "package.json", "package_path": pkg["package_path"]})
    else:
        try:
            proc = subprocess.run(
                [executable, "--version"], capture_output=True, text=True, timeout=8, check=False
            )
            output = (proc.stdout or proc.stderr or "").strip()
            for line in output.splitlines():
                parts = line.split()
                if len(parts) >= 2 and parts[0].lower() == "aiwg":
                    info["version"] = parts[1]
                    info["source"] = "aiwg --version"
                    break
            if not info["version"] and output:
                info["version"] = output.splitlines()[0][:80]
                info["source"] = "aiwg --version (unparsed)"
        except (OSError, subprocess.TimeoutExpired):
            info["source"] = "version detection failed"
    version = info.get("version") or ""
    # Validated version family. Unknown versions are reported as unknown, not rejected.
    info["compatible"] = bool(version and version[0].isdigit())
    info["compatibility"] = (
        "validated" if version.startswith("2026.") else
        "unknown: adapter uses files in .aiwg/ only; test before production" if version else
        "unknown: version could not be read"
    )
    info["troubleshooting"] = None if info["compatible"] else "Run 'aiwg --version' and check the PATH entry."
    return info


def _integration_manifest_path(aiwg_dir: Path) -> Path:
    return aiwg_dir / EXPORT_SUBDIR / INTEGRATION_FILE


def integration_status(
    store: Optional[FracktalStore],
    project_id: str,
    project_dir: Path | str,
    aiwg_dir: Optional[Path | str] = None,
) -> Dict[str, Any]:
    """Report AIWG installation, project connection and artifact sync health."""
    root = Path(project_dir).expanduser().resolve()
    directory = Path(aiwg_dir).expanduser() if aiwg_dir else discover_aiwg(root)
    install = discover_installation()
    manifest_path = _integration_manifest_path(directory) if directory else None
    manifest = None
    if manifest_path and manifest_path.is_file():
        try:
            manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            manifest = None
    artifact_status = None
    if store is not None and directory and directory.is_dir():
        try:
            artifact_status = status(store, project_id, directory)
        except Exception as exc:  # pragma: no cover - defensive
            artifact_status = {"error": str(exc)}
    return {
        "aiwg_installation": install,
        "aiwg_dir": str(directory) if directory else None,
        "project_dir": str(root),
        "project_has_aiwg": bool(directory and directory.is_dir()),
        "connected": bool(manifest and manifest.get("enabled")),
        "manifest_path": str(manifest_path) if manifest_path else None,
        "manifest": manifest,
        "artifacts": artifact_status,
        "supported_capabilities": [
            "incremental artifact import",
            "project-root AIWG.md and WORKSPACE.md instruction import",
            "revision/hash change, rename and deletion status",
            "working-set export",
            "mission and capability context from Fracktal",
        ],
        "troubleshooting": [
            "No .aiwg directory: run 'aiwg init' in the project, then run 'fracktal integrate aiwg'.",
            "AIWG not installed: run 'npm install -g aiwg'.",
            "Remove integration: 'fracktal integrate aiwg --disable' removes only .aiwg/fracktal files.",
        ],
    }


def integrate(
    store: Optional[FracktalStore],
    project_id: str,
    project_dir: Path | str,
    aiwg_dir: Optional[Path | str] = None,
    dry_run: bool = False,
    import_artifacts: bool = True,
    export_working_set: bool = False,
    query: Optional[str] = None,
    token_budget: int = 1500,
) -> Dict[str, Any]:
    """Enable the optional AIWG integration inside ``.aiwg/fracktal/`` only.

    AIWG remains the owner of ``.aiwg/aiwg.config`` and all AIWG artifacts.
    This function never writes outside ``.aiwg/fracktal/``.
    """
    root = Path(project_dir).expanduser().resolve()
    directory = Path(aiwg_dir).expanduser() if aiwg_dir else discover_aiwg(root)
    install = discover_installation()
    if directory is None or not directory.is_dir():
        return {
            "ok": False,
            "error": "No .aiwg directory found for this project.",
            "hint": "Run 'aiwg init' in the project first, or pass --aiwg-dir.",
            "aiwg_installation": install,
            "modified_aiwg_files": [],
        }
    out_dir = directory / EXPORT_SUBDIR
    manifest_path = out_dir / INTEGRATION_FILE
    manifest = {
        "schema": 1,
        "enabled": True,
        "fracktal_integration": "aiwg",
        "project_id": project_id,
        "project_dir": str(root),
        "aiwg_dir": str(directory),
        "aiwg_version": install.get("version"),
        "aiwg_executable": install.get("executable"),
        "created_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "owned_paths": [str(manifest_path), str(out_dir / "working-set.md")],
        "owner": "fracktal",
    }
    result: Dict[str, Any] = {
        "ok": True,
        "dry_run": dry_run,
        "aiwg_installation": install,
        "aiwg_dir": str(directory),
        "manifest_path": str(manifest_path),
        "manifest": manifest,
        "modified_aiwg_files": [],
        "note": "Only files under .aiwg/fracktal/ are written. AIWG configuration is not changed.",
    }
    if dry_run:
        result["would_write"] = [str(manifest_path)]
        return result
    out_dir.mkdir(parents=True, exist_ok=True)
    manifest_path.write_text(json.dumps(manifest, indent=2, sort_keys=True), encoding="utf-8")
    written = [str(manifest_path)]
    if store is not None and import_artifacts:
        result["import"] = import_aiwg(store, project_id, directory)
    if store is not None and export_working_set:
        export = export_context(store, project_id, directory, query=query, token_budget=token_budget)
        result["export"] = export
        written.append(export["path"])
    result["written"] = written
    result["status"] = integration_status(store, project_id, root, directory)
    return result


def remove_integration(
    project_dir: Path | str,
    aiwg_dir: Optional[Path | str] = None,
) -> Dict[str, Any]:
    """Remove only integration files owned by Fracktal. Reversible and safe."""
    root = Path(project_dir).expanduser().resolve()
    directory = Path(aiwg_dir).expanduser() if aiwg_dir else discover_aiwg(root)
    if directory is None or not directory.is_dir():
        return {"ok": True, "removed": [], "note": "No .aiwg directory found."}
    out_dir = directory / EXPORT_SUBDIR
    removed: List[str] = []
    for name in (INTEGRATION_FILE, "working-set.md"):
        target = out_dir / name
        if target.is_file():
            target.unlink()
            removed.append(str(target))
    note = "Only Fracktal-owned files under .aiwg/fracktal/ were removed."
    if out_dir.is_dir():
        try:
            out_dir.rmdir()
            removed.append(str(out_dir))
        except OSError:
            note += " The directory has other files and was kept."
    return {"ok": True, "removed": removed, "aiwg_dir": str(directory), "note": note}


def export_context(
    store: FracktalStore,
    project_id: str,
    aiwg_dir: Path | str,
    query: Optional[str] = None,
    token_budget: int = 1500,
    session_id: Optional[str] = None,
    agent_id: Optional[str] = None,
) -> Dict[str, Any]:
    """Write a FRACKTAL working-set snapshot into ``.aiwg/fracktal/``."""
    directory = Path(aiwg_dir).expanduser() / EXPORT_SUBDIR
    directory.mkdir(parents=True, exist_ok=True)
    context = store.build_context(
        project_id,
        query=query,
        token_budget=token_budget,
        session_id=session_id,
        agent_id=agent_id,
    )
    decisions = store.list_decisions(project_id, include_superseded=False, limit=50)
    lines = [
        "<!-- Generated by FRACKTAL MCP. AIWG owns workflows; FRACKTAL owns memory. -->",
        f"# FRACKTAL working set: {project_id}",
        "",
        f"Generated: {time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime())}",
        f"Token budget: {context['budget_tokens']} (used ~{context['used_tokens']})",
        "",
        "## Decisions",
    ]
    if decisions:
        for decision in decisions:
            lines.append(
                f"- [{decision['status']}] {decision['title']} "
                f"(id: {decision['id']})"
            )
    else:
        lines.append("- (none)")
    lines += ["", "## Context", "", context["text"] or "(no context available)", ""]
    out_path = directory / "working-set.md"
    out_path.write_text("\n".join(lines), encoding="utf-8")
    return {
        "path": str(out_path),
        "project_id": project_id,
        "used_tokens": context["used_tokens"],
        "budget_tokens": context["budget_tokens"],
        "decisions": len(decisions),
    }
