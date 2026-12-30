# Phase 18B Acceptance Report — Universal Persistent Intelligence & Development Convergence

**Larity Labs · Fracktal 0.1.0-beta.3 (`0.1.0b3`)**

**Branch:** `freebuff/fracktal-mcp-production-revival-plan` (not merged to `main`)

**Base verified head:** `52c9697` (Phase 18)

**Phase 18B commits:** `5f157d0` (implementation, tests, benchmarks, screenshots, local release artifacts), `ff82a7f` (CI-caught state precedence fix + refreshed benchmark output), followed by the documentation/evidence commit on this branch.

## Highlights

- Added a capability-based universal integration layer with discovery, preview,
  confirmation, backups, idempotent configuration, diagnostics, repair and
  reversible removal for verified writers (Codex, Claude Code, Freebuff, Cursor,
  AIWG, generic MCP). Additional clients are discovery-only; no guessed config
  files are written. Muse is not reported as connected.
- Added a stable project identity resolver (Git remote/root revision, worktrees,
  Windows/Linux path normalization, explicit mappings and opt-in branch isolation)
  and a consolidated 8-operation lifecycle contract exposed through Python,
  CLI (`fracktal lifecycle`) and MCP tools.
- Extended AIWG integration to import read-only root `AIWG.md` and
  `WORKSPACE.md` with provenance and revision hashes, plus changed/deleted/renamed
  artifact status. AIWG keeps ownership of its files and workflow state.
- Added context compiler caching (warm median **1.65 ms**, p95 1.87 ms on the
  fixture; target <25 ms met), acceptance-criteria drift invalidation,
  intervention severity/cooldowns, superseded-evidence planning and conservative
  documentation-vs-config fallback.
- Expanded deterministic evaluations to **112 invalidation scenarios** and
  **124 loop scenarios** with dev/held-out splits and negative controls; both
  reached accuracy/precision/recall 1.0 on the synthetic corpora (caveat below).
- Added desktop Integration Center and enhanced Convergence Center; captured
  8 real screenshots at desktop and narrow widths with 0 console/page errors.
- Ran observational Fracktal self-use (seeded ledger, actual consultations,
  independent read-only subagent review using `restore_session`); all review
  defects were fixed with regression tests.
- **Not release-ready yet:** controlled real-agent A/B/C/D experiments, actual
  token telemetry, live Codex/Claude Code/Freebuff CLI sessions, real Muse
  integration and physical KAMRUI/CyberGeek qualification are not available or
  not verified. Local Windows executable/installer artifacts are produced by CI,
  not locally.

## 1. Universal integration architecture

`fracktal/integrations.py` implements one adapter contract over existing
verified writers (`fracktal/onboarding.py`), the AIWG adapter and read-only
discovery. It provides: discovery, version detection, capability levels
(`mcp_only`, `mcp_plus_instructions`, `mcp_plus_skills`, `lifecycle_hooks`,
`artifact_sync`, `native_sdk`, `api_integration`), preview/dry-run, confirmed
configuration, backup, idempotency, status, doctor, repair, project mapping,
and reversible disconnect. All clients share the same persistent intelligence
engine; there are no per-client memory stores. Capability limits are explicit
in `CLIENT_SPECS` and surfaced in status/doctor and the desktop UI.

## 2. Supported applications and versions

- **Detected/validated on this host:** AIWG CLI **2026.11.0** at
  `C:\Users\goryg\.npm-global\aiwg.cmd`; config directories `.codex`, `.claude`,
  `.gemini`, `.cline`, `.freebuff` present. Host has Git and Python 3.13.2.
- **Verified configuration writers from existing Phase 14/18 work:** Codex,
  Claude Code, Freebuff, Cursor, generic MCP, AIWG. Live executables for Codex,
  Claude Code, Freebuff CLI, Cursor, Muse, Gemini CLI, OpenCode, Cline, Roo,
  Continue, Copilot/VS Code were not installed on PATH on this host.
