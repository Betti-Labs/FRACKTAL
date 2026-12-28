#!/usr/bin/env python3
"""Generate Fracktal brand raster assets from the canonical SVG mark.

Requires Pillow and Playwright with Chromium (development-only dependencies).

    python scripts/generate_brand_assets.py

Outputs:
  * branding/fracktal-icon-256.png, fracktal-icon-512.png
  * branding/fracktal-icon.ico                  (multi-size Windows icon)
  * branding/fracktal-social-preview.png        (1280x640 GitHub preview)
  * fracktal/desktop_assets/logo.svg            (copy of canonical mark)
  * fracktal/desktop_assets/favicon.svg         (icon with rounded tile)
  * fracktal/desktop_assets/favicon.ico
"""

from __future__ import annotations

import shutil
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
BRANDING = ROOT / "branding"
ASSETS = ROOT / "fracktal" / "desktop_assets"


def render_svg(svg: str, width: int, height: int, out: Path) -> None:
    from playwright.sync_api import sync_playwright

    html = (
        "<!doctype html><html><head><style>"
        "html,body{margin:0;padding:0;background:transparent;}"
        f"svg{{display:block;width:{width}px;height:{height}px;}}"
        "</style></head><body>" + svg + "</body></html>"
    )
    with sync_playwright() as p:
        browser = p.chromium.launch()
        page = browser.new_page(viewport={"width": width, "height": height}, device_scale_factor=1)
        page.set_content(html)
        page.screenshot(path=str(out), omit_background=True)
        browser.close()


def render_social(out: Path) -> None:
    from playwright.sync_api import sync_playwright

    logo = (BRANDING / "fracktal-logo.svg").read_text(encoding="utf-8")
    html = f"""<!doctype html><html><head><meta charset="utf-8"><style>
    * {{ box-sizing: border-box; }}
    html, body {{ margin: 0; padding: 0; }}
    body {{
      width: 1280px; height: 640px; overflow: hidden;
      background:
        radial-gradient(circle at 1px 1px, rgba(90,169,255,0.10) 1px, transparent 0) 0 0 / 32px 32px,
        radial-gradient(900px 500px at 86% 18%, rgba(59,127,212,0.20), transparent 70%),
        linear-gradient(135deg, #0b0e13 0%, #090b0e 55%, #0c1118 100%);
      color: #e7eef7;
      font-family: Inter, 'Segoe UI', system-ui, Arial, sans-serif;
      padding: 72px 80px;
      display: flex; flex-direction: column; justify-content: space-between;
    }}
    .top {{ display: flex; align-items: center; gap: 28px; }}
    .mark {{ width: 132px; height: 132px; }}
    .mark svg {{ width: 132px; height: 132px; display: block; }}
    .name {{ font-size: 74px; font-weight: 700; letter-spacing: 8px; line-height: 1; }}
    .tag {{ font-size: 27px; color: #9fb3ca; letter-spacing: 0.4px; margin-top: 14px; }}
    .bottom {{ display: flex; align-items: flex-end; justify-content: space-between; }}
    .desc {{ font-size: 23px; color: #b7c6d8; max-width: 760px; line-height: 1.45; }}
    .badge {{
      border: 1px solid rgba(90,169,255,0.38); color: #8fcbff;
      border-radius: 999px; padding: 12px 22px; font-size: 19px; letter-spacing: 0.6px;
      background: rgba(90,169,255,0.08);
    }}
    .rule {{ height: 2px; width: 100%; background: linear-gradient(90deg, rgba(90,169,255,0.55), rgba(90,169,255,0)); }}
    </style></head><body>
      <div class="top">
        <div class="mark">{logo}</div>
        <div>
          <div class="name">FRACKTAL</div>
          <div class="tag">Infinite projects. Finite context.</div>
        </div>
      </div>
      <div class="rule"></div>
      <div class="bottom">
        <div class="desc">Local-first persistent memory infrastructure for AI agents. Recursive fractal information representation and efficient context retrieval.</div>
        <div class="badge">A Larity Labs product</div>
      </div>
    </body></html>"""
    with sync_playwright() as p:
        browser = p.chromium.launch()
        page = browser.new_page(viewport={"width": 1280, "height": 640}, device_scale_factor=1)
        page.set_content(html)
        page.wait_for_timeout(150)
        page.screenshot(path=str(out))
        browser.close()


def main() -> None:
    from PIL import Image

    BRANDING.mkdir(parents=True, exist_ok=True)
    ASSETS.mkdir(parents=True, exist_ok=True)
    logo = (BRANDING / "fracktal-logo.svg").read_text(encoding="utf-8")

    # Favicon: simplified tile with the recursive mark, readable at 16 px.
    favicon = """<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 256 256">
  <rect width="256" height="256" rx="56" fill="#0b0d11"/>
  <rect x="52" y="52" width="152" height="152" rx="20" fill="none" stroke="#5aa9ff" stroke-width="12"/>
  <rect x="68" y="68" width="62" height="62" rx="12" fill="#6fb9ff"/>
  <rect x="72" y="72" width="24" height="24" rx="6" fill="#0b0d11"/>
  <rect x="142" y="68" width="46" height="46" rx="10" fill="none" stroke="#4d8fd6" stroke-width="10"/>
  <rect x="68" y="142" width="46" height="46" rx="10" fill="none" stroke="#2f5a88" stroke-width="10"/>
  <rect x="142" y="142" width="46" height="46" rx="10" fill="#6fb9ff"/>
</svg>
"""
    (ASSETS / "favicon.svg").write_text(favicon, encoding="utf-8")
    shutil.copyfile(BRANDING / "fracktal-logo.svg", ASSETS / "logo.svg")

    for size in (256, 512):
        render_svg(logo, size, size, BRANDING / f"fracktal-icon-{size}.png")

    # favicon PNG -> multi-size ICO for browsers and Windows shortcuts.
    render_svg(favicon, 256, 256, BRANDING / "favicon-256.png")
    base = Image.open(BRANDING / "fracktal-icon-256.png").convert("RGBA")
    base.save(BRANDING / "fracktal-icon.ico", sizes=[(16, 16), (24, 24), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)])
    ico = Image.open(BRANDING / "fracktal-icon-256.png").convert("RGBA")
    ico.save(ASSETS / "favicon.ico", sizes=[(16, 16), (32, 32), (48, 48), (64, 64)])
    render_svg(favicon, 64, 64, BRANDING / "favicon-64.png")
    (BRANDING / "favicon-256.png").unlink(missing_ok=True)
    (BRANDING / "favicon-64.png").unlink(missing_ok=True)

    render_social(BRANDING / "fracktal-social-preview.png")
    print("Brand assets generated in", BRANDING)


if __name__ == "__main__":
    main()
