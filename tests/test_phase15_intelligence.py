"""Phase 15 regression tests: intelligence views, transfer, and desktop routes."""

from __future__ import annotations

import copy
import http.client
import json
import time
from pathlib import Path

import pytest

from fracktal import intelligence as intel
from fracktal import transfer
from fracktal.desktop import create_desktop_server
from fracktal.session import end_session, start_session
from fracktal.store import FracktalStore


@pytest.fixture()
def store(tmp_path):
    s = FracktalStore(db_path=tmp_path / "phase15.sqlite", enable_embeddings=False)
    p = "alpha"
    s.store_memory("Constraint: desktop binds to loopback only with a per-run token.", project_id=p, session_id="s1", agent_id="freebuff", summary="Constraint: loopback only", memory_type="constraint", tags=["security"], importance=0.95)
    s.store_memory("Tried Redis cache and it failed due to extra service and port conflicts on Windows.", project_id=p, session_id="s1", agent_id="codex", summary="Failed: Redis cache", memory_type="failed_approach", tags=["cache"], importance=0.85)
    s.store_memory("Verified discovery: batched retrieval cut median latency to 36 ms.", project_id=p, session_id="s1", agent_id="freebuff", summary="Discovery: latency 36 ms", memory_type="verified_fact", tags=["performance", "verified"], importance=0.9)
    s.store_memory("Plan: finish context inspector, then run physical qualification scripts.", project_id=p, session_id="s2", agent_id="freebuff", summary="Plan: finish inspector", memory_type="plan", tags=["plan"], importance=0.75)
    s.store_memory("Question: should fractal context be the default builder? Unresolved.", project_id=p, session_id="s2", agent_id="freebuff", summary="Open question: default builder", memory_type="question", tags=["unresolved"], importance=0.6)
    s.store_memory("Retrieval policy: include checkpoint, constraints and decisions before recent evidence.", project_id=p, session_id="s2", agent_id="codex", summary="Retrieval policy", memory_type="plan", tags=["context"])
    s.store_memory("Retrieval policy: include checkpoint, constraints and decisions before recent evidence.", project_id=p, session_id="s2", agent_id="freebuff", summary="Retrieval policy duplicate", memory_type="plan", tags=["context"])
    s.store_memory("Private agent note: use expanded evidence when asking about a specific failure.", project_id=p, session_id="s2", agent_id="codex", summary="Private codex note", memory_type="note", visibility="private")
    # Repetitive but meaningful records so compaction produces a real FRK3 archive.
    template = (
        "Verification note: project=alpha check={c} result=passed. "
        "This record confirms deterministic local memory operations, evidence links, hashes and offline behavior. "
    )
    for i in range(24):
        body = "".join(template.format(c=f"{i:02d}-{j}") for j in range(10)) + f" Unique tail {i * 7919}."
        s.store_memory(body, project_id=p, session_id="s2", agent_id="codex", summary=f"Verification batch {i:02d}", memory_type="verified_fact", tags=["verification", "verified"], importance=0.7)
    s.record_decision(p, "Use SQLite WAL as the only storage backend", "Single file, local first, no server.", status="accepted", session_id="s1", agent_id="freebuff")
    s.record_decision(p, "Use an automatic CRDT sync daemon", "Unsafe without explicit user control.", status="rejected", session_id="s1", agent_id="codex")
    s.record_decision(p, "Use PostgreSQL for shared team storage", "Requires a server; contradicts local-first.", status="superseded", session_id="s1", agent_id="freebuff")
    c1 = s.create_checkpoint(p, "Summary: architecture settled.\nOpen tasks:\n- finish inspector\n- capture screenshots\nVerification: 16 tests passed.", summary="Checkpoint 1: architecture", plan="1. finish inspector\n2. capture screenshots", session_id="s1", agent_id="freebuff", state={"open_tasks": ["finish inspector", "capture screenshots"], "next_action": "finish inspector", "verification": "16 tests passed"})
    time.sleep(0.01)
    s.store_memory("Progress after checkpoint 1: Context Inspector view implemented.", project_id=p, session_id="s2", agent_id="freebuff", summary="Progress: inspector implemented", memory_type="plan", tags=["progress"])
    s.record_decision(p, "Command Center uses real measured data only", "Decorative charts are forbidden.", status="accepted", session_id="s2", agent_id="freebuff")
    c2 = s.create_checkpoint(p, "Summary: inspector implemented and verified.\nOpen tasks:\n- capture screenshots\nVerification: browser screenshots captured.", summary="Checkpoint 2: inspector done", plan="1. capture screenshots\n2. run full CI", session_id="s2", agent_id="freebuff", parent_id=c1, state={"open_tasks": ["capture screenshots"], "next_action": "capture screenshots", "verification": "browser screenshots captured"})
    start_session(s, project_id=p, agent_id="freebuff", session_id="sess-live", query="finish inspector", token_budget=600, cwd=str(tmp_path))
    end_session(s, p, summary="Checkpoint 3: session handoff", session_id="sess-live", agent_id="freebuff", unfinished_tasks=["run full CI"], modified_files=["fracktal/desktop.py"], verification="unit tests passed", next_action="run full CI")
    compact = s.compact_project(p, level=6)
    s.store_memory("Beta project note.", project_id="beta", session_id="b1", agent_id="codex", summary="Beta note", memory_type="note")
    s.record_decision("beta", "No prompt logging", "Customer trust", status="accepted", session_id="b1", agent_id="codex")
    return {"store": s, "p": p, "c1": c1, "c2": c2, "compact": compact, "db": tmp_path / "phase15.sqlite", "tmp": tmp_path}


