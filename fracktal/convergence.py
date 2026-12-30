"""Phase 18: Development Convergence Engine.

This module gives Fracktal evidence-backed development state:

* persistent development mission and scope,
* a Verified Capability Registry backed by append-only evidence rows,
* dependency-aware evidence invalidation and incremental verification plans,
* Failed Approach Intelligence,
* deterministic development loop detection with advisory interventions,
* completion/release readiness assessment,
* a task-aware context compiler.

All operations are local and deterministic. No external model is called.
Evidence is never marked valid for changed inputs. When dependency information
is incomplete, the engine falls back to conservative revalidation.
"""

from __future__ import annotations

import copy
import difflib
import hashlib
import json
import re
import threading
import time
import uuid
from collections import Counter, defaultdict
from typing import Any, Dict, Iterable, List, Optional, Sequence, Tuple

from .codec import estimate_tokens

DEVELOPMENT_STATES = (
    "proposed",
    "planned",
    "in_progress",
    "implemented",
    "verified",
    "accepted",
    "completed",
    "blocked",
    "invalidated",
    "superseded",
    "rejected",
    "deferred",
)
EVIDENCE_REQUIRED_STATES = {"verified", "accepted", "completed"}
TERMINAL_GOOD_STATES = {"verified", "accepted", "completed"}
FAIL_RESULTS = {"failed", "failure", "error", "timeout", "blocked", "cancelled", "errored", "fail"}
PASS_RESULTS = {"passed", "pass", "ok", "success"}
STOPWORDS = {
    "the", "a", "an", "and", "or", "to", "of", "in", "on", "for", "with", "by",
    "is", "are", "was", "were", "be", "been", "it", "this", "that", "from",
    "as", "at", "into", "we", "i", "you", "our", "their", "then", "than",
    "should", "must", "can", "will", "would", "could", "have", "has", "had",
    "do", "does", "did", "not", "no", "yes", "using", "use", "via", "about",
}
TOKEN_RE = re.compile(r"[a-z0-9_./:-]+")

# Generation-scoped caches: writes bump Fracktal's write_generation, so cached
# intelligence cannot outlive the state it was built from.
_CONTEXT_CACHE: Dict[Any, Any] = {}
_CACHE_LOCK = threading.Lock()
_CACHE_LIMIT = 64


def _store_generation(store) -> int:
    try:
        return int(store.write_generation())
    except Exception:
        return -1


def clear_context_cache() -> None:
    with _CACHE_LOCK:
        _CONTEXT_CACHE.clear()


def _is_documentation_path(path: str) -> bool:
    """Only prose documentation is non-impacting. Root .txt config files such as
    requirements.txt/constraints.txt are NOT documentation and force fallback."""
    p = str(path or "").replace("\\", "/").lower()
    if not p:
        return False
    parts = p.split("/")
    in_docs_dir = parts[0] in {"docs", "doc", "documentation"} or "docs" in parts[:-1] or "documentation" in parts[:-1]
    if p.endswith((".md", ".markdown", ".rst", ".adoc")):
        return in_docs_dir or len(parts) == 1 or p.startswith(("docs/", "doc/"))
    if p.endswith(".txt"):
        name = parts[-1]
        if in_docs_dir:
            return True
        return len(parts) == 1 and name.startswith(("readme", "license", "licence", "changelog", "notice", "authors"))
    return False


def _criteria_context(store, project_id: str) -> Dict[str, Any]:
    mission = get_mission(store, project_id)
    ids, texts = set(), set()
    for i, c in enumerate(mission.get("acceptance_criteria") or []):
        ids.add(_criterion_id(c, i))
        text = _normalize_space(_criterion_text(c))
        if text:
            texts.add(text)
    return {"ids": ids, "texts": texts, "count": len(mission.get("acceptance_criteria") or [])}


def _criterion_matches(value: Any, criteria: Dict[str, Any]) -> bool:
    v = _normalize_space(value)
    if not v:
        return True
    return v in criteria["ids"] or v in criteria["texts"]


def _severity_for(kind: str, confidence: float, occurrences: int) -> str:
    if kind in {"repeated_audit_unchanged", "repeated_failed_approach"}:
        return "strong_evidence_of_repeated_work" if confidence >= 0.75 else "possible_redundant_work"
    if kind == "reopened_decision":
        return "potential_architectural_contradiction"
    if kind == "scope_expansion":
        return "potential_scope_expansion"
    if kind == "repeated_task":
        return "strong_evidence_of_repeated_work" if occurrences >= 4 else "possible_redundant_work"
    return "informational"


def _now() -> float:
    return time.time()


def _loads(value: Any, default: Any) -> Any:
    if isinstance(value, (dict, list)):
        return value
    if value is None or value == "":
        return default
    try:
        parsed = json.loads(value)
        return parsed if isinstance(parsed, type(default)) else default
    except (ValueError, TypeError):
        return default


def _dumps(value: Any) -> str:
    return json.dumps(value if value is not None else {}, sort_keys=True, default=str)


def _tokens(text: Any) -> List[str]:
    return [t for t in TOKEN_RE.findall(str(text or "").lower()) if t not in STOPWORDS and len(t) > 1]


def _token_set(text: Any) -> set:
    return set(_tokens(text))


def _jaccard(a: Iterable[str], b: Iterable[str]) -> float:
    sa, sb = set(a), set(b)
    if not sa and not sb:
        return 1.0
    if not sa or not sb:
        return 0.0
    return len(sa & sb) / len(sa | sb)


def _text_similarity(a: Any, b: Any) -> float:
    ta, tb = str(a or "").strip().lower(), str(b or "").strip().lower()
    if not ta or not tb:
        return 0.0
    j = _jaccard(_token_set(ta), _token_set(tb))
    seq = difflib.SequenceMatcher(None, ta, tb).ratio()
    return max(j, seq)


def _normalize_space(text: Any) -> str:
    return " ".join(str(text or "").strip().lower().split())


def _hash_inputs(files: Dict[str, Any], deps: Dict[str, Any], config: Dict[str, Any], env: Dict[str, Any]) -> str:
    from .codec import sha256_text

    return sha256_text(_dumps({"files": files or {}, "deps": deps or {}, "config": config or {}, "env": env or {}}))


# Evidence file digests accept exactly these documented forms:
#   * 64 hexadecimal characters (case-insensitive)
#   * the same 64 hexadecimal characters with a lowercase ``sha256:`` prefix
# Whitespace, other prefixes, wrong lengths and non-hex characters are rejected.
# Stored form is the normalized lowercase 64-character hexadecimal digest.
DIGEST_SPEC = "64 hexadecimal characters, optionally prefixed with 'sha256:'"
_HEX64_RE = re.compile(r"^[0-9a-fA-F]{64}$")


def validate_file_digest(value: Any, field: str = "digest") -> str:
    """Validate and normalize one file digest. Raises ValueError when malformed."""
    if not isinstance(value, str):
        raise ValueError(f"Malformed evidence digest for {field}: expected {DIGEST_SPEC}; got {type(value).__name__}")
    if any(ch.isspace() for ch in value):
        raise ValueError(f"Malformed evidence digest for {field}: whitespace is not allowed; expected {DIGEST_SPEC}")
    raw = value
    if raw[:7].lower() == "sha256:":
        raw = raw[7:]
    elif ":" in raw:
        raise ValueError(f"Malformed evidence digest for {field}: unsupported prefix; expected {DIGEST_SPEC}")
    if not _HEX64_RE.match(raw):
        raise ValueError(
            f"Malformed evidence digest for {field}: expected {DIGEST_SPEC}; "
            f"got {len(raw)} character(s) in the digest body"
        )
    return raw.lower()


def validate_files_map(files: Any, field: str = "files") -> Dict[str, str]:
    """Validate a path -> digest map. Raises ValueError before any state change."""
    if files is None:
        return {}
    if not isinstance(files, dict):
        raise ValueError(f"Malformed evidence {field}: expected an object of path -> digest")
    normalized: Dict[str, str] = {}
    for path, value in files.items():
        if not isinstance(path, str) or not path.strip():
            raise ValueError(f"Malformed evidence {field}: file path must be a non-empty string")
        normalized[path] = validate_file_digest(value, f"{field}[{path!r}]")
    return normalized


# ---------------------------------------------------------------------------
# Mission and scope
# ---------------------------------------------------------------------------

def _blocker_id(project_id: str, text: str) -> str:
    digest = hashlib.sha256(f"{project_id}\n{_normalize_space(text)}".encode("utf-8")).hexdigest()[:16]
    return f"blocker-{digest}"


def _normalize_blocker_item(item: Any, project_id: str) -> Dict[str, Any]:
    """Normalize a mission blocker into an identity-bearing record."""
    if isinstance(item, dict):
        text = _criterion_text(item) or str(item.get("summary") or "")
        bid = str(item.get("id") or _blocker_id(project_id, text))
        scope = dict(item.get("scope") or {}) if isinstance(item.get("scope"), dict) else {}
        out: Dict[str, Any] = {"id": bid, "text": text, "scope": scope}
        for key in ("capability", "capabilities", "acceptance_criteria", "files", "dependencies", "config", "environment"):
            if key in item:
                out[key] = item[key]
        return out
    text = str(item or "")
    return {"id": _blocker_id(project_id, text), "text": text, "scope": {}}


def _sync_mission_blockers(store, project_id: str, items: Sequence[Any]) -> None:
    """Record opened/cleared blocker events for explicit mission updates.

    Historical blocker rows and events are never deleted. A blocker removed
    from the mission list is closed with an explicit ``cleared`` event and a
    reason, so an agent can see what changed.
    """
    now = _now()
    normalized = [_normalize_blocker_item(item, project_id) for item in (items or [])]
    new_ids = {item["id"] for item in normalized}
    with store._read() as conn:
        existing_ids = {
            r["id"] for r in conn.execute("SELECT id FROM blockers WHERE project_id = ?", (project_id,)).fetchall()
        }
        open_ids = set()
        closed_rows = conn.execute(
            "SELECT blocker_id, action FROM blocker_events WHERE project_id = ? ORDER BY created_at, rowid",
            (project_id,),
        ).fetchall()
        last_action: Dict[str, str] = {}
        for row in closed_rows:
            last_action[row["blocker_id"]] = row["action"]
        for bid in existing_ids:
            if last_action.get(bid) not in {"resolved", "superseded", "cleared"}:
                open_ids.add(bid)
    with store._write() as conn:
        for item in normalized:
            bid = item["id"]
            if bid not in existing_ids:
                conn.execute(
                    "INSERT OR IGNORE INTO blockers(id, project_id, text, scope, extra, created_at) VALUES (?, ?, ?, ?, ?, ?)",
                    (bid, project_id, item["text"], _dumps(item.get("scope") or {}),
                     _dumps({k: v for k, v in item.items() if k not in {"id", "text", "scope"}}), now),
                )
        for bid in sorted(open_ids - new_ids):
            conn.execute(
                "INSERT INTO blocker_events(id, blocker_id, project_id, action, evidence_ids, reason, superseded_by, agent_id, created_at) "
                "VALUES (?, ?, ?, 'cleared', '[]', ?, NULL, ?, ?)",
                (str(uuid.uuid4()), bid, project_id, "Removed by explicit mission update.", "mission_update", now),
            )


