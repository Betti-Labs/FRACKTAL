"""Tests for Fracktal Desktop: auth, CSRF, API endpoints and offline assets."""

from __future__ import annotations

import http.client
import json
import urllib.parse
from pathlib import Path

import pytest

from fracktal.desktop import DesktopApp, create_desktop_server, run_desktop
from fracktal.store import FracktalStore


@pytest.fixture()
def desktop(tmp_path, monkeypatch):
    home = tmp_path / "home"
    home.mkdir()
    monkeypatch.setenv("FRACKTAL_HOME", str(home))
    monkeypatch.delenv("FRACKTAL_DB", raising=False)
    db_path = tmp_path / "desktop.sqlite"
    store = FracktalStore(db_path=db_path, enable_embeddings=False)
    m1 = store.store_memory(
        "Use SQLite WAL as the only storage backend",
        project_id="alpha",
        summary="Storage baseline",
        tags=["storage"],
        kind="log",
    )
    store.store_memory("Beta project note about UI colors", project_id="beta", summary="Beta note")
    store.record_decision("alpha", "Use SQLite WAL", "crash safe and local", status="accepted")
    store.record_decision("alpha", "Use vector store", "GPU needed", status="rejected")
    c1 = store.create_checkpoint(
        "alpha",
        "Checkpoint body with open tasks",
        summary="Session checkpoint",
        plan="1. finish tests",
        state={"open_tasks": ["finish tests"]},
    )
    store.store_memory(
        "Tried Redis cache, failed because extra service",
        project_id="alpha",
        summary="Redis cache failed",
        memory_type="failed_approach",
    )
    store.record_context_stat(project_id="alpha", builder="session_start", tokens=120, latency_ms=4.0)
    store.record_context_stat(project_id="alpha", builder="build_context", tokens=80, latency_ms=9.0)
    project_dir = tmp_path / "proj-alpha"
    project_dir.mkdir()
    app = create_desktop_server(db_path=db_path, port=0)
    app.start_background()
    try:
        yield {"app": app, "store": store, "db": db_path, "home": home, "project_dir": project_dir, "memory_id": m1, "checkpoint_id": c1}
    finally:
        app.shutdown()


class Client:
    def __init__(self, app: DesktopApp, token: str | None = None, host_header: str | None = None):
        self.app = app
        self.token = token
        self.host_header = host_header
        self.cookie: str | None = None

    def request(self, method: str, path: str, body=None, headers=None, use_cookie=True, use_csrf=True):
        conn = http.client.HTTPConnection("127.0.0.1", self.app.port, timeout=15)
        hdrs = {"Accept": "application/json"}
        if self.token and use_csrf and method != "GET":
            hdrs["X-Fracktal-Token"] = self.token
        if use_cookie and self.cookie:
            hdrs["Cookie"] = self.cookie
        if body is not None:
            data = json.dumps(body).encode("utf-8")
            hdrs["Content-Type"] = "application/json"
        else:
            data = None
        if headers:
            hdrs.update(headers)
        if self.host_header:
            conn.putrequest(method, path, skip_host=True)
            conn.putheader("Host", self.host_header)
            for k, v in hdrs.items():
                conn.putheader(k, v)
            conn.putheader("Content-Length", str(len(data or b"")))
            conn.endheaders(data)
        else:
            conn.request(method, path, body=data, headers=hdrs)
        res = conn.getresponse()
        raw = res.read()
        res_headers = dict(res.getheaders())
        conn.close()
        parsed = None
        if raw and "application/json" in (res_headers.get("Content-Type") or ""):
            try:
                parsed = json.loads(raw.decode("utf-8"))
            except ValueError:
                parsed = None
        return res.status, res_headers, parsed if parsed is not None else raw

    def login(self):
        status, headers, _ = self.request("GET", f"/?token={self.app.token}", use_cookie=False)
        assert status == 302
        cookie_header = headers.get("Set-Cookie", "")
        self.cookie = cookie_header.split(";", 1)[0]
        assert self.cookie.startswith("fracktal_desktop=")
        return headers


