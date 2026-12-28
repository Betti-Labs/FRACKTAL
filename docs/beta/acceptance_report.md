# Beta Acceptance Report — 0.1.0-beta.1 (Phase 14)

Fracktal — **Infinite projects. Finite context.** A Larity Labs product.

Measured on the cloud build environment (Linux x64, Python 3.12.3) and by
GitHub Actions on `ubuntu-latest` and `windows-latest` (Python 3.11 and 3.12)
and `windows-latest` for the standalone build. Branch
`freebuff/f9c4d2fb99edf1fb7950a9fe`; `main` is untouched.

## Verification baseline

- **CI run `52360010833` on `17aeb82`: all 5 jobs passed.**
  https://github.com/Betti-Labs/FRACKTAL/actions/runs/52360010833
  - `ubuntu-latest / Python 3.11` — success
  - `ubuntu-latest / Python 3.12` — success
  - `windows-latest / Python 3.11` — success
  - `windows-latest / Python 3.12` — success
  - `Windows standalone build (exe + installer)` — success: PyInstaller
    `fracktal.exe`, smoke test (`version`, `setup`, `diagnostics`,
    `test-connection`), Inno Setup `Fracktal-Setup-0.1.0-beta.1.exe`, silent
    install → installed exe version + diagnostics → silent uninstall test,
    portable zip and `SHA256SUMS-windows.txt`; artifact
    `fracktal-windows-standalone` (id 18076023793, 96,881,858 bytes).
- **Run `52355727345` on `787e09d`**: all 4 test jobs passed (Ubuntu and
  Windows, Python 3.11 and 3.12); only the standalone job failed earlier in the
  executable smoke step (because the frozen exe did not have pandas/numpy).
  That is fixed in `63ad334` (lazy FRSOE imports).
- **Local full suite**: **145 passed, 1 skipped** on Python 3.12.3
  (`pytest -q`, 130 s). The skip is the original optional plotly notebook test.
- **Phase 14 code commits**: `b709764` (identity, performance, reliability,
  wizard, CI, docs), `787e09d` (compaction CAS race fix), `63ad334` (lazy
  imports, Linux package), `bd4d192` (lean-import test, installer input),
  `33bf7f2` / `3205ee1` (Inno Setup fixes), `62f3057` (install test
  diagnostics), `17aeb82` (fresh-install diagnostics exit 0).
- **Fresh wheel install** verified in a clean venv: `fracktal version` =
  `0.1.0b1`, metadata author Larity Labs, brand assets bundled,
  `test-connection` `connected=true`, 35 MCP tools.

## 10-item acceptance report

### 1. Branding migration status — **Done**

- Fracktal is presented as a Larity Labs product everywhere user-facing:
  package metadata (`setup.py`, `fracktal/__init__.py`), README, docs (footer
  and product identity), desktop title, sidebar/footer attribution, Settings →
  About card, `/api/session` product info, installer publisher/version info,
  Windows portable script, install scripts, release manifest, GitHub issue
  templates and PR template, `SECURITY.md`, `NOTICE`.
- New visual identity in `branding/` and desktop assets: SVG logo, wordmark,
  256/512 PNG icons, `.ico`, favicons and 1280×640 GitHub social preview
  (`branding/fracktal-social-preview.png`). Direction: black/charcoal,
  restrained cool-blue recursive motif, no neon, no brain/crowns, no pink or
  purple; all assets are local/offline. Subtle "A Larity Labs product" is in
  the desktop app and docs.
- Preserved: MIT `LICENSE` (Copyright (c) 2024 Gregory Betti - Betti Labs),
  historical author/affiliation in the FRSOE paper, contributor credits, Git
  history. `NOTICE` records the transition. Technical names `fracktal`,
  `fracktal-mcp`, `FRACKTAL:*` config blocks and existing MCP configs stay
  valid.
