# Beta Acceptance Report — 0.1.0-beta.1

Measured on the cloud build environment (Linux x64, Python 3.12.3) and by
GitHub Actions on `ubuntu-latest` and `windows-latest` (Python 3.11 and 3.12).

- Code commits covered: `9ca2dd6` (product core), `b0081b5` (CI smoke +
  packaging spec), `9562786` (beta docs and release artifacts), `97c544c`
  (post-audit hardening), `7296d49` (tested HEAD; CI annotations added).
- CI run: https://github.com/Betti-Labs/FRACKTAL/actions/runs/52343183813
  on `7296d49` — **all 4 jobs passed** (ubuntu 3.11, ubuntu 3.12, windows 3.11,
  windows 3.12). Every step succeeded, including "Run tests", "CLI init and
  doctor smoke test", "Agent evaluation dry run", "Product smoke (setup, hooks,
  onboarding import, MCP handshake)" and "Validation harness smoke (Windows +
  Linux)". Run 52340649454 on `97c544c` had 2 of 4 jobs fail on flaky test runs;
  the same test suite then passed repeatedly on Python 3.11 and 3.12 locally
  (135 passed, 1 skipped) and all 4 jobs passed on `7296d49`.
- Local test suite: **135 passed, 1 skipped** (`pytest -q`; the skip is the
  original optional plotly notebook test). Previous 81 tests still pass.
- Post-audit hardening (independent review pass): concurrent compaction is now
  compare-and-swap safe, integrity checks report missing archive records
  instead of crashing, session packs are no longer truncated under the default
  budget, schema version 3 forces a pre-upgrade backup for every Phase 6–12
  database, session-end hook deduplicates explicit saves, retention honors
  protected types, backup pruning ignores unrelated files, owner exports
  include private records, and MCP permission checks cover all read/write
  tools. 11 regression tests in `tests/test_phase13_hardening.py`.

## Acceptance criteria vs measured outcome

| Criterion | Target | Measured | Status |
| --- | --- | --- | --- |
| Install + first agent connection | within 5 minutes, clean machine | Linux fresh venv: pip install 49.8 s + `setup` 2.6 s + `test-connection` 12.1 s = **64.5 s**. Windows: CI installs and connects, wall time not recorded. | Met on Linux; Windows timing to confirm |
| Normal memory operations do not interrupt workflows | no noticeable block | 50 writes: median **11.0 ms**, p95 **33.1 ms**. 50 searches: median **21.5 ms**, p95 **70.0 ms**. Validation workload: store mean 22.7 ms/event, retrieve mean 1.48 ms. | Met for writes/search |
| Context retrieval typically < 100 ms | representative local workload (174 events, 12 sessions) | `build_context` (800/1500 budget): median **30.0 / 32.4 ms**, p95 **35.5 / 49.4 ms**. `build_fractal_context` (1500 budget): median **198.9 ms**, p95 **506.1 ms**. `session_start`: median **101.4 ms**, p95 **218.0 ms**. | **Partially met**: simple context builder and search meet 100 ms; fractal builder does not |
| No lost committed records under concurrency or crash | 0 lost | 4 writer processes × 30 writes: **120/120**, 0 errors, isolation ok, integrity ok. Crash test: SIGTERM mid-write, **65 committed records recovered**, integrity ok. Concurrent insert during compaction test passes. | Met |
| Exact recovery of archived information | lossless | 174/174 validation records lossless; 14 fractal safety/lossless tests; 395 imported repo sections re-imported as 395 duplicates (0 new); integrity checks pass in product/desktop tests. | Met |
| Successful project recovery across separate sessions | checkpoint + decisions + next action | Fresh-process continuity check: `continuity_ok=true` (checkpoint summary, decisions, root cause, integrity). `session_start` after `session_end` restores tasks/decisions/failures/constraints; hooks test passes. | Met |
| No cross-project leakage | isolated by default | Concurrency isolation ok; project-filter tests (search/list/session/export-import); session pack for another project is empty. | Met |
| Measurable end-to-end token reduction without task-success loss | real agent measurement | **Not measured**: no LLM available. Context *estimate* only: full history 17,786 → `build_context` 799 tokens (−95.5%) at 800 budget; `session_start` pack 474 tokens (estimate, 174-event workload). Agent task success not measured. | **Unverified** |
| Background compression does not block writes | writes continue | Worker is a separate process; product test writes concurrently while the job runs to completion; cancel and interrupted-job recovery tested. | Met |
| Works without internet access | offline runtime | Desktop assets local (test asserts no external URLs); no runtime network calls, telemetry or accounts. Install downloads Python packages once. | Met at runtime |

