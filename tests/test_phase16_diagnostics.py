"""Tests for the Phase 16 Diagnostics and Performance Center."""

from __future__ import annotations

import http.client
import json
import time
import urllib.parse
from pathlib import Path

import pytest

from fracktal import diagnostics
from fracktal.desktop import create_desktop_server
from fracktal.store import FracktalStore


class Client:
    def __init__(self, app, token=None):
        self.app = app
        self.token = token
        self.cookie = None

    def request(self, method, path, body=None, use_cookie=True, use_csrf=True):
        conn = http.client.HTTPConnection("127.0.0.1", self.app.port, timeout=30)
        hdrs = {"Accept": "application/json"}
        if self.token and use_csrf and method != "GET":
            hdrs["X-Fracktal-Token"] = self.token
        if use_cookie and self.cookie:
            hdrs["Cookie"] = self.cookie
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
        content_type = headers.get("Content-Type") or ""
        if raw and ("application/json" in content_type or content_type.startswith("text/")):
            try:
                parsed = json.loads(raw.decode("utf-8"))
            except ValueError:
                parsed = raw.decode("utf-8", errors="replace")
        return res.status, headers, parsed if parsed is not None else raw

    def login(self):
        status, headers, _ = self.request("GET", f"/?token={self.app.token}", use_cookie=False)
        assert status == 302
        self.cookie = headers.get("Set-Cookie", "").split(";", 1)[0]
        assert self.cookie.startswith("fracktal_desktop=")


@pytest.fixture()
def desktop(tmp_path, monkeypatch):
    home = tmp_path / "home"
    home.mkdir()
    monkeypatch.setenv("FRACKTAL_HOME", str(home))
    monkeypatch.delenv("FRACKTAL_DB", raising=False)
    db_path = tmp_path / "diag.sqlite"
    store = FracktalStore(db_path=db_path, enable_embeddings=False)
    store.store_memory("Use SQLite WAL as the only storage backend", project_id="alpha", summary="Storage baseline", tags=["storage"])
    store.store_memory("Beta project note about retrieval", project_id="beta", summary="Beta note")
    app = create_desktop_server(db_path=db_path, port=0)
    app.start_background()
    try:
        yield {"app": app, "store": store, "db": db_path, "home": home}
    finally:
        app.shutdown()


def _wait_run(client, run_id, timeout=30.0):
    deadline = time.time() + timeout
    run = None
    while time.time() < deadline:
        status, _, run = client.request("GET", f"/api/diagnostics/run/{run_id}")
        assert status == 200
        if run.get("status") not in {"queued", "running"}:
            return run
        time.sleep(0.1)
    raise AssertionError(f"Benchmark run did not finish in {timeout}s: {run}")


def test_hardware_info_and_explanation_are_real_values():
    info = diagnostics.hardware_info()
    assert info["os"]
    assert info["python_version"].startswith("3")
    assert info["cpu_count"] is None or info["cpu_count"] >= 1
    assert isinstance(info["measured_at"], float)
    empty = diagnostics.explain_results({})
    assert empty and "No benchmark" in empty[0]
    lines = diagnostics.explain_results(
        {
            "records": 10,
            "label": "Quick Test",
            "search": {"median_ms": 1.2, "p95_ms": 1.5},
            "context_standard": {"median_ms": 2.0},
            "context_fractal": {"median_ms": 3.0},
            "session_restore": {"median_ms": 1.0},
            "writes": {"median_ms": 0.5},
            "storage": {"db_bytes": 1234},
            "resources": {"peak_rss_mb": 50.0},
            "memory_health": {"latency_ms": 4.0},
        }
    )
    joined = " ".join(lines)
    assert "10 synthetic records" in joined
    assert "1.2 ms" in joined
    assert "Provider token usage is not measured" in joined


