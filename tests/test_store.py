"""Tests for the modernized SQLite store, context packs and AIWG adapter."""

import asyncio
import json
import multiprocessing
import os
import sys
import time
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from fracktal import codec
from fracktal.store import FracktalStore, IntegrityError, StoreError


@pytest.fixture()
def store(tmp_path):
    return FracktalStore(db_path=tmp_path / "memory.db", enable_embeddings=False)


def test_lossless_roundtrip_and_compression(store):
    samples = [
        "",
        "A",
        "Hello, 世界! 🌍",
        "def f(x):\n    return x * 2\n" * 200,
        json.dumps({"users": [{"id": i, "name": f"user-{i}"} for i in range(50)]}),
        "!@#$%^&*()_+-=[]{}|;':\",./<>?",
    ]
    for text in samples:
        memory_id = store.store_memory(text, project_id="p1", summary="sample")
        result = store.retrieve_memory(memory_id)
        assert result["content"] == text
        assert result["integrity"]["sha256"] == codec.sha256_text(text)
        assert result["integrity"]["raw_bytes"] == len(text.encode("utf-8"))
        # Stored size is real compressed bytes, not character count.
        if len(text) > 100:
            assert result["integrity"]["stored_bytes"] < result["integrity"]["raw_bytes"]


def test_symbols_are_deterministic_across_processes():
    text = "deterministic symbols must not depend on PYTHONHASHSEED"
    a = codec.symbol_profile(text)
    # Run a subprocess with a different hash seed and compare.
    import subprocess

    out = subprocess.check_output(
        [
            sys.executable,
            "-c",
            "import sys; sys.path.insert(0, %r); from fracktal import codec; "
            "print(codec.symbol_profile(%r)[1])" % (str(ROOT), text),
        ],
        env={**os.environ, "PYTHONHASHSEED": "12345"},
        text=True,
    ).strip()
    assert a[1] == out


def test_tamper_is_detected(store, tmp_path):
    memory_id = store.store_memory("integrity matters", project_id="p1")
    import sqlite3

    conn = sqlite3.connect(str(tmp_path / "memory.db"))
    conn.execute("UPDATE events SET content_zlib = ? WHERE id = ?", (b"not-zlib", memory_id))
    conn.commit()
    conn.close()
    with pytest.raises(IntegrityError):
        store.retrieve_memory(memory_id)
    report = store.verify_integrity()
    assert report["ok"] is False
    assert report["failures"][0]["id"] == memory_id


def test_project_scoping_and_filters(store):
    a = store.store_memory("alpha auth token bug", project_id="alpha", tags=["auth"], kind="log", event_type="tool_run")
    b = store.store_memory("beta auth token docs", project_id="beta", tags=["docs"])
    other = store.store_memory("alpha ui color tweak", project_id="alpha", tags=["ui"])
    assert all(r.project_id == "alpha" for r in store.search_memories("auth", project_id="alpha"))
    ids = [r.id for r in store.search_memories("", project_id="beta")]
    assert ids == [b]
    auth_only = [r.id for r in store.search_memories("token", project_id="alpha", tags=["auth"])]
    assert auth_only == [a]
    kinds = [r.id for r in store.search_memories("auth", project_id="alpha", kinds=["log"])]
    assert kinds == [a]
    assert other not in kinds
    assert len(store.list_events(project_id="alpha")) == 2


def test_search_ranks_relevant_record_first(store):
    for i in range(30):
        store.store_memory(
            f"analytics worker {i} processed shard {i} successfully with no errors",
            project_id="p",
            tags=["noise"],
        )
    target = store.store_memory(
        "pytest::test_login_refresh_token FAILED AssertionError: expected 200 got 401",
        project_id="p",
        tags=["tests"],
        event_type="test_result",
    )
    results = store.search_memories("test_login_refresh_token failure", project_id="p", limit=3)
    assert results
    assert results[0].id == target