def test_index_requires_token_and_sets_secure_cookie(desktop):
    app = desktop["app"]
    client = Client(app)
    status, _, _ = client.request("GET", "/", use_cookie=False)
    assert status == 401
    status, _, _ = client.request("GET", "/?token=wrong-token", use_cookie=False)
    assert status == 401
    headers = client.login()
    cookie_header = headers["Set-Cookie"]
    assert "HttpOnly" in cookie_header
    assert "SameSite=Strict" in cookie_header
    status, headers, body = client.request("GET", "/", use_cookie=False, headers={"Cookie": client.cookie})
    assert status == 200
    text = body.decode("utf-8")
    assert "Fracktal Desktop" in text
    assert "/assets/app.js" in text
    # No external resources in the HTML shell.
    assert "http://" not in text and "https://" not in text


def test_api_requires_authentication(desktop):
    app = desktop["app"]
    anon = Client(app)
    for path in ("/api/overview", "/api/session", "/api/projects", "/api/memories", "/api/settings"):
        status, _, data = anon.request("GET", path)
        assert status == 401, path
        assert data["error"]
    # Bearer token works without a cookie.
    client = Client(app, token=app.token, host_header=None)
    status, _, data = client.request("GET", "/api/session", use_cookie=False, headers={"Authorization": f"Bearer {app.token}"})
    assert status == 200
    assert data["csrf_token"] == app.token


def test_foreign_host_and_origin_are_rejected(desktop):
    app = desktop["app"]
    client = Client(app, token=app.token)
    client.login()
    evil_host = Client(app, token=app.token, host_header="evil.example:80")
    evil_host.cookie = client.cookie
    status, _, data = evil_host.request("GET", "/api/overview")
    assert status == 403
    status, _, data = client.request("GET", "/api/overview", headers={"Origin": "http://evil.example"})
    assert status == 403
    # Same-origin requests are accepted.
    status, _, _ = client.request("GET", "/api/overview", headers={"Origin": app.base_url})
    assert status == 200


def test_state_changing_requests_need_csrf_header(desktop):
    app = desktop["app"]
    client = Client(app, token=app.token)
    client.login()
    memory_id = desktop["memory_id"]
    status, _, data = client.request(
        "POST", f"/api/memories/{memory_id}/archive", body={"archived": True}, use_csrf=False
    )
    assert status == 403
    assert "X-Fracktal-Token" in data["error"]
    status, _, data = client.request("POST", f"/api/memories/{memory_id}/archive", body={"archived": True})
    assert status == 200
    assert data["status"] == "archived"


def test_overview_projects_memories_search_health(desktop):
    app = desktop["app"]
    client = Client(app, token=app.token)
    client.login()
    status, _, overview = client.request("GET", "/api/overview")
    assert status == 200
    assert overview["total_memories"] >= 5
    assert overview["db_bytes"] > 0
    project_ids = [p["project_id"] for p in overview["projects"]]
    assert "alpha" in project_ids and "beta" in project_ids
    assert overview["context_stats"]["total_builds"] == 2
    assert overview["health"]["health_score"] is not None

    status, _, projects = client.request("GET", "/api/projects")
    assert status == 200
    assert {p["project_id"] for p in projects["projects"]} >= {"alpha", "beta"}

    status, _, detail = client.request("GET", "/api/projects/alpha")
    assert status == 200
    assert detail["decisions"] and detail["checkpoints"]
    assert detail["decision_count"] == len(detail["decisions"]) >= 2
    assert detail["checkpoint_count"] == len(detail["checkpoints"]) >= 1
    assert any(c["id"] == desktop["checkpoint_id"] for c in detail["checkpoints"])

    status, _, results = client.request("GET", "/api/memories?" + urllib.parse.urlencode({"query": "SQLite", "project_id": "alpha"}))
    assert status == 200
    assert results["count"] >= 1
    assert all(item["project_id"] == "alpha" for item in results["items"])

    status, _, filtered = client.request("GET", "/api/memories?" + urllib.parse.urlencode({"project_id": "alpha", "memory_type": "failed_approach"}))
    assert status == 200
    assert all(item["memory_type"] == "failed_approach" for item in filtered["items"])

    status, _, health = client.request("GET", "/api/health?project_id=alpha")
    assert status == 200
    assert "health_score" in health and health["project_id"] == "alpha"

    # Full-text search must not leak another project's records.
    status, _, beta_results = client.request("GET", "/api/memories?" + urllib.parse.urlencode({"query": "SQLite", "project_id": "beta"}))
    assert status == 200
    assert all(item["project_id"] == "beta" for item in beta_results["items"])


