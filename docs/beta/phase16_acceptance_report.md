# Fracktal Phase 16 acceptance report

**Product:** Fracktal, a Larity Labs product.
**Release:** `0.1.0b3` / `0.1.0-beta.3` / installer `0.1.0.3`.
**Branch:** `freebuff/f9c4d2fb99edf1fb7950a9fe` (not merged to `main`).
**Date:** 2026-12-29.
**Rule used here:** every number comes from a real stored or measured result on
this VM, or is marked as blocked. Nothing is estimated unless it says so.

## Highlights

- **Search at 100k records:** median cold **14.18 ms** (was 61.61 ms), warm
  **0.88 ms**. Search now plans candidates with FTS5 and caches results by
  database write generation.
- **Context and session at 100k:** standard context **27.99 ms** (was 367.9 ms),
  fractal context **32.75 ms** (was 582.15 ms), session restore **1.81 ms**
  (was 104.84 ms).
- **Bounded export:** 100,005 records exported with **0.0 MB** RSS growth and
  **96.8 MB** peak process RSS (was 390.9 MB).
- **Transfer security:** new AES-256-GCM + scrypt envelope (v2), legacy v1 files
  still decrypt, 12 security tests pass.
- **Diagnostics Center:** new backend and desktop view with Quick, Standard and
  Advanced presets, confirmation for the heavy run, cancel, history and report.
- **Larity Labs identity:** new palette and typography in CSS, charts, assets,
  wizard bitmaps and docs. Browser screenshots were **not recaptured** here
  (Chromium system libraries unavailable in the VM); Phase 15 screenshots show
  the previous blue theme.
- **Still blocked and not claimed:** physical CyberGeek and KAMRUI results,
  real-agent runs, repository transfer to `laritylabs/FRACKTAL`, Windows
  installer build (CI only), code signing, narrated video.

## 1. Scope delivered

| Area | Status | Evidence |
| --- | --- | --- |
| Larity Labs branding | Done (no browser review) | `fracktal/desktop_assets/style.css`, `core.js`, `views-intel.js`, `views-ops.js`, `views-diag.js`, `diag.css`, `branding/`, `packaging/fracktal-wizard*.bmp`, `docs/beta/branding.md` |
| Repository migration check | Blocked (admin) | `docs/beta/repository_transfer.md` |
| Phase 15 baseline freeze | Done | `docs/beta/phase16_baseline_reproduced.json`, `docs/beta/performance_scalability.json` |
| Performance optimization | Done with two missed targets | `docs/beta/phase16_performance.json`, `docs/beta/phase16_performance.md` |
| Extreme stress testing | See stress section | `docs/beta/stress_phase16.json`, `docs/beta/stress_phase16.md` |
| Physical hardware qualification | Blocked | `docs/beta/physical_qualification.md`; no result JSON exists |
| Real-agent qualification | Blocked | `docs/beta/real_agent_eval_phase16.json` (`status: blocked`), `docs/beta/real_agent_qualification.md` |
| Automatic memory acquisition | Pack generator + policy | `scripts/agent_pack/generate_pack.py` (AGENTS.md snippet, MCP config, auto-capture policy, secret redaction) |
| Diagnostics Center | Done | `fracktal/diagnostics.py`, `fracktal/desktop_assets/views-diag.js`, `tests/test_phase16_diagnostics.py` |
| Transfer security audit | Done (internal) | `fracktal/transfer.py`, `docs/beta/security_phase16.md`, `tests/test_phase16_transfer_security.py` |
| UX redesign | Done (no browser review) | New CSS/JS theme, Diagnostics view, blue colors replaced in charts |
| Daily-driver onboarding | Checked | `scripts/demo_daily_driver.py` ran under Phase 16 code: fresh-process recovery `recovery_ok: True` (`docs/beta/daily_driver_demo.json`) |
| Beta.3 packaging | Done for Linux/wheel; Windows from CI | `dist/`, `SHA256SUMS.txt` |
| Final report | This file | |

## 2. Performance summary (100,000 records)

