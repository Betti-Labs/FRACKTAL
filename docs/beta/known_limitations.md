# Known Limitations (0.1.0-beta.3)

This list is deliberately direct. Nothing here is hidden from the beta.

## Phase 16 limits and blockers

- **Cold search p95 at 100k**: a single common token ("latency", 18,000 FTS
  matches) takes about 50 ms cold, so the combined cold p95 is 56.8 ms, above
  the 20 ms goal. The median (14.2 ms) passes. Warm cache hits are under 1 ms.
- **Cold memory health at 100k**: a full recompute takes about 766 ms. Only the
  cached/incremental path (0.65 ms) meets the 100 ms goal.
- **Streaming export is slower**: 100,005 records take about 4.0 s (Phase 15
  in-memory export 2.6 s), but peak RSS stays 96.8 MB with 0.0 MB growth.
- **10M/100M/1B record tests**: not possible on this VM (disk and RAM limits).
  See `stress_phase16.md` for the largest completed scale and limits.
- **Phase 16 screenshots**: not recaptured; headless Chromium system libraries
  were unavailable in this VM. The Phase 15 screenshots show the old blue
  theme. A human visual review of the new palette is still required.
- **Transfer cryptography**: AES-256-GCM + scrypt is a vetted construction, but
  the envelope implementation is not externally audited. Encrypted envelopes
  still expose format version, KDF parameters, salt and nonce (required for
  decryption); plaintext metadata is removed.
- **Physical CyberGeek/KAMRUI, real-agent evaluation, repository transfer**:
  still blocked (see below and `phase16_acceptance_report.md`).

## Phase 15 blockers (not verified in this environment)

- **Physical CyberGeek and KAMRUI qualification**: not run. The qualification
  VM has no SSH keys/configuration, no `cybergeek` or `kamrui` host resolution
  and no remote environment variables. Scripts `scripts/qualify_cybergeek.ps1`
  and `scripts/qualify_kamrui.sh` are provided; see
  `physical_qualification.md`. CI results are not physical hardware evidence.
- **Real-agent evaluation (24 scenarios, 11 held-out)**: not run. No Freebuff
  CLI, Codex, Claude Code, Cursor, Ollama or model API keys exist here. Actual
  task success, tool calls and input/output token savings are unknown; token
  values in the UI are estimates, not measured end-to-end savings.
- **Repository transfer**: still under `Betti-Labs/FRACKTAL`.
  `laritylabs/FRACKTAL` returned HTTP 404 and no GitHub admin authorization is
  available here. Exact remaining steps are in `repository_transfer.md`.
- **Demonstration video**: no screen-recording tool was available for a
  narrated end-to-end recording. Actual browser screenshots of every major
  interface are in `docs/screenshots/phase15/`; they are not mockups.
- **Physical Windows GUI click-through and SmartScreen**: installer silent
  install/uninstall runs in CI and the qualification script covers shortcuts
  and the UI API, but a human click-through on CyberGeek is still required.
- **Transfer cryptography**: the standard-library PBKDF2/HMAC encryption
  envelope is not externally audited. Use strong passphrases and trusted
  channels; never expose a memory server to a network.
- **Full-history export memory**: fixed in Phase 16. The desktop export route
  now streams through a temporary file in 64 KB chunks and the API uses the
  bounded streaming writer (about 96.8 MB peak at 100k records, 0 MB growth).
  `store.export_memories()` still returns the full dict for API callers.

## Not verified in the Phase 14 build environment

- **Real LLM agent evaluation**: no supported agent application or local LLM
  was available in the build VM. The 24-scenario harness (13 calibration, 11
  held-out), conditions A–F, overhead accounting and dry-run are implemented
  and tested, but no task success, tool-call or real token-usage numbers exist
  yet. The dry run in `docs/agent_eval_dryrun.json` is harness validation, not
  agent performance. Run `scripts/qualify_windows.ps1 -WithRealAgent` on the
  developer's Windows PC (see `real_agent_qualification.md`).
- **Agent applications**: Claude Code, Codex, Cursor and Freebuff were not
  installed here. Their config formats and hook payloads come from current
  public documentation; a real MCP stdio handshake (35 tools) and hook JSON
  simulations pass. The in-app end-to-end flow still needs manual
  confirmation on the Windows PC.
- **Windows interactive testing**: Windows CI runs the full test suite, smoke
  tests, validation harness and the standalone exe/installer build and silent
  install/uninstall test on `windows-latest`. No physical Windows desktop was
  available to click through the dashboard, run `install.ps1` interactively or
  test the live agent apps.
- **Windows executable signing**: the standalone `fracktal.exe` and installer
  are unsigned because no code-signing certificate is available. SmartScreen
  can warn on first run. The executable is an x64 beta build.
- **Linux standalone executable**: not built (the build VM's Python lacks the
  shared `libpython` that PyInstaller needs). Use the Linux package
  (`fracktal-0.1.0-beta.2-linux-x86_64.tar.gz`), wheel or source install.
- **Repository transfer**: the GitHub repository is still under `Betti-Labs`.
  The destination `laritylabs` organization is verified; the transfer needs
  admin authorization (see `repository_transfer.md`).
- **macOS**: not tested.

## Product features not implemented yet

- No Cloud sync, accounts, payments, licensing checks or telemetry (by design).
- No multi-user desktop login. Desktop is single-user, loopback-only with a
  per-run token and CSRF header. Do not expose it publicly.
- MCP Streamable HTTP transport has no authentication; keep it on loopback.
- Automatic session hooks are impossible in Freebuff today (only
  PreToolUse/PostToolUse run). MCP tools and `AGENTS.md` instructions are
  configured instead.
- Semantic contradiction detection is heuristic (topic overlap + polarity
  words, failed approach vs active plan). It reports candidates; it does not
  prove a contradiction and never edits records automatically.
- Near-duplicate detection uses normalized-text similarity with a bounded
  pairwise scan (last 400 records per project). Very large projects may miss
  duplicates.
- Importance scoring is a transparent heuristic, not a trained model. Override
  it explicitly when needed.
- Embedding search is optional and was not measured in this phase.
- AIWG: artifact import/status/export and the MCP adapter are supported and
  tested against AIWG fixtures and a real `aiwg init` project. AIWG deployment
  flows (`aiwg use`) were not exercised.
- Background compaction has progress checkpoints and cancellation, but a job
  that is already encoding one project archive cannot stop inside the codec;
  cancel terminates the worker and leaves stored data unchanged. There is no
  automatic retry scheduler yet; start the job again after an interruption.
- Fractal compression is preserved from Phase 6–12. It beats conventional
  record storage clearly on agent-memory data, but whole-archive codecs
  (Brotli, zstd, LZMA) can still be smaller on some corpora and on large
  files. Default is inline zlib; fractal compaction is opt-in.
- Desktop analytics show estimated context tokens. Actual end-to-end agent
  token usage is shown as "not measured" until real agent runs are imported.
- No incremental context-update API and no automatic time-series retention
  scheduler (retention is applied when you run it or via the dashboard).

## Dependencies and footprint

- Python 3.11+ is required. Python 3.13 and 3.8–3.10 are not verified for the
  beta (the package metadata still declares older versions for legacy users).
- `requirements.txt` still installs `numpy` and `pandas` (legacy modules) and
  `rank-bm25`; the new product code uses only the standard library plus the
  `mcp` SDK and optional `zstandard`/`brotli`. Installation is therefore
  larger than strictly necessary.
- The desktop UI is standard HTML/CSS/JS served by Python's `http.server`; it
  has no build step and no external assets.

---

*Fracktal is a Larity Labs product. Infinite projects. Finite context.*