def test_memory_inspect_edit_archive_restore_and_delete_gate(desktop):
    app = desktop["app"]
    client = Client(app, token=app.token)
    client.login()
    memory_id = desktop["memory_id"]

    status, _, record = client.request("GET", f"/api/memories/{memory_id}")
    assert status == 200
    assert record["content"].startswith("Use SQLite WAL")
    assert record["metadata"]["summary"] == "Storage baseline"

    status, _, edited = client.request(
        "PATCH", f"/api/memories/{memory_id}",
        body={"summary": "Storage baseline edited", "content": "Use SQLite WAL and nothing else", "tags": ["storage", "edited"], "importance": 0.9},
    )
    assert status == 200 and edited["content_changed"] is True
    status, _, record = client.request("GET", f"/api/memories/{memory_id}")
    assert record["content"] == "Use SQLite WAL and nothing else"
    assert record["metadata"]["importance"] == 0.9
    assert "edited" in record["metadata"]["tags"]

    # Invalid edits are rejected.
    status, _, err = client.request("PATCH", f"/api/memories/{memory_id}", body={"importance": 5})
    assert status == 400 and "importance" in err["error"]

    status, _, archived = client.request("POST", f"/api/memories/{memory_id}/archive", body={"archived": True})
    assert status == 200 and archived["status"] == "archived"
    status, _, restored = client.request("POST", f"/api/memories/{memory_id}/archive", body={"archived": False})
    assert status == 200 and restored["status"] == "active"

    # Deletion is disabled by default in config.
    status, _, denied = client.request("DELETE", f"/api/memories/{memory_id}")
    assert status == 403
    assert "Deletion is disabled" in denied["error"]

    # Enable deletion through settings, then delete.
    status, _, saved = client.request("PUT", "/api/settings", body={"agent_permissions": {"allow_delete": True}})
    assert status == 200
    status, _, deleted = client.request("DELETE", f"/api/memories/{memory_id}")
    assert status == 200 and deleted["deleted"] is True
    status, _, missing = client.request("GET", f"/api/memories/{memory_id}")
    assert status == 404


def test_checkpoint_restore_and_rollback_endpoints(desktop):
    app = desktop["app"]
    client = Client(app, token=app.token)
    client.login()
    checkpoint_id = desktop["checkpoint_id"]
    status, _, restored = client.request("POST", f"/api/checkpoints/{checkpoint_id}/restore", body={"mode": "restore"})
    assert status == 200
    assert restored["restored"] is True
    assert restored["checkpoint"]["id"] == checkpoint_id
    status, _, rolled = client.request("POST", f"/api/checkpoints/{checkpoint_id}/restore", body={"mode": "rollback"})
    assert status == 200
    assert rolled["rolled_back"] is True
    assert rolled["new_checkpoint_id"] != checkpoint_id


def test_export_import_roundtrip(desktop):
    app = desktop["app"]
    client = Client(app, token=app.token)
    client.login()
    status, headers, raw = client.request("GET", "/api/memories/export?project_id=alpha")
    assert status == 200
    payload = raw if isinstance(raw, dict) else json.loads(raw.decode("utf-8"))
    assert payload["format"] == "fracktal-export"
    assert payload["count"] >= 4
    assert "attachment" in headers.get("Content-Disposition", "")

    status, _, result = client.request(
        "POST", "/api/memories/import", body={"payload": payload, "project_id": "alpha-copy"}
    )
    assert status == 200
    assert result["imported"] == payload["count"]
    assert result["rejected_count"] == 0

    status, _, copied = client.request("GET", "/api/memories?" + urllib.parse.urlencode({"project_id": "alpha-copy", "limit": 100}))
    assert status == 200
    assert copied["count"] == payload["count"]

    # Invalid payload is rejected with a clear error.
    status, _, err = client.request("POST", "/api/memories/import", body={"payload": {"format": "nope", "records": []}})
    assert status == 400


