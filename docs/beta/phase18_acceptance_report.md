# Fracktal Phase 18 Acceptance Report — Development Convergence Engine

**Product:** Fracktal, a Larity Labs product.
**Package:** `0.1.0b3` / `0.1.0-beta.3` (no version bump in Phase 18).
**Branch:** `freebuff/fracktal-mcp-production-revival-plan`.
**Phase 17 validated head:** `99a1a94`.
**Phase 18 feature commit:** `663343f` (CI run `52598586518`, all five jobs passed).
**Rule:** every number is measured or explicitly marked unavailable. Controlled fixture results are not presented as real-agent results.

## Highlights

1. **AIWG onboarding is now one command.** `fracktal integrate aiwg` detects the installed AIWG CLI (version from `node_modules/aiwg/package.json`), reads `.aiwg/` artifacts incrementally, writes only `.aiwg/fracktal/integration.json` (and optional `working-set.md`), and never edits `.aiwg/aiwg.config`. `--dry-run`, `--status` and `--disable` are supported. `--disable` removes only Fracktal-owned files.
2. **Development intelligence is implemented in schema v7.** Persistent mission, Verified Capability Registry backed by append-only evidence, dependency/config/environment-aware invalidation, incremental verification plans, Failed Approach Intelligence, deterministic loop detection with user overrides, scope classification and completion/release assessment.
3. **Evidence cannot be self-declared.** `verified`, `accepted` and `completed` states require current passed evidence. Missing input data never becomes valid; it becomes `requires_revalidation`. Unknown changed files and affected release/security capabilities force a full verification campaign.
4. **Controlled experiments measured:** invalidation checks 13/13 passed; on a 6-capability / 6-test fixture a two-file change recommended the two affected tests and avoided 4 of 6 (66.7%) while all affected tests were still recommended; labeled loop fixture: 4 true positives, 0 false positives, 0 false negatives, precision 1.0, recall 1.0, with 5 negative scenarios and 0 flags; a template-note false positive exposed during UI seeding was fixed and added as a negative control.
5. **Task-aware context compiler:** on the 600-token fixture it covered all 5 critical items (objective, blocker, verified capability, failed approach, next action/change) while existing standard, fractal, recent-history and AIWG-only baselines covered 0 on that specific fixture. This is a fixture coverage result, not general retrieval or downstream task evidence. Estimated size 181 tokens vs standard 581; median latency 74.8 ms vs standard 14.4 ms (slower).
6. **Development Convergence Center added to the existing desktop app.** Seven tabs: Mission Control, Verified Capabilities, Loop Inspector, Change Impact, Completion Readiness, AIWG Integration, Development Efficiency. 25 real screenshots in `docs/screenshots/phase18/`, 0 console/page errors; reviewed Mission Control and Loop Inspector.
7. **Real-agent experiments and physical qualification are still not done.** No supported agent CLI or model API key is available here; KAMRUI is not reachable. No token-savings, task-completion or physical-machine claims are made.
8. **CI and packaging pass on the feature commit.** Run `52598586518` on `663343f`: Ubuntu 3.11/3.12 and Windows 3.11/3.12 each **217 passed, 1 skipped**; Windows standalone job passed (exe smoke, installer, silent install `[0.1.0b3]`, uninstall, portable ZIP, checksums).

## 1. AIWG integration status

- Optional integration is implemented and reversible. Fracktal does not import AIWG code, fork it or modify AIWG core.
- CLI: `fracktal integrate aiwg`, `--dry-run`, `--export`, `--status`, `--disable`, `--project-dir`, `--aiwg-dir`, `--db`.
- Python API: `aiwg.discover_installation()`, `aiwg.integration_status()`, `aiwg.integrate()`, `aiwg.remove_integration()`.
- Desktop: **Convergence → AIWG Integration** shows installation, version, manifest, connection and artifact sync counts.
- Existing import/status/export adapter preserved; MCP `aiwg_sync` preserved.

## 2. Supported AIWG versions

- Actual installed CLI found: **AIWG `2026.11.0` [stable]** at `C:\Users\goryg\.npm-global\aiwg.cmd`; package path `C:\Users\goryg\.npm-global\node_modules\aiwg`.
- Validated in Phase 11: `2026.12.6` built CLI. Both use the `.aiwg/` layout.
- Compatibility rule: `2026.*` reported as validated family; other versions reported as unknown, not rejected. Latest online stable release was **not checked** because registry/network lookup was unavailable in this session.

## 3. Actual installation and onboarding experience

Measured with real installed AIWG CLI in a temporary project (`phase18_results.json` → `aiwg_integration`):

