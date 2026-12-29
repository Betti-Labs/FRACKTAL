"""Phase 15 intelligence features.

Deterministic, local-only assembly helpers used by Fracktal Desktop and the
CLI:

* Memory Atlas (real stored relationships only),
* Agent Command Center data,
* Memory Time Machine (timeline, checkpoint compare, restore preview),
* Context Inspector (fractal vs conventional builders),
* Fractal Explorer (real FRK3 archive structures),
* Project Intelligence Briefing,
* Session Replay.

Nothing here invents relationships or calls an external model. Every factual
statement carries the id of the stored memory that supports it.
"""

from __future__ import annotations

import hashlib
import json
import math
import time
from collections import Counter, defaultdict
from typing import Any, Dict, Iterable, List, Optional, Sequence, Tuple

from .codec import estimate_tokens

FAIL_STATUSES = {"failed", "failure", "error", "timeout", "blocked", "cancelled", "errored", "fail"}
UNRESOLVED_TAGS = {"unresolved", "blocker", "blocking", "failed", "failure", "bug", "risk", "must"}
STRENGTH_TAGS = {"verified", "confirmed"}
ATLAS_KINDS = ("project", "session", "agent", "decision", "checkpoint", "event")
ATLAS_STATES = ("active", "archived", "superseded", "unresolved", "verified", "rejected")
STATUS_LEGEND = {
    "active": "Active record or accepted working item.",
    "archived": "Archived record. Still stored and reversible, hidden from default context.",
    "superseded": "Replaced by a newer decision. Kept for history, not current guidance.",
    "unresolved": "Open question, failed approach, failed test or blocking item without a known resolution.",
    "verified": "Verified fact or passed test result reported by an agent.",
    "rejected": "Decision that was explicitly rejected.",
}
STATUS_COLORS = {
    "active": "#00FF66",
    "archived": "#7c887f",
    "superseded": "#a9b2a4",
    "unresolved": "#e3b455",
    "verified": "#35e58a",
    "rejected": "#ff7f6e",
}


def _clip(text: Any, limit: int = 400) -> str:
    value = "" if text is None else str(text)
    return value if len(value) <= limit else value[: max(0, limit - 1)].rstrip() + "…"


def _event_extra(extra: Any) -> Dict[str, Any]:
    if isinstance(extra, dict):
        return extra
    if isinstance(extra, str):
        try:
            parsed = json.loads(extra)
            return parsed if isinstance(parsed, dict) else {}
        except Exception:
            return {}
    return {}


def _raw_event_state(row: Any, extra: Optional[Dict[str, Any]] = None) -> str:
    """Classify a stored event into one of ATLAS_STATES."""
    extra = extra if extra is not None else _event_extra(row["extra"])
    status = (row["status"] or "active").lower()
    if status == "archived":
        return "archived"
    event_type = (row["event_type"] or "note").lower()
    memory_type = (row["memory_type"] or "note").lower()
    tags = {str(t).lower() for t in (_json_list(row["tags"]) if not isinstance(row["tags"], list) else row["tags"])}
    result = str(extra.get("result") or extra.get("status") or "").strip().lower()
    if extra.get("superseded_by"):
        return "superseded"
    if memory_type == "verified_fact" or tags & STRENGTH_TAGS:
        return "verified"
    if event_type == "test_result":
        if result in FAIL_STATUSES:
            return "unresolved"
        if result in {"passed", "pass", "ok", "success"}:
            return "verified"
    if memory_type in {"failed_approach", "question"}:
        return "unresolved"
    if tags & UNRESOLVED_TAGS or result in FAIL_STATUSES:
        return "unresolved"
    return "active"


def _json_list(value: Any) -> List[Any]:
    if isinstance(value, list):
        return value
    if not value:
        return []
    try:
        parsed = json.loads(value)
        return parsed if isinstance(parsed, list) else []
    except Exception:
        return []


def _decision_state(decision: Dict[str, Any]) -> str:
    status = (decision.get("status") or "open").lower()
    if status == "superseded":
        return "superseded"
    if status == "rejected":
        return "rejected"
    if status == "accepted":
        return "verified"
    return "unresolved"


def _parse_list(value: Optional[str]) -> List[str]:
    if not value:
        return []
    return [part.strip() for part in str(value).split(",") if part.strip()]


# ----------------------------------------------------------------------
# Memory Atlas
# ----------------------------------------------------------------------

