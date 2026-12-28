# Release Notes — Fracktal 0.1.0-beta.1 (Private Beta)

**Fracktal — Infinite projects. Finite context.**
**A Larity Labs product.**

Release date: 2026-12-28. Python package version: `0.1.0b1`.
Branch: `freebuff/f9c4d2fb99edf1fb7950a9fe` (not merged to `main`).
Repository license: MIT (unchanged).

## Phase 14 — Larity Labs rebrand and beta qualification

- **Official product identity**: Fracktal is now a Larity Labs product
  (developer and publisher), with tagline "Infinite projects. Finite context.",
  category "Local-first persistent memory infrastructure for AI agents".
  Fracktal MCP remains the technical package and integration name.
- **Visual identity**: new recursive geometric mark, wordmark, Windows `.ico`,
  PNG icons, desktop favicon and 1280×640 GitHub social preview in `branding/`.
  Desktop shows "A Larity Labs product" and a Settings → About card.
- **Brand migration**: package metadata (author/maintainer Larity Labs, beta
  classifier), installer, scripts, docs, release manifest, GitHub issue/PR
  templates, NOTICE and SECURITY policy. `LICENSE`, the FRSOE paper's historical
  attribution, contributor credits and Git history are preserved.
- **Repository transfer**: destination verified as the `laritylabs` GitHub
  organization; transfer is pending admin authorization. Exact steps are in
  `repository_transfer.md`. Repository URLs stay on `Betti-Labs/FRACKTAL`
  until the transfer is confirmed.
- **Reliability**: root cause of the intermittent Phase 13 CI test failure
  fixed. `compact_project` computed current inline bytes *after* encoding, so a
  losing concurrent compaction could misreport the compare-and-swap conflict as
  "archive is not smaller than inline storage". It now uses the same snapshot
  as the archive. Also hardened: duplicate background job start for one
  project returns the active job; cancel cannot be overwritten by a late worker
  update; worker status updates are guarded. New deterministic regression plus
  randomized stress tests.
- **Performance**: batched record retrieval in the fractal context builder
  (one query instead of one connection per record), no preview decode for
  context listing, single-connection working-state queries and one transaction
  for session-start metrics. Measured on the 174-event validation workload:
  `build_fractal_context` median 198.9 → 35.8 ms (p95 506.1 → 56.2 ms);
  `session_start` with query median 101.4 → 35.3 ms (p95 218.0 → 71.1 ms).
  Raw data: `interactive_perf_results.json`.
- **Windows standalone distribution**: Windows CI builds `fracktal.exe`
  (PyInstaller, icon, version resource, bundled desktop assets, frozen hook/MCP
  routing), an Inno Setup installer with Start menu shortcuts and clean
  uninstall, and a portable zip, then smoke-tests the exe and a silent
  install/uninstall. Unsigned; SmartScreen warning documented.
- **Onboarding wizard**: `fracktal onboard` walks install check → project →
  agent → optional docs import (dry run first) → connect → MCP handshake
  verification → next steps. Start menu shortcut launches it. Non-interactive
  `--yes` mode for scripts.
- **Freebuff integration**: MCP config, `AGENTS.md` instructions and a
  `fracktal-memory` skill (`agent_packs/freebuff/`). No invented hooks.
- **Real-agent qualification**: not run here (no agent apps or model in the
  build VM). Automated runner for the developer's Windows PC:
  `scripts/qualify_windows.ps1`; status in `real_agent_qualification.md`.

## Highlights (Phase 13 beta core)

- **Automatic session continuity**: `session_start` / `session_end` MCP tools,
  plus real session-start and session-end hooks for Claude Code, Codex and
  Cursor. Hooks inject a working-set pack and save a recovery checkpoint if the
  agent did not. Freebuff has no usable session hooks today; it gets MCP tools
  and `AGENTS.md` instructions instead.
- **One-command install and agent setup**: `fracktal setup`, `fracktal connect`,
  `fracktal disconnect`, `fracktal test-connection`, `fracktal diagnostics`,
  `fracktal upgrade`. Config writes create backups and preserve unrelated
  settings. Windows PowerShell and Linux shell scripts included.
- **Fracktal Desktop**: a local, offline management app (dark charcoal UI,
  local web server, no Electron, no external assets). Dashboard, project
  explorer with checkpoint restore, memory explorer with search/filter/edit/
  archive/delete/export/import, agent connections, measured-only analytics,
  settings, backups and retention. Loopback only, per-run token auth, CSRF
  header, CSP.
- **Memory lifecycle**: importance heuristic, exact and near-duplicate
  detection, active/archived states, superseded decisions, contradiction
  candidates, stale information detection, memory types that separate verified
  facts from assumptions, ideas, questions, plans and failed approaches,
  retention that only archives, audit log, JSON export/import with SHA-256
  verification.
- **Background compaction**: fractal compaction runs in a separate worker
  process with job progress, cancellation, interruption recovery and an audit
  record. Normal writes continue while it runs.
- **Safe onboarding for existing projects**: Markdown/text import split by
  heading, provenance metadata, duplicate detection, dry-run, size and folder
  limits.
- **Expanded agent evaluation suite**: 24 scenarios (13 calibration, 11
  held-out) across 10 categories, conditions A–F, real tokenizer when
  available, overhead accounting for memory writes, retrieval and expansion,
  repeated-mistake and recovery-accuracy checks, two-agent handoff. **No real
  LLM was available here, so no agent performance numbers are claimed.**
- **AIWG remains optional**: import/status/export and `aiwg_sync` unchanged;
  Fracktal works fully without AIWG.

## Fixes

- Windows CI validation harness failed because the RAM probe imported the
  POSIX-only `resource` module. The probe now uses a portable peak-RSS helper
  (resource on POSIX, GetProcessMemoryInfo on Windows).
- Fracktal session packs wrap stored content in `<memory>` tags, escape tag
  breakouts and label all retrieved content as untrusted data.

## Upgrade notes

- Version changed from internal 2.1.0 to `0.1.0-beta.1` for the beta line.
- Database schema upgrades automatically: new `events` columns (`memory_type`,
  `importance`, `status`, `updated_at`) and new tables (`maintenance_jobs`,
  `audit_log`, `context_stats`). Old records become active `note` records.
  `fracktal upgrade` or `setup` creates a pre-upgrade backup first.
- Existing CLI commands (`init`, `doctor`, `compact`, `migrate`, `aiwg`),
  MCP tools, data format and all 81 previous tests are preserved (now 124
  passing, 1 optional skip in the local environment).
- The FRK3 fractal codec and all Phase 6–12 benchmark artifacts are untouched.

## Known gaps (see `known_limitations.md`)

- Real LLM agent evaluation not run (no model in the build environment).
- Windows CI verified; physical Windows desktop and agent apps not exercised.
- Standalone executable spec present but not built here.
- Freebuff automatic session hooks are not supported by that client.

---

*Fracktal is a Larity Labs product. Infinite projects. Finite context.*
