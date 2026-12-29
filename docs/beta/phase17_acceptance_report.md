# Fracktal Phase 17 Acceptance Report

**Product:** Fracktal, a Larity Labs product.
**Release:** `0.1.0b3` / `0.1.0-beta.3` (no version bump in Phase 17).
**Branch:** `freebuff/fracktal-mcp-production-revival-plan`.
**Rule:** every number is measured. Missing results are listed as not run.

## Highlights

1. **Repository migration is complete.** `LarityLabs/FRACKTAL` (GitHub
   repository ID 1030332947) is canonical. The old `Betti-Labs/FRACKTAL` URL
   redirects to the same repository ID. The local `origin` points to the new
   repository. Active docs, package metadata, installer URL and issue templates
   use the new URL. Git history, MIT license, `NOTICE` and Betti Labs
   attribution are preserved.
2. **Write contention is fixed for the supported range.** Through 128
   independent client processes there were 0 errors, 0 database-lock errors,
   0 lost acknowledged writes and OK integrity. At 500 and 1,000 clients the
   store returns explicit retryable `StoreBusyError` rejections plus some busy
   errors instead of hanging. 0 acknowledged writes were lost at every level.
3. **The Phase 16 million-record timeout is explained and fixed.** The cause
   was `memory_health` reading full rows for duplicate and stale scans. With
   schema v6 covering indexes and targeted queries, the 1M measurement
   completed in 14.46 s total (health 2.61 s instead of more than 10 minutes).
4. **The UI was reviewed from the running app on Windows.** 15 screenshots of
   the Larity Labs palette were captured with 0 console/page errors in
   `docs/screenshots/phase17/`.
5. **CI version checks no longer hardcode beta versions.** The workflow derives
   all version strings from `fracktal.__version__`, and the installer version
   comes from a generated `packaging/version.iss`. **The workflow change is
   committed locally but not yet pushed** because the current GitHub OAuth token
   lacks the `workflow` scope. CI results for Phase 17 are therefore pending.

## 1. Official repository and remote

| Check | Result |
| --- | --- |
| `gh api repos/LarityLabs/FRACKTAL` | ID 1030332947, default branch `main` |
| `gh api repos/Betti-Labs/FRACKTAL` | Same ID 1030332947 (redirect) |
| `git remote -v` | `origin https://github.com/LarityLabs/FRACKTAL.git` |
| Duplicate repository created | No |
| Push of local commits | Blocked: token scopes `gist, read:org, repo` do not include `workflow`; requirements for a workflow file change are rejected by GitHub |

Local commits on the branch include the Phase 16 work, the migration and CI
version changes, and the Phase 17 changes in this report.

## 2. CI results

The branch was pushed to `LarityLabs/FRACKTAL` on 2026-12-29. Two runs ran:

- **Run `52535655859` on `ac6040b`: failure.** The four test jobs failed only
  on the old schema assertion in `tests/test_phase13_hardening.py` (`'3' ==
  '6'`). The Windows standalone job passed in that run.
- **Fix commit `d50a041`:** the test now compares against `SCHEMA_VERSION`.
- **Run `52536394592` on `d50a041`: success.** All five jobs passed:

| Job | Result | Evidence |
| --- | --- | --- |
| `ubuntu-latest / Python 3.11` | success | 203 passed, 1 skipped |
| `ubuntu-latest / Python 3.12` | success | 203 passed, 1 skipped |
| `windows-latest / Python 3.11` | success | 203 passed, 1 skipped |
| `windows-latest / Python 3.12` | success | 203 passed, 1 skipped |
| `Windows standalone build (exe + installer)` | success | wheel, sdist, exe, exe smoke test, Inno Setup installer, silent install, diagnostics, uninstaller, portable ZIP, SHA-256 checksums, artifact upload |

Windows standalone evidence from run `52536394592`:

- `fracktal version` expected and returned `0.1.0b3` (from `fracktal.__version__`).
- Setup, diagnostics and MCP connection test exited 0.
- Installer built with Inno Setup 6; silent install produced
  `Installed version output: [0.1.0b3]`; diagnostics exited 0; the uninstaller
  exited 0 and `Silent install/uninstall OK` was printed.
- Portable ZIP and checksums were staged and uploaded.
- Run URL: `https://github.com/LarityLabs/FRACKTAL/actions/runs/52536394592`
- Artifact: `fracktal-windows-standalone` (ID 18151896123, 97,564,844 bytes),
  `https://github.com/LarityLabs/FRACKTAL/actions/runs/52536394592/artifacts/18151896123`

Note: the workflow tests silent install, diagnostics and uninstall. It does not
contain a separate automated upgrade-install step; upgrade memory preservation
is covered by the CLI upgrade tests. No code signing is done (unsigned).