- **AIWG online latest release:** not checked in this offline environment;
  previously verified versions were 2026.11.0 and 2026.12.6. No official
  partnership or endorsement is claimed.

## 3. Per-client compatibility matrix

Published in `docs/beta/compatibility_matrix.md`. It distinguishes discovery,
automatic configuration, MCP registration, instructions, hooks, skills and the
highest verified level for every named client and for AIWG mechanisms.

## 4. Actual onboarding experience

Commands implemented and tested in isolated project/home fixtures:

```bash
fracktal integrate discover
fracktal integrate codex --project-dir <dir> --project-id <id>
fracktal integrate claude --project-dir <dir> --project-id <id>
fracktal integrate freebuff --project-dir <dir> --project-id <id>
fracktal integrate cursor --project-dir <dir> --project-id <id>
fracktal integrate aiwg --project-dir <dir> --project-id <id>
fracktal integrate muse
fracktal integrate all --project-dir <dir> --project-id <id> --dry-run
fracktal integrate status --project-dir <dir>
fracktal integrate doctor --project-dir <dir> --project-id <id>
fracktal integrate repair <client> --project-dir <dir> --project-id <id>
fracktal integrate disconnect <client> --project-dir <dir>
```

Preview without `--yes` writes nothing. Confirmed writes back up existing
files, preserve unrelated configuration and are idempotent on repeat. Disconnect
removes only Fracktal-owned entries/blocks; AIWG dry-run removes nothing. Tests
verify `model = "keep-me"` and existing `AGENTS.md` content survive.

## 5. Codex integration results

Implemented: `.codex/config.toml` MCP server entry, `AGENTS.md` block,
`.codex/hooks.json` SessionStart/SessionEnd hooks, reversible removal, and a
fixed TOML subtable removal path. **Verified:** config generation, idempotency,
preservation, removal, hook payload generation and configuration state in
tests. **Not verified:** live Codex CLI installation, MCP connection and tool
invocation, because Codex is not installed on this host. Status/doctor
explicitly report tool invocation unverified.

## 6. Claude Code integration results

Implemented/verified as above for `.mcp.json`, `CLAUDE.md` and
`.claude/settings.json` hooks using the shared existing writers. **Not
verified:** live Claude Code session or tool invocation (executable absent).

## 7. Freebuff integration results

Implemented/verified: `.agents/mcp.json` and `AGENTS.md` instruction block,
reversible removal, Freebuff-specific discovery. No automatic session hooks are
claimed because this adapter has none. **Not verified:** MCP handshake/tool
invocation in a live Freebuff session. The Phase 18B development session ran in
Freebuff but was not connected to the Fracktal MCP server through a configured
`.agents/mcp.json`; a separate supported Freebuff subagent session was used for
read-only review through Fracktal CLI restore, recorded separately.

## 8. Muse integration results

No Muse installation or supported Muse/Voclip/Vex connector was found on this
host. Automatic configuration is explicitly unsupported and `integrate muse`
returns `ok: false` with a clear message. Creative convergence is implemented
through the same mission/evidence engine and verified in a scripted 4-criteria
workflow (`phase18b_benchmarks.json`: completion recommended, failed-approach
warning triggered, approved script/caption evidence preserved, no repeated
instruction in the script). **No live Muse integration is claimed.**

## 9. AIWG integration results

- Actual installed AIWG **2026.11.0** onboarding remains covered; Phase 18B adds
  root `AIWG.md` / `WORKSPACE.md` read-only import as `project-root/...` with
  provenance, revision hashes, and changed/deleted/renamed status detection.
- `fracktal aiwg status` reports root instruction tracking, artifact status and
  rename pairs (same SHA-256 at old missing path and new path).
- Writes remain confined to `.aiwg/fracktal/`; unrelated `aiwg.config` is
  unchanged; dry-run disconnect plans removal without deleting files.
