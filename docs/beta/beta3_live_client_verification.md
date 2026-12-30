# FRACKTAL beta.3 live-client verification fix

Date: 2026-12-30
Branch: `freebuff/fracktal-mcp-production-revival-plan`
Base verified build: `c49a50dfe7206087a84f840d16b1eca8d0558b33` (packaged exe SHA-256 `53373ce57d6f1b3a097ef46ac1d768a2bdd57d1f0728a095568212d90b9f945d`)
Previous report commit: `b783c9397648e4316ef0f4bfc1b02513c238e487`

## Defect and cause

`discover_clients()` counted any event or audit row whose `agent_id` text contained
the client name. A direct CLI call such as:

```
fracktal lifecycle create-handoff --project-id QA-no-client --db scratch.sqlite ^
  --summary "Synthetic CLI-only control; no actual Codex process" ^
  --next-action "None" --agent-id codex
```

wrote a checkpoint event with `agent_id = "codex"`. Doctor then reported
`actual_agent_calls_observed=true` and `verified_end_to_end=true`, even when no
Codex process ran, approval was still required and MCP launch preflight never
executed.

## Fix: separate claimed identity from interaction provenance

Schema v9 adds `client_interactions`. Only the MCP server writes rows in this
table, and it does so from a real MCP tool request using the MCP initialize
`clientInfo`, transport, operation, project scope, session id where supplied,
and the tool outcome.

Recorded fields include: operation (`restore_session`, `assess_work`,
`begin_task`, `record_outcome`, `create_handoff`, `session_start`, `session_end`,
`get_memory_stats`), transport (`stdio` or streamable-http), outcome
(`succeeded`, `denied`, `failed`, `cancelled`), declared `client_name` and
`client_version`, `identity_status`, claimed `agent_id` (kept only as a claim),
`is_generic_probe`, project id, session id, detail and timestamp.

Classification:

- Supported client patterns: Codex (`codex` in clientInfo name), Claude Code
  (`claude`), Freebuff (`freebuff`/`codebuff`), Cursor (`cursor`).
- Generic probe or unnamed SDK client (`mcp`, `fracktal-probe`, names containing
  `probe`/`test-connection`) is marked `generic_probe` and is never client proof.
- Unknown clientInfo names are marked `unknown`, not guessed into a client.
- A verified interaction requires all of: `outcome=succeeded`,
  `identity_status=declared_client_info_match`, non-probe, matched client, exact
  project id. MCP `clientInfo` is self-declared in the handshake, not
  authenticated; doctor output says so.

Doctor now keeps these distinct in `provenance.stages` and `provenance.identity`:
application discovered, configuration installed, approval required/granted,
MCP process launched, generic server probe passed, direct CLI or claimed
identity activity, and actual agent-initiated MCP call succeeded. Claimed
records are counted separately in `claimed_identity_records`; legacy events,
direct CLI records, imports, wrong-project calls, denied/failed/cancelled calls,
and generic probes never set `verified_end_to_end=true`.

Schema v8 databases upgrade to v9 with an empty `client_interactions` table.
Legacy records are preserved but not upgraded to client proof. Transfer bundles
do not carry `client_interactions`, so imported history cannot create a verified
client claim.

## Before and after reproduction

Command:
`python scripts/repro_codex_provenance.py --work-dir <empty-dir>`
Add `--exe <fracktal.exe>` to test a packaged executable, and
`--expect-buggy` or `--expect-fixed`.

Before (old packaged exe `53373ce5...`):
- Before CLI handoff: `verified_end_to_end=false`, `actual_agent_calls_observed=false`.
- After a CLI-only handoff with `--agent-id codex`: `verified_end_to_end=true`,
  `actual_agent_calls_observed=true`, approval still `user_approval_required`,
  launch preflight `executed=false`.

After (fixed source):
- Before CLI handoff: unverified.
- After CLI-only handoff: `verified_end_to_end=false`,
  `actual_agent_calls_observed=false`, claimed identity rows = 1,
  `provenance.identity.status=unverified`.
- After real MCP stdio `restore_session` and `assess_work` calls for the exact
  project with `clientInfo` name `codex-mcp-client`: interactions recorded as
  succeeded with `transport=stdio`, operation names and exact project id; doctor
  detail says `declared in MCP initialize, not authenticated; exact project scope`.
  This test harness is not a real Codex process.

## Final build verification

Code/build commit: `72510acd6a639e5fb57f85e51ff1f553d1bcf034`

CI run `52703631647`: all five jobs success. Windows 3.11/3.12: `269 passed,
1 skipped`; Ubuntu 3.11/3.12: `268 passed, 2 skipped`; Windows standalone build
(exe + installer) success.

Downloaded `fracktal-windows-standalone` hashes matched
`dist/SHA256SUMS-windows.txt`:

```
2c7aa5b8345e69e28f07e0b01f6d0bbe6378104e043caec55b744f892eee2113  fracktal.exe
bda06f013c79d8a69453fe1b221361ab1b46e0f59396c12d20abe28ed1951911  Fracktal-Setup-0.1.0-beta.3.exe
a3625829bfb4b2555ac86d39811bbe30cabae6ec401a68fdcbfe6ae7e3861e35  Fracktal-0.1.0-beta.3-windows-x64-portable.zip
```

