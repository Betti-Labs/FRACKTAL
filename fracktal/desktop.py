"""Fracktal Desktop: a lightweight local management web app.

Architecture: Python standard library only (``ThreadingHTTPServer``) plus
offline HTML/CSS/JS assets in ``fracktal/desktop_assets``. The server binds to
loopback (127.0.0.1 by default), prints a URL with a random per-run token, and
protects every API route with:

* a random bearer token (URL query -> HttpOnly SameSite=Strict cookie),
* a matching ``X-Fracktal-Token`` header on state-changing requests (CSRF),
* loopback-only Host and same-origin checks.

No telemetry, no CDN, no external network calls. All stored memory content is
escaped by the UI and treated as data.
"""

from __future__ import annotations

import json
import os
import secrets
import threading
import time
import urllib.parse
import webbrowser
from collections import Counter, defaultdict
from http import cookies
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from . import __publisher__, __tagline__, __version__
from .codec import estimate_tokens
from .config import (
    backup_dir,
    config_path,
    load_config,
    prune_backups,
    resolve_db_path,
    update_config,
    validate_config,
)
from .onboarding import AGENTS, configure_agent, detect_environment, run_diagnostics, test_agent_connection
from .store import FracktalStore, StoreError
from . import intelligence
from . import transfer as transfer_mod

ASSET_DIR = Path(__file__).resolve().parent / "desktop_assets"
COOKIE_NAME = "fracktal_desktop"
MAX_BODY_BYTES = 8 * 1024 * 1024
LOOPBACK_HOSTS = {"127.0.0.1", "localhost", "::1"}
STATIC_FILES = {
    "app.js": "application/javascript; charset=utf-8",
    "core.js": "application/javascript; charset=utf-8",
    "views-ops.js": "application/javascript; charset=utf-8",
    "views-intel.js": "application/javascript; charset=utf-8",
    "views-diag.js": "application/javascript; charset=utf-8",
    "views-convergence.js": "application/javascript; charset=utf-8",
    "views-integrations.js": "application/javascript; charset=utf-8",
    "diag.css": "text/css; charset=utf-8",
    "style.css": "text/css; charset=utf-8",
    "logo.svg": "image/svg+xml",
    "favicon.svg": "image/svg+xml",
    "favicon.ico": "image/x-icon",
}

PRODUCT_INFO = {
    "name": "Fracktal",
    "publisher": __publisher__,
    "tagline": __tagline__,
    "category": "Local-first persistent memory infrastructure for AI agents.",
    "foundation": "Recursive fractal information representation and efficient context retrieval.",
}


def _percentile(values: List[float], p: float) -> float:
    if not values:
        return 0.0
    ordered = sorted(values)
    index = max(0, min(len(ordered) - 1, int(round((p / 100.0) * (len(ordered) - 1)))))
    return ordered[index]


def _is_loopback_bind(host: str) -> bool:
    return host in LOOPBACK_HOSTS