- AIWG remains authoritative for governance state; Fracktal imports and
  preserves derived intelligence, with compatibility matrix in
  `docs/beta/compatibility_matrix.md`.

## 10. Additional client integration results

Cursor has verified configuration writer and hook tests. Gemini CLI, OpenCode,
Cline, Roo Code, Continue, Copilot/VS Code and generic/custom agents are
discovery-only or manual/generic-entry; no undocumented format is written.
Generic MCP instructions (`FRACKTAL_AGENT_INSTRUCTIONS.md`) and entry are
generated.

## 11. Automatic versus explicit lifecycle capabilities

Automatic: session-start/session-end hooks only where the client executes the
generated hook files (Claude Code, Codex, Cursor), and AIWG artifact sync when
an integration/import command runs. Everything else is explicit through the
8-operation lifecycle contract: MCP tools `begin_task`, `assess_work`,
`record_outcome`, `assess_change_impact`, `recommend_verification`,
`assess_completion`, `create_handoff`, `restore_session`, or CLI
`fracktal lifecycle <action>`. Freebuff, generic and additional clients have no
automatic hooks through this adapter.

## 12. Actual agent interactions observed

- Fracktal self-use in the main development session: consult-before-implement
  and before-finalize calls recorded in `phase18b_self_use.json` and the
  temporary self-use database.
- One separate Freebuff subagent session actually restored the handed-off
  checkpoint through the CLI (`restore_session`, `has_checkpoint: true`,
  next action returned, completion 7/12 criteria) and performed a read-only
  review. Its command and results are recorded below in §25.
- No Codex/Claude Code/Freebuff CLI/Muse live agent calls were observed. No
  fabricated agent sessions or token telemetry are included.

## 13. Cross-agent handoff results

Demonstrated with two agent identities against the same isolated database:
`freebuff-main` created the handoff checkpoint; `freebuff-reviewer` restored
the session from the CLI and reviewed Fracktal changes without repeating
already seeded work. Automated tests also verify cross-agent checkpoint restore,
decision recording, idempotency with changed inputs, and branch-scoped evidence
isolation. Cross-provider (Freebuff↔Codex↔Claude Code) handoffs are **not
demonstrated** because those live clients are unavailable. Restoration command:

```bash
python -m fracktal.cli lifecycle restore-session --project-id phase18b-development \
  --task "Independent Phase 18B review" --agent-id freebuff-reviewer \
  --db "C:/Users/goryg/AppData/Local/Temp/fracktal-phase18b-selfuse.sqlite"
```

## 14. Actual interventions delivered

Observed advisory interventions in self-use:

1. A proposal to rebuild the convergence engine was classified as duplicating
   existing verified capability; recommendation accepted; existing module was
   extended instead.
2. A proposal for an optional Kubernetes operator was classified as unnecessary
   scope expansion; recommendation accepted; not implemented.
3. Independent review produced genuine defects (idempotency changed-input,
   branch isolation wiring, root `.txt` config classification, AIWG dry-run
   delete, diagnostics honesty, substring config detection, validation and
   decision/working-set checkpoint). All were accepted as valid new evidence and
   fixed with regression tests.

These are documented interactions, not manufactured benchmark interventions.

## 15. Intervention accuracy

In the self-use ledger, both recorded recommendations were accepted and judged
correct, and all review findings were valid (no false review findings). This is
a tiny observational sample (2 pre-work consultations + 1 review feedback loop),
not a statistically meaningful accuracy estimate. Synthetic loop evaluation
precision/recall is reported in §16.

## 16. Expanded loop detection results

