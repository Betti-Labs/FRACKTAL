# Fracktal — Product Description

**Fracktal — Infinite projects. Finite context.**
*A Larity Labs product.*

**Category:** Local-first persistent memory infrastructure for AI agents.

**Research foundation:** Recursive fractal information representation and
efficient context retrieval.

## Short description (one paragraph)

Fracktal is local-first persistent memory infrastructure for AI agents. It
keeps project knowledge in one local SQLite database, gives agents a compact,
token-bounded working-set pack at session start, and saves a recoverable
checkpoint at session end. Decisions, constraints, failed approaches and
unfinished tasks survive across sessions and across agents. Fracktal does not
need a cloud account, a subscription, telemetry or Docker. One local file, on
your machine.

## What it solves

Agents forget the project between sessions. They re-read the same files,
repeat failed approaches and lose the reason behind past decisions. Fracktal
stores that knowledge once and retrieves only the part that fits the context
budget, with evidence IDs and SHA-256 integrity checks.

## Key features

- Persistent local memory for AI coding agents, shared across agents.
- Session continuity: `session_start` / `session_end` MCP tools and automatic
  hooks for Claude Code, Codex and Cursor. Freebuff and generic MCP clients
  use the MCP tools plus `AGENTS.md` instructions and the Freebuff skill.
- Token-bounded context with evidence references and exact expansion.
- Memory lifecycle: decisions, constraints, failed approaches, verified facts,
  open tasks, questions; duplicates, contradictions, stale items; archive and
  restore; retention that never silently deletes.
- Fracktal Desktop: offline local management UI with token auth.
- Safe onboarding wizard for existing projects (dry run before import).
- Background fractal compaction that never blocks normal writes.
- Backup, restore, export, import and schema upgrade with pre-upgrade backups.

## Positioning

Fracktal is developer infrastructure, not a chatbot and not a cloud memory
service. It is for developers and teams who run AI agents daily on real
projects and want the project memory to stay private, local and durable.

## Honest limits in the 0.1.0-beta.2 private beta

- Real-agent task-completion and token-savings measurements are not complete.
  Context-size reduction is estimated (for example 17,786 estimated tokens of
  full history become a 799-token `build_context` pack in the validation
  workload); that is not a measured agent token saving.
- Windows standalone builds are unsigned. SmartScreen may show a warning.
- No cloud sync, accounts, payments or telemetry are planned for the beta.
- Repository transfer to the Larity Labs GitHub organization is pending; see
  `repository_transfer.md`.

## Technical and integration names

The Python package and MCP integration remain `fracktal-mcp` / `fracktal`. The
CLI command is `fracktal`. The MCP server name in client configs is
`fracktal`. The consumer product name is **Fracktal**.
