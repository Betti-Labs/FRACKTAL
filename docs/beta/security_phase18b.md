# Security and Correctness Review — Phase 18B

Scope: changes after verified Phase 18 head `52c9697` through Phase 18B
feature commit `5f157d0`. This is an internal review plus a separate read-only
agent review; it is not an external audit or certification.

## What changed

- New universal integration layer (`fracktal/integrations.py`) wrapping the
  existing onboarding writers, AIWG adapter and read-only discovery.
- New project identity resolver (`fracktal/identity.py`) and optional branch
  isolation.
- New consolidated lifecycle contract (`fracktal/lifecycle_contract.py`) with
  8 MCP tools and CLI actions.
- AIWG root instruction import (`AIWG.md`, `WORKSPACE.md`) and rename/delete
  status.
- Convergence changes: acceptance-criteria drift invalidation, documentation-only
  vs config-file fallback classification, intervention severity and cooldown
  suppression, superseded-evidence plan fix, generation-scoped context cache.
- Desktop Integration Center, Convergence Center additions and routes.
- Codex TOML cleanup fix and dry-run AIWG disconnect fix.
- New tests, benchmarks, demo seeder and screenshot capture script.

## Security properties preserved

- **Local-first**: no telemetry, no cloud account, no mandatory external model
  call. New code makes no network calls.
- **Untrusted stored content**: imported AIWG files, memories and timeline text
  remain data rendered as text by the desktop UI. They are not executed and do
  not override current user instructions.
- **Explicit confirmation**: `fracktal integrate all`, `repair` and client
  writes require `--yes` / `confirm=true`; without it they return a preview.
  Desktop connect/repair requires explicit user click and a valid CSRF token.
- **Scoped writes**: Fracktal writes only its own config entries/blocks,
  `.aiwg/fracktal/*`, instruction blocks delimited by `FRACKTAL:BEGIN/END`, and
  backs up existing files before modification. Unrelated settings are preserved.
- **Reversible removal**: removal strips only Fracktal entries/blocks; foreign
  files under `.aiwg/fracktal/` and AIWG-owned config remain.
- **Unverified formats are not guessed**: Gemini CLI, OpenCode, Cline, Roo,
  Continue, Copilot/VS Code and Muse are discovery-only or manual/generic entry.
  No automatic write is attempted without verified format support.
- **No false connected claims**: discovery/status separate installed, configured,
  reachable and tool-invocation-verified. Diagnostics report `not verified` until
  an actual MCP probe succeeds; AIWG diagnostics no longer hardcode success.
- **Cross-project isolation**: project ids scope all convergence records;
  explicit mappings are user-controlled. Desktop rejects a supplied project id
  that conflicts with an existing mapping for the same directory.
- **Branch isolation**: `identity.isolate_branches` / `--isolate-branch` /
  `project_dir` lifecycle scope uses `<project>::<branch>` so experimental work
  cannot invalidate stable-branch evidence. Default remains shared for
  backward compatibility; it is opt-in and documented.
- **False completion protection**: evidence cannot self-declare verified state
  without passing current evidence; acceptance-criteria drift requires
  revalidation; lifecycle idempotency never hides changed inputs; completion is
  advisory only and human authority remains final.
- **Intervention safety**: loop findings stay advisory, never block work; overrides
  require recorded notes for long suppression (default 24 h without note, 7 days
  with override note, configurable).

## Defects found in independent review and fixed

A separate read-only agent session restored the Fracktal self-use handoff and
reviewed the changes. Findings fixed before finalizing:

1. **High — idempotency hid changed inputs**: default key ignored files/deps/
   config/environment/criteria/revision, and reused explicit keys could return
   stale evidence. Fixed: payload hash includes effective inputs and criteria;
   dedupe only matches identical payload and non-invalidated evidence; changed
   inputs record new evidence. Regression test added.
2. **High — branch isolation not wired**: fixed with `scoped_project_id`,
   lifecycle CLI `--project-dir/--isolate-branch`, MCP parameters, hook config
   `identity.isolate_branches`/`FRACKTAL_ISOLATE_BRANCH`, and a regression test
   proving stable evidence survives a branch snapshot.
3. **Medium/High — root `.txt` treated as documentation**: `requirements.txt`
   and `constraints.txt` could bypass conservative fallback. Fixed: `.txt` is
   documentation only under docs dirs or named README/LICENSE/CHANGELOG/NOTICE/
   AUTHORS. Regression test added.
4. **Medium — AIWG dry-run disconnect removed files**: fixed; dry run now returns
   planned paths and removes nothing. Regression test added.
5. **Medium — AIWG diagnostics hardcoded success**: artifact sync, root
   instruction sync and manifest ownership checks now inspect real manifest and
   artifact status.
6. **Medium — substring `fracktal` marked config as configured**: now parses
   JSON `mcpServers.fracktal`, codex `[mcp_servers.fracktal]`, `FRACKTAL:BEGIN`
   instruction block, hook marker, or enabled AIWG manifest. Regression test added.
7. **Low/Medium — hardcoded host notes and ambiguous Freebuff detection**: notes
   are neutral; Freebuff detection requires a Freebuff-specific marker or
   `.agents/mcp.json`.
8. **Low/Medium — missing path validation/mapping**: integration writes now
   validate the directory and register project mapping after confirmed writes;
   desktop rejects conflicting mappings; AIWG/desktop calls reuse this.
9. **Low/Medium — non-verification outcomes**: decisions now enter the decisions
   table and are idempotent; failed approaches and notes are idempotent.
10. **Low — cross-agent working set checkpoint**: restore_session now includes
    the latest checkpoint even when created by another agent id.

## Residual risks and limits

- Config writers depend on the current configuration formats of Codex, Claude
  Code, Cursor and Freebuff; a future client update could change them. Live
  clients were not installed here for end-to-end verification.
- Hook file semantics depend on the client trusting/executing project hooks.
- AIWG rename detection uses identical content hashes; modified+renamed files
  appear as delete + new.
- Synthetic evaluation corpora achieve perfect scores on their own generator;
  this does not prove field precision against arbitrary real conversations.
- The optional background predictive prefetch is disabled by default; the
  in-process simulation showed 0.5 prediction accuracy with wasted preparation.
- Real Muse/Voclip/Vex integration, physical hardware qualification, and
  controlled A/B/C/D real-agent experiments remain unverified.
- No external penetration test or audit was performed.
