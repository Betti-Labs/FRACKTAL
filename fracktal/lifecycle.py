"""Memory lifecycle management: importance, duplicates, contradictions, retention.

All content is treated as untrusted data. Nothing here executes imported text,
and automated cleanup only *archives* records (reversible); permanent deletion
requires an explicit user/agent action and writes an audit entry first.
"""

from __future__ import annotations

import json
import math
import re
import time
from collections import Counter, defaultdict
from typing import Any, Dict, List, Optional, Sequence, Tuple

from .store import (
    MEMORY_STATUSES,
    MEMORY_TYPES,
    StoreError,
    compress_text,
    sha256_text,
    symbol_profile,
)

IMPORTANT_TYPES = {
    "decision": 0.85,
    "verified_fact": 0.8,
    "failed_approach": 0.8,
    "error_resolution": 0.75,
    "constraint": 0.8,
    "discovery": 0.7,
    "checkpoint": 0.75,
    "plan": 0.65,
    "question": 0.6,
    "idea": 0.45,
    "assumption": 0.5,
    "note": 0.45,
}

NOISE_TAGS = {"noise", "ci", "log", "logs", "heartbeat", "debug", "scratch"}

_TOKEN_RE = re.compile(r"[a-z0-9_]{3,}")
_NEGATIVE_MARKERS = (
    " do not ",
    " don't ",
    " never ",
    " avoid ",
    " remove ",
    " disable ",
    " drop ",
    " replace ",
    " instead of ",
    " no longer ",
    " without ",
)


def score_importance(*, event_type: str = "note", memory_type: str = "note",
                     content: str = "", tags: Optional[Sequence[str]] = None,
                     explicit: Optional[float] = None) -> float:
    """Deterministic heuristic importance score in [0, 1].

    This is a transparent heuristic, not a learned model. Agents can override
    it by passing an explicit value.
    """
    if explicit is not None:
        return max(0.0, min(1.0, float(explicit)))
    score = IMPORTANT_TYPES.get(memory_type, 0.5)
    tag_set = {str(t).lower() for t in (tags or [])}
    if tag_set & NOISE_TAGS:
        score -= 0.2
    if "important" in tag_set or "critical" in tag_set or "must" in tag_set:
        score += 0.15
    text = content or ""
    lowered = f" {text.lower()} "
    if len(text) < 40:
        score -= 0.1
    if any(marker in lowered for marker in ("we decided", "must not", "constraint", "root cause", "confirmed")):
        score += 0.1
    if memory_type in {"verified_fact", "failed_approach", "constraint"} and tag_set & {"verified", "confirmed"}:
        score += 0.05
    if event_type == "checkpoint":
        score = max(score, 0.75)
    return round(max(0.0, min(1.0, score)), 3)


# ----------------------------------------------------------------------
# Duplicates
# ----------------------------------------------------------------------

def _normalize(content: str) -> str:
    text = re.sub(r"\s+", " ", (content or "").lower())
    text = re.sub(r"[^\w\s]", "", text)
    return text.strip()


def _tokens(text: str) -> set:
    return set(_TOKEN_RE.findall(text.lower()))


def _near_similarity(a: str, b: str) -> float:
    return _near_similarity_prepared(a, b, _tokens(a), _tokens(b), 0.0)


def _near_similarity_prepared(a: str, b: str, ta: set, tb: set, threshold: float = 0.0) -> float:
    """Near-duplicate similarity from precomputed token sets.

    Token-set Jaccard is computed once per pair with sets built once per record.
    The previous implementation re-tokenized both texts for every pair and ran
    difflib.SequenceMatcher on each candidate, which took ~17 s for 1,000
    records. Token Jaccard gives the same signal for punctuation/case/whitespace
    near duplicates and keeps health checks fast for large projects. The
    optional threshold argument is accepted for callers that pass it; the score
    is returned directly so the caller can compare it with the threshold.
    """
    if not a or not b:
        return 0.0
    if a == b:
        return 1.0
    if not ta or not tb:
        return 0.0
    union = len(ta | tb)
    return (len(ta & tb) / union) if union else 0.0