def test_decisions_supersede_chain(store):
    d1 = store.record_decision("p", "Use REST", "Simple and stable", status="accepted")
    d2 = store.record_decision("p", "Use GraphQL", "Client needs flexible queries", supersedes=d1)
    old = store.get_decision(d1)
    assert old["status"] == "superseded"
    assert old["superseded_by"] == d2
    open_decisions = store.list_decisions("p")
    assert [d["id"] for d in open_decisions] == [d2]
    all_decisions = store.list_decisions("p", include_superseded=True)
    assert len(all_decisions) == 2
    store.update_decision_status(d2, "accepted")
    assert store.get_decision(d2)["status"] == "accepted"
    with pytest.raises(StoreError):
        store.update_decision_status(d2, "bogus")
    # Decision is also stored as searchable history.
    assert store.search_memories("GraphQL", project_id="p")
    assert store.list_events(project_id="p", event_type="decision")


def test_checkpoint_chain_restore_and_rollback(store):
    c1 = store.create_checkpoint(
        "p",
        "Checkpoint one body",
        summary="first",
        plan="1) build 2) test",
        state={"open_tasks": ["build"], "active_decisions": []},
    )
    time.sleep(0.01)
    c2 = store.create_checkpoint(
        "p",
        "Checkpoint two body",
        summary="second",
        plan="1) ship",
        state={"open_tasks": ["ship"]},
        parent_id=c1,
    )
    latest = store.get_latest_checkpoint("p")
    assert latest["id"] == c2
    assert latest["content"] == "Checkpoint two body"
    assert latest["state"]["open_tasks"] == ["ship"]
    assert latest["parent_id"] == c1

    restored = store.restore_checkpoint(c1, project_id="p", session_id="s1")
    assert restored["restored"] is True
    assert restored["checkpoint"]["content"] == "Checkpoint one body"
    assert restored["checkpoint"]["state"]["open_tasks"] == ["build"]
    # Restore is auditable, and restore does not move the "latest" pointer.
    assert store.get_latest_checkpoint("p")["id"] == c2
    restore_events = store.list_events(project_id="p", event_type="note")
    assert any(e["summary"].startswith("Restored checkpoint") for e in restore_events)

    rolled = store.rollback_to_checkpoint(c1, session_id="s2")
    assert rolled["rolled_back"] is True
    new_latest = store.get_latest_checkpoint("p")
    assert new_latest["id"] == rolled["new_checkpoint_id"]
    assert new_latest["parent_id"] == c1
    assert new_latest["content"] == "Checkpoint one body"
    assert len(store.list_checkpoints("p")) == 3
    with pytest.raises(StoreError):
        store.restore_checkpoint("missing-id")


def test_working_set_and_build_context_budget(store):
    store.record_file_change("p", "src/auth.py", "diff old refresh_token\n+new latest()", tags=["auth"])
    store.record_test_result("p", "test_login", "failed", "AssertionError 401", tags=["tests"])
    store.record_tool_run("p", "pytest", "pytest -q", "1 failed", status="failure")
    store.create_checkpoint(
        "p", "Checkpoint: fix refresh token", summary="Auth checkpoint", plan="add regression test"
    )
    store.record_decision("p", "Block release", "Until regression test merges", status="accepted")
    for i in range(40):
        store.store_memory(
            f"noise log {i} analytics shard processed " + ("x" * 300),
            project_id="p",
            tags=["noise"],
        )

    ws = store.restore_working_set("p", recent_limit=60)
    assert ws["checkpoint"]["summary"] == "Auth checkpoint"
    assert ws["open_decisions"]
    assert ws["recent_events"]["file_diff"]

    context = store.build_context("p", query="why does refresh token test fail", token_budget=400)
    assert context["used_tokens"] <= 400
    assert codec.estimate_tokens(context["text"]) <= context["used_tokens"]
    assert "refresh token" in context["text"].lower()
    assert "Checkpoint" in context["text"]
    assert context["sections"]["checkpoint"] is not None
    assert context["sections"]["decisions"]

    # A tiny budget must still be respected.
    tiny = store.build_context("p", query="refresh token", token_budget=30)
    assert tiny["used_tokens"] <= 30
    assert len(tiny["text"]) <= 30 * 4

    with pytest.raises(StoreError):
        store.build_context("p", token_budget=0)