class DesktopApp:
    """Application state shared by HTTP handler threads."""

    def __init__(
        self,
        db_path: Optional[os.PathLike | str] = None,
        host: str = "127.0.0.1",
        port: Optional[int] = None,
        project_id: Optional[str] = None,
    ) -> None:
        if host == "localhost":
            host = "127.0.0.1"
        self.host = host
        self.explicit_db_path = str(db_path) if db_path else None
        self.default_project_id = project_id
        self.token = secrets.token_urlsafe(24)
        self._project_id = project_id
        self.httpd: Optional[ThreadingHTTPServer] = None
        self.thread: Optional[threading.Thread] = None
        app = self

        class _Handler(DesktopHandler):
            pass

        _Handler.app = app  # type: ignore[attr-defined]
        cfg = load_config()
        listen_port = int(port if port is not None else (cfg.get("desktop") or {}).get("port", 8787))
        try:
            self.httpd = ThreadingHTTPServer((host, listen_port), _Handler)
        except OSError as exc:
            raise StoreError(f"Cannot bind Fracktal Desktop on {host}:{listen_port}: {exc}") from exc
        self.httpd.daemon_threads = True
        self.port = int(self.httpd.server_address[1])

    # -- lifecycle -----------------------------------------------------
    @property
    def url(self) -> str:
        host = f"[{self.host}]" if ":" in self.host else self.host
        return f"http://{host}:{self.port}/?token={self.token}"

    @property
    def base_url(self) -> str:
        host = f"[{self.host}]" if ":" in self.host else self.host
        return f"http://{host}:{self.port}"

    def serve_forever(self) -> None:
        assert self.httpd is not None
        self.httpd.serve_forever(poll_interval=0.2)

    def start_background(self) -> "DesktopApp":
        self.thread = threading.Thread(target=self.serve_forever, name="fracktal-desktop", daemon=True)
        self.thread.start()
        return self

    def shutdown(self) -> None:
        if self.httpd is not None:
            self.httpd.shutdown()
            self.httpd.server_close()
        if self.thread is not None:
            self.thread.join(timeout=3)

    # -- data access ---------------------------------------------------
    def config(self) -> Dict[str, Any]:
        return load_config()

    def db_path(self) -> Path:
        return resolve_db_path(self.config(), explicit=self.explicit_db_path)

    def store(self) -> FracktalStore:
        return FracktalStore(db_path=self.db_path(), enable_embeddings=False)

    def allowed_hosts(self) -> set:
        host = f"[{self.host}]" if ":" in self.host else self.host
        return {f"{host}:{self.port}", f"127.0.0.1:{self.port}", f"localhost:{self.port}", f"[::1]:{self.port}"}

    # -- API: overview -------------------------------------------------
    def overview(self) -> Dict[str, Any]:
        store = self.store()
        cfg = self.config()
        stats = store.get_stats()
        try:
            health = store.memory_health()
        except Exception:
            health = {"health_score": None, "duplicates": {}, "stale_candidates": 0, "contradiction_candidates": 0}
        jobs = store.list_jobs(limit=8)
        activity = store.list_audit_log(limit=12)
        projects = []
        for project, count in sorted((stats.get("projects") or {}).items(), key=lambda kv: -kv[1]):
            info = self._project_summary(store, project, count)
            projects.append(info)
        return {
            "version": __version__,
            "db_path": str(self.db_path()),
            "db_bytes": stats["db_bytes"],
            "total_memories": stats["total_memories"],
            "raw_bytes": stats["raw_bytes"],
            "stored_bytes": stats["stored_bytes"],
            "compression_ratio": round(stats["compression_ratio"], 3),
            "fractal_events": stats.get("fractal_events", 0),
            "archive_bytes": stats.get("archive_bytes", 0),
            "projects": projects,
            "connected_agents": self._connected_agents(cfg),
            "health": health,
            "context_stats": self._context_summary(store),
            "jobs": jobs,
            "recent_activity": activity,
            "default_project_id": self.default_project_id,
        }

    def _project_summary(self, store: FracktalStore, project: str, count: int) -> Dict[str, Any]:
        decisions = store.list_decisions(project, include_superseded=False, limit=100)
        checkpoints = store.list_checkpoints(project, limit=1)
        latest = checkpoints[0] if checkpoints else None
        with store._read() as conn:
            active = conn.execute(
                "SELECT COUNT(*) FROM events WHERE project_id = ? AND status = 'active'", (project,)
            ).fetchone()[0]
            archived = conn.execute(
                "SELECT COUNT(*) FROM events WHERE project_id = ? AND status = 'archived'", (project,)
            ).fetchone()[0]
            last_row = conn.execute(
                "SELECT MAX(created_at) FROM events WHERE project_id = ?", (project,)
            ).fetchone()
            raw = conn.execute(
                "SELECT COALESCE(SUM(raw_bytes), 0) FROM events WHERE project_id = ?", (project,)
            ).fetchone()[0]
            stored = conn.execute(
                "SELECT COALESCE(SUM(stored_bytes), 0) FROM events WHERE project_id = ?", (project,)
            ).fetchone()[0]
            archive_row = conn.execute(
                "SELECT COALESCE(archive_bytes, 0) FROM fractal_archives WHERE project_id = ?", (project,)
            ).fetchone()
            agents = conn.execute(
                "SELECT DISTINCT agent_id FROM events WHERE project_id = ? AND agent_id IS NOT NULL", (project,)
            ).fetchall()
        archived_bytes = int(archive_row[0]) if archive_row else 0
        physical = int(stored) + archived_bytes
        return {
            "project_id": project,
            "records": count,
            "active": active,
            "archived": archived,
            "raw_bytes": int(raw),
            "stored_bytes": physical,
            "compression_ratio": round(int(raw) / physical, 3) if physical else 1.0,
            "decisions": len(decisions),
            "checkpoints": len(store.list_checkpoints(project, limit=1000)),
            "latest_checkpoint": {"id": latest["id"], "summary": latest["summary"], "created_at": latest["created_at"]} if latest else None,
            "last_activity": last_row[0] if last_row else None,
            "agents": [row[0] for row in agents if row[0]],
        }

    def _connected_agents(self, cfg: Dict[str, Any]) -> List[Dict[str, Any]]:
        found: List[Dict[str, Any]] = []
        projects = cfg.get("projects") or {}
        candidates: List[Tuple[str, str]] = []
        for path, project in projects.items():
            candidates.append((str(path), str(project)))
        # Also scan current directory if present.
        cwd = str(Path.cwd())
        if cwd not in projects:
            candidates.append((cwd, None))
        seen = set()
        for directory, project in candidates:
            root = Path(directory).expanduser()
            if not root.exists():
                continue
            for agent, spec in AGENTS.items():
                if agent == "generic" or not spec.get("mcp_path"):
                    continue
                mcp_file = root / spec["mcp_path"]
                if not mcp_file.exists():
                    continue
                try:
                    text = mcp_file.read_text(encoding="utf-8", errors="replace")
                except OSError:
                    continue
                if agent == "codex":
                    configured = "[mcp_servers.fracktal]" in text
                else:
                    try:
                        data = json.loads(text)
                        configured = "fracktal" in (data.get("mcpServers") or {})
                    except ValueError:
                        configured = False
                if not configured:
                    continue
                key = (agent, str(root))
                if key in seen:
                    continue
                seen.add(key)
                hooks_ok = False
                if spec.get("hooks_path"):
                    hook_file = root / spec["hooks_path"]
                    if hook_file.exists():
                        try:
                            hooks_ok = "fracktal.hooks" in hook_file.read_text(encoding="utf-8", errors="replace")
                        except OSError:
                            hooks_ok = False
                found.append(
                    {
                        "agent": agent,
                        "label": spec["label"],
                        "project_dir": str(root),
                        "project_id": project,
                        "config_file": str(mcp_file),
                        "hooks_configured": hooks_ok,
                        "auto_session_start": bool(spec["auto_session_start"] and hooks_ok),
                        "auto_session_end": bool(spec["auto_session_end"] and hooks_ok),
                        "limitation": spec.get("limitation", ""),
                    }
                )
        return found

    def _context_summary(self, store: FracktalStore) -> Dict[str, Any]:
        with store._read() as conn:
            rows = conn.execute(
                "SELECT builder, tokens, latency_ms, created_at, project_id, agent_id FROM context_stats"
            ).fetchall()
        latencies = [float(r["latency_ms"]) for r in rows]
        tokens = [int(r["tokens"]) for r in rows]
        by_builder: Dict[str, int] = Counter(r["builder"] for r in rows)
        return {
            "total_builds": len(rows),
            "total_tokens": sum(tokens),
            "avg_tokens": round(sum(tokens) / len(tokens), 1) if tokens else 0.0,
            "median_latency_ms": round(_percentile(latencies, 50), 2),
            "p95_latency_ms": round(_percentile(latencies, 95), 2),
            "by_builder": dict(by_builder),
        }

    # -- API: projects -------------------------------------------------
    def projects(self) -> List[Dict[str, Any]]:
        store = self.store()
        cfg = self.config()
        stats = store.get_stats()
        mapping = cfg.get("projects") or {}
        known = set(stats.get("projects") or {}) | set(mapping.values())
        result = []
        for project in sorted(known):
            count = int((stats.get("projects") or {}).get(project, 0))
            summary = self._project_summary(store, project, count)
            summary["directories"] = [p for p, pid in mapping.items() if pid == project]
            result.append(summary)
        return result

    def project_detail(self, project_id: str) -> Dict[str, Any]:
        store = self.store()
        stats = store.get_stats()
        detail = self._project_summary(store, project_id, int((stats.get("projects") or {}).get(project_id, 0)))
        decisions = store.list_decisions(project_id, include_superseded=True, limit=100)
        checkpoints = store.list_checkpoints(project_id, limit=50)
        detail.update(
            {
                "decision_count": len(decisions),
                "checkpoint_count": detail.get("checkpoints", 0),
                "decisions": decisions,
                "checkpoints": checkpoints,
                "health": store.memory_health(project_id=project_id),
                "failed_approaches": store.search_events(project_id=project_id, memory_types=["failed_approach"], limit=30),
                "open_tasks": store.search_events(project_id=project_id, memory_types=["plan", "question"], limit=30),
                "constraints": store.search_events(project_id=project_id, memory_types=["constraint"], limit=30),
                "recent_evidence": store.search_events(project_id=project_id, limit=20),
            }
        )
        return detail

    # -- API: analytics ------------------------------------------------
    def analytics(self) -> Dict[str, Any]:
        store = self.store()
        stats = store.get_stats()
        cfg = self.config()
        context = self._context_summary(store)
        with store._read() as conn:
            rows = conn.execute(
                "SELECT id, status, created_at, raw_bytes, stored_bytes, memory_type FROM events"
            ).fetchall()
            audits = conn.execute(
                "SELECT action, detail, created_at, project_id FROM audit_log ORDER BY created_at DESC LIMIT 2000"
            ).fetchall()
            jobs = conn.execute(
                "SELECT status, COUNT(*) AS c FROM maintenance_jobs GROUP BY status"
            ).fetchall()
        total_full_tokens = 0
        for row in rows:
            try:
                record = store.retrieve_memory(row["id"])
                if record:
                    total_full_tokens += estimate_tokens(record["content"])
            except Exception:
                continue
        daily: Dict[str, Dict[str, int]] = defaultdict(lambda: {"records": 0, "raw_bytes": 0, "count": 0})
        for row in rows:
            day = time.strftime("%Y-%m-%d", time.gmtime(row["created_at"]))
            daily[day]["records"] += 1
            daily[day]["raw_bytes"] += int(row["raw_bytes"] or 0)
            daily[day]["count"] += 1
        growth = [
            {"date": day, **values}
            for day, values in sorted(daily.items())
        ]
        session_starts = [a for a in audits if a["action"] == "session_start"]
        session_ends = [a for a in audits if a["action"] in {"session_end", "session_end_hook"}]
        auto_ends = [a for a in audits if a["action"] == "session_end_hook"]
        raw = int(stats.get("raw_bytes") or 0)
        stored = int(stats.get("stored_bytes") or 0)
        return {
            "context": {
                **context,
                "method": "token values from Fracktal's estimate function; recorded per context build",
            },
            "history_comparison": {
                "full_history_records": len(rows),
                "full_history_token_estimate": total_full_tokens,
                "selected_context_tokens_measured": context["total_tokens"],
                "context_builds": context["total_builds"],
                "selected_tokens_per_build": context["avg_tokens"],
                "note": (
                    "Token estimates from stored content, not a model tokenizer unless tiktoken is installed. "
                    "This is context-size reduction, NOT measured end-to-end agent token savings."
                ),
                "actual_agent_token_usage": {"measured": False, "reason": "No agent provider usage is collected by Fracktal Desktop."},
            },
            "storage": {
                "raw_bytes": raw,
                "stored_bytes": stored,
                "saved_bytes": max(0, raw - stored),
                "compression_ratio": round(raw / stored, 3) if stored else 1.0,
                "db_bytes": stats.get("db_bytes", 0),
                "archive_bytes": stats.get("archive_bytes", 0),
                "fractal_events": stats.get("fractal_events", 0),
                "growth": growth,
            },
            "memory_reuse": {
                "context_builds": context["total_builds"],
                "total_context_tokens": context["total_tokens"],
                "unique_projects_using_context": len(
                    {a["project_id"] for a in audits if a["action"] == "session_start" and a["project_id"]}
                ),
                "note": "Counts are from recorded context builds and session_start calls.",
            },
            "session_recovery": {
                "session_start_calls": len(session_starts),
                "session_end_calls": len(session_ends),
                "auto_saved_hooks": len(auto_ends),
                "checkpoints_available": stats.get("checkpoints", 0),
                "projects_configured": len(cfg.get("projects") or {}),
            },
            "jobs": {row["status"]: row["c"] for row in jobs},
            "generated_at": time.time(),
        }

    # -- API: memories ------------------------------------------------
    def memories(self, params: Dict[str, List[str]]) -> Dict[str, Any]:
        def one(key: str, default: Optional[str] = None) -> Optional[str]:
            values = params.get(key)
            return values[0] if values else default

        query = one("query", "") or ""
        project_id = one("project_id") or None
        agent_id = one("agent_id") or None
        memory_type = one("memory_type") or None
        event_type = one("event_type") or None
        status = one("status") or None
        date_from = one("date_from")
        date_to = one("date_to")
        try:
            limit = max(1, min(500, int(one("limit", "50") or 50)))
            offset = max(0, int(one("offset", "0") or 0))
        except ValueError:
            limit, offset = 50, 0

        def parse_date(value: Optional[str]) -> Optional[float]:
            if not value:
                return None
            try:
                return float(value)
            except ValueError:
                pass
            try:
                return time.mktime(time.strptime(value[:10], "%Y-%m-%d"))
            except ValueError:
                return None

        items = self.store().search_events(
            query=query,
            project_id=project_id,
            agent_id=agent_id,
            memory_types=[memory_type] if memory_type else None,
            event_types=[event_type] if event_type else None,
            date_from=parse_date(date_from),
            date_to=parse_date(date_to),
            status=status,
            limit=limit,
            offset=offset,
        )
        return {"items": items, "count": len(items), "limit": limit, "offset": offset}

    def memory_detail(self, memory_id: str) -> Optional[Dict[str, Any]]:
        store = self.store()
        record = store.retrieve_memory(memory_id)
        if record is None:
            return None
        record["audit"] = [
            entry for entry in store.list_audit_log(limit=500) if entry.get("target_id") == memory_id
        ][:20]
        return record

    def memory_edit(self, memory_id: str, body: Dict[str, Any]) -> Dict[str, Any]:
        store = self.store()
        record = store.retrieve_memory(memory_id)
        if record is None:
            raise StoreError("Memory not found")
        project = record["metadata"].get("project_id")
        allowed, reason = self._check_write(project)
        if not allowed:
            raise PermissionError(reason)
        content = body.get("content")
        if content is not None and not isinstance(content, str):
            raise ValueError("content must be a string")
        if isinstance(content, str) and len(content.encode("utf-8")) > 5 * 1024 * 1024:
            raise ValueError("content is too large (5 MB maximum)")
        tags = body.get("tags")
        if tags is not None:
            if not isinstance(tags, list) or not all(isinstance(t, str) for t in tags):
                raise ValueError("tags must be a list of strings")
        summary = body.get("summary")
        if summary is not None and not isinstance(summary, str):
            raise ValueError("summary must be a string")
        importance = body.get("importance")
        if importance is not None:
            try:
                importance = float(importance)
            except (TypeError, ValueError) as exc:
                raise ValueError("importance must be a number between 0 and 1") from exc
            if not 0 <= importance <= 1:
                raise ValueError("importance must be between 0 and 1")
        memory_type = body.get("memory_type")
        return store.update_memory(
            memory_id,
            content=content,
            summary=summary,
            tags=tags,
            memory_type=memory_type or None,
            importance=importance,
            agent_id=str(body.get("agent_id") or "desktop"),
        )

    def memory_archive(self, memory_id: str, archived: bool) -> Dict[str, Any]:
        store = self.store()
        record = store.retrieve_memory(memory_id)
        if record is None:
            raise StoreError("Memory not found")
        allowed, reason = self._check_write(record["metadata"].get("project_id"))
        if not allowed:
            raise PermissionError(reason)
        return store.archive_memory(memory_id, archived=archived, agent_id="desktop")

    def memory_delete(self, memory_id: str) -> Dict[str, Any]:
        store = self.store()
        record = store.retrieve_memory(memory_id)
        if record is None:
            raise StoreError("Memory not found")
        allowed, reason = self._check_write(record["metadata"].get("project_id"), delete=True)
        if not allowed:
            raise PermissionError(reason)
        return store.delete_memory(memory_id, agent_id="desktop", confirm=True)

    def _check_write(self, project_id: Optional[str], delete: bool = False) -> Tuple[bool, str]:
        from .config import check_permission

        cfg = self.config()
        ok, reason = check_permission(cfg, project_id, "delete" if delete else "write")
        if delete and ok and not (cfg.get("agent_permissions") or {}).get("allow_delete", False):
            return False, "Deletion is disabled in Settings -> Agent permissions (allow_delete=false)."
        return ok, reason

    # -- API: agents ---------------------------------------------------
    def agents(self) -> Dict[str, Any]:
        cfg = self.config()
        env = detect_environment()
        projects = cfg.get("projects") or {}
        agents = []
        for key, spec in AGENTS.items():
            item = {"id": key, **spec}
            detected_projects = []
            for path, project in projects.items():
                root = Path(path)
                mcp_rel = spec.get("mcp_path")
                configured = bool(mcp_rel and (root / mcp_rel).exists())
                contains = False
                if configured and mcp_rel:
                    try:
                        text = (root / mcp_rel).read_text(encoding="utf-8", errors="replace")
                        contains = "fracktal" in text
                    except OSError:
                        pass
                if configured and contains:
                    detected_projects.append({"project_dir": path, "project_id": project})
            item["configured_projects"] = detected_projects
            agents.append(item)
        connected = self._connected_agents(cfg)
        center = intelligence.agent_center(self.store(), cfg, AGENTS, env, connected)
        reports = {report["id"]: report for report in center["reports"]}
        for item in agents:
            report = reports.get(item["id"], {})
            for key in (
                "detected", "status", "assigned_projects", "session_activity",
                "recent_memory_operations", "last_checkpoint", "context_requests",
                "agent_specific_memory", "shared_project_knowledge", "connection_errors",
                "last_connection_test",
            ):
                item[key] = report.get(key)
        return {
            "agents": agents,
            "detected": env.get("agents_detected", []),
            "projects": [{"project_dir": path, "project_id": pid} for path, pid in projects.items()],
            "connected": connected,
            "connection_tests": center.get("connection_tests", []),
            "last_connection_test": center.get("last_connection_test"),
            "troubleshooting": [
                "Restart your agent after changing MCP configuration.",
                "Verify the Python path in the config is the same environment that has fracktal installed.",
                "Run the connection test to perform a real MCP stdio handshake.",
                "Codex hooks need trust review in the Codex app before they run.",
                "Freebuff does not fire SessionStart/SessionEnd hooks; use the MCP tools and AGENTS.md rules.",
            ],
        }

    def _run_with_timeout(self, func, timeout: float = 40.0):
        result: Dict[str, Any] = {}

        def worker():
            try:
                result["value"] = func()
            except Exception as exc:  # pragma: no cover - defensive
                result["error"] = f"{type(exc).__name__}: {exc}"

        thread = threading.Thread(target=worker, daemon=True)
        thread.start()
        thread.join(timeout)
        if thread.is_alive():
            return {"connected": False, "error": f"Connection test timed out after {timeout:.0f}s"}
        if "error" in result:
            return {"connected": False, "error": result["error"]}
        return result.get("value", {"connected": False, "error": "No result"})

    # -- API: settings / maintenance ----------------------------------
    def settings(self) -> Dict[str, Any]:
        cfg = self.config()
        backups = self._list_backups()
        return {
            "config": cfg,
            "config_path": str(config_path()),
            "db_path": str(self.db_path()),
            "backup_dir": str(backup_dir(cfg)),
            "backups": backups,
            "problems": validate_config(cfg),
            "agents": [{"id": k, **v} for k, v in AGENTS.items()],
        }

    def _list_backups(self) -> List[Dict[str, Any]]:
        directory = backup_dir(self.config())
        if not directory.exists():
            return []
        items = []
        for path in sorted(directory.glob("*.sqlite"), key=lambda p: p.stat().st_mtime, reverse=True)[:50]:
            try:
                stat = path.stat()
                items.append({"name": path.name, "path": str(path), "bytes": stat.st_size, "modified": stat.st_mtime})
            except OSError:
                continue
        return items

    def save_settings(self, patch: Dict[str, Any]) -> Dict[str, Any]:
        if not isinstance(patch, dict):
            raise ValueError("Settings payload must be an object")
        allowed = {"storage", "compression", "retention", "context", "agent_permissions", "projects", "desktop"}
        filtered = {k: v for k, v in patch.items() if k in allowed}
        problems = validate_config({**self.config(), **{k: v if not isinstance(v, dict) else {**(self.config().get(k) or {}), **v} for k, v in filtered.items()}})
        if problems:
            raise ValueError("; ".join(problems))
        return update_config(filtered)

    def create_backup(self) -> Dict[str, Any]:
        cfg = self.config()
        directory = backup_dir(cfg)
        directory.mkdir(parents=True, exist_ok=True)
        stamp = time.strftime("%Y%m%d-%H%M%S", time.gmtime())
        target = directory / f"desktop-{stamp}.sqlite"
        counter = 1
        while target.exists():
            target = directory / f"desktop-{stamp}-{counter}.sqlite"
            counter += 1
        self.store().backup(target)
        keep = int((cfg.get("storage") or {}).get("backup_keep", 7))
        prune_backups(directory, keep=max(1, keep))
        return {"backup": str(target), "bytes": target.stat().st_size}

    def jobs(self) -> List[Dict[str, Any]]:
        return self.store().list_jobs(limit=50)

    def activity(self, limit: int = 50) -> List[Dict[str, Any]]:
        return self.store().list_audit_log(limit=min(200, max(1, limit)))

    # -- API: Phase 15 intelligence ------------------------------------
    def atlas(self, query: Dict[str, List[str]]) -> Dict[str, Any]:
        def one(key: str, default: Optional[str] = None) -> Optional[str]:
            values = query.get(key)
            return values[0] if values else default

        def to_int(key: str, default: int) -> int:
            try:
                return int(one(key, str(default)) or default)
            except ValueError:
                return default

        kinds = [k.strip() for k in (one("kinds", "") or "").split(",") if k.strip()] or None
        return intelligence.build_atlas(
            self.store(),
            project_id=one("project_id") or None,
            kinds=kinds,
            state=one("state") or None,
            memory_type=one("memory_type") or None,
            agent_id=one("agent_id") or None,
            session_id=one("session_id") or None,
            query=one("query") or None,
            max_nodes=to_int("max_nodes", 600),
            max_events=to_int("max_events", 400),
        )

    def timeline(self, project_id: str, limit: int = 200) -> Dict[str, Any]:
        if not project_id:
            raise ValueError("project_id is required")
        return intelligence.build_timeline(self.store(), project_id, limit=limit)

    def checkpoint_preview(self, checkpoint_id: str) -> Dict[str, Any]:
        return intelligence.preview_restore(self.store(), checkpoint_id)

    def checkpoint_compare(self, a_id: str, b_id: str) -> Dict[str, Any]:
        if not a_id or not b_id:
            raise ValueError("a and b checkpoint ids are required")
        return intelligence.compare_checkpoints(self.store(), a_id, b_id)

    def context_inspect(self, body: Dict[str, Any]) -> Dict[str, Any]:
        project_id = str(body.get("project_id") or "").strip()
        if not project_id:
            raise ValueError("project_id is required")
        try:
            budget = int(body.get("token_budget", 1500))
        except (TypeError, ValueError) as exc:
            raise ValueError("token_budget must be an integer") from exc
        return intelligence.inspect_context(
            self.store(),
            project_id,
            query=body.get("query"),
            token_budget=budget,
            mode=str(body.get("mode") or "expanded"),
            agent_id=body.get("agent_id") or None,
            include_private=bool(body.get("include_private", True)),
            include_conventional=bool(body.get("include_conventional", True)),
        )

    def fractal(self, query: Dict[str, List[str]]) -> Dict[str, Any]:
        def one(key: str, default: Optional[str] = None) -> Optional[str]:
            values = query.get(key)
            return values[0] if values else default

        def to_int(key: str, default: int) -> int:
            try:
                return int(one(key, str(default)) or default)
            except ValueError:
                return default

        return intelligence.fractal_overview(
            self.store(),
            project_id=one("project_id") or None,
            record_limit=max(1, min(500, to_int("record_limit", 120))),
            rule_limit=max(1, min(200, to_int("rule_limit", 40))),
            chunk_limit=max(1, min(200, to_int("chunk_limit", 24))),
            template_limit=max(1, min(200, to_int("template_limit", 24))),
        )

    def fractal_record(self, project_id: str, record_id: str) -> Dict[str, Any]:
        if not project_id or not record_id:
            raise ValueError("project_id and record_id are required")
        return intelligence.fractal_record_detail(self.store(), project_id, record_id)

    def briefing(self, project_id: str) -> Dict[str, Any]:
        if not project_id:
            raise ValueError("project_id is required")
        return intelligence.build_briefing(self.store(), project_id)

    def briefing_markdown(self, project_id: str) -> str:
        return intelligence.briefing_markdown(self.briefing(project_id))

    def convergence(self, project_id: str) -> Dict[str, Any]:
        """Development Convergence Center data for one project."""
        if not project_id:
            raise ValueError("project_id is required")
        from . import convergence as cg
        from . import aiwg as aiwg_mod

        store = self.store()
        summary = cg.project_convergence_summary(store, project_id)
        try:
            from . import identity as identity_mod

            cfg = self.config()
            project_dir = None
            for path, pid in (cfg.get("projects") or {}).items():
                if pid == project_id:
                    project_dir = path
                    break
            root = project_dir or os.getcwd()
            summary["aiwg"] = aiwg_mod.integration_status(store, project_id, root)
            summary["identity"] = identity_mod.resolve_project_identity(root, config=cfg)
            checkpoints = store.list_checkpoints(project_id, limit=1)
            latest = checkpoints[0] if checkpoints else None
            summary["active_task"] = {
                "summary": latest.get("summary"), "agent_id": latest.get("agent_id"),
                "next_action": (latest.get("state") or {}).get("next_action"),
                "created_at": latest.get("created_at"),
            } if latest else None
            timeline = []
            with store._read() as conn:
                for row in conn.execute(
                    "SELECT action, agent_id, detail, created_at FROM audit_log WHERE project_id = ? ORDER BY created_at DESC LIMIT 20",
                    (project_id,),
                ).fetchall():
                    timeline.append({"kind": row["action"], "source": "audit_log", "agent_id": row["agent_id"], "detail": str(row["detail"] or "")[:140], "created_at": row["created_at"]})
                for row in conn.execute(
                    "SELECT event_type, agent_id, summary, created_at FROM events WHERE project_id = ? ORDER BY created_at DESC LIMIT 20",
                    (project_id,),
                ).fetchall():
                    timeline.append({"kind": row["event_type"], "source": "events", "agent_id": row["agent_id"], "detail": (row["summary"] or "")[:140], "created_at": row["created_at"]})
            timeline.sort(key=lambda t: t.get("created_at") or 0, reverse=True)
            summary["activity_timeline"] = timeline[:25]
            summary["timeline_source"] = "stored Fracktal records only; no demonstration or live socket events"
        except Exception as exc:  # pragma: no cover - defensive
            summary["aiwg"] = {"error": str(exc)}
        return summary

    # -- API: Integration Center --------------------------------------
    def _integration_context(self, body_or_query: Optional[Dict[str, Any]] = None, project_id: Optional[str] = None) -> Tuple[str, str]:
        payload = body_or_query or {}
        cfg = self.config()
        pid = project_id or str(payload.get("project_id") or self.default_project_id or "")
        project_dir = str(payload.get("project_dir") or "").strip()
        if not project_dir:
            for path, mapped in (cfg.get("projects") or {}).items():
                if mapped == pid:
                    project_dir = path
                    break
        if not pid and project_dir:
            pid = (cfg.get("projects") or {}).get(project_dir, Path(project_dir).name)
        if not project_dir:
            project_dir = os.getcwd()
        if not pid:
            pid = Path(project_dir).name or "default"
        return pid, str(Path(project_dir).expanduser().resolve())

    def integrations_view(self, project_id: Optional[str] = None, project_dir: Optional[str] = None, **kwargs) -> Dict[str, Any]:
        from . import aiwg as aiwg_mod
        from . import identity as identity_mod
        from . import integrations as integrations_mod

        cfg = self.config()
        pid, root = self._integration_context({"project_id": project_id, "project_dir": project_dir}, project_id)
        mapped = (cfg.get("projects") or {}).get(root)
        if mapped and project_id and mapped != project_id:
            raise ValueError(f"Project directory is mapped to '{mapped}', not '{project_id}'.")
        store = self.store()
        data = integrations_mod.integrations_status(project_dir=root, project_id=pid, store=store)
        data["project_id"] = pid
        data["db_path"] = str(resolve_db_path(cfg, explicit=self.explicit_db_path))
        data["identity"] = identity_mod.resolve_project_identity(root, explicit_id=pid, config=cfg)
        data["aiwg"] = aiwg_mod.integration_status(store, pid, root)
        data["contract"] = integrations_mod.universal_integration_contract()
        data["discovery_is_read_only"] = True
        return data

    def integrations_action(self, action: str, body: Dict[str, Any]) -> Dict[str, Any]:
        from . import integrations as integrations_mod

        client = str(body.get("client") or "").strip()
        if not client or client not in integrations_mod.CLIENT_SPECS:
            raise ValueError(f"Unknown or missing client. Supported: {', '.join(integrations_mod.CLIENT_SPECS)}")
        cfg = self.config()
        pid, root = self._integration_context(body)
        root_path = Path(root)
        if not root_path.exists() or not root_path.is_dir():
            raise ValueError(f"Project directory does not exist: {root}")
        mapped = (cfg.get("projects") or {}).get(str(root_path))
        supplied_pid = str(body.get("project_id") or "").strip()
        if mapped and supplied_pid and mapped != supplied_pid:
            raise ValueError(f"Project directory is mapped to '{mapped}', not '{supplied_pid}'.")
        db_path = resolve_db_path(cfg, explicit=self.explicit_db_path)
        store = self.store()
        if action == "connect":
            result = integrations_mod.integrate_client(
                client, project_dir=root_path, project_id=pid, db_path=db_path, store=store,
                hooks=bool(body.get("hooks", True)), instructions=bool(body.get("instructions", True)),
                dry_run=bool(body.get("dry_run", False)), confirm=bool(body.get("confirm", False)),
                import_artifacts=bool(body.get("import_artifacts", True)),
            )
            if result.get("ok") and not body.get("dry_run"):
                from .config import save_config
                cfg.setdefault("projects", {})[str(root_path)] = pid
                save_config(cfg)
            return result
        if action == "disconnect":
            return integrations_mod.disconnect_client(client, project_dir=root_path, dry_run=bool(body.get("dry_run", False)))
        if action == "repair":
            return integrations_mod.repair_client(
                client, project_dir=root_path, project_id=pid, db_path=db_path, store=store,
                dry_run=bool(body.get("dry_run", False)), confirm=bool(body.get("confirm", False)),
                import_artifacts=bool(body.get("import_artifacts", True)),
            )
        if action == "doctor":
            return integrations_mod.integration_doctor(
                project_dir=root_path, project_id=pid, db_path=db_path, store=store,
                clients=[client], probe=bool(body.get("probe", False)),
            )
        raise ValueError(f"Unknown integration action: {action}")

    def convergence_override(self, body: Dict[str, Any]) -> Dict[str, Any]:
        intervention_id = str(body.get("intervention_id") or "").strip()
        if not intervention_id:
            raise ValueError("intervention_id is required")
        from . import convergence as cg

        return cg.override_intervention(
            self.store(), intervention_id,
            note=str(body.get("note") or ""), accepted=bool(body.get("accepted")),
        )

    def sessions(self, project_id: Optional[str], limit: int = 100) -> Dict[str, Any]:
        return {"project_id": project_id, "sessions": intelligence.list_sessions(self.store(), project_id=project_id, limit=limit)}

    def session_replay(self, project_id: str, session_id: str, query: Dict[str, List[str]]) -> Optional[Dict[str, Any]]:
        if not project_id or not session_id:
            raise ValueError("project_id and session_id are required")
        kinds = [k.strip() for k in ((query.get("kinds") or [""])[0]).split(",") if k.strip()] or None
        query_text = (query.get("query") or [""])[0]
        agent_id = (query.get("agent_id") or [None])[0] or None
        return intelligence.build_replay(
            self.store(), project_id, session_id, query=query_text, kinds=kinds, agent_id=agent_id
        )

    def continuity_export(self, body: Dict[str, Any]) -> Dict[str, Any]:
        project_id = str(body.get("project_id") or "").strip()
        if not project_id:
            raise ValueError("project_id is required")
        passphrase = body.get("passphrase") or None
        if passphrase is not None and not isinstance(passphrase, str):
            raise ValueError("passphrase must be a string")
        return transfer_mod.seal_working_set(
            self.store(), project_id, passphrase=passphrase, machine=body.get("machine") or None
        )

    def continuity_inspect(self, body: Dict[str, Any]) -> Dict[str, Any]:
        envelope = body.get("envelope")
        if not isinstance(envelope, dict):
            raise ValueError("envelope is required")
        try:
            return transfer_mod.inspect_transfer(envelope, passphrase=body.get("passphrase") or None)
        except transfer_mod.TransferError as exc:
            raise ValueError(str(exc)) from exc

    def continuity_import(self, body: Dict[str, Any]) -> Dict[str, Any]:
        envelope = body.get("envelope")
        if not isinstance(envelope, dict):
            raise ValueError("envelope is required")
        try:
            payload = transfer_mod.open_envelope(envelope, passphrase=body.get("passphrase") or None)
            return transfer_mod.import_working_set(
                self.store(), payload,
                project_id=body.get("project_id") or None,
                on_conflict=str(body.get("on_conflict") or "skip"),
            )
        except transfer_mod.TransferError as exc:
            raise ValueError(str(exc)) from exc