1. `aiwg init --non-interactive --yes` exited 0 and created `.aiwg/aiwg.config`, `AIWG.md`, `WORKSPACE.md`.
2. `fracktal integrate aiwg` exited 0, imported `aiwg.config`, wrote `.aiwg/fracktal/integration.json` and `working-set.md`.
3. `.aiwg/aiwg.config` stayed byte-identical; `connected_after_setup: true`.
4. `fracktal integrate aiwg --disable` removed only Fracktal-owned files (`removal_clean: true`).
5. Dry run, path with spaces/Unicode, and foreign-file preservation are covered by tests.

Known onboarding gap: `aiwg init` creates `AIWG.md` and `WORKSPACE.md` at project root; the adapter currently imports artifacts inside `.aiwg/` only. After `aiwg use sdlc`, framework artifacts under `.aiwg/` are imported incrementally.

## 4. Implemented development intelligence capabilities

- **Mission and scope:** `project_missions` table; `set_mission/get_mission`; `evaluate_scope_change` returns `mandatory: false` always; new/optional/duplicate proposals need human approval; deferred items are distinguished.
- **Verified Capability Registry:** `capabilities` + append-only `evidence`; states proposed, planned, in_progress, implemented, verified, accepted, completed, blocked, invalidated, superseded, rejected, deferred. Evidence stores files, modules, dependencies, config, environment, acceptance criteria, source revision, test name, result, content hash, provenance and timestamp.
- **Dependency-aware invalidation:** `record_snapshot`, `change_impact`, `invalidate_evidence`, `incremental_verification_plan`. Snapshot history stores prior inputs; explicit human invalidation is audited.
- **Failed Approach Intelligence:** `record_failed_approach`, `find_failed_approaches` returns similarity, failure, root cause, conditions, changed conditions, evidence, alternatives, `viable_if`, and advisory status.
- **Loop detection:** repeated task/plan descriptions, repeated audits with identical inputs, repeated failed approaches, reopened similar decisions, edits without a passing test, scope growth. All advisory; `override_intervention` records accepted/overridden decisions.
- **Completion and release intelligence:** `assess_completion` maps criteria to current evidence, lists blockers, names smallest remaining tasks, and assesses `development_complete`, `internal_testing`, `private_beta`, `public_beta`, `production`. Public beta/production need project policy.
- **Context compiler:** `compile_context` returns objective, constraints, what already works, previous attempts, change impact, unresolved items, loop warnings, recommended next action, provenance and source ids; separates facts from advisory recommendations; keeps critical facts when budget is small.
- **Efficiency report:** observed verification counts, intervention outcomes, and actual token telemetry only when stored in event metadata; otherwise `unavailable`. No estimated savings reported as measured.
- **Interfaces:** CLI `fracktal convergence ...` (17 actions), 8 new MCP tools, desktop API `/api/convergence` and `/api/convergence/override`, 7-tab Convergence Center.

## 5–6. Loop detection results, false positives and false negatives

Controlled labeled fixture (`benchmarks/phase18/run_phase18.py`, not real agent logs):

- Positive kinds expected/detected: `repeated_task`, `repeated_audit_unchanged`, `repeated_failed_approach`, `reopened_decision`; `edits_without_progress` also detected in its separate project.
- True positives 4, false positives 0, false negatives 0 → precision 1.0, recall 1.0.
- Negative scenarios 5 (distinct tasks, edits followed by a passing test, unrelated decisions, a single failed approach, same test with changed inputs), plus 6 template-like ordinary notes; detected loop kinds in the negative project: none (`false_positive_scenarios: 0`).
- A real false positive appeared while seeding the desktop demo: 12 similar ordinary notes were flagged as a repeated task. Detection was tightened to explicit plan/task records and the negative control was added. This fixture result does not measure field precision on real agent sessions.

## 7. Evidence invalidation correctness

13/13 checks passed (`invalidation_correctness.accuracy: 1.0`): unchanged inputs valid; file changed invalidated and affected test recommended; fresh evidence valid; dependency/config/environment changes invalidated; missing dependency state requires revalidation; removed file invalidated; unknown changed file requires conservative campaign; explicit human invalidation invalidated.

## 8–9. Incremental verification results and context compiler evaluation

Incremental verification fixture:

- Baseline: 6 known tests, all not recommended when nothing changed.
- Change 2 of 6 files: recommended `test_module_1`, `test_module_4` only; avoided 4/6 tests (66.7%); affected-test recall 1.0; defect-detection check on the controlled change = all affected tests recommended.
- Unknown new file forced full campaign (`true`).
- Release/security-sensitive capabilities and incomplete tracking force full campaign by design. Security, regression and acceptance gates are never skipped by file hashes alone.

