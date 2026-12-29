"""Phase 16 performance contract tests (fast, real SQLite, no timing asserts)."""
from __future__ import annotations

import io
import json

import pytest

from fracktal import intelligence, lifecycle, session
from fracktal.store import FracktalStore


@pytest.fixture()
def store(tmp_path):
    s = FracktalStore(db_path=tmp_path / "perf.sqlite", enable_embeddings=False)
    try:
        yield s
    finally:
        s.close()


SEED_COUNT = 12


def _seed(store):
    ids = []
    for i in range(SEED_COUNT):
        content = (
            f"Record {i}: batched retrieval latency stays bounded for query marker q{i % 3}. "
            + ("Repeated context note. " * (i % 3 + 1))
        )
        if i % 4 == 0:
            content = "Duplicate body for duplicate checks"
        ids.append(
            store.store_memory(
                content,
                project_id="p",
                summary=f"Summary {i}",
                memory_type="verified_fact" if i % 5 == 0 else "note",
                tags=["perf", "verified"] if i % 5 == 0 else ["perf"],
                importance=0.2 if i == 3 else 0.6,
            )
        )
    store.record_decision("p", "Keep SQLite WAL", "local first", status="accepted")
    store.create_checkpoint("p", "Checkpoint body", summary="CP", plan="finish")
    return ids


def test_phase16_indexes_are_created(store):
    with store._read() as conn:
        names = {
            row[0]
            for row in conn.execute(
                "SELECT name FROM sqlite_master WHERE type='index' AND tbl_name='events'"
            ).fetchall()
        }
    for required in (
        "idx_events_project_memtype_status_time",
        "idx_events_project_status_time",
        "idx_events_status_time",
        "idx_events_project_sha",
        "idx_events_project_eventtype_status_time",
    ):
        assert required in names
    with store._read() as conn:
        tables = {
            row[0]
            for row in conn.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()
        }
    assert "memory_health_cache" in tables


def test_search_returns_matching_records_and_ranks_best_first(store):
    _seed(store)
    results = store.search_memories("batched retrieval latency", project_id="p", limit=5)
    assert results
    assert all("retrieval" in r.preview.lower() for r in results)
    scores = [r.score for r in results]
    assert scores == sorted(scores, reverse=True)
    # An exact rare token must find its record.
    marker = store.search_memories("q2", project_id="p", limit=10)
    assert marker and all("q2" in r.preview for r in marker)
    # Unknown token returns a list (structural hash collisions can give low
    # scores, same as Phase 15) and does not raise.
    assert isinstance(store.search_memories("zzz_unknown_token", project_id="p"), list)


def test_search_respects_filters_visibility_and_archive(store):
    _seed(store)
    hidden = store.store_memory(
        "private batched retrieval latency secret", project_id="p", agent_id="a1", visibility="private"
    )
    assert all(r.id != hidden for r in store.search_memories("batched retrieval latency", project_id="p", agent_id="a2", limit=100))
    assert any(r.id == hidden for r in store.search_memories("batched retrieval latency", project_id="p", agent_id="a1", limit=100))
    assert store.search_memories("batched retrieval latency", project_id="other") == []
    store.archive_memory(hidden, archived=True)
    assert all(r.id != hidden for r in store.search_memories("batched retrieval latency", project_id="p", agent_id="a1", limit=100))


def test_retrieval_cache_hits_and_invalidates_on_write(store):
    _seed(store)
    first = store.search_memories("batched retrieval latency", project_id="p", limit=5)
    stats1 = store.cache_stats()
    assert stats1["misses"] >= 1 and stats1["entries"] >= 1
    second = store.search_memories("batched retrieval latency", project_id="p", limit=5)
    stats2 = store.cache_stats()
    assert stats2["hits"] == stats1["hits"] + 1
    assert [r.id for r in first] == [r.id for r in second]
    assert first[0] is not second[0]  # callers get copies
    # A new memory must appear and the generation must change.
    gen_before = store.write_generation()
    new_id = store.store_memory("unrelated brand new record", project_id="p")
    assert store.write_generation() > gen_before
    third = store.search_memories("batched retrieval latency", project_id="p", limit=5)
    assert [r.id for r in third] == [r.id for r in first]
    assert store.cache_stats()["misses"] == stats2["misses"] + 1
    found = store.search_memories("unrelated brand new", project_id="p", limit=5)
    assert found[0].id == new_id
    assert new_id in [r.id for r in found]


def test_empty_query_and_no_fts_fallback(store, monkeypatch):
    _seed(store)
    empty = store.search_memories("", project_id="p", limit=3)
    assert len(empty) == 3
    monkeypatch.setattr(store, "_fts_available", False)
    store.clear_cache()
    fallback = store.search_memories("batched retrieval latency", project_id="p", limit=5)
    assert fallback and all("retrieval" in r.preview.lower() for r in fallback)


def test_health_cache_reports_cached_and_invalidates(store):
    _seed(store)
    first = store.memory_health(project_id="p")
    assert first["cached"] is False
    assert first["total"] == SEED_COUNT + 2  # records + decision event + checkpoint event
    second = store.memory_health(project_id="p")
    assert second["cached"] is True
    assert second["health_score"] == first["health_score"]
    assert second["latency_ms"] >= 0
    store.store_memory("another note for health", project_id="p")
    third = store.memory_health(project_id="p")
    assert third["cached"] is False


def test_find_duplicates_and_stale_keep_contract(store):
    _seed(store)
    dups = store.find_duplicates(project_id="p")
    assert dups["exact_group_count"] == 1
    group = dups["exact_duplicate_groups"][0]
    assert group["count"] == 3
    assert len(group["ids"]) == 3
    stale = store.find_stale(project_id="p", policy={"stale_decision_days": 0, "stale_question_days": 0})
    assert any(f["kind"] == "stale_decision" for f in stale["findings"])
    assert stale["finding_count"] == len(stale["findings"])


def test_streaming_export_matches_in_memory_export(store):
    _seed(store)
    payload = store.export_memories(project_id="p")
    buffer = io.StringIO()
    count = lifecycle.write_export_json(store, buffer, project_id="p")
    streamed = json.loads(buffer.getvalue())
    assert count == payload["count"] == streamed["count"] == len(payload["records"])
    assert payload["format"] == streamed["format"] == "fracktal-export"
    assert {r["id"] for r in payload["records"]} == {r["id"] for r in streamed["records"]}
    assert payload["records"][0]["sha256"]
    assert len(streamed["decisions"]) == len(payload["decisions"])
    assert len(streamed["checkpoints"]) == len(payload["checkpoints"])
    # Generator is lazy and paginates with batches.
    records = list(lifecycle.iter_export_records(store, project_id="p", batch_size=7))
    assert len(records) == payload["count"]


def test_session_restore_and_context_stay_functional(store):
    _seed(store)
    pack = session.start_session(store, project_id="p", query="batched retrieval latency")
    assert pack["sections"] and pack["used_tokens"] > 0
    assert "<memory" in pack["text"]
    ctx = store.build_context("p", query="batched retrieval latency", token_budget=1200)
    assert ctx["used_tokens"] <= 1200
    atlas = intelligence.build_atlas(store, project_id="p")
    assert atlas["counts"]["nodes"] > 0