`benchmarks/phase18b/run_evaluations.py` evaluates **124** labeled scenarios:
64 positive and 60 negative controls, split 62 dev / 62 held-out. Results
(`docs/beta/phase18b_results.json`): precision **1.0**, recall **1.0**, false
positive rate 0, false negative rate 0 on both splits and overall. Detection
latency including synthetic record seeding: median **26.11 ms**, p95 259.77 ms
(harness-seeding dominated; not detection-only latency). **Caveat:** the corpus
is generated by a single synthetic generator with deterministic rule-compatible
phrasing; perfect held-out results do not demonstrate field precision on real
agent conversations. Deterministic explainable rules remain the detector; no
mandatory LLM or semantic model.

## 17. Evidence invalidation results

**112** scenarios: 98 requiring invalidation and 14 negative controls, split
56 dev / 56 held-out, covering direct source, transitive dependencies, build
config, environment, dependency versions, generated/deleted/renamed files, test
changes, requirements, security-sensitive changes, incomplete dependency
information, docs-only, cross-platform, branch-specific, previously invalidated
and superseded evidence. Results: accuracy **1.0** (98 TP, 14 TN, 0 FP,
0 FN), precision/recall 1.0 on both splits, evaluated in 14.4 s. **Caveat:**
synthetic scenarios; conservative fallback on unknown inputs remains enabled and
was exercised.

## 18. Necessary verification preservation

All **98/98** required-verification scenarios were preserved (missed
invalidation = **0**). Among 14 negative-control scenarios, **0** unnecessary
verifications were recommended. Full re-verification fallback triggered for
release/security/incomplete-input cases in the fixture. No suppression weakened
evidence safety; superseded evidence is skipped only when a newer valid
evidence exists.

## 19. Context compiler performance

Fixture in `docs/beta/phase18b_benchmarks.json`:

- Cold compiler: **74.8 ms**; warm cache median **1.65 ms**, p95 **1.87 ms**
  (target <25 ms met); uncached other-task context 44.14 ms (prior JSON:
  74.8 ms cold / 1.65 ms warm / 15.08 ms standard context median, 9.12× warm
  speedup vs standard on this fixture).
- **5/5** critical items retained; 254 estimated tokens vs 155 standard context
  tokens (estimated, not actual model token consumption).
- Cache is generation-keyed and invalidated by writes; acceptance-criteria
  change invalidates matching evidence; budget sweep 200/400/800/1600 tokens
  retained 3 critical items on that fixture at 188/254 tokens; docs-only
  fallback excludes root config `.txt` files.

## 20. Actual task completion outcomes

Phase 18B implementation scope is complete for verified supported clients.
Acceptance criteria at self-use final update: existing baseline preserved,
universal integration, AIWG deep import, lifecycle contract, identity,
expanded evaluations, context compiler, desktop review and packaging/upgrade
verified (subject to CI outcome and visible in ledger JSON); remaining open
criteria are controlled real-agent A/B/C/D, physical hardware, and real Muse
integration. No product task success rate is claimed for uninstalled clients.

## 21. Actual token consumption where available

**Not available.** No actual agent token telemetry was accessible from the
Freebuff environment or other providers. Estimated context tokens are shown
only as estimates; no input/output token savings are claimed.

## 22. Redundant work measurements

No controlled real-agent redundant-work measurement was possible without live
clients. Evidence is limited to deterministic evaluations (§16–§18) and the
observational self-use ledger (duplicate implementation and scope expansion
declined). No counterfactual time or token savings are claimed.

## 23. Time-to-completion measurements

No timed human/agent multi-session completion comparison was possible. Scripted
creative workflow duration and synthetic benchmark timings are not presented as
real production time-to-completion.

## 24. AIWG-only versus AIWG-plus-Fracktal comparisons

Not executed. No controlled real-agent A/B/C/D experiment (agent alone, AIWG,
Fracktal, AIWG+Fracktal) was available because the required controlled client
execution and telemetry were unavailable. AIWG artifact integration itself was
tested against fixtures and installed AIWG 2026.11.0; no comparative task
completion claim is made.

## 25. Fracktal self-use findings