def build_atlas(
    store,
    project_id: Optional[str] = None,
    *,
    kinds: Optional[Sequence[str]] = None,
    state: Optional[str] = None,
    memory_type: Optional[str] = None,
    agent_id: Optional[str] = None,
    session_id: Optional[str] = None,
    query: Optional[str] = None,
    max_nodes: int = 600,
    max_events: int = 400,
) -> Dict[str, Any]:
    """Return a graph of stored knowledge with real, stored relationships.

    The graph is bounded per request so large projects stay responsive. Node
    counts come from SQL and ``truncated`` says when older records were not
    included. Edges are only created from stored ids: session, agent, project,
    decision evidence/supersession, checkpoint parent/content/state evidence
    references and restored-checkpoint links.
    """
    max_nodes = max(20, min(2500, int(max_nodes)))
    max_events = max(10, min(1500, int(max_events)))
    wanted_kinds = {k.lower() for k in (kinds or []) if k} & set(ATLAS_KINDS)
    if not wanted_kinds:
        wanted_kinds = set(ATLAS_KINDS)
    state = (state or "").strip().lower() or None
    if state and state not in ATLAS_STATES:
        state = None
    memory_type = (memory_type or "").strip() or None
    agent_id = (agent_id or "").strip() or None
    session_id = (session_id or "").strip() or None
    query = (query or "").strip() or None
    like = f"%{query.lower()}%" if query else None

    # ---- Load candidate rows (bounded) --------------------------------
    event_clauses = ["1=1"]
    event_params: List[Any] = []
    if project_id:
        event_clauses.append("project_id = ?")
        event_params.append(project_id)
    if memory_type:
        event_clauses.append("memory_type = ?")
        event_params.append(memory_type)
    if agent_id:
        event_clauses.append("agent_id = ?")
        event_params.append(agent_id)
    if session_id:
        event_clauses.append("session_id = ?")
        event_params.append(session_id)
    if query and ("event" in wanted_kinds or "agent" in wanted_kinds or "session" in wanted_kinds):
        event_clauses.append("(LOWER(COALESCE(summary, '')) LIKE ? OR LOWER(COALESCE(search_text, '')) LIKE ?)")
        event_params.extend([like, like])
    event_where = " AND ".join(event_clauses)
    with store._read() as conn:
        total_events = int(
            conn.execute(f"SELECT COUNT(*) FROM events WHERE {event_where}", event_params).fetchone()[0]
        )
        event_limit = max_events if query else min(max_events, 5000)
        rows = conn.execute(
            f"SELECT id, project_id, session_id, agent_id, scope, event_type, memory_type, status, "
            f"summary, tags, extra, importance, raw_bytes, codec, path, created_at, updated_at "
            f"FROM events WHERE {event_where} ORDER BY created_at DESC LIMIT ?",
            (*event_params, event_limit),
        ).fetchall()
        decision_clauses = ["1=1"]
        decision_params: List[Any] = []
        if project_id:
            decision_clauses.append("project_id = ?")
            decision_params.append(project_id)
        if agent_id:
            decision_clauses.append("(agent_id = ? OR agent_id IS NULL OR agent_id = '')")
            decision_params.append(agent_id)
        if session_id:
            decision_clauses.append("session_id = ?")
            decision_params.append(session_id)
        if query:
            decision_clauses.append("(LOWER(title) LIKE ? OR LOWER(rationale) LIKE ?)")
            decision_params.extend([like, like])
        decision_rows = conn.execute(
            f"SELECT * FROM decisions WHERE {' AND '.join(decision_clauses)} "
            f"ORDER BY created_at DESC LIMIT 300",
            decision_params,
        ).fetchall()
        checkpoint_clauses = ["1=1"]
        checkpoint_params: List[Any] = []
        if project_id:
            checkpoint_clauses.append("project_id = ?")
            checkpoint_params.append(project_id)
        if agent_id:
            checkpoint_clauses.append("(agent_id = ? OR agent_id IS NULL OR agent_id = '')")
            checkpoint_params.append(agent_id)
        if session_id:
            checkpoint_clauses.append("session_id = ?")
            checkpoint_params.append(session_id)
        if query:
            checkpoint_clauses.append(
                "(LOWER(COALESCE(summary, '')) LIKE ? OR LOWER(COALESCE(plan, '')) LIKE ? OR LOWER(COALESCE(state, '')) LIKE ?)"
            )
            checkpoint_params.extend([like, like, like])
        checkpoint_rows = conn.execute(
            f"SELECT id, project_id, session_id, agent_id, summary, plan, state, content_event_id, "
            f"parent_id, created_at FROM checkpoints WHERE {' AND '.join(checkpoint_clauses)} "
            f"ORDER BY created_at DESC LIMIT 200",
            checkpoint_params,
        ).fetchall()
        project_names = {row["project_id"] for row in rows if row["project_id"]}
        project_names |= {row["project_id"] for row in decision_rows if row["project_id"]}
        project_names |= {row["project_id"] for row in checkpoint_rows if row["project_id"]}

    # ---- Build nodes ---------------------------------------------------
    nodes: Dict[str, Dict[str, Any]] = {}
    edges: set = set()
    edge_list: List[Dict[str, Any]] = []
    matched: set = set()

    def add_edge(source: str, target: str, relation: str) -> None:
        if not source or not target or source == target:
            return
        key = (source, target, relation)
        if key in edges:
            return
        edges.add(key)
        edge_list.append({"source": source, "target": target, "relation": relation})

    def add_node(node_id: str, kind: str, label: str, **fields: Any) -> None:
        if node_id in nodes:
            return
        nodes[node_id] = {"id": node_id, "kind": kind, "label": label, **fields}

    if "project" in wanted_kinds:
        for name in sorted(project_names):
            add_node(
                f"project:{name}", "project", name,
                raw_id=name, project_id=name, state="active",
                summary=f"Project {name}",
            )

    # Sessions and agents are derived from stored rows, not invented.
    session_times: Dict[str, float] = {}
    session_projects: Dict[str, Optional[str]] = {}
    session_agents: Dict[str, set] = defaultdict(set)
    for row in list(rows) + list(decision_rows) + list(checkpoint_rows):
        sid = row["session_id"]
        if sid:
            session_times[sid] = max(session_times.get(sid, 0.0), float(row["created_at"] or 0))
            session_projects.setdefault(sid, row["project_id"])
            if "agent_id" in row.keys() and row["agent_id"]:
                session_agents[sid].add(row["agent_id"])

    if "session" in wanted_kinds:
        for sid, ts in sorted(session_times.items(), key=lambda kv: -kv[1]):
            add_node(
                f"session:{sid}", "session", f"Session {sid[:10]}",
                raw_id=sid, project_id=session_projects.get(sid), state="active",
                timestamp=ts, summary="Recorded session", agents=sorted(session_agents.get(sid, set())),
            )

    agent_ids: set = set()
    for row in rows:
        if row["agent_id"]:
            agent_ids.add(row["agent_id"])
    for row in decision_rows:
        if row["agent_id"]:
            agent_ids.add(row["agent_id"])
    for row in checkpoint_rows:
        if row["agent_id"]:
            agent_ids.add(row["agent_id"])
    if agent_id:
        agent_ids.add(agent_id)
    if "agent" in wanted_kinds:
        for aid in sorted(agent_ids):
            add_node(
                f"agent:{aid}", "agent", aid,
                raw_id=aid, state="active", summary="Agent reported activity",
            )

    # Limit events so the total node count stays bounded.
    included_event_ids: List[str] = []
    truncated = total_events > len(rows)
    if "event" in wanted_kinds:
        # Keep room for sessions/agents/decisions/checkpoints.
        event_budget = max(0, max_nodes - 100)
        for row in rows:
            if len(included_event_ids) >= event_budget:
                truncated = True
                break
            included_event_ids.append(row["id"])
        for row in rows:
            if row["id"] not in included_event_ids:
                continue
            extra = _event_extra(row["extra"])
            tags = _json_list(row["tags"])
            ev_state = _raw_event_state(row, extra)
            if state and ev_state != state:
                continue
            summary = row["summary"] or extra.get("tool_name") or row["memory_type"] or row["event_type"]
            add_node(
                f"event:{row['id']}", "event", _clip(summary, 80),
                raw_id=row["id"], project_id=row["project_id"], session_id=row["session_id"],
                agent_id=row["agent_id"], state=ev_state, memory_type=row["memory_type"],
                event_type=row["event_type"], timestamp=row["created_at"],
                summary=_clip(summary, 300), tags=tags, importance=row["importance"],
                raw_bytes=row["raw_bytes"], codec=row["codec"], path=row["path"],
                scope=row["scope"],
                state_note=(STATUS_LEGEND.get(ev_state, "")),
            )

    if "decision" in wanted_kinds:
        for row in decision_rows:
            decision = store._decision_row(row)
            dec_state = _decision_state(decision)
            if state and dec_state != state:
                continue
            summary = decision["title"]
            add_node(
                f"decision:{decision['id']}", "decision", _clip(summary, 90),
                raw_id=decision["id"], project_id=decision["project_id"],
                session_id=decision["session_id"], agent_id=decision["agent_id"],
                state=dec_state, status=decision["status"], summary=_clip(summary, 300),
                rationale=_clip(decision.get("rationale"), 500),
                timestamp=decision["created_at"], tags=decision.get("tags") or [],
                evidence_ids=[decision["event_id"]] if decision.get("event_id") else [],
                supersedes=decision.get("supersedes"), superseded_by=decision.get("superseded_by"),
                state_note=STATUS_LEGEND.get(dec_state, ""),
            )

    if "checkpoint" in wanted_kinds:
        for row in checkpoint_rows:
            summary = row["summary"] or "Checkpoint"
            ck_state = "active"
            if state and ck_state != state:
                continue
            state_obj = _json_list_or_dict(row["state"])
            evidence_ids = []
            if isinstance(state_obj, dict):
                for key in ("evidence_ids", "dependency_ids"):
                    for value in state_obj.get(key) or []:
                        if isinstance(value, str):
                            evidence_ids.append(value)
            add_node(
                f"checkpoint:{row['id']}", "checkpoint", _clip(summary, 90),
                raw_id=row["id"], project_id=row["project_id"], session_id=row["session_id"],
                agent_id=row["agent_id"], state=ck_state, summary=_clip(summary, 300),
                plan=_clip(row["plan"], 300), timestamp=row["created_at"],
                content_event_id=row["content_event_id"], parent_id=row["parent_id"],
                evidence_ids=evidence_ids,
                state_keys=sorted(state_obj.keys()) if isinstance(state_obj, dict) else [],
                state_note=STATUS_LEGEND.get(ck_state, ""),
            )

    # ---- Real relationships -------------------------------------------
    for node in list(nodes.values()):
        kind = node["kind"]
        pid = node.get("project_id")
        if kind in {"event", "decision", "checkpoint"}:
            sid = node.get("session_id")
            if sid and f"session:{sid}" in nodes:
                add_edge(f"session:{sid}", node["id"], "contains")
            aid = node.get("agent_id")
            if aid and f"agent:{aid}" in nodes:
                add_edge(f"agent:{aid}", node["id"], "authored")
            if pid and f"project:{pid}" in nodes:
                add_edge(f"project:{pid}", node["id"], "contains")
        elif kind == "session":
            aid_list = node.get("agents") or []
            for aid in aid_list:
                if f"agent:{aid}" in nodes:
                    add_edge(f"agent:{aid}", node["id"], "participated")
            if pid and f"project:{pid}" in nodes:
                add_edge(f"project:{pid}", node["id"], "contains")

    # Decision -> evidence event, supersession chain.
    with store._read() as conn:
        for row in decision_rows:
            node_id = f"decision:{row['id']}"
            if node_id not in nodes:
                continue
            if row["event_id"] and f"event:{row['event_id']}" in nodes:
                add_edge(node_id, f"event:{row['event_id']}", "evidences")
            if row["supersedes"] and f"decision:{row['supersedes']}" in nodes:
                add_edge(node_id, f"decision:{row['supersedes']}", "supersedes")
            if row["superseded_by"] and f"decision:{row['superseded_by']}" in nodes:
                add_edge(node_id, f"decision:{row['superseded_by']}", "superseded_by")
        for row in checkpoint_rows:
            node_id = f"checkpoint:{row['id']}"
            if node_id not in nodes:
                continue
            if row["content_event_id"] and f"event:{row['content_event_id']}" in nodes:
                add_edge(node_id, f"event:{row['content_event_id']}", "evidences")
            if row["parent_id"] and f"checkpoint:{row['parent_id']}" in nodes:
                add_edge(node_id, f"checkpoint:{row['parent_id']}", "parent_checkpoint")
            state_obj = _json_list_or_dict(row["state"])
            if isinstance(state_obj, dict):
                for key in ("evidence_ids", "dependency_ids"):
                    for value in state_obj.get(key) or []:
                        if isinstance(value, str):
                            for prefix in ("event:", "checkpoint:", "decision:"):
                                if f"{prefix}{value}" in nodes:
                                    add_edge(node_id, f"{prefix}{value}", "depends_on")
            # Extra stored links on events: restored_checkpoint_id / parent_id / checkpoint_id.
        for event_id in included_event_ids:
            node_id = f"event:{event_id}"
            row = next((r for r in rows if r["id"] == event_id), None)
            if row is None:
                continue
            extra = _event_extra(row["extra"])
            restored = extra.get("restored_checkpoint_id")
            if isinstance(restored, str) and f"checkpoint:{restored}" in nodes:
                add_edge(node_id, f"checkpoint:{restored}", "restored")
            parent_cp = extra.get("checkpoint_id")
            if isinstance(parent_cp, str) and f"checkpoint:{parent_cp}" in nodes:
                add_edge(node_id, f"checkpoint:{parent_cp}", "part_of_checkpoint")

    if query:
        for row in rows:
            if row["id"] in included_event_ids:
                matched.add(f"event:{row['id']}")
        for row in decision_rows:
            if f"decision:{row['id']}" in nodes:
                matched.add(f"decision:{row['id']}")
        for row in checkpoint_rows:
            if f"checkpoint:{row['id']}" in nodes:
                matched.add(f"checkpoint:{row['id']}")
        if query.lower() in {
            n["label"].lower() for n in nodes.values() if n["kind"] in {"project", "agent", "session"}
        }:
            matched |= {n["id"] for n in nodes.values() if n["kind"] in {"project", "agent", "session"}}

    # Prune edges that reference missing nodes.
    edge_list = [e for e in edge_list if e["source"] in nodes and e["target"] in nodes]
    node_list = list(nodes.values())
    by_kind = Counter(n["kind"] for n in node_list)
    by_state = Counter(n.get("state", "active") for n in node_list)
    return {
        "project_id": project_id,
        "nodes": node_list,
        "edges": edge_list,
        "counts": {
            "nodes": len(node_list),
            "edges": len(edge_list),
            "by_kind": dict(by_kind),
            "by_state": dict(by_state),
            "total_events": total_events,
        },
        "matched_ids": sorted(matched)[:2000],
        "truncated": bool(truncated or total_events > len(included_event_ids)),
        "filters": {
            "kinds": sorted(wanted_kinds), "state": state, "memory_type": memory_type,
            "agent_id": agent_id, "session_id": session_id, "query": query,
            "max_nodes": max_nodes, "max_events": max_events,
        },
        "status_legend": STATUS_LEGEND,
        "status_colors": STATUS_COLORS,
        "note": "Edges come only from stored ids and references. No connections are inferred.",
        "generated_at": time.time(),
    }


def _json_list_or_dict(value: Any) -> Any:
    if isinstance(value, (list, dict)):
        return value
    if not value:
        return {}
    try:
        parsed = json.loads(value)
        return parsed if isinstance(parsed, (list, dict)) else {}
    except Exception:
        return {}


# ----------------------------------------------------------------------
# Session listing and replay
# ----------------------------------------------------------------------

def list_sessions(store, project_id: Optional[str] = None, limit: int = 100) -> List[Dict[str, Any]]:
    limit = max(1, min(500, int(limit)))
    clauses = ["session_id IS NOT NULL", "session_id != ''"]
    params: List[Any] = []
    if project_id:
        clauses.append("project_id = ?")
        params.append(project_id)
    where = " AND ".join(clauses)
    with store._read() as conn:
        rows = conn.execute(
            f"SELECT session_id, COUNT(*) AS events, MIN(created_at) AS started_at, "
            f"MAX(created_at) AS ended_at, GROUP_CONCAT(DISTINCT agent_id) AS agents, "
            f"MAX(project_id) AS project_id, "
            f"SUM(CASE WHEN event_type = 'checkpoint' THEN 1 ELSE 0 END) AS checkpoints, "
            f"SUM(CASE WHEN memory_type = 'failed_approach' THEN 1 ELSE 0 END) AS failures, "
            f"SUM(CASE WHEN memory_type = 'decision' OR event_type = 'decision' THEN 1 ELSE 0 END) AS decisions, "
            f"SUM(CASE WHEN event_type = 'tool_run' THEN 1 ELSE 0 END) AS tool_runs "
            f"FROM events WHERE {where} GROUP BY session_id, project_id "
            f"ORDER BY MAX(created_at) DESC LIMIT ?",
            (*params, limit),
        ).fetchall()
    sessions: Dict[str, Dict[str, Any]] = {}
    for row in rows:
        sid = row["session_id"]
        item = sessions.setdefault(
            sid,
            {
                "session_id": sid,
                "project_id": row["project_id"],
                "started_at": row["started_at"],
                "ended_at": row["ended_at"],
                "events": 0, "checkpoints": 0, "failures": 0, "decisions": 0, "tool_runs": 0,
                "agents": set(), "has_checkpoint": False, "has_handoff": False,
            },
        )
        item["events"] += int(row["events"] or 0)
        item["checkpoints"] += int(row["checkpoints"] or 0)
        item["failures"] += int(row["failures"] or 0)
        item["decisions"] += int(row["decisions"] or 0)
        item["tool_runs"] += int(row["tool_runs"] or 0)
        item["started_at"] = min(item["started_at"], row["started_at"]) if item["started_at"] else row["started_at"]
        item["ended_at"] = max(item["ended_at"], row["ended_at"]) if item["ended_at"] else row["ended_at"]
        for aid in (row["agents"] or "").split(","):
            if aid:
                item["agents"].add(aid)
    # Checkpoints and session_end audits add handoff context.
    with store._read() as conn:
        cp_rows = conn.execute(
            "SELECT session_id, COUNT(*) AS c FROM checkpoints WHERE session_id IS NOT NULL "
            + ("AND project_id = ? " if project_id else "")
            + "GROUP BY session_id",
            ([project_id] if project_id else []),
        ).fetchall()
        for row in cp_rows:
            sid = row["session_id"]
            if sid in sessions:
                sessions[sid]["has_checkpoint"] = True
    audits = store.list_audit_log(project_id=project_id, limit=2000)
    for entry in audits:
        detail = entry.get("detail") or {}
        sid = detail.get("session_id") if isinstance(detail, dict) else None
        if sid in sessions and entry.get("action") in {"session_end", "session_end_hook"}:
            sessions[sid]["has_handoff"] = True
    result = []
    for item in sessions.values():
        item["agents"] = sorted(item["agents"])
        item["duration_seconds"] = round((item["ended_at"] or 0) - (item["started_at"] or 0), 3)
        result.append(item)
    result.sort(key=lambda s: s["ended_at"] or 0, reverse=True)
    return result


