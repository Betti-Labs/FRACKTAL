# Fracktal Product Identity and Brand Guide

Fracktal is a Larity Labs product.

| Field | Value |
| --- | --- |
| Product name | Fracktal |
| Developer and publisher | Larity Labs |
| Tagline | Infinite projects. Finite context. |
| Category | Local-first persistent memory infrastructure for AI agents |
| Research foundation | Recursive fractal information representation and efficient context retrieval |
| Technical package and integration name | Fracktal MCP (`fracktal-mcp`) |

The consumer-facing product name is **Fracktal**. Internal Python packages
(`fracktal`, `mcp_server`), the `fracktal` CLI command, the MCP server name
`fracktal` and the wheel name `fracktal_mcp` stay unchanged so existing MCP
configurations do not break.

## Visual direction

- Modern developer infrastructure.
- Black and charcoal surfaces (`#0b0d11`, `#090b0e`, `#111a25`).
- Restrained cool-blue accents (`#5aa9ff`, `#7cc4ff`, `#3b7fd4`).
- Clean typography; system fonts only, no external font downloads.
- Recursive geometric mark: an outer context frame with four cells, where the
  active cell recursively contains a smaller four-cell frame and a seed.
- No neon, no AI brain imagery, no crowns, no pink or purple.

The mark reads as recursively reusable information: one frame contains four
smaller frames, and one of those continues the recursion.

## Asset inventory

| Asset | Path | Use |
| --- | --- | --- |
| Canonical mark | `branding/fracktal-logo.svg` | Docs, desktop sidebar, source for all raster sizes |
| Wordmark | `branding/fracktal-wordmark.svg` | README, slides, press |
| Windows / app icon | `branding/fracktal-icon.ico` | Executable, installer, Start menu shortcut |
| PNG icons | `branding/fracktal-icon-256.png`, `branding/fracktal-icon-512.png` | Store listings, docs |
| Social preview | `branding/fracktal-social-preview.png` (1280×640) | GitHub repository social preview |
| Desktop mark | `fracktal/desktop_assets/logo.svg` | Desktop UI (offline asset) |
| Favicon | `fracktal/desktop_assets/favicon.svg`, `fracktal/desktop_assets/favicon.ico` | Browser tab, desktop shell |

Regenerate raster assets (development only; needs Pillow and Playwright with
Chromium):

```bash
python scripts/generate_brand_assets.py
```

All desktop assets are local files. The desktop UI makes no external network
calls and the test suite checks that CSS/JS contain no external URLs.

## In-product attribution

- Desktop window title: `Fracktal Desktop — A Larity Labs product`.
- Sidebar: `FRACKTAL`, tagline, and `A LARITY LABS PRODUCT`.
- Settings → About: product, publisher, category, version, package name,
  research foundation, privacy and license.
- Installer and Start menu shortcut: `Fracktal` (publisher `Larity Labs`).
- CLI startup banner (Windows installer output) and `fracktal --help` keep
  the technical command name `fracktal`.

## Historical attribution

Fracktal and the FRSOE research paper were originally published under Betti
Labs by Gregory Betti. Preserve:

- `LICENSE` (MIT, Copyright (c) 2024 Gregory Betti - Betti Labs) unchanged.
- `FRSOE_Paper_BettiLabs.md` filename, author and historic affiliation, with a
  note that Fracktal is now a Larity Labs product.
- Contributor credits and Git history.
- `NOTICE` records the product transition.

## Repository metadata after transfer

The repository description, social preview and topics are set in GitHub
settings. Use after the transfer to the Larity Labs organization:

- Description: `Fracktal — local-first persistent memory infrastructure for AI
  agents. Infinite projects. Finite context. A Larity Labs product.`
- Topics: `fracktal`, `mcp`, `agent-memory`, `local-first`, `sqlite`,
  `context-engineering`, `ai-infrastructure`, `larity-labs`.
- Social preview: upload `branding/fracktal-social-preview.png`.
- Website: `https://github.com/laritylabs/FRACKTAL`.