class DesktopHandler(BaseHTTPRequestHandler):
    app: DesktopApp  # injected by DesktopApp
    server_version = f"FracktalDesktop/{__version__}"

    # Silence default per-request logging (keeps terminal usable).
    def log_message(self, fmt: str, *args: Any) -> None:  # noqa: A003
        return

    # -- helpers -------------------------------------------------------
    def _host_allowed(self) -> bool:
        host = (self.headers.get("Host") or "").strip().lower()
        allowed = {h.lower() for h in self.app.allowed_hosts()}
        return host in allowed

    def _origin_allowed(self) -> bool:
        origin = self.headers.get("Origin")
        if not origin:
            return True
        parsed = urllib.parse.urlparse(origin)
        allowed = {h.lower() for h in self.app.allowed_hosts()}
        netloc = (parsed.netloc or "").lower()
        return parsed.scheme in {"http", "https"} and netloc in allowed

    def _cookie_ok(self) -> bool:
        raw = self.headers.get("Cookie") or ""
        if not raw:
            return False
        jar = cookies.SimpleCookie()
        try:
            jar.load(raw)
        except cookies.CookieError:
            return False
        morsel = jar.get(COOKIE_NAME)
        return bool(morsel and secrets.compare_digest(morsel.value, self.app.token))

    def _bearer_ok(self) -> bool:
        header = self.headers.get("Authorization") or ""
        if header.lower().startswith("bearer "):
            candidate = header[7:].strip()
            return secrets.compare_digest(candidate, self.app.token)
        return False

    def _authenticated(self) -> bool:
        return self._cookie_ok() or self._bearer_ok()

    def _csrf_ok(self) -> bool:
        header = self.headers.get("X-Fracktal-Token") or ""
        return secrets.compare_digest(header, self.app.token)

    def _send_headers(self, status: int, content_type: str, length: int,
                      extra_headers: Optional[Dict[str, str]] = None) -> None:
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(length))
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("X-Frame-Options", "DENY")
        self.send_header(
            "Content-Security-Policy",
            "default-src 'self'; img-src 'self' data:; style-src 'self'; script-src 'self'; "
            "connect-src 'self'; base-uri 'none'; frame-ancestors 'none'; form-action 'none'",
        )
        self.send_header("Cache-Control", "no-store") if content_type.startswith("application/json") else None
        for key, value in (extra_headers or {}).items():
            self.send_header(key, value)
        self.end_headers()

    def _send(self, status: int, body: bytes = b"", content_type: str = "application/json; charset=utf-8",
              extra_headers: Optional[Dict[str, str]] = None) -> None:
        self._send_headers(status, content_type, len(body), extra_headers)
        if body:
            try:
                self.wfile.write(body)
            except (BrokenPipeError, ConnectionResetError):
                pass

    def _send_file(self, status: int, path: str, content_type: str = "application/json; charset=utf-8",
                   extra_headers: Optional[Dict[str, str]] = None) -> None:
        """Send a file in fixed-size chunks so the handler never holds it in RAM."""
        size = os.path.getsize(path)
        self._send_headers(status, content_type, size, extra_headers)
        try:
            with open(path, "rb") as handle:
                while True:
                    chunk = handle.read(65536)
                    if not chunk:
                        break
                    self.wfile.write(chunk)
        except (BrokenPipeError, ConnectionResetError):
            pass

    def _json(self, status: int, data: Any) -> None:
        body = json.dumps(data, ensure_ascii=False, default=str).encode("utf-8")
        self._send(status, body)

    def _error(self, status: int, message: str) -> None:
        self._json(status, {"error": message})

    def _body_json(self) -> Dict[str, Any]:
        length = int(self.headers.get("Content-Length") or 0)
        if length > MAX_BODY_BYTES:
            raise ValueError("Request body is too large (8 MB maximum)")
        raw = self.rfile.read(length) if length else b""
        if not raw:
            return {}
        try:
            data = json.loads(raw.decode("utf-8"))
        except (ValueError, UnicodeDecodeError) as exc:
            raise ValueError(f"Invalid JSON body: {exc}") from exc
        if not isinstance(data, dict):
            raise ValueError("JSON body must be an object")
        return data

    # -- HTTP verbs ----------------------------------------------------
    def do_GET(self) -> None:  # noqa: N802
        self._handle("GET")

    def do_POST(self) -> None:  # noqa: N802
        self._handle("POST")

    def do_PUT(self) -> None:  # noqa: N802
        self._handle("PUT")

    def do_PATCH(self) -> None:  # noqa: N802
        self._handle("PATCH")

    def do_DELETE(self) -> None:  # noqa: N802
        self._handle("DELETE")

    def _handle(self, method: str) -> None:
        try:
            if not self._host_allowed():
                self._error(403, "Invalid Host header. Fracktal Desktop only accepts loopback requests.")
                return
            if not self._origin_allowed():
                self._error(403, "Invalid Origin header.")
                return
            parsed = urllib.parse.urlsplit(self.path)
            path = urllib.parse.unquote(parsed.path)
            query = urllib.parse.parse_qs(parsed.query)
            if path == "/favicon.ico":
                target = ASSET_DIR / "favicon.ico"
                if target.is_file():
                    self._send(200, target.read_bytes(), content_type="image/x-icon", extra_headers={"Cache-Control": "no-cache"})
                else:
                    self._send(204)
                return
            if path == "/" or path == "/index.html":
                self._serve_index(query)
                return
            if path.startswith("/assets/"):
                self._serve_asset(path[len("/assets/"):])
                return
            if path.startswith("/api/"):
                self._handle_api(method, path, query)
                return
            self._error(404, "Not found")
        except ValueError as exc:
            self._error(400, str(exc))
        except PermissionError as exc:
            self._error(403, str(exc))
        except StoreError as exc:
            self._error(400, str(exc))
        except Exception as exc:  # pragma: no cover - last-resort guard
            self._error(500, f"Internal error: {type(exc).__name__}: {exc}")

    def _serve_index(self, query: Dict[str, List[str]]) -> None:
        token_values = query.get("token") or []
        if token_values and secrets.compare_digest(token_values[0], self.app.token):
            max_age = "31536000"
            cookie = f"{COOKIE_NAME}={self.app.token}; HttpOnly; SameSite=Strict; Path=/; Max-Age={max_age}"
            self._send(
                302, b"", content_type="text/html; charset=utf-8",
                extra_headers={"Location": "/", "Set-Cookie": cookie},
            )
            return
        if not self._cookie_ok():
            body = (
                "<!doctype html><html><head><meta charset='utf-8'><title>Fracktal Desktop</title></head>"
                "<body style='background:#050908;color:#F0F0E6;font-family:system-ui,sans-serif;padding:48px'>"
                "<h1>Fracktal Desktop</h1><p>Authentication required. Open the URL printed by "
                "<code>fracktal desktop</code> (it contains a one-time token).</p></body></html>"
            ).encode("utf-8")
            self._send(401, body, content_type="text/html; charset=utf-8")
            return
        body = (ASSET_DIR / "index.html").read_bytes()
        self._send(200, body, content_type="text/html; charset=utf-8")

    def _serve_asset(self, name: str) -> None:
        if not self._authenticated():
            self._error(401, "Authentication required")
            return
        content_type = STATIC_FILES.get(name)
        if content_type is None or "/" in name or "\\" in name or ".." in name:
            self._error(404, "Asset not found")
            return
        target = ASSET_DIR / name
        if not target.is_file():
            self._error(404, "Asset not found")
            return
        body = target.read_bytes()
        headers = {"Cache-Control": "no-cache"}
        self._send(200, body, content_type=content_type, extra_headers=headers)

    # -- API router ----------------------------------------------------
    def _handle_api(self, method: str, path: str, query: Dict[str, List[str]]) -> None:
        if not self._authenticated():
            self._error(401, "Authentication required. Use the URL token from `fracktal desktop`.")
            return
        if method in {"POST", "PUT", "PATCH", "DELETE"} and not self._csrf_ok():
            self._error(403, "Missing or invalid X-Fracktal-Token header.")
            return
        app = self.app
        segments = [s for s in path.split("/") if s]  # ["api", ...]
        rest = segments[1:]

        if method == "GET" and rest == ["session"]:
            self._json(200, {"csrf_token": app.token, "version": __version__, "product": PRODUCT_INFO})
            return
        if method == "GET" and rest == ["overview"]:
            self._json(200, app.overview())
            return
        if method == "GET" and rest == ["projects"]:
            self._json(200, {"projects": app.projects()})
            return
        if method == "GET" and len(rest) == 2 and rest[0] == "projects":
            detail = app.project_detail(rest[1])
            self._json(200, detail)
            return
        if method == "GET" and rest == ["memories"]:
            self._json(200, app.memories(query))
            return
        if method == "GET" and rest == ["memories", "export"]:
            # Phase 16: stream the export through a temporary file so memory
            # stays bounded even for very large projects.
            import tempfile
            from .lifecycle import write_export_json

            project_id = (query.get("project_id") or [None])[0] or None
            filename = f"fracktal-export-{project_id or 'all'}.json".replace(" ", "_")
            fd, tmp_path = tempfile.mkstemp(prefix="fracktal-export-", suffix=".json")
            try:
                with os.fdopen(fd, "w", encoding="utf-8") as handle:
                    write_export_json(app.store(), handle, project_id=project_id)
                self._send_file(
                    200, tmp_path, content_type="application/json; charset=utf-8",
                    extra_headers={"Content-Disposition": f'attachment; filename="{filename}"'},
                )
            finally:
                try:
                    os.unlink(tmp_path)
                except OSError:
                    pass
            return
        if method == "POST" and rest == ["memories", "import"]:
            body = self._body_json()
            payload = body.get("payload") if isinstance(body.get("payload"), dict) else body
            project_id = body.get("project_id") or (query.get("project_id") or [None])[0] or None
            result = app.store().import_memories(payload, project_id=project_id, dedupe=bool(body.get("dedupe", True)))
            self._json(200, result)
            return
        if len(rest) >= 2 and rest[0] == "memories":
            memory_id = rest[1]
            if method == "GET" and len(rest) == 2:
                detail = app.memory_detail(memory_id)
                if detail is None:
                    self._error(404, "Memory not found")
                else:
                    self._json(200, detail)
                return
            if method == "PATCH" and len(rest) == 2:
                self._json(200, app.memory_edit(memory_id, self._body_json()))
                return
            if method == "DELETE" and len(rest) == 2:
                self._json(200, app.memory_delete(memory_id))
                return
            if method == "POST" and len(rest) == 3 and rest[2] == "archive":
                body = self._body_json()
                archived = bool(body.get("archived", True))
                self._json(200, app.memory_archive(memory_id, archived))
                return
        if method == "GET" and rest == ["decisions"]:
            project_id = (query.get("project_id") or [None])[0]
            if not project_id:
                self._error(400, "project_id is required")
                return
            include = (query.get("include_superseded") or ["1"])[0] not in {"0", "false"}
            self._json(200, {"decisions": app.store().list_decisions(project_id, include_superseded=include, limit=200)})
            return
        if method == "GET" and rest == ["checkpoints"]:
            project_id = (query.get("project_id") or [None])[0]
            if not project_id:
                self._error(400, "project_id is required")
                return
            self._json(200, {"checkpoints": app.store().list_checkpoints(project_id, limit=100)})
            return
        if method == "POST" and len(rest) == 3 and rest[0] == "checkpoints" and rest[2] == "restore":
            body = self._body_json()
            mode = body.get("mode", "restore")
            if mode not in {"restore", "rollback"}:
                raise ValueError("mode must be 'restore' or 'rollback'")
            # Always make a backup before a restore or rollback.
            backup = app.create_backup()
            store = app.store()
            if mode == "rollback":
                result = store.rollback_to_checkpoint(rest[1], summary=body.get("summary"))
            else:
                result = store.restore_checkpoint(rest[1])
            result["backup"] = backup
            self._json(200, result)
            return
        if method == "GET" and rest == ["checkpoints", "compare"]:
            a_id = (query.get("a") or [""])[0]
            b_id = (query.get("b") or [""])[0]
            try:
                self._json(200, app.checkpoint_compare(a_id, b_id))
            except ValueError as exc:
                self._error(404 if "not found" in str(exc).lower() else 400, str(exc))
            return
        if method == "GET" and len(rest) == 3 and rest[0] == "checkpoints" and rest[2] == "preview":
            try:
                self._json(200, app.checkpoint_preview(rest[1]))
            except ValueError as exc:
                self._error(404 if "not found" in str(exc).lower() else 400, str(exc))
            return
        if method == "GET" and rest == ["atlas"]:
            self._json(200, app.atlas(query))
            return
        if method == "GET" and rest == ["timeline"]:
            project_id = (query.get("project_id") or [""])[0]
            try:
                limit = int((query.get("limit") or ["200"])[0])
            except ValueError:
                limit = 200
            self._json(200, app.timeline(project_id, limit=max(1, min(500, limit))))
            return
        if method == "POST" and rest == ["context", "inspect"]:
            try:
                self._json(200, app.context_inspect(self._body_json()))
            except ValueError as exc:
                self._error(400, str(exc))
            return
        if method == "GET" and rest == ["fractal"]:
            self._json(200, app.fractal(query))
            return
        if method == "GET" and rest == ["fractal", "record"]:
            project_id = (query.get("project_id") or [""])[0]
            record_id = (query.get("record_id") or [""])[0]
            try:
                self._json(200, app.fractal_record(project_id, record_id))
            except ValueError as exc:
                self._error(404 if "not found" in str(exc).lower() else 400, str(exc))
            return
        if method == "GET" and rest == ["integrations"]:
            pid = (query.get("project_id") or [None])[0] or app.default_project_id
            pdir = (query.get("project_dir") or [None])[0]
            self._json(200, app.integrations_view(pid, pdir))
            return
        if method == "POST" and len(rest) == 2 and rest[0] == "integrations" and rest[1] in {"connect", "disconnect", "repair", "doctor"}:
            self._json(200, app.integrations_action(rest[1], self._body_json()))
            return
        if method == "GET" and rest == ["convergence"]:
            project_id = (query.get("project_id") or [""])[0]
            try:
                self._json(200, app.convergence(project_id))
            except ValueError as exc:
                self._error(400, str(exc))
            return
        if method == "POST" and rest == ["convergence", "override"]:
            try:
                self._json(200, app.convergence_override(self._body_json()))
            except ValueError as exc:
                self._error(400, str(exc))
            return
        if method == "GET" and rest == ["briefing"]:
            project_id = (query.get("project_id") or [""])[0]
            try:
                if (query.get("format") or ["json"])[0] == "md":
                    text = app.briefing_markdown(project_id)
                    filename = f"fracktal-briefing-{project_id}.md".replace(" ", "_")
                    self._send(
                        200, text.encode("utf-8"), content_type="text/markdown; charset=utf-8",
                        extra_headers={"Content-Disposition": f'attachment; filename="{filename}"'},
                    )
                else:
                    self._json(200, app.briefing(project_id))
            except ValueError as exc:
                self._error(400, str(exc))
            return
        if method == "GET" and rest == ["sessions"]:
            project_id = (query.get("project_id") or [None])[0] or None
            try:
                limit = int((query.get("limit") or ["100"])[0])
            except ValueError:
                limit = 100
            self._json(200, app.sessions(project_id, limit=max(1, min(500, limit))))
            return
        if method == "GET" and len(rest) == 3 and rest[0] == "sessions" and rest[2] == "replay":
            project_id = (query.get("project_id") or [""])[0]
            replay = app.session_replay(project_id, rest[1], query)
            if replay is None:
                self._error(404, "Session not found for this project")
            else:
                self._json(200, replay)
            return
        if method == "POST" and rest == ["continuity", "export"]:
            try:
                self._json(200, app.continuity_export(self._body_json()))
            except ValueError as exc:
                self._error(400, str(exc))
            return
        if method == "POST" and rest == ["continuity", "inspect"]:
            try:
                self._json(200, app.continuity_inspect(self._body_json()))
            except ValueError as exc:
                self._error(400, str(exc))
            return
        if method == "POST" and rest == ["continuity", "import"]:
            try:
                self._json(200, app.continuity_import(self._body_json()))
            except ValueError as exc:
                self._error(400, str(exc))
            return
        if method == "GET" and rest == ["health"]:
            project_id = (query.get("project_id") or [None])[0] or None
            self._json(200, app.store().memory_health(project_id=project_id))
            return
        if method == "GET" and rest == ["analytics"]:
            self._json(200, app.analytics())
            return
        if method == "GET" and rest == ["agents"]:
            self._json(200, app.agents())
            return
        if method == "POST" and rest == ["agents", "connect"]:
            body = self._body_json()
            agent = str(body.get("agent") or "")
            project_dir = str(body.get("project_dir") or "").strip()
            if not agent or agent not in AGENTS:
                raise ValueError("Unknown agent")
            if not project_dir:
                raise ValueError("project_dir is required")
            root = Path(project_dir).expanduser().resolve()
            if not root.exists() or not root.is_dir():
                raise ValueError(f"Project directory does not exist: {root}")
            project_id = str(body.get("project_id") or app.default_project_id or root.name)
            cfg = app.config()
            db_path = resolve_db_path(cfg, explicit=app.explicit_db_path)
            result = configure_agent(
                root, agent, project_id=project_id, db_path=db_path,
                agent_id=body.get("agent_id") or None,
                hooks=bool(body.get("hooks", True)),
                instructions=bool(body.get("instructions", True)),
            )
            from .config import save_config

            cfg.setdefault("projects", {})[str(root)] = project_id
            save_config(cfg)
            self._json(200, result)
            return
        if method == "POST" and rest == ["agents", "test"]:
            body = self._body_json()
            db_path = body.get("db_path") or str(app.db_path())
            result = app._run_with_timeout(lambda: test_agent_connection(str(db_path)), timeout=40.0)
            result["tested_at"] = time.time()
            try:
                app.store().audit(
                    "agent_connection_test",
                    agent_id=str(body.get("agent") or "mcp"),
                    detail={
                        "connected": bool(result.get("connected")),
                        "tool_count": result.get("tool_count"),
                        "latency_ms": result.get("latency_ms"),
                        "error": result.get("error"),
                        "agent_id": str(body.get("agent") or "mcp"),
                    },
                )
            except Exception:
                pass
            self._json(200, result)
            return
        if method == "GET" and rest == ["settings"]:
            self._json(200, app.settings())
            return
        if method == "PUT" and rest == ["settings"]:
            self._json(200, {"saved": True, "config": app.save_settings(self._body_json())})
            return
        if method == "POST" and rest == ["backup"]:
            self._json(200, app.create_backup())
            return
        if method == "POST" and rest == ["retention"]:
            body = self._body_json()
            result = app.store().apply_retention(
                project_id=body.get("project_id") or None,
                policy=body.get("policy") if isinstance(body.get("policy"), dict) else None,
                dry_run=bool(body.get("dry_run", True)),
            )
            self._json(200, result)
            return
        if method == "GET" and rest == ["diagnostics"]:
            from . import diagnostics as diag_mod

            payload = diag_mod.overview(app, installation=run_diagnostics(str(app.db_path())))
            # Report the actual desktop runtime status instead of a port probe.
            payload["desktop"] = {"running": True, "port": app.port, "version": __version__}
            self._json(200, payload)
            return
        if method == "POST" and rest == ["diagnostics", "run"]:
            from . import diagnostics as diag_mod

            body = self._body_json()
            result = diag_mod.start_run(
                app.store(),
                preset=str(body.get("preset") or "quick"),
                confirm=bool(body.get("confirm", False)),
            )
            self._json(200, result)
            return
        if method == "GET" and len(rest) == 3 and rest[:2] == ["diagnostics", "run"]:
            from . import diagnostics as diag_mod

            run = diag_mod.get_run(rest[2])
            if run is None:
                self._error(404, "Benchmark run not found")
            else:
                self._json(200, run)
            return
        if method == "POST" and len(rest) == 4 and rest[:2] == ["diagnostics", "run"] and rest[3] == "cancel":
            from . import diagnostics as diag_mod

            run = diag_mod.cancel_run(rest[2])
            if run is None:
                self._error(404, "Benchmark run not found")
            else:
                self._json(200, run)
            return
        if method == "GET" and rest == ["diagnostics", "history"]:
            from . import diagnostics as diag_mod

            self._json(200, {"history": diag_mod.history(app.store(), limit=50)})
            return
        if method == "GET" and rest == ["diagnostics", "report"]:
            from . import diagnostics as diag_mod

            report = diag_mod.diagnostic_report(app)
            body = json.dumps(report, indent=2, ensure_ascii=False, default=str).encode("utf-8")
            filename = "fracktal-diagnostic-report.json"
            self._send(
                200, body, content_type="application/json; charset=utf-8",
                extra_headers={"Content-Disposition": f'attachment; filename="{filename}"'},
            )
            return
        if method == "GET" and rest == ["jobs"]:
            self._json(200, {"jobs": app.jobs()})
            return
        if method == "POST" and rest == ["jobs", "compact"]:
            body = self._body_json()
            project_id = body.get("project_id")
            if not project_id:
                raise ValueError("project_id is required")
            level = body.get("level")
            options = {"level": int(level)} if level is not None else {}
            self._json(200, app.store().start_compaction(str(project_id), **options))
            return
        if method == "POST" and len(rest) == 3 and rest[0] == "jobs" and rest[2] == "cancel":
            self._json(200, app.store().cancel_job(rest[1]))
            return
        if method == "GET" and rest == ["activity"]:
            try:
                limit = int((query.get("limit") or ["50"])[0])
            except ValueError:
                limit = 50
            self._json(200, {"activity": app.activity(limit)})
            return
        self._error(404, "Unknown API route")