- Screenshots regenerated in `docs/screenshots/` (10 images, including new
  `desktop-about.png`) with 0 browser console errors in headless Chromium.

### 2. Repository transfer status — **Pending (blocked: admin access)**

- Destination verified: `https://github.com/laritylabs` is a GitHub
  Organization named **Larity Labs** (`LarityLabs` redirects to it;
  `Larity-Labs` is 404). `laritylabs/FRACKTAL` does not exist yet.
- No transfer was performed: there is no admin authorization on
  `Betti-Labs/FRACKTAL` or the Larity Labs organization here. No duplicate
  repository was created and nothing was deleted.
- URLs remain `https://github.com/Betti-Labs/FRACKTAL` until the transfer is
  confirmed, with a README note pointing to this step.
- Exact steps (transfer, verify redirects, then update URLs with
  `grep -rl Betti-Labs ...`) are in `docs/beta/repository_transfer.md`.
  GitHub's transfer keeps issues, pull requests, branches, releases, stars,
  watchers and history.

### 3. Actual Windows executable status — **Built and smoke-tested in Windows CI**

- Real artifact from the winning CI job:
  `fracktal.exe` (PyInstaller, x64, product commands only), `Fracktal-Setup-
  0.1.0-beta.1.exe` (Inno Setup, per-user, Start menu shortcuts with icon,
  PATH task, clean uninstaller), `Fracktal-0.1.0-beta.1-windows-x64-portable.zip`
  and `SHA256SUMS-windows.txt`, uploaded as artifact
  `fracktal-windows-standalone`.
- Verified in CI on a clean Windows runner: exe `version` = `0.1.0b1`;
  `setup` creates project/config/db and agent config; `diagnostics` exit 0;
  `test-connection` completes a real MCP handshake; installer builds; silent
  install puts `fracktal.exe` and docs in place; installed exe reports the
  right version and diagnostics pass; silent uninstall removes the exe; portal
  zip and SHA-256 file are produced.
- No Python or venv is required for the exe. Legacy FRSOE compression commands
  (`compress`/`decompress`/`analyze`/`benchmark`) are not in the exe (pandas and
  numpy are excluded to keep it small); use the pip install for those.
- **Unsigned**: no code-signing certificate is available. SmartScreen can show
  "Windows protected your PC" on first run; this is documented in
  `install_windows.md` and `known_limitations.md`.
- **Not verified**: a physical Windows desktop click-through of the GUI and
  Start-menu shortcuts, and a real install on the developer's PC. The
  installer has only been exercised silently on the CI runner.

### 4. CI stability — **Root cause fixed; repeated runs green**

- The intermittent Phase 13 failure (`test_concurrent_compactions_do_not_lose_records`)
  was reproduced and root-caused, not dismissed: in `FracktalStore.compact_project`
  a loser of a concurrent compaction re-read *current* inline bytes after
  encoding. When the winner committed first, the loser saw 0 inline bytes and
  returned "archive is not smaller than inline storage" instead of the CAS
  conflict "archive changed concurrently; retry compaction". Fixed by computing
  sizes from the initial snapshot rows (`787e09d`). Deterministic regression
  test added in `tests/test_phase13_hardening.py`; 10× focused race loop passed.
- Related hardening: active-job check inside `BEGIN IMMEDIATE` with
  `already_active`; guarded job status transitions so a cancelled job cannot be
  overwritten by the worker.
- Randomized reliability tests in `tests/test_reliability_phase14.py`:
  randomized writers + compaction + backup (3 rounds), repeated session
  lifecycle/dedupe, permission checks/pruning, cancelled-job overwrite guard.
- CI history this phase: `787e09d` — 4/4 test jobs green; `17aeb82` — 5/5 green
  including Windows standalone. Linux and Windows results are consistent.

### 5. Real-agent integration status — **Not run in this environment (blocked); runner and Freebuff pack ready**

