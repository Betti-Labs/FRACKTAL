# Compatibility Matrix — Fracktal 0.1.0-beta.3 (Phase 18B)

This matrix separates **documented/implemented**, **configuration generated**,
**connection/tool invocation tested**, **live client observed** and
**unsupported/unavailable**. A generated configuration file is never reported
as a verified live connection.

## Platforms and install types

| Platform | Install type | Status | Notes |
| --- | --- | --- | --- |
| Windows 10/11 x64 | Standalone executable (portable zip) | Built and smoke-tested in Windows CI | Unsigned: SmartScreen warning expected. |
| Windows 10/11 x64 | Inno Setup installer (`Fracktal-Setup-0.1.0-beta.3.exe`) | Built and silent install/uninstall tested in Windows CI | Keep memory data across upgrades and uninstall. |
| Windows 10/11 x64 | Python 3.11 / 3.12 / 3.13 wheel or source | Full test suite in Windows CI; targeted Phase 18B tests passed locally on Python 3.13.2 | Local host lacks optional `mcp`, `brotli` and plotly packages. |
| Linux x64 | Wheel, sdist, `scripts/install.sh`, portable Linux tar.gz | Built locally; full test suite in Ubuntu CI | No Linux standalone binary in this beta. |
| macOS | Not supported or tested in the beta | Not verified | Should work from source in principle. |

Local Phase 18B wheel/sdist/Linux package checksums are in `dist/SHA256SUMS.txt`
and `dist/release_manifest.json`. Windows executable/installer/portable checksums
are produced by the Windows CI job.

## Agent and creative-tool compatibility

| Client | Discovery / version | Automatic config | MCP registration | Instructions | Lifecycle hooks | Skills | Highest verified level here |
| --- | --- | --- | --- | --- | --- | --- | --- |
| OpenAI Codex CLI | Executable + `~/.codex` + project config | Yes (preview/confirm, backup, idempotent, reversible) | `.codex/config.toml` `[mcp_servers.fracktal]` + env subtable | `AGENTS.md` block | `.codex/hooks.json` SessionStart/SessionEnd | Not installed | **Config generated + hook/unit tests**; live Codex CLI not installed on this host, so no live tool invocation verified |
| Anthropic Claude Code | Executable + `~/.claude` | Yes | `.mcp.json` `mcpServers.fracktal` | `CLAUDE.md` block | `.claude/settings.json` SessionStart/SessionEnd | Not installed | **Config generated + existing hook tests**; live Claude Code not installed here |
| Freebuff | Executable or Freebuff-specific config marker (`.freebuff`, `.codebuff`, `.agents/mcp.json`) | Yes | `.agents/mcp.json` `mcpServers.fracktal` | `AGENTS.md` block | Not available through this adapter (only Pre/PostToolUse exist in the client; no SessionStart/SessionEnd claimed) | Not installed | **Config generated + MCP handshake tested in CI**; current Freebuff session is not connected to Fracktal MCP automatically |
| Cursor | Executable + `~/.cursor` | Yes | `.cursor/mcp.json` | `.cursor/rules/fracktal.mdc` | `.cursor/hooks.json` | Not installed | **Config generated + existing hook tests**; live Cursor not installed here |
| AIWG | Installed CLI + version detection | Yes, limited to `.aiwg/fracktal/` | Explicit MCP tools available to the agent; no AIWG config rewrite | Root `AIWG.md` / `WORKSPACE.md` imported read-only with provenance | No AIWG hook API assumed; explicit calls/artifact sync only | Not installed | **Artifact sync + working-set export + real AIWG 2026.11.0 tested**; latest online release not checked in this offline environment |
| Muse | Executable / config dirs checked | No automatic config | No supported connector found | Creative intelligence available via Fracktal CLI/MCP only | Not claimed | No | **Unsupported connector; scripted creative workflow through Fracktal APIs only** (no live Muse integration) |
| Gemini CLI | Executable / `~/.gemini` | No | Generic entry; format not written automatically | No | Not verified | No | **Discovery only**; format unverified |
| OpenCode | Executable / config dirs | No | Generic entry | No | Not verified | No | **Discovery only** |
| Cline | Executable / `~/.cline` | No | Generic entry | No | Not verified | No | **Discovery only** |
| Roo Code | Executable / `~/.roo` | No | Generic entry | No | Not verified | No | **Discovery only** |
| Continue | Executable / `~/.continue` | No | Generic entry | No | Not verified | No | **Discovery only** |
| GitHub Copilot / VS Code agent | Executable / VS Code config dir | No | Generic entry | No | Not verified | No | **Discovery only** |
| Generic MCP client | No installation required | Yes (instructions file; MCP entry returned/reported) | Client supplies its own `mcpServers` entry using `fracktal serve-mcp` or `python -m mcp_server.server` | `FRACKTAL_AGENT_INSTRUCTIONS.md` | Depends on client | No | **Entry/instructions generated + MCP SDK stdio handshake test in CI** |
| Custom agent | API / MCP | No automatic config | Caller uses Fracktal MCP, CLI or Python API | Caller-controlled | Caller-controlled | No | **API integration available** |