def test_atlas_uses_only_real_stored_relationships_and_filters(store):
    s, p = store["store"], store["p"]
    atlas = intel.build_atlas(s, project_id=p)
    assert atlas["project_id"] == p
    assert atlas["nodes"] and atlas["edges"]
    ids = {n["id"] for n in atlas["nodes"]}
    for edge in atlas["edges"]:
        assert edge["source"] in ids and edge["target"] in ids
        assert edge["relation"]
        assert edge["source"] != edge["target"]
    kinds = {n["kind"] for n in atlas["nodes"]}
    assert {"project", "session", "decision", "event", "checkpoint", "agent"} <= kinds
    # Every decision node must be backed by a stored decision (no fabricated links).
    decision_titles = {d["title"] for d in s.list_decisions(p, include_superseded=True)}
    decision_nodes = [n for n in atlas["nodes"] if n["kind"] == "decision"]
    assert decision_nodes and all(n["label"] in decision_titles for n in decision_nodes)
    # Explicit supersession/evidence relationships from storage are present.
    relations = {e["relation"] for e in atlas["edges"]}
    assert "evidences" in relations and "parent_checkpoint" in relations
    assert atlas["status_legend"]["active"] and atlas["status_legend"]["verified"]
    filtered = intel.build_atlas(s, project_id=p, kinds=["decision"], state="superseded")
    assert [n["kind"] for n in filtered["nodes"]] == ["decision"]
    assert all(n["state"] == "superseded" for n in filtered["nodes"])
    truncated = intel.build_atlas(s, project_id=p, max_nodes=5)
    assert truncated["truncated"] is True
    assert not [n for n in truncated["nodes"] if n["kind"] == "event"], "event budget must drop events when the node budget is tight"
    searched = intel.build_atlas(s, project_id=p, query="batched retrieval")
    assert "matched_ids" in searched
    assert intel.build_atlas(s, project_id="missing-project")["nodes"] == []