Follow-up docs commit `1df9ded` started run `52537605771`. Four jobs passed.
The Ubuntu Python 3.12 job was stopped by a GitHub runner shutdown signal
(exit 143) during the test step, with no test failure logged; that run was
cancelled. The same tests and build passed in run `52536394592` on `d50a041`.

## 3. Performance: Phase 16 versus Phase 17

At 100,000 records (Phase 16 evidence, unchanged): search median 14.18 ms cold
/ 0.88 ms warm; standard context 27.99 ms; fractal 32.75 ms; session 1.81 ms;
peak RSS 96.8 MB.

At 1,000,000 records (Phase 17, Windows 16 CPU / 29.6 GB RAM, schema v6, fresh
measurement process):

| Metric | Measured |
| --- | --- |
| Physical records | 1,000,000 |
| Seed time | 675.216 s (1,481 records/s) |
| DB after seed / after indexes | 3,422.6 MB / 3,628.3 MB |
| Search median (10 queries, all projects) | 318.6 ms (p95/max 608.7 ms) |
| Search median, project scope | 496.2 ms |
| Standard context | 656.1 ms cold / 25.3 ms warm |
| Fractal context | 1,330.7 ms cold / 59.4 ms warm |
| Session restoration | 26.5 ms cold / 20.6 ms warm |
| Memory health | 2,612.1 ms cold full analysis |
| Retention dry run | 989.0 ms |
| Atlas | 73.1 ms |
| Peak RSS | 121.6 MB |
| Measure wall time | 14.46 s |

Targets met at 1M: session restoration (<100 ms), peak RSS (<256 MB), warm
context (both <150 ms standard and <200 ms fractal). Targets not met: search
median (<100 ms) and cold context/health. Cold costs at 1M are dominated by
reading a 3.6 GB database; the retrieval cache keeps repeated queries under
1 ms at 100k. Candidate truncation was not used to game latency.

## 4–6. Concurrency and lock errors

See `stress_phase17.md` for the full table. Key points:

- 1 to 128 clients: 0 errors, 0 lock errors, 0 rejected, 0 lost writes.
- 128 clients: 768 ops, 55.7 ops/s, median 489 ms, p95 2.42 s.
- 256 clients: 69.9 ops/s, p95 7.46 s, 1 busy error.
- 500 clients: 74.3 ops/s, p95 10.2 s, 157 errors (81 explicit overload
  rejections, 76 busy errors).
- 1,000 clients: 44.8 ops/s, p95 18.2 s, 551 errors (489 explicit overload
  rejections, 61 busy errors, 1 maintenance error).
- Phase 16 at 1,000 single-process threads: 7.2 ops/s, p95 136.9 s, 215 lock
  errors, RSS 2.46 GB. The client model differs; compare with care.
- Supported envelope for zero errors on this workload/host: up to 128 simulated
  clients; up to 16 clients for sub-0.5 s p95.

## 7–9. Scale, sustained throughput, RAM and storage

- Largest completed: **1,000,000 records**. 10M was skipped: 3.6 GB DB at 1M
  and about 27 GB free disk; 10M would need roughly 36 GB plus WAL.
- Peak interactive RSS at 1M: 121.6 MB. Storage: 3,804.5 bytes/record.
- No new sustained soak was run in this session. The resumable runners support
  10 min, 1 h, 6 h, 24 h and 72 h. The only measured soak remains Phase 16:
  1 minute, 1,636 ops, 27.2 ops/s, 0 errors, peak RSS 99.13 MB.

## 10. Retrieval quality

No retrieval candidate truncation was introduced. Phase 17 changed only the
health/duplicate/stale queries and write coordination. The existing retrieval
tests and Phase 16 quality checks pass. No new held-out retrieval comparison
was run.

## 11–12. Physical CyberGeek and KAMRUI

- **CyberGeek (Windows):** this session runs on the local Windows host
  (16 logical CPUs, 29.6 GB RAM). Desktop, screenshots, concurrency and the
  1M benchmark ran here. The packaged installer qualification script
  (`scripts/qualify_cybergeek.ps1`) was not run as a separate packaged
  install in this session; the installer itself still needs a green CI run.
- **KAMRUI (Linux):** not accessible from this session. No result JSON exists.
  The runner `scripts/qualify_kamrui.sh` and bundle builder are prepared.

## 13–14. Real-agent results and token savings

Not run. No supported agent CLI or model API key is available in this
environment. No task-completion or token-savings numbers are claimed. The
24-scenario suite and `scripts/run_real_agent_eval.py` remain ready for a
machine with agents and keys.