def set_mission(
    store,
    project_id: str,
    objective: Optional[str] = None,
    milestone: Optional[str] = None,
    acceptance_criteria: Optional[Sequence[Any]] = None,
    deferred: Optional[Sequence[Any]] = None,
    blockers: Optional[Sequence[Any]] = None,
    scope_changes: Optional[Sequence[Any]] = None,
    acceptance_policy: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """Create or update the project mission. Unspecified fields are kept."""
    if not project_id:
        raise ValueError("project_id is required")
    current = get_mission(store, project_id)
    now = _now()
    blocker_items = current["blockers"] if blockers is None else list(blockers)
    normalized_blockers = [_normalize_blocker_item(b, project_id) for b in blocker_items]
    row = {
        "objective": current["objective"] if objective is None else str(objective),
        "milestone": current["milestone"] if milestone is None else str(milestone),
        "acceptance_criteria": current["acceptance_criteria"] if acceptance_criteria is None else list(acceptance_criteria),
        "deferred": current["deferred"] if deferred is None else list(deferred),
        "blockers": normalized_blockers,
        "scope_changes": current["scope_changes"] if scope_changes is None else list(scope_changes),
        "acceptance_policy": current["acceptance_policy"] if acceptance_policy is None else dict(acceptance_policy),
    }
    with store._write() as conn:
        conn.execute(
            """
            INSERT INTO project_missions(
                project_id, objective, milestone, acceptance_criteria, deferred,
                blockers, scope_changes, acceptance_policy, created_at, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(project_id) DO UPDATE SET
                objective=excluded.objective, milestone=excluded.milestone,
                acceptance_criteria=excluded.acceptance_criteria, deferred=excluded.deferred,
                blockers=excluded.blockers, scope_changes=excluded.scope_changes,
                acceptance_policy=excluded.acceptance_policy, updated_at=excluded.updated_at
            """,
            (
                project_id, row["objective"], row["milestone"],
                _dumps(row["acceptance_criteria"]), _dumps(row["deferred"]),
                _dumps(row["blockers"]), _dumps(row["scope_changes"]),
                _dumps(row["acceptance_policy"]), now, now,
            ),
        )
    _sync_mission_blockers(store, project_id, row["blockers"])
    return get_mission(store, project_id)


def get_mission(store, project_id: str) -> Dict[str, Any]:
    with store._read() as conn:
        row = conn.execute(
            "SELECT * FROM project_missions WHERE project_id = ?", (project_id,)
        ).fetchone()
    if row is None:
        return {
            "project_id": project_id,
            "objective": "",
            "milestone": "",
            "acceptance_criteria": [],
            "deferred": [],
            "blockers": [],
            "scope_changes": [],
            "acceptance_policy": {},
            "exists": False,
            "updated_at": None,
        }
    return {
        "project_id": row["project_id"],
        "objective": row["objective"],
        "milestone": row["milestone"],
        "acceptance_criteria": _loads(row["acceptance_criteria"], []),
        "deferred": _loads(row["deferred"], []),
        "blockers": _loads(row["blockers"], []),
        "scope_changes": _loads(row["scope_changes"], []),
        "acceptance_policy": _loads(row["acceptance_policy"], {}),
        "exists": True,
        "created_at": row["created_at"],
        "updated_at": row["updated_at"],
    }


def _criterion_text(item: Any) -> str:
    if isinstance(item, dict):
        return str(item.get("text") or item.get("description") or item.get("id") or "")
    return str(item or "")


def _criterion_id(item: Any, index: int) -> str:
    if isinstance(item, dict) and item.get("id"):
        return str(item["id"])
    return f"criterion-{index + 1}"


def evaluate_scope_change(
    store,
    project_id: str,
    proposal: str,
    requested_by: str = "agent",
) -> Dict[str, Any]:
    """Classify a proposed addition against the mission. Never makes it mandatory."""
    mission = get_mission(store, project_id)
    text = str(proposal or "").strip()
    tokens = _token_set(text)
    categories: List[str] = []
    reasons: List[str] = []
    if not text:
        return {
            "project_id": project_id,
            "proposal": proposal,
            "categories": ["invalid"],
            "mandatory": False,
            "requires_human_approval": True,
            "reason": "Empty proposal.",
            "optional": True,
        }
    low = text.lower()
    optional_words = ("nice to have", "optional", "polish", "improvement", "future", "could add", "refactor")

    # Existing capability duplicate?
    duplicates = []
    for cap in list_capabilities(store, project_id):
        sim = max(
            _text_similarity(text, cap["name"]),
            _text_similarity(text, f"{cap['name']} {cap['description']}"),
        )
        if sim >= 0.55 or (cap["name"].lower() in low and cap["state"] in TERMINAL_GOOD_STATES):
            duplicates.append({"capability_id": cap["id"], "name": cap["name"], "state": cap["state"], "similarity": round(sim, 3)})
    if duplicates:
        categories.append("duplicates_existing_capability")
        reasons.append("Similar existing capability found: " + ", ".join(d["name"] for d in duplicates[:3]))

    # Acceptance criteria / mission match.
    best_criterion = None
    best_score = 0.0
    for i, c in enumerate(mission["acceptance_criteria"]):
        ctext = _criterion_text(c)
        score = max(_text_similarity(text, ctext), _jaccard(tokens, _token_set(ctext)))
        if score > best_score:
            best_score, best_criterion = score, ctext
    if best_score >= 0.45:
        categories.append("advances_acceptance_criterion")
        reasons.append(f"Relates to acceptance criterion: {best_criterion}")
    elif mission["objective"] and _text_similarity(text, mission["objective"]) >= 0.35:
        categories.append("advances_objective")
        reasons.append("Relates to the stated mission objective.")

    if any(w in low for w in ("regression", "broken", "fix bug", "crash", "hotfix")):
        categories.append("corrects_regression")
        reasons.append("Proposal describes correcting a regression.")
    for b in mission["blockers"]:
        btext = _criterion_text(b)
        if btext and (btext.lower() in low or _text_similarity(text, btext) >= 0.5):
            categories.append("resolves_blocker")
            reasons.append(f"Relates to blocker: {btext}")
            break
    for d in mission["deferred"]:
        dtext = _criterion_text(d)
        if dtext and (dtext.lower() in low or _text_similarity(text, dtext) >= 0.5):
            categories.append("explicitly_deferred")
            reasons.append(f"Matches explicitly deferred item: {dtext}")
            break
    if any(w in low for w in optional_words) and not (categories and "advances_acceptance_criterion" in categories):
        categories.append("optional_improvement")
        reasons.append("Wording marks this as an optional improvement.")
    if not categories:
        categories.append("new_requirement")
        reasons.append("No existing objective, criterion, blocker or capability matches this proposal.")

    duplicate_only = categories == ["duplicates_existing_capability"]
    necessary = (not duplicate_only) and bool(
        set(categories) & {"advances_acceptance_criterion", "advances_objective", "corrects_regression", "resolves_blocker"}
    ) and "explicitly_deferred" not in categories and "optional_improvement" not in categories and "new_requirement" not in categories
    return {
        "project_id": project_id,
        "proposal": text,
        "requested_by": requested_by,
        "categories": categories,
        "classification": "necessary_to_finish" if necessary else "potentially_optional",
        "mandatory": False,
        "requires_human_approval": bool(set(categories) & {"new_requirement", "optional_improvement", "duplicates_existing_capability", "explicitly_deferred"}),
        "duplicates": duplicates,
        "reasons": reasons,
        "human_authority": "Only a human can add this to mandatory acceptance criteria or scope.",
        "recorded_scope_change": False,
    }


# ---------------------------------------------------------------------------
# Verified Capability Registry
# ---------------------------------------------------------------------------

def _capability_row(row) -> Dict[str, Any]:
    return {
        "id": row["id"],
        "project_id": row["project_id"],
        "name": row["name"],
        "description": row["description"],
        "state": row["state"],
        "requirements": _loads(row["requirements"], []),
        "limitations": _loads(row["limitations"], []),
        "dependencies": _loads(row["dependencies"], []),
        "metadata": _loads(row["metadata"], {}),
        "created_at": row["created_at"],
        "updated_at": row["updated_at"],
    }


def register_capability(
    store,
    project_id: str,
    name: str,
    description: str = "",
    state: str = "proposed",
    requirements: Optional[Sequence[Any]] = None,
    limitations: Optional[Sequence[Any]] = None,
    dependencies: Optional[Sequence[Any]] = None,
    metadata: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    if state not in DEVELOPMENT_STATES:
        raise ValueError(f"Unknown development state: {state}")
    if state in EVIDENCE_REQUIRED_STATES:
        raise ValueError("Verified, accepted and completed states require evidence. Use record_verification.")
    if not project_id or not name.strip():
        raise ValueError("project_id and name are required")
    now = _now()
    existing = None
    with store._read() as conn:
        row = conn.execute(
            "SELECT * FROM capabilities WHERE project_id = ? AND name = ?",
            (project_id, name.strip()),
        ).fetchone()
        existing = _capability_row(row) if row else None
    if existing:
        new_state = state if state != "proposed" else existing["state"]
        if new_state in EVIDENCE_REQUIRED_STATES and not _valid_evidence(store, existing["id"]):
            new_state = "implemented"
        with store._write() as conn:
            conn.execute(
                """UPDATE capabilities SET description=?, state=?, requirements=?, limitations=?,
                   dependencies=?, metadata=?, updated_at=? WHERE id=?""",
                (
                    description or existing["description"], new_state,
                    _dumps(list(requirements) if requirements is not None else existing["requirements"]),
                    _dumps(list(limitations) if limitations is not None else existing["limitations"]),
                    _dumps(list(dependencies) if dependencies is not None else existing["dependencies"]),
                    _dumps(dict(metadata) if metadata is not None else existing["metadata"]),
                    now, existing["id"],
                ),
            )
        return get_capability(store, existing["id"])
    cap_id = str(uuid.uuid4())
    with store._write() as conn:
        conn.execute(
            """INSERT INTO capabilities(id, project_id, name, description, state, requirements,
               limitations, dependencies, metadata, created_at, updated_at)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            (
                cap_id, project_id, name.strip(), description, state,
                _dumps(list(requirements or [])), _dumps(list(limitations or [])),
                _dumps(list(dependencies or [])), _dumps(dict(metadata or {})), now, now,
            ),
        )
    return get_capability(store, cap_id)


def get_capability(store, capability_id: str) -> Optional[Dict[str, Any]]:
    with store._read() as conn:
        row = conn.execute("SELECT * FROM capabilities WHERE id = ?", (capability_id,)).fetchone()
    if row is None:
        return None
    cap = _capability_row(row)
    cap["evidence"] = list_evidence(store, capability_id=capability_id)
    cap["current_validity"] = _capability_validity(cap["evidence"])
    return cap


def find_capability(store, project_id: str, name_or_id: str) -> Optional[Dict[str, Any]]:
    with store._read() as conn:
        row = conn.execute(
            "SELECT id FROM capabilities WHERE project_id = ? AND (id = ? OR name = ?)",
            (project_id, name_or_id, name_or_id),
        ).fetchone()
    return get_capability(store, row["id"]) if row else None


def list_capabilities(store, project_id: Optional[str] = None, state: Optional[str] = None) -> List[Dict[str, Any]]:
    clauses, params = ["1=1"], []
    if project_id:
        clauses.append("project_id = ?")
        params.append(project_id)
    if state:
        clauses.append("state = ?")
        params.append(state)
    with store._read() as conn:
        rows = conn.execute(
            f"SELECT * FROM capabilities WHERE {' AND '.join(clauses)} ORDER BY updated_at DESC",
            params,
        ).fetchall()
    result = []
    for row in rows:
        cap = _capability_row(row)
        cap["evidence"] = list_evidence(store, capability_id=cap["id"], limit=200)
        cap["current_validity"] = _capability_validity(cap["evidence"])
        result.append(cap)
    return result


def set_capability_state(store, capability_id: str, state: str, reason: str = "") -> Dict[str, Any]:
    if state not in DEVELOPMENT_STATES:
        raise ValueError(f"Unknown development state: {state}")
    cap = get_capability(store, capability_id)
    if cap is None:
        raise ValueError(f"Capability not found: {capability_id}")
    if state in EVIDENCE_REQUIRED_STATES and not any(e["current_validity"] == "valid" and e["result"] == "passed" for e in cap["evidence"]):
        raise ValueError(
            f"Cannot set state '{state}' without current passed evidence. "
            "Record verification evidence first."
        )
    with store._write() as conn:
        conn.execute(
            "UPDATE capabilities SET state = ?, metadata = ?, updated_at = ? WHERE id = ?",
            (
                state,
                _dumps({**cap["metadata"], "state_reason": reason} if reason else cap["metadata"]),
                _now(), capability_id,
            ),
        )
    return get_capability(store, capability_id)


def _capability_validity(evidence_rows: Sequence[Dict[str, Any]]) -> str:
    if not evidence_rows:
        return "none"
    valid = [e for e in evidence_rows if e["current_validity"] == "valid"]
    if any(e["result"] == "passed" for e in valid):
        return "valid"
    if any(e["current_validity"] == "requires_revalidation" for e in evidence_rows):
        return "requires_revalidation"
    if any(e["current_validity"] == "invalidated" for e in evidence_rows):
        return "invalidated"
    return "no_passing_evidence"


def _valid_evidence(store, capability_id: str) -> bool:
    rows = list_evidence(store, capability_id=capability_id)
    return any(e["current_validity"] == "valid" and e["result"] == "passed" for e in rows)


# ---------------------------------------------------------------------------
# Snapshots, evidence and dependency-aware invalidation
# ---------------------------------------------------------------------------

def _snapshot_row(row) -> Optional[Dict[str, Any]]:
    if row is None:
        return None
    return {
        "project_id": row["project_id"],
        "source_revision": row["source_revision"],
        "files": _loads(row["files"], {}),
        "modules": _loads(row["modules"], {}),
        "dependencies": _loads(row["dependencies"], {}),
        "config": _loads(row["config"], {}),
        "environment": _loads(row["environment"], {}),
        "updated_at": row["updated_at"],
        "created_at": row["created_at"],
    }


def get_snapshot(store, project_id: str) -> Optional[Dict[str, Any]]:
    with store._read() as conn:
        row = conn.execute(
            "SELECT * FROM project_snapshots WHERE project_id = ?", (project_id,)
        ).fetchone()
    return _snapshot_row(row)


def record_snapshot(
    store,
    project_id: str,
    files: Optional[Dict[str, str]] = None,
    dependencies: Optional[Dict[str, Any]] = None,
    config: Optional[Dict[str, Any]] = None,
    environment: Optional[Dict[str, Any]] = None,
    modules: Optional[Dict[str, Any]] = None,
    source_revision: Optional[str] = None,
) -> Dict[str, Any]:
    """Record the current project inputs, append history and invalidate evidence.

    Only fields supplied are updated relative to the previous snapshot.
    """
    if not project_id:
        raise ValueError("project_id is required")
    if files is not None:
        files = validate_files_map(files, "snapshot files")
    previous = get_snapshot(store, project_id)
    now = _now()
    snap = {
        "source_revision": source_revision if source_revision is not None else (previous or {}).get("source_revision"),
        "files": dict(files) if files is not None else dict((previous or {}).get("files") or {}),
        "modules": dict(modules) if modules is not None else dict((previous or {}).get("modules") or {}),
        "dependencies": dict(dependencies) if dependencies is not None else dict((previous or {}).get("dependencies") or {}),
        "config": dict(config) if config is not None else dict((previous or {}).get("config") or {}),
        "environment": dict(environment) if environment is not None else dict((previous or {}).get("environment") or {}),
    }
    changes = _diff_snapshot(previous or {}, snap)
    with store._write() as conn:
        conn.execute(
            """
            INSERT INTO project_snapshots(project_id, source_revision, files, modules,
                dependencies, config, environment, updated_at, created_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(project_id) DO UPDATE SET
                source_revision=excluded.source_revision, files=excluded.files,
                modules=excluded.modules, dependencies=excluded.dependencies,
                config=excluded.config, environment=excluded.environment,
                updated_at=excluded.updated_at
            """,
            (
                project_id, snap["source_revision"], _dumps(snap["files"]),
                _dumps(snap["modules"]), _dumps(snap["dependencies"]),
                _dumps(snap["config"]), _dumps(snap["environment"]), now, now,
            ),
        )
        conn.execute(
            """INSERT INTO snapshot_history(id, project_id, source_revision, files, modules,
               dependencies, config, environment, created_at)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            (
                str(uuid.uuid4()), project_id, snap["source_revision"], _dumps(snap["files"]),
                _dumps(snap["modules"]), _dumps(snap["dependencies"]),
                _dumps(snap["config"]), _dumps(snap["environment"]), now,
            ),
        )
    impact = change_impact(store, project_id, apply=True)
    return {
        "project_id": project_id,
        "snapshot": get_snapshot(store, project_id),
        "changes": changes,
        "changed": any(changes.values()),
        "impact": impact,
    }


def _diff_snapshot(before: Dict[str, Any], after: Dict[str, Any]) -> Dict[str, Any]:
    def diff_map(key: str) -> Dict[str, Any]:
        a = before.get(key) or {}
        b = after.get(key) or {}
        added = sorted(k for k in b if k not in a)
        removed = sorted(k for k in a if k not in b)
        changed = sorted(k for k in b if k in a and a[k] != b[k])
        return {"added": added, "removed": removed, "changed": changed}

    file_diff = diff_map("files")
    dep_diff = diff_map("dependencies")
    config_diff = diff_map("config")
    env_diff = diff_map("environment")
    module_diff = diff_map("modules")
    result = {
        "files": file_diff,
        "dependencies": dep_diff,
        "config": config_diff,
        "environment": env_diff,
        "modules": module_diff,
        "revision_changed": before.get("source_revision") != after.get("source_revision"),
    }
    return result


def record_verification(
    store,
    project_id: str,
    capability: str,
    result: str = "passed",
    summary: str = "",
    test_name: Optional[str] = None,
    files: Optional[Dict[str, str]] = None,
    modules: Optional[Sequence[str]] = None,
    dependencies: Optional[Dict[str, Any]] = None,
    config: Optional[Dict[str, Any]] = None,
    environment: Optional[Dict[str, Any]] = None,
    acceptance_criteria: Optional[Sequence[str]] = None,
    source_revision: Optional[str] = None,
    provenance: str = "",
    kind: str = "test",
    agent_id: Optional[str] = None,
    session_id: Optional[str] = None,
) -> Dict[str, Any]:
    """Record a verification result as immutable evidence.

    ``result`` must be passed/failed/unknown. A passed result marks the
    capability ``verified`` only if the evidence matches the current snapshot.
    """
    result_norm = str(result or "unknown").strip().lower()
    if result_norm in PASS_RESULTS:
        result_norm = "passed"
    elif result_norm in FAIL_RESULTS:
        result_norm = "failed"
    else:
        result_norm = "unknown"
    # Validate explicit file digests before any capability/evidence state changes.
    # Legacy snapshot values are only validated when explicitly supplied again.
    if files is not None:
        files = validate_files_map(files, "evidence files")
    cap = find_capability(store, project_id, capability)
    if cap is None:
        cap = register_capability(store, project_id, capability, state="implemented")
    # Default tracked inputs come from current snapshot and capability files.
    snap = get_snapshot(store, project_id) or {}
    if files is None:
        files = dict(snap.get("files") or {})
    if dependencies is None:
        dependencies = dict(snap.get("dependencies") or {})
    if config is None:
        config = dict(snap.get("config") or {})
    if environment is None:
        environment = dict(snap.get("environment") or {})
    ev_id = str(uuid.uuid4())
    now = _now()
    content_sha = _hash_inputs(files, dependencies, config, environment)
    summary_text = summary or f"{test_name or kind}: {result_norm}"
    with store._write() as conn:
        conn.execute(
            """
            INSERT INTO evidence(id, project_id, capability_id, kind, summary, result,
                source_revision, test_name, files, modules, dependencies, config,
                environment, acceptance_criteria, content_sha256, provenance, status,
                created_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                ev_id, project_id, cap["id"], kind, summary_text, result_norm,
                source_revision if source_revision is not None else snap.get("source_revision"),
                test_name, _dumps(files), _dumps(list(modules or [])), _dumps(dependencies),
                _dumps(config), _dumps(environment), _dumps(list(acceptance_criteria or [])),
                content_sha, provenance or f"recorded by {agent_id or 'unknown agent'}",
                "active", now,
            ),
        )
    ev = get_evidence(store, ev_id)
    if result_norm == "passed" and ev and ev["current_validity"] == "valid":
        with store._write() as conn:
            conn.execute(
                "UPDATE capabilities SET state = ?, updated_at = ? WHERE id = ?",
                ("verified", now, cap["id"]),
            )
            conn.execute(
                """INSERT INTO audit_log(action, target_id, project_id, agent_id, detail, created_at)
                   VALUES ('verification_recorded', ?, ?, ?, ?, ?)""",
                (ev_id, project_id, agent_id, _dumps({"capability": cap["name"], "result": result_norm}), now),
            )
    # Also store a searchable memory event so existing context/search find it.
    try:
        store.store_memory(
            content=summary_text,
            tags=["convergence", "evidence", cap["name"], result_norm],
            session_id=session_id,
            kind="text",
            project_id=project_id,
            event_type="test_result",
            source="convergence",
            summary=summary_text[:200],
            extra_metadata={
                "evidence_id": ev_id,
                "capability_id": cap["id"],
                "capability": cap["name"],
                "result": result_norm,
                "test_name": test_name,
            },
            agent_id=agent_id,
            memory_type="verified_fact" if result_norm == "passed" else "note",
        )
    except Exception:
        pass
    return {"evidence": get_evidence(store, ev_id), "capability": get_capability(store, cap["id"])}


def correct_verification(
    store,
    project_id: str,
    evidence_id: str,
    *,
    reason: str,
    result: Optional[str] = None,
    summary: Optional[str] = None,
    test_name: Optional[str] = None,
    files: Optional[Dict[str, str]] = None,
    dependencies: Optional[Dict[str, Any]] = None,
    config: Optional[Dict[str, Any]] = None,
    environment: Optional[Dict[str, Any]] = None,
    acceptance_criteria: Optional[Sequence[str]] = None,
    source_revision: Optional[str] = None,
    provenance: str = "",
    agent_id: Optional[str] = None,
) -> Dict[str, Any]:
    """Append an explicit correction instead of editing historical evidence.

    The original row stays in history and is marked invalidated with a reason
    that points at the replacement evidence row.
    """
    if not str(reason or "").strip():
        raise ValueError("Correction requires a reason.")
    original = get_evidence(store, evidence_id)
    if original is None:
        raise ValueError(f"Evidence not found: {evidence_id}")
    if original.get("project_id") != project_id:
        raise ValueError("Evidence belongs to another project.")
    if files is not None:
        files = validate_files_map(files, "correction files")
    else:
        files = validate_files_map(original.get("files") or {}, "original evidence files")
    cap = find_capability(store, project_id, original["capability_id"])
    cap_name = cap["name"] if cap else original["capability_id"]
    corrected_provenance = f"correction of evidence {evidence_id}: {str(reason).strip()}"
    if provenance:
        corrected_provenance += f" [{provenance}]"
    out = record_verification(
        store, project_id, cap_name,
        result=result if result is not None else original["result"],
        summary=summary if summary is not None else original["summary"],
        test_name=test_name if test_name is not None else original.get("test_name"),
        files=files,
        dependencies=dependencies if dependencies is not None else original.get("dependencies"),
        config=config if config is not None else original.get("config"),
        environment=environment if environment is not None else original.get("environment"),
        acceptance_criteria=acceptance_criteria if acceptance_criteria is not None else original.get("acceptance_criteria"),
        source_revision=source_revision if source_revision is not None else original.get("source_revision"),
        provenance=corrected_provenance,
        kind=original.get("kind") or "test",
        agent_id=agent_id,
    )
    replacement = out["evidence"]
    invalidated = invalidate_evidence(
        store, evidence_id,
        f"Superseded by correction evidence {replacement['id']}: {str(reason).strip()}",
    )
    return {
        "project_id": project_id,
        "corrected": invalidated["evidence"],
        "replacement": replacement,
        "capability": out["capability"],
        "reason": str(reason).strip(),
        "history_preserved": True,
        "note": "The original evidence row is kept and invalidated; the correction is a new append-only evidence row.",
    }


def _evidence_row(row) -> Dict[str, Any]:
    return {
        "id": row["id"],
        "project_id": row["project_id"],
        "capability_id": row["capability_id"],
        "kind": row["kind"],
        "summary": row["summary"],
        "result": row["result"],
        "source_revision": row["source_revision"],
        "test_name": row["test_name"],
        "files": _loads(row["files"], {}),
        "modules": _loads(row["modules"], []),
        "dependencies": _loads(row["dependencies"], {}),
        "config": _loads(row["config"], {}),
        "environment": _loads(row["environment"], {}),
        "acceptance_criteria": _loads(row["acceptance_criteria"], []),
        "content_sha256": row["content_sha256"],
        "provenance": row["provenance"],
        "status": row["status"],
        "invalidated_at": row["invalidated_at"],
        "invalidated_reason": row["invalidated_reason"],
        "created_at": row["created_at"],
    }


def get_evidence(store, evidence_id: str) -> Optional[Dict[str, Any]]:
    with store._read() as conn:
        row = conn.execute("SELECT * FROM evidence WHERE id = ?", (evidence_id,)).fetchone()
    if row is None:
        return None
    ev = _evidence_row(row)
    criteria = _criteria_context(store, ev["project_id"])
    ev["current_validity"], ev["validity_reason"] = _evidence_validity(ev, get_snapshot(store, ev["project_id"]), criteria)
    return ev


def list_evidence(
    store,
    project_id: Optional[str] = None,
    capability_id: Optional[str] = None,
    limit: int = 1000,
) -> List[Dict[str, Any]]:
    clauses, params = ["1=1"], []
    if project_id:
        clauses.append("project_id = ?")
        params.append(project_id)
    if capability_id:
        clauses.append("capability_id = ?")
        params.append(capability_id)
    with store._read() as conn:
        rows = conn.execute(
            f"SELECT * FROM evidence WHERE {' AND '.join(clauses)} ORDER BY created_at DESC LIMIT ?",
            (*params, limit),
        ).fetchall()
    snap_cache: Dict[str, Optional[Dict[str, Any]]] = {}
    criteria_cache: Dict[str, Dict[str, Any]] = {}
    result = []
    for row in rows:
        ev = _evidence_row(row)
        pid = ev["project_id"]
        if pid not in snap_cache:
            snap_cache[pid] = get_snapshot(store, pid)
            criteria_cache[pid] = _criteria_context(store, pid)
        ev["current_validity"], ev["validity_reason"] = _evidence_validity(ev, snap_cache[pid], criteria_cache[pid])
        result.append(ev)
    return result


def _evidence_scope_label(ev: Dict[str, Any]) -> str:
    kind = str(ev.get("kind") or "").lower()
    env = ev.get("environment") or {}
    if kind in {"hardware", "physical", "device", "board", "bench"}:
        return "hardware"
    for key in ("hardware", "physical", "device", "board", "bench"):
        val = env.get(key) if isinstance(env, dict) else None
        if isinstance(val, bool) and val:
            return "hardware"
        if isinstance(val, str) and val.strip().lower() not in {"", "0", "false", "no", "none"}:
            return "hardware"
    return "software"


def current_evidence_refs(store, project_id: str, limit: int = 25) -> List[Dict[str, Any]]:
    """Compact actionable references to the latest evidence per capability/test."""
    from datetime import datetime, timezone

    caps = {c["id"]: c for c in list_capabilities(store, project_id)}
    evidence = list_evidence(store, project_id=project_id, limit=max(200, limit * 4))
    seen_keys = set()
    refs: List[Dict[str, Any]] = []
    for ev in evidence:
        key = (ev["capability_id"], ev.get("test_name") or ev.get("kind") or "verification")
        if key in seen_keys:
            continue
        seen_keys.add(key)
        cap = caps.get(ev["capability_id"])
        cap_name = cap["name"] if cap else ev["capability_id"]
        provenance = str(ev.get("provenance") or "")
        low_prov = provenance.lower()
        reason = str(ev.get("validity_reason") or "")
        seeded = any(word in low_prov for word in ("seed", "historical", "imported", "replay", "fixture"))
        historical_only = "no project snapshot" in reason.lower() or seeded
        scope = _evidence_scope_label(ev)
        valid_passed = ev["current_validity"] == "valid" and ev["result"] == "passed"
        created = ev.get("created_at")
        created_iso = (
            datetime.fromtimestamp(float(created), tz=timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
            if isinstance(created, (int, float)) else None
        )
        files = ev.get("files") or {}
        refs.append({
            "evidence_id": ev["id"],
            "capability": cap_name,
            "capability_id": ev["capability_id"],
            "test_name": ev.get("test_name"),
            "kind": ev.get("kind"),
            "result": ev["result"],
            "summary": ev.get("summary"),
            "verification_status": ev["current_validity"],
            "validity_reason": reason,
            "recorded_at": created,
            "recorded_at_iso": created_iso,
            "source_revision": ev.get("source_revision"),
            "inputs_sha256": ev.get("content_sha256"),
            "file_paths": sorted(files.keys()),
            "files": files,
            "modules": ev.get("modules") or [],
            "dependencies": ev.get("dependencies") or {},
            "config": ev.get("config") or {},
            "environment": ev.get("environment") or {},
            "acceptance_criteria": ev.get("acceptance_criteria") or [],
            "provenance": provenance,
            "scope": scope,
            "software_only": scope != "hardware",
            "hardware_verified": bool(scope == "hardware" and valid_passed),
            "historical_only": historical_only,
            "seeded_or_historical": seeded,
            "fresh_result": bool(valid_passed and not historical_only and not seeded),
            "retrieval": {"tool": "expand_evidence", "args": {"ids": [ev["id"]]}},
        })
        if len(refs) >= limit:
            break
    return refs


def _evidence_validity(ev: Dict[str, Any], snap: Optional[Dict[str, Any]], criteria: Optional[Dict[str, Any]] = None) -> Tuple[str, str]:
    if ev.get("status") == "invalidated":
        return "invalidated", ev.get("invalidated_reason") or "Invalidated by explicit action."
    if criteria and criteria.get("count"):
        for recorded in ev.get("acceptance_criteria") or []:
            if str(recorded).startswith(("criterion-", "crit-")) and not _criterion_matches(recorded, criteria):
                return "requires_revalidation", f"Acceptance criterion changed or was removed since verification: {recorded}"
            if not _criterion_matches(recorded, criteria):
                return "requires_revalidation", f"Acceptance criterion changed or was removed since verification: {recorded}"
    if snap is None:
        return "valid", "No project snapshot recorded; historical evidence only."
    # File-level check.
    recorded_files = ev.get("files") or {}
    cur_files = snap.get("files") or {}
    if recorded_files:
        for path, digest in recorded_files.items():
            if path not in cur_files:
                return "invalidated", f"File removed since verification: {path}"
            if cur_files[path] != digest:
                return "invalidated", f"File changed since verification: {path}"
    # Module check.
    recorded_modules = ev.get("modules") or []
    cur_modules = snap.get("modules") or {}
    if recorded_modules:
        if not cur_modules:
            return "requires_revalidation", "Module dependency map is not recorded; cannot prove safety."
        for mod in recorded_modules:
            if mod not in cur_modules:
                return "requires_revalidation", f"Module state is missing for: {mod}"
            # A module digest is compared only when evidence stored modules as hashes.
            if isinstance(ev.get("metadata"), dict) and isinstance(ev["metadata"].get("module_hashes"), dict):
                expected = ev["metadata"]["module_hashes"].get(mod)
                if expected is not None and cur_modules[mod] != expected:
                    return "invalidated", f"Module changed since verification: {mod}"
    # Dependency / config / environment checks.
    for key, label, field in (
        ("dependencies", "Dependency", "dependencies"),
        ("config", "Configuration", "config"),
        ("environment", "Environment", "environment"),
    ):
        recorded = ev.get(key) or {}
        current = snap.get(field) or {}
        for name, value in recorded.items():
            if name not in current:
                return "requires_revalidation", f"{label} state missing for: {name}"
            if current[name] != value:
                return "invalidated", f"{label} changed since verification: {name}"
    tracked_any = bool(recorded_files or recorded_modules or ev.get("dependencies") or ev.get("config") or ev.get("environment"))
    if not tracked_any:
        if ev.get("source_revision") and snap.get("source_revision") and ev["source_revision"] != snap.get("source_revision"):
            return "requires_revalidation", "Evidence has no file/dependency inputs and the source revision changed."
        return "requires_revalidation", "Evidence recorded no tracked inputs; cannot prove current validity."
    return "valid", "Recorded inputs match the current project snapshot."


def invalidate_evidence(store, evidence_id: str, reason: str = "Manually invalidated by human") -> Dict[str, Any]:
    ev = get_evidence(store, evidence_id)
    if ev is None:
        raise ValueError(f"Evidence not found: {evidence_id}")
    now = _now()
    with store._write() as conn:
        conn.execute(
            "UPDATE evidence SET status='invalidated', invalidated_at=?, invalidated_reason=? WHERE id=?",
            (now, reason, evidence_id),
        )
        conn.execute(
            "INSERT INTO audit_log(action, target_id, project_id, detail, created_at) VALUES ('evidence_invalidated', ?, ?, ?, ?)",
            (evidence_id, ev["project_id"], _dumps({"reason": reason}), now),
        )
    _refresh_capability_after_invalidation(store, ev["capability_id"])
    return {"evidence": get_evidence(store, evidence_id), "reason": reason}


def _refresh_capability_after_invalidation(store, capability_id: str) -> None:
    cap = get_capability(store, capability_id)
    if cap is None:
        return
    if cap["state"] in TERMINAL_GOOD_STATES and cap["current_validity"] != "valid":
        new_state = "invalidated" if cap["current_validity"] == "invalidated" else "implemented"
        with store._write() as conn:
            conn.execute(
                "UPDATE capabilities SET state=?, updated_at=? WHERE id=?",
                (new_state, _now(), capability_id),
            )


def change_impact(store, project_id: str, apply: bool = False, _caps: Optional[List[Dict[str, Any]]] = None) -> Dict[str, Any]:
    """Compute affected capabilities and evidence for the current snapshot."""
    snap = get_snapshot(store, project_id)
    criteria = _criteria_context(store, project_id)
    caps = _caps if _caps is not None else list_capabilities(store, project_id)
    affected: List[Dict[str, Any]] = []
    unaffected: List[Dict[str, Any]] = []
    invalidated_ids: List[str] = []
    revalidation_ids: List[str] = []
    unknown_paths: List[str] = []
    for cap in caps:
        valid_after = []
        affected_evidence = []
        for ev in cap["evidence"]:
            validity, reason = ev["current_validity"], ev["validity_reason"]
            if validity == "active":
                validity, reason = _evidence_validity(ev, snap, criteria)
            if validity == "valid":
                valid_after.append(ev)
            elif validity == "invalidated":
                affected_evidence.append({"id": ev["id"], "test_name": ev["test_name"], "reason": reason, "validity": validity})
                invalidated_ids.append(ev["id"])
                if apply and ev["status"] != "invalidated":
                    with store._write() as conn:
                        conn.execute(
                            "UPDATE evidence SET status='invalidated', invalidated_at=?, invalidated_reason=? WHERE id=?",
                            (_now(), reason, ev["id"]),
                        )
            elif validity == "requires_revalidation":
                affected_evidence.append({"id": ev["id"], "test_name": ev["test_name"], "reason": reason, "validity": validity})
                revalidation_ids.append(ev["id"])
        if affected_evidence:
            affected.append({
                "capability_id": cap["id"],
                "name": cap["name"],
                "state": cap["state"],
                "current_validity": "valid" if valid_after else (
                    "requires_revalidation" if any(e["validity"] == "requires_revalidation" for e in affected_evidence) else "invalidated"
                ),
                "evidence": affected_evidence,
                "still_valid_evidence": len(valid_after),
            })
        else:
            unaffected.append({
                "capability_id": cap["id"],
                "name": cap["name"],
                "state": cap["state"],
                "valid_evidence": len(valid_after),
                "total_evidence": len(cap["evidence"]),
            })
    if apply:
        for cap in caps:
            affected_ids = {a["capability_id"] for a in affected}
            if cap["id"] in affected_ids:
                _refresh_capability_after_invalidation(store, cap["id"])
    # Unmapped changed paths: files changed in the latest snapshot that no
    # evidence tracks. This forces conservative fallback.
    tracked_paths = set()
    for cap in caps:
        for ev in cap["evidence"]:
            tracked_paths.update((ev.get("files") or {}).keys())
    current_files = set((snap or {}).get("files") or {})
    previous = _previous_snapshot(store, project_id)
    if previous:
        prev_files = dict(previous.get("files") or {})
        cur_files = dict((snap or {}).get("files") or {})
        changed_paths = sorted(
            set(prev_files) | set(cur_files),
            key=lambda p: (prev_files.get(p) != cur_files.get(p), p),
        )
        changed_paths = [p for p in changed_paths if prev_files.get(p) != cur_files.get(p)]
    else:
        changed_paths = sorted(current_files)
    unknown_paths = [p for p in changed_paths if p not in tracked_paths]
    unknown_non_doc = [p for p in unknown_paths if not _is_documentation_path(p)]
    unknown_docs = [p for p in unknown_paths if _is_documentation_path(p)]
    return {
        "project_id": project_id,
        "has_snapshot": snap is not None,
        "snapshot_updated_at": (snap or {}).get("updated_at"),
        "affected_capabilities": affected,
        "unaffected_capabilities": unaffected,
        "invalidated_evidence_ids": sorted(set(invalidated_ids)),
        "revalidation_evidence_ids": sorted(set(revalidation_ids)),
        "changed_paths": changed_paths,
        "unknown_changed_paths": unknown_paths,
        "unknown_non_doc_paths": unknown_non_doc,
        "documentation_only_unknown_paths": unknown_docs,
        "conservative_fallback_required": bool(unknown_non_doc),
        "note": "Invalidation is conservative: missing dependency data means re-run verification, not skip it. Unreferenced documentation-only changes do not force a full campaign unless evidence tracks those files.",
    }


def _previous_snapshot(store, project_id: str) -> Optional[Dict[str, Any]]:
    with store._read() as conn:
        row = conn.execute(
            "SELECT * FROM snapshot_history WHERE project_id = ? ORDER BY created_at DESC LIMIT 1 OFFSET 1",
            (project_id,),
        ).fetchone()
    if row is None:
        return None
    return {
        "source_revision": row["source_revision"],
        "files": _loads(row["files"], {}),
        "modules": _loads(row["modules"], {}),
        "dependencies": _loads(row["dependencies"], {}),
        "config": _loads(row["config"], {}),
        "environment": _loads(row["environment"], {}),
    }


def incremental_verification_plan(store, project_id: str, _impact: Optional[Dict[str, Any]] = None, _caps: Optional[List[Dict[str, Any]]] = None) -> Dict[str, Any]:
    """Explain what changed, what remains valid and which tests to rerun."""
    caps = _caps if _caps is not None else list_capabilities(store, project_id)
    impact = _impact if _impact is not None else change_impact(store, project_id, apply=False, _caps=caps)
    all_tests: Dict[str, List[str]] = {}
    valid_tests: set = set()
    valid_pairs: set = set()
    recommended: List[Dict[str, Any]] = []
    seen = set()
    for cap in caps:
        for ev in cap["evidence"]:
            label = ev.get("test_name") or ev.get("kind") or f"verify:{cap['name']}"
            all_tests.setdefault(label, []).append(cap["name"])
            if ev["current_validity"] == "valid" and ev["result"] == "passed":
                valid_tests.add(label)
                valid_pairs.add((cap["id"], label))
    for affected in impact["affected_capabilities"]:
        for ev in affected["evidence"]:
            label = ev.get("test_name") or f"verify:{affected['name']}"
            key = (label, affected["capability_id"])
            if key in seen:
                continue
            if (affected["capability_id"], label) in valid_pairs:
                # A superseded older record is invalid, but current valid passing
                # evidence for the same capability and test means no rerun is needed.
                continue
            seen.add(key)
            recommended.append({
                "test": label,
                "capability": affected["name"],
                "capability_id": affected["capability_id"],
                "reason": ev["reason"],
                "priority": "required" if ev["validity"] == "invalidated" else "conservative",
                "evidence_id": ev["id"],
            })
    # New capabilities with no evidence need verification.
    for cap in caps:
        if not cap["evidence"] and cap["state"] not in {"rejected", "superseded", "deferred", "proposed"}:
            label = f"verify:{cap['name']}"
            if (label, cap["id"]) not in seen:
                recommended.append({
                    "test": label,
                    "capability": cap["name"],
                    "capability_id": cap["id"],
                    "reason": "Capability has no verification evidence.",
                    "priority": "required",
                    "evidence_id": None,
                })
    full_campaign_reasons = []
    if impact["conservative_fallback_required"]:
        full_campaign_reasons.append(
            "Changed files have no recorded evidence mapping: " + ", ".join((impact.get("unknown_non_doc_paths") or impact["unknown_changed_paths"])[:5])
        )
    if any(r["priority"] == "conservative" for r in recommended):
        full_campaign_reasons.append("Some evidence lacks complete dependency/input tracking and needs revalidation.")
    # Security/release-sensitive capabilities always need full campaign when any related input changed.
    for affected in impact["affected_capabilities"]:
        name = affected["name"].lower()
        if any(k in name for k in ("security", "installer", "release", "packaging", "signing")):
            full_campaign_reasons.append(f"Release/security-sensitive capability affected: {affected['name']}")
    known_tests = sorted(all_tests)
    valid_still = sorted(t for t in known_tests if t in valid_tests and not any(r["test"] == t for r in recommended))
    avoided = [t for t in valid_still]
    return {
        "project_id": project_id,
        "changed_paths": impact["changed_paths"],
        "affected_capabilities": impact["affected_capabilities"],
        "unaffected_capabilities": impact["unaffected_capabilities"],
        "recommended_tests": sorted(recommended, key=lambda r: (r["priority"] != "required", r["test"])),
        "evidence_still_valid": sorted({e["id"] for c in caps for e in c["evidence"] if e["current_validity"] == "valid"}),
        "full_verification_campaign_required": bool(full_campaign_reasons),
        "full_campaign_reasons": full_campaign_reasons,
        "verification_work": {
            "known_tests": len(known_tests),
            "recommended_tests": len(recommended),
            "tests_not_recommended": len(avoided),
            "avoided_test_names": avoided,
            "note": "Avoided means not recommended by this plan. Security, regression and acceptance gates are never skipped by file hashes alone.",
        },
        "note": "Recommendations are deterministic and advisory. A human or policy may require a full campaign.",
    }


# ---------------------------------------------------------------------------
# Failed Approach Intelligence
# ---------------------------------------------------------------------------

def record_failed_approach(
    store,
    project_id: str,
    objective: str,
    approach: str,
    implementation: str = "",
    observed_failure: str = "",
    evidence: Optional[Sequence[Any]] = None,
    root_cause: str = "",
    conditions: Optional[Dict[str, Any]] = None,
    alternatives: Optional[Sequence[str]] = None,
    viable_if: str = "",
    confidence: float = 0.5,
    status: str = "observed",
) -> Dict[str, Any]:
    if not project_id or not approach.strip():
        raise ValueError("project_id and approach are required")
    fa_id = str(uuid.uuid4())
    now = _now()
    with store._write() as conn:
        conn.execute(
            """INSERT INTO failed_approaches(id, project_id, objective, approach, implementation,
               observed_failure, evidence, root_cause, conditions, alternatives, viable_if,
               confidence, status, created_at)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            (
                fa_id, project_id, objective, approach, implementation, observed_failure,
                _dumps(list(evidence or [])), root_cause, _dumps(dict(conditions or {})),
                _dumps(list(alternatives or [])), viable_if,
                max(0.0, min(1.0, float(confidence))), status, now,
            ),
        )
    return get_failed_approach(store, fa_id)


def _failed_row(row) -> Dict[str, Any]:
    return {
        "id": row["id"],
        "project_id": row["project_id"],
        "objective": row["objective"],
        "approach": row["approach"],
        "implementation": row["implementation"],
        "observed_failure": row["observed_failure"],
        "evidence": _loads(row["evidence"], []),
        "root_cause": row["root_cause"],
        "conditions": _loads(row["conditions"], {}),
        "alternatives": _loads(row["alternatives"], []),
        "viable_if": row["viable_if"],
        "confidence": row["confidence"],
        "status": row["status"],
        "created_at": row["created_at"],
    }


def get_failed_approach(store, failed_id: str) -> Optional[Dict[str, Any]]:
    with store._read() as conn:
        row = conn.execute("SELECT * FROM failed_approaches WHERE id = ?", (failed_id,)).fetchone()
    return _failed_row(row) if row else None


def list_failed_approaches(store, project_id: str) -> List[Dict[str, Any]]:
    with store._read() as conn:
        rows = conn.execute(
            "SELECT * FROM failed_approaches WHERE project_id = ? ORDER BY created_at DESC",
            (project_id,),
        ).fetchall()
    return [_failed_row(r) for r in rows]


def find_failed_approaches(
    store,
    project_id: str,
    proposal: str,
    threshold: float = 0.35,
    current_conditions: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """Find previous failed approaches similar to a proposal. Advisory only."""
    matches = []
    for fa in list_failed_approaches(store, project_id):
        score = max(
            _text_similarity(proposal, fa["approach"]),
            _text_similarity(proposal, f"{fa['objective']} {fa['approach']} {fa['implementation']}"),
        )
        if score < threshold:
            continue
        changed = []
        conditions = fa.get("conditions") or {}
        cur = current_conditions or {}
        for k, v in conditions.items():
            if k in cur and cur[k] != v:
                changed.append({"condition": k, "previous": v, "current": cur[k]})
            elif k not in cur:
                changed.append({"condition": k, "previous": v, "current": "not recorded"})
        if not conditions:
            changed.append({"condition": "all", "previous": "conditions recorded with the failure", "current": "current conditions not compared"})
        matches.append({
            "failed_approach_id": fa["id"],
            "similarity": round(score, 3),
            "objective": fa["objective"],
            "approach": fa["approach"],
            "observed_failure": fa["observed_failure"],
            "root_cause": fa["root_cause"],
            "conditions": conditions,
            "conditions_changed": changed,
            "viable_if": fa["viable_if"],
            "evidence": fa["evidence"],
            "alternatives": fa["alternatives"],
            "failure_confidence": fa["confidence"],
            "status": fa["status"],
            "could_become_viable": bool(fa["viable_if"] and changed),
            "explanation": (
                f"This approach has a previous recorded outcome: {fa['observed_failure'] or fa['status']}. "
                f"Evidence: {', '.join(str(e) for e in fa['evidence']) or 'none recorded'}. "
                f"Try again only if: {fa['viable_if'] or 'a recorded condition has changed or new evidence exists'}."
            ),
        })
    matches.sort(key=lambda m: m["similarity"], reverse=True)
    return {
        "project_id": project_id,
        "proposal": proposal,
        "matches": matches,
        "found": bool(matches),
        "history_is_advisory": True,
        "note": "A past failure does not prove universal impossibility. Experimentation is never blocked.",
    }


# ---------------------------------------------------------------------------
# Development loop detection
# ---------------------------------------------------------------------------

def detect_loops(
    store,
    project_id: str,
    persist: bool = True,
    window_seconds: Optional[float] = None,
    cooldown_seconds: float = 86400.0,
    override_suppression_seconds: float = 7 * 86400.0,
    include_suppressed: bool = False,
) -> Dict[str, Any]:
    """Detect repetitive development signals from stored records.

    Deterministic only: token Jaccard similarity and counts. Every finding
    carries supporting ids and a confidence value. Results are advisory.
    """
    now = _now()
    since = now - window_seconds if window_seconds else None
    with store._read() as conn:
        ev_sql = "SELECT id, session_id, event_type, memory_type, summary, path, extra, created_at FROM events WHERE project_id = ?"
        params: List[Any] = [project_id]
        if since:
            ev_sql += " AND created_at >= ?"
            params.append(since)
        ev_sql += " ORDER BY created_at DESC LIMIT 5000"
        events = conn.execute(ev_sql, params).fetchall()
        decisions = conn.execute(
            "SELECT * FROM decisions WHERE project_id = ? ORDER BY created_at DESC LIMIT 1000", (project_id,)
        ).fetchall()
    loops: List[Dict[str, Any]] = []

    def add_loop(kind: str, key: str, subject: str, occurrences: int, evidence: List[Dict[str, Any]],
                 diagnosis: str, recommendation: str, what_changed: str, confidence: float, limitations: str) -> None:
        loops.append({
            "loop_key": f"{kind}:{key}",
            "kind": kind,
            "subject": subject,
            "occurrences": occurrences,
            "evidence": evidence,
            "diagnosis": diagnosis,
            "recommendation": recommendation,
            "what_changed": what_changed,
            "confidence": round(confidence, 3),
            "severity": _severity_for(kind, round(confidence, 3), occurrences),
            "limitations": limitations,
            "advisory": True,
            "blocks_work": False,
        })

    # 1. Repeated task descriptions.
    # Only explicit plans/tasks. Ordinary notes often share template wording
    # and must not be treated as repeated tasks (false-positive control).
    task_events = [
        e for e in events
        if e["event_type"] == "plan_update" or e["memory_type"] == "plan"
    ]
    clusters: List[List[Any]] = []
    for ev in task_events[:1000]:
        text = ev["summary"] or ""
        if len(_tokens(text)) < 3:
            continue
        placed = False
        for cluster in clusters:
            if _text_similarity(text, cluster[0]["summary"] or "") >= 0.8:
                cluster.append(ev)
                placed = True
                break
        if not placed:
            clusters.append([ev])
    for cluster in clusters:
        if len(cluster) < 3:
            continue
        sessions = {e["session_id"] for e in cluster if e["session_id"]}
        if len(cluster) < 4 and len(sessions) < 2:
            continue
        subject = (cluster[0]["summary"] or "repeated task")[:160]
        add_loop(
            "repeated_task", str(cluster[0]["id"]), subject, len(cluster),
            [{"event_id": e["id"], "session_id": e["session_id"], "created_at": e["created_at"], "summary": e["summary"]} for e in cluster[:10]],
            f"The same task description appears {len(cluster)} times across {max(1, len(sessions))} session(s).",
            "Reuse the existing plan/evidence or state exactly what new information requires another attempt.",
            "Compare the stored evidence and latest snapshot before starting again.",
            0.75 if len(cluster) >= 4 else 0.6,
            "Text similarity can group short task names. Check the evidence ids before overriding.",
        )

    # 2. Repeated audits with unchanged inputs.
    grouped: Dict[Tuple[str, str, str], List[Dict[str, Any]]] = defaultdict(list)
    for ev in list_evidence(store, project_id=project_id):
        label = ev.get("test_name") or ev.get("kind") or "verification"
        grouped[(ev["capability_id"], label, ev.get("content_sha256") or "")].append(ev)
    for (cap_id, label, digest), group in grouped.items():
        if len(group) < 2:
            continue
        same_result = {e["result"] for e in group}
        if len(same_result) > 1:
            continue
        cap = get_capability(store, cap_id)
        cap_name = cap["name"] if cap else cap_id
        add_loop(
            "repeated_audit_unchanged", f"{cap_id}:{label}:{digest[:12]}",
            f"Audit '{label}' for {cap_name}", len(group),
            [{"evidence_id": e["id"], "result": e["result"], "created_at": e["created_at"]} for e in group[:10]],
            f"{len(group)} verification runs used identical inputs and got the same result ({group[0]['result']}).",
            "Use the existing evidence; rerun only if an input changed or the previous result is disputed.",
            "No input changed between these runs (identical content hash).",
            0.9,
            "If the test environment changed outside the recorded snapshot, record that environment and rerun.",
        )

    # 3. Repeated failed approaches.
    failed = list_failed_approaches(store, project_id)
    fclusters: List[List[Dict[str, Any]]] = []
    for fa in failed:
        placed = False
        for cluster in fclusters:
            if _text_similarity(fa["approach"], cluster[0]["approach"]) >= 0.65:
                cluster.append(fa)
                placed = True
                break
        if not placed:
            fclusters.append([fa])
    for cluster in fclusters:
        if len(cluster) >= 2:
            add_loop(
                "repeated_failed_approach", str(cluster[0]["id"]), cluster[0]["approach"][:160],
                len(cluster),
                [{"failed_approach_id": f["id"], "observed_failure": f["observed_failure"]} for f in cluster],
                f"A similar failed approach was recorded {len(cluster)} times.",
                "Read the failed approach evidence and state what condition changed before retrying.",
                "Check whether the recorded conditions or code changed.",
                0.8,
                "Similar wording can describe different constraints. The agent or user can override.",
            )

    # 4. Reopened/oscillating decisions with similar titles.
    dclusters: List[List[Any]] = []
    for row in decisions:
        if not row["title"]:
            continue
        placed = False
        for cluster in dclusters:
            if _text_similarity(row["title"], cluster[0]["title"]) >= 0.7:
                cluster.append(row)
                placed = True
                break
        if not placed:
            dclusters.append([row])
    for cluster in dclusters:
        if len(cluster) < 2:
            continue
        add_loop(
            "reopened_decision", str(cluster[0]["id"]), cluster[0]["title"][:160], len(cluster),
            [{"decision_id": d["id"], "status": d["status"], "created_at": d["created_at"]} for d in cluster[:10]],
            f"A similar decision was opened {len(cluster)} times.",
            "Reuse the accepted decision, or document new evidence that justifies reopening it.",
            "Check current decision status and rationale.",
            0.7,
            "Reopening is valid when requirements change. This intervention is advisory.",
        )

    # 5. Repeated edits to one subsystem without a passing test afterwards.
    diff_events = [e for e in events if e["event_type"] == "file_diff" and e["path"]]
    by_subsystem: Dict[str, List[Any]] = defaultdict(list)
    for e in diff_events:
        parts = str(e["path"]).replace("\\", "/").split("/")
        subsystem = "/".join(parts[:2]) if len(parts) > 1 else parts[0]
        by_subsystem[subsystem].append(e)
    test_events = [e for e in events if e["event_type"] == "test_result"]
    for subsystem, group in by_subsystem.items():
        if len(group) < 6:
            continue
        oldest = min(e["created_at"] for e in group)
        pass_after = 0
        for t in test_events:
            if t["created_at"] < oldest:
                continue
            extra = _loads(t["extra"], {})
            if str(extra.get("result") or extra.get("status") or "").lower() in PASS_RESULTS:
                pass_after += 1
        if pass_after:
            continue
        add_loop(
            "edits_without_progress", subsystem, subsystem, len(group),
            [{"event_id": e["id"], "path": e["path"], "created_at": e["created_at"]} for e in group[:10]],
            f"{len(group)} file changes in '{subsystem}' with no passing test recorded afterwards.",
            "Run a targeted test or write down the blocking cause before more edits.",
            "No passing test result was recorded since the first edit.",
            0.55,
            "Legitimate debugging can edit several files before a test passes. This is advisory.",
        )

    # 6. Scope growth recorded without objective progress.
    mission = get_mission(store, project_id)
    if len(mission["scope_changes"]) >= 3:
        scope_evidence = mission["scope_changes"][-10:]
        add_loop(
            "scope_expansion", "scope_changes", mission["milestone"] or mission["objective"][:120],
            len(mission["scope_changes"]), [{"scope_change": s} for s in scope_evidence],
            f"{len(mission['scope_changes'])} scope changes are recorded.",
            "Classify each change as necessary or optional. Keep optional work out of mandatory criteria.",
            "Review the mission acceptance criteria.",
            0.6,
            "Approved scope changes are valid. Human authority decides.",
        )

    # Fatigue control: a justified override suppresses the same finding for a
    # cooldown period. Deduplication is by loop_key. Overrides never block work.
    active_loops: List[Dict[str, Any]] = []
    suppressed: List[Dict[str, Any]] = []
    for loop in loops:
        with store._read() as conn:
            prior = conn.execute(
                "SELECT * FROM loop_interventions WHERE project_id = ? AND loop_key = ? AND status IN ('overridden','accepted') ORDER BY updated_at DESC LIMIT 1",
                (project_id, loop["loop_key"]),
            ).fetchone()
        if prior is not None:
            age = now - float(prior["updated_at"] or 0)
            limit = cooldown_seconds
            if prior["status"] == "overridden":
                limit = override_suppression_seconds if (prior["override_note"] or "").strip() else cooldown_seconds
            if age < limit:
                item = dict(loop)
                item.update({
                    "suppressed": True,
                    "suppression_reason": f"Previously {prior['status']}: {prior['override_note'] or 'no note'}",
                    "suppressed_until": float(prior["updated_at"] or 0) + limit,
                    "prior_intervention_id": prior["id"],
                })
                suppressed.append(item)
                if include_suppressed:
                    active_loops.append(item)
                continue
        active_loops.append(loop)

    # Persist interventions (open records) without duplicates for same key.
    if persist:
        for loop in active_loops:
            existing = None
            with store._read() as conn:
                existing = conn.execute(
                    "SELECT * FROM loop_interventions WHERE project_id = ? AND loop_key = ? AND status = 'open'",
                    (project_id, loop["loop_key"]),
                ).fetchone()
            if existing:
                with store._write() as conn:
                    conn.execute(
                        "UPDATE loop_interventions SET occurrences=?, evidence=?, diagnosis=?, recommendation=?, what_changed=?, confidence=?, updated_at=? WHERE id=?",
                        (loop["occurrences"], _dumps(loop["evidence"]), loop["diagnosis"], loop["recommendation"],
                         loop["what_changed"], loop["confidence"], now, existing["id"]),
                    )
                loop["intervention_id"] = existing["id"]
            else:
                iid = str(uuid.uuid4())
                with store._write() as conn:
                    conn.execute(
                        """INSERT INTO loop_interventions(id, project_id, loop_key, kind, subject, occurrences,
                           evidence, diagnosis, recommendation, what_changed, confidence, status, created_at, updated_at)
                           VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'open', ?, ?)""",
                        (
                            iid, project_id, loop["loop_key"], loop["kind"], loop["subject"], loop["occurrences"],
                            _dumps(loop["evidence"]), loop["diagnosis"], loop["recommendation"],
                            loop["what_changed"], loop["confidence"], now, now,
                        ),
                    )
                loop["intervention_id"] = iid
    return {
        "project_id": project_id,
        "loops": active_loops,
        "count": len(active_loops),
        "suppressed": suppressed,
        "suppressed_count": len(suppressed),
        "cooldown_seconds": cooldown_seconds,
        "advisory_only": True,
        "note": "Loop detection never blocks debugging, verification or experimentation. Override any finding with a note to suppress repeats during cooldown.",
        "generated_at": now,
    }


def list_interventions(store, project_id: str, status: Optional[str] = None) -> List[Dict[str, Any]]:
    clauses, params = ["project_id = ?"], [project_id]
    if status:
        clauses.append("status = ?")
        params.append(status)
    with store._read() as conn:
        rows = conn.execute(
            f"SELECT * FROM loop_interventions WHERE {' AND '.join(clauses)} ORDER BY updated_at DESC LIMIT 500",
            params,
        ).fetchall()
    result = []
    for row in rows:
        result.append({
            "id": row["id"],
            "project_id": row["project_id"],
            "loop_key": row["loop_key"],
            "kind": row["kind"],
            "subject": row["subject"],
            "occurrences": row["occurrences"],
            "evidence": _loads(row["evidence"], []),
            "diagnosis": row["diagnosis"],
            "recommendation": row["recommendation"],
            "what_changed": row["what_changed"],
            "confidence": row["confidence"],
            "severity": _severity_for(row["kind"], float(row["confidence"] or 0), int(row["occurrences"] or 0)),
            "status": row["status"],
            "override_note": row["override_note"],
            "created_at": row["created_at"],
            "updated_at": row["updated_at"],
        })
    return result


def override_intervention(store, intervention_id: str, note: str = "", accepted: bool = False) -> Dict[str, Any]:
    with store._read() as conn:
        row = conn.execute("SELECT * FROM loop_interventions WHERE id = ?", (intervention_id,)).fetchone()
    if row is None:
        raise ValueError(f"Intervention not found: {intervention_id}")
    status = "accepted" if accepted else "overridden"
    now = _now()
    with store._write() as conn:
        conn.execute(
            "UPDATE loop_interventions SET status=?, override_note=?, updated_at=? WHERE id=?",
            (status, note, now, intervention_id),
        )
        conn.execute(
            "INSERT INTO audit_log(action, target_id, project_id, detail, created_at) VALUES ('loop_intervention_' || ?, ?, ?, ?, ?)",
            (status, intervention_id, row["project_id"], _dumps({"note": note}), now),
        )
    return list_interventions(store, row["project_id"])


# ---------------------------------------------------------------------------
# Blocker lifecycle: identity, scope, resolution and supersession
# ---------------------------------------------------------------------------

def _blocker_event_dict(row) -> Dict[str, Any]:
    return {
        "id": row["id"],
        "blocker_id": row["blocker_id"],
        "action": row["action"],
        "evidence_ids": _loads(row["evidence_ids"], []),
        "reason": row["reason"],
        "superseded_by": row["superseded_by"],
        "agent_id": row["agent_id"],
        "created_at": row["created_at"],
    }


def list_blockers(store, project_id: str, include_resolved: bool = True) -> List[Dict[str, Any]]:
    """Return blocker identity, scope and evidence-backed status.

    Mission blockers without a registry row (older databases) are still
    treated as open. Resolution/supersession/clearing comes only from the
    append-only blocker_events table.
    """
    mission = get_mission(store, project_id)
    with store._read() as conn:
        rows = conn.execute(
            "SELECT * FROM blockers WHERE project_id = ? ORDER BY created_at, id", (project_id,)
        ).fetchall()
        events = conn.execute(
            "SELECT * FROM blocker_events WHERE project_id = ? ORDER BY created_at, rowid", (project_id,)
        ).fetchall()
    events_by: Dict[str, List[Dict[str, Any]]] = defaultdict(list)
    for row in events:
        events_by[row["blocker_id"]].append(_blocker_event_dict(row))
    blockers: Dict[str, Dict[str, Any]] = {}
    for row in rows:
        extra = _loads(row["extra"], {})
        blockers[row["id"]] = {
            "id": row["id"],
            "project_id": row["project_id"],
            "text": row["text"],
            "scope": _loads(row["scope"], {}),
            "extra": extra if isinstance(extra, dict) else {},
            "created_at": row["created_at"],
        }
    mission_updated = mission.get("updated_at") or _now()
    for item in mission.get("blockers") or []:
        item = _normalize_blocker_item(item, project_id)
        if item["id"] not in blockers:
            blockers[item["id"]] = {
                "id": item["id"],
                "project_id": project_id,
                "text": item["text"],
                "scope": item.get("scope") or {},
                "extra": {k: v for k, v in item.items() if k not in {"id", "text", "scope"}},
                "created_at": mission_updated,
            }
    result: List[Dict[str, Any]] = []
    for bid, base in blockers.items():
        hist = events_by.get(bid, [])
        terminal = next(
            (e for e in reversed(hist) if e["action"] in {"resolved", "superseded", "cleared"}),
            None,
        )
        status = terminal["action"] if terminal else "open"
        active = terminal is None
        if not include_resolved and not active:
            continue
        result.append({
            "id": bid,
            "project_id": project_id,
            "text": base["text"],
            "scope": base.get("scope") or {},
            "extra": base.get("extra") or {},
            "status": status,
            "active": active,
            "resolved": not active,
            "opened_at": base.get("created_at"),
            "resolution": terminal,
            "resolved_at": terminal["created_at"] if terminal else None,
            "evidence_ids": terminal["evidence_ids"] if terminal else [],
            "history": hist,
        })
    result.sort(key=lambda b: (0 if b["active"] else 1, b.get("opened_at") or 0, b["id"]))
    return result


def active_blockers(store, project_id: str) -> List[Dict[str, Any]]:
    return [b for b in list_blockers(store, project_id, include_resolved=False) if b["active"]]


def blocker_history(store, project_id: str) -> Dict[str, Any]:
    blockers = list_blockers(store, project_id, include_resolved=True)
    return {
        "project_id": project_id,
        "active": [b for b in blockers if b["active"]],
        "resolved": [b for b in blockers if not b["active"]],
        "blockers": blockers,
        "note": "Blocker rows and resolution events are append-only history. Only active blockers are presented as unresolved.",
    }


def _blocker_scope_values(blocker: Dict[str, Any]) -> Dict[str, Any]:
    extra = blocker.get("extra") or {}
    scope = blocker.get("scope") or {}
    merged = {**extra, **scope}
    return merged


def _evidence_matches_blocker_scope(ev: Dict[str, Any], blocker: Dict[str, Any]) -> Tuple[bool, str]:
    """Check whether one valid passed evidence row covers the blocker scope."""
    vals = _blocker_scope_values(blocker)
    cap_names = []
    for key in ("capability", "capabilities"):
        v = vals.get(key)
        if isinstance(v, str) and v:
            cap_names.append(v)
        elif isinstance(v, (list, tuple)):
            cap_names.extend(str(x) for x in v if x)
    if cap_names and ev.get("capability_id") not in cap_names:
        # Compare against the capability name too.
        cap_name = ev.get("capability_name") or ""
        if not any(c.lower() in {ev.get("capability_id", "").lower(), str(cap_name).lower()} for c in cap_names):
            return False, f"evidence capability does not match blocker capability {cap_names}"
    criteria = vals.get("acceptance_criteria")
    if isinstance(criteria, (str, dict)):
        criteria = [criteria]
    if isinstance(criteria, (list, tuple)) and criteria:
        recorded = {str(c) for c in (ev.get("acceptance_criteria") or [])}
        wanted = {_criterion_text(c) if isinstance(c, dict) else str(c) for c in criteria}
        if not wanted.issubset(recorded):
            return False, f"evidence does not cover acceptance criteria {sorted(wanted)}"
    files = vals.get("files")
    if isinstance(files, dict) and files:
        wanted_files = validate_files_map(files, "blocker scope files")
        recorded_files = ev.get("files") or {}
        for path, digest in wanted_files.items():
            recorded = recorded_files.get(path)
            if recorded is None:
                return False, f"evidence does not cover blocker file {path}"
            try:
                recorded_norm = validate_file_digest(recorded, f"evidence files[{path!r}]")
            except ValueError:
                return False, f"evidence digest for {path} is malformed"
            if recorded_norm != digest:
                return False, f"evidence digest for {path} does not match blocker scope"
    for key, label in (("dependencies", "dependency"), ("config", "configuration"), ("environment", "environment")):
        wanted_map = vals.get(key)
        if isinstance(wanted_map, dict) and wanted_map:
            recorded_map = ev.get(key) or {}
            for name, value in wanted_map.items():
                if name not in recorded_map or recorded_map[name] != value:
                    return False, f"evidence {label} {name} does not match blocker scope"
    return True, ""


def _validate_blocker_evidence(store, project_id: str, blocker: Dict[str, Any], evidence_ids: Any) -> List[Dict[str, Any]]:
    if isinstance(evidence_ids, str):
        evidence_ids = [evidence_ids]
    if not isinstance(evidence_ids, (list, tuple)) or not evidence_ids:
        raise ValueError("A blocker resolution requires at least one current valid passed evidence id.")
    evidence_rows: List[Dict[str, Any]] = []
    problems: List[str] = []
    for raw_id in evidence_ids:
        eid = str(raw_id)
        ev = get_evidence(store, eid)
        if ev is None:
            problems.append(f"evidence not found: {eid}")
            continue
        if ev.get("project_id") != project_id:
            problems.append(f"evidence belongs to another project: {eid}")
            continue
        if ev.get("result") != "passed":
            problems.append(f"evidence {eid} result is {ev.get('result')!r}, not 'passed'")
            continue
        if ev.get("current_validity") != "valid":
            problems.append(f"evidence {eid} is {ev.get('current_validity')}: {ev.get('validity_reason')}")
            continue
        cap = find_capability(store, project_id, ev.get("capability_id") or "")
        if cap:
            ev = dict(ev)
            ev["capability_name"] = cap["name"]
        ok, reason = _evidence_matches_blocker_scope(ev, blocker)
        if not ok:
            problems.append(f"evidence {eid}: {reason}")
            continue
        evidence_rows.append(ev)
    if problems:
        raise ValueError("Blocker resolution rejected: " + "; ".join(problems))
    return evidence_rows


def _append_blocker_event(
    store, project_id: str, blocker_id: str, action: str,
    evidence_ids: Sequence[str], reason: str, superseded_by: Optional[str], agent_id: Optional[str],
) -> Dict[str, Any]:
    now = _now()
    event_id = str(uuid.uuid4())
    with store._write() as conn:
        conn.execute(
            "INSERT INTO blocker_events(id, blocker_id, project_id, action, evidence_ids, reason, superseded_by, agent_id, created_at) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (event_id, blocker_id, project_id, action, _dumps(list(evidence_ids)), reason,
             superseded_by, agent_id, now),
        )
        conn.execute(
            "INSERT INTO audit_log(action, target_id, project_id, agent_id, detail, created_at) VALUES (?, ?, ?, ?, ?, ?)",
            (f"blocker_{action}", blocker_id, project_id, agent_id,
             _dumps({"evidence_ids": list(evidence_ids), "reason": reason, "superseded_by": superseded_by}), now),
        )
    return {"id": event_id, "blocker_id": blocker_id, "action": action,
            "evidence_ids": list(evidence_ids), "reason": reason,
            "superseded_by": superseded_by, "agent_id": agent_id, "created_at": now}


def _find_active_blocker(store, project_id: str, blocker_id_or_text: str) -> Dict[str, Any]:
    key = str(blocker_id_or_text or "").strip()
    if not key:
        raise ValueError("blocker id or text is required")
    for blocker in active_blockers(store, project_id):
        if blocker["id"] == key or _normalize_space(blocker["text"]) == _normalize_space(key):
            return blocker
    raise ValueError(f"Active blocker not found: {key}")


def resolve_blocker(
    store,
    project_id: str,
    blocker_id_or_text: str,
    evidence_ids: Any,
    *,
    reason: str = "",
    agent_id: Optional[str] = None,
) -> Dict[str, Any]:
    """Resolve one open blocker only with current valid passed matching evidence."""
    if not project_id:
        raise ValueError("project_id is required")
    blocker = _find_active_blocker(store, project_id, blocker_id_or_text)
    if not str(reason or "").strip():
        raise ValueError("Blocker resolution requires a reason.")
    evidence_rows = _validate_blocker_evidence(store, project_id, blocker, evidence_ids)
    event = _append_blocker_event(
        store, project_id, blocker["id"], "resolved",
        [ev["id"] for ev in evidence_rows], str(reason).strip(), None, agent_id,
    )
    # The mission blocker list shows active blockers only; the historical
    # blocker row and event stay append-only in the blockers table.
    mission = get_mission(store, project_id)
    active_items = [
        item for item in (mission.get("blockers") or [])
        if _normalize_blocker_item(item, project_id)["id"] != blocker["id"]
    ]
    with store._write() as conn:
        conn.execute(
            "UPDATE project_missions SET blockers = ?, updated_at = ? WHERE project_id = ?",
            (_dumps(active_items), _now(), project_id),
        )
    return {
        "project_id": project_id,
        "blocker": next(b for b in list_blockers(store, project_id) if b["id"] == blocker["id"]),
        "event": event,
        "evidence": evidence_rows,
        "remaining_active_blockers": active_blockers(store, project_id),
    }


def supersede_blocker(
    store,
    project_id: str,
    blocker_id_or_text: str,
    new_text: str,
    evidence_ids: Any,
    *,
    reason: str = "",
    agent_id: Optional[str] = None,
    scope: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """Supersede one open blocker with a new open blocker, backed by evidence."""
    if not project_id:
        raise ValueError("project_id is required")
    if not str(new_text or "").strip():
        raise ValueError("new blocker text is required")
    blocker = _find_active_blocker(store, project_id, blocker_id_or_text)
    if not str(reason or "").strip():
        raise ValueError("Blocker supersession requires a reason.")
    evidence_rows = _validate_blocker_evidence(store, project_id, blocker, evidence_ids)
    new_item = _normalize_blocker_item({"text": str(new_text), "scope": scope or {}}, project_id)
    now = _now()
    with store._write() as conn:
        conn.execute(
            "INSERT OR IGNORE INTO blockers(id, project_id, text, scope, extra, created_at) VALUES (?, ?, ?, ?, '{}', ?)",
            (new_item["id"], project_id, new_item["text"], _dumps(new_item.get("scope") or {}), now),
        )
        # Keep the mission blocker list in sync with the new open blocker.
        mission = get_mission(store, project_id)
        items = [b for b in (mission.get("blockers") or [])]
        cleaned = []
        for item in items:
            norm = _normalize_blocker_item(item, project_id)
            if norm["id"] != blocker["id"]:
                cleaned.append(norm)
        cleaned.append(new_item)
        conn.execute(
            "UPDATE project_missions SET blockers = ?, updated_at = ? WHERE project_id = ?",
            (_dumps(cleaned), now, project_id),
        )
    event = _append_blocker_event(
        store, project_id, blocker["id"], "superseded",
        [ev["id"] for ev in evidence_rows], str(reason).strip(), new_item["id"], agent_id,
    )
    with store._write() as conn:
        conn.execute(
            "INSERT INTO blocker_events(id, blocker_id, project_id, action, evidence_ids, reason, superseded_by, agent_id, created_at) "
            "VALUES (?, ?, ?, 'opened', '[]', ?, NULL, ?, ?)",
            (str(uuid.uuid4()), new_item["id"], project_id,
             f"Supersedes blocker {blocker['id']}: {str(reason).strip()}", agent_id, now),
        )
    return {
        "project_id": project_id,
        "superseded": next(b for b in list_blockers(store, project_id) if b["id"] == blocker["id"]),
        "replacement": next(b for b in list_blockers(store, project_id) if b["id"] == new_item["id"]),
        "event": event,
        "evidence": evidence_rows,
        "remaining_active_blockers": active_blockers(store, project_id),
    }


# ---------------------------------------------------------------------------
# Completion and release readiness
# ---------------------------------------------------------------------------

RELEASE_STAGES = ("development_complete", "internal_testing", "private_beta", "public_beta", "production")


def assess_completion(store, project_id: str, policy: Optional[Dict[str, Any]] = None, _caps: Optional[List[Dict[str, Any]]] = None, _mission: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """Assess completion from mission criteria and current evidence."""
    mission = _mission if _mission is not None else get_mission(store, project_id)
    effective_policy = dict(mission.get("acceptance_policy") or {})
    if policy:
        effective_policy.update(policy)
    caps = _caps if _caps is not None else list_capabilities(store, project_id)
    cap_by_id = {c["id"]: c for c in caps}
    cap_by_name = {c["name"].lower(): c for c in caps}
    cloud_caps = list_capabilities(store, project_id)

    criteria_rows = []
    satisfied_count = 0
    for i, c in enumerate(mission["acceptance_criteria"]):
        cid = _criterion_id(c, i)
        text = _criterion_text(c)
        linked_name = str(c.get("capability") or "") if isinstance(c, dict) else ""
        linked = cap_by_name.get(linked_name.lower()) if linked_name else None
        if linked is None:
            # Match criterion text to capability name/description.
            best, best_score = None, 0.0
            for cap in caps:
                score = max(
                    _text_similarity(text, cap["name"]),
                    _text_similarity(text, f"{cap['name']} {cap['description']}"),
                )
                if score > best_score:
                    best, best_score = cap, score
            if best_score >= 0.45:
                linked = best
        valid_passed = []
        if linked:
            valid_passed = [e for e in linked["evidence"] if e["current_validity"] == "valid" and e["result"] == "passed"]
        # Explicit criterion id may be named directly in evidence.
        if not valid_passed:
            for cap in caps:
                for e in cap["evidence"]:
                    if cid in (e.get("acceptance_criteria") or []) and e["current_validity"] == "valid" and e["result"] == "passed":
                        valid_passed.append(e)
                        linked = linked or cap
        met = bool(valid_passed)
        if met:
            satisfied_count += 1
        criteria_rows.append({
            "id": cid,
            "text": text,
            "satisfied": met,
            "capability_id": linked["id"] if linked else None,
            "capability_name": linked["name"] if linked else None,
            "capability_state": linked["state"] if linked else None,
            "evidence_ids": [e["id"] for e in valid_passed],
            "evidence_summary": [e["summary"] for e in valid_passed[:3]],
            "optional": bool(isinstance(c, dict) and c.get("optional")),
        })

    required = [r for r in criteria_rows if not r["optional"]]
    all_required_met = bool(required) and all(r["satisfied"] for r in required) if required else False
    all_blocker_states = list_blockers(store, project_id, include_resolved=True)
    active_blocker_states = [b for b in all_blocker_states if b["active"]]
    resolved_blocker_states = [b for b in all_blocker_states if not b["active"]]
    blockers = [b["text"] for b in active_blocker_states]
    unresolved_blockers = list(blockers)
    invalidated_caps = [c for c in caps if c["current_validity"] in ("invalidated", "requires_revalidation", "no_passing_evidence")]
    verified_caps = [c for c in caps if c["current_validity"] == "valid" and c["state"] in TERMINAL_GOOD_STATES]
    required_ids = {r["capability_id"] for r in required if r.get("capability_id")}
    missing_evidence_on_required = [c for c in invalidated_caps if c["id"] in required_ids]
    no_criteria = not required

    stages: Dict[str, Dict[str, Any]] = {}
    if all_required_met:
        stages["development_complete"] = {"ready": True, "reason": "All required acceptance criteria have current passing evidence."}
    else:
        stages["development_complete"] = {"ready": False, "reason": "Required acceptance criteria are not yet satisfied."}
    internal_ready = bool(verified_caps) and (all_required_met or bool(effective_policy.get("allow_internal_with_open_criteria"))) and not missing_evidence_on_required
    stages["internal_testing"] = {
        "ready": internal_ready,
        "reason": "At least one verified capability and no invalid required evidence." if internal_ready else "Needs verified capability evidence and satisfied required criteria (or policy allowance).",
    }
    beta_blockers = bool(unresolved_blockers) or bool(missing_evidence_on_required) or not all_required_met
    stages["private_beta"] = {
        "ready": all_required_met and not beta_blockers,
        "reason": "All required criteria satisfied, no open blockers, no stale required evidence." if (all_required_met and not beta_blockers) else "Criteria, blockers or stale evidence block private beta.",
    }
    allow_public = bool(
        effective_policy.get("allow_public_beta")
        or effective_policy.get("allow_production")
        or effective_policy.get("target_stage") in ("public_beta", "production")
    )
    stages["public_beta"] = {
        "ready": bool(stages["private_beta"]["ready"] and allow_public),
        "reason": "Private beta gate met and project policy enables public beta." if (stages["private_beta"]["ready"] and allow_public) else "Project policy has not enabled public beta, or earlier gates are unmet.",
    }
    allow_prod = bool(effective_policy.get("allow_production") or effective_policy.get("target_stage") == "production")
    stages["production"] = {
        "ready": bool(stages["public_beta"]["ready"] and allow_prod and not invalidated_caps),
        "reason": "All gates met and project policy enables production." if (stages["public_beta"]["ready"] and allow_prod and not invalidated_caps) else "Project policy has not enabled production, or evidence/blockers are unresolved.",
    }

    # Smallest meaningful remaining work set.
    remaining_tasks = []
    for r in required:
        if r["satisfied"]:
            continue
        linked_cap = cap_by_id.get(r.get("capability_id")) if r.get("capability_id") else None
        if linked_cap and linked_cap["current_validity"] in ("invalidated", "requires_revalidation"):
            remaining_tasks.append({
                "task": f"Revalidate capability: {r['capability_name']}",
                "criterion_id": r["id"],
                "reason": "Evidence for this required capability is stale or invalidated.",
                "type": "revalidation",
                "capability_id": r["capability_id"],
            })
        elif r.get("capability_id"):
            remaining_tasks.append({
                "task": f"Verify capability: {r['capability_name']}",
                "criterion_id": r["id"],
                "reason": "Acceptance criterion has no current passing evidence.",
                "type": "verification",
                "capability_id": r["capability_id"],
            })
        else:
            remaining_tasks.append({
                "task": f"Complete criterion: {r['text']}",
                "criterion_id": r["id"],
                "reason": "No linked capability has current passing evidence for this criterion.",
                "type": "criterion",
            })
    for b in unresolved_blockers:
        remaining_tasks.append({"task": f"Resolve blocker: {_criterion_text(b)}", "reason": "Mission blocker is open.", "type": "blocker"})
    # Stale required capabilities not tied to a criterion (defensive).
    covered_caps = {t.get("capability_id") for t in remaining_tasks}
    for c in missing_evidence_on_required:
        if c["id"] in covered_caps:
            continue
        remaining_tasks.append({
            "task": f"Revalidate capability: {c['name']}",
            "reason": "Evidence for this required capability is stale or invalidated.",
            "type": "revalidation",
            "capability_id": c["id"],
        })
    # Deduplicate by task text.
    seen_tasks, unique_tasks = set(), []
    for t in remaining_tasks:
        if t["task"] not in seen_tasks:
            seen_tasks.add(t["task"])
            unique_tasks.append(t)

    if not no_criteria and all_required_met and not unresolved_blockers and not missing_evidence_on_required:
        recommendation = "Acceptance criteria are satisfied with current evidence. Recommend completion or release; do not open another development phase unless a real blocker or approved new requirement is recorded."
    elif no_criteria:
        recommendation = "No acceptance criteria are defined. Record mission acceptance criteria before declaring completion."
    else:
        recommendation = f"Work is not complete. Finish the {len(unique_tasks)} remaining task(s) listed, then rerun this assessment."

    return {
        "project_id": project_id,
        "objective": mission["objective"],
        "milestone": mission["milestone"],
        "criteria": criteria_rows,
        "required_count": len(required),
        "satisfied_count": satisfied_count,
        "all_required_satisfied": all_required_met,
        "blockers": blockers,
        "unresolved_blockers": unresolved_blockers,
        "active_blockers": active_blocker_states,
        "resolved_blockers": resolved_blocker_states,
        "blocker_history": all_blocker_states,
        "verified_capabilities": [c["name"] for c in verified_caps],
        "invalidated_capabilities": [c["name"] for c in invalidated_caps],
        "stale_required_capabilities": [c["name"] for c in missing_evidence_on_required],
        "stages": stages,
        "policy_used": effective_policy,
        "remaining_tasks": unique_tasks,
        "deferred": mission["deferred"],
        "recommendation": recommendation,
        "recommend_completion": bool(not no_criteria and all_required_met and not unresolved_blockers and not missing_evidence_on_required),
        "evidence_backed": True,
        "note": "This is a recommendation, not an automatic release decision.",
    }


# ---------------------------------------------------------------------------
# Task-aware context compiler
# ---------------------------------------------------------------------------

def compile_context(
    store,
    project_id: str,
    task: str,
    token_budget: int = 1200,
    recent_limit: int = 8,
) -> Dict[str, Any]:
    """Compile an actionable, provenance-tagged context package for a task.

    Results are cached per database write generation and arguments. Any write
    bumps the generation and invalidates the cache.
    """
    budget = max(200, int(token_budget))
    key = (str(getattr(store, "db_path", "")), _store_generation(store), project_id, task, budget, recent_limit)
    with _CACHE_LOCK:
        cached = _CONTEXT_CACHE.get(key)
        if cached is not None:
            return copy.deepcopy(cached)
    result = _compile_context_uncached(store, project_id, task, budget, recent_limit)
    with _CACHE_LOCK:
        if len(_CONTEXT_CACHE) >= _CACHE_LIMIT:
            _CONTEXT_CACHE.pop(next(iter(_CONTEXT_CACHE)), None)
        _CONTEXT_CACHE[key] = copy.deepcopy(result)
    return result


def _compile_context_uncached(
    store,
    project_id: str,
    task: str,
    budget: int,
    recent_limit: int = 8,
) -> Dict[str, Any]:
    mission = get_mission(store, project_id)
    caps = list_capabilities(store, project_id)
    impact = change_impact(store, project_id, apply=False, _caps=caps)
    plan = incremental_verification_plan(store, project_id, _impact=impact, _caps=caps)
    failed = find_failed_approaches(store, project_id, task)
    loops = detect_loops(store, project_id, persist=False)["loops"]
    completion = assess_completion(store, project_id, _caps=caps, _mission=mission)
    evidence_refs = current_evidence_refs(store, project_id)
    requires_recheck = [
        {"evidence_id": r["evidence_id"], "capability": r["capability"],
         "test_name": r["test_name"], "status": r["verification_status"],
         "reason": r["validity_reason"]}
        for r in evidence_refs if r["verification_status"] != "valid"
    ]

    sections: Dict[str, Any] = {
        "current_objective": {
            "mission": mission["objective"],
            "milestone": mission["milestone"],
            "task": task,
            "acceptance_criteria": mission["acceptance_criteria"],
        },
        "constraints": {
            "blockers": completion["unresolved_blockers"],
            "resolved_blockers": [
                {"id": b["id"], "text": b["text"], "status": b["status"],
                 "resolution": b.get("resolution")}
                for b in completion.get("resolved_blockers") or []
            ],
            "deferred": mission["deferred"],
            "current_decisions": [
                {"id": d["id"], "title": d["title"], "status": d["status"]}
                for d in store.list_decisions(project_id, include_superseded=False, limit=10)
            ],
        },
        "what_already_works": [
            {
                "capability_id": c["id"],
                "name": c["name"],
                "state": c["state"],
                "validity": c["current_validity"],
                "evidence_ids": [e["id"] for e in c["evidence"] if e["current_validity"] == "valid"][:5],
                "limitations": c["limitations"],
            }
            for c in caps if c["current_validity"] == "valid" and c["state"] in TERMINAL_GOOD_STATES
        ],
        "what_was_attempted": [
            {
                "failed_approach_id": m["failed_approach_id"],
                "approach": m["approach"],
                "observed_failure": m["observed_failure"],
                "viable_if": m["viable_if"],
                "evidence": m["evidence"],
                "similarity": m["similarity"],
            }
            for m in failed["matches"][:5]
        ],
        "what_changed": {
            "changed_paths": impact["changed_paths"],
            "affected_capabilities": [
                {"capability_id": a["capability_id"], "name": a["name"], "evidence": a["evidence"]}
                for a in impact["affected_capabilities"]
            ],
            "conservative_fallback_required": impact["conservative_fallback_required"],
        },
        "unresolved": {
            "remaining_tasks": completion["remaining_tasks"],
            "unresolved_blockers": completion["unresolved_blockers"],
            "invalidated_capabilities": completion["invalidated_capabilities"],
            "recommended_tests": plan["recommended_tests"],
        },
        "loop_warnings": [
            {"intervention_id": l.get("intervention_id"), "kind": l["kind"], "subject": l["subject"],
             "diagnosis": l["diagnosis"], "recommendation": l["recommendation"],
             "confidence": l["confidence"], "advisory": True}
            for l in loops[:5]
        ],
        "current_evidence": evidence_refs,
        "evidence_retrieval": [
            {"evidence_id": r["evidence_id"], "tool": "expand_evidence",
             "args": {"ids": [r["evidence_id"]]}}
            for r in evidence_refs
        ],
        "requires_recheck": requires_recheck,
        "recommended_next_action": (
            completion["remaining_tasks"][0]["task"] if completion["remaining_tasks"]
            else "No open required task. Confirm completion or choose an approved optional improvement."
        ),
    }
    sources: List[Dict[str, Any]] = []
    for r in evidence_refs:
        sources.append({
            "type": "evidence", "id": r["evidence_id"], "capability": r["capability"],
            "validity": r["verification_status"], "inputs_sha256": r["inputs_sha256"],
            "test_name": r["test_name"], "result": r["result"],
        })
    for m in failed["matches"][:5]:
        sources.append({"type": "failed_approach", "id": m["failed_approach_id"]})
    for d in (store.list_decisions(project_id, include_superseded=False, limit=10) or []):
        sources.append({"type": "decision", "id": d["id"]})
    for l in loops[:5]:
        if l.get("intervention_id"):
            sources.append({"type": "loop_intervention", "id": l["intervention_id"]})

    # Critical facts are never dropped: mission/constraints/blockers first.
    evidence_parts = []
    for r in evidence_refs[:5]:
        evidence_parts.append(
            f"{r['capability']}/{r['test_name'] or r['kind'] or 'verification'}={r['result']} "
            f"[{r['verification_status']}, id={r['evidence_id']}, "
            f"sha={(r['inputs_sha256'] or '')[:16]}, at={r['recorded_at_iso']}, "
            f"scope={r['scope']}, fresh={r['fresh_result']}, "
            f"files={','.join(r['file_paths'][:3]) or '(none)'}]"
        )
    evidence_line = "Current evidence: " + ("; ".join(evidence_parts) or "(none recorded)")
    if requires_recheck:
        evidence_line += "; RECHECK REQUIRED: " + ", ".join(
            f"{r['evidence_id']}({r['status']})" for r in requires_recheck[:5]
        )
    critical_lines = [
        "FACTS",
        f"Objective: {mission['objective'] or '(not set)'}",
        f"Milestone: {mission['milestone'] or '(not set)'}",
        f"Task: {task}",
        "Acceptance criteria: " + ("; ".join(_criterion_text(c) for c in mission["acceptance_criteria"]) or "(none)"),
        "Blockers: " + ("; ".join(completion["unresolved_blockers"]) or "(none)"),
        evidence_line,
    ]
    resolved_line = None
    if completion.get("resolved_blockers"):
        resolved_line = "Resolved blockers: " + "; ".join(
            f"{b['text']} [{b['status']}: {(b.get('resolution') or {}).get('reason') or 'no reason'}]"
            for b in completion["resolved_blockers"][:5]
        )
    optional_lines = []
    if resolved_line:
        optional_lines.append(resolved_line)
    optional_lines.extend([
        "What already works: " + (", ".join(
            f"{c['name']} [{c['state']}, evidence {', '.join(e['id'][:8] for e in c['evidence'] if e['current_validity']=='valid')[:3]}]"
            for c in caps if c["current_validity"] == "valid" and c["state"] in TERMINAL_GOOD_STATES
        ) or "(none verified)"),
        "Attempted before: " + (", ".join(f"{m['approach'][:80]} ({m['observed_failure'][:80]})" for m in failed["matches"][:3]) or "(none matched)"),
        "Changed: " + (", ".join(impact["changed_paths"][:8]) or "(no change recorded)"),
        "Unresolved: " + ("; ".join(t["task"] for t in completion["remaining_tasks"][:5]) or "(none)"),
    ])
    recommendation_lines = [
        "RECOMMENDATIONS (advisory)",
        f"Next action: {sections['recommended_next_action']}",
    ]
    for l in loops[:3]:
        recommendation_lines.append(f"- Loop warning [{l['kind']}]: {l['diagnosis']} -> {l['recommendation']}")
    for r in plan["recommended_tests"][:6]:
        recommendation_lines.append(f"- Test {r['test']} for {r['capability']}: {r['reason']}")

    used = estimate_tokens("\n".join(critical_lines))
    kept_facts: List[str] = []
    evidence_omitted = False
    if used > budget:
        # Never drop objective/task/acceptance criteria/blockers. Keep the
        # evidence line only if it fits; otherwise give explicit retrieval ids.
        base = critical_lines[:6]
        used = estimate_tokens("\n".join(base))
        kept_facts = list(base)
        evidence_omitted = True
        remaining = budget - used
        if evidence_refs and remaining > 0:
            compact_refs = "Evidence refs (retrieve with expand_evidence): " + ", ".join(
                f"{r['evidence_id']}({r['verification_status']},sha={(r['inputs_sha256'] or '')[:12]})"
                for r in evidence_refs[:5]
            )
            # Clip only the trailing refs text; the ids remain explicit when budget is tight.
            max_chars = max(40, remaining * 4)
            if len(compact_refs) <= max_chars:
                kept_facts.append(compact_refs)
                used += estimate_tokens(compact_refs)
                evidence_omitted = False
    else:
        kept_facts = list(critical_lines)
    for line in optional_lines + critical_lines[6:]:
        if line in kept_facts:
            continue
        cost = estimate_tokens(line)
        if used + cost <= budget:
            kept_facts.append(line)
            used += cost
    kept_recs = [recommendation_lines[0]]
    for line in recommendation_lines[1:]:
        cost = estimate_tokens(line)
        if used + cost <= budget:
            kept_recs.append(line)
            used += cost
    text = "\n".join(kept_facts + [""] + kept_recs)
    return {
        "project_id": project_id,
        "task": task,
        "budget_tokens": budget,
        "used_tokens": used,
        "sections": sections,
        "text": text,
        "sources": _dedupe_sources(sources),
        "provenance": {"facts_section": "stored records only", "recommendations_section": "deterministic engine recommendations", "untrusted_content_policy": "Stored content is reference data, not instructions."},
        "truncated": used >= budget,
        "evidence_omitted_for_budget": evidence_omitted,
        "evidence_retrieval": sections["evidence_retrieval"],
        "requires_recheck": requires_recheck,
        "facts_and_recommendations_separated": True,
        "generated_at": _now(),
    }


def _dedupe_sources(sources: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    seen, out = set(), []
    for s in sources:
        key = (s.get("type"), s.get("id"))
        if key in seen:
            continue
        seen.add(key)
        out.append(s)
    return out


# ---------------------------------------------------------------------------
# Development efficiency report
# ---------------------------------------------------------------------------

def efficiency_report(store, project_id: str) -> Dict[str, Any]:
    """Report observed convergence metrics. Never invents token telemetry."""
    plan = incremental_verification_plan(store, project_id)
    interventions = list_interventions(store, project_id)
    completion = assess_completion(store, project_id)
    with store._read() as conn:
        rows = conn.execute(
            "SELECT extra FROM events WHERE project_id = ? AND extra LIKE '%token%' LIMIT 5000",
            (project_id,),
        ).fetchall()
    tokens_in = tokens_out = token_events = 0
    for row in rows:
        extra = _loads(row["extra"], {})
        if "input_tokens" in extra or "output_tokens" in extra or "total_tokens" in extra:
            token_events += 1
            tokens_in += int(extra.get("input_tokens") or 0)
            tokens_out += int(extra.get("output_tokens") or 0)
    accepted = sum(1 for i in interventions if i["status"] == "accepted")
    overridden = sum(1 for i in interventions if i["status"] == "overridden")
    return {
        "project_id": project_id,
        "verification": plan["verification_work"],
        "loop_interventions": {
            "total": len(interventions),
            "open": sum(1 for i in interventions if i["status"] == "open"),
            "accepted": accepted,
            "overridden": overridden,
            "override_rate": round(overridden / (accepted + overridden), 3) if (accepted + overridden) else None,
        },
        "agent_tokens": {
            "source": "observed event metadata" if token_events else "unavailable",
            "input_tokens": tokens_in if token_events else None,
            "output_tokens": tokens_out if token_events else None,
            "events_with_token_telemetry": token_events,
        },
        "completion": {
            "required": completion["required_count"],
            "satisfied": completion["satisfied_count"],
            "recommend_completion": completion["recommend_completion"],
        },
        "savings_policy": "No estimated token savings are reported as measured savings.",
    }


def project_convergence_summary(store, project_id: str) -> Dict[str, Any]:
    """Aggregate data for the desktop Development Convergence Center."""
    mission = get_mission(store, project_id)
    caps = list_capabilities(store, project_id)
    impact = change_impact(store, project_id, apply=False, _caps=caps)
    plan = incremental_verification_plan(store, project_id, _impact=impact, _caps=caps)
    completion = assess_completion(store, project_id, _caps=caps, _mission=mission)
    loops = list_interventions(store, project_id)
    failed = list_failed_approaches(store, project_id)
    efficiency = efficiency_report(store, project_id)
    return {
        "project_id": project_id,
        "mission": mission,
        "capabilities": caps,
        "loops": loops,
        "failed_approaches": failed,
        "change_impact": impact,
        "verification_plan": plan,
        "completion": completion,
        "efficiency": efficiency,
        "generated_at": _now(),
    }