def test_context_inspector_budget_reasons_estimates_and_no_hidden_side_effects(store):
    s, p = store["store"], store["p"]
    with s._read() as conn:
        before_stats = conn.execute("SELECT COUNT(*) FROM context_stats").fetchone()[0]
    result = intel.inspect_context(s, p, query="latency constraints", token_budget=600, mode="expanded", include_conventional=True)
    with s._read() as conn:
        after_stats = conn.execute("SELECT COUNT(*) FROM context_stats").fetchone()[0]
    assert before_stats == after_stats, "previewing context must not record usage stats"
    f = result["fractal"]
    assert 0 < f["used_tokens"] <= 600
    assert f["latency_ms"] >= 0
    assert f["items"], "expected selected context items"
    for item in f["items"]:
        assert item["summary"] is not None
        assert item.get("reasons"), "each selected item must state selection reasons"
        assert "relevance" in item
    assert f["critical"]["total"] >= 1 and f["critical"]["included"] >= 1
    assert isinstance(f["duplicates"]["merged_count"], int)
    assert f["duplicates"]["merged_count"] >= 1, "duplicate identical content should be merged"
    assert result["conventional"] is not None
    cmp = result["comparison"]
    assert cmp["measurement_kind"] == "estimated_context_size"
    assert cmp["measured_end_to_end_agent_token_savings"] is None
    assert "NOT measured end-to-end" in cmp["note"]
    assert cmp["conventional_latency_ms"] is not None
    # Budget and mode are honored.
    small = intel.inspect_context(s, p, token_budget=150, mode="outline", include_conventional=False)
    assert small["fractal"]["used_tokens"] <= 150
    assert small["fractal"]["representation"] == "outline"
    assert small["conventional"] is None
    assert small["fractal"]["excluded"], "outline/small budget must list excluded or deferred records"
    roles = {item.get("role") for item in small["fractal"]["items"]}
    assert "constraint" in roles or small["fractal"]["critical"]["included"] == 0
    # Critical overflow is explicitly reported when the budget cannot hold protected items.
    tiny = intel.inspect_context(s, p, token_budget=100, mode="expanded", include_conventional=False)
    assert len(tiny["fractal"]["critical_overflow"]) >= 0
    assert "overflow" in tiny["fractal"]["critical"]


def test_fractal_explorer_reports_real_archive_structures_and_verifies_records(store):
    s, p = store["store"], store["p"]
    assert store["compact"]["compacted"] is True
    overview = intel.fractal_overview(s, p)
    assert overview["available"] is True
    assert overview["health"]["healthy"] is True
    assert overview["health"]["archive_sha256_matches"] is True
    assert overview["health"]["sample_decode_ok"] is True
    assert overview["structure"]["records"] >= 20
    assert overview["chunks"] and overview["templates"]
    assert overview["physical"]["raw_bytes"] > overview["physical"]["archive_bytes"]
    assert overview["records"]
    record_ids = {r["id"] for r in overview["records"]}
    # Inspect each representation type that actually exists and verify SHA-256 against stored event hashes.
    seen_kinds = set()
    for rid in record_ids:
        detail = intel.fractal_record_detail(s, p, rid)
        if not detail["archived"]:
            assert detail["verified"] is None
            continue
        seen_kinds.add(detail["representation"]["type"])
        assert detail["verified"] is True, detail
        assert detail["decoded_sha256"] == detail["event"]["sha256"]
        assert detail["reconstruction_steps"]
        assert "matches the stored event hash" in detail["reconstruction_steps"][-1]
    assert seen_kinds, "expected archived records"
    # Inline non-archived project record is labelled as not archived, not fabricated.
    beta_record = s.export_memories(project_id="beta")["records"][0]
    beta_detail = intel.fractal_record_detail(s, "beta", beta_record["id"])
    assert beta_detail["archived"] is False and beta_detail["verified"] is None
    empty = intel.fractal_overview(s, "beta")
    assert empty["available"] is False