## AIWG compatibility matrix

| AIWG mechanism | Fracktal support | How | Limit / upstream need |
| --- | --- | --- | --- |
| Project initialization (`.aiwg/`) | Supported | Discover `.aiwg/`; never creates/modifies `aiwg.config` | Fracktal does not run `aiwg init` unless the user does |
| Requirements, architecture, plans, constraints, acceptance criteria, test evidence, risks, reviews, handoffs, traceability, release docs in `.aiwg/` | Supported | Incremental artifact import with stable path, SHA-256, provenance, owner metadata | Markdown/JSON/YAML/text files up to 5 MB; binary artifacts ignored |
| Root `AIWG.md` and `WORKSPACE.md` | Supported | Read-only import as `project-root/...` with provenance and ownership metadata | AIWG/project remains authoritative; Fracktal never edits these files |
| Modified / deleted / renamed artifacts | Supported | `status` reports `changed`, `new`, `deleted`, `renamed`; import re-records changed/new content | Rename detection pairs old missing path with a new path of identical SHA-256 |
| Superseded decisions / conflicting records | Partial | History remains append-only; searchable with source provenance | Fracktal does not rewrite AIWG governance state or auto-resolve governance conflicts |
| Agent roles, workflow stages, approvals | Not duplicated | AIWG remains workflow owner | Upstream hook/skill integration would need AIWG cooperation; not claimed |
| Working-set export to AIWG | Supported | Writes only `.aiwg/fracktal/working-set.md` and `integration.json` | Removal deletes only Fracktal-owned files under `.aiwg/fracktal/`; foreign files kept |
| Lifecycle event hooks inside AIWG | Unsupported by this adapter | Use explicit MCP/CLI calls or agent instructions | Upstream proposal would be required; no official partnership or endorsement is claimed |

## Automatic versus explicit lifecycle

| Lifecycle capability | Automatic mechanism | Explicit fallback |
| --- | --- | --- |
| Session start intelligence | Hooks for Claude Code, Codex, Cursor when the client executes hook files | `begin_task` / `restore_session` MCP tools or `fracktal lifecycle begin-task` |
| Pre-implementation assessment | None automatic; advisory MCP/CLI call | `assess_work` / `fracktal lifecycle assess-work` |
| Evidence capture | None automatically recorded unless the client/agent calls a tool | `record_outcome` / `convergence verify` |
| Change impact and verification plan | None automatic; deterministic on request | `assess_change_impact`, `recommend_verification` |
| Completion assessment | None automatic | `assess_completion` / `fracktal lifecycle assess-completion` |
| Session end handoff | Hooks for Claude Code, Codex, Cursor only | `create_handoff` / `session_end` |
| Freebuff / generic / additional clients | Not automatic | Explicit MCP or CLI lifecycle calls |
| AIWG | Artifact sync on integration/import command | Explicit commands/API |

## Feature support

| Feature | Windows | Linux | Notes |
| --- | --- | --- | --- |
| Local SQLite WAL store, schema v7 | Yes | Yes | Phase 18B adds no schema version bump; existing v7 databases open unchanged |
| Convergence engine + context compiler | Yes | Yes | Context cache keyed by database write generation |
| Universal integration layer (`fracktal integrate ...`) | Yes | Yes | Discovery, preview, confirmation, backup, idempotent config, doctor, repair, reversible removal |
| Desktop Integration Center + Convergence Center | Yes | Yes | Added Integration Center and enhanced existing 7-tab Convergence Center |
| Consolidated lifecycle contract | Yes | Yes | 8 MCP tools + CLI `fracktal lifecycle` + Python functions |
| Project identity | Yes | Yes | Git remote/common-dir + root commit; explicit mappings; optional branch isolation |
| Physical qualification scripts | Prepared | Prepared | Results require access to CyberGeek/KAMRUI; none claimed from CI |
