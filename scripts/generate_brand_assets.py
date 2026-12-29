#!/usr/bin/env python3
"""Generate Fracktal + Larity Labs brand assets from canonical SVG marks.

Requires Pillow and Playwright with Chromium (development-only dependencies).

    python scripts/generate_brand_assets.py

Palette (Larity Labs):
  background #050908, accent #00FF66, text #F0F0E6, borders #344039.

Outputs:
  * branding/fracktal-icon-256.png, fracktal-icon-512.png
  * branding/fracktal-icon.ico                  (multi-size Windows icon)
  * branding/fracktal-social-preview.png        (1280x640 GitHub preview)
  * branding/larity-labs-mark.svg               (canonical corporate mark)
  * branding/larity-labs-mark-256.png, larity-labs-mark-512.png
  * packaging/fracktal-wizard.bmp, packaging/fracktal-wizard-small.bmp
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
PACKAGING = ROOT / "packaging"

BG = "#050908"
ACCENT = "#00FF66"
ACCENT_2 = "#7bffae"
TEXT = "#f0f0e6"
TEXT_DIM = "#a9b2a4"
LINE = "#344039"
SANS = "Aptos, 'Segoe UI', system-ui, Arial, sans-serif"
SERIF = "Georgia, 'Times New Roman', serif"
MONO = "'Cascadia Code', 'Cascadia Mono', Consolas, monospace"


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
    larity = (BRANDING / "larity-labs-mark.svg").read_text(encoding="utf-8")
    html = f"""<!doctype html><html><head><meta charset="utf-8"><style>
    * {{ box-sizing: border-box; }}
    html, body {{ margin: 0; padding: 0; }}
    body {{
      width: 1280px; height: 640px; overflow: hidden;
      background:
        radial-gradient(circle at 1px 1px, rgba(0,255,102,0.10) 1px, transparent 0) 0 0 / 32px 32px,
        radial-gradient(900px 520px at 86% 12%, rgba(0,255,102,0.16), transparent 70%),
        linear-gradient(135deg, {BG} 0%, #07100c 55%, #050908 100%);
      color: {TEXT};
      font-family: {SANS};
      padding: 70px 80px;
      display: flex; flex-direction: column; justify-content: space-between;
    }}
    .top {{ display: flex; align-items: center; gap: 28px; }}
    .mark {{ width: 132px; height: 132px; }}
    .mark svg {{ width: 132px; height: 132px; display: block; }}
    .name {{ font-family: {SERIF}; font-size: 76px; font-weight: 700; letter-spacing: 8px; line-height: 1; color: {TEXT}; }}
    .tag {{ font-family: {MONO}; font-size: 21px; color: {TEXT_DIM}; letter-spacing: 1px; margin-top: 16px; }}
    .bottom {{ display: flex; align-items: flex-end; justify-content: space-between; gap: 24px; }}
    .desc {{ font-size: 22px; color: {TEXT_DIM}; max-width: 740px; line-height: 1.5; }}
    .publisher {{ display: flex; align-items: center; gap: 12px; border: 1px solid {LINE}; border-radius: 999px; padding: 10px 20px 10px 12px; background: rgba(5,9,8,0.6); }}
    .publisher svg {{ width: 30px; height: 30px; display: block; }}
    .publisher span {{ font-family: {MONO}; font-size: 15px; letter-spacing: 0.8px; color: {ACCENT_2}; white-space: nowrap; }}
    .rule {{ height: 2px; width: 100%; background: linear-gradient(90deg, {ACCENT}, rgba(0,255,102,0)); }}
    </style></head><body>
      <div class="top">
        <div class="mark">{logo}</div>
        <div>
          <div class="name">FRACKTAL</div>
          <div class="tag">INFINITE PROJECTS. FINITE CONTEXT.</div>
        </div>
      </div>
      <div class="rule"></div>
      <div class="bottom">
        <div class="desc">Local-first persistent memory infrastructure for AI agents. Recursive fractal information representation and efficient context retrieval.</div>
        <div class="publisher">{larity}<span>A LARITY LABS PRODUCT</span></div>
      </div>
    </body></html>"""
    with sync_playwright() as p:
        browser = p.chromium.launch()
        page = browser.new_page(viewport={"width": 1280, "height": 640}, device_scale_factor=1)
        page.set_content(html)
        page.wait_for_timeout(150)
        page.screenshot(path=str(out))
        browser.close()


def make_installer_splash(logo_svg: str) -> None:
    """Inno Setup wizard images (164x314 and 55x58 24-bit BMP) in the Larity palette."""
    from PIL import Image, ImageDraw, ImageFont

    def font(names: list[str], size: int):
        for name in names:
            for candidate in (
                f"/usr/share/fonts/truetype/dejavu/{name}",
                f"/usr/share/fonts/dejavu/{name}",
                name,
            ):
                try:
                    return ImageFont.truetype(candidate, size)
                except Exception:
                    continue
        return ImageFont.load_default()

    serif = font(["DejaVuSerif-Bold.ttf", "DejaVuSerif.ttf", "Georgia.ttf"], 24)
    mono = font(["DejaVuSansMono.ttf", "consola.ttf"], 11)
    mono_small = font(["DejaVuSansMono.ttf", "consola.ttf"], 9)

    big = Image.new("RGB", (164, 314), BG)
    draw = ImageDraw.Draw(big)
    # Recursive frames motif.
    for i, inset in enumerate((6, 22, 38, 54)):
        shade = ACCENT if i == 0 else ("#2f8f58" if i == 1 else "#1c4a33")
        draw.rectangle([inset, 36 + inset // 2, 164 - inset, 236 - inset // 2], outline=shade, width=2 if i else 3)
    draw.rectangle([54, 108, 110, 164], fill=ACCENT)
    draw.rectangle([64, 118, 80, 134], fill=TEXT)
    draw.text((16, 250), "FRACKTAL", fill=TEXT, font=serif)
    draw.text((17, 280), "A LARITY LABS PRODUCT", fill=ACCENT, font=mono_small)
    draw.text((17, 294), "Infinite projects. Finite context.", fill=TEXT_DIM, font=mono_small)
    big.save(PACKAGING / "fracktal-wizard.bmp", format="BMP")

    small = Image.new("RGB", (55, 58), BG)
    sdraw = ImageDraw.Draw(small)
    sdraw.rectangle([3, 3, 51, 51], outline=ACCENT, width=2)
    sdraw.rectangle([14, 14, 40, 40], fill=ACCENT)
    sdraw.rectangle([20, 20, 27, 27], fill=BG)
    small.save(PACKAGING / "fracktal-wizard-small.bmp", format="BMP")


def main() -> None:
    from PIL import Image

    BRANDING.mkdir(parents=True, exist_ok=True)
    ASSETS.mkdir(parents=True, exist_ok=True)
    PACKAGING.mkdir(parents=True, exist_ok=True)
    logo = (BRANDING / "fracktal-logo.svg").read_text(encoding="utf-8")
    larity = (BRANDING / "larity-labs-mark.svg").read_text(encoding="utf-8")

    # Favicon: simplified tile with the recursive mark, readable at 16 px.
    favicon = f"""<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 256 256">
  <rect width="256" height="256" rx="56" fill="{BG}"/>
  <rect x="48" y="48" width="160" height="160" rx="20" fill="none" stroke="{ACCENT}" stroke-width="12"/>
  <rect x="68" y="68" width="62" height="62" rx="12" fill="{ACCENT}"/>
  <rect x="72" y="72" width="24" height="24" rx="6" fill="{BG}"/>
  <rect x="142" y="68" width="46" height="46" rx="10" fill="none" stroke="#2f8f58" stroke-width="10"/>
  <rect x="68" y="142" width="46" height="46" rx="10" fill="none" stroke="#1f5a3a" stroke-width="10"/>
  <rect x="142" y="142" width="46" height="46" rx="10" fill="{ACCENT_2}"/>
</svg>
"""
    (ASSETS / "favicon.svg").write_text(favicon, encoding="utf-8")
    shutil.copyfile(BRANDING / "fracktal-logo.svg", ASSETS / "logo.svg")

    for size in (256, 512):
        render_svg(logo, size, size, BRANDING / f"fracktal-icon-{size}.png")

    # Larity Labs corporate mark rasters (distinct from the LARI product glyph).
    for size in (256, 512):
        render_svg(larity, size, size, BRANDING / f"larity-labs-mark-{size}.png")

    # favicon PNG -> multi-size ICO for browsers and Windows shortcuts.
    render_svg(favicon, 256, 256, BRANDING / "favicon-256.png")
    base = Image.open(BRANDING / "fracktal-icon-256.png").convert("RGBA")
    base.save(BRANDING / "fracktal-icon.ico", sizes=[(16, 16), (24, 24), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)])
    ico = Image.open(BRANDING / "fracktal-icon-256.png").convert("RGBA")
    ico.save(ASSETS / "favicon.ico", sizes=[(16, 16), (32, 32), (48, 48), (64, 64)])
    (BRANDING / "favicon-256.png").unlink(missing_ok=True)

    make_installer_splash(logo)
    render_social(BRANDING / "fracktal-social-preview.png")
    print("Brand assets generated in", BRANDING)


if __name__ == "__main__":
    main()