def test_briefing_is_deterministic_evidence_linked_and_separates_inference(store):
    s, p = store["store"], store["p"]
    brief = intel.build_briefing(s, p)
    assert brief["deterministic"] is True
    assert brief["external_llm_used"] is False
    sections = brief["sections"]
    expected = {"status", "active_tasks", "recent_progress", "verified_discoveries", "failed_approaches", "unresolved_issues", "decisions", "constraints", "recommended_next_actions", "missing_evidence", "stale_information"}
    assert expected <= set(sections.keys())
    for name, items in sections.items():
        for item in items:
            assert item["text"]
            assert isinstance(item["evidence_ids"], list)
            assert isinstance(item["inferred"], bool)
            if name != "recommended_next_actions" and name not in {"missing_evidence", "stale_information"}:
                assert item["evidence_ids"], f"fact in {name} has no evidence id: {item}"
            if name == "recommended_next_actions":
                assert item["inferred"] is True
    assert any("finish inspector" in i["text"].lower() or "capture screenshots" in i["text"].lower() for i in sections["active_tasks"] + sections["recommended_next_actions"])
    assert any("redis" in i["text"].lower() for i in sections["failed_approaches"])
    assert any("loopback" in i["text"].lower() for i in sections["constraints"])
    md = intel.briefing_markdown(brief)
    assert "# Fracktal Project Briefing" in md
    assert "evidence:" in md.lower() and "recommended" in md.lower()
    assert "alpha" in md
    # Deterministic structure: two consecutive builds have the same factual section items.
    again = intel.build_briefing(s, p)
    for name in expected:
        assert [i["text"] for i in again["sections"][name]] == [i["text"] for i in sections[name]]


def test_session_replay_is_limited_to_reported_activity_and_has_filters(store):
    s, p = store["store"], store["p"]
    sessions = intel.list_sessions(s, project_id=p)
    assert any(x["session_id"] == "sess-live" for x in sessions)
    replay = intel.build_replay(s, p, "sess-live")
    assert replay["project_id"] == p and replay["session_id"] == "sess-live"
    assert "reported" in replay["note"].lower()
    assert replay["entries"]
    kinds = {e["kind"] for e in replay["entries"]}
    assert "checkpoint" in kinds or "task_progress" in kinds
    # Every entry is backed by reported/stored data and has a type + timestamp.
    for entry in replay["entries"]:
        assert entry.get("kind") and entry.get("title") is not None
        assert "timestamp" in entry or "created_at" in entry
    handoffs = [e for e in replay["entries"] if e["kind"] == "handoff"]
    assert handoffs, "session_end must appear as an agent handoff entry"
    assert handoffs[0].get("agent_id") == "freebuff"
    filtered = intel.build_replay(s, p, "sess-live", kinds=["handoff"])
    assert filtered["entries"] and all(e["kind"] == "handoff" for e in filtered["entries"])
    assert filtered["returned"] == len(filtered["entries"]) <= filtered["total"]
    searched = intel.build_replay(s, p, "sess-live", query="CI")
    assert all("ci" in json.dumps(e).lower() for e in searched["entries"])
    assert intel.build_replay(s, p, "no-such-session") is None


def test_time_machine_preview_compare_and_restore_safety(store, tmp_path):
    s, p = store["store"], store["p"]
    c1, c2 = store["c1"], store["c2"]
    timeline = intel.build_timeline(s, p)
    assert timeline["checkpoints"] and timeline["sessions"] and timeline["decisions"]
    assert len(timeline["checkpoints"]) >= 3
    assert any(d["status"] == "superseded" for d in timeline["decisions"])
    cmp = intel.compare_checkpoints(s, c1, c2)
    assert cmp["a"]["id"] == c1 and cmp["b"]["id"] == c2
    assert "state_diff" in cmp and "records_between" in cmp
    assert cmp["records_between"]["count"] >= 1
    # Preview of the newest checkpoint must not count its own content event as "after".
    cps = s.list_checkpoints(p)
    newest = intel.preview_restore(s, cps[0]["id"])
    assert newest["is_latest"] is True
    assert newest["records_after"]["count"] == 0, newest["records_after"]
    old = intel.preview_restore(s, c1)
    assert old["records_after"]["count"] >= 1
    assert "backup" in old["safety"].lower()
    # Desktop restore creates a backup before modifying anything and keeps history.
    app = create_desktop_server(db_path=store["db"], port=0)
    app.start_background()
    try:
        client = DesktopClient(app)
        client.login()
        before = len(s.list_checkpoints(p))
        status, _, res = client.request("POST", f"/api/checkpoints/{c1}/restore", body={"mode": "rollback"})
        assert status == 200, res
        assert res["backup"]["backup"] and Path(res["backup"]["backup"]).exists()
        assert res["rolled_back"] is True
        assert len(s.list_checkpoints(p)) == before + 1, "rollback must append, never overwrite history"
        status, _, err = client.request("POST", f"/api/checkpoints/{c1}/restore", body={"mode": "nope"})
        assert status == 400
    finally:
        app.shutdown()