def test_analytics_reports_measured_values_only(desktop):
    app = desktop["app"]
    client = Client(app, token=app.token)
    client.login()
    status, _, data = client.request("GET", "/api/analytics")
    assert status == 200
    assert data["context"]["total_builds"] == 2
    assert data["context"]["total_tokens"] == 200
    assert data["context"]["median_latency_ms"] > 0
    assert data["history_comparison"]["actual_agent_token_usage"]["measured"] is False
    assert data["history_comparison"]["full_history_token_estimate"] > 0
    assert "estimate" in data["history_comparison"]["note"].lower()
    assert data["storage"]["raw_bytes"] > 0
    assert data["storage"]["stored_bytes"] > 0
    expected_ratio = round(data["storage"]["raw_bytes"] / data["storage"]["stored_bytes"], 3)
    assert data["storage"]["compression_ratio"] == expected_ratio
    assert isinstance(data["storage"]["growth"], list) and data["storage"]["growth"]
    assert data["session_recovery"]["checkpoints_available"] >= 1
    assert "jobs" in data


def test_settings_validation_and_roundtrip(desktop):
    app = desktop["app"]
    client = Client(app, token=app.token)
    client.login()
    status, _, settings = client.request("GET", "/api/settings")
    assert status == 200
    assert Path(settings["config_path"]).parent == desktop["home"]
    assert settings["problems"] == []

    status, _, err = client.request("PUT", "/api/settings", body={"desktop": {"host": "0.0.0.0"}})
    assert status == 400 and "loopback" in err["error"]
    status, _, err = client.request("PUT", "/api/settings", body={"context": {"token_budget": 5}})
    assert status == 400
    status, _, err = client.request("PUT", "/api/settings", body={"compression": {"level": 99}})
    assert status == 400
    status, _, err = client.request("PUT", "/api/settings", body={"retention": {"min_importance_keep": 2}})
    assert status == 400

    status, _, saved = client.request(
        "PUT", "/api/settings",
        body={
            "context": {"token_budget": 1800},
            "compression": {"level": 6, "auto_compact": True},
            "retention": {"archive_noise_days": 60},
        },
    )
    assert status == 200
    assert saved["config"]["context"]["token_budget"] == 1800
    assert saved["config"]["compression"]["level"] == 6
    assert saved["config"]["retention"]["archive_noise_days"] == 60
    # Unknown top-level keys are ignored, existing sections preserved.
    status, _, settings2 = client.request("GET", "/api/settings")
    assert settings2["config"]["storage"]["backup_keep"] == 7


def test_backup_retention_diagnostics_jobs_endpoints(desktop):
    app = desktop["app"]
    client = Client(app, token=app.token)
    client.login()

    status, _, backup = client.request("POST", "/api/backup", body={})
    assert status == 200
    assert Path(backup["backup"]).exists()
    status, _, settings = client.request("GET", "/api/settings")
    assert any(b["name"] == Path(backup["backup"]).name for b in settings["backups"])

    status, _, dry = client.request("POST", "/api/retention", body={"project_id": "alpha", "dry_run": True})
    assert status == 200
    assert dry["dry_run"] is True and dry["archived"] == []

    status, _, diagnostics = client.request("GET", "/api/diagnostics")
    assert status == 200
    assert isinstance(diagnostics["checks"], list)
    assert diagnostics["desktop"]["running"] is True

    status, _, jobs = client.request("GET", "/api/jobs")
    assert status == 200 and isinstance(jobs["jobs"], list)
    status, _, err = client.request("POST", "/api/jobs/compact", body={})
    assert status == 400

    status, _, activity = client.request("GET", "/api/activity?limit=10")
    assert status == 200 and isinstance(activity["activity"], list)