def find_duplicates(store, project_id: Optional[str] = None, near_threshold: float = 0.9) -> Dict[str, Any]:
    """Find exact and near-duplicate active memories. Report only; never deletes.

    Phase 16: exact duplicate groups use SQL GROUP BY on
    ``(project_id, content_sha256)``. Near-duplicate comparison loads only the
    latest 400 records per project with one batched content query instead of
    reading every record and opening one connection per record.
    """
    status_where = "status = 'active'"
    base_params: List[Any] = []
    if project_id:
        status_where += " AND project_id = ?"
        base_params.append(project_id)
    with store._read() as conn:
        # Phase 17: cover the GROUP BY with idx_events_dup_active so SQLite
        # never reads full event rows for the whole table.
        exact_groups_rows = conn.execute(
            f"SELECT project_id, content_sha256, "
            f"COUNT(*) AS c, MIN(created_at) AS first_at FROM events "
            f"INDEXED BY idx_events_dup_active "
            f"WHERE {status_where} GROUP BY project_id, content_sha256 "
            f"HAVING COUNT(*) > 1 ORDER BY project_id, first_at",
            base_params,
        ).fetchall()
        exact: List[Dict[str, Any]] = []
        for group in exact_groups_rows:
            if group["project_id"] is None:
                id_rows = conn.execute(
                    "SELECT id FROM events WHERE status = 'active' "
                    "AND project_id IS NULL AND content_sha256 = ? "
                    "ORDER BY created_at, rowid",
                    (group["content_sha256"],),
                ).fetchall()
            else:
                id_rows = conn.execute(
                    "SELECT id FROM events WHERE status = 'active' "
                    "AND project_id = ? AND content_sha256 = ? "
                    "ORDER BY created_at, rowid",
                    (group["project_id"], group["content_sha256"]),
                ).fetchall()
            ids = [row["id"] for row in id_rows]
            if len(ids) < 2:
                continue
            exact.append(
                {
                    "project_id": group["project_id"] or "",
                    "sha256": group["content_sha256"],
                    "ids": ids,
                    "count": len(ids),
                }
            )
        # Latest 400 records per project via the project/status/time index.
        # This replaces a window function over every row (~0.9 s at 100k rows).
        near_rows: List[Any] = []
        if project_id:
            project_keys = [project_id]
        else:
            project_keys = [
                row["project_id"]
                for row in conn.execute(
                    "SELECT DISTINCT project_id FROM events INDEXED BY idx_events_project_status_time "
                    "WHERE status = 'active'"
                ).fetchall()
            ]
        for project_key in project_keys:
            if project_key is None:
                project_rows = conn.execute(
                    "SELECT id, project_id, summary, content_sha256, created_at, tags "
                    "FROM events WHERE status = 'active' AND project_id IS NULL "
                    "ORDER BY created_at DESC, rowid DESC LIMIT 400"
                ).fetchall()
            else:
                project_rows = conn.execute(
                    "SELECT id, project_id, summary, content_sha256, created_at, tags "
                    "FROM events WHERE status = 'active' AND project_id = ? "
                    "ORDER BY created_at DESC, rowid DESC LIMIT 400",
                    (project_key,),
                ).fetchall()
            near_rows.extend(reversed(project_rows))
        near_rows.sort(key=lambda row: (row["project_id"] or "", row["created_at"]))

    by_project: Dict[str, List[Any]] = defaultdict(list)
    for row in near_rows:
        by_project[row["project_id"] or ""].append(row)
    all_items = [row for items in by_project.values() for row in items]
    try:
        records = store.retrieve_memories([row["id"] for row in all_items]) if all_items else {}
    except Exception:
        records = {}

    near: List[Dict[str, Any]] = []
    seen_exact_pairs = set()
    for project, items in by_project.items():
        texts = {}
        token_sets = {}
        for row in items:
            record = records.get(row["id"])
            text = _normalize(record["content"]) if record else ""
            text = text[:4000]
            texts[row["id"]] = text
            token_sets[row["id"]] = _tokens(text)
        for i in range(len(items)):
            for j in range(i + 1, len(items)):
                a, b = items[i], items[j]
                if a["content_sha256"] == b["content_sha256"]:
                    continue
                pair_key = tuple(sorted((a["id"], b["id"])))
                if pair_key in seen_exact_pairs:
                    continue
                if abs(len(texts[a["id"]]) - len(texts[b["id"]])) > max(200, 0.5 * max(len(texts[a["id"]]), len(texts[b["id"]]), 1)):
                    continue
                score = _near_similarity_prepared(texts[a["id"]], texts[b["id"]], token_sets[a["id"]], token_sets[b["id"]], near_threshold)
                if score >= near_threshold:
                    seen_exact_pairs.add(pair_key)
                    near.append(
                        {
                            "project_id": project,
                            "ids": [a["id"], b["id"]],
                            "similarity": round(score, 3),
                            "summaries": [a["summary"], b["summary"]],
                        }
                    )
    return {
        "project_id": project_id,
        "near_threshold": near_threshold,
        "exact_duplicate_groups": exact,
        "near_duplicates": near[:100],
        "exact_group_count": len(exact),
        "near_pair_count": len(near),
    }


# ----------------------------------------------------------------------
# Contradictions and stale information (review candidates only)
# ----------------------------------------------------------------------

def _polarity_tokens(text: str) -> set:
    return {t for t in _tokens(text) if len(t) >= 3}


def find_contradictions(store, project_id: Optional[str] = None) -> Dict[str, Any]:
    """Heuristic candidates for contradictory or repeated-failed-approach memories.

    Results are review suggestions. Fracktal never resolves contradictions
    automatically: a human or agent decides which record is right.
    """
    with store._read() as conn:
        where = "status = 'active'"
        params: List[Any] = []
        if project_id:
            where += " AND project_id = ?"
            params.append(project_id)
        rows = conn.execute(
            f"SELECT id, project_id, summary, event_type, memory_type, "
            f"content_sha256, created_at, tags FROM events WHERE {where} "
            f"ORDER BY created_at DESC LIMIT 5000",
            params,
        ).fetchall()
        decisions = conn.execute(
            f"SELECT d.id, d.project_id, d.title, d.rationale, d.status, d.event_id, d.created_at "
            f"FROM decisions d WHERE d.status IN ('open', 'accepted')"
            + (" AND d.project_id = ?" if project_id else "")
            + " ORDER BY d.created_at DESC LIMIT 1000",
            ([project_id] if project_id else []),
        ).fetchall()

    contradictions: List[Dict[str, Any]] = []
    for i in range(len(decisions)):
        for j in range(i + 1, len(decisions)):
            a, b = decisions[i], decisions[j]
            if (a["project_id"] or "") != (b["project_id"] or ""):
                continue
            ta, tb = _polarity_tokens(a["title"]), _polarity_tokens(b["title"])
            shared = ta & tb
            if len(shared) < 2:
                continue
            a_neg = any(m in f" {a['title'].lower()} " for m in _NEGATIVE_MARKERS)
            b_neg = any(m in f" {b['title'].lower()} " for m in _NEGATIVE_MARKERS)
            overlap = len(shared) / max(len(ta | tb), 1)
            if a_neg != b_neg and overlap >= 0.3:
                contradictions.append(
                    {
                        "kind": "decision_conflict",
                        "project_id": a["project_id"],
                        "ids": [a["id"], b["id"]],
                        "summaries": [a["title"], b["title"]],
                        "reason": "Two active decisions share topic words but have opposite polarity. Review which one is current.",
                        "needs_review": True,
                    }
                )

    # Active plans/decisions that repeat a previously failed approach.
    failed = [
        row for row in rows
        if (row["memory_type"] == "failed_approach" or "failed" in (row["tags"] or "").lower())
    ]
    planned = [
        row for row in rows
        if row["memory_type"] in {"plan", "idea", "assumption", "verified_fact", "decision"}
    ]
    for fail in failed[:200]:
        f_tokens = _polarity_tokens((fail["summary"] or "") + " " + " ".join(json.loads(fail["tags"] or "[]") if isinstance(fail["tags"], str) else (fail["tags"] or [])))
        if not f_tokens:
            continue
        for plan in planned[:400]:
            if (fail["project_id"] or "") != (plan["project_id"] or ""):
                continue
            p_tokens = _polarity_tokens(plan["summary"] or "")
            if not p_tokens:
                continue
            shared = f_tokens & p_tokens
            if len(shared) >= 2 and len(shared) / max(len(f_tokens), 1) >= 0.4:
                contradictions.append(
                    {
                        "kind": "possible_repeat_of_failed_approach",
                        "project_id": plan["project_id"],
                        "ids": [plan["id"], fail["id"]],
                        "summaries": [plan["summary"], fail["summary"]],
                        "reason": "An active plan/fact overlaps a recorded failed approach. Check before repeating it.",
                        "needs_review": True,
                    }
                )
                break
    return {
        "project_id": project_id,
        "candidates": contradictions[:100],
        "candidate_count": len(contradictions),
        "note": "Heuristic review candidates only. Verify before changing any record.",
    }