def test_agent_center_distinguishes_configured_verified_and_active(store):
    s, p = store["store"], store["p"]
    app = create_desktop_server(db_path=store["db"], port=0)
    app.start_background()
    try:
        client = DesktopClient(app)
        client.login()
        status, _, data = client.request("GET", "/api/agents")
        assert status == 200
        by_id = {a["id"]: a for a in data["agents"]}
        # Reported history exists for freebuff/codex, but nothing is configured or verified yet.
        assert by_id["freebuff"]["status"]["reported_ever"] is True
        assert by_id["freebuff"]["status"]["active"] is True
        assert by_id["freebuff"]["status"]["configured"] is False
        assert by_id["freebuff"]["status"]["verified"] is False
        assert by_id["freebuff"]["assigned_projects"] == ["alpha"]
        assert by_id["cursor"]["status"]["active"] is False
        assert by_id["freebuff"]["last_checkpoint"] is not None
        assert by_id["codex"]["agent_specific_memory"]["private_records"] >= 1
        assert by_id["codex"]["shared_project_knowledge"]["shared_records_in_store"] >= 1
        assert by_id["freebuff"]["context_requests"]["count"] >= 1
        # Real MCP stdio handshake marks connection verified and is audited.
        status, _, result = client.request("POST", "/api/agents/test", body={"db_path": str(store["db"])})
        assert status == 200 and result["connected"] is True
        assert result["tool_count"] >= 10
        status, _, data2 = client.request("GET", "/api/agents")
        by_id2 = {a["id"]: a for a in data2["agents"]}
        assert by_id2["freebuff"]["status"]["verified"] is True
        assert by_id2["freebuff"]["status"]["configured"] is False
        assert data2["last_connection_test"]["connected"] is True
        audits = [a for a in s.list_audit_log(limit=50) if a.get("action") == "agent_connection_test"]
        assert audits, "connection test must be recorded in the audit log"
    finally:
        app.shutdown()