def build_replay(
    store,
    project_id: str,
    session_id: str,
    *,
    query: str = "",
    kinds: Optional[Sequence[str]] = None,
    agent_id: Optional[str] = None,
    limit: int = 1000,
) -> Optional[Dict[str, Any]]:
    """Return recorded session activity in chronological order.

    Only activity that an agent actually reported is shown. Fracktal cannot see
    conversation text or tool calls that were not stored.
    """
    limit = max(1, min(2000, int(limit)))
    with store._read() as conn:
        rows = conn.execute(
            "SELECT * FROM events WHERE project_id = ? AND session_id = ? ORDER BY created_at ASC LIMIT ?",
            (project_id, session_id, limit + 200),
        ).fetchall()
        decision_rows = conn.execute(
            "SELECT * FROM decisions WHERE project_id = ? AND session_id = ? ORDER BY created_at ASC",
            (project_id, session_id),
        ).fetchall()
        checkpoint_rows = conn.execute(
            "SELECT * FROM checkpoints WHERE project_id = ? AND session_id = ? ORDER BY created_at ASC",
            (project_id, session_id),
        ).fetchall()
        checkpoint_full_rows = [
            store._checkpoint_row(conn, row) for row in checkpoint_rows
        ]
    if not rows and not decision_rows and not checkpoint_rows:
        return None

    decision_event_ids = {r["event_id"] for r in decision_rows if r["event_id"]}
    checkpoint_event_ids = {r["content_event_id"] for r in checkpoint_rows if r["content_event_id"]}
    entries: List[Dict[str, Any]] = []

    for row in rows:
        if row["event_type"] == "decision" and row["id"] in decision_event_ids:
            continue
        if row["event_type"] == "checkpoint" and row["id"] in checkpoint_event_ids:
            continue
        extra = _event_extra(row["extra"])
        result_value = str(extra.get("result") or extra.get("status") or "").strip().lower()
        is_error = result_value in FAIL_STATUSES or row["memory_type"] == "failed_approach"
        if row["memory_type"] == "error_resolution":
            kind = "resolution"
        elif row["event_type"] == "tool_run":
            kind = "tool_run"
        elif row["event_type"] == "test_result":
            kind = "test"
        elif row["event_type"] == "file_diff":
            kind = "file_change"
        elif row["event_type"] == "plan_update" or row["memory_type"] == "plan":
            kind = "task_progress"
        elif row["event_type"] == "decision" or row["memory_type"] == "decision":
            kind = "decision"
        elif row["event_type"] == "checkpoint":
            kind = "checkpoint"
        else:
            kind = "memory_write"
        try:
            preview = store._decode_text_row(row)[:300]
        except Exception:
            preview = ""
        title = row["summary"] or extra.get("tool_name") or row["memory_type"] or row["event_type"]
        entries.append(
            {
                "id": f"event:{row['id']}",
                "timestamp": row["created_at"],
                "kind": kind,
                "title": _clip(title, 160),
                "summary": _clip(row["summary"], 200),
                "preview": preview,
                "agent_id": row["agent_id"],
                "event_type": row["event_type"],
                "memory_type": row["memory_type"],
                "status": row["status"],
                "state": _raw_event_state(row, extra),
                "path": row["path"],
                "evidence_id": row["id"],
                "error": bool(is_error),
                "extra": {
                    key: extra.get(key)
                    for key in ("tool_name", "status", "result", "test_name", "file_path", "plan")
                    if extra.get(key) is not None
                },
                "reported": True,
            }
        )
    for row in decision_rows:
        decision = store._decision_row(row)
        entries.append(
            {
                "id": f"decision:{decision['id']}",
                "timestamp": decision["created_at"],
                "kind": "decision",
                "title": _clip(decision["title"], 160),
                "summary": _clip(decision.get("rationale"), 300),
                "preview": decision.get("rationale") or "",
                "agent_id": decision.get("agent_id"),
                "event_type": "decision",
                "memory_type": "decision",
                "status": decision["status"],
                "state": _decision_state(decision),
                "path": None,
                "evidence_id": decision.get("event_id") or decision["id"],
                "error": False,
                "extra": {"decision_id": decision["id"], "status": decision["status"]},
                "reported": True,
            }
        )
    for row, checkpoint in zip(checkpoint_rows, checkpoint_full_rows):
        entries.append(
            {
                "id": f"checkpoint:{row['id']}",
                "timestamp": row["created_at"],
                "kind": "checkpoint",
                "title": _clip(row["summary"] or "Checkpoint", 160),
                "summary": _clip(row["plan"] or "", 300),
                "preview": checkpoint.get("content", "")[:300],
                "agent_id": row["agent_id"],
                "event_type": "checkpoint",
                "memory_type": "checkpoint",
                "status": "active",
                "state": "verified" if checkpoint.get("state", {}).get("verification") not in (None, "", "not recorded") else "active",
                "path": None,
                "evidence_id": row["content_event_id"] or row["id"],
                "error": False,
                "extra": {"checkpoint_id": row["id"], "plan": row["plan"], "state_keys": sorted((checkpoint.get("state") or {}).keys())},
                "reported": True,
            }
        )
    # Session end / handoff audit entries for this session.
    for entry in store.list_audit_log(project_id=project_id, limit=1000):
        if entry.get("action") not in {"session_end", "session_end_hook"}:
            continue
        detail = entry.get("detail") or {}
        if isinstance(detail, dict) and detail.get("session_id") == session_id:
            cp_id = entry.get("target_id")
            entries.append(
                {
                    "id": f"handoff:{entry['id']}",
                    "timestamp": entry.get("created_at"),
                    "kind": "handoff",
                    "title": "Session handoff recorded",
                    "summary": "Session end saved a recovery checkpoint." if entry["action"] == "session_end" else "Session end hook auto-saved a recovery checkpoint.",
                    "preview": "",
                    "agent_id": entry.get("agent_id"),
                    "event_type": entry["action"],
                    "memory_type": "handoff",
                    "status": "active",
                    "state": "verified",
                    "path": None,
                    "evidence_id": cp_id,
                    "error": False,
                    "extra": {"checkpoint_id": cp_id, "auto_saved": entry["action"] == "session_end_hook"},
                    "reported": True,
                }
            )

    entries.sort(key=lambda e: (e["timestamp"] or 0, e["id"]))
    wanted = {k.lower() for k in (kinds or []) if k}
    lowered_query = query.strip().lower()
    filtered: List[Dict[str, Any]] = []
    for entry in entries[:limit]:
        if wanted and entry["kind"] not in wanted:
            continue
        if agent_id and entry.get("agent_id") != agent_id:
            continue
        if lowered_query:
            hay = " ".join(
                str(entry.get(k) or "") for k in ("title", "summary", "preview", "event_type", "memory_type", "path")
            ).lower()
            if lowered_query not in hay:
                continue
        filtered.append(entry)
    counts = Counter(entry["kind"] for entry in entries)
    return {
        "project_id": project_id,
        "session_id": session_id,
        "entries": filtered,
        "counts": dict(counts),
        "errors": sum(1 for e in filtered if e.get("error")),
        "returned": len(filtered),
        "total": len(entries),
        "filters": {"query": query, "kinds": sorted(wanted), "agent_id": agent_id, "limit": limit},
        "note": (
            "Only activity reported by the agent is shown. Fracktal cannot see conversation text "
            "or tool calls that the agent did not record."
        ),
        "generated_at": time.time(),
    }


# ----------------------------------------------------------------------
# Memory Time Machine
# ----------------------------------------------------------------------

def build_timeline(store, project_id: str, limit: int = 200) -> Dict[str, Any]:
    sessions = list_sessions(store, project_id=project_id, limit=limit)
    checkpoints = []
    checkpoint_rows = store.list_checkpoints(project_id, limit=min(500, limit))
    for cp in checkpoint_rows:
        state_obj = cp.get("state") or {}
        checkpoints.append(
            {
                "id": cp["id"],
                "project_id": cp["project_id"],
                "session_id": cp.get("session_id"),
                "agent_id": cp.get("agent_id"),
                "summary": cp.get("summary"),
                "plan": cp.get("plan"),
                "state": state_obj,
                "state_keys": sorted(state_obj.keys()) if isinstance(state_obj, dict) else [],
                "parent_id": cp.get("parent_id"),
                "content_event_id": cp.get("content_event_id"),
                "created_at": cp.get("created_at"),
                "preview": _clip(cp.get("content"), 500),
            }
        )
    decisions = store.list_decisions(project_id, status=None, include_superseded=True, limit=min(500, limit))
    return {
        "project_id": project_id,
        "sessions": sessions,
        "checkpoints": checkpoints,
        "decisions": decisions,
        "counts": {
            "sessions": len(sessions),
            "checkpoints": len(checkpoints),
            "decisions": len(decisions),
            "superseded_decisions": sum(1 for d in decisions if d.get("status") == "superseded"),
        },
        "note": "Timeline is assembled from stored sessions, checkpoints and decisions. Nothing is deleted by restore or rollback.",
        "generated_at": time.time(),
    }


def _checkpoint_brief(cp: Dict[str, Any]) -> Dict[str, Any]:
    return {
        "id": cp["id"],
        "project_id": cp["project_id"],
        "summary": cp.get("summary"),
        "plan": cp.get("plan"),
        "session_id": cp.get("session_id"),
        "agent_id": cp.get("agent_id"),
        "created_at": cp.get("created_at"),
        "parent_id": cp.get("parent_id"),
        "state_keys": sorted((cp.get("state") or {}).keys()) if isinstance(cp.get("state"), dict) else [],
    }


def _diff_value(before: Any, after: Any) -> Dict[str, Any]:
    if isinstance(before, list) and isinstance(after, list):
        before_set = [json.dumps(v, sort_keys=True, default=str) for v in before]
        after_set = [json.dumps(v, sort_keys=True, default=str) for v in after]
        added = [json.loads(v) for v in after_set if v not in before_set]
        removed = [json.loads(v) for v in before_set if v not in after_set]
        return {"added": added, "removed": removed}
    return {"before": before, "after": after}