- No supported agent application (Freebuff CLI, Codex, Claude Code, Cursor)
  and no local LLM or API model are available in the cloud VM. Therefore no
  real-agent task success, token usage, wall-clock or repeated-mistake numbers
  were measured. The dry run (`docs/agent_eval_dryrun.json`) is harness
  validation only (`status: not_run_no_model`).
- What is verified: config writers and connection tests for Claude Code, Codex,
  Cursor and Freebuff; hook JSON payload simulation; a real MCP stdio handshake
  returning 35 tools (also from the frozen exe).
- Freebuff (primary development environment): Freebuff has no automatic
  session start/end hooks. `agent_packs/freebuff/` provides a skill
  (`fracktal-memory/SKILL.md`) and `AGENTS.md` instructions that use the
  supported MCP tools (`session_start`/`session_end`, search, remember,
  session pack) plus existing lifecycle mechanisms. No unsupported hooks were
  invented.
- Windows qualification runner: `scripts/qualify_windows.ps1 -WithRealAgent`
  checks install/diagnostics/connection for each detected agent, runs the
  24-scenario suite (13 calibration + 11 held-out, conditions A–F, with/without
  Fracktal) and writes measured outputs. Instructions:
  `docs/beta/real_agent_qualification.md`.

### 6. Measured token savings — **Not measured for real agents**

- No agent token measurement exists. What is measured is **context-size
  estimate**, not agent savings: full history 17,786 estimated tokens →
  `build_context` 799 tokens (−95.5%) at an 800-token budget with full fact
  coverage. On the Phase 14 perf workload, `build_fractal_context` used 1,499
  tokens (13 full items + 7 references); `session_start` used 1,081 tokens
  with query and 474 without.
- Do not advertise token savings until the 24-scenario real-agent run produces
  input/output token counts against the no-Fracktal baseline.

### 7. Measured task success — **Not measured**

- Task completion, recovery, repeated mistakes and wall-clock time with versus
  without Fracktal need a real agent. The 24-scenario harness, metrics and
  overhead accounting are implemented and tested; run
  `scripts/qualify_windows.ps1 -WithRealAgent` or the commands in
  `benchmarks/agent_eval/README.md`.

### 8. Installation experience — **Verified on Linux and in Windows CI**

| Path | Result |
| --- | --- |
| Linux package `fracktal-0.1.0-beta.1-linux-x86_64.tar.gz` | wheel + `install.sh` + docs; creates `~/.fracktal/venv`, installs wheel with `zstandard`/`brotli`, onboards project, tests connection, runs wizard non-interactively; uninstall = remove venv |
| Linux wheel in fresh venv | verified: version, metadata, bundled brand assets, 35-tool connection test |
| Linux source `scripts/install.sh` | Phase 13 measurement: 64.5 s fresh venv → setup → connected agent |
| Windows installer | CI silent install/uninstall verified with diagnostics exit 0; unsigned SmartScreen warning documented |
| Windows portable zip | `install_portable.ps1` + `fracktal.exe` + docs; same exe smoke-tested |
| Onboarding wizard | `fracktal onboard` (also Start menu shortcut): 7 steps — install, project, agent, import knowledge, connect, verify, begin work; tested interactive flow and `--yes` non-interactive |
| Fracktal first | `docs/dogfooding.md` shows onboarding Fracktal itself first, then a reusable explicit workflow for LARI, GreyFrame, SymGo and Fracktal OS; none of those repositories are modified automatically |

### 9. Runtime performance — **Target met**

Measured with `benchmarks/interactive_perf.py --iterations 30` on the 174-event
validation workload (Linux x64, Python 3.12); raw data in
`docs/beta/interactive_perf_results.json`.

