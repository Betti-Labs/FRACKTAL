"""Capture Phase 18 Development Convergence Center tabs from a running desktop URL.

Usage: python scripts/capture_phase18_tabs.py "http://127.0.0.1:8791/?token=..." [out_dir]
Requires optional playwright + Chromium (QA helper only).
"""
from __future__ import annotations

import sys
from pathlib import Path

from playwright.sync_api import sync_playwright

OUT = Path(sys.argv[2]) if len(sys.argv) > 2 else Path(__file__).resolve().parents[1] / "docs" / "screenshots" / "phase18"
TABS = [
    ("convergence-capabilities", "Verified Capabilities"),
    ("convergence-loops", "Loop Inspector"),
    ("convergence-impact", "Change Impact"),
    ("convergence-completion", "Completion Readiness"),
    ("convergence-aiwg", "AIWG Integration"),
    ("convergence-efficiency", "Development Efficiency"),
]


def main() -> int:
    url = sys.argv[1]
    OUT.mkdir(parents=True, exist_ok=True)
    errors: list[str] = []
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True, args=["--no-sandbox", "--disable-dev-shm-usage"])
        context = browser.new_context(viewport={"width": 1440, "height": 980}, device_scale_factor=1)
        page = context.new_page()
        page.on("console", lambda m: errors.append(f"console {m.type}: {m.text}") if m.type in ("error", "warning") else None)
        page.on("pageerror", lambda e: errors.append(f"pageerror: {e}"))
        page.goto(url, wait_until="networkidle", timeout=30000)
        page.evaluate("() => { location.hash = '#/convergence'; }")
        page.wait_for_timeout(900)
        for name, label in TABS:
            page.get_by_role("tab", name=label).click()
            page.wait_for_timeout(900)
            page.screenshot(path=str(OUT / f"{name}.png"), full_page=True)
            print("captured", name)
        browser.close()
    print("errors:", len(errors))
    for e in errors[:20]:
        print(" ", e)
    return 1 if any(e.startswith("pageerror") for e in errors) else 0


if __name__ == "__main__":
    raise SystemExit(main())