def compare_checkpoints(store, a_id: str, b_id: str) -> Dict[str, Any]:
    a = store.get_checkpoint(a_id)
    b = store.get_checkpoint(b_id)
    if a is None or b is None:
        missing = a_id if a is None else b_id
        raise ValueError(f"Checkpoint not found: {missing}")
    if a["project_id"] != b["project_id"]:
        raise ValueError("Checkpoints belong to different projects")
    if float(a["created_at"]) > float(b["created_at"]):
        a, b = b, a
    state_a = a.get("state") or {}
    state_b = b.get("state") or {}
    diff: Dict[str, Any] = {}
    for key in sorted(set(state_a) | set(state_b)):
        if key not in state_a:
            diff[key] = {"added_key": True, "after": state_b[key]}
        elif key not in state_b:
            diff[key] = {"removed_key": True, "before": state_a[key]}
        elif state_a[key] != state_b[key]:
            diff[key] = _diff_value(state_a[key], state_b[key])
    with store._read() as conn:
        rows = conn.execute(
            "SELECT id, event_type, memory_type, summary, agent_id, path, created_at, raw_bytes "
            "FROM events WHERE project_id = ? AND created_at > ? AND created_at <= ? "
            "ORDER BY created_at ASC LIMIT 300",
            (a["project_id"], float(a["created_at"]), float(b["created_at"])),
        ).fetchall()
        total_between = conn.execute(
            "SELECT COUNT(*) FROM events WHERE project_id = ? AND created_at > ? AND created_at <= ?",
            (a["project_id"], float(a["created_at"]), float(b["created_at"])),
        ).fetchone()[0]
        decision_rows = conn.execute(
            "SELECT * FROM decisions WHERE project_id = ? AND (created_at > ? OR updated_at > ?) "
            "AND created_at <= ? ORDER BY updated_at ASC LIMIT 100",
            (a["project_id"], float(a["created_at"]), float(a["created_at"]), float(b["created_at"])),
        ).fetchall()
    records = [
        {
            "id": r["id"], "event_type": r["event_type"], "memory_type": r["memory_type"],
            "summary": r["summary"], "agent_id": r["agent_id"], "path": r["path"],
            "created_at": r["created_at"], "raw_bytes": r["raw_bytes"],
        }
        for r in rows
    ]
    by_type = Counter(r["memory_type"] or r["event_type"] for r in rows)
    decisions = [store._decision_row(r) for r in decision_rows]
    checkpoints_between = [
        _checkpoint_brief(cp) for cp in store.list_checkpoints(a["project_id"], limit=200)
        if float(a["created_at"]) < float(cp["created_at"]) <= float(b["created_at"])
    ]
    checkpoints_between.sort(key=lambda cp: cp["created_at"] or 0)
    return {
        "project_id": a["project_id"],
        "a": _checkpoint_brief(a),
        "b": _checkpoint_brief(b),
        "state_diff": diff,
        "changed_keys": sorted(diff.keys()),
        "records_between": {
            "count": int(total_between),
            "returned": len(records),
            "by_type": dict(by_type),
            "items": records,
        },
        "decisions_changed": decisions,
        "checkpoints_between": checkpoints_between,
        "a_content": a.get("content") or "",
        "b_content": b.get("content") or "",
        "note": "Comparison uses stored checkpoint state, events and decisions. No data is modified.",
        "generated_at": time.time(),
    }


def preview_restore(store, checkpoint_id: str) -> Dict[str, Any]:
    checkpoint = store.get_checkpoint(checkpoint_id)
    if checkpoint is None:
        raise ValueError(f"Checkpoint not found: {checkpoint_id}")
    project_id = checkpoint["project_id"]
    latest_rows = store.list_checkpoints(project_id, limit=1)
    latest = latest_rows[0] if latest_rows else None
    own_event_id = checkpoint.get("content_event_id")
    after_sql = "project_id = ? AND created_at > ?"
    after_params: List[Any] = [project_id, float(checkpoint["created_at"])]
    if own_event_id:
        after_sql += " AND id != ?"
        after_params.append(own_event_id)
    with store._read() as conn:
        total_after = conn.execute(
            f"SELECT COUNT(*) FROM events WHERE {after_sql}",
            tuple(after_params),
        ).fetchone()[0]
        after_rows = conn.execute(
            "SELECT id, event_type, memory_type, summary, created_at FROM events "
            f"WHERE {after_sql} ORDER BY created_at DESC LIMIT 50",
            tuple(after_params),
        ).fetchall()
        decision_rows = conn.execute(
            "SELECT id, title, status, updated_at FROM decisions WHERE project_id = ? AND updated_at > ? "
            "ORDER BY updated_at DESC LIMIT 50",
            (project_id, float(checkpoint["created_at"])),
        ).fetchall()
    return {
        "project_id": project_id,
        "checkpoint": _checkpoint_brief(checkpoint),
        "checkpoint_content": checkpoint.get("content") or "",
        "checkpoint_state": checkpoint.get("state") or {},
        "latest_checkpoint": _checkpoint_brief(latest) if latest else None,
        "is_latest": bool(latest and latest["id"] == checkpoint_id),
        "records_after": {
            "count": int(total_after),
            "items": [
                {"id": r["id"], "event_type": r["event_type"], "memory_type": r["memory_type"],
                 "summary": r["summary"], "created_at": r["created_at"]}
                for r in after_rows
            ],
        },
        "decisions_after": [dict(r) for r in decision_rows],
        "effects": {
            "restore": "Appends a restore record with this checkpoint's content, plan and state. Existing history is kept.",
            "rollback": "Creates a new checkpoint that reverts the working set to this checkpoint. History is append-only.",
        },
        "safety": "A database backup is created before restore or rollback. Nothing is deleted or overwritten silently.",
        "generated_at": time.time(),
    }


# ----------------------------------------------------------------------
# Context Inspector
# ----------------------------------------------------------------------

def _conventional_items(result: Dict[str, Any]) -> List[Dict[str, Any]]:
    items: List[Dict[str, Any]] = []
    sections = result.get("sections") or {}
    cp = sections.get("checkpoint")
    if cp:
        content = cp.get("content") or ""
        items.append(
            {
                "id": cp.get("id") or "",
                "event_type": "checkpoint",
                "summary": cp.get("summary") or "Checkpoint",
                "role": "checkpoint",
                "critical": True,
                "tokens": estimate_tokens(content),
                "full": True,
                "reasons": ["Latest checkpoint (highest priority)"],
                "relevance": None,
                "evidence_ids": [cp.get("id")] if cp.get("id") else [],
                "occurrences": [],
            }
        )
    for decision_line in sections.get("decisions") or []:
        items.append(
            {
                "id": "",
                "event_type": "decision",
                "summary": _clip(decision_line, 160),
                "role": "decision",
                "critical": True,
                "tokens": estimate_tokens(str(decision_line)),
                "full": True,
                "reasons": ["Active decision (not superseded)"],
                "relevance": None,
                "evidence_ids": [],
                "occurrences": [],
            }
        )
    for item in sections.get("relevant") or []:
        items.append(
            {
                "id": item.get("id") or "",
                "event_type": item.get("event_type"),
                "summary": item.get("summary") or "",
                "role": "evidence",
                "critical": False,
                "tokens": estimate_tokens(item.get("content") or ""),
                "full": "truncated" not in (item.get("content") or ""),
                "reasons": [f"Query match (score {item.get('score')})"],
                "relevance": item.get("score"),
                "evidence_ids": [item.get("id")] if item.get("id") else [],
                "occurrences": [],
            }
        )
    for item in sections.get("recent") or []:
        items.append(
            {
                "id": item.get("id") or "",
                "event_type": item.get("event_type"),
                "summary": item.get("summary") or "",
                "role": "evidence",
                "critical": False,
                "tokens": estimate_tokens(item.get("content") or ""),
                "full": "truncated" not in (item.get("content") or ""),
                "reasons": ["Recent evidence filling remaining budget"],
                "relevance": None,
                "evidence_ids": [item.get("id")] if item.get("id") else [],
                "occurrences": [],
            }
        )
    return items


def inspect_context(
    store,
    project_id: str,
    *,
    query: Optional[str] = None,
    token_budget: int = 1500,
    mode: str = "expanded",
    agent_id: Optional[str] = None,
    include_private: bool = True,
    include_conventional: bool = True,
) -> Dict[str, Any]:
    """Preview exactly what Fracktal selects for an agent, with reasons."""
    token_budget = int(token_budget)
    if token_budget <= 0:
        raise ValueError("token_budget must be positive")
    if token_budget > 1_000_000:
        raise ValueError("token_budget is too large (1,000,000 maximum)")
    if mode not in {"expanded", "outline"}:
        raise ValueError("mode must be 'expanded' or 'outline'")
    query = (query or "").strip() or None

    started = time.perf_counter()
    fractal = store.build_fractal_context(
        project_id,
        query=query,
        token_budget=token_budget,
        agent_id=agent_id,
        include_private=include_private,
        mode=mode,
        record_stat=False,
    )
    fractal_latency = (time.perf_counter() - started) * 1000.0

    # Relevance scores come from the real structural search, when a query exists.
    scores: Dict[str, float] = {}
    if query:
        try:
            for result in store.search_memories(
                query, limit=60, project_id=project_id, agent_id=agent_id, include_private=include_private
            ):
                scores[result.id] = round(float(result.score), 4)
        except Exception:
            scores = {}

    refs_by_id = {ref["id"]: ref for ref in fractal.get("references") or []}
    selected_items: List[Dict[str, Any]] = []
    for item in fractal.get("items") or []:
        role = item.get("role") or "evidence"
        reasons: List[str] = []
        if role == "checkpoint":
            reasons.append("Latest checkpoint (highest priority)")
        elif role == "constraint":
            reasons.append("Critical constraint, failure or unresolved item")
        elif role == "decision":
            reasons.append("Active decision (not superseded)")
        elif role == "decision_history":
            reasons.append("Superseded decision history relevant to the query")
        else:
            if item.get("id") in scores:
                reasons.append("Query match (structural search)")
            else:
                reasons.append("Recent evidence filling remaining budget")
        if item.get("supersedes"):
            reasons.append("Supersedes an older decision")
        if item.get("occurrences"):
            reasons.append(f"Merged {len(item['occurrences'])} duplicate occurrence(s)")
        if not item.get("full"):
            reasons.append("Compact/title-only representation" if mode == "outline" else "Truncated to fit budget")
        selected_items.append(
            {
                **{k: item.get(k) for k in ("id", "event_type", "summary", "role", "full", "tokens", "critical", "evidence_ids", "occurrences", "supersedes")},
                "reasons": reasons,
                "relevance": scores.get(item.get("id")),
                "reference_reasons": (refs_by_id.get(item.get("id")) or {}).get("reasons", []),
            }
        )

    # Excluded / deferred information = every card that did not fully fit.
    included_ids = set(fractal.get("included_ids") or [])
    excluded: List[Dict[str, Any]] = []
    for ref in fractal.get("references") or []:
        rid = ref.get("id")
        if rid in included_ids and "budget-truncated" not in (ref.get("reasons") or []):
            continue
        reason_list = ref.get("reasons") or []
        status = "budget-truncated" if "budget-truncated" in reason_list else (
            "outline-reference" if "outline" in reason_list else "excluded-by-budget"
        )
        if rid in {e.get("id") for e in excluded}:
            continue
        excluded.append(
            {
                "id": rid,
                "event_type": ref.get("event_type"),
                "summary": ref.get("summary") or "",
                "role": ref.get("role"),
                "reasons": reason_list,
                "status": status,
                "relevance": scores.get(rid),
            }
        )

    critical = fractal.get("critical") or {}
    duplicates = fractal.get("duplicates") or {}
    fractal_view = {
        "builder": "fractal",
        "representation": mode,
        "budget_tokens": token_budget,
        "used_tokens": int(fractal.get("used_tokens") or 0),
        "latency_ms": round(fractal_latency, 2),
        "items": selected_items,
        "excluded": excluded,
        "counts": fractal.get("counts") or {},
        "critical": critical,
        "critical_overflow": critical.get("overflow") or [],
        "duplicates": {
            "merged_count": int(duplicates.get("merged_count") or 0),
            "groups": duplicates.get("groups") or [],
        },
        "omitted_items": fractal.get("omitted_items", 0),
        "truncated": bool(fractal.get("truncated")),
        "method": fractal.get("method"),
        "text": fractal.get("text") or "",
    }

    conventional_view = None
    if include_conventional:
        started_c = time.perf_counter()
        conventional = store.build_context(
            project_id,
            query=query,
            token_budget=token_budget,
            agent_id=agent_id,
            include_private=include_private,
            record_stat=False,
        )
        conventional_latency = (time.perf_counter() - started_c) * 1000.0
        conventional_items = _conventional_items(conventional)
        conventional_view = {
            "builder": "conventional",
            "budget_tokens": token_budget,
            "used_tokens": int(conventional.get("used_tokens") or 0),
            "latency_ms": round(conventional_latency, 2),
            "items": conventional_items,
            "omitted_items": conventional.get("omitted_items", 0),
            "truncated": bool(conventional.get("truncated")),
            "duplicate_elimination": False,
            "critical_protection": False,
            "method": conventional.get("method"),
            "text": conventional.get("text") or "",
        }

    comparison: Dict[str, Any] = {
        "measurement_kind": "estimated_context_size",
        "token_method": "estimate_tokens (ceil(chars/4))",
        "fractal_used_tokens": fractal_view["used_tokens"],
        "conventional_used_tokens": conventional_view["used_tokens"] if conventional_view else None,
        "budget_tokens": token_budget,
        "estimated_token_reduction_percent": None,
        "estimated_token_difference": None,
        "fractal_latency_ms": fractal_view["latency_ms"],
        "conventional_latency_ms": conventional_view["latency_ms"] if conventional_view else None,
        "measured_end_to_end_agent_token_savings": None,
        "note": (
            "Compares the size of the generated context pack using Fracktal's estimator. "
            "This is estimated context-size reduction, NOT measured end-to-end agent token savings. "
            "No provider token usage is collected."
        ),
    }
    if conventional_view and conventional_view["used_tokens"] > 0:
        diff = conventional_view["used_tokens"] - fractal_view["used_tokens"]
        comparison["estimated_token_difference"] = diff
        comparison["estimated_token_reduction_percent"] = round(diff / conventional_view["used_tokens"] * 100.0, 1)

    return {
        "project_id": project_id,
        "query": query,
        "token_budget": token_budget,
        "mode": mode,
        "agent_id": agent_id,
        "fractal": fractal_view,
        "conventional": conventional_view,
        "comparison": comparison,
        "generated_at": time.time(),
    }