Packaged `fracktal.exe` (`2c7aa5b8...`) verification:

- `python scripts/repro_codex_provenance.py --exe <downloaded>/dist/fracktal.exe --work-dir <empty> --expect-fixed`
  exited 0: CLI-only handoff stayed `verified_end_to_end=false` and
  `actual_agent_calls_observed=false` with 1 claimed identity row; real MCP
  stdio `restore_session` and `assess_work` calls with declared Codex
  clientInfo recorded as verified interactions for `QA-no-client`.
- `python scripts/verify_packaged_operational.py --exe <downloaded>/dist/fracktal.exe --work-dir <empty>`
  exited 0: prior malformed-digest rejection, evidence-backed blocker
  resolution, actionable restore evidence with dependency invalidation, and
  project-scoped client approval checks still pass.
- Local full suite: `268 passed, 2 failed`; the two failures are host
  environment only (missing `plotly`, missing `brotli`). CI installs both.

## Regression coverage

`tests/test_beta3_client_provenance.py` covers:
- exact CLI-only handoff reproduction with no hooks/instructions/imports;
- generic MCP probe, unnamed `mcp` client, unknown clientInfo and direct claimed records;
- imported history and v8 legacy records (no false upgrade);
- wrong project scope (other project call does not verify this project);
- denied, failed and cancelled calls (recorded but not verified);
- genuine MCP stdio `restore_session` and `assess_work` calls with declared
  Codex clientInfo, including claimed `agent_id="claude"` not creating Claude evidence;
- v8 schema migration preserving legacy records without verification.

`tests/test_phase18b_beta3_fixes.py` was updated so its positive case uses a
transport-observed interaction, not `store_memory(agent_id="codex")`.

## Project-scoped Codex setup and approval steps

These steps do not change global agent config, do not copy credentials and do
not disable approvals or sandboxing. Fracktal cannot grant Codex approval.

1. Configure this project only:
   ```
   fracktal integrate codex --project-dir <project-dir> --project-id <id> --db <db-path> --yes
   ```
   This writes `.codex/config.toml`, project hooks and `AGENTS.md` inside the
   project. To configure only the MCP entry without hooks/instructions, add
   `--no-hooks --no-instructions`.
2. Check command resolution and approval state:
   ```
   fracktal integrate doctor --project-dir <project-dir> --project-id <id> --db <db-path> --clients codex --probe
   ```
   `--probe` runs the generic MCP server probe and launch preflight. It is not
   proof that Codex connected.
3. Windows (CyberGeek): confirm `mcp_launch_preflight` uses the real
   `fracktal.exe` path, not a WindowsApps alias and not a `.cmd`/`.bat` shim. If
   startup reports `Access is denied (OS error 5)`, apply the preflight guidance:
   check the sandbox/permission block, ACL and execute permission for the
   project and exe, antivirus, and aliases. Do not disable client sandboxing or
   approvals.
4. Linux (KAMRUI): use an interactive terminal session in the project directory.
   Do not use `codex exec` for the approval step; `codex exec` has no interactive
   approval UI and cancels/denies unapproved tool calls.
5. Start interactive Codex:
   ```
   cd <project-dir>
   codex
   ```
   Trust this project when Codex prompts. Project `.codex/config.toml` is loaded
   only after the project is trusted.
6. In the interactive Codex session, open the MCP server/tool approval prompt
   (or server list if your Codex version shows one) and approve the project
   `fracktal` server and the `restore_session`/`assess_work` tools for this
   session. Approve the tool calls when prompted. If your Codex version has no
   approval UI for the attempted operation, stop and report that limitation;
   do not bypass the approval policy.
7. Ask Codex to call the MCP tools:
   ```
   Call the fracktal MCP tool restore_session with project_id="<id>" and task="Continue the current milestone".
   Then call the fracktal MCP tool assess_work with project_id="<id>" and proposal="<next coding task>".
   ```
8. Rerun step 2 without needing a generic probe. `actual_agent_calls_observed`
   is true only if the MCP server recorded a successful `restore_session` or
   `assess_work` call whose initialize `clientInfo` matches the Codex family for
   the exact project. The detail shows operation, transport, time and declared
   clientInfo. If the installed Codex sends a different clientInfo name, the
   result is reported as unknown/unverified; record that name from doctor output
   instead of guessing.

## Remaining limits

- No real Codex app-server, Codex CLI, Claude Code, Freebuff or Cursor client is
  installed on this verification host. Actual Codex-initiated calls, Windows
  native app-server OS error 5, and KAMRUI `codex exec` cancellation were not
  re-tested here. The MCP stdio tests use the real MCP transport and SDK with
  declared clientInfo; they do not prove a specific native application ran.
- MCP `clientInfo` is self-declared and not authenticated. The report labels it
  that way and never treats claimed `agent_id`, CLI records, imports or generic
  probes as client evidence.
- A cancelled call that never reaches the MCP server leaves no row; a denied or
  failed call that reaches the server is stored but never counted as verified.
