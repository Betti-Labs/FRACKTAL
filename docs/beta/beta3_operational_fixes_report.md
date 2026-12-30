# FRACKTAL beta.3 operational fixes report

Date: 2026-12-30
Branch: `freebuff/fracktal-mcp-production-revival-plan` (base `b186bff8bf917c8502e3f9ed51aaea2e08b934af`)
Code/build commit: `c49a50dfe7206087a84f840d16b1eca8d0558b33`

This work fixes the four defects from the beta.3 deployment trial. It is not Phase 19. No permissions, sandboxing, tool approvals, credentials or global agent configurations were bypassed or changed.

## What changed

1. **Client onboarding and approval**
   - `fracktal.integrations` now reports `mcp_launch_preflight`, `approval_status`, `approval`, `launch_preflight` and `next_steps` in `integrate doctor`.
   - Preflight resolves the actual command (avoids WindowsApps aliases), flags `.cmd`/`.bat` shims and reports OS error 5 guidance: permission/sandbox, ACL, antivirus, alias. It never tells the user to disable approvals.
   - Claude Code project-only approval writes `mcp__fracktal` to `.claude/settings.json` and `fracktal` to `.claude/settings.local.json enabledMcpjsonServers` only after explicit confirmation (`fracktal integrate approve --clients claude_code --yes`). Without `--yes`, it is a dry-run preview.
   - Codex, Freebuff, Cursor and generic clients return `requires_user_action` instructions only. AIWG marks approval as not required. No global config is written.
   - `verified_end_to_end` still requires the client application, its configuration and actual client-observed activity for the project. A generic MCP probe is not client evidence.

2. **Blocker identity and evidence-based resolution**
   - Schema v8 adds `blockers` and `blocker_events`.
   - Blockers keep id, text, scope, opened/resolved/superseded state and immutable events.
   - `resolve_blocker` requires a reason and current valid evidence matching the blocker scope; new checkpoints alone do not resolve a blocker.
   - Resolved blockers leave the active list and mission active list, but rows and history stay. The restore/context output shows resolved blockers with their resolution reason and evidence ids.
   - Transfer bundles carry blocker rows and events with id/evidence remapping; repeated import stays idempotent.

3. **Digest validation and corrections**
   - Accept only 64 hexadecimal characters, optionally with a `sha256:` prefix. Stored values are normalized to lowercase 64 hex.
   - Malformed length, whitespace, non-hex and wrong prefix are rejected with `ValueError` before state change at storage, CLI and MCP boundaries.
   - CLI returns JSON error and exit 2; MCP returns `{"ok": false, "error": ..., "changed_state": false}`.
   - `correct_verification` / `fracktal convergence correct-verify` / MCP `convergence_correct` preserve history: original evidence is invalidated with a reason and replacement evidence is appended.
   - Syntax validation is not a proof that bytes match a digest.

4. **Actionable evidence on restore**
   - `current_evidence_refs()` exposes compact refs: evidence id, capability, test name, result, verification status, validity reason, timestamps, source revision, inputs SHA-256, files, dependencies, config, environment, acceptance criteria, provenance, scope flags and retrieval action.
   - Scope flags distinguish software vs hardware, fresh vs seeded/historical, and changed inputs set `invalidated` plus `requires_recheck` / `RECHECK REQUIRED`.
   - `restore_session` returns top-level `current_evidence`, `evidence_retrieval`, `requires_recheck`, `blockers {active,resolved,unresolved}`, `acceptance_criteria`, `scope_notes`.
   - Budget trimming keeps objective, milestone, task, acceptance criteria and blockers first. If evidence is omitted for budget, an explicit omitted flag and retrieval references remain.

## Before and after (fixtures)

Command: `python scripts/repro_beta3_operational.py` (before) and `python scripts/repro_beta3_operational.py --expect-fixed` (after).

| Issue | Before | After |
| --- | --- | --- |
| 1 client onboarding | doctor checks had no `mcp_launch_preflight`, `approval_status` or `next_steps`; `verified_end_to_end=false` | all three checks/fields present, project approval preview/apply and client instructions available; `verified_end_to_end=false` unless actual client activity exists |
| 2 stale blockers | no resolve/history API; active blocker stayed active after new checkpoint and matching evidence | resolve/history API present; checkpoint alone keeps blockers active; matching evidence resolves matching scope; unrelated blocker remains; false resolution rejected |
| 3 malformed digest | `abc123 def456` accepted and evidence marked verified | rejected with `ValueError` before state change; correction/history APIs present |
| 4 restore evidence | no `current_evidence` key; inputs hash absent; 111/500 tokens | `current_evidence` present with hash/location/timestamps; 157/500 tokens in fixture |

