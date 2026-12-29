#!/usr/bin/env python3
"""Capture Phase 15 Command Center screenshots with local headless Chromium.

Usage: python scripts/capture_phase15_screenshots.py "http://127.0.0.1:8787/?token=..." [out_dir]

Requires the optional `playwright` Python package and its Chromium browser.
This script is a demo/QA helper, not part of the product runtime.
"""

from __future__ import annotations

import os
import sys
import time
from pathlib import Path

from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[1]
OUT = Path(sys.argv[2]) if len(sys.argv) > 2 else ROOT / "docs" / "screenshots" / "phase15"

ROUTES = [
    ("dashboard", "#/dashboard", 900),
    ("atlas", "#/atlas", 1400),
    ("context", "#/context", 1600),
    ("fractal", "#/fractal", 1200),
    ("briefing", "#/briefing", 1400),
    ("replay", "#/replay", 1400),
    ("timeline", "#/timeline", 1400),
    ("continuity", "#/continuity", 900),
    ("agents", "#/agents", 1200),
    ("projects", "#/projects", 900),
    ("project-detail", "#/projects/fracktal", 1400),
    ("memories", "#/memories", 900),
    ("analytics", "#/analytics", 1200),
    ("diagnostics", "#/diag", 1600),
    ("convergence", "#/convergence", 1800),
    ("settings", "#/settings", 1000),
]


def main() -> int:
    url = sys.argv[1]
    OUT.mkdir(parents=True, exist_ok=True)
    errors: list[str] = []
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True, args=["--no-sandbox", "--disable-dev-shm-usage"])
        context = browser.new_context(viewport={"width": 1440, "height": 980}, device_scale_factor=1)
        page = context.new_page()
        page.on("console", lambda msg: errors.append(f"console {msg.type}: {msg.text}") if msg.type in ("error", "warning") else None)
        page.on("pageerror", lambda exc: errors.append(f"pageerror: {exc}"))
        page.goto(url, wait_until="networkidle", timeout=30000)
        page.wait_for_timeout(900)
        # Prepare real agent configs in an isolated demo project directory so the
        # Agent Center screenshot shows actual configured agents, not a mockup.
        demo_dir = Path(os.environ.get("FRACKTAL_CAPTURE_PROJECT_DIR", "/tmp/fracktal_phase15_demo_app"))
        demo_dir.mkdir(parents=True, exist_ok=True)
        csrf = page.evaluate("() => fetch('/api/session').then(r => r.json()).then(d => d.csrf_token)")
        for agent in ("claude_code", "codex", "freebuff"):
            res = page.evaluate(
                """([agent, dir, csrf]) => fetch('/api/agents/connect', {
                    method: 'POST', headers: {'Content-Type': 'application/json', 'X-Fracktal-Token': csrf},
                    body: JSON.stringify({agent: agent, project_dir: dir, project_id: 'fracktal', hooks: true, instructions: true})
                }).then(r => r.json())""",
                [agent, str(demo_dir), csrf],
            )
            print("prepared agent", agent, "ok" if res.get("ok", True) and not res.get("error") else res.get("error"))
        test = page.evaluate(
            """(csrf) => fetch('/api/agents/test', {
                method: 'POST', headers: {'Content-Type': 'application/json', 'X-Fracktal-Token': csrf},
                body: JSON.stringify({agent: 'mcp'})
            }).then(r => r.json())""",
            csrf,
        )
        print("connection test", {k: test.get(k) for k in ("connected", "tool_count", "error")})
        page.reload(wait_until="networkidle", timeout=30000)
        page.wait_for_timeout(700)
        for name, route, wait_ms in ROUTES:
            page.evaluate("(r) => { location.hash = r; }", route)
            page.wait_for_timeout(wait_ms)
            page.screenshot(path=str(OUT / f"{name}.png"), full_page=True)
            print("captured", name, page.title())
            if name == "atlas":
                page.screenshot(path=str(OUT / "atlas-viewport.png"), full_page=False)
            if name == "context":
                page.screenshot(path=str(OUT / "context-viewport.png"), full_page=False)
        # Mobile responsive check.
        page.set_viewport_size({"width": 430, "height": 900})
        page.evaluate("() => { location.hash = '#/dashboard'; }")
        page.wait_for_timeout(800)
        page.screenshot(path=str(OUT / "mobile-dashboard.png"), full_page=True)
        browser.close()
    print("errors:", len(errors))
    for e in errors[:40]:
        print("  ", e)
    return 1 if any(e.startswith("pageerror") for e in errors) else 0


if __name__ == "__main__":
    raise SystemExit(main())