def _retention_policy(store, policy: Optional[Dict[str, Any]]) -> Dict[str, Any]:
    if policy is not None:
        return policy
    try:
        from .config import load_config

        return load_config().get("retention") or {}
    except Exception:
        return {}


def find_stale(store, project_id: Optional[str] = None, policy: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    pol = _retention_policy(store, policy)
    now = time.time()
    stale_deadline = now - float(pol.get("stale_decision_days", 90)) * 86400
    question_deadline = now - float(pol.get("stale_question_days", 30)) * 86400
    noise_deadline = now - float(pol.get("archive_noise_days", 90)) * 86400
    min_keep = float(pol.get("min_importance_keep", 0.35))
    low_deadline = now - float(pol.get("archive_low_importance_days", 180)) * 86400

    findings: List[Dict[str, Any]] = []
    last_expr = "MAX(created_at, COALESCE(updated_at, 0))"
    with store._read() as conn:
        where = "status = 'active'"
        params: List[Any] = []
        if project_id:
            where += " AND project_id = ?"
            params.append(project_id)
        # Phase 17 pushdown: four targeted range queries instead of one OR
        # over the whole events table. Each uses an index range or covering
        # index, so SQLite reads full event rows only for actual candidates.
        columns = (
            "id, project_id, event_type, memory_type, importance, tags, path, "
            "created_at, updated_at, rowid AS _rowid"
        )
        # Force index choice per scope. Without this, SQLite may pick a
        # cross-project importance index and read every matching row.
        time_index = "idx_events_project_status_time" if project_id else "idx_events_status_time"
        question_index = (
            "idx_events_project_memtype_status_time" if project_id else "idx_events_status_time"
        )
        candidate_queries = [
            (
                question_index,
                "memory_type = 'question' AND created_at < ? AND COALESCE(updated_at, 0) < ?",
                [question_deadline, question_deadline],
            ),
            (
                time_index,
                "created_at < ? AND COALESCE(updated_at, 0) < ? AND "
                "(tags LIKE ? OR tags LIKE ? OR tags LIKE ? OR tags LIKE ?)",
                [noise_deadline, noise_deadline, '%"noise"%', '%"ci"%', '%"log"%', '%"logs"%'],
            ),
            (
                time_index,
                "importance < ? AND created_at < ? AND COALESCE(updated_at, 0) < ?",
                [min_keep, low_deadline, low_deadline],
            ),
            (
                "idx_events_path_type_time",
                "path IS NOT NULL AND event_type NOT IN ('file_diff', 'checkpoint')",
                [],
            ),
        ]
        by_id: Dict[str, Any] = {}
        for index_name, condition, extra in candidate_queries:
            for row in conn.execute(
                f"SELECT {columns} FROM events INDEXED BY {index_name} "
                f"WHERE {where} AND {condition}",
                (*params, *extra),
            ).fetchall():
                by_id.setdefault(row["id"], row)
        rows = sorted(by_id.values(), key=lambda r: r["_rowid"])
        changed_paths: Dict[Tuple[str, str], float] = {}
        if project_id:
            changed_rows = conn.execute(
                "SELECT project_id, path, MAX(created_at) AS last FROM events "
                "WHERE event_type = 'file_diff' AND path IS NOT NULL AND project_id = ? "
                "GROUP BY project_id, path",
                (project_id,),
            ).fetchall()
        else:
            changed_rows = conn.execute(
                "SELECT project_id, path, MAX(created_at) AS last FROM events "
                "WHERE event_type = 'file_diff' AND path IS NOT NULL GROUP BY project_id, path"
            ).fetchall()
        for row in changed_rows:
            changed_paths[(row["project_id"] or "", row["path"])] = row["last"]
        decisions = conn.execute(
            "SELECT id, project_id, title, status, created_at, updated_at FROM decisions "
            "WHERE status IN ('open', 'accepted')"
            + (" AND project_id = ?" if project_id else ""),
            ([project_id] if project_id else []),
        ).fetchall()

    for dec in decisions:
        last = max(dec["created_at"], dec["updated_at"] or 0)
        if last < stale_deadline:
            findings.append(
                {
                    "kind": "stale_decision",
                    "id": dec["id"],
                    "project_id": dec["project_id"],
                    "summary": dec["title"],
                    "age_days": round((now - last) / 86400, 1),
                    "reason": "Active decision is older than the configured stale threshold.",
                }
            )
    for row in rows:
        tags = set(store._decode_json(row["tags"], []))
        last = max(row["created_at"], row["updated_at"] or 0)
        row_summary = None
        if row["memory_type"] == "question" and last < question_deadline:
            findings.append(
                {
                    "kind": "unresolved_question",
                    "id": row["id"],
                    "project_id": row["project_id"],
                    "summary": row_summary,
                    "age_days": round((now - last) / 86400, 1),
                    "reason": "Question is still open and older than the configured threshold.",
                }
            )
        protected = row["memory_type"] in set(pol.get("protect_types") or [])
        if (tags & {"noise", "ci", "log", "logs"}) and last < noise_deadline and not protected:
            findings.append(
                {
                    "kind": "old_noise",
                    "id": row["id"],
                    "project_id": row["project_id"],
                    "summary": row_summary,
                    "age_days": round((now - last) / 86400, 1),
                    "reason": "Noise-tagged record older than the archive threshold.",
                }
            )
        elif row["importance"] < min_keep and last < low_deadline and not protected:
            findings.append(
                {
                    "kind": "low_importance_old",
                    "id": row["id"],
                    "project_id": row["project_id"],
                    "summary": row_summary,
                    "age_days": round((now - last) / 86400, 1),
                    "reason": "Low-importance record older than the archive threshold.",
                }
            )
        if row["path"]:
            changed = changed_paths.get((row["project_id"] or "", row["path"]))
            if changed and changed > row["created_at"] and row["event_type"] not in {"file_diff", "checkpoint"}:
                findings.append(
                    {
                        "kind": "possibly_outdated",
                        "id": row["id"],
                        "project_id": row["project_id"],
                        "summary": row_summary,
                        "path": row["path"],
                        "reason": f"A newer file_diff exists for {row['path']}.",
                    }
                )
    # Fetch summaries only for the findings that are returned (up to 500).
    shown = findings[:500]
    needed_ids = [f["id"] for f in shown if f.get("summary") is None]
    if needed_ids:
        summaries: Dict[str, Any] = {}
        with store._read() as conn:
            for i in range(0, len(needed_ids), 400):
                chunk = needed_ids[i:i + 400]
                marks = ",".join("?" for _ in chunk)
                for row in conn.execute(
                    f"SELECT id, summary FROM events WHERE id IN ({marks})", chunk
                ).fetchall():
                    summaries[row["id"]] = row["summary"]
        for finding in shown:
            if finding.get("summary") is None:
                finding["summary"] = summaries.get(finding["id"])
    return {
        "project_id": project_id,
        "policy": pol,
        "findings": shown,
        "finding_count": len(findings),
        "note": "Stale items are candidates. Archiving is reversible; nothing is deleted.",
    }


def memory_health(store, project_id: Optional[str] = None, policy: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """Compute the memory health summary.

    Phase 16 adds a persistent cache keyed by the database write generation and
    the retention policy. Any committed write changes the generation, so the
    cache is correct across processes. A cache hit is reported with
    ``cached: true`` plus measured ``latency_ms``.
    """
    started = time.perf_counter()
    pol = _retention_policy(store, policy)
    policy_key = json.dumps(pol, sort_keys=True, default=str)
    cache_key = (project_id or "") + "|" + sha256_text(policy_key)[:16]
    with store._read() as conn:
        generation = store._generation(conn)
        try:
            row = conn.execute(
                "SELECT generation, payload FROM memory_health_cache WHERE cache_key = ?",
                (cache_key,),
            ).fetchone()
        except Exception:
            row = None
    if row is not None and int(row["generation"]) == generation:
        try:
            cached = json.loads(row["payload"])
            cached["cached"] = True
            cached["cache_generation"] = generation
            cached["latency_ms"] = round((time.perf_counter() - started) * 1000.0, 3)
            return cached
        except ValueError:
            pass
    result = _compute_memory_health(store, project_id, policy)
    result["cached"] = False
    result["cache_generation"] = generation
    result["latency_ms"] = round((time.perf_counter() - started) * 1000.0, 3)
    try:
        payload = json.dumps(
            {k: v for k, v in result.items() if k not in {"cached", "cache_generation", "latency_ms"}}
        )
        with store._telemetry_write() as conn:
            conn.execute(
                "INSERT INTO memory_health_cache(cache_key, generation, payload, created_at) "
                "VALUES (?, ?, ?, ?) ON CONFLICT(cache_key) DO UPDATE SET "
                "generation = excluded.generation, payload = excluded.payload, created_at = excluded.created_at",
                (cache_key, generation, payload, time.time()),
            )
    except Exception:
        pass
    return result


def _compute_memory_health(store, project_id: Optional[str] = None, policy: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    with store._read() as conn:
        where = ""
        params: List[Any] = []
        if project_id:
            where = " WHERE project_id = ?"
            params.append(project_id)
        total = conn.execute(f"SELECT COUNT(*) FROM events{where}", params).fetchone()[0]
        active = conn.execute(
            f"SELECT COUNT(*) FROM events{where + (' AND' if where else ' WHERE')} status = 'active'",
            params,
        ).fetchone()[0]
        archived = conn.execute(
            f"SELECT COUNT(*) FROM events{where + (' AND' if where else ' WHERE')} status = 'archived'",
            params,
        ).fetchone()[0]
        types: Dict[str, int] = {}
        for row in conn.execute(
            f"SELECT memory_type, COUNT(*) AS c FROM events{where} GROUP BY memory_type", params
        ).fetchall():
            types[row["memory_type"]] = row["c"]
        bucket_index = (
            "idx_events_project_status_importance" if project_id else "idx_events_status_importance"
        )
        bucket_row = conn.execute(
            f"SELECT "
            f"SUM(CASE WHEN importance >= 0.7 THEN 1 ELSE 0 END) AS high, "
            f"SUM(CASE WHEN importance >= 0.45 AND importance < 0.7 THEN 1 ELSE 0 END) AS medium, "
            f"SUM(CASE WHEN importance < 0.45 THEN 1 ELSE 0 END) AS low "
            f"FROM events INDEXED BY {bucket_index}"
            f"{where + (' AND' if where else ' WHERE')} status = 'active'",
            params,
        ).fetchone()
        buckets = {
            "high": int(bucket_row["high"] or 0),
            "medium": int(bucket_row["medium"] or 0),
            "low": int(bucket_row["low"] or 0),
        }
    duplicates = find_duplicates(store, project_id=project_id)
    stale = find_stale(store, project_id=project_id, policy=policy)
    contradictions = find_contradictions(store, project_id=project_id)
    score = 100.0
    score -= min(25, duplicates["exact_group_count"] * 5)
    score -= min(10, duplicates["near_pair_count"] * 2)
    score -= min(15, contradictions["candidate_count"] * 3)
    score -= min(10, sum(1 for f in stale["findings"] if f["kind"] in {"stale_decision", "unresolved_question"}) * 2)
    return {
        "project_id": project_id,
        "total": total,
        "active": active,
        "archived": archived,
        "types": types,
        "importance_buckets": buckets,
        "duplicates": {
            "exact_group_count": duplicates["exact_group_count"],
            "near_pair_count": duplicates["near_pair_count"],
        },
        "contradiction_candidates": contradictions["candidate_count"],
        "stale_candidates": stale["finding_count"],
        "health_score": round(max(0.0, score), 1),
        "health_score_note": "Heuristic score for review prioritisation, not a correctness measure.",
    }


# ----------------------------------------------------------------------
# Edit, archive, delete
# ----------------------------------------------------------------------

def set_archived(store, memory_id: str, archived: bool = True, agent_id: Optional[str] = None) -> Dict[str, Any]:
    status = "archived" if archived else "active"
    if status not in MEMORY_STATUSES:
        raise StoreError(f"Unknown status: {status}")
    now = store._now()
    with store._write() as conn:
        row = conn.execute(
            "SELECT id, project_id, status, search_text FROM events WHERE id = ?", (memory_id,)
        ).fetchone()
        if row is None:
            raise StoreError(f"Memory not found: {memory_id}")
        conn.execute("UPDATE events SET status = ?, updated_at = ? WHERE id = ?", (status, now, memory_id))
        conn.execute(
            "INSERT INTO audit_log(action, target_id, project_id, agent_id, detail, created_at) VALUES (?, ?, ?, ?, ?, ?)",
            ("archive" if archived else "restore", memory_id, row["project_id"], agent_id,
             json.dumps({"previous_status": row["status"]}), now),
        )
        # Archived records leave full-text search; restoring puts them back.
        if store._fts_available:
            try:
                conn.execute("DELETE FROM events_fts WHERE event_id = ?", (memory_id,))
                if not archived:
                    store._insert_fts(conn, memory_id, row["search_text"])
            except Exception:
                pass
    return {"id": memory_id, "status": status, "reversible": True}


def update_memory(
    store,
    memory_id: str,
    *,
    content: Optional[str] = None,
    summary: Optional[str] = None,
    tags: Optional[List[str]] = None,
    memory_type: Optional[str] = None,
    importance: Optional[float] = None,
    agent_id: Optional[str] = None,
) -> Dict[str, Any]:
    if memory_type is not None and memory_type not in MEMORY_TYPES:
        raise StoreError(f"Unknown memory_type: {memory_type}")
    with store._write() as conn:
        row = conn.execute("SELECT * FROM events WHERE id = ?", (memory_id,)).fetchone()
        if row is None:
            raise StoreError(f"Memory not found: {memory_id}")
        current_text = store._decode_text_row(row)
        new_content = current_text if content is None else str(content)
        new_summary = row["summary"] if summary is None else summary
        new_tags = store._decode_json(row["tags"], []) if tags is None else list(tags)
        new_type = row["memory_type"] if memory_type is None else memory_type
        new_importance = row["importance"] if importance is None else max(0.0, min(1.0, float(importance)))
        changed_content = new_content != current_text
        now = store._now()
        if changed_content or row["codec"] == "fractal":
            blob = compress_text(new_content)
            digest = sha256_text(new_content)
            symbols, fingerprint = symbol_profile(new_content)
            raw_bytes = len(new_content.encode("utf-8"))
            search_text = store._event_text_for_search(
                summary=new_summary, tags=new_tags, path=row["path"], source=row["source"], content=new_content
            )
            extra = store._decode_json(row["extra"], {})
            extra["edited"] = True
            extra["edited_at"] = now
            conn.execute(
                "UPDATE events SET codec = 'zlib', content_zlib = ?, stored_bytes = ?, raw_bytes = ?, "
                "content_sha256 = ?, symbols = ?, symbol_fingerprint = ?, search_text = ?, summary = ?, "
                "tags = ?, memory_type = ?, importance = ?, extra = ?, updated_at = ? WHERE id = ?",
                (
                    sqlite3_binary(blob), len(blob), raw_bytes, digest,
                    sqlite3_binary(store._pack_symbols(symbols)), fingerprint, search_text,
                    new_summary, json.dumps(new_tags), new_type, new_importance,
                    json.dumps(extra, default=str), now, memory_id,
                ),
            )
            if store._fts_available:
                try:
                    conn.execute("DELETE FROM events_fts WHERE event_id = ?", (memory_id,))
                except Exception:
                    pass
                if row["status"] == "active":
                    store._insert_fts(conn, memory_id, search_text)
        else:
            conn.execute(
                "UPDATE events SET summary = ?, tags = ?, memory_type = ?, importance = ?, updated_at = ? WHERE id = ?",
                (new_summary, json.dumps(new_tags), new_type, new_importance, now, memory_id),
            )
        conn.execute(
            "INSERT INTO audit_log(action, target_id, project_id, agent_id, detail, created_at) VALUES (?, ?, ?, ?, ?, ?)",
            ("edit", memory_id, row["project_id"], agent_id, json.dumps({"content_changed": changed_content}), now),
        )
    return {"id": memory_id, "updated": True, "content_changed": changed_content}


def sqlite3_binary(blob: bytes):
    import sqlite3

    return sqlite3.Binary(blob)


def delete_memory(store, memory_id: str, agent_id: Optional[str] = None) -> Dict[str, Any]:
    with store._write() as conn:
        row = conn.execute("SELECT id, project_id, summary, memory_type, codec FROM events WHERE id = ?", (memory_id,)).fetchone()
        if row is None:
            raise StoreError(f"Memory not found: {memory_id}")
        now = store._now()
        conn.execute(
            "INSERT INTO audit_log(action, target_id, project_id, agent_id, detail, created_at) VALUES (?, ?, ?, ?, ?, ?)",
            ("delete", memory_id, row["project_id"], agent_id,
             json.dumps({"summary": row["summary"], "memory_type": row["memory_type"]}), now),
        )
        conn.execute("DELETE FROM events WHERE id = ?", (memory_id,))
        if store._fts_available:
            try:
                conn.execute("DELETE FROM events_fts WHERE event_id = ?", (memory_id,))
            except Exception:
                pass
    cache = getattr(store, "_archive_cache", None)
    if cache:
        for key in [k for k in cache if k[0] == row["project_id"]]:
            cache.pop(key, None)
    return {
        "id": memory_id,
        "deleted": True,
        "was_fractal_archived": row["codec"] == "fractal",
        "note": "Frozen fractal archives keep the old bytes until the next compaction rebuilds the archive.",
    }


# ----------------------------------------------------------------------
# Retention (archive only, never delete)
# ----------------------------------------------------------------------

def apply_retention(store, project_id: Optional[str] = None, policy: Optional[Dict[str, Any]] = None,
                    dry_run: bool = False) -> Dict[str, Any]:
    pol = _retention_policy(store, policy)
    protect = set(pol.get("protect_types") or [])
    stale = find_stale(store, project_id=project_id, policy=pol)
    to_archive: List[str] = []
    for finding in stale["findings"]:
        if finding["kind"] in {"old_noise", "low_importance_old"}:
            to_archive.append(finding["id"])
    to_archive = sorted(set(to_archive))
    archived_ids: List[str] = []
    if not dry_run:
        for memory_id in to_archive:
            try:
                set_archived(store, memory_id, archived=True, agent_id="retention-policy")
                archived_ids.append(memory_id)
            except StoreError:
                continue
    return {
        "project_id": project_id,
        "dry_run": dry_run,
        "policy": pol,
        "protected_types": sorted(protect),
        "candidates": to_archive,
        "archived": archived_ids if not dry_run else [],
        "archived_count": len(archived_ids),
        "candidate_count": len(to_archive),
        "note": "Retention archives records only. Nothing is deleted; restore with archive_memory(archived=False).",
    }


# ----------------------------------------------------------------------
# Export / import
# ----------------------------------------------------------------------

def _export_where(store, project_id: Optional[str], include_private: bool, agent_id: Optional[str]) -> Tuple[str, List[Any]]:
    clauses = ["1=1"]
    params: List[Any] = []
    if project_id:
        clauses.append("project_id = ?")
        params.append(project_id)
    if not include_private:
        clauses.append("scope = 'shared'")
    elif agent_id:
        # Agent-scoped export: shared records plus this agent's private ones.
        vis_sql, vis_params = store._visibility_sql(agent_id, True)
        clauses.append(vis_sql)
        params.extend(vis_params)
    # Without agent_id, an explicit export includes private records too (owner export).
    return " AND ".join(clauses), params


def _export_record(store, row: Any) -> Dict[str, Any]:
    content = store._decode_text_row(row)
    meta = store._event_to_metadata(row)
    return {
        "id": row["id"],
        "content": content,
        "sha256": row["content_sha256"],
        "session_id": row["session_id"],
        "kind": row["kind"],
        "event_type": row["event_type"],
        "memory_type": row["memory_type"],
        "importance": row["importance"],
        "status": row["status"],
        "tags": meta["tags"],
        "source": row["source"],
        "path": row["path"],
        "summary": row["summary"],
        "agent_id": row["agent_id"],
        "scope": row["scope"],
        "extra": meta["extra"],
        "created_at": row["created_at"],
        "updated_at": row["updated_at"],
    }


def _export_decisions_and_checkpoints(store, project_id: Optional[str]) -> Tuple[List[Dict[str, Any]], List[Dict[str, Any]]]:
    with store._read() as conn:
        decision_rows = conn.execute(
            "SELECT * FROM decisions WHERE 1=1"
            + (" AND project_id = ?" if project_id else "")
            + " ORDER BY created_at",
            ([project_id] if project_id else []),
        ).fetchall()
        checkpoint_rows = conn.execute(
            "SELECT * FROM checkpoints WHERE 1=1"
            + (" AND project_id = ?" if project_id else "")
            + " ORDER BY created_at",
            ([project_id] if project_id else []),
        ).fetchall()
    decisions = [store._decision_row(row) for row in decision_rows]
    checkpoints = [
        {
            "id": row["id"],
            "project_id": row["project_id"],
            "session_id": row["session_id"],
            "agent_id": row["agent_id"],
            "summary": row["summary"],
            "plan": row["plan"],
            "state": store._decode_json(row["state"], {}),
            "content_event_id": row["content_event_id"],
            "parent_id": row["parent_id"],
            "created_at": row["created_at"],
        }
        for row in checkpoint_rows
    ]
    return decisions, checkpoints


def iter_export_records(store, project_id: Optional[str] = None, include_private: bool = True,
                        agent_id: Optional[str] = None, batch_size: int = 500):
    """Yield exported record dicts in keyset-paginated batches.

    Only ``batch_size`` rows and one decoded record are in memory at a time, so
    export memory stays bounded for any database size.
    """
    where, params = _export_where(store, project_id, include_private, agent_id)
    conn = store._connect()
    try:
        last_rowid = 0
        while True:
            rows = conn.execute(
                f"SELECT rowid AS _rowid, * FROM events WHERE rowid > ? AND {where} "
                f"ORDER BY rowid LIMIT ?",
                (last_rowid, *params, batch_size),
            ).fetchall()
            if not rows:
                break
            for row in rows:
                yield _export_record(store, row)
            last_rowid = int(rows[-1]["_rowid"])
            if len(rows) < batch_size:
                break
    finally:
        conn.close()


def write_export_json(store, out, project_id: Optional[str] = None, include_private: bool = True,
                      agent_id: Optional[str] = None) -> int:
    """Write the full ``fracktal-export`` JSON payload to a text stream.

    Memory stays bounded: records are written one at a time through
    :func:`iter_export_records` and never collected in a list. Returns the
    number of records written.
    """
    out.write(
        '{"format": "fracktal-export", "version": 1, "exported_at": '
        + json.dumps(time.time())
        + ', "project_id": '
        + json.dumps(project_id)
        + ', "records": ['
    )
    count = 0
    for record in iter_export_records(
        store, project_id=project_id, include_private=include_private, agent_id=agent_id
    ):
        if count:
            out.write(", ")
        out.write(json.dumps(record, ensure_ascii=False, default=str))
        count += 1
    decisions, checkpoints = _export_decisions_and_checkpoints(store, project_id)
    out.write('], "count": ' + str(count))
    out.write(', "decisions": ' + json.dumps(decisions, ensure_ascii=False, default=str))
    out.write(', "checkpoints": ' + json.dumps(checkpoints, ensure_ascii=False, default=str))
    out.write("}")
    return count


def export_memories(store, project_id: Optional[str] = None, include_private: bool = True,
                    agent_id: Optional[str] = None) -> Dict[str, Any]:
    """Export records, decisions and checkpoints as one JSON-serialisable payload."""
    records = list(
        iter_export_records(
            store, project_id=project_id, include_private=include_private, agent_id=agent_id
        )
    )
    decisions, checkpoints = _export_decisions_and_checkpoints(store, project_id)
    return {
        "format": "fracktal-export",
        "version": 1,
        "exported_at": time.time(),
        "project_id": project_id,
        "records": records,
        "decisions": decisions,
        "checkpoints": checkpoints,
        "count": len(records),
    }


def import_memories(store, payload: Dict[str, Any], project_id: Optional[str] = None,
                    dedupe: bool = True) -> Dict[str, Any]:
    """Import an export payload. Imported text is stored as untrusted data only."""
    if not isinstance(payload, dict) or payload.get("format") != "fracktal-export":
        raise StoreError("Not a Fracktal export payload (format != 'fracktal-export')")
    records = payload.get("records")
    if not isinstance(records, list):
        raise StoreError("Export payload has no records list")
    imported = 0
    duplicates = 0
    rejected: List[Dict[str, str]] = []
    existing: Dict[Tuple[str, str], str] = {}
    with store._read() as conn:
        for row in conn.execute("SELECT id, project_id, content_sha256 FROM events").fetchall():
            existing[(row["project_id"] or "", row["content_sha256"])] = row["id"]
    imported_ids: List[str] = []
    id_map: Dict[str, str] = {}
    for index, record in enumerate(records[:50_000]):
        if not isinstance(record, dict):
            rejected.append({"index": str(index), "error": "record is not an object"})
            continue
        content = record.get("content")
        if not isinstance(content, str) or len(content.encode("utf-8")) > 20 * 1024 * 1024:
            rejected.append({"index": str(index), "error": "invalid or oversized content"})
            continue
        digest = sha256_text(content)
        if record.get("sha256") and record["sha256"] != digest:
            rejected.append({"index": str(index), "error": "sha256 mismatch"})
            continue
        target_project = project_id or record.get("project_id")
        if target_project is not None and not isinstance(target_project, str):
            rejected.append({"index": str(index), "error": "invalid project_id"})
            continue
        key = (target_project or "", digest)
        if dedupe and key in existing:
            duplicates += 1
            continue
        memory_type = record.get("memory_type")
        if memory_type not in MEMORY_TYPES:
            memory_type = "note"
        event_type = record.get("event_type") if record.get("event_type") in {
            "note", "tool_run", "file_diff", "test_result", "checkpoint", "plan_update", "decision", "artifact"
        } else "note"
        visibility = record.get("scope") if record.get("scope") in {"shared", "private"} else "shared"
        agent_id = record.get("agent_id")
        if visibility == "private" and not agent_id:
            visibility = "shared"
        requested_id = record.get("id") if isinstance(record.get("id"), str) and len(record.get("id", "")) <= 128 else None
        if requested_id:
            with store._read() as conn:
                if conn.execute("SELECT 1 FROM events WHERE id = ?", (requested_id,)).fetchone():
                    requested_id = None  # id already used in another project; assign a new one
        used_id = None
        try:
            tags = [str(t) for t in (record.get("tags") or [])][:100]
            extra = record.get("extra") if isinstance(record.get("extra"), dict) else {}
            extra = {**extra, "imported": True}
            importance = record.get("importance")
            if not isinstance(importance, (int, float)):
                importance = None
            used_id = store.store_memory(
                content=content,
                tags=tags,
                session_id=record.get("session_id") if isinstance(record.get("session_id"), str) else None,
                kind=record.get("kind") if isinstance(record.get("kind"), str) else "text",
                project_id=target_project,
                event_type=event_type,
                source=record.get("source") if isinstance(record.get("source"), str) else "import",
                path=record.get("path") if isinstance(record.get("path"), str) else None,
                summary=record.get("summary") if isinstance(record.get("summary"), str) else None,
                extra_metadata=extra,
                agent_id=agent_id if isinstance(agent_id, str) else None,
                visibility=visibility,
                memory_id=requested_id,
                memory_type=memory_type,
                importance=importance,
            )
            # Preserve the original timestamps and status when provided.
            created_at = record.get("created_at")
            if isinstance(created_at, (int, float)) and math.isfinite(created_at):
                status = record.get("status") if record.get("status") in MEMORY_STATUSES else "active"
                with store._write() as conn:
                    conn.execute(
                        "UPDATE events SET created_at = ?, updated_at = ?, status = ? WHERE id = ?",
                        (float(created_at), float(created_at), status, used_id),
                    )
            existing[(target_project or "", digest)] = used_id
            imported += 1
            imported_ids.append(used_id)
            if isinstance(record.get("id"), str) and record.get("id"):
                id_map[record["id"]] = used_id
        except Exception as exc:
            rejected.append({"index": str(index), "error": str(exc)})
    # Decisions: remap ids when the same database already has them (another project).
    decision_imported = 0
    decision_id_map: Dict[str, str] = {}
    decisions_payload = [d for d in (payload.get("decisions") or []) if isinstance(d, dict)]
    for decision in decisions_payload:
        did = decision.get("id")
        if not isinstance(did, str) or not did:
            continue
        target_project = project_id or decision.get("project_id")
        with store._read() as conn:
            exists = conn.execute("SELECT 1 FROM decisions WHERE id = ?", (did,)).fetchone()
        if exists and target_project == decision.get("project_id"):
            decision_id_map[did] = did
        elif exists:
            decision_id_map[did] = f"{did}-imported-{len(decision_id_map) + 1:04d}"
        else:
            decision_id_map[did] = did
    with store._write() as conn:
        for decision in decisions_payload:
            did = decision.get("id")
            if not isinstance(did, str) or not did:
                continue
            new_did = decision_id_map.get(did, did)
            target_project = project_id or decision.get("project_id")
            if not isinstance(target_project, str):
                continue
            if new_did == did and conn.execute("SELECT 1 FROM decisions WHERE id = ?", (did,)).fetchone():
                continue  # same project: already imported
            if conn.execute("SELECT 1 FROM decisions WHERE id = ?", (new_did,)).fetchone():
                continue
            event_id = decision.get("event_id")
            event_id = id_map.get(event_id, event_id)
            if event_id and not conn.execute("SELECT 1 FROM events WHERE id = ?", (event_id,)).fetchone():
                event_id = None
            status = decision.get("status") if decision.get("status") in {"open", "accepted", "rejected", "superseded"} else "open"
            supersedes = decision.get("supersedes")
            supersedes = decision_id_map.get(supersedes, supersedes) if supersedes else None
            superseded_by = decision.get("superseded_by")
            superseded_by = decision_id_map.get(superseded_by, superseded_by) if superseded_by else None
            conn.execute(
                "INSERT OR IGNORE INTO decisions (id, project_id, session_id, agent_id, title, rationale, status, "
                "supersedes, superseded_by, tags, event_id, created_at, updated_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (
                    new_did, target_project, decision.get("session_id"), decision.get("agent_id"),
                    str(decision.get("title") or "Imported decision"), str(decision.get("rationale") or ""),
                    status, supersedes, superseded_by,
                    json.dumps(decision.get("tags") or []), event_id,
                    float(decision.get("created_at") or time.time()),
                    float(decision.get("updated_at") or time.time()),
                ),
            )
            decision_imported += 1
    checkpoint_imported = 0
    checkpoint_id_map: Dict[str, str] = {}
    for checkpoint in payload.get("checkpoints") or []:
        if not isinstance(checkpoint, dict):
            continue
        cid = checkpoint.get("id")
        if not isinstance(cid, str) or not cid:
            continue
        target_for_map = project_id or checkpoint.get("project_id")
        with store._read() as conn:
            exists = conn.execute("SELECT 1 FROM checkpoints WHERE id = ?", (cid,)).fetchone()
        if not exists:
            checkpoint_id_map[cid] = cid
        elif target_for_map == checkpoint.get("project_id"):
            checkpoint_id_map[cid] = cid
        else:
            checkpoint_id_map[cid] = f"{cid}-imported-{len(checkpoint_id_map) + 1:04d}"
    for checkpoint in payload.get("checkpoints") or []:
        if not isinstance(checkpoint, dict):
            continue
        cid = checkpoint.get("id")
        if not isinstance(cid, str) or not cid:
            continue
        new_cid = checkpoint_id_map.get(cid, cid)
        target_project = project_id or checkpoint.get("project_id")
        if not isinstance(target_project, str):
            continue
        with store._read() as conn:
            if conn.execute("SELECT 1 FROM checkpoints WHERE id = ?", (new_cid,)).fetchone():
                continue  # already exists (same project or previously imported)
        parent_id = checkpoint.get("parent_id")
        parent_id = checkpoint_id_map.get(parent_id, parent_id) if parent_id else None
        content_event_id = checkpoint.get("content_event_id")
        content_event_id = id_map.get(content_event_id, content_event_id) if content_event_id else None
        try:
            with store._write() as conn:
                conn.execute(
                    "INSERT OR IGNORE INTO checkpoints (id, project_id, session_id, agent_id, summary, plan, state, "
                    "content_event_id, parent_id, created_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                    (
                        new_cid, target_project, checkpoint.get("session_id"), checkpoint.get("agent_id"),
                        str(checkpoint.get("summary") or "Imported checkpoint"), checkpoint.get("plan"),
                        json.dumps(checkpoint.get("state") or {}, default=str),
                        content_event_id, parent_id,
                        float(checkpoint.get("created_at") or time.time()),
                    ),
                )
            checkpoint_imported += 1
        except Exception:
            continue
    store.audit(
        "import", project_id=project_id,
        detail={"imported": imported, "duplicates": duplicates, "rejected": len(rejected)},
    )
    return {
        "imported": imported,
        "duplicates_skipped": duplicates,
        "rejected": rejected[:100],
        "rejected_count": len(rejected),
        "decisions_imported": decision_imported,
        "checkpoints_imported": checkpoint_imported,
    }
