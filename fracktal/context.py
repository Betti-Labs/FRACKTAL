"""Fractal context intelligence (Phase 9).

Builds a token-bounded, evidence-traceable context pack from a Fracktal store.

The "fractal" idea here is a two-level representation:

* a compact working set of *references* (id, role, summary, dependency links),
* selected expansion of those references into full, model-readable evidence.

Every item carries its original evidence id. Content that does not fit the
budget is kept as a reference that can be expanded exactly with
``expand_evidence`` -- it is not silently dropped. Critical material
(constraints, unresolved issues, failures, active decisions, checkpoint) is
placed first and tracked separately so a tight budget cannot hide it without
saying so.

All token counts use the same deterministic estimate as the rest of Fracktal
(``ceil(chars / 4)``); they are estimates, not a tokenizer's exact count.
"""

from __future__ import annotations

import hashlib
import re
from typing import Any, Dict, Iterable, List, Optional, Sequence, Tuple

from .codec import estimate_tokens
from .store import FracktalStore, untrusted_context_header

CONTEXT_MODES = ("expanded", "outline")
FAIL_STATUSES = {
    "failed",
    "failure",
    "error",
    "timeout",
    "blocked",
    "cancelled",
    "errored",
}
CONSTRAINT_TAGS = {
    "constraint",
    "constraints",
    "unresolved",
    "blocker",
    "blocking",
    "failed",
    "failure",
    "bug",
    "risk",
    "must",
}
_NORMALIZE_RE = re.compile(r"(?:\d+|[0-9a-fA-F]{8}-[0-9a-fA-F-]{20,})")


def _estimate(text: str) -> int:
    return estimate_tokens(text)


def _clip(text: str, tokens: int) -> str:
    if tokens <= 0:
        return ""
    limit = tokens * 4
    if len(text) <= limit:
        return text
    if limit <= 26:
        return text[:limit]
    return text[: limit - 26].rstrip() + "\n...[truncated]"


def _skeleton(content: str) -> str:
    """Normalized content key used for duplicate-context elimination."""
    normalized = " ".join(content.split())
    normalized = _NORMALIZE_RE.sub("#", normalized)
    return hashlib.sha256(normalized.encode("utf-8", "surrogatepass")).hexdigest()


def _event_extra(event: Dict[str, Any]) -> Dict[str, Any]:
    meta = event.get("metadata") or {}
    extra = meta.get("extra") if isinstance(meta, dict) else None
    if isinstance(extra, dict):
        return extra
    return meta if isinstance(meta, dict) else {}


def _classify_event(event: Dict[str, Any]) -> str:
    """Return 'constraint' for failures/unresolved/blocking events, else 'evidence'."""
    event_type = str(event.get("event_type") or "")
    tags = {str(t).lower() for t in (event.get("tags") or [])}
    extra = _event_extra(event)
    status = str(
        extra.get("result") or extra.get("status") or ""
    ).strip().lower()
    if event_type in {"test_result", "tool_run"} and status in FAIL_STATUSES:
        return "constraint"
    if tags & CONSTRAINT_TAGS:
        return "constraint"
    return "evidence"


def _full_event(
    store: FracktalStore,
    event_id: str,
    agent_id: Optional[str],
    prefetched: Optional[Dict[str, Dict[str, Any]]] = None,
) -> Optional[Dict[str, Any]]:
    try:
        if prefetched is not None:
            record = prefetched.get(event_id)
        else:
            record = store.retrieve_memory(event_id, agent_id=agent_id)
    except Exception:
        return None
    if not record:
        return None
    meta = record.get("metadata") or {}
    return {
        "id": event_id,
        "event_type": meta.get("event_type") or meta.get("kind") or "note",
        "summary": meta.get("summary") or "",
        "path": meta.get("path"),
        "tags": meta.get("tags") or [],
        "timestamp": meta.get("timestamp") or meta.get("created_at"),
        "metadata": meta,
        "content": record.get("content") or "",
        "created_at": meta.get("timestamp") or meta.get("created_at") or "",
    }


