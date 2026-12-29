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

## Official Larity Labs visual language (Phase 16)

The identity follows the Larity Labs website (`https://whatslari.com/`):
minimalist hacker meets independent scientific research laboratory.

| Token | Value | Use |
| --- | --- | --- |
| Primary background | `#050908` | App background, tiles, installer wizard |
| Primary accent | `#00FF66` | Active states, primary buttons, graphs, marks, focus rings |
| Primary text | `#F0F0E6` | Body and headings |
| Border | `#344039` | Panels, inputs, dividers, secondary strokes |
| Panel tints | `#0a120f`, `#0d1713`, `#12221b` | Cards, tables, hover |
| Muted text | `#7c887f`, `#a9b2a4` | Labels, metadata, hints |
| Status | amber `#e3b455`, red `#ff7f6e`, green `#35e58a` | Warnings, failures, verified states |

Typography (system fonts only, no external downloads):

- **Interface**: Aptos, then Segoe UI Variable / Segoe UI, then system UI.
- **Editorial headings**: Georgia (page titles, hero headline, section titles,
  modal titles).
- **Technical labels, metrics, IDs and terminal output**: Cascadia Code, then
  Cascadia Mono / Consolas / ui-monospace.

The earlier blue-centric identity (`#4da3ff`, `#5aa9ff` and related values) is
removed from the desktop stylesheet and brand artwork. No pink, purple, neon
glow or AI-brain imagery is used. Animations are short and are disabled under
`prefers-reduced-motion`.

## Marks

- **Fracktal mark** (`branding/fracktal-logo.svg`): an outer context frame with
  four cells, where the active cell recursively contains a smaller four-cell
  frame and a seed. This recursive geometric identity is preserved from earlier
  phases and recoloured to the Larity Labs accent.
- **Larity Labs corporate mark** (`branding/larity-labs-mark.svg`): nested open
  frames resolving into a recursive "L" with a seed square. It is the corporate
  publisher mark and is **not** the LARI product glyph. It appears in the social
  preview and packaging artwork.
- **Fracktal wordmark** (`branding/fracktal-wordmark.svg`): Georgia wordmark,
  Cascadia Code tagline and `A LARITY LABS PRODUCT` line.

## Asset inventory

| Asset | Path | Use |
| --- | --- | --- |
| Canonical mark | `branding/fracktal-logo.svg` | Docs, desktop sidebar, source for all raster sizes |
| Wordmark | `branding/fracktal-wordmark.svg` | README, slides, press |
| Larity Labs corporate mark | `branding/larity-labs-mark.svg` | Publisher attribution; PNG 256/512 alongside |
| Windows / app icon | `branding/fracktal-icon.ico` | Executable, installer, Start menu shortcut |
| PNG icons | `branding/fracktal-icon-256.png`, `branding/fracktal-icon-512.png` | Store listings, docs |
| Social preview | `branding/fracktal-social-preview.png` (1280×640) | GitHub repository social preview |
| Installer wizard | `packaging/fracktal-wizard.bmp`, `packaging/fracktal-wizard-small.bmp` | Inno Setup wizard images |
| Desktop mark | `fracktal/desktop_assets/logo.svg` | Desktop UI (offline asset) |
| Favicon | `fracktal/desktop_assets/favicon.svg`, `fracktal/desktop_assets/favicon.ico` | Browser tab, desktop shell |

Regenerate all artwork deterministically (development only; needs Pillow and
Playwright with Chromium):

```bash
python scripts/generate_brand_assets.py
```

All desktop assets are local files. The desktop UI makes no external network
calls and the test suite checks that CSS/JS contain no external URLs.

## In-product attribution

- Desktop window title: `Fracktal — Intelligence Command Center · A Larity Labs product`.
- Sidebar: `FRACKTAL` (editorial serif), tagline, and `A LARITY LABS PRODUCT`.
- Settings → About: product, publisher, category, version, package name,
  research foundation, privacy and license.
- Installer and Start menu shortcut: `Fracktal` (publisher `Larity Labs`).
- CLI startup banner and `fracktal --help` keep the technical command name
  `fracktal`.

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
- Website: `https://github.com/LarityLabs/FRACKTAL`.