# ----------------------------------------------------------------------
# Fractal Explorer
# ----------------------------------------------------------------------

_CODEC_NAMES = {0: "raw", 1: "zlib", 2: "zstd", 3: "brotli", 4: "lzma"}


def _rule_raw_bytes(nodes: Sequence[Sequence[Any]]) -> List[int]:
    lengths: List[int] = [0] * len(nodes)
    for index, node in enumerate(nodes):
        if not isinstance(node, list) or not node:
            continue
        if node[0] == "c":
            lengths[index] = int(node[1] or 0)
        elif node[0] == "r" and len(node) >= 3:
            left, right = int(node[1]), int(node[2])
            if 0 <= left < index and 0 <= right < index:
                lengths[index] = lengths[left] + lengths[right]
    return lengths


def fractal_overview(
    store,
    project_id: Optional[str] = None,
    *,
    record_limit: int = 120,
    rule_limit: int = 40,
    chunk_limit: int = 24,
    template_limit: int = 24,
) -> Dict[str, Any]:
    """Inspect real FRK3 archive structures for a project."""
    with store._read() as conn:
        if project_id:
            archive_rows = conn.execute(
                "SELECT project_id, record_count, raw_bytes, archive_bytes, config, stats, archive_sha256, created_at "
                "FROM fractal_archives WHERE project_id = ?",
                (project_id,),
            ).fetchall()
        else:
            archive_rows = conn.execute(
                "SELECT project_id, record_count, raw_bytes, archive_bytes, config, stats, archive_sha256, created_at "
                "FROM fractal_archives ORDER BY created_at DESC LIMIT 100"
            ).fetchall()
    archives = [
        {
            "project_id": row["project_id"],
            "record_count": row["record_count"],
            "raw_bytes": row["raw_bytes"],
            "archive_bytes": row["archive_bytes"],
            "ratio": round(row["raw_bytes"] / row["archive_bytes"], 3) if row["archive_bytes"] else 1.0,
            "created_at": row["created_at"],
        }
        for row in archive_rows
    ]
    jobs = [job for job in store.list_jobs(limit=50) if job.get("kind") == "compaction" and (not project_id or job.get("project_id") == project_id)]
    base: Dict[str, Any] = {
        "project_id": project_id,
        "available": bool(archive_rows) if project_id else False,
        "archives": archives,
        "compaction_jobs": jobs[:10],
        "generated_at": time.time(),
    }
    if not project_id:
        return base
    if not archive_rows:
        stats = store.get_stats()
        with store._read() as conn:
            inline = conn.execute(
                "SELECT COALESCE(SUM(stored_bytes), 0) FROM events WHERE project_id = ? AND codec != 'fractal'",
                (project_id,),
            ).fetchone()[0]
            fractal_events = conn.execute(
                "SELECT COUNT(*) FROM events WHERE project_id = ? AND codec = 'fractal'",
                (project_id,),
            ).fetchone()[0]
            raw = conn.execute(
                "SELECT COALESCE(SUM(raw_bytes), 0) FROM events WHERE project_id = ?", (project_id,)
            ).fetchone()[0]
        base.update(
            {
                "archive": None,
                "events_fractal": int(fractal_events),
                "inline_bytes": int(inline),
                "raw_bytes": int(raw),
                "physical": {
                    "raw_bytes": int(raw),
                    "inline_stored_bytes": int(inline),
                    "archive_bytes": 0,
                    "physical_bytes": int(inline),
                    "savings_bytes": max(0, int(raw) - int(inline)),
                    "ratio": round(int(raw) / int(inline), 3) if inline else 1.0,
                },
                "health": {"healthy": True if fractal_events == 0 else False, "note": "No fractal archive yet. Records are stored inline with zlib."},
                "message": "No fractal archive exists for this project yet. Start compaction to build one.",
            }
        )
        return base

    row = archive_rows[0]
    archive_blob = None
    with store._read() as conn:
        full = conn.execute(
            "SELECT archive FROM fractal_archives WHERE project_id = ?", (project_id,)
        ).fetchone()
        if full is not None:
            archive_blob = bytes(full["archive"])
        inline = conn.execute(
            "SELECT COALESCE(SUM(stored_bytes), 0) FROM events WHERE project_id = ? AND codec != 'fractal'",
            (project_id,),
        ).fetchone()[0]
        fractal_events = conn.execute(
            "SELECT COUNT(*) FROM events WHERE project_id = ? AND codec = 'fractal'",
            (project_id,),
        ).fetchone()[0]
        raw = conn.execute(
            "SELECT COALESCE(SUM(raw_bytes), 0) FROM events WHERE project_id = ?", (project_id,)
        ).fetchone()[0]
        event_ids = {
            r["id"] for r in conn.execute(
                "SELECT id FROM events WHERE project_id = ? AND codec = 'fractal'", (project_id,)
            ).fetchall()
        }
    stored_sha = row["archive_sha256"]
    actual_sha = hashlib.sha256(archive_blob or b"").hexdigest() if archive_blob is not None else ""
    stats = _json_list_or_dict(row["stats"])
    config = _json_list_or_dict(row["config"])
    health: Dict[str, Any] = {
        "archive_sha256_matches": bool(archive_blob is not None and actual_sha == stored_sha),
        "stored_sha256": stored_sha,
        "actual_sha256": actual_sha,
        "record_count_in_archive": 0,
        "fractal_event_rows": int(fractal_events),
        "missing_event_ids": [],
        "sample_decode_ok": None,
        "header_ok": False,
        "healthy": False,
    }
    detail: Dict[str, Any] = {
        "available": True,
        "archive": {
            "project_id": project_id,
            "created_at": row["created_at"],
            "archive_bytes": int(row["archive_bytes"]),
            "actual_archive_bytes": len(archive_blob or b""),
            "raw_bytes": int(row["raw_bytes"]),
            "record_count": int(row["record_count"]),
            "ratio": round(int(row["raw_bytes"]) / int(row["archive_bytes"]), 3) if row["archive_bytes"] else 1.0,
            "sha256": stored_sha,
            "config": config,
            "stats": stats,
        },
    }
    try:
        from .fractal import FractalReader

        reader = FractalReader(archive_blob or b"")
        header = reader.header
        nodes = header.get("nodes") or []
        templates_raw = header.get("templates") or []
        records = header.get("records") or []
        blocks = getattr(reader, "_blocks", []) or []
        health["header_ok"] = True
        health["record_count_in_archive"] = len(records)
        archive_ids = set(reader.records)
        missing_ids = sorted(event_ids - archive_ids)
        orphan_ids = sorted(archive_ids - event_ids)
        health["missing_event_ids"] = missing_ids[:50]
        health["orphan_record_ids"] = orphan_ids[:50]
        if reader.records:
            sample_id = sorted(reader.records)[0]
            try:
                reader.decode_record(sample_id)
                health["sample_decode_ok"] = True
            except Exception as exc:
                health["sample_decode_ok"] = False
                health["sample_decode_error"] = str(exc)
        health["healthy"] = bool(
            health["archive_sha256_matches"]
            and not missing_ids
            and health["sample_decode_ok"] is not False
        )

        rule_lengths = _rule_raw_bytes(nodes)
        node_refs: Counter = Counter()
        rule_refs: Counter = Counter()
        chunk_usage: Counter = Counter()
        representations = Counter()
        template_usage: Counter = Counter()
        record_entries: List[Dict[str, Any]] = []
        for rec in records[: max(1, min(len(records), record_limit))]:
            if not rec:
                continue
            rid, kind = rec[0], rec[1]
            if kind == "g" and len(rec) >= 5:
                ids = rec[2] or []
                representations["graph"] += 1
                for nid in ids:
                    node_refs[nid] += 1
                    if 0 <= nid < len(nodes) and nodes[nid][0] == "c":
                        chunk_usage[nid] += 1
                record_entries.append(
                    {
                        "id": rid, "representation": "graph", "raw_len": rec[3],
                        "sha256": rec[4], "nodes": len(ids), "node_ids": list(ids)[:30],
                    }
                )
            elif kind == "t" and len(rec) >= 7:
                tid = rec[2]
                representations["template"] += 1
                template_usage[tid] += 1
                record_entries.append(
                    {
                        "id": rid, "representation": "template", "raw_len": rec[3],
                        "sha256": rec[4], "template": tid, "residual_bytes": rec[6],
                    }
                )
            elif kind == "i" and len(rec) >= 5:
                representations["inline"] += 1
                record_entries.append(
                    {
                        "id": rid, "representation": "inline", "raw_len": rec[2],
                        "sha256": rec[3],
                    }
                )
        # Count direct rule-to-child references for all rules (cheap).
        for index, node in enumerate(nodes):
            if isinstance(node, list) and node and node[0] == "r" and len(node) >= 3:
                for child in node[1:3]:
                    rule_refs[child] += 1
                    if isinstance(child, int) and 0 <= child < len(nodes) and nodes[child][0] == "c":
                        chunk_usage[child] += 1
        unique_chunks = [i for i, n in enumerate(nodes) if isinstance(n, list) and n and n[0] == "c"]
        rules = [i for i, n in enumerate(nodes) if isinstance(n, list) and n and n[0] == "r"]
        depths = _rule_depths(nodes)
        max_rule_depth = max((depths[r] for r in rules), default=0)
        rules_referencing_rules = sum(
            1 for idx in rules if any(
                0 <= child < len(nodes) and nodes[child][0] == "r"
                for child in (nodes[idx][1], nodes[idx][2])
            )
        )
        chunks_top = []
        for idx in sorted(unique_chunks, key=lambda i: (-chunk_usage.get(i, 0), -int(nodes[i][1]), i))[:chunk_limit]:
            chunks_top.append(
                {
                    "node": idx,
                    "bytes": int(nodes[idx][1]),
                    "references": int(chunk_usage.get(idx, 0)),
                    "rule_references": int(rule_refs.get(idx, 0)),
                }
            )
        rules_top = []
        for idx in sorted(rules, key=lambda i: (-rule_refs.get(i, 0), -int(rule_lengths[i]), i))[:rule_limit]:
            left, right = nodes[idx][1], nodes[idx][2]
            rules_top.append(
                {
                    "node": idx,
                    "left": left,
                    "right": right,
                    "depth": depths[idx],
                    "expanded_bytes": int(rule_lengths[idx]) if 0 <= left < len(rule_lengths) and 0 <= right < len(rule_lengths) else None,
                    "references": int(rule_refs.get(idx, 0)),
                    "left_kind": nodes[left][0] if 0 <= left < len(nodes) else "?",
                    "right_kind": nodes[right][0] if 0 <= right < len(nodes) else "?",
                }
            )
        templates = []
        for entry in templates_raw[:template_limit]:
            if not entry or len(entry) < 3:
                continue
            tid = entry[0]
            templates.append(
                {
                    "id": tid,
                    "bytes": int(entry[1]),
                    "offset": int(entry[2]),
                    "instances": int(template_usage.get(tid, 0)),
                }
            )
        codec_counts = Counter()
        block_meta = []
        compressed_total = 0
        raw_block_total = 0
        for entry in blocks:
            if not entry:
                continue
            # Reader block tuple: (codec_id, body_offset, comp_len, raw_len)
            codec_id = int(entry[0])
            codec_counts[_CODEC_NAMES.get(codec_id, str(codec_id))] += 1
            comp_len = int(entry[2])
            raw_len = int(entry[3])
            compressed_total += comp_len
            raw_block_total += raw_len
            if len(block_meta) < 24:
                block_meta.append(
                    {
                        "index": len(block_meta),
                        "codec": _CODEC_NAMES.get(codec_id, str(codec_id)),
                        "compressed_bytes": comp_len,
                        "raw_bytes": raw_len,
                    }
                )
        physical_bytes = int(inline) + int(row["archive_bytes"])
        detail.update(
            {
                "structure": {
                    "unique_chunks": len(unique_chunks),
                    "chunk_raw_bytes": sum(int(nodes[i][1]) for i in unique_chunks),
                    "total_nodes": len(nodes),
                    "rules": len(rules),
                    "max_rule_depth": max_rule_depth,
                    "rules_referencing_rules": rules_referencing_rules,
                    "templates": len(templates_raw),
                    "template_instances": sum(1 for rec in records if len(rec) > 1 and rec[1] == "t"),
                    "records": len(records),
                    "representations": dict(representations),
                    "blocks": len(blocks),
                    "block_codecs": dict(codec_counts),
                    "compressed_block_bytes": compressed_total,
                    "raw_block_bytes": raw_block_total,
                },
                "chunks": chunks_top,
                "rules": rules_top,
                "templates": templates,
                "blocks": block_meta,
                "records": record_entries,
                "records_total": len(records),
                "physical": {
                    "raw_bytes": int(raw),
                    "inline_stored_bytes": int(inline),
                    "archive_bytes": int(row["archive_bytes"]),
                    "physical_bytes": physical_bytes,
                    "savings_bytes": max(0, int(raw) - physical_bytes),
                    "ratio": round(int(raw) / physical_bytes, 3) if physical_bytes else 1.0,
                    "archive_savings_bytes": max(0, int(row["raw_bytes"]) - int(row["archive_bytes"])),
                },
                "health": health,
            }
        )
    except Exception as exc:
        health["healthy"] = False
        health["error"] = f"{type(exc).__name__}: {exc}"
        detail.update(
            {
                "health": health,
                "structure": None,
                "chunks": [],
                "rules": [],
                "templates": [],
                "blocks": [],
                "records": [],
                "records_total": 0,
                "physical": {
                    "raw_bytes": int(raw),
                    "inline_stored_bytes": int(inline),
                    "archive_bytes": int(row["archive_bytes"]),
                    "physical_bytes": int(inline) + int(row["archive_bytes"]),
                    "savings_bytes": max(0, int(raw) - int(inline) - int(row["archive_bytes"])),
                    "ratio": round(int(raw) / (int(inline) + int(row["archive_bytes"])), 3) if (int(inline) + int(row["archive_bytes"])) else 1.0,
                },
            }
        )
    base.update(detail)
    base["events_fractal"] = int(fractal_events)
    base["inline_bytes"] = int(inline)
    base["raw_bytes"] = int(raw)
    return base