Full table with cold/warm, min, p95, p99, max and the Phase 15 baseline:
`docs/beta/phase16_performance.md`.

| Target | Result | Verdict |
| --- | --- | --- |
| Search < 20 ms | cold median 14.18 ms; warm median 0.88 ms; **cold p95 56.83 ms** | Median pass; p95 **fail** (common single-token queries) |
| Standard context < 50 ms | cold median 27.99 ms | Pass |
| Fractal context < 100 ms | cold median 32.75 ms | Pass |
| Session restore < 30 ms | cold median 1.81 ms | Pass |
| Incremental health < 100 ms | cached 0.65 ms; cold full recompute 766.5 ms | Cached pass; cold **fail** |
| Interactive RAM < 100 MB | 96.8 MB peak in fresh process | Pass (marginal) |
| Bounded export | 0.0 MB RSS growth, 3.97 s for 100,005 records | Pass (slower than before) |

Also measured at 100k: Atlas 18.12 ms; retention dry run 98.9 ms; DB 223.6 MB
(was 185.8 MB) because of five new indexes.

## 3. Stress testing

Full report with tables: `docs/beta/stress_phase16.md`. Raw data:
`docs/beta/stress_phase16.json`. The Linux VM hit its cloud resource limit
during the concurrency step, so the remaining steps ran on the Windows desktop
host (16 logical CPUs, 29.6 GB RAM). Simulated clients are worker threads that
call the real Store API. They are not LLM agents.

- **Record scale:** 100,000 physical records completed (seeded in 18.172 s,
  DB 356.2 MB). Search median 44.951 ms, standard context 59.988 ms, fractal
  context 124.18 ms, session 44.704 ms, peak RSS 89.3 MB. The 1,000,000-record
  database was seeded (1,000,000 physical records, 245.588 s, 3,422.6 MB) but
  its measurement timed out at 600 s on the 2 vCPU VM. **Largest completed
  scale: 100,000 records.** 10M, 100M and 1B were not run (VM disk and CPU).
- **Concurrency:** 1 to 500 simulated clients completed on the Linux VM;
  1,000 simulated clients completed on the Windows host (1,019 operations,
  141.685 s, 219 errors including 215 `database is locked`, p95 136,954 ms,
  peak RSS 2,462 MB). 1 to 100 clients had 0 lock errors. Largest completed
  level: **1,000 simulated clients**. Write lock contention at 500 and 1,000
  is a real SQLite single-writer limit.
- **Soak:** 1-minute preliminary run completed on the Windows host: 1,636
  operations, 27.2 ops/s, 439 physical records, 7 verifications, 0 errors,
  0 verification failures, peak RSS 99.13 MB, final integrity OK. State file is
  resumable. The 72-hour soak was not run here.
- **Failure injection:** **11/11 scenarios pass** on the Windows host:
  interrupted writes (42/42 acked records verified after kill), WAL shutdown
  (40/40 verified), interrupted compaction, backup during writes, 52/52
  encrypted and 20/20 plain archive mutations rejected, corrupted DB copies
  (0 silent failures), adversarial inputs, invalid references, lock
  contention, and simulated disk full (SQLite `max_page_count`). Low-memory
  simulation was skipped on Windows because POSIX `RLIMIT_AS` is not
  available there.
- **Harness fixes made during this run:** Windows RSS and memory reporting,
  SIGKILL fallback, kill-after-first-ACK for crash tests (earlier Windows run
  killed children before their first write and proved nothing), and private
  record verification with the owning agent id. Stress toolkit tests: 7
  passed.

## 4. Security audit summary

Details: `docs/beta/security_phase16.md`.

- AEAD: AES-256-GCM with 128-bit tag. Key from scrypt (`n=2^15`, `r=8`, `p=1`,
  16-byte random salt) by default; PBKDF2-SHA256 (600,000 iterations) is an
  option. KDF parameters are bounded on read.
- Nonce: 12 random bytes per envelope (96-bit).
- Authentication: envelope header (`format`, `version`, `kdf`, `nonce`,
  `project_id`, `created_at`, algorithm) is used as AAD. Any change to header,
  nonce, ciphertext or tag fails decryption.
