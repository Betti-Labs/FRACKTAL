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


def _iter_artifacts(aiwg_dir: Path) -> Iterable[Path]:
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
    for path in _iter_artifacts(directory):
        rel = path.relative_to(directory).as_posix()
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
        tags = ["aiwg"] + [part for part in Path(rel).parts[:-1]]
        store.store_memory(
            content=content,
            tags=tags,
            session_id=session_id,
            kind="document",
            project_id=project_id,
            event_type="artifact",
            source="aiwg",
            path=rel,
            summary=f"AIWG artifact: {rel}",
            extra_metadata={"aiwg_path": rel, "aiwg_sha256": digest},
            agent_id=agent_id,
        )
        imported.append(rel)
    missing = [rel for rel in existing if rel not in seen]
    return {
        "aiwg_dir": str(directory),
        "imported": imported,
        "skipped": skipped,
        "missing_since_last_import": missing,
        "total_scanned": len(seen),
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
        for path in _iter_artifacts(directory):
            rel = path.relative_to(directory).as_posix()
            try:
                current[rel] = sha256_text(path.read_text(encoding="utf-8", errors="replace"))
            except OSError:
                continue
    unchanged = sum(1 for rel, digest in current.items() if existing.get(rel, {}).get("sha256") == digest)
    changed = [rel for rel, digest in current.items() if rel in existing and existing[rel].get("sha256") != digest]
    new = [rel for rel in current if rel not in existing]
    missing = [rel for rel in existing if rel not in current]
    return {
        "aiwg_dir": str(directory),
        "exists": directory.is_dir(),
        "files": len(current),
        "imported": len(existing),
        "unchanged": unchanged,
        "changed": changed,
        "new": new,
        "missing": missing,
    }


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