`benchmarks/phase18b/run_self_use.py` seeds isolated database
`fracktal-phase18b-selfuse.sqlite` with repository file hashes, 7/12 criteria
initially satisfied, and actual consultations/outcomes. The ledger records
accepted reuse recommendation, rejected scope expansion, and review findings.
A separate Freebuff subagent session restored the checkpoint with
`restore_session` (has_checkpoint true, 7/12 criteria, no files changed) and
returned 10 defect findings; all were fixed in `5f157d0`/`ff82a7f` with
regression tests, except that pending documentation/packaging/CI items noted at
review time are completed by this report and the final branch CI. Final review
outcome is recorded under `subagent_review` in `phase18b_self_use.json`.

## 26. Creative workflow qualification

Not qualified against real Muse/Voclip/Vex because no supported interface or
installation was found. The common engine supports non-software criteria:
script, visual consistency, narration, captions, export format. A scripted
multi-session API workflow achieved **4/4** criteria, recommended completion,
triggered a failed-approach warning for a rejected photorealistic direction, and
kept approved script/caption evidence valid (`phase18b_benchmarks.json`).
Repeated instructions avoided and approved assets preserved are scripted-state
observations, not live Muse measurements.

## 27. Fractal-native intelligence experiments

No new compression experiment with demonstrated product value was added in
Phase 18B. Existing recursive compression, exact reconstruction and archive
integrity remain preserved and covered by baseline tests. Context caching and
deduplicated provenance reuse (cached compiled package, shared evidence records,
AIWG content hashes) were measured; speculative direct compressed-representation
search was deferred rather than added without evidence.

## 28. Desktop screenshots

Captured from the running desktop app with seeded demo data to
`docs/screenshots/phase18b/`:

- `integrations.png`, `integrations-narrow.png`
- `convergence-mission.png`, `convergence-loops.png`,
  `convergence-impact.png`, `convergence-aiwg.png`,
  `convergence-completion.png`, `convergence-narrow.png`

8 screenshots captured; capture run reported **0 console/page errors**.
Desktop and narrow views of Integration Center and key Convergence tabs were
visually reviewed; fixes included checkpoint display, text overflow, misleading
limitations wording and generic client state. Screenshots show real local demo
data, not live third-party clients.

## 29. Physical hardware qualification

Not performed. KAMRUI remains unreachable and CyberGeek physical qualification
was not completed in this session. CI Windows build and local host tests are not
physical qualification. Exact qualification commands remain in
`docs/beta/physical_qualification.md`; no physical result JSON exists.

## 30. Windows and Linux packaging status

- Local (`python scripts/build_release.py`): wheel
  `fracktal_mcp-0.1.0b3-py3-none-any.whl`, sdist, beta bundle zip, Linux
  tarball and qualification bundle rebuilt; local manifest records
  `standalone_executable: null`. Checksums in `dist/SHA256SUMS.txt`.
- Windows standalone executable, installer and portable ZIP: built and
  smoke-tested in successful CI run `52678642140` (Windows standalone job).
  Uploaded artifact SHA-256:
  - `fracktal.exe` `b315eedb079d25174abaa3b321c7a72b5e9c17baf467ea282bc86a4d6d3bf6a0`
  - `Fracktal-Setup-0.1.0-beta.3.exe` `a035f6ccc88a76c09d31568da70d43484bb71cf1656be56c586b65ce983dac96`
  - `Fracktal-0.1.0-beta.3-windows-x64-portable.zip` `01a4072cd0721b519fc964d5ad27668b0d9dbcc8894881482f71cf8033725264`
  - `fracktal_mcp-0.1.0b3-py3-none-any.whl` `cc069203a29366cbe2dd8616496662a6bc199cbe1067976b63efa9a464bf9ce2`
  - `fracktal_mcp-0.1.0b3.tar.gz` `680131c0b4336fa57273e1f2874bd5d9e4b874504a3955db26dd0cc00d34eed8`
  - `fracktal-0.1.0-beta.3-linux-x86_64.tar.gz` `bb81e825bb9d7444dc9980e4f8695a1ca223105506b6ef7e405bb65a274fa50b`
  - `fracktal-mcp-0.1.0-beta.3-bundle.zip` `fece763b4ea19c426d1d3720121f3e783de226b096240dd540acffebb013adc6`
  - `fracktal-qualification-bundle-0.1.0-beta.3.zip` `4a2ae091685595c7b54d04cc0d30d22e93661f34d1cec2c4573fde48bfc03d3a`
  Local host did not build the Windows exe; CI artifacts are authoritative.
