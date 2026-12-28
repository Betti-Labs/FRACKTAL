# Release Notes — Fracktal 0.1.0-beta.1 (Private Beta)

**Fracktal — Infinite projects. Finite context.**

Release date: 2026-12-28. Python package version: `0.1.0b1`.
Branch: `freebuff/f9c4d2fb99edf1fb7950a9fe` (not merged to `main`).
Repository license: MIT (unchanged).

## Highlights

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
