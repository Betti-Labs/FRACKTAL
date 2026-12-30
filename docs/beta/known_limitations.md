# Known Limitations (0.1.0-beta.3, Phase 18B)

This list is deliberately direct. Nothing here is hidden from the beta.

## Phase 18B status

- **Controlled real-agent A/B/C/D experiments and token telemetry**: not run.
  No Codex, Claude Code, Freebuff CLI, Cursor or Muse executable/connector was
  available on this host. Only observational self-use and one separate
  read-only Freebuff subagent review through `restore_session` were possible.
  No token savings or comparative task-completion improvements are claimed.
- **Live third-party client sessions**: Codex, Claude Code, Freebuff CLI and
  Cursor configuration writers are tested, but live connection/tool invocation
  was not verified because those apps are not installed here. Diagnostics report
  this honestly as unverified. Freebuff, generic and additional clients have no
  automatic session hooks through this adapter; skills are not installed.
- **Additional clients**: Gemini CLI, OpenCode, Cline, Roo Code, Continue and
  Copilot/VS Code are discovery-only; no guessed config format is written.
- **Muse**: no Muse installation or supported Muse/Voclip/Vex connector was
  found. `integrate muse` is unsupported and returns an explicit failure; the
  creative workflow is scripted through Fracktal APIs and is not live Muse
  qualification.
- **Physical hardware**: KAMRUI remains unreachable; CyberGeek physical
  qualification was not completed. No physical qualification result JSON
  exists. CI and local host tests are not physical qualification.
- **AIWG**: integration tested with installed `2026.11.0` (and earlier
  `2026.12.6`); latest online release was not checked offline. Root
  `AIWG.md` / `WORKSPACE.md` are now imported read-only with provenance; AIWG
  remains authoritative and its config/workflow is not modified. AIWG lifecycle
  hook API is not assumed.
- **Context compiler latency**: warm cache median is ~1.65 ms on the Phase 18B
  fixture (target <25 ms met); cold compile is ~74.8 ms, and estimated tokens
  (254) are not actual model token consumption. Caching invalidates on writes.
- **Loop and invalidation evaluation**: 124 loop and 112 invalidation scenarios
  reached perfect scores, but the corpora are synthetic from one generator.
  This does not establish field precision on real conversations. Detection is
  deterministic and advisory.
- **Predictive context preparation**: disabled by default; the in-process
  simulation had 0.5 prediction accuracy and 1 wasted preparation.
- **Completion assessment**: advisory only, bounded by recorded criteria and
  current evidence; it never publishes, releases or falsely marks work done.
  Lifecycle idempotency hashes effective inputs so changed inputs are not hidden.
- **MCP server in local tests**: this host's Python lacks `mcp`, `brotli` and
  `plotly`, so local MCP-dependent tests fail here; CI installs them. The first
  Phase 18B CI run caught one configuration-state precedence bug, fixed in
  `ff82a7f` with a regression test.
- **Packaging**: local release script built wheel, sdist, Linux tarball, beta
  bundle and qualification bundle (without Windows exe/installer locally).
  Windows exe/installer/portable artifacts are produced and smoke-tested by CI.
- **Schema v7**: Phase 18B adds no schema bump; existing v7 databases open
  unchanged. Upgrade backup test passes locally; no destructive migration.
- **Historical replay**: only documented FRACKTAL records were available; no
  LARI/GreyFrame/SymGo/Fracktal OS logs were present or ingested.

## Phase 17 status

- **Repository migration**: complete. `LarityLabs/FRACKTAL` (ID 1030332947)
  is the canonical repository; `Betti-Labs/FRACKTAL` redirects to the same ID.
- **Write contention**: a process-wide FIFO write gate plus bounded overload
  errors removes the `database is locked` storm seen in Phase 16 thread tests.
  Through 128 independent client processes there were 0 errors. At 500 and
  1,000 simulated clients the store returns explicit retryable
  `StoreBusyError` rejections and some cross-process busy errors instead of
  hanging; see `stress_phase17.md`. The 1,000-client level is an extreme test,
  not a normal consumer requirement.
- **Windows desktop screenshots**: recaptured on the physical Windows host for
  this phase in `docs/screenshots/phase17/` (15 views, 0 console errors). They
  are real browser screenshots from the running app and seeded demo data.
- **Real-agent evaluation** (24 scenarios, 11 held-out): still not executed
  because no supported agent CLI or model API key is available in this
  environment. No task-success or token-savings numbers are claimed.
- **Physical KAMRUI qualification**: the Linux mini-PC is still not reachable
  from this session. CyberGeek work ran on the local Windows host; the
  independent physical-machine result JSON files do not exist yet.
- **Code signing**: Windows `fracktal.exe` and installer are unsigned. SmartScreen
  can warn on first run.
- **Long soak**: only short soak runs have been executed. The resumable runners
  for 1 h, 6 h, 24 h and 72 h are prepared; the 72-hour run has not been run.
- **Million-record results**: see `stress_phase17.md` for the measured result
  and the per-step timings after the Phase 16 timeout investigation.

## Phase 16 known limits (still true where not superseded)

- **Cold search p95 at 100k**: a single common token ("latency", 18,000 FTS
  matches) takes about 50 ms cold, so the combined cold p95 is 56.8 ms, above
  the 20 ms goal. Median 14.2 ms passes; warm cache hits are under 1 ms.
- **Cold memory health at 100k**: full recompute takes about 766 ms. Only the
  cached/incremental path (0.65 ms) meets the 100 ms goal.
- **Streaming export is slower**: 100,005 records take about 4.0 s (Phase 15
  in-memory export 2.6 s), but peak RSS stays 96.8 MB with 0.0 MB growth.
- **Transfer cryptography**: AES-256-GCM + scrypt is a vetted construction, but
  the envelope implementation is not externally audited. Encrypted envelopes
  expose format version, KDF parameters, salt and nonce (required for
  decryption); plaintext metadata is removed.
- **Agent applications**: Claude Code, Codex, Cursor and Freebuff configuration
  formats are implemented and tested with a real MCP stdio handshake and hook
  simulations. A live session with a real agent application was not run in this
  environment.
- **Automatic memory capture**: Fracktal can only observe what a client exposes.
  It does not read other conversations or tools. MCP tools, `AGENTS.md`
  instructions and supported session hooks are the full capture surface.
- **macOS**: not tested.
- **Linux standalone executable**: not built here; use the Linux package, wheel
  or source install.

## Product features not implemented yet

- No cloud sync, accounts, payments, licensing checks or telemetry (by design).
- No multi-user desktop login. Desktop is single-user, loopback-only with a
  per-run token and CSRF header. Do not expose it publicly.
- MCP Streamable HTTP transport has no authentication; keep it on loopback.
- Automatic session hooks are impossible in Freebuff today (only
  PreToolUse/PostToolUse run). MCP tools and `AGENTS.md` instructions are
  configured instead.
- Semantic contradiction detection is heuristic. It reports candidates; it
  does not prove a contradiction and never edits records automatically.
- Near-duplicate detection uses normalized-text similarity with a bounded
  pairwise scan (last 400 records per project). Very large projects may miss
  duplicates.
- Importance scoring is a transparent heuristic, not a trained model. Override
  it explicitly when needed.