- Linux package: tarball built locally and in CI; Ubuntu CI runs suite and smoke.
  The qualification bundle built by CI contains the Windows exe/installer and
  portable zip; the local qualification bundle was built with
  `--allow-missing-artifacts` and omits those two files (recorded in its manifest).

## 31. Upgrade qualification

Schema remains **v7** (Phase 18B adds no schema version). Existing v7 databases
open without migration loss. Upgrade backup path verified by
`tests/test_phase13_hardening.py::test_schema_version_bump_backs_up_old_database`
(1 passed locally). Existing memory/project/evidence preservation is covered by
existing product tests; no destructive migration exists in Phase 18B.

## 32. Security findings

Internal review plus separate read-only agent review in
`docs/beta/security_phase18b.md`. Ten substantive findings were fixed with
regression tests (idempotency changed inputs, unwired branch isolation, root
`.txt` fallback bypass, AIWG dry-run deletion, dishonest diagnostics, generic
`fracktal` substring detection, host-specific notes, mapping/path validation,
decision outcome loop visibility, cross-agent working-set checkpoint). Residual
risks: third-party config format changes, hook trust, rename with modified
content as delete+new, synthetic evaluation limits, no external audit.

## 33. CI results

- Run `52678076624` on `5f157d0`: Windows standalone build **success**;
  test jobs (Ubuntu 3.11/3.12, Windows 3.11/3.12) **failed** on one new test,
  `test_integrate_preview_confirmation_idempotency_preserves_config_and_removes_cleanly`
  (`not_installed == configured`), because status checked installation before
  existing project configuration. Fixed in `ff82a7f`; updated test covers
  config-only state with an empty home directory.
- Run `52678642140` on `ff82a7f`: **all five jobs success**. Ubuntu 3.11 and
  3.12: **231 passed, 1 skipped** each. Windows 3.11 and 3.12: **231 passed,
  1 skipped** each. Windows standalone job: exe build, exe smoke, Inno Setup
  installer, silent install/uninstall, portable ZIP and checksums all passed;
  artifacts listed in §30.
- After the docs-only/evidence commit on this branch, CI runs again; check the
  latest branch run for that commit (this report cannot contain the result of
  the CI run triggered by its own commit). Local final targeted check:
  `python -m pytest tests/test_phase18b_universal.py tests/test_phase18_convergence.py -q`
  → **28 passed in 26.76s**.

## 34. Commit hashes

- Base: `52c9697` (verified Phase 18 docs)
- Implementation: `5f157d0`
- CI fix + refreshed benchmark JSON: `ff82a7f` (CI run `52678642140` passed)
- Documentation and final evidence commit: on branch
  `freebuff/fracktal-mcp-production-revival-plan`; see `git log` for the exact
  hash (this report cannot contain its own commit hash).

## 35. Reproducible commands