def _rule_depths(nodes: Sequence[Sequence[Any]]) -> List[int]:
    depths = [0] * len(nodes)
    for index, node in enumerate(nodes):
        if isinstance(node, list) and node and node[0] == "r" and len(node) >= 3:
            left, right = int(node[1]), int(node[2])
            if 0 <= left < index and 0 <= right < index:
                depths[index] = 1 + max(depths[left], depths[right])
    return depths


def fractal_record_detail(store, project_id: str, record_id: str) -> Dict[str, Any]:
    """Show how one record is represented and reconstructed in the archive."""
    with store._read() as conn:
        row = conn.execute(
            "SELECT id, summary, content_sha256, codec, raw_bytes, stored_bytes, path, event_type, memory_type, created_at "
            "FROM events WHERE project_id = ? AND id = ?",
            (project_id, record_id),
        ).fetchone()
    if row is None:
        raise ValueError(f"Memory not found in project {project_id}: {record_id}")
    try:
        reader = store._get_archive_reader(project_id)
    except Exception as exc:
        return {
            "project_id": project_id,
            "record_id": record_id,
            "archived": False,
            "representation": {"type": "uncompressed-inline", "note": "This record is not in a fractal archive."},
            "verified": None,
            "error": str(exc),
            "event": {
                "id": row["id"], "summary": row["summary"], "raw_bytes": row["raw_bytes"],
                "stored_bytes": row["stored_bytes"], "codec": row["codec"], "path": row["path"],
                "event_type": row["event_type"], "memory_type": row["memory_type"],
                "created_at": row["created_at"], "sha256": row["content_sha256"],
            },
        }
    entry = reader.records.get(record_id)
    nodes = reader.header.get("nodes") or []
    templates = reader.header.get("templates") or []
    if entry is None:
        return {
            "project_id": project_id,
            "record_id": record_id,
            "archived": False,
            "representation": {"type": "uncompressed-inline", "note": "Record is stored inline (zlib), not in the fractal archive."},
            "verified": None,
            "event": {
                "id": row["id"], "summary": row["summary"], "raw_bytes": row["raw_bytes"],
                "stored_bytes": row["stored_bytes"], "codec": row["codec"], "path": row["path"],
                "event_type": row["event_type"], "memory_type": row["memory_type"],
                "created_at": row["created_at"], "sha256": row["content_sha256"],
            },
        }
    steps: List[str] = ["Read archive header and verify archive SHA-256."]
    kind = entry[0]
    representation: Dict[str, Any] = {"type": kind}
    if kind == "g":
        top_ids = list(entry[1] or [])
        raw_len = int(entry[2])
        representation = {
            "type": "graph",
            "label": "Recursive chunk graph (grammar rules + shared chunks)",
            "raw_len": raw_len,
            "sha256": entry[3],
            "top_nodes": top_ids[:80],
            "top_node_count": len(top_ids),
        }
        tree, leaves, rule_visits = _expand_rule_tree(reader, top_ids)
        representation["rule_tree"] = tree
        representation["leaf_chunks"] = leaves[:80]
        representation["leaf_chunk_count"] = len(leaves)
        representation["unique_chunks"] = len({leaf["node"] for leaf in leaves})
        representation["rules_used"] = len(rule_visits)
        steps.append(f"Expand {len(top_ids)} top-level reference(s) through {len(rule_visits)} grammar rule(s).")
        steps.append(f"Read {len(leaves)} chunk(s) from the compressed data stream: {len({l['node'] for l in leaves})} unique chunk(s).")
        steps.append("Concatenate chunks in expansion order and verify the record SHA-256.")
    elif kind == "t":
        tid = entry[1]
        raw_len = int(entry[2])
        residual_len = int(entry[5]) if len(entry) > 5 else 0
        residual_offset = int(entry[4]) if len(entry) > 4 else 0
        template = next((t for t in templates if t and t[0] == tid), None)
        residual_count = None
        try:
            residuals = json.loads(reader._read_range(residual_offset, residual_len).decode("utf-8"))
            residual_count = len(residuals) if isinstance(residuals, list) else None
        except Exception:
            residual_count = None
        representation = {
            "type": "template",
            "label": "Parameterized template + residual values",
            "raw_len": raw_len,
            "sha256": entry[3],
            "template_id": tid,
            "template_bytes": int(template[1]) if template else None,
            "residual_bytes": residual_len,
            "residual_count": residual_count,
        }
        steps.append(f"Read template {tid} ({representation['template_bytes']} bytes) from the data stream.")
        steps.append(f"Read {residual_count if residual_count is not None else 'stored'} residual value(s) in JSON.")
        steps.append("Substitute residuals into template placeholders and verify the record SHA-256.")
    else:
        raw_len = int(entry[1])
        representation = {
            "type": "inline",
            "label": "Inline record in the compressed data stream",
            "raw_len": raw_len,
            "sha256": entry[2],
        }
        steps.append(f"Read {raw_len} bytes directly from the compressed data stream.")
        steps.append("Verify the record SHA-256.")

    verified = None
    decoded_preview = ""
    decoded_sha = ""
    error = None
    try:
        decoded = reader.decode_record(record_id)
        decoded_sha = hashlib.sha256(decoded).hexdigest()
        verified = bool(decoded_sha == representation.get("sha256") and decoded_sha == row["content_sha256"])
        decoded_preview = decoded.decode("utf-8", errors="replace")[:6000]
        steps.append("Decoded with FractalReader and SHA-256 matches the stored event hash." if verified else "Decoded, but SHA-256 did not match the stored event hash.")
    except Exception as exc:
        verified = False
        error = f"{type(exc).__name__}: {exc}"
        steps.append("Decode failed: " + error)
    representation["archive_bytes_estimate"] = _representation_cost(entry, nodes)
    return {
        "project_id": project_id,
        "record_id": record_id,
        "archived": True,
        "representation": representation,
        "reconstruction_steps": steps,
        "verified": verified,
        "decoded_sha256": decoded_sha,
        "decoded_preview": decoded_preview,
        "error": error,
        "event": {
            "id": row["id"], "summary": row["summary"], "raw_bytes": row["raw_bytes"],
            "stored_bytes": row["stored_bytes"], "codec": row["codec"], "path": row["path"],
            "event_type": row["event_type"], "memory_type": row["memory_type"],
            "created_at": row["created_at"], "sha256": row["content_sha256"],
        },
        "generated_at": time.time(),
    }


def _representation_cost(entry: Sequence[Any], nodes: Sequence[Sequence[Any]]) -> Optional[int]:
    kind = entry[0]
    try:
        if kind == "i":
            return int(entry[1])
        if kind == "t":
            return int(entry[2])
        if kind == "g":
            leaves = []
            stack = list(entry[1] or [])
            visits = 0
            while stack and visits < 200000:
                nid = int(stack.pop())
                visits += 1
                if 0 <= nid < len(nodes):
                    node = nodes[nid]
                    if node[0] == "c":
                        leaves.append(int(node[1]))
                    elif node[0] == "r":
                        stack.append(int(node[2]))
                        stack.append(int(node[1]))
            return sum(leaves)
    except Exception:
        return None
    return None


