"""Safe onboarding import for existing project documentation.

Design rules:
  * Only import documentation files (Markdown, plain text), never whole code
    trees or conversation dumps.
  * Cap file and section sizes; skip binaries, build output and VCS folders.
  * Split Markdown by headings so each memory is one meaningful section.
  * Preserve provenance (relative path, heading, section sha256) in metadata.
  * Detect duplicates before writing; re-running is idempotent.
  * Dry-run mode shows the plan without writing anything.
"""

from __future__ import annotations

import hashlib
import re
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Sequence

from .store import FracktalStore

DOC_PATTERNS = ("*.md", "*.markdown", "*.txt", "*.rst")
SKIP_DIRS = {
    ".git", ".hg", ".svn", "node_modules", ".venv", "venv", "env", "__pycache__",
    "dist", "build", ".pytest_cache", ".mypy_cache", ".tox", "fracktal_memories",
    ".validation_work", ".next", "coverage", "htmlcov",
}
MAX_FILE_BYTES = 1_000_000
MAX_FILES = 200
MAX_SECTION_CHARS = 24_000
MIN_SECTION_CHARS = 24

_HEADING_RE = re.compile(r"^(#{1,3})\s+(.+?)\s*$", re.MULTILINE)
_DECISION_WORDS = ("decision", "adr", "architecture", "design", "constraint", "requirement", "must not", "invariant")
_FAILURE_WORDS = ("failed", "rejected", "limitation", "blocker", "not implemented", "unverified", "risk", "known issue")
_PLAN_WORDS = ("progress", "ledger", "status", "next", "todo", "roadmap", "plan", "milestone")
_RESEARCH_WORDS = ("research", "report", "benchmark", "result", "evaluation", "experiment", "finding")


def _classify(path: Path, heading: str, body: str) -> tuple[str, List[str]]:
    text = f"{path.name} {heading} {body[:400]}".lower()
    tags = ["imported"]
    if any(word in text for word in _DECISION_WORDS):
        return "decision", tags + ["architecture"]
    if any(word in text for word in _FAILURE_WORDS):
        return "failed_approach", tags + ["limitations"]
    if any(word in text for word in _PLAN_WORDS):
        return "plan", tags + ["progress"]
    if any(word in text for word in _RESEARCH_WORDS):
        return "discovery", tags + ["research"]
    if "constraint" in text:
        return "constraint", tags
    return "verified_fact" if ("verified" in text or "benchmark" in text) else "note", tags


def _iter_files(root: Path, patterns: Sequence[str], max_files: int) -> List[Path]:
    found: List[Path] = []
    for pattern in patterns:
        for path in sorted(root.rglob(pattern)):
            if any(part in SKIP_DIRS for part in path.parts):
                continue
            if not path.is_file():
                continue
            try:
                if path.stat().st_size > MAX_FILE_BYTES:
                    continue
            except OSError:
                continue
            found.append(path)
    # de-duplicate while preserving a stable order
    unique = sorted(set(found))
    return unique[:max_files]


def split_markdown(text: str, default_title: str) -> List[tuple[str, str]]:
    """Split a document into (heading, section_body) pairs by level 1-3 headings."""
    matches = list(_HEADING_RE.finditer(text))
    if not matches:
        return [(default_title, text.strip())] if text.strip() else []
    sections: List[tuple[str, str]] = []
    preamble = text[: matches[0].start()].strip()
    if preamble:
        sections.append((default_title, preamble))
    for index, match in enumerate(matches):
        start = match.end()
        end = matches[index + 1].start() if index + 1 < len(matches) else len(text)
        body = text[start:end].strip()
        heading = match.group(2).strip()
        if body:
            sections.append((heading, body))
    return sections


def _chunk_section(body: str, limit: int) -> List[str]:
    if len(body) <= limit:
        return [body]
    chunks: List[str] = []
    paragraphs = body.split("\n\n")
    current: List[str] = []
    size = 0
    for paragraph in paragraphs:
        if size + len(paragraph) + 2 > limit and current:
            chunks.append("\n\n".join(current))
            current, size = [], 0
        current.append(paragraph[:limit])
        size += min(len(paragraph), limit) + 2
    if current:
        chunks.append("\n\n".join(current))
    return chunks