def test_diagnostics_overview_api_preserves_installation_checks(desktop):
    app = desktop["app"]
    client = Client(app)
    # Auth required.
    status, _, _ = client.request("GET", "/api/diagnostics")
    assert status == 401
    client = Client(app, token=app.token)
    client.login()
    status, _, data = client.request("GET", "/api/diagnostics")
    assert status == 200
    # Legacy fields used by Settings view and existing tests.
    assert isinstance(data["checks"], list) and data["checks"]
    assert data["desktop"]["running"] is True
    # New diagnostics center payload.
    assert data["hardware"]["os"]
    assert data["database"]["integrity_ok"] is True
    assert data["database"]["quick_check"] == "ok"
    assert data["database"]["row_counts"]["events"] >= 2
    assert data["database"]["total_bytes"] > 0
    assert [p["preset"] for p in data["presets"]] == ["quick", "standard", "advanced"]
    quick = data["presets"][0]
    advanced = data["presets"][2]
    assert quick["requires_confirmation"] is False
    assert advanced["requires_confirmation"] is True
    assert quick["records"] == 60
    assert data["limits"]["max_records"] == diagnostics.MAX_RECORDS
    assert data["limits"]["isolated_database_dir"]
    assert isinstance(data["operations"]["jobs"], list)
    assert isinstance(data["agents"]["agents"], list)
    assert data["cache"]["available"] in (True, False)
    assert isinstance(data["history"], list)
    assert data["desktop"]["port"] == app.port


def test_quick_benchmark_measures_real_values_and_persists_history(desktop):
    app = desktop["app"]
    client = Client(app, token=app.token)
    client.login()
    db = desktop["db"]
    before_events = desktop["store"].get_stats()["total_memories"]
    status, _, started = client.request("POST", "/api/diagnostics/run", body={"preset": "quick"})
    assert status == 200, started
    assert started["preset"] == "quick"
    assert started["estimates"]["records"] == 60
    assert started["estimates"]["estimated_db_bytes"] > 0
    run = _wait_run(client, started["id"])
    assert run["status"] == "complete", run
    result = run["results"]
    assert result["records"] == 60
    assert result["duration_ms"] > 0
    assert result["search"]["samples"] == 24
    assert len(result["search"]["samples_ms"]) == 24
    assert result["search"]["median_ms"] is not None and result["search"]["median_ms"] >= 0
    assert result["search"]["p95_ms"] >= result["search"]["median_ms"]
    assert result["context_standard"]["median_ms"] >= 0
    assert result["context_fractal"]["median_ms"] >= 0
    assert result["session_restore"]["median_ms"] >= 0
    assert result["atlas"]["latency_ms"] >= 0
    assert result["memory_health"]["latency_ms"] >= 0
    assert result["storage"]["db_bytes"] > 0
    assert result["storage"]["bytes_per_record"] > 0
    assert result["resources"]["peak_rss_mb"] and result["resources"]["peak_rss_mb"] > 0
    assert result["resources"]["cpu_seconds"] > 0
    assert result["explanation"] and any("synthetic records" in line for line in result["explanation"])
    metric_keys = {m["key"] for m in result["metrics"]}
    assert {"write", "search", "context_standard", "context_fractal", "session_restore", "atlas", "memory_health"} <= metric_keys
    # The user's database content was not modified by the benchmark (only diagnostic_runs history is added).
    assert desktop["store"].get_stats()["total_memories"] == before_events
    time.sleep(0.3)
    status, _, hist = client.request("GET", "/api/diagnostics/history")
    assert status == 200
    entries = hist["history"]
    assert any(e["id"] == started["id"] for e in entries)
    saved = next(e for e in entries if e["id"] == started["id"])
    assert saved["records"] == 60
    assert saved["search_median_ms"] == result["search"]["median_ms"]
    # Isolated benchmark databases are removed after the run.
    leftovers = list((desktop["home"] / "diagnostics").glob("bench-*")) if (desktop["home"] / "diagnostics").exists() else []
    assert leftovers == []
    # Overview now reports the persisted run.
    status, _, overview = client.request("GET", "/api/diagnostics")
    assert status == 200 and any(h["id"] == started["id"] for h in overview["history"])
    # Unknown run id.
    status, _, _ = client.request("GET", "/api/diagnostics/run/does-not-exist")
    assert status == 404