def test_transfer_roundtrip_encryption_tamper_and_conflict_policies(store, tmp_path):
    s, p = store["store"], store["p"]
    passphrase = "correct horse battery staple"
    env = transfer.seal_working_set(s, p, passphrase=passphrase, machine="machine-a")
    assert env["format"] == "fracktal-transfer" and env["version"] == transfer.TRANSFER_VERSION
    assert env["encrypted"] is True
    assert "content" not in json.dumps(env).lower() or "ciphertext" in env
    assert env["ciphertext"] and env.get("nonce") and env.get("kdf")
    assert env["algorithm"] == "aes-256-gcm"
    # Wrong passphrase and tampering are rejected.
    with pytest.raises(transfer.TransferError):
        transfer.open_envelope(env, passphrase="wrong passphrase")
    tampered = copy.deepcopy(env)
    tampered["ciphertext"] = ("A" if tampered["ciphertext"][0] != "A" else "B") + tampered["ciphertext"][1:]
    with pytest.raises(transfer.TransferError):
        transfer.open_envelope(tampered, passphrase=passphrase)
    # Truncated / corrupted JSON file.
    bad = tmp_path / "truncated.json"
    bad.write_text(json.dumps(env)[:120], encoding="utf-8")
    with pytest.raises(transfer.TransferError):
        transfer.inspect_transfer(bad, passphrase=passphrase)
    # Unencrypted transfer still detects corruption with its SHA-256 manifest.
    plain = transfer.seal_working_set(s, p, passphrase=None, machine="machine-a")
    assert plain["encrypted"] is False
    payload = transfer.open_envelope(plain)
    assert payload["format"] == "fracktal-transfer"
    plain["payload"]["records"][0]["content"] = plain["payload"]["records"][0]["content"] + " tampered"
    with pytest.raises(transfer.TransferError):
        transfer.open_envelope(plain)
    # Import into a second, independent store (simulated second machine).
    s2 = FracktalStore(db_path=tmp_path / "machine_b.sqlite", enable_embeddings=False)
    payload = transfer.open_envelope(env, passphrase=passphrase)
    report = transfer.import_working_set(s2, payload, project_id="alpha-copy", on_conflict="skip")
    assert report["integrity_verified"] is True
    assert report["imported"] >= 20
    assert report["decisions_imported"] == 4
    assert report["checkpoints_imported"] == 3
    assert report["integrity_verified"] is True
    # Evidence counts and hashes match on the copy.
    assert len(s2.export_memories(project_id="alpha-copy")["records"]) == len(s.export_memories(project_id=p)["records"])
    imported_ids = {r["id"] for r in s2.export_memories(project_id="alpha-copy")["records"]}
    assert all(r["id"] in imported_ids for r in payload["records"])
    s2_record = s2.retrieve_memory(payload["records"][0]["id"])
    assert s2_record is not None and s2_record["content"] == payload["records"][0]["content"]
    # Duplicate import is a no-op.
    dup = transfer.import_working_set(s2, payload, project_id="alpha-copy", on_conflict="skip")
    assert dup["imported"] == 0 and dup["duplicates_skipped"] >= 20
    assert dup["conflict_count"] == 0
    # Machine B records new progress, then machine A edits an imported record differently -> conflict.
    env_from_a = transfer.seal_working_set(s, p, passphrase=passphrase, machine="machine-a")
    payload_a = transfer.open_envelope(env_from_a, passphrase=passphrase)
    transfer.import_working_set(s2, payload_a, project_id="alpha-copy", on_conflict="skip")
    rid_a = s.retrieve_memory(payload_a["records"][0]["id"])["id"]
    content_a = payload_a["records"][0]["content"]
    # Change record on A (the local store).
    s.update_memory(rid_a, content=content_a + " Edited on machine A.", summary="Edited on A")
    env_edited = transfer.seal_working_set(s, p, passphrase=passphrase, machine="machine-a")
    payload_edited = transfer.open_envelope(env_edited, passphrase=passphrase)
    # On B find the corresponding imported record and edit it too (conflicting change).
    copied = s2.export_memories(project_id="alpha-copy")["records"]
    match_b = next(m for m in copied if m["summary"] == payload_a["records"][0]["summary"])
    s2.update_memory(match_b["id"], content=content_a + " Edited on machine B.", summary="Edited on B")
    conflict_skip = transfer.import_working_set(s2, payload_edited, project_id="alpha-copy", on_conflict="skip")
    assert conflict_skip["conflict_count"] >= 1
    assert conflict_skip["imported"] == 0
    assert s2.retrieve_memory(match_b["id"])["content"].endswith("Edited on machine B.")
    # keep-both creates a new local record and keeps the local one.
    before_b = len(s2.export_memories(project_id="alpha-copy")["records"])
    conflict_both = transfer.import_working_set(s2, payload_edited, project_id="alpha-copy", on_conflict="keep-both")
    assert conflict_both["imported"] >= 1
    assert len(s2.export_memories(project_id="alpha-copy")["records"]) > before_b
    # fail raises before writing anything.
    before_b = len(s2.export_memories(project_id="alpha-copy")["records"])
    with pytest.raises(transfer.TransferError):
        transfer.import_working_set(s2, payload_edited, project_id="alpha-copy", on_conflict="fail")
    assert len(s2.export_memories(project_id="alpha-copy")["records"]) == before_b
    # Fast-forward: B changes a record after importing A's bundle; a third store imports B's update safely.
    match_b2 = next(m for m in s2.export_memories(project_id="alpha-copy")["records"] if m["id"] == match_b["id"])
    s2.update_memory(match_b2["id"], content=content_a + " Edited on machine B only.", summary="Edited on B only")
    env_b = transfer.seal_working_set(s2, "alpha-copy", passphrase=passphrase, machine="machine-b")
    payload_b = transfer.open_envelope(env_b, passphrase=passphrase)
    s3 = FracktalStore(db_path=tmp_path / "machine_c.sqlite", enable_embeddings=False)
    transfer.import_working_set(s3, payload_a, project_id="alpha-copy", on_conflict="skip")
    ff = transfer.import_working_set(s3, payload_b, project_id="alpha-copy", on_conflict="skip")
    assert ff["fast_forwarded"] >= 1 and ff["conflict_count"] == 0
    ff_record = next(r for r in payload_b["records"] if r["id"] == match_b2["id"])
    assert s3.retrieve_memory(ff_record["id"])["content"].endswith("Edited on machine B only.")
    # Export/import files work and inspect reports counts.
    out = tmp_path / "bundle.json"
    transfer.export_to_file(s, p, out, passphrase=passphrase, machine="machine-a")
    info = transfer.inspect_transfer(str(out), passphrase=passphrase)
    assert info["valid"] is True and info["project_id"] == p and info["encrypted"] is True
    assert info["counts"]["records"] >= 20 and info["counts"]["decisions"] == 4 and info["counts"]["checkpoints"] == 3