- Metadata: encrypted envelopes carry no plaintext record, decision or
  checkpoint data. Format version, KDF parameters, salt and nonce stay visible
  because decryption needs them.
- Replay and conflicts: `bundle_id`, sha256 manifests and the existing
  duplicate / fast-forward / `skip` / `keep-both` / `fail` conflict rules are
  unchanged and covered by `scripts/demo_cross_machine.py` (9/9 steps pass).
- Backward compatibility: format v1 files decrypt read-only; a version-2
  archive cannot be read as v1. Atomic file writes are kept.
- Known gap: no external audit. Strong passphrases and trusted transport are
  still required. Windows CI must bundle `cryptography` (hidden imports added
  to `packaging/fracktal.spec`; the Windows artifact was not built in this VM).

## 5. Diagnostics Center

- `fracktal/diagnostics.py`: hardware info, database health with
  `PRAGMA quick_check`, active operations, truthful agent health, cache
  statistics, presets Quick (60 records), Standard (2,000) and Advanced
  (20,000, needs `confirm: true`), resource estimates, background thread with
  cancellation, history in `diagnostic_runs`, report export, explanation text.
- Desktop: `GET /api/diagnostics`, `POST /api/diagnostics/run`,
  `GET /api/diagnostics/run/<id>`, `POST /api/diagnostics/run/<id>/cancel`,
  `GET /api/diagnostics/history`, `GET /api/diagnostics/report`, plus
  `views-diag.js` and `diag.css`.
- No extreme defaults. Charts use measured values only.
- Tests: `tests/test_phase16_diagnostics.py` (10 tests, pass). The new view was
  **not** opened in a browser during this VM session (see limitations).
- Windows fixes found while running on the desktop host: `resource` import
  is now optional and RSS uses the Windows process working set; the benchmark
  store is closed and temp database files are removed with retries before the
  run ends. Re-run of perf, stress-toolkit and diagnostics tests on Windows:
  **25 passed**.

## 6. Branding

- Palette: `#050908` background, `#00FF66` accent, `#F0F0E6` text, `#344039`
  borders. Fonts: Aptos / Segoe UI interface, Georgia headings, Cascadia Code
  technical labels.
- `fracktal/desktop_assets/style.css` was rewritten. Blue literals were
  replaced in `core.js`, `views-intel.js`, `views-ops.js` and the server's
  unauthenticated page.
- New `branding/larity-labs-mark.svg` (+ 256/512 PNG). Regenerated logo, icon,
  favicon, social preview, wordmark, desktop assets and installer wizard
  bitmaps. `branding/fracktal-logo.svg` is the Fracktal mark; the LARI glyph is
  not reused.
- Tests `tests/test_desktop.py` and `tests/test_phase14_product.py` pass.

## 7. Qualification tooling added

- `scripts/qualify_cybergeek.ps1` and `scripts/qualify_kamrui.sh` updated to
  `0.1.0b3` / `0.1.0-beta.3` / `0.1.0.3`.
- `scripts/build_qualification_bundle.py`: builds a zip with artifacts from
  `dist/`, the qualification scripts, docs, checksums and `README_QUALIFY.md`.
  Local run with `--allow-missing-artifacts` produced
  `dist/fracktal-qualification-bundle-0.1.0-beta.3.zip` (Windows artifacts are
  built by CI and were not present locally).
- `scripts/run_real_agent_eval.py`: 24 scenarios (13 calibration, 11 held-out),
  4 conditions, provider-reported tokens only; without an agent it wrote
  `docs/beta/real_agent_eval_phase16.json` with `status: blocked` and a
  96-prompt pack.
- `scripts/agent_pack/generate_pack.py`: onboarding files for Freebuff, Codex,
  Claude Code, Cursor and generic clients, automatic capture instructions and
  secret redaction (`capture_text`, `redact_secrets`).
- Tests: `tests/test_phase16_qualification.py` (4 tests, pass).

## 8. Repository transfer

Read-only check on 2026-12-29:

| Check | Result |
| --- | --- |
| `GET https://api.github.com/repos/laritylabs/FRACKTAL` | 404 (no duplicate) |
| `GET https://api.github.com/repos/Betti-Labs/FRACKTAL` | 200 |
| `command -v gh` | not installed |
| Admin GitHub authorization | none in VM |

Status: **blocked**. Admin steps are in `docs/beta/repository_transfer.md`. No
transfer was attempted and no repository was created.

## 9. Tests and checks

- Full suite: `.venv/bin/python -m pytest -q` → **195 passed, 1 skipped,
  1 failed in 479.13 s**. The single failure was `tests/test_product.py` still
  asserting the old version string `0.1.0b2`; it was updated to `0.1.0b3` and
  re-run (`1 passed in 27.60 s`). Result after the fix: **196 passed, 1 skipped**
  (the skip is the optional plotly notebook test).
- New Phase 16 test files (all pass):
  `tests/test_phase16_transfer_security.py` (12),
  `tests/test_phase16_diagnostics.py` (9),
  `tests/test_phase16_perf.py` (9),
  `tests/test_phase16_qualification.py` (4),
  `tests/test_phase16_stress_runner.py` (7).
- Focused suites passed: store/product/phase13/desktop/phase15/diagnostics/
  transfer (89 passed), brand/desktop (21 passed earlier), cross-machine demo
  (`scripts/demo_cross_machine.py`) 9/9 steps pass, daily-driver recovery
  `recovery_ok: True`.
- `bash -n scripts/qualify_kamrui.sh` passes. The PowerShell qualification
  script was not run on the physical CyberGeek (not reachable).
- On the Windows desktop host (Python 3.13.2):
  `python -m pytest tests/test_phase16_stress_runner.py -q` → **7 passed**.
  The stress soak and failure-injection steps ran here (see section 3).
- Phase 16 UI and Diagnostics view were **not** reviewed in a browser in this
  session (Chromium system libraries unavailable on the Linux VM).

## 9a. GitHub Actions CI

Pushed branch: `freebuff/fracktal-mcp-production-revival-plan` on
`Betti-Labs/FRACKTAL` (not merged to `main`).

- Workflow update `.github/workflows/ci.yml` (version `0.1.0b3`, artifact
  names `0.1.0-beta.3`) is committed locally but **could not be pushed**: the
  GitHub OAuth token in use has no `workflow` scope. GitHub rejects any push
  that changes a workflow file. The remote branch runs the Phase 15 workflow.
- First CI run `52516185037` (commit `d1593bb`):
  - `ubuntu-latest / Python 3.11` and `ubuntu-latest / Python 3.12`: **pass**.
  - `windows-latest / Python 3.11` and `windows-latest / Python 3.12`:
    **fail**, 1 of 196 tests failed. `test_phase16_qualification.py` called
    `bash -n scripts/qualify_kamrui.sh`; on the Windows runner `bash` in PATH
    was the WSL stub, not Git Bash. Fixed by selecting Git Bash explicitly.
    All other Windows tests passed (195 passed, 1 skipped).
  - `Windows standalone build (exe + installer)`: **fail** in `Smoke test
    standalone exe`. The exe printed `0.1.0b3`; the remote Phase 15 workflow
    checks for `0.1.0b2`. The wheel, bundle and exe build steps passed, so
    `cryptography` bundled correctly.
- Second CI run `52517335875` (commit `f4857b8`, with the Windows bash test
  fix): `ubuntu-latest / Python 3.11` **pass**, `windows-latest / Python
  3.11` **pass**, `ubuntu-latest / Python 3.12` **pass**, `windows-latest /
  Python 3.12` **pass**. `Windows standalone build (exe + installer)` still
  **fails** at `Smoke test standalone exe` for the same reason: the remote
  workflow checks for `0.1.0b2`. All four test jobs are green.
- To finish: run `gh auth refresh -s workflow`, then push the local
  `.github/workflows/ci.yml` change (or let the PR branch include it) and
  re-run CI. The Windows installer and portable zip artifacts are produced by
  that job and are not in the local `dist/`.

## 10. Packages and checksums