def test_advanced_requires_confirmation_and_invalid_inputs_are_rejected(desktop):
    app = desktop["app"]
    client = Client(app, token=app.token)
    client.login()
    status, _, data = client.request("POST", "/api/diagnostics/run", body={"preset": "advanced"})
    assert status == 400
    assert "confirm" in data["error"].lower()
    status, _, data = client.request("POST", "/api/diagnostics/run", body={"preset": "extreme"})
    assert status == 400
    assert "preset" in data["error"].lower()
    # CSRF header is required for POST.
    status, _, _ = client.request("POST", "/api/diagnostics/run", body={"preset": "quick"}, use_csrf=False)
    assert status == 403
    # Cancel unknown run.
    status, _, _ = client.request("POST", "/api/diagnostics/run/unknown-id/cancel", body={})
    assert status == 404
    # A second concurrent run is rejected while one is running.
    status, _, first = client.request("POST", "/api/diagnostics/run", body={"preset": "standard"})
    assert status == 200
    status, _, second = client.request("POST", "/api/diagnostics/run", body={"preset": "quick"})
    assert status == 400 and "already running" in second["error"].lower()
    status, _, cancelled = client.request("POST", f"/api/diagnostics/run/{first['id']}/cancel", body={})
    assert status == 200
    run = _wait_run(client, first["id"])
    assert run["status"] in {"cancelled", "complete"}
    if run["status"] == "cancelled":
        assert run["results"] is None


def test_cancel_quick_run_leaves_no_temp_database(desktop):
    app = desktop["app"]
    client = Client(app, token=app.token)
    client.login()
    status, _, started = client.request("POST", "/api/diagnostics/run", body={"preset": "quick"})
    assert status == 200
    status, _, cancel = client.request("POST", f"/api/diagnostics/run/{started['id']}/cancel", body={})
    assert status == 200
    run = _wait_run(client, started["id"])
    assert run["status"] in {"cancelled", "complete"}
    leftovers = list((desktop["home"] / "diagnostics").glob("bench-*")) if (desktop["home"] / "diagnostics").exists() else []
    assert leftovers == []


def test_diagnostic_report_download_has_no_memory_content(desktop):
    app = desktop["app"]
    client = Client(app, token=app.token)
    client.login()
    status, headers, report = client.request("GET", "/api/diagnostics/report")
    assert status == 200
    assert "attachment" in (headers.get("Content-Disposition") or "")
    assert report["format"] == "fracktal-diagnostic-report"
    assert report["version"] == 1
    assert report["database"]["integrity_ok"] is True
    assert report["hardware"]["os"]
    assert isinstance(report["benchmark_runs"], list)
    assert isinstance(report["explanation"], list)
    # No stored memory text leaks into the report.
    raw = json.dumps(report)
    assert "Use SQLite WAL as the only storage backend" not in raw
    assert "Beta project note about retrieval" not in raw
    # Auth required for report.
    anon = Client(app)
    status, _, _ = anon.request("GET", "/api/diagnostics/report")
    assert status == 401


def test_diagnostics_assets_are_served_and_registered(desktop):
    app = desktop["app"]
    client = Client(app, token=app.token)
    client.login()
    status, _, html = client.request("GET", "/")
    assert status == 200
    assert "/assets/views-diag.js" in html
    assert "/assets/diag.css" in html
    assert 'data-view="diag"' in html
    status, headers, js = client.request("GET", "/assets/views-diag.js")
    assert status == 200
    assert "application/javascript" in headers.get("Content-Type", "")
    js_text = js.decode("utf-8") if isinstance(js, bytes) else js
    assert 'registerView("diag"' in js_text
    assert "/api/diagnostics/run" in js_text
    status, headers, css = client.request("GET", "/assets/diag.css")
    assert status == 200
    assert "text/css" in headers.get("Content-Type", "")
    css_text = css.decode("utf-8") if isinstance(css, bytes) else css
    assert ".diag-bar-row" in css_text


def test_database_health_reports_counts_and_fts(desktop):
    info = diagnostics.database_health(desktop["store"])
    assert info["exists"] is True
    assert info["integrity_ok"] is True
    assert info["fts_available"] is True
    assert info["row_counts"]["events"] >= 2
    assert info["row_counts"]["decisions"] == 0
    assert info["schema_version"] is not None
    assert info["settings"]["journal_mode"] == "wal"
    assert info["db_bytes"] > 0


def test_cache_stats_handles_missing_method():
    class Bare:
        pass

    data = diagnostics.cache_stats(Bare())
    assert data["available"] is False
    assert "reason" in data