Context fixture (600-token budget, 150 historical events, 20 decisions, 1 verified capability, 1 failed approach, 1 blocker):

| Compiler | Estimated tokens | Median latency | Critical items covered (5 max) |
| --- | --- | --- | --- |
| Task-aware convergence compiler | 181 | 74.8 ms | 5 |
| Existing standard context | 581 | 14.4 ms | 0 |
| Existing fractal context | 149 | 27.3 ms | 0 |
| Recent history only | 66 | 3.0 ms | 0 |
| AIWG-only fixture | 45 | n/a | 0 |

The coverage column is specific to this fixture: existing builders prioritize checkpoints, decisions and search hits, while the fixture's mission/blocker/failed approach were stored in convergence tables. No downstream task outcome or provider token claim is made. The compiler is slower than existing builders.

## 10–14. Actual agent task completion, tokens, redundant work, time and A/B/C/D comparison

**Not run.** No supported agent CLI (Claude Code, Codex, Cursor agent) or model API key is present. Ollama CLI exists but its server was not ready and no usable agent harness/model was confirmed. Therefore:

- Task completion rates: unavailable.
- Actual input/output tokens: unavailable.
- Redundant-work reduction on real agents: not measured.
- Time-to-completion comparison: not run.
- AIWG-only vs AIWG-plus-Fracktal: not run.
- Controlled fixture results above are not substitutes for real-agent evidence.

## 15. Fractal-native retrieval results

No new fractal compression algorithm was added. Existing FRK3 and fractal context are preserved and tested. Controlled context comparison shows existing fractal context at 149 estimated tokens / 27.3 ms vs standard 581 tokens / 14.4 ms on the fixture. No claim that recursive compression improves intelligence or retrieval; no new controlled fractal retrieval benchmark was completed in this phase.

## 16. Phase 17 versus Phase 18 performance

- Phase 17 million-record results are unchanged and not re-run because no storage or retrieval architecture was changed: search median 318.6 ms; standard context 25.3 ms warm / 656 ms cold; fractal 59.4 ms warm / 1,331 ms cold; session 20.6 ms warm; health 2,612 ms cold; peak RSS 121.6 MB; DB about 3.63 GB (`docs/beta/stress_phase17.json`).
- Phase 18 new-tool latency: context compiler median 74.8 ms on the small fixture; desktop Convergence endpoint bounded by stored project data. Schema v7 adds tables/indexes only.
- No million-record Phase 18 benchmark was run; no stretch target is claimed. 10M records was not attempted.

## 17. Physical hardware qualification

- **CyberGeek (Windows):** desktop screenshots, CLI and experiments ran on the local Windows host. No separate packaged-install qualification or physical upgrade run in this session.
- **KAMRUI:** not reachable. No independent Linux installation, million-record or sustained qualification result exists. No physical qualification is claimed from CI.

## 18. Actual application screenshots

`docs/screenshots/phase18/` contains 25 PNGs from the running desktop on this Windows host with seeded demo data: 15 existing views, mobile dashboard, plus Mission Control (`convergence.png`) and six tab screenshots (`convergence-capabilities.png`, `convergence-loops.png`, `convergence-impact.png`, `convergence-completion.png`, `convergence-aiwg.png`, `convergence-efficiency.png`). Capture reported 0 console/page errors. Mission Control and Loop Inspector were visually reviewed; layout follows the Larity Labs palette and no text overlap was seen. Other tabs were captured but not individually visually reviewed.

## 19. Security findings

See `docs/beta/security_phase18.md`. Key properties: evidence-backed states, append-only evidence, conservative invalidation, advisory-only loops and failed approaches, human authority over scope, project isolation, AIWG writes limited to `.aiwg/fracktal/`, existing desktop auth/CSRF/Host/Origin controls reused, no stored-text execution, no external calls. Residual limits: deterministic heuristics can misfire; provenance is not signed; local write access can add evidence.

## 20. CI and packaging status

- **Run `52598586518` on `663343f`: success, all five jobs.**
  - ubuntu-latest / Python 3.11: 217 passed, 1 skipped (44.24 s)
  - ubuntu-latest / Python 3.12: 217 passed, 1 skipped (53.61 s)
  - windows-latest / Python 3.11: 217 passed, 1 skipped (124.15 s)
  - windows-latest / Python 3.12: 217 passed, 1 skipped (132.72 s)
  - Windows standalone build (exe + installer): success; smoke test expected `0.1.0b3`, silent install output `[0.1.0b3]`, `Silent install/uninstall OK`, portable ZIP and checksums uploaded.