def create_desktop_server(
    db_path: Optional[os.PathLike | str] = None,
    host: str = "127.0.0.1",
    port: Optional[int] = None,
    project_id: Optional[str] = None,
) -> DesktopApp:
    """Create a Desktop server (useful for tests). Call shutdown() when done."""
    return DesktopApp(db_path=db_path, host=host, port=port, project_id=project_id)


def run_desktop(
    db_path: Optional[os.PathLike | str] = None,
    host: str = "127.0.0.1",
    port: Optional[int] = None,
    project_id: Optional[str] = None,
    open_browser: bool = True,
    allow_public: bool = False,
) -> int:
    """Run Fracktal Desktop. Serves on loopback unless allow_public is True."""
    if not _is_loopback_bind(host) and not allow_public:
        print(
            json.dumps(
                {
                    "error": (
                        f"Refusing to bind to non-loopback host '{host}'. Fracktal Desktop is local-only. "
                        "Pass allow_public=True only if you understand the risk."
                    )
                }
            ),
            file=os.sys.stderr,
        )
        return 2
    try:
        app = DesktopApp(db_path=db_path, host=host, port=port, project_id=project_id)
    except StoreError as exc:
        print(json.dumps({"error": str(exc)}), file=os.sys.stderr)
        return 1
    print("Fracktal Desktop is running.")
    print(f"Open this URL (the token is required): {app.url}")
    print("Press Ctrl+C to stop.")
    if open_browser:
        try:
            webbrowser.open(app.url)
        except Exception:
            pass
    try:
        app.serve_forever()
    except KeyboardInterrupt:
        print("\nStopping Fracktal Desktop...")
    finally:
        app.shutdown()
    return 0