| Operation | Before (Phase 13) median / p95 | After (Phase 14) median / p95 | Target <100 ms |
| --- | --- | --- | --- |
| `build_fractal_context` (1500 budget) | 198.9 / 506.1 ms | **35.8 / 56.2 ms** | Met |
| `session_start` with query | 101.4 / 218.0 ms | **35.3 / 71.1 ms** | Met |
| `session_start` without query | — | **7.5 / 27.5 ms** | Met |
| `build_context` (800 budget) | 30.0 / 35.5 ms | **24.8 / 44.6 ms** | Met |
| `build_context` (1500 budget) | 32.4 / 49.4 ms | **32.6 / 52.5 ms** | Met |
| Fractal outline | — | **30.8 / 49.8 ms** | Met |

Changes: batched single-connection `retrieve_memories`, one-query working-state
collection, one-transaction session-start metrics, no preview rows in context
prefetch, fewer SQL/reconstruction passes. No new compression research; the
evidence quality of `build_fractal_context` is unchanged (same 13 full items +
7 references, 1,499 tokens used).

### 10. Remaining blockers

1. **Real-agent qualification** (highest priority): requires agent apps/model
   on the developer's Windows PC. Run `scripts/qualify_windows.ps1
   -WithRealAgent`; then fill in task-success and token-savings numbers.
2. **Physical Windows verification**: run the installer, Start-menu shortcuts,
   Desktop GUI and agent connection tests interactively on the Windows PC
   (`scripts/qualify_windows.ps1` covers most of it).
3. **Repository transfer**: needs GitHub admin authorization on
   `Betti-Labs/FRACKTAL` and write access to the `laritylabs` organization;
   follow `repository_transfer.md`, then update URLs.
4. **Code signing**: needs a Windows code-signing certificate; until then the
   exe/installer stays unsigned and SmartScreen warns.
5. **Freebuff integration pack**: save `agent_packs/freebuff/fracktal-memory`
   as an account skill (Settings → Skills → save) or copy the `AGENTS.md`
   block; verify in a live Freebuff session.
6. **Merge to `main` and public beta announcement**: intentionally not done.
   Do it only after items 1–4 pass. `main` was not changed in this phase.

## Reliability and quality evidence (Phase 13 + Phase 14)

| Criterion | Target | Measured |
| --- | --- | --- |
| Concurrent writes / crash | 0 lost records | 120/120 concurrent writes, 0 errors; crash recovery keeps all committed records; randomized writers+compaction+backup pass |
| Concurrent compaction | no data loss, clear retry conflict | CAS conflict reported correctly; deterministic regression test passes 10×; concurrent insert during compaction passes |
| Background compaction | writes continue | separate worker process; cancel/failure guards; product test writes while job runs |
| Exact recovery | lossless | 174/174 validation records lossless; 14 fractal safety tests; 395 repo sections re-imported as 395 duplicates (0 new) |
| Cross-project isolation | isolated by default | project-filter tests for search/list/session/export-import; session pack for another project is empty |
| Session continuity | checkpoint + decisions + next action | fresh-process continuity check `continuity_ok=true`; session_start after session_end restores tasks/decisions/failures/constraints |
| Local HTTP / desktop security | loopback + token + CSRF | 16 desktop tests pass; default stdio; loopback bind |
| No auth/payments/telemetry | none | no accounts, no payment code, no telemetry; network use only loopback for Desktop |

## Beta qualification status

| Area | Status |
| --- | --- |
| Branding migration | Done and verified in assets/screenshots/tests |
| Windows exe + installer | Built and smoke-tested in Windows CI; unsigned; physical PC check pending |
| Linux package | Built and checksum-verified; install script provided |
| CI stability | 5/5 jobs green on `17aeb82`; race root-caused and fixed |
| Runtime performance | Sub-100 ms target met on the representative workload |
| Real-agent task success | **Not measured** — runner prepared |
| Real-agent token savings | **Not measured** — only context-size estimates exist |
| Repository transfer | **Pending** — admin required |
| Code signing | **Pending** — certificate required |

---

*Fracktal is a Larity Labs product. Infinite projects. Finite context.*