Built on the Windows desktop host (Python 3.13.2) with
`python scripts/build_release.py` after bumping to `0.1.0b3`, then
`python scripts/build_qualification_bundle.py --allow-missing-artifacts`:

| File | Bytes | SHA-256 |
| --- | ---: | --- |
| `fracktal-0.1.0-beta.3-linux-x86_64.tar.gz` | 297,231 | `77037eb2b2a8f34b422627d158e1e7bc1be63381bbc15851c5935529c5e116ce` |
| `fracktal-mcp-0.1.0-beta.3-bundle.zip` | 10,406,544 | `93dfb335472106568c20051877acb2241326f53de05c6b6fe00867ecae3396b5` |
| `fracktal_mcp-0.1.0b3-py3-none-any.whl` | 269,736 | `ee06f7a9285cc188a214cc5342c04532a4f01a346bbfc3c2431307dba2a260ff` |
| `fracktal_mcp-0.1.0b3.tar.gz` | 2,608,520 | `fd214b3c04d2a33c6f14e8ab162b18d803acacb3099cbf3dfda4bc6d5b2adbb4` |
| `fracktal-qualification-bundle-0.1.0-beta.3.zip` (no Windows artifacts locally) | 327,933 | `f276dfe338435b2d3ffbec5fcd980111a22db06d9a620009c6a587df86a50f6d` |

`dist/SHA256SUMS.txt` and `dist/release_manifest.json` are written by the
build script. A separate `SHA256SUMS.txt` entry for the qualification bundle
is generated when the bundle is built on a machine with all artifacts.

Windows installer (`Fracktal-Setup-0.1.0-beta.3.exe`) and portable zip are
built by the `windows-standalone` CI job and are not in the local `dist/`.
Code signing is not available.

## 11. Blockers and limits (not claimed as done)

1. Physical CyberGeek and KAMRUI qualification: unreachable from this VM.
2. Real-agent evaluation: no agent CLI or model key here. No task success or
   provider token numbers exist.
3. Repository transfer: no admin authorization.
4. Windows binary, installer and portable zip: built by CI only. The Windows
   standalone build step passed in CI, but the installer and portable zip did
   not run because the remote workflow still checks for `0.1.0b2`; pushing the
   updated workflow needs a token with `workflow` scope. Not verified on
   Windows by a full installer run in this session.
5. Phase 16 screenshots: not recaptured; headless Chromium failed to start
   because `libglib-2.0.so.0` and other system libraries are missing in the VM
   and apt is not permitted. Visual review of the new palette is pending.
6. Screen recording: no recorder in the VM.
7. Cold search p95 on common single tokens and cold health recompute at 100k
   exceed their targets (see section 2).
8. `10M`/`100M`/`1B` record stress targets were not tested because of VM
   disk/RAM limits. The 1M record database was seeded, but its measurement
   timed out at 600 s on the 2 vCPU VM. Largest completed scale: 100,000.
9. Low-memory failure injection was skipped on Windows (`RLIMIT_AS` is
   POSIX-only). The 72-hour soak was not run; only a 1-minute soak was run.

## 12. Reproduce

```bash
# Performance benchmark (1k/10k/100k)
python benchmarks/phase16_perf.py --sizes 1000,10000,100000

# Stress campaign
python benchmarks/stress_phase16/run_phase16_campaign.py

# Remaining stress steps run individually
python benchmarks/stress_phase16/soak_phase16.py --minutes 1 --out docs/beta/stress_phase16.json
python benchmarks/stress_phase16/failure_phase16.py --out docs/beta/stress_phase16.json
python benchmarks/stress_phase16/concurrency_phase16.py --clients 1000 --out docs/beta/stress_phase16.json

# Transfer security and cross-machine demo
python -m pytest tests/test_phase16_transfer_security.py -q
python scripts/demo_cross_machine.py

# Real-agent report (blocked without an agent)
python scripts/run_real_agent_eval.py --output docs/beta/real_agent_eval_phase16.json

# Release build
python scripts/build_release.py
python scripts/build_qualification_bundle.py --allow-missing-artifacts
```