- Windows artifacts from run `52598586518`:
  - `fracktal.exe`: `a9ae7bd4274ed7fc1d47fdccc0cca6bce44bd0a3dc66315b9c5274a92d9ded60`
  - `Fracktal-Setup-0.1.0-beta.3.exe`: `cc446700e4666f20611dafcd573f1cd6f12c90f670e8792c64db89faba967801`
  - `Fracktal-0.1.0-beta.3-windows-x64-portable.zip`: `d592e2bb2aa9e113b5fc124a344692694ae74af1f78a33780f3eefac6c2bfbe8`
- Linux packages/wheel/sdist in `dist/` are from Phase 17 and were not rebuilt because package code changed (Phase 18 Python module is new; a rebuild is an optional packaging follow-up, not a blocker for the branch).
- Local full suite on this host: 208 passed, 10 failed; all 10 failures are missing local optional packages `mcp`, `brotli` or plotly (plus their dependent diagnostics/MCP tests). The 14 new Phase 18 tests passed locally; CI with requirements installed passed all 217.

## 21. Commit hashes

- Phase 17 validated head: `99a1a94`.
- Phase 18 feature commit: `663343f2b66c08298b0fb08e5e5c27a1638c6224` (CI run `52598586518` success).
- Report/docs commit follows `663343f` on the same branch.

## 22. Reproducible experiment commands

```bash
python -m pytest -q tests/test_phase18_convergence.py
python benchmarks/phase18/run_phase18.py --out docs/beta/phase18_results.json
fracktal integrate aiwg --status
fracktal convergence mission-set --project-id demo --objective "Ship beta" --criteria '[{"id":"c1","text":"installer works","capability":"windows installer"}]'
fracktal convergence capability-add --project-id demo --name "windows installer"
fracktal convergence verify --project-id demo --name "windows installer" --result passed --test test_install --files '{"a.iss":"h1"}'
fracktal convergence plan --project-id demo
fracktal convergence completion --project-id demo
fracktal convergence context --project-id demo --task "verify installer" --token-budget 600
python scripts/capture_phase18_tabs.py "<desktop url>" docs/screenshots/phase18
```

## 23. Remaining verified blockers

1. **Real-agent convergence experiments (Gate D):** need a supported agent CLI or model API key and a matched A/B/C/D trial run with held-out tasks and negative controls. No task-success or token-savings claim exists.
2. **Physical qualification (Gate E):** KAMRUI independent Linux installation/performance/transfer/reboot and CyberGeek packaged-install/upgrade/AIWG/Freebuff live use have no result files.
3. **AIWG latest stable check:** installed `2026.11.0` is validated; latest online stable release was not verified due unavailable network lookup.
4. **AIWG root docs ingestion gap:** `AIWG.md` and `WORKSPACE.md` created at project root by `aiwg init` are not imported; `.aiwg/` artifacts are imported.

## 24. Explicitly deferred optional improvements

- Context compiler latency optimization (currently slower than existing builders) and caching.
- Semantic loop detection or supplementary matching beyond deterministic rules.
- Predictive context preparation and measured cache hit/wasted-preparation analysis.
- Fractal-native indexing/retrieval experiments with controlled comparisons.
- 10M-record and Phase 17 stretch performance targets; 72 h soak.
- Distributed selective knowledge exchange expansion beyond existing transfer.
- Root AIWG docs ingestion; upstream AIWG proposal if hooks/events are needed.
- Linux package rebuild with Phase 18 module; code signing certificate.
- Historical development replay corpus from LARI/GreyFrame/SymGo (no authorized logs available here).

## 25. Evidence-backed product readiness verdict

**Phase 18 is not fully complete against its own gate set.** Gate A (baseline and AIWG boundaries), Gate B (development intelligence), Gate C (context and AIWG integration) and the deterministic/security/packaging parts of Gate E are implemented with passing tests and green CI. Gate D (real-agent convergence experiments) has not run, and physical Gate E qualification is absent. The engine is a usable local beta feature and should not be marketed with convergence savings or autonomous completion claims yet. No Phase 19 work is proposed; the smallest necessary next actions are (1) run real-agent A/B/C/D experiments on a machine with agent CLIs/model access using the existing harness plus convergence tools, and (2) run the prepared physical qualification on KAMRUI and packaged Windows on CyberGeek.

---

*Fracktal is a Larity Labs product. Infinite projects. Finite context. Build forward. Never in circles.*