```bash
python -m pytest tests/test_phase18b_universal.py tests/test_phase18_convergence.py -q
python -m pytest tests/test_phase13_hardening.py::test_schema_version_bump_backs_up_old_database -q
python benchmarks/phase18b/run_evaluations.py
python benchmarks/phase18b/run_phase18b.py
python benchmarks/phase18b/run_self_use.py
python scripts/build_release.py
python scripts/build_qualification_bundle.py --allow-missing-artifacts
fracktal integrate discover
fracktal integrate status --project-dir <project>
fracktal integrate doctor --project-dir <project> --project-id <id>
fracktal lifecycle begin-task --project-id <id> --task "<task>" --db <db>
fracktal lifecycle restore-session --project-id <id> --task "<task>" --agent-id <agent> --db <db>
```

On this host Python lacks `mcp`, `brotli` and `plotly`; CI installs them for
the full suite. Screenshot capture requires a running desktop token URL.

## 36. Remaining verified blockers

1. **Controlled real-agent A/B/C/D experiments and token telemetry:** no
   supported Codex/Claude Code/Freebuff CLI/Muse executable or model endpoint
   was available in this environment; only observational self-use and one
   read-only subagent review were possible. Exact next action: on a host with
   installed supported clients, run matched A/B/C/D trials and capture token
   telemetry.
2. **Real Muse integration:** no supported Muse/Voclip/Vex connector or
   installation found; creative workflow is scripted through Fracktal APIs.
   Exact next action: inspect actual Muse installation on a host where it is
   present and use only its documented interface.
3. **Physical hardware qualification:** KAMRUI unreachable; CyberGeek local
   physics qualification not completed. Run prepared commands on those hosts.
4. **Windows installer/exe on the final commit:** CI produces them; verify the
   final successful run and uploaded artifact checksums before release. Local
   Windows exe was not built here.
5. **Live client connection/tool invocation for Codex/Claude Code/Freebuff
   CLI/Cursor:** configuration writers are tested, but live clients are absent;
   diagnostics correctly report unverified.

## 37. Explicitly deferred optional improvements

- Automatic configuration for Gemini CLI, OpenCode, Cline, Roo Code, Continue,
  Copilot/VS Code (discovery only until formats are verified per version).
- Skill installation for all clients.
- AIWG lifecycle hook integration requiring upstream cooperation (proposal only
  if requested; no AIWG core changes made).
- Background predictive context prefetch (disabled by default; simulation
  showed 0.5 accuracy and 1 wasted preparation).
- Direct compressed-representation search, distributed knowledge exchange
  (CyberGeek/KAMRUI), optional Kubernetes operator, and any Phase 19 scope.

## 38. Evidence-backed product readiness verdict

**Implementation for the verified local-first scope is complete; the phase is
not release-ready for GA and must not merge to `main` yet.** Evidence supports:
working universal integration layer for verified writers, safe reversible
configuration, AIWG root artifact intelligence, stable identity/branch
isolation, consolidated lifecycle contract, cached context compiler meeting the
<25 ms warm target, conservative verification preservation (0 missed necessary
verifications on the synthetic corpus), and reviewed desktop Integration/
Convergence Centers.

Release blockers remain environmental/verification gaps, not hidden product
defects: no controlled real-agent token/workflow comparison, no live
third-party client sessions, no real Muse connector, no physical KAMRUI/
CyberGeek qualification, and final-commit CI/packaging artifact verification.
Do not invent a Phase 19; the smallest remaining actions are the five items in
§36 executed on hosts/clients that actually exist.

### Machine-readable evidence files

- `docs/beta/phase18b_results.json` — 112 invalidation + 124 loop scenarios,
  dev/held-out splits, metrics, elapsed times.
- `docs/beta/phase18b_benchmarks.json` — context cold/warm timings, budget
  sweep, predictive simulation, scripted creative workflow, identity hash.
- `docs/beta/phase18b_self_use.json` — observational self-use ledger, handoff,
  subagent review outcome and final verification state.
- `docs/beta/phase18b_historical_replay.json` — documented replay examples and
  unavailable-project note.
- `docs/screenshots/phase18b/` — 8 captured screenshots.
- `dist/release_manifest.json`, `dist/SHA256SUMS.txt` — local release artifacts.