def _expand_rule_tree(reader, top_ids: Sequence[int], max_depth: int = 6, max_nodes: int = 160) -> Tuple[List[Dict[str, Any]], List[Dict[str, Any]], List[int]]:
    nodes = reader.header.get("nodes") or []
    leaves: List[Dict[str, Any]] = []
    visited_rules: set = set()
    counter = {"nodes": 0}

    def walk(nid: int, depth: int) -> Dict[str, Any]:
        counter["nodes"] += 1
        if not (0 <= int(nid) < len(nodes)):
            return {"node": nid, "type": "missing"}
        node = nodes[int(nid)]
        if node[0] == "c":
            leaves.append({"node": int(nid), "bytes": int(node[1])})
            return {"node": int(nid), "type": "chunk", "bytes": int(node[1])}
        visited_rules.add(int(nid))
        item: Dict[str, Any] = {"node": int(nid), "type": "rule", "children": []}
        if depth >= max_depth or counter["nodes"] >= max_nodes:
            item["truncated"] = True
            return item
        item["children"] = [walk(int(node[1]), depth + 1), walk(int(node[2]), depth + 1)]
        return item

    tree = [walk(int(nid), 0) for nid in list(top_ids)[:24]]
    return tree, leaves, sorted(visited_rules)


# ----------------------------------------------------------------------
# Project Intelligence Briefing
# ----------------------------------------------------------------------

def _brief_entry(text: str, evidence_ids: Sequence[str], *, inferred: bool = False, kind: str = "", details: Any = None) -> Dict[str, Any]:
    return {
        "text": text,
        "evidence_ids": [str(i) for i in evidence_ids if i],
        "inferred": bool(inferred),
        "kind": kind,
        "details": details,
    }


def _row_summary(row: Any) -> str:
    return row["summary"] or row["memory_type"] or row["event_type"] or row["id"]


def build_briefing(store, project_id: str) -> Dict[str, Any]:
    """Deterministic project briefing. Facts link to stored evidence."""
    with store._read() as conn:
        event_rows = conn.execute(
            "SELECT id, event_type, memory_type, status, summary, tags, extra, agent_id, path, "
            "importance, created_at, updated_at FROM events WHERE project_id = ? ORDER BY created_at DESC LIMIT 2000",
            (project_id,),
        ).fetchall()
        counts_row = conn.execute(
            "SELECT COUNT(*) AS total, "
            "SUM(CASE WHEN status = 'active' THEN 1 ELSE 0 END) AS active, "
            "SUM(CASE WHEN status = 'archived' THEN 1 ELSE 0 END) AS archived, "
            "MAX(created_at) AS last_activity, COALESCE(SUM(raw_bytes), 0) AS raw_bytes "
            "FROM events WHERE project_id = ?",
            (project_id,),
        ).fetchone()
    decisions = store.list_decisions(project_id, status=None, include_superseded=True, limit=200)
    checkpoints = store.list_checkpoints(project_id, limit=20)
    latest = checkpoints[0] if checkpoints else None
    events = []
    for row in event_rows:
        events.append(
            {
                "id": row["id"], "event_type": row["event_type"], "memory_type": row["memory_type"],
                "status": row["status"], "summary": _row_summary(row),
                "tags": _json_list(row["tags"]), "extra": _event_extra(row["extra"]),
                "agent_id": row["agent_id"], "path": row["path"], "importance": row["importance"],
                "created_at": row["created_at"], "updated_at": row["updated_at"],
            }
        )
    total = int(counts_row["total"] or 0)
    active_count = int(counts_row["active"] or 0)
    archived_count = int(counts_row["archived"] or 0)
    last_activity = counts_row["last_activity"]

    def by_types(*types: str, exclude_event_types: Sequence[str] = ("checkpoint", "decision")) -> List[Dict[str, Any]]:
        found = []
        for ev in events:
            if ev["status"] != "active":
                continue
            if ev["memory_type"] in types and ev["event_type"] not in exclude_event_types:
                found.append(ev)
        return found

    status_evidence = [latest["content_event_id"]] if latest and latest.get("content_event_id") else []
    if not status_evidence and events:
        status_evidence = [events[0]["id"]]
    if latest:
        status_fact = (
            f"Project {project_id} has {total} stored records ({active_count} active, {archived_count} archived), "
            f"{len(decisions)} decisions and {len(checkpoints)} checkpoints. Latest checkpoint: "
            f"\"{_clip(latest.get('summary'), 120)}\" ({_short_time(latest.get('created_at'))})."
        )
    else:
        status_fact = (
            f"Project {project_id} has {total} stored records ({active_count} active, {archived_count} archived), "
            f"{len(decisions)} decisions and no checkpoint yet."
        )
    status = [
        _brief_entry(status_fact, status_evidence, kind="status"),
    ]
    if last_activity:
        status.append(
            _brief_entry(
                f"Last recorded activity: {_short_time(last_activity)} UTC. Raw stored content: {int(counts_row['raw_bytes'] or 0)} bytes.",
                status_evidence, kind="status",
            )
        )

    # Active tasks: plans recorded by agents plus checkpoint open_tasks.
    active_tasks: List[Dict[str, Any]] = []
    for ev in by_types("plan"):
        active_tasks.append(_brief_entry(f"Plan: {_clip(ev['summary'], 180)}", [ev["id"]], kind="plan"))
    if latest:
        state = latest.get("state") or {}
        for key in ("open_tasks", "unfinished_tasks", "next_steps"):
            items = state.get(key)
            if isinstance(items, list):
                for task in items:
                    text = str(task).strip()
                    if text:
                        active_tasks.append(
                            _brief_entry(
                                f"Open task (checkpoint state): {_clip(text, 180)}",
                                [latest.get("content_event_id") or latest["id"]], kind="checkpoint_task",
                            )
                        )
    open_decisions = [d for d in decisions if d.get("status") == "open"]
    for d in open_decisions:
        active_tasks.append(
            _brief_entry(
                f"Open decision: {_clip(d['title'], 180)}",
                [d.get("event_id") or d["id"]], kind="open_decision",
            )
        )

    recent_progress = [
        _brief_entry(
            f"[{ev['memory_type'] or ev['event_type']}] {_clip(ev['summary'], 180)} ({_short_time(ev['created_at'])} UTC)",
            [ev["id"]], kind=ev["memory_type"] or ev["event_type"],
        )
        for ev in events[:10]
        if ev["event_type"] not in {"checkpoint", "decision"} and "noise" not in {str(t).lower() for t in ev["tags"]}
    ]

    verified = [
        _brief_entry(_clip(ev["summary"], 200), [ev["id"]], kind="verified_fact")
        for ev in by_types("verified_fact", "discovery")
    ]
    passed_tests = [
        _brief_entry(
            f"Test passed: {_clip(ev['summary'], 180)}", [ev["id"]], kind="test_result"
        )
        for ev in events
        if ev["status"] == "active" and ev["event_type"] == "test_result"
        and str(ev["extra"].get("result") or ev["extra"].get("status") or "").lower() in {"passed", "pass", "ok", "success"}
    ]
    verified.extend(passed_tests)

    failed = [
        _brief_entry(_clip(ev["summary"], 200), [ev["id"]], kind="failed_approach")
        for ev in by_types("failed_approach")
    ]
    failed_tests = [
        _brief_entry(
            f"Test did not pass: {_clip(ev['summary'], 180)}", [ev["id"]], kind="failed_test"
        )
        for ev in events
        if ev["status"] == "active" and ev["event_type"] == "test_result"
        and str(ev["extra"].get("result") or ev["extra"].get("status") or "").lower() in FAIL_STATUSES
    ]
    failed.extend(failed_tests)

    unresolved: List[Dict[str, Any]] = []
    for ev in by_types("question"):
        unresolved.append(_brief_entry(_clip(ev["summary"], 200), [ev["id"]], kind="question"))
    for ev in events:
        if ev["status"] != "active" or ev["event_type"] in {"checkpoint", "decision"}:
            continue
        if ev["memory_type"] in {"question", "failed_approach"}:
            continue
        tags = {str(t).lower() for t in ev["tags"]}
        result_value = str(ev["extra"].get("result") or ev["extra"].get("status") or "").lower()
        if tags & UNRESOLVED_TAGS or result_value in FAIL_STATUSES:
            unresolved.append(_brief_entry(_clip(ev["summary"], 200), [ev["id"]], kind="unresolved"))
    # A failure is not unresolved when an error_resolution exists for it? Only link by reference if stored.
    resolutions = by_types("error_resolution")
    for ev in resolutions:
        unresolved.append(
            _brief_entry(f"Resolution recorded: {_clip(ev['summary'], 180)}", [ev["id"]], kind="resolution")
        )

    decision_entries = [
        _brief_entry(
            f"[{d['status']}] {_clip(d['title'], 200)}" + (f" — {_clip(d.get('rationale'), 220)}" if d.get("rationale") else ""),
            [d.get("event_id") or d["id"]], kind="decision",
        )
        for d in decisions
    ]

    constraints = [
        _brief_entry(_clip(ev["summary"], 200), [ev["id"]], kind="constraint")
        for ev in by_types("constraint")
    ]

    # Recommendations are deterministic inferences from recorded plans/state only.
    recommendations: List[Dict[str, Any]] = []
    seen_rec: set = set()

    def add_rec(text: str, evidence_ids: Sequence[str], source: str) -> None:
        key = text.strip().lower()
        if not key or key in seen_rec:
            return
        seen_rec.add(key)
        recommendations.append(
            _brief_entry(
                text,
                evidence_ids,
                inferred=True,
                kind="recommendation",
                details={"derived_from": source},
            )
        )

    if latest:
        state = latest.get("state") or {}
        cp_evidence = [latest.get("content_event_id") or latest["id"]]
        plan_text = latest.get("plan")
        if plan_text:
            for line in str(plan_text).splitlines():
                cleaned = line.strip().lstrip("-*0123456789. )").strip()
                if cleaned:
                    add_rec(f"Continue recorded plan: {cleaned}", cp_evidence, "latest checkpoint plan")
        for key in ("next_action", "next_steps"):
            value = state.get(key)
            if isinstance(value, str) and value.strip():
                add_rec(f"Next action recorded in checkpoint: {value.strip()}", cp_evidence, f"checkpoint state.{key}")
            elif isinstance(value, list):
                for item in value:
                    if str(item).strip():
                        add_rec(f"Next action recorded in checkpoint: {str(item).strip()}", cp_evidence, f"checkpoint state.{key}")
        for task in state.get("open_tasks") or []:
            if str(task).strip():
                add_rec(f"Finish open task: {str(task).strip()}", cp_evidence, "checkpoint state.open_tasks")
    for ev in by_types("plan")[:8]:
        add_rec(f"Follow recorded plan: {_clip(ev['summary'], 160)}", [ev["id"]], "active plan memory")
    for d in open_decisions[:8]:
        add_rec(f"Resolve open decision: {_clip(d['title'], 160)}", [d.get("event_id") or d["id"]], "open decision")
    for ev in by_types("failed_approach")[:5]:
        add_rec(f"Review failed approach before retrying: {_clip(ev['summary'], 140)}", [ev["id"]], "failed approach memory")
    if not latest:
        add_rec("Save a session checkpoint so the next agent can recover the working set.", [], "no checkpoint recorded")

    # Missing evidence: deterministic gaps in the stored record.
    missing: List[Dict[str, Any]] = []
    if not checkpoints:
        missing.append(_brief_entry("No checkpoint is recorded, so session recovery has no baseline.", [], kind="missing_checkpoint"))
    if not verified and not passed_tests:
        missing.append(_brief_entry("No verified facts or passed test results are recorded.", [], kind="missing_verified"))
    if not decisions:
        missing.append(_brief_entry("No architectural decisions are recorded.", [], kind="missing_decision"))
    if not any(ev["event_type"] == "test_result" for ev in events):
        missing.append(_brief_entry("No test results are recorded.", [], kind="missing_test_result"))
    if not constraints:
        missing.append(_brief_entry("No constraints are recorded.", [], kind="missing_constraint"))
    if not events:
        missing.append(_brief_entry("No memories are stored for this project.", [], kind="missing_records"))

    # Stale information from the existing stale detector (review candidates).
    stale: List[Dict[str, Any]] = []
    try:
        stale_report = store.find_stale(project_id=project_id)
        for finding in stale_report.get("findings") or []:
            stale.append(
                _brief_entry(
                    f"{finding.get('kind')}: {_clip(finding.get('summary'), 160)} — {finding.get('reason', '')}",
                    [finding.get("id")],
                    kind=finding.get("kind") or "stale",
                    details={"age_days": finding.get("age_days")},
                )
            )
    except Exception as exc:
        stale.append(
            _brief_entry(f"Stale information review failed: {type(exc).__name__}: {exc}", [], kind="stale_error")
        )

    sections = {
        "status": status,
        "active_tasks": active_tasks,
        "recent_progress": recent_progress,
        "verified_discoveries": verified,
        "failed_approaches": failed,
        "unresolved_issues": unresolved,
        "decisions": decision_entries,
        "constraints": constraints,
        "recommended_next_actions": recommendations,
        "missing_evidence": missing,
        "stale_information": stale,
    }
    return {
        "project_id": project_id,
        "generated_at": time.time(),
        "deterministic": True,
        "external_llm_used": False,
        "method": "Deterministic assembly from stored records, decisions, checkpoints and stale detector.",
        "fact_vs_inference": {
            "recorded_facts": [k for k in sections if k != "recommended_next_actions"],
            "inferred_recommendations": ["recommended_next_actions"],
        },
        "counts": {key: len(value) for key, value in sections.items()},
        "sections": sections,
    }