## Packaged Windows artifact verification

CI run: `52697114234` on code commit `c49a50dfe7206087a84f840d16b1eca8d0558b33`
Jobs: all five success. Tests: Windows 3.11/3.12 `262 passed, 1 skipped`; Ubuntu 3.11/3.12 `261 passed, 2 skipped`; Windows standalone build (exe + installer) success.

Artifact: `fracktal-windows-standalone` from run `52697114234`.

```
53373ce57d6f1b3a097ef46ac1d768a2bdd57d1f0728a095568212d90b9f945d  fracktal.exe
20e3e6806309e02161fa53f020bb781097fb614d2d0cb3aa579512a94433a712  Fracktal-Setup-0.1.0-beta.3.exe
c86b2720a049247dd9cd9085d3745f59fd2557ff8c5b52df03614eb7e6f83582  Fracktal-0.1.0-beta.3-windows-x64-portable.zip
```

Local `sha256sum` of the downloaded files matched `dist/SHA256SUMS-windows.txt` and `release_manifest.json`.

Command: `python scripts/verify_packaged_operational.py --exe <downloaded>/dist/fracktal.exe --work-dir <empty-temp-dir>`

Observed against the packaged `fracktal.exe` (`0.1.0b3`, SHA-256 above):

- Issue 3: malformed digest in `lifecycle record-outcome` returned exit 2, error `Malformed evidence digest ... whitespace is not allowed; expected 64 hexadecimal characters, optionally prefixed with 'sha256:'`; database had 0 evidence rows and 0 capability rows.
- Issue 2: after creating a new checkpoint handoff, both blockers were still active. Resolving the hardware blocker with software-only evidence was rejected with exit 2 and active blockers unchanged. Resolving the checkpoint blocker with matching group 64/65 evidence left only the hardware blocker active; its history kept the reason and evidence id. Resolving the hardware blocker with hardware-kind evidence left no active blockers.
- Issue 4: `lifecycle restore-session --token-budget 600` used 244 tokens and exposed two current evidence refs with scope `software` and `hardware`, evidence id and inputs SHA-256 prefix in the context text, plus acceptance criteria. Changing the dependency to `fixture=r2` with the same files invalidated both results with reason `Dependency changed since verification: fixture`, set `fresh_result=false`, listed both ids in `requires_recheck`, and added `RECHECK REQUIRED` to context.
- Issue 1: the generated project configs had `mcp_launch_preflight` passing and `approval_status` failing before approval for Claude Code and Codex. Claude Code approval dry-run wrote nothing; `--yes` wrote only project `.claude/settings.json` and `.claude/settings.local.json` with the expected entries and no global home config. Codex approval returned `requires_user_action=true` with instructions. `verified_end_to_end` and `actual_agent_calls_observed` stayed false because no real agent call was made.

## Commands run

- Local targeted regressions: `python -m pytest tests/test_beta3_operational_fixes.py tests/test_phase18_convergence.py tests/test_phase18b_universal.py tests/test_phase18b_beta3_fixes.py tests/test_phase16_transfer_security.py -q` -> 69 passed; later `tests/test_beta3_operational_fixes.py tests/test_phase18_convergence.py` -> 35 passed, 1 skipped.
- Local full suite: `python -m pytest -q` -> 252 passed, 1 skipped, 10 failed. The failures are host-environment failures: missing `mcp` package (MCP handshake/server/diagnostics/wizard/agent-center tests), missing `brotli`, and missing plotting backend. CI installs these dependencies and passed.
- Packaged exe script above: exit 0.
- CI: `gh run view 52697114234 --json status,conclusion,jobs`.

## Remaining limits

- No real Codex app-server, Codex CLI, Claude Code, Freebuff or Cursor client is available on this verification host. Actual client-initiated MCP tool invocation, the Windows OS error 5 against the native Codex app-server, and the KAMRUI Codex exec interactive-approval cancellation were not re-validated here. Approval prompts and sandboxing were not disabled to simulate them.
- The previous 23 checks on physical CyberGeek and the package transfer to physical KAMRUI were not re-run on this host. The Linux/Windows CI suites and transfer tests passed, and the packaged Windows exe passed the new operational fixtures, but physical qualification remains a separate step.
- The MCP digest boundary test in `tests/test_beta3_operational_fixes.py` skips on this host without the `mcp` package; it runs in CI where `mcp` is installed.
- Syntax validation does not prove that a digest matches actual file bytes. Byte matching still needs the snapshot/verification inputs.
- Exe hashes above are for the build from code commit `c49a50d` in CI run `52697114234`; a rebuild produces new hashes.