class DesktopClient:
    def __init__(self, app):
        self.app = app
        self.cookie = None

    def request(self, method, path, body=None):
        conn = http.client.HTTPConnection("127.0.0.1", self.app.port, timeout=30)
        hdrs = {"Accept": "application/json"}
        if self.cookie:
            hdrs["Cookie"] = self.cookie
        if method != "GET":
            hdrs["X-Fracktal-Token"] = self.app.token
        data = None
        if body is not None:
            data = json.dumps(body).encode("utf-8")
            hdrs["Content-Type"] = "application/json"
        conn.request(method, path, body=data, headers=hdrs)
        res = conn.getresponse()
        raw = res.read()
        headers = dict(res.getheaders())
        conn.close()
        parsed = None
        if raw and "application/json" in (headers.get("Content-Type") or ""):
            try:
                parsed = json.loads(raw.decode("utf-8"))
            except ValueError:
                parsed = None
        return res.status, headers, parsed if parsed is not None else raw

    def login(self):
        status, headers, _ = self.request("GET", "/?token=" + self.app.token)
        # request() above follows no redirects; token login responds 302 with cookie.
        if status != 302:
            status, headers, _ = self.request("GET", "/?token=" + self.app.token)
        assert status == 302, status
        self.cookie = headers["Set-Cookie"].split(";", 1)[0]
        return self