def expand_evidence(
    store: FracktalStore,
    ids: Sequence[str],
    *,
    agent_id: Optional[str] = None,
    project_id: Optional[str] = None,
    token_budget: Optional[int] = None,
) -> Dict[str, Any]:
    """Expand evidence ids into exact, full, model-readable content.

    Private records belonging to another agent are treated as missing. When
    ``token_budget`` is given, items are returned in the requested order until
    the budget is exhausted; the remainder is reported in ``deferred_ids``.
    """
    remaining = token_budget
    items: List[Dict[str, Any]] = []
    missing: List[str] = []
    deferred: List[str] = []
    used = 0
    for evidence_id in ids:
        if not evidence_id:
            continue
        if remaining is not None and remaining <= 0:
            deferred.append(evidence_id)
            continue
        record = None
        try:
            record = store.retrieve_memory(evidence_id, agent_id=agent_id)
        except Exception:
            record = None
        if not record:
            missing.append(evidence_id)
            continue
        meta = record.get("metadata") or {}
        if project_id and meta.get("project_id") not in (None, "", project_id):
            missing.append(evidence_id)
            continue
        content = record.get("content") or ""
        if remaining is not None:
            cost = _estimate(content)
            if cost > remaining:
                content = _clip(content, remaining)
                cost = _estimate(content)
            remaining -= cost
            used += cost
        items.append(
            {
                "id": evidence_id,
                "event_type": meta.get("event_type") or meta.get("kind"),
                "summary": meta.get("summary"),
                "path": meta.get("path"),
                "tags": meta.get("tags") or [],
                "timestamp": meta.get("timestamp") or meta.get("created_at"),
                "sha256": (record.get("integrity") or {}).get("sha256"),
                "content": content,
            }
        )
    return {
        "mode": "expanded" if token_budget is None else "budgeted",
        "items": items,
        "missing_ids": missing,
        "deferred_ids": deferred,
        "used_tokens": used if token_budget is not None else sum(_estimate(i["content"]) for i in items),
        "method": "estimate_tokens (ceil(chars/4))",
    }


def _card_from_event(event: Dict[str, Any], role: str, content: str) -> Dict[str, Any]:
    return {
        "id": event["id"],
        "event_type": event.get("event_type") or "note",
        "summary": event.get("summary") or "",
        "path": event.get("path"),
        "tags": list(event.get("tags") or []),
        "timestamp": event.get("timestamp") or event.get("created_at"),
        "content": content,
        "role": role,
        "critical": role == "constraint",
        "occurrences": [],
        "supersedes": None,
        "evidence_ids": [event["id"]],
        "dependency_ids": [],
    }