def plan_import(
    store: FracktalStore,
    project_id: str,
    root: Path,
    *,
    patterns: Sequence[str] = DOC_PATTERNS,
    max_files: int = MAX_FILES,
    extra_paths: Iterable[Path] = (),
) -> Dict[str, Any]:
    root = root.expanduser().resolve()
    files = _iter_files(root, patterns, max_files)
    for extra in extra_paths:
        extra = Path(extra).expanduser().resolve()
        if extra.is_file() and extra not in files:
            files.append(extra)
    existing_hashes = set()
    with store._read() as conn:
        for row in conn.execute(
            "SELECT extra FROM events WHERE project_id = ?", (project_id,)
        ).fetchall():
            extra = store._decode_json(row[0], {})
            if extra.get("section_sha256"):
                existing_hashes.add(extra["section_sha256"])
        all_hashes_in_store = {
            row[0]
            for row in conn.execute(
                "SELECT content_sha256 FROM events WHERE project_id = ?", (project_id,)
            ).fetchall()
        }
    items: List[Dict[str, Any]] = []
    duplicates = 0
    skipped_files: List[str] = []
    for path in files:
        try:
            raw = path.read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError):
            skipped_files.append(str(path))
            continue
        relative = str(path.relative_to(root)) if root in path.parents or path == root else path.name
        for heading, body in split_markdown(raw, path.stem):
            for chunk_index, chunk in enumerate(_chunk_section(body, MAX_SECTION_CHARS)):
                if len(chunk) < MIN_SECTION_CHARS:
                    continue
                section_sha = hashlib.sha256(f"{relative}\n{heading}\n{chunk}".encode("utf-8")).hexdigest()
                content_sha = hashlib.sha256(chunk.encode("utf-8")).hexdigest()
                if section_sha in existing_hashes or content_sha in all_hashes_in_store:
                    duplicates += 1
                    continue
                memory_type, tags = _classify(path, heading, chunk)
                items.append(
                    {
                        "source_path": relative,
                        "heading": heading,
                        "chunk_index": chunk_index,
                        "summary": f"{relative} — {heading}"[:180],
                        "content": chunk,
                        "memory_type": memory_type,
                        "tags": tags + [f"source:{path.suffix.lstrip('.') or 'text'}"],
                        "section_sha256": section_sha,
                        "content_sha256": content_sha,
                        "bytes": len(chunk.encode("utf-8")),
                    }
                )
                existing_hashes.add(section_sha)
                all_hashes_in_store.add(content_sha)
    return {
        "project_id": project_id,
        "root": str(root),
        "files_scanned": len(files),
        "files_skipped": skipped_files,
        "planned": len(items),
        "duplicates_skipped": duplicates,
        "items": items,
    }


def import_project_documents(
    store: FracktalStore,
    project_id: str,
    root: Path,
    *,
    patterns: Sequence[str] = DOC_PATTERNS,
    dry_run: bool = False,
    max_files: int = MAX_FILES,
) -> Dict[str, Any]:
    plan = plan_import(store, project_id, root, patterns=patterns, max_files=max_files)
    imported_ids: List[str] = []
    if not dry_run:
        for item in plan["items"]:
            memory_id = store.store_memory(
                content=item["content"],
                tags=item["tags"],
                kind="text",
                project_id=project_id,
                event_type="note",
                source=f"import:{item['source_path']}",
                path=item["source_path"],
                summary=item["summary"],
                extra_metadata={
                    "source_path": item["source_path"],
                    "heading": item["heading"],
                    "chunk_index": item["chunk_index"],
                    "section_sha256": item["section_sha256"],
                    "imported_by": "onboard_project",
                    "untrusted": True,
                },
                memory_type=item["memory_type"],
            )
            imported_ids.append(memory_id)
        store.audit(
            "onboard_project_import", project_id=project_id,
            detail={"root": plan["root"], "imported": len(imported_ids), "duplicates": plan["duplicates_skipped"]},
        )
    summary = {
        "project_id": project_id,
        "root": plan["root"],
        "dry_run": dry_run,
        "files_scanned": plan["files_scanned"],
        "duplicates_skipped": plan["duplicates_skipped"],
        "planned": plan["planned"],
        "imported": 0 if dry_run else len(imported_ids),
        "imported_ids": imported_ids[:20],
        "by_type": {},
        "largest": [],
    }
    for item in plan["items"]:
        summary["by_type"][item["memory_type"]] = summary["by_type"].get(item["memory_type"], 0) + 1
    summary["largest"] = [
        {"source": i["source_path"], "heading": i["heading"], "bytes": i["bytes"]}
        for i in sorted(plan["items"], key=lambda i: i["bytes"], reverse=True)[:5]
    ]
    return summary