def _short_time(ts: Any) -> str:
    try:
        return time.strftime("%Y-%m-%d %H:%M", time.gmtime(float(ts)))
    except Exception:
        return "unknown time"


def briefing_markdown(briefing: Dict[str, Any]) -> str:
    project_id = briefing.get("project_id") or ""
    lines: List[str] = [
        f"# Fracktal Project Briefing — {project_id}",
        "",
        f"Generated: {_short_time(briefing.get('generated_at'))} UTC",
        "",
        "> Deterministic assembly from stored evidence. No external LLM was used.",
        "> Every recorded fact includes an evidence id. Items under **Recommended next actions** are inferences from recorded plans and are marked inferred.",
        "",
    ]
    titles = {
        "status": "Current project status",
        "active_tasks": "Active tasks",
        "recent_progress": "Recent progress",
        "verified_discoveries": "Verified discoveries and passed tests",
        "failed_approaches": "Failed approaches",
        "unresolved_issues": "Unresolved issues and resolutions",
        "decisions": "Important decisions (including superseded)",
        "constraints": "Project constraints",
        "recommended_next_actions": "Recommended next actions (inferred — not recorded facts)",
        "missing_evidence": "Missing evidence",
        "stale_information": "Stale information (review candidates)",
    }
    for key, title in titles.items():
        entries = (briefing.get("sections") or {}).get(key) or []
        lines.append(f"## {title}")
        lines.append("")
        if not entries:
            lines.append("_None recorded._")
            lines.append("")
            continue
        for entry in entries:
            prefix = "**Inferred:** " if entry.get("inferred") else ""
            evidence = entry.get("evidence_ids") or []
            suffix = (" — evidence: " + ", ".join(f"`{e}`" for e in evidence)) if evidence else " — evidence: none"
            lines.append(f"- {prefix}{entry.get('text')}{suffix}")
        lines.append("")
    return "\n".join(lines).rstrip() + "\n"


# ----------------------------------------------------------------------
# Agent Command Center
# ----------------------------------------------------------------------

def agent_center(store, cfg: Dict[str, Any], agents_spec: Dict[str, Dict[str, Any]], env: Dict[str, Any], connected: List[Dict[str, Any]]) -> Dict[str, Any]:
    """Augment agent specs with real reported activity and verification status."""
    with store._read() as conn:
        event_rows = conn.execute(
            "SELECT id, project_id, session_id, agent_id, scope, event_type, memory_type, status, summary, created_at "
            "FROM events WHERE agent_id IS NOT NULL AND agent_id != '' ORDER BY created_at DESC LIMIT 5000"
        ).fetchall()
        checkpoint_rows = conn.execute(
            "SELECT id, project_id, session_id, agent_id, summary, plan, state, content_event_id, parent_id, created_at "
            "FROM checkpoints WHERE agent_id IS NOT NULL AND agent_id != '' ORDER BY created_at DESC LIMIT 500"
        ).fetchall()
        context_rows = conn.execute(
            "SELECT agent_id, project_id, builder, tokens, latency_ms, created_at FROM context_stats "
            "WHERE agent_id IS NOT NULL AND agent_id != '' ORDER BY created_at DESC LIMIT 2000"
        ).fetchall()
        shared_rows = conn.execute(
            "SELECT project_id, COUNT(*) AS c FROM events WHERE scope = 'shared' GROUP BY project_id"
        ).fetchall()
    shared_by_project = {r["project_id"] or "": int(r["c"]) for r in shared_rows}
    audits = store.list_audit_log(limit=1500)
    tests_by_agent: Dict[str, List[Dict[str, Any]]] = defaultdict(list)
    for entry in audits:
        if entry.get("action") == "agent_connection_test":
            detail = entry.get("detail") or {}
            aid = detail.get("agent_id") or entry.get("agent_id") or "mcp"
            tests_by_agent[str(aid)].append(
                {
                    "tested_at": entry.get("created_at"),
                    "connected": bool(detail.get("connected")),
                    "tool_count": detail.get("tool_count"),
                    "latency_ms": detail.get("latency_ms"),
                    "error": detail.get("error"),
                }
            )
    # The connection test is a server-wide handshake; keep a shared last result.
    shared_tests = sorted(
        (t for entries in tests_by_agent.values() for t in entries),
        key=lambda t: t.get("tested_at") or 0, reverse=True,
    )

    events_by_agent: Dict[str, List[Any]] = defaultdict(list)
    for row in event_rows:
        events_by_agent[row["agent_id"]].append(row)
    cp_by_agent: Dict[str, List[Any]] = defaultdict(list)
    for row in checkpoint_rows:
        cp_by_agent[row["agent_id"]].append(row)
    ctx_by_agent: Dict[str, List[Any]] = defaultdict(list)
    for row in context_rows:
        ctx_by_agent[row["agent_id"]].append(row)

    detected = {str(a).lower() for a in (env.get("agents_detected") or [])}
    detected_map = {
        "claude_code": {"claude", "claude_code", "claude code"},
        "codex": {"codex", "openai codex cli"},
        "cursor": {"cursor"},
        "freebuff": {"freebuff"},
    }
    now = time.time()
    agent_reports = []
    for key, spec in agents_spec.items():
        rows = events_by_agent.get(key, [])
        cps = cp_by_agent.get(key, [])
        ctxs = ctx_by_agent.get(key, [])
        configured = [c for c in connected if c.get("agent") == key]
        last_activity = rows[0]["created_at"] if rows else None
        active_recent = bool(last_activity and now - float(last_activity) <= 7 * 86400)
        last_test = shared_tests[0] if shared_tests else None
        verified = bool(last_test and last_test.get("connected"))
        projects = sorted({r["project_id"] for r in rows if r["project_id"]} | {
            c.get("project_id") for c in configured if c.get("project_id")
        })
        private_count = sum(1 for r in rows if (r["scope"] or "shared") == "private")
        shared_count = sum(shared_by_project.get(p or "", 0) for p in projects)
        sessions = {r["session_id"] for r in rows if r["session_id"]}
        context_requests = len(ctxs)
        avg_tokens = round(sum(int(c["tokens"] or 0) for c in ctxs) / context_requests, 1) if context_requests else 0.0
        latencies = sorted(float(c["latency_ms"] or 0) for c in ctxs)
        median_latency = round(latencies[len(latencies) // 2], 2) if latencies else None
        # Reported errors: failed tests, failed approaches, or explicit errors.
        errors = []
        for r in rows:
            if r["memory_type"] == "failed_approach" or (
                r["event_type"] == "test_result" and r["status"] == "active" and
                str((_event_extra_from_row(r) or {}).get("result") or "").lower() in FAIL_STATUSES
            ):
                errors.append({"id": r["id"], "summary": _clip(r["summary"], 160), "created_at": r["created_at"], "kind": "reported_memory"})
        for result in tests_by_agent.get(key, [])[:5]:
            if not result.get("connected"):
                errors.append({"summary": result.get("error") or "Connection test failed", "created_at": result.get("tested_at"), "kind": "connection_test"})
        last_cp = cps[0] if cps else None
        agent_reports.append(
            {
                "id": key,
                "label": spec.get("label") or key,
                "detected": key in detected or bool(detected & detected_map.get(key, {key})),
                "configured_projects": configured,
                "status": {
                    "configured": bool(configured),
                    "verified": verified,
                    "active": active_recent,
                    "reported_ever": bool(rows or cps or ctxs),
                    "note": (
                        "Configured means an agent config file contains Fracktal. Verified means the last MCP connection "
                        "handshake passed. Active means the agent reported activity in the last 7 days."
                    ),
                },
                "assigned_projects": projects,
                "session_activity": {
                    "sessions_reported": len(sessions),
                    "memory_writes": len(rows),
                    "last_activity": last_activity,
                    "recent_sessions": sorted(sessions)[:10],
                },
                "recent_memory_operations": [
                    {
                        "id": r["id"], "project_id": r["project_id"], "session_id": r["session_id"],
                        "event_type": r["event_type"], "memory_type": r["memory_type"],
                        "summary": _clip(r["summary"], 160), "created_at": r["created_at"],
                        "scope": r["scope"], "status": r["status"],
                    }
                    for r in rows[:10]
                ],
                "last_checkpoint": (
                    {
                        "id": last_cp["id"], "project_id": last_cp["project_id"],
                        "summary": _clip(last_cp["summary"], 160), "created_at": last_cp["created_at"],
                    }
                    if last_cp else None
                ),
                "context_requests": {
                    "count": context_requests,
                    "avg_tokens": avg_tokens,
                    "median_latency_ms": median_latency,
                    "builders": dict(Counter(c["builder"] for c in ctxs)),
                },
                "agent_specific_memory": {"private_records": private_count},
                "shared_project_knowledge": {"shared_records_in_store": shared_count},
                "connection_errors": errors[:10],
                "last_connection_test": last_test,
                "limitation": spec.get("limitation", ""),
            }
        )
    return {
        "reports": agent_reports,
        "connection_tests": shared_tests[:10],
        "last_connection_test": shared_tests[0] if shared_tests else None,
    }


def _event_extra_from_row(row: Any) -> Dict[str, Any]:
    try:
        keys = row.keys()
        if "extra" in keys:
            return _event_extra(row["extra"])
    except Exception:
        pass
    return {}