def test_agents_endpoint_and_config_merge_with_backup(desktop):
    app = desktop["app"]
    client = Client(app, token=app.token)
    client.login()
    status, _, data = client.request("GET", "/api/agents")
    assert status == 200
    ids = {a["id"] for a in data["agents"]}
    assert {"claude_code", "codex", "cursor", "freebuff", "generic"} <= ids
    freebuff = next(a for a in data["agents"] if a["id"] == "freebuff")
    assert freebuff["auto_session_start"] is False
    assert freebuff["limitation"]

    project_dir = desktop["project_dir"]
    # Existing unrelated config must be preserved with a backup.
    existing_mcp = project_dir / ".agents" / "mcp.json"
    existing_mcp.parent.mkdir(parents=True)
    existing_mcp.write_text(
        json.dumps({"mcpServers": {"other": {"command": "other-server"}}, "custom": {"keep": True}}, indent=2),
        encoding="utf-8",
    )
    status, _, result = client.request(
        "POST", "/api/agents/connect",
        body={"agent": "freebuff", "project_dir": str(project_dir), "project_id": "alpha"},
    )
    assert status == 200
    assert result["agent"] == "freebuff"
    assert result["hooks"] is False
    merged = json.loads(existing_mcp.read_text(encoding="utf-8"))
    assert merged["mcpServers"]["other"]["command"] == "other-server"
    assert merged["custom"] == {"keep": True}
    assert merged["mcpServers"]["fracktal"]["args"] == ["-m", "mcp_server.server"]
    assert merged["mcpServers"]["fracktal"]["env"]["FRACKTAL_DB"] == str(desktop["db"])
    assert result["backups"], "a backup must be created before modifying an existing config"
    assert Path(result["backups"][0]).exists()
    assert (project_dir / "AGENTS.md").exists()
    assert "session_start" in (project_dir / "AGENTS.md").read_text(encoding="utf-8")

    # Claude Code gets lifecycle hooks that call fracktal.hooks.
    status, _, claude = client.request(
        "POST", "/api/agents/connect",
        body={"agent": "claude_code", "project_dir": str(project_dir), "project_id": "alpha"},
    )
    assert status == 200 and claude["hooks"] is True and claude["auto_session_start"] is True
    settings = json.loads((project_dir / ".claude" / "settings.json").read_text(encoding="utf-8"))
    commands = json.dumps(settings["hooks"])
    assert "fracktal.hooks session-start" in commands
    assert "fracktal.hooks session-end" in commands
    assert (project_dir / ".mcp.json").exists()

    # Connected agents now appear.
    status, _, data = client.request("GET", "/api/agents")
    connected = {(c["agent"], c["project_dir"]) for c in data["connected"]}
    assert ("claude_code", str(project_dir)) in connected

    # Unknown agent or missing directory is rejected.
    status, _, err = client.request("POST", "/api/agents/connect", body={"agent": "nope", "project_dir": str(project_dir)})
    assert status == 400
    status, _, err = client.request("POST", "/api/agents/connect", body={"agent": "cursor", "project_dir": str(project_dir / "missing")})
    assert status == 400


def test_agent_connection_test_endpoint_runs_real_mcp_handshake(desktop):
    app = desktop["app"]
    client = Client(app, token=app.token)
    client.login()
    status, _, result = client.request("POST", "/api/agents/test", body={"db_path": str(desktop["db"])})
    assert status == 200
    assert result["connected"] is True, result
    assert result["tool_count"] >= 10
    assert "session_start" in result["tools"]
    assert "session_end" in result["tools"]
    assert result["db_path"] == str(desktop["db"])


def test_assets_are_offline_and_have_no_external_links(desktop):
    app = desktop["app"]
    client = Client(app, token=app.token)
    client.login()
    for name in ("app.js", "style.css"):
        status, headers, body = client.request("GET", f"/assets/{name}")
        assert status == 200, name
        text = body.decode("utf-8")
        assert "http://" not in text and "https://" not in text, name
        assert "//cdn" not in text
    # Path traversal is rejected.
    status, _, _ = client.request("GET", "/assets/../store.py")
    assert status in (401, 404)
    status, _, _ = client.request("GET", "/assets/app.js", use_cookie=False)
    assert status == 401


def test_run_desktop_refuses_public_bind(desktop, capsys):
    code = run_desktop(db_path=str(desktop["db"]), host="0.0.0.0", port=0, open_browser=False, allow_public=False)
    assert code == 2
    captured = capsys.readouterr()
    assert "loopback" in captured.err.lower()


def test_desktop_rejects_unknown_asset_and_routes(desktop):
    app = desktop["app"]
    client = Client(app, token=app.token)
    client.login()
    status, _, _ = client.request("GET", "/assets/nope.js")
    assert status == 404
    status, _, data = client.request("GET", "/api/unknown")
    assert status == 404
    status, _, _ = client.request("GET", "/nope")
    assert status == 404