## 15. Cross-machine continuity

Not run between the two physical machines in this session. The Phase 16
AES-256-GCM transfer tests and the simulated two-node demo pass.

## 16. Security review

Internal review in `docs/beta/security_phase17.md`: no acknowledged write
before COMMIT, overload rejection leaves no rows, fairness and bounded waits,
isolation/permissions preserved, integrity OK under load. Residual risks:
occasional cross-process busy errors at high client counts, default 30 s busy
timeout, unsigned Windows binaries, unaudited transfer envelope.

## 17. Application screenshots

`docs/screenshots/phase17/` contains 15 real screenshots (dashboard, atlas,
context, fractal, briefing, replay, timeline, continuity, agents, projects,
project detail, memories, analytics, diagnostics, settings) plus `atlas-
viewport.png`, `context-viewport.png` and `mobile-dashboard.png`. Captured from
the running desktop app with seeded demo data; 0 console errors and 0 page
errors. Observations: clear hierarchy, readable contrast, Larity Labs palette,
working mobile stack, visible diagnostics presets and confirmation controls.
Minor cosmetic note: the dashboard recent-activity table needs horizontal
scroll at narrow widths.

## 18. Release packages

`dist/` is rebuilt after the Phase 17 code changes (wheel, sdist, docs bundle,
Linux package, qualification bundle, SHA-256 file, manifest). Windows exe,
installer and portable ZIP are in the successful CI artifact
`fracktal-windows-standalone` from run `52536394592` (artifact ID 18151896123,
97,564,844 bytes):

| Windows artifact | SHA-256 |
| --- | --- |
| `fracktal.exe` | `062f070148192a9e0d54982d7052eda52fb819321a93f678c6da8a467674bce8` |
| `Fracktal-Setup-0.1.0-beta.3.exe` | `9fac8bb4ece80465682d30e759535b84ffab3361f06f8f9af213a5592a3f3443` |
| `Fracktal-0.1.0-beta.3-windows-x64-portable.zip` | `6e28d31dabf5d7a65ac38b94c8a2265ac12c570cb9440d441d408658a10925a5` |
| Artifact ZIP `fracktal-windows-standalone.zip` | `8b53d63897b007b2dff3ca1bdd99b44281d2d80a82cf12864410259b95e0fe48` |

SHA-256 of the rebuilt artifacts (`dist/SHA256SUMS.txt`):

| Artifact | SHA-256 |
| --- | --- |
| `fracktal-0.1.0-beta.3-linux-x86_64.tar.gz` | `531bff91badcabb72b0e6194e3760537cee4a766b66f9b348fde97009b49e74d` |
| `fracktal-mcp-0.1.0-beta.3-bundle.zip` | `853b22385e2ef3e1b0fc89eb5f95bf3167bf15732e17a8d37592234f4ad24c49` |
| `fracktal-qualification-bundle-0.1.0-beta.3.zip` | `b7aece84a2ed906d3a37e2d23a88595275d6f7f6a9c1efa54d13c909e654179b` |
| `fracktal_mcp-0.1.0b3-py3-none-any.whl` | `362ec26d9988a3fde67649082ebdc8be2b8e68302d41280e63a4c4c94fc1928e` |
| `fracktal_mcp-0.1.0b3.tar.gz` | `f16da7545314238171729abd02d09d1a3f6d9493813e7f23f61ee5411269e307` |

## 19. Commits and blockers

- Pushed commits: `ad3750d` (migration + CI version source), `ac6040b`
  (Phase 17 hardening, benchmarks, docs, screenshots), `d50a041` (schema test
  fix), `1df9ded` (CI results in the report). The validated commit is
  `d50a041`; branch `freebuff/fracktal-mcp-production-revival-plan` is on
  `LarityLabs/FRACKTAL`.
- **Remaining actions:**
  1. Run KAMRUI qualification on the physical Linux machine.
  2. Run real-agent evaluation on a machine with agent CLIs and model access.
  3. Optionally run the 6 h / 24 h / 72 h resumable soak.
  4. Sign Windows binaries when a certificate is available.

## 20. Private beta readiness verdict

**Not yet production-ready.** The Phase 17 development build is a strong
private beta candidate: repository migration is complete, concurrency is
bounded and predictable with zero lost writes, the 1M bottleneck is fixed and
documented, the UI is reviewed with real screenshots, and the packaging gate
now has a green CI run: all four Linux/Windows test jobs and the Windows
standalone job (exe, installer, silent install, uninstall, portable ZIP,
checksums) passed on `d50a041`. The product gate still needs real-agent and
physical KAMRUI evidence, and long soak and code signing remain open.