def test_shared_and_private_agent_memory(store):
    shared = store.store_memory("shared project fact", project_id="p", agent_id="agent-a")
    private = store.store_memory(
        "agent-a private scratchpad", project_id="p", agent_id="agent-a", visibility="private"
    )
    # Agent A sees both.
    ids_a = {r.id for r in store.search_memories("fact scratchpad", project_id="p", agent_id="agent-a")}
    assert {shared, private} <= ids_a
    # Agent B sees only shared.
    ids_b = {r.id for r in store.search_memories("fact scratchpad", project_id="p", agent_id="agent-b")}
    assert shared in ids_b
    assert private not in ids_b
    assert store.retrieve_memory(private, agent_id="agent-b") is None
    assert store.retrieve_memory(private, agent_id="agent-a") is not None
    # Private memory without an agent is rejected.
    with pytest.raises(StoreError):
        store.store_memory("x", project_id="p", visibility="private")


def test_stats_optimize_backup_and_fts_rebuild(tmp_path):
    db = tmp_path / "m.db"
    store = FracktalStore(db_path=db, enable_embeddings=False)
    for i in range(20):
        store.store_memory("repeated code line\n" * 40 + str(i), project_id="p")
    stats = store.get_stats()
    assert stats["total_memories"] == 20
    assert stats["compression_ratio"] > 2.0  # highly repetitive payloads compress well
    assert stats["projects"] == {"p": 20}
    assert store.optimize_corpus()["optimized"] is True
    backup_path = store.backup(tmp_path / "backup.db")
    backup_store = FracktalStore(db_path=backup_path)
    assert backup_store.get_stats()["total_memories"] == 20
    assert store.verify_integrity()["ok"] is True
    rebuilt = store.rebuild_indexes()
    assert rebuilt["fts_rows"] == 20
    assert store.search_memories("repeated code", project_id="p")


def test_import_legacy_dir(tmp_path):
    legacy = tmp_path / "legacy"
    legacy.mkdir()
    payload = {
        "original_data": "Legacy note about cache warmup",
        "frsoe_codex": {
            "metadata": {
                "id": "legacy-1",
                "timestamp": 123.0,
                "project_id": "old-project",
                "event_type": "note",
                "kind": "note",
                "tags": ["imported"],
                "summary": "legacy summary",
                "extra": {"source_note": True},
            }
        },
        "recursive_compression": {},
        "combined_stats": {},
    }
    (legacy / "legacy-1.json").write_text(json.dumps(payload), encoding="utf-8")
    (legacy / "index.json").write_text("[]", encoding="utf-8")
    (legacy / "broken.json").write_text("{not json", encoding="utf-8")
    store = FracktalStore(db_path=tmp_path / "m.db", enable_embeddings=False)
    result = store.import_legacy_dir(legacy)
    assert result["imported"] == 1
    assert result["failed"]
    fetched = store.retrieve_memory("legacy-1")
    assert fetched["content"] == "Legacy note about cache warmup"
    assert fetched["metadata"]["project_id"] == "old-project"
    assert fetched["metadata"]["extra"]["source_note"] is True
    # Re-import skips duplicates.
    assert store.import_legacy_dir(legacy)["skipped"] >= 1


def test_aiwg_import_status_export(tmp_path):
    from fracktal import aiwg

    aiwg_dir = tmp_path / ".aiwg"
    (aiwg_dir / "architecture").mkdir(parents=True)
    (aiwg_dir / "architecture" / "adr-001.md").write_text("# ADR 1\nUse SQLite for memory.\n")
    (aiwg_dir / "requirements").mkdir()
    (aiwg_dir / "requirements" / "req.md").write_text("Must keep context under 2000 tokens.\n")
    (aiwg_dir / "image.bin").write_bytes(b"\x00\x01")
    store = FracktalStore(db_path=tmp_path / "m.db", enable_embeddings=False)

    assert aiwg.discover_aiwg(tmp_path) == aiwg_dir
    first = aiwg.import_aiwg(store, "p", aiwg_dir)
    assert len(first["imported"]) == 2
    second = aiwg.import_aiwg(store, "p", aiwg_dir)
    assert second["imported"] == [] and second["skipped"] == 2
    st = aiwg.status(store, "p", aiwg_dir)
    assert st["unchanged"] == 2

    # Change one artifact and check detection.
    (aiwg_dir / "requirements" / "req.md").write_text("Changed requirement.\n")
    st = aiwg.status(store, "p", aiwg_dir)
    assert st["changed"] == ["requirements/req.md"]
    third = aiwg.import_aiwg(store, "p", aiwg_dir)
    assert third["imported"] == ["requirements/req.md"]

    # Artifacts are searchable.
    assert store.search_memories("SQLite memory", project_id="p")

    exported = aiwg.export_context(store, "p", aiwg_dir, token_budget=300)
    out = Path(exported["path"])
    assert out.exists()
    text = out.read_text(encoding="utf-8")
    assert "ADR 1" in text or "SQLite" in text
    # Export dir is never re-imported as an AIWG artifact.
    assert aiwg.import_aiwg(store, "p", aiwg_dir)["imported"] == []