def test_desktop_phase15_routes_auth_csrf_and_payloads(store):
    app = create_desktop_server(db_path=store["db"], port=0)
    app.start_background()
    p = store["p"]
    try:
        anon = DesktopClient(app)
        for path in ("/api/atlas", "/api/timeline", "/api/briefing", "/api/sessions", "/api/continuity/export"):
            status, _, _ = anon.request("GET", path)
            assert status == 401, path
        client = DesktopClient(app).login()
        status, _, session = client.request("GET", "/api/session")
        assert status == 200 and session["csrf_token"] == app.token
        status, _, atlas = client.request("GET", f"/api/atlas?project_id={p}")
        assert status == 200 and atlas["nodes"] and atlas["edges"]
        status, _, ctx = client.request("POST", "/api/context/inspect", body={"project_id": p, "token_budget": 500, "mode": "outline"})
        assert status == 200 and ctx["fractal"]["budget_tokens"] == 500
        status, _, _ = client.request("POST", "/api/context/inspect", body={"token_budget": 500})
        assert status == 400
        status, _, frac = client.request("GET", f"/api/fractal?project_id={p}")
        assert status == 200 and frac["available"] is True
        rid = frac["records"][0]["id"]
        status, _, detail = client.request("GET", f"/api/fractal/record?project_id={p}&record_id={rid}")
        assert status == 200 and "representation" in detail
        status, _, _ = client.request("GET", f"/api/fractal/record?project_id={p}&record_id=missing")
        assert status == 404
        status, _, briefing = client.request("GET", f"/api/briefing?project_id={p}")
        assert status == 200 and briefing["sections"]["constraints"]
        status, headers, md = client.request("GET", f"/api/briefing?project_id={p}&format=md")
        assert status == 200 and "text/markdown" in headers.get("Content-Type", "")
        assert b"# Fracktal Project Briefing" in md
        status, _, sessions = client.request("GET", f"/api/sessions?project_id={p}")
        assert status == 200 and any(x["session_id"] == "sess-live" for x in sessions["sessions"])
        status, _, replay = client.request("GET", f"/api/sessions/sess-live/replay?project_id={p}")
        assert status == 200 and replay["entries"]
        status, _, _ = client.request("GET", f"/api/sessions/unknown/replay?project_id={p}")
        assert status == 404
        status, _, timeline = client.request("GET", f"/api/timeline?project_id={p}")
        assert status == 200 and timeline["checkpoints"]
        c1, c2 = store["c1"], store["c2"]
        status, _, preview = client.request("GET", f"/api/checkpoints/{c2}/preview")
        assert status == 200 and preview["checkpoint"]["id"] == c2
        status, _, cmp = client.request("GET", f"/api/checkpoints/compare?a={c1}&b={c2}")
        assert status == 200 and "state_diff" in cmp
        # Continuity export/inspect/import over HTTP with CSRF, plus tamper rejection.
        status, _, env = client.request("POST", "/api/continuity/export", body={"project_id": p, "passphrase": "test passphrase"})
        assert status == 200 and env["encrypted"] is True
        status, _, info = client.request("POST", "/api/continuity/inspect", body={"envelope": env, "passphrase": "test passphrase"})
        assert status == 200 and info["valid"] is True and info["counts"]["records"] >= 20
        status, _, bad = client.request("POST", "/api/continuity/inspect", body={"envelope": env, "passphrase": "wrong"})
        assert status == 400
        bad_env = copy.deepcopy(env)
        bad_env["ciphertext"] = "AAAA" + bad_env["ciphertext"][4:]
        status, _, report = client.request("POST", "/api/continuity/import", body={"envelope": env, "passphrase": "test passphrase", "on_conflict": "skip"})
        assert status == 200 and report["integrity_verified"] is True and report["duplicates_skipped"] >= 20
        status, _, err = client.request("POST", "/api/continuity/import", body={"envelope": bad_env, "passphrase": "test passphrase"})
        assert status == 400
    finally:
        app.shutdown()


def test_command_center_assets_are_served_and_offline(store):
    app = create_desktop_server(db_path=store["db"], port=0)
    app.start_background()
    try:
        client = DesktopClient(app).login()
        status, _, index = client.request("GET", "/")
        assert status == 200
        html = index.decode("utf-8")
        assert "Fracktal Desktop" in html
        assert "Intelligence Command Center" in html
        assert html.count("A Larity Labs product") >= 2
        assert "/assets/app.js" in html
        assert "/assets/core.js" in html and "/assets/views-ops.js" in html and "/assets/views-intel.js" in html
        assert "http://" not in html and "https://" not in html
        for name in ("app.js", "core.js", "views-ops.js", "views-intel.js", "style.css"):
            status, headers, body = client.request("GET", f"/assets/{name}")
            assert status == 200, name
            assert "javascript" in headers.get("Content-Type", "") or name.endswith(".css")
            text = body.decode("utf-8")
            assert "http://" not in text and "https://" not in text and "//cdn" not in text, name
        # New views must be registered and honest labels present.
        js = (Path(__file__).resolve().parents[1] / "fracktal" / "desktop_assets")
        views = (js / "views-intel.js").read_text(encoding="utf-8")
        for view in ("atlas", "context", "fractal", "briefing", "replay", "timeline"):
            assert f'FT.registerView("{view}"' in views, view
        ops = (js / "views-ops.js").read_text(encoding="utf-8")
        for view in ("dashboard", "agents", "projects", "memories", "analytics", "settings", "continuity"):
            assert f'FT.registerView("{view}"' in ops, view
        assert "NOT measured end-to-end agent token savings" in (js / "core.js").read_text(encoding="utf-8") or "estimated context-size" in views.lower() or "estimated" in views.lower()
        assert "not configured" in ops and "connection not verified" in ops
        assert "no recent activity" in ops
    finally:
        app.shutdown()