## Other measured facts

- **Storage** (validation workload, 174 events, 80,091 B raw JSON): SQLite DB
  524,288 B (includes WAL/page granularity) vs legacy JSON codex 19.6 MB
  (244.8× smaller); content compression ratio 1.518×.
- **RAM**: child-process peak RSS ~108 MB for every strategy (dominated by
  numpy/pandas imports); traced Python peak 0.7 MB for new context builder vs
  3.7 MB for legacy store.
- **Desktop**: 16 automated tests (auth token, HttpOnly cookie, CSRF header,
  Host/Origin rejection, API endpoints, archive/delete permissions, settings
  validation, export/import, agent config merge + real MCP handshake). Headless
  Chromium walkthrough of all views: 0 console/page errors; screenshots in
  `docs/screenshots/`. Not viewed on Windows.
- **Onboarding**: config backups created before edits; unrelated `.mcp.json`
  keys preserved; uninstall restores them; duplicate blocks avoided on re-run;
  broken JSON is refused without modification.
- **MCP connection**: real stdio handshake reports **35 tools**, including
  `session_start`, `session_end`, lifecycle and maintenance tools.
- **Dogfooding**: `docs/dogfooding_fracktal_mcp.json` — 43 doc files scanned,
  395 sections imported, second run imported 0 (395 duplicates skipped).
- **Background compaction**: job completed with progress 1.0 while concurrent
  writes succeeded; interrupted job recovered as `interrupted`; queued job
  cancelled.

## Security checks performed

- Concurrent writer and concurrent compaction tests; crash recovery.
- SHA-256 verification on every read, tamper detection, fractal archive
  malformed-header/limit/bomb tests (previous 7 security regression tests).
- Project isolation and private-memory isolation tests.
- Agent permissions: `allowed_projects`, `read_only`, `allow_delete` enforced
  across MCP read/write/delete tools (record-addressed tools resolve the
  project from the target record). A restricted `allowed_projects` list also
  requires an explicit `project_id` on list/search/status tools. Desktop is the
  local owner surface: every request is authenticated against the per-run token,
  while agent permissions gate agent access and the desktop delete path.
- Prompt-injection defence: session packs wrap all stored content in
  `<memory>` tags with an untrusted-data header and escape `<memory>` /
  `</memory>` case-insensitively; both context builders (`build_context`,
  `build_fractal_context`) prepend an `[UNTRUSTED DATA]` instruction and count
  it inside the token budget (tested).
- Desktop: loopback bind only, per-run random token, HttpOnly SameSite cookie,
  `X-Fracktal-Token` CSRF header for state changes, Host/Origin checks, CSP
  `default-src 'self'`, 8 MB body cap, all dynamic UI content via `textContent`.
- Backup/restore validated before replacing; uninstall removes only Fracktal
  entries; upgrades back up first (schema version 3, so every pre-Phase-13
  database with version 2 is backed up before migration). Backup pruning only
  touches Fracktal-generated backup files.
- Background compaction: two overlapping compactions cannot overwrite each
  other (archive compare-and-swap); an overlapping run returns
  `compacted: false` with a retry reason.
- Automatic compaction: when `compression.auto_compact` is enabled, session-end
  hooks start one background job for projects with at least 100 active records
  (6-hour cooldown, never blocks the hook).
- No mandatory telemetry, cloud account or external data transfer.

## Not measured / open items

- Real LLM task success and end-to-end token reduction (no model available).
- Cross-project shared knowledge is not implemented; project isolation is the
  default and memory types cover tasks/decisions/failures, but there is no
  separate global shared-memory store.
- AIWG lifecycle/handoff flows were not exercised end to end.
- Windows physical desktop: dashboard rendering, `install.ps1`, and real agent
  apps (Claude Code, Codex, Cursor, Freebuff) end-to-end.
- Standalone executable not built here (missing shared `libpython` in build
  VM); Windows build instructions provided.
- 100 MB / 1 GB fractal compression benchmarks (unchanged from Phase 8).
- `aiwg use` deployment flows and optional embeddings.
- macOS.

---

*Fracktal is a Larity Labs product. Infinite projects. Finite context.*