def build_fractal_context(
    store: FracktalStore,
    project_id: str,
    query: Optional[str] = None,
    token_budget: int = 2000,
    session_id: Optional[str] = None,
    agent_id: Optional[str] = None,
    include_private: bool = True,
    max_items: int = 12,
    mode: str = "expanded",
) -> Dict[str, Any]:
    """Build a fractal context pack.

    ``mode='expanded'`` includes full evidence where the budget allows;
    ``mode='outline'`` returns only the compact working set (summaries,
    dependency links and ids) so an agent can request exact expansion.
    """
    if token_budget <= 0:
        raise ValueError("token_budget must be positive")
    if mode not in CONTEXT_MODES:
        raise ValueError(f"mode must be one of {CONTEXT_MODES}")
    total_budget = token_budget
    warning = untrusted_context_header()
    token_budget = max(1, total_budget - estimate_tokens(warning))

    cards: List[Dict[str, Any]] = []
    seen_ids: set = set()
    skeleton_index: Dict[str, Dict[str, Any]] = {}
    merged_duplicates = 0

    def add_card(card: Dict[str, Any]) -> None:
        nonlocal merged_duplicates
        if card["id"] in seen_ids:
            return
        seen_ids.add(card["id"])
        key = (_skeleton(card["content"]), card["event_type"])
        existing = skeleton_index.get(key)
        if existing is not None and card["content"]:
            existing["occurrences"].append(card["id"])
            existing["evidence_ids"].append(card["id"])
            merged_duplicates += 1
            return
        skeleton_index[key] = card
        card["occurrences"] = []
        cards.append(card)

    # 1. Latest checkpoint -------------------------------------------------
    checkpoint = store.get_latest_checkpoint(
        project_id, session_id=session_id, agent_id=agent_id, include_private=include_private
    )
    if checkpoint is not None:
        body = checkpoint.get("content") or ""
        header_parts = [f"Summary: {checkpoint.get('summary') or ''}"]
        if checkpoint.get("plan"):
            header_parts.append(f"Plan: {checkpoint['plan']}")
        state = checkpoint.get("state") or {}
        if state:
            header_parts.append("State: " + _compact_json(state))
        ck_card = {
            "id": checkpoint.get("content_event_id") or checkpoint["id"],
            "event_type": "checkpoint",
            "summary": checkpoint.get("summary") or "Checkpoint",
            "path": None,
            "tags": ["checkpoint"],
            "timestamp": checkpoint.get("created_at"),
            "content": "\n".join(header_parts) + ("\n\n" + body if body else ""),
            "role": "checkpoint",
            "critical": True,
            "occurrences": [],
            "supersedes": None,
            "evidence_ids": [checkpoint.get("content_event_id") or checkpoint["id"]],
            "dependency_ids": list(state.get("evidence_ids") or []) if isinstance(state, dict) else [],
        }
        # A checkpoint is unique: do not merge it with a same-looking event.
        seen_ids.add(ck_card["id"])
        cards.append(ck_card)

    # 2. Decisions (active, then superseded chains relevant to query) ------
    decisions: List[Dict[str, Any]] = []
    try:
        decisions = store.list_decisions(
            project_id, status=None, include_superseded=True, limit=200
        )
    except Exception:
        decisions = []
    if agent_id:
        decisions = [
            d for d in decisions
            if not d.get("agent_id") or d.get("agent_id") == agent_id
        ]
    active_decisions = [d for d in decisions if d.get("status") != "superseded"]
    superseded_decisions = [d for d in decisions if d.get("status") == "superseded"]
    query_lower = (query or "").strip().lower()

    for decision in active_decisions:
        body = f"Status: {decision['status']}\nRationale: {decision.get('rationale') or ''}"
        superseded_evidence_id = None
        if decision.get("supersedes"):
            old = next((d for d in decisions if d.get("id") == decision["supersedes"]), None)
            body += f"\nSupersedes: {decision['supersedes']}"
            if old:
                body += f" ({old.get('title')})"
                body += "\n  Previous rationale: " + (old.get("rationale") or "")[:400]
                superseded_evidence_id = old.get("event_id") or old.get("id")
        card = {
            "id": decision.get("event_id") or decision["id"],
            "event_type": "decision",
            "summary": f"[{decision['status']}] {decision['title']}",
            "path": None,
            "tags": list(decision.get("tags") or []),
            "timestamp": decision.get("updated_at") or decision.get("created_at"),
            "content": body,
            "role": "decision",
            "critical": True,
            "occurrences": [],
            "supersedes": decision.get("supersedes"),
            "evidence_ids": [decision.get("event_id") or decision["id"]],
            "dependency_ids": [superseded_evidence_id] if superseded_evidence_id else [],
            "decision_id": decision["id"],
        }
        add_card(card)
    for decision in superseded_decisions:
        title = (decision.get("title") or "").lower()
        if not query_lower or not any(tok in title for tok in query_lower.split() if len(tok) >= 3):
            continue
        replacement = next(
            (d for d in active_decisions if d.get("id") == decision.get("superseded_by")), None
        )
        body = (
            f"Status: superseded (do not follow as current)\nRationale: {decision.get('rationale') or ''}\n"
            f"Superseded by: {decision.get('superseded_by')}"
            + (f" ({replacement['title']})" if replacement else "")
        )
        replacement_evidence_id = (
            (replacement.get("event_id") or replacement.get("id")) if replacement else None
        )
        add_card(
            {
                "id": decision.get("event_id") or decision["id"],
                "event_type": "decision",
                "summary": f"[superseded] {decision['title']}",
                "path": None,
                "tags": list(decision.get("tags") or []),
                "timestamp": decision.get("updated_at") or decision.get("created_at"),
                "content": body,
                "role": "decision_history",
                "critical": False,
                "occurrences": [],
                "supersedes": None,
                "evidence_ids": [decision.get("event_id") or decision["id"]],
                "dependency_ids": [replacement_evidence_id] if replacement_evidence_id else [],
                "decision_id": decision["id"],
            }
        )

    # 3. Critical events: failures, unresolved, constraints ----------------
    recent_events = store.list_events(
        project_id=project_id,
        limit=300,
        session_id=session_id,
        agent_id=agent_id,
        include_private=include_private,
        include_preview=False,
    )
    # Decision and checkpoint events are represented by their structured cards
    # (with supersession markers); keeping raw copies in the generic evidence
    # pool could present a superseded decision as current evidence.
    recent_events = [
        e for e in recent_events
        if e.get("event_type") not in {"checkpoint", "decision"}
        and e.get("kind") != "decision"
        and "noise" not in {str(t).lower() for t in (e.get("tags") or [])}
    ]
    critical_events = [e for e in recent_events if _classify_event(e) == "constraint"]
    search_results: List[Any] = []
    if query_lower:
        try:
            search_results = store.search_memories(
                query,
                limit=max(max_items * 2, 10),
                project_id=project_id,
                session_id=session_id,
                agent_id=agent_id,
                include_private=include_private,
            )
        except Exception:
            search_results = []

    # Batched retrieval: one query for every event the builder may need.
    batch_ids: List[str] = [e["id"] for e in critical_events[:40]]
    batch_ids.extend(r.id for r in search_results)
    batch_limit = max(max_items * 4, 40)
    batch_ids.extend(e["id"] for e in recent_events[:batch_limit])
    prefetched: Optional[Dict[str, Dict[str, Any]]] = None
    if batch_ids:
        try:
            prefetched = store.retrieve_memories(batch_ids, agent_id=agent_id)
        except Exception:
            prefetched = None

    for event in critical_events[:40]:
        full = _full_event(store, event["id"], agent_id, prefetched)
        if full is None:
            continue
        card = _card_from_event(full, "constraint", full["content"] or event.get("preview") or "")
        add_card(card)

    # 4. Query-relevant events (structural search) -------------------------
    search_results_ids: List[str] = []
    if query_lower:
        for result in search_results:
            if result.id in seen_ids:
                continue
            full = _full_event(store, result.id, agent_id, prefetched)
            if full is None:
                continue
            if full.get("event_type") == "decision" or (full.get("metadata") or {}).get("kind") == "decision":
                continue
            role = "constraint" if _classify_event(full) == "constraint" else "evidence"
            add_card(_card_from_event(full, role, full["content"] or result.preview or ""))
            search_results_ids.append(result.id)

    # 5. Recent events fill the working set --------------------------------
    recent_ids: List[str] = []
    for event in recent_events:
        if event["id"] in seen_ids:
            continue
        full = _full_event(store, event["id"], agent_id, prefetched)
        if full is None:
            continue
        role = "constraint" if _classify_event(full) == "constraint" else "evidence"
        add_card(_card_from_event(full, role, full["content"] or event.get("preview") or ""))
        recent_ids.append(event["id"])
        if len(recent_ids) >= max(max_items * 2, 20):
            break

    # Sort into priority order; keep original order inside each group.
    role_order = {
        "checkpoint": 0,
        "constraint": 1,
        "decision": 2,
        "decision_history": 3,
        "evidence": 4,
    }
    cards.sort(key=lambda c: role_order.get(c["role"], 9))

    # ---- Budgeted materialization ---------------------------------------
    sections: Dict[str, List[Dict[str, Any]]] = {
        "checkpoint": [],
        "constraints": [],
        "decisions": [],
        "relevant": [],
        "recent": [],
    }

    def section_name(card: Dict[str, Any]) -> str:
        role = card["role"]
        if role == "checkpoint":
            return "checkpoint"
        if role == "constraint":
            return "constraints"
        if role in {"decision", "decision_history"}:
            return "decisions"
        return "recent"

    included_ids: List[str] = []
    references: List[Dict[str, Any]] = []
    full_items = 0
    partial_items = 0
    omitted = 0
    critical_total = sum(1 for c in cards if c["critical"])
    critical_overflow: List[str] = []

    # Summaries of every critical card that is not fully expanded must fit.
    # We work in blocks joined by newlines and enforce the hard budget at end.
    blocks: List[str] = []
    used = 0

    for idx, card in enumerate(cards):
        remaining_cards = cards[idx:]
        # Floor reserved for critical cards not yet written so they are at
        # least represented by their one-line summary.
        critical_reserve = 0
        for later in remaining_cards:
            if later["critical"] and later is not card:
                critical_reserve += min(20, _estimate(later["summary"]) + 8)
        available = max(0, token_budget - used - critical_reserve)

        summary = card["summary"] or card["event_type"]
        meta_line = f"[{card['event_type']}] {summary} [#{card['id']}]"
        if card.get("timestamp"):
            meta_line += f" ({card['timestamp']})"
        if card.get("path"):
            meta_line += f" path={card['path']}"
        if len(card["occurrences"]) > 0:
            meta_line += f" (+{len(card['occurrences'])} duplicate occurrences)"
        if card.get("supersedes"):
            meta_line += f" supersedes={card['supersedes']}"
        if card.get("dependency_ids"):
            meta_line += " depends_on=" + ",".join(str(d) for d in card["dependency_ids"])

        header_cost = _estimate(meta_line + "\n")
        content = card["content"] or ""
        content_tokens = _estimate(content)
        is_outline = mode == "outline"

        if is_outline:
            # Compact working set: summary only.
            if header_cost > available:
                if card["critical"]:
                    line = _clip(meta_line, max(1, token_budget - used))
                    blocks.append(line)
                    used += _estimate(line)
                    included_ids.append(card["id"])
                    card["full"] = False
                    card["tokens"] = _estimate(line)
                    sections[section_name(card)].append(card)
                else:
                    omitted += 1
                references.append(
                    {
                        "id": card["id"],
                        "event_type": card["event_type"],
                        "summary": summary,
                        "role": card["role"],
                        "reason": "outline" if card["id"] in included_ids else "budget",
                    }
                )
                continue
            blocks.append(meta_line)
            used += header_cost
            included_ids.append(card["id"])
            card["full"] = False
            card["tokens"] = header_cost
            sections[section_name(card)].append(card)
            references.append(
                {
                    "id": card["id"],
                    "event_type": card["event_type"],
                    "summary": summary,
                    "role": card["role"],
                    "reason": "outline",
                }
            )
            partial_items += 1
            continue

        # Expanded mode.
        if header_cost > available and not (card["critical"] and used < token_budget):
            omitted += 1
            if card["critical"]:
                critical_overflow.append(card["id"])
            references.append(
                {
                    "id": card["id"],
                    "event_type": card["event_type"],
                    "summary": summary,
                    "role": card["role"],
                    "reason": "budget",
                }
            )
            continue

        # Critical cards always get at least their header/summary line.
        if card["critical"] and header_cost > available:
            line = _clip(meta_line, max(1, token_budget - used))
            blocks.append(line)
            used += _estimate(line)
            included_ids.append(card["id"])
            card["full"] = False
            card["tokens"] = _estimate(line)
            card["content_included"] = ""
            sections[section_name(card)].append(card)
            references.append(
                {
                    "id": card["id"],
                    "event_type": card["event_type"],
                    "summary": summary,
                    "role": card["role"],
                    "reason": "budget-truncated",
                }
            )
            partial_items += 1
            continue

        body_budget = min(available - header_cost, content_tokens)
        if content_tokens <= body_budget:
            block = meta_line + "\n" + content
            block_cost = _estimate(block)
            full = True
        else:
            body_budget = max(0, body_budget)
            clipped = _clip(content, body_budget)
            block = meta_line + ("\n" + clipped if clipped else "")
            block_cost = _estimate(block)
            full = False
        if block_cost > available and not card["critical"]:
            omitted += 1
            references.append(
                {
                    "id": card["id"],
                    "event_type": card["event_type"],
                    "summary": summary,
                    "role": card["role"],
                    "reason": "budget",
                }
            )
            continue
        if block_cost > max(0, token_budget - used):
            clipped_block = _clip(block, max(1, token_budget - used))
            block = clipped_block
            block_cost = _estimate(block)
            full = False
        blocks.append(block)
        used += block_cost
        included_ids.append(card["id"])
        card["full"] = full
        card["tokens"] = block_cost
        sections[section_name(card)].append(card)
        if full:
            full_items += 1
            # Dependency-aware selection: note references to related
            # decisions/events that can be expanded on demand.
            for dep in card.get("dependency_ids") or []:
                if dep not in included_ids:
                    references.append(
                        {
                            "id": dep,
                            "event_type": "reference",
                            "summary": "",
                            "role": "dependency",
                            "reason": f"dependency of {card['id']}",
                        }
                    )
        else:
            partial_items += 1
            references.append(
                {
                    "id": card["id"],
                    "event_type": card["event_type"],
                    "summary": summary,
                    "role": card["role"],
                    "reason": "budget-truncated",
                }
            )

    text = "\n\n".join(blocks)
    if _estimate(text) > token_budget:
        text = _clip(text, token_budget)
    text = warning + text
    used_tokens = _estimate(text)

    # Normalize references: drop duplicates, keep reasons as a list.
    ref_map: Dict[str, Dict[str, Any]] = {}
    for ref in references:
        rid = ref["id"]
        if rid not in ref_map:
            ref_map[rid] = {**ref, "reasons": [ref["reason"]]}
        elif ref["reason"] not in ref_map[rid]["reasons"]:
            ref_map[rid]["reasons"].append(ref["reason"])

    included_set = set(included_ids)
    serialized_sections: Dict[str, Any] = {k: [] for k in sections}
    for name, cards_in_section in sections.items():
        for card in cards_in_section:
            serialized_sections[name].append(
                {
                    "id": card["id"],
                    "event_type": card["event_type"],
                    "summary": card["summary"],
                    "role": card["role"],
                    "path": card.get("path"),
                    "timestamp": card.get("timestamp"),
                    "tokens": card.get("tokens", 0),
                    "full": bool(card.get("full")),
                    "critical": bool(card.get("critical")),
                    "occurrences": card.get("occurrences") or [],
                    "evidence_ids": card.get("evidence_ids") or [card["id"]],
                    "supersedes": card.get("supersedes"),
                    "dependency_ids": card.get("dependency_ids") or [],
                }
            )

    used_events = [c for c in cards if c["id"] in included_set]
    return {
        "project_id": project_id,
        "query": query,
        "mode": "fractal",
        "representation": mode,
        "budget_tokens": total_budget,
        "used_tokens": used_tokens,
        "method": "estimate_tokens (ceil(chars/4))",
        "sections": serialized_sections,
        "items": [
            {
                "id": c["id"],
                "event_type": c["event_type"],
                "summary": c["summary"],
                "role": c["role"],
                "full": bool(c.get("full")),
                "tokens": c.get("tokens", 0),
                "critical": bool(c.get("critical")),
                "evidence_ids": c.get("evidence_ids") or [c["id"]],
                "occurrences": c.get("occurrences") or [],
                "supersedes": c.get("supersedes"),
            }
            for c in used_events
        ],
        "references": list(ref_map.values()),
        "included_ids": included_ids,
        "duplicates": {
            "merged_count": merged_duplicates,
            "groups": [
                {"id": c["id"], "occurrences": c["occurrences"]}
                for c in cards
                if c.get("occurrences")
            ],
        },
        "critical": {
            "total": critical_total,
            "included": sum(1 for c in cards if c["critical"] and c["id"] in included_set),
            "represented_by_reference": [
                c["id"] for c in cards if c["critical"] and c["id"] not in included_set
            ],
            "overflow": critical_overflow,
        },
        "counts": {
            "cards_considered": len(cards),
            "full_items": full_items,
            "partial_items": partial_items,
            "omitted_items": omitted,
            "references": len(ref_map),
        },
        "omitted_items": omitted,
        "truncated": partial_items > 0,
        "text": text,
    }


def _compact_json(value: Any) -> str:
    import json

    try:
        return json.dumps(value, separators=(",", ":"), default=str, ensure_ascii=False)
    except Exception:
        return str(value)