def _worker(db_path: str, agent: int, writes: int) -> int:
    store = FracktalStore(db_path=db_path, enable_embeddings=False)
    for i in range(writes):
        store.store_memory(
            f"agent {agent} write {i} payload " + ("data " * 20),
            project_id="shared-project",
            agent_id=f"agent-{agent}",
        )
        store.store_memory(
            f"agent {agent} private {i}",
            project_id="shared-project",
            agent_id=f"agent-{agent}",
            visibility="private",
        )
    return writes * 2


def test_concurrent_process_writers_lose_nothing(tmp_path):
    db_path = str(tmp_path / "concurrent.db")
    FracktalStore(db_path=db_path, enable_embeddings=False)  # init schema
    ctx = multiprocessing.get_context("spawn")
    with ctx.Pool(processes=3) as pool:
        results = pool.starmap(_worker, [(db_path, a, 15) for a in range(3)])
    assert sum(results) == 90
    store = FracktalStore(db_path=db_path, enable_embeddings=False)
    stats = store.get_stats()
    assert stats["total_memories"] == 90
    assert store.verify_integrity()["ok"] is True
    # Each agent sees its own private records, not other agents' private ones.
    for agent in range(3):
        visible = store.search_memories(
            "private", project_id="shared-project", agent_id=f"agent-{agent}", limit=200
        )
        private_for_agent = [r for r in visible if r.scope == "private"]
        assert len(private_for_agent) == 15
        assert all(r.agent_id == f"agent-{agent}" for r in private_for_agent)


def test_crash_recovery_reopen(tmp_path):
    db_path = tmp_path / "reopen.db"
    store = FracktalStore(db_path=db_path, enable_embeddings=False)
    mid = store.store_memory("survives reopen", project_id="p")
    # Simulate a process that exits without calling close/checkpoint.
    del store
    reopened = FracktalStore(db_path=db_path, enable_embeddings=False)
    assert reopened.retrieve_memory(mid)["content"] == "survives reopen"
    assert reopened.verify_integrity()["ok"] is True


def test_mcp_server_tools_and_resources(tmp_path):
    from mcp_server.server import create_server

    store = FracktalStore(db_path=tmp_path / "mcp.db", enable_embeddings=False)
    server = create_server(store)
    tool_names = {t.name for t in asyncio.run(server.list_tools())}
    for expected in [
        "store_memory",
        "retrieve_memory",
        "search_memories",
        "build_context",
        "create_checkpoint",
        "restore_working_set",
        "record_decision",
        "list_decisions",
        "restore_checkpoint",
        "rollback_to_checkpoint",
        "verify_store",
    ]:
        assert expected in tool_names

    async def flow():
        stored = await server.call_tool(
            "store_memory",
            {"content": "MCP smoke test content", "project_id": "p", "summary": "smoke"},
        )
        payload = json.loads(stored.content[0].text)
        memory_id = payload["id"]
        fetched = await server.call_tool("retrieve_memory", {"memory_id": memory_id})
        assert json.loads(fetched.content[0].text)["content"] == "MCP smoke test content"
        await server.call_tool(
            "create_checkpoint",
            {"project_id": "p", "content": "checkpoint body", "summary": "cp"},
        )
        ws = await server.call_tool("restore_working_set", {"project_id": "p"})
        assert json.loads(ws.content[0].text)["checkpoint"]["summary"] == "cp"
        ctx = await server.call_tool(
            "build_context",
            {"project_id": "p", "query": "smoke test", "token_budget": 200},
        )
        parsed = json.loads(ctx.content[0].text)
        assert "MCP smoke test content" in parsed["text"]
        resources = await server.list_resources()
        assert any(str(r.uri) == "fracktal://projects" for r in resources)

    asyncio.run(flow())
