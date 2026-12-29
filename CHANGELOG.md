# Changelog

All notable changes to FRACKTAL will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.0.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [0.1.0-beta.3] - 2026-12-29

### Phase 16 — Performance, Diagnostics Center, transfer security and Larity Labs identity
- **Larity Labs identity**: new palette (`#050908` background, `#00FF66`
  accent, `#F0F0E6` text, `#344039` borders), Aptos/Segoe UI interface font,
  Georgia editorial headings, Cascadia Code technical labels; blue interface
  colors removed from desktop JS/CSS and charts; regenerated branding assets
  and new `branding/larity-labs-mark.svg`;
  installer wizard bitmaps; `docs/beta/branding.md` updated.
- **Performance core**: planned FTS5 search (implicit-AND bm25 with OR merge,
  candidates fetched by primary key), write-generation retrieval cache, five
  new SQLite indexes, batched context retrieval, SQL-pushdown duplicate/stale
  checks, persistent memory health cache, bounded streaming export with
  keyset pagination, and telemetry writes on a persistent WAL connection.
  100k search median 61.6 ms → **14.2 ms** cold / **0.88 ms** warm; standard
  context 367.9 ms → **28.0 ms**; fractal context 582.2 ms → **32.8 ms**;
  session restore 104.8 ms → **1.8 ms**; cached health **0.65 ms**; export
  RSS growth **0 MB** (peak 96.8 MB). Cold p95 search (common single token
  56.8 ms) and cold health (766 ms) do not meet their targets. Details:
  `docs/beta/phase16_performance.md`.
- **Diagnostics Center**: new `fracktal/diagnostics.py` and Desktop
  Diagnostics view with Quick / Standard / Advanced presets, explicit
  confirmation for the heavy preset, resource estimates, cancellation,
  history, report export and real measured results only.
- **Transfer security**: `fracktal/transfer.py` format v2 uses AES-256-GCM
  with scrypt (default; PBKDF2-SHA256 option), random 96-bit nonce, header as
  associated data, no plaintext metadata in encrypted envelopes, bounded KDF
  parameters, atomic writes and a read-only legacy v1 decrypt path.
  See `docs/beta/security_phase16.md`.
- **Extreme stress toolkit**: `benchmarks/stress_phase16/` (record scale,
  simulated concurrent clients, resumable soak, bounded failure injection,
  resource preflight and limits) with results in
  `docs/beta/stress_phase16.json` and `docs/beta/stress_phase16.md`.
- **Qualification runners**: `scripts/run_real_agent_eval.py` (24 scenarios,
  11 held-out, 4 conditions, provider-reported tokens only; writes a
  `blocked` report when no agent exists), `scripts/agent_pack/` with secret
  redaction, and `scripts/build_qualification_bundle.py`.
- **Not done / blocked**: physical CyberGeek and KAMRUI runs, real-agent
  runs, repository transfer to `laritylabs/FRACKTAL`, Windows installer build
  (CI only), code signing, screen recording.

## [0.1.0-beta.2] - 2026-12-29

### Phase 15 — Intelligence Command Center, continuity and beta.2
- **Command Center redesign**: premium black/charcoal design system with cool
  blue accents, recursive geometric identity, responsive layout, reduced-motion
  support and offline assets. Split frontend into `core.js`, `views-ops.js`,
  `views-intel.js` and `app.js`; added `fracktal/intelligence.py`.
- **Memory Atlas**: canvas graph built only from stored records and explicit
  relationships (session, agent, project, decision evidence, supersession,
  checkpoint parent/content/evidence). Pan, zoom, search, filters, bounded node
  budget, status legend, node inspector and link to original evidence.
- **Context Inspector**: budget/mode/agent controls, selected items with
  selection reasons and relevance, excluded/deferred items, critical
  overflow, duplicate elimination, retrieval latency, fractal vs conventional
  comparison, and explicit separation of estimated context size from measured
  end-to-end agent token savings. Previews do not record usage stats.
- **Fractal Explorer**: real FRK3 archive header inspection, chunks, grammar
  rules, templates, records, archive health and per-record reconstruction with
  SHA-256 verification (fixed inline verification bug).
- **Project Intelligence Briefing**: deterministic, no external LLM; 11
  sections with evidence links; recorded facts separated from inferred next
  actions; missing evidence and stale review candidates; Markdown export.
- **Session Replay and Memory Time Machine**: chronological reported activity
  replay with filters/search; checkpoint preview, compare, restore and
  rollback; restore/rollback always creates a database backup and keeps
  history append-only; preview no longer counts a checkpoint's own event.
- **Agent Command Center**: configured vs verified vs active statuses, assigned
  projects, session activity, recent memory operations, checkpoints, context
  requests, private vs shared memory, connection errors, diagnostics and
  backup-preserving one-click configuration.
- **Cross-machine continuity**: new `fracktal transfer` CLI and Continuity view;
  `fracktal/transfer.py` format v1 with PBKDF2/HMAC-SHA256 encryption and
  authentication (optional passphrase), SHA-256 manifest without passphrase,
  versioned records, duplicate/fast-forward/conflict handling (`skip`,
  `keep-both`, `fail`) and user-controlled files only. No network memory server
  and no automatic DB sync. Demo and tests included (simulated two-node local
  demo, not physical hardware).
- **Performance**: bounded Atlas rendering; paginated Memories; optimized near
  duplicate health check from repeated tokenization + difflib to precomputed
  token-set Jaccard: at 1,000 records `memory_health` ~17 s → 0.51 s. Scale
  benchmark covers 1k/10k/100k memories.
- **Qualification scripts and evidence**: `scripts/qualify_cybergeek.ps1`,
  `scripts/qualify_kamrui.sh`, `benchmarks/scale_phase15.py`,
  `scripts/demo_cross_machine.py`, `scripts/demo_daily_driver.py`, browser
  screenshots and onboarding notes for other Larity Labs projects. Physical
  hardware, real-agent evaluation and repository transfer remain blocked and
  are reported as such.
- **Tests**: 10 new Phase 15 regression tests; full suite 155 passed, 1 skipped.

## [0.1.0-beta.1] - 2026-12-28

### Phase 14 — Larity Labs rebranding and private beta qualification
- **Identity**: Fracktal is now a Larity Labs product (tagline "Infinite projects.
  Finite context.", category "Local-first persistent memory infrastructure for
  AI agents."). Package metadata, desktop titles, About screen, installer,
  README and docs updated. Historical Betti Labs attribution, the MIT license
  and contributor credits are preserved in `NOTICE` and Git history. The
  `fracktal` / `fracktal-mcp` technical names and existing MCP configs stay.
- **Visual identity**: new SVG logo, wordmark, app icon, `.ico`, favicon and
  GitHub social preview in `branding/` (black/charcoal, cool-blue recursive
  motif, offline assets), subtle "A Larity Labs product" attribution.
- **Reliability**: root-caused the intermittent CI compaction failure (a loser
  of a concurrent compaction compared archive size against re-read inline
  bytes instead of its snapshot and returned the wrong error). CAS conflict is
  now reported correctly; active compaction jobs are deduplicated inside the
  write transaction; cancelled jobs cannot be overwritten by the worker.
  New randomized concurrency/backup/lifecycle/permission tests.
- **Performance**: batched retrieval (`retrieve_memories`), single-connection
  working-state reads, one-transaction session-start metrics, no preview rows
  in context prefetch, fewer recreations. On the 174-event workload:
  `build_fractal_context` median 35.8 ms (p95 56.2 ms), `session_start` with
  query 35.3 ms (p95 71.1 ms), without query 7.5 ms. Both now meet the
  sub-100 ms target.
- **Windows standalone**: PyInstaller exe (`fracktal.exe`, product commands
  only, no Python needed), Inno Setup per-user installer with Start menu
  shortcuts, icon and uninstaller, portable zip, SHA-256 file. Build, smoke
  test and silent install/uninstall run in Windows CI. Unsigned: SmartScreen
  warning documented. FRSOE legacy compression commands need the pip install
  (pandas/numpy are excluded from the exe for size).
- **Onboarding wizard**: `fracktal onboard` (7 steps: install, project, agent,
  knowledge import, connect, verify, begin work), also a Start menu shortcut
  in the installer. `scripts/qualify_windows.ps1` runs onboarding, diagnostics
  and real-agent qualification on a Windows PC.
- **Freebuff integration**: `agent_packs/freebuff/` skill + instructions
  (MCP tools + project instructions, since Freebuff has no lifecycle hooks).
- **Beta release**: Linux package `fracktal-0.1.0-beta.1-linux-x86_64.tar.gz`,
  wheel, sdist and docs bundle; new docs for product description,
  compatibility matrix, branding, repository transfer, real-agent
  qualification and build; regenerated screenshots incl. About.
- **Repository transfer**: destination `github.com/laritylabs` verified as the
  Larity Labs organization; transfer not performed (needs admin). URLs remain
  `Betti-Labs/FRACKTAL` until the transfer is confirmed.
- **Not done**: real-agent task/token evaluation (no agent or model in the
  build VM), physical Windows UI click-through, code signing, merge to `main`.

## [0.1.0-beta.1] — Phase 13 productization

Private beta: productization phase (Phase 13). Version restarts the public
line at 0.1.0-beta.1 (`0.1.0b1`); the previous internal line was 2.1.0.

### Added
- **Sessions & hooks**: `session_start` / `session_end` MCP tools and
  `fracktal.hooks` bridge; `session-start` context injection and `session-end`
  auto-save for Claude Code (`.claude/settings.json`), Codex
  (`.codex/hooks.json`) and Cursor (`.cursor/hooks.json`). Freebuff limitation
  documented (no session hooks).
- **Onboarding & agent setup**: `fracktal setup`, `connect`, `disconnect`,
  `test-connection`, `diagnostics`, `upgrade`, `serve-mcp`. Config writers
  create timestamped backups, preserve unrelated settings and update Fracktal
  blocks instead of duplicating them. Updated `scripts/install.ps1` and
  `scripts/install.sh`.
- **Memory lifecycle** (`fracktal/lifecycle.py`): memory types, importance
  heuristic, exact/near duplicate detection, contradiction candidates, stale
  detection, archive/restore, permanent delete with audit log, retention that
  only archives, JSON export/import with SHA-256 verification, `search_events`.
- **Background compaction** (`fracktal/background.py`, `maintenance.py`):
  separate worker process, job progress table, cancel, interruption recovery;
  normal writes continue.
- **Fracktal Desktop** (`fracktal/desktop.py` + offline assets): local loopback
  web app with token cookie, CSRF header, CSP; dashboard, projects, memories,
  agents, measured-only analytics, settings, backups, retention, jobs.
- **Dogfooding import** (`fracktal/importer.py`, `onboard-project`): Markdown/
  text split by heading with provenance, duplicate detection, dry-run, caps.
- **Expanded agent eval**: 24 scenarios (13 calibration, 11 held-out) across 10
  categories, conditions A–F, tokenizer-aware token counting, memory write/
  retrieval/expansion overhead accounting, recovery accuracy, repeated-mistake
  checks, two-agent handoff.
- **Beta packaging**: `scripts/build_release.py` (wheel, sdist, bundle,
  SHA256SUMS, manifest), `packaging/fracktal.spec` standalone executable spec,
  `docs/beta/*` guides/templates, screenshots.

### Changed
- `events` table gains `memory_type`, `importance`, `status`, `updated_at`;
  new tables `maintenance_jobs`, `audit_log`, `context_stats`. Automatic,
  backward-compatible migration; pre-upgrade backups made by `upgrade`/`setup`.
- `search_memories` / lists default to active records; archived records are
  excluded until restored.
- MCP server instructions and 35 tools; agent permission checks
  (`allowed_projects`, `read_only`, `allow_delete`) applied to writes/deletes.
- Version `0.1.0b1` in `setup.py` and `fracktal/__init__.py`.

### Fixed
- Windows CI validation harness failed on POSIX-only `resource` import; now
  uses a portable peak-RSS probe.
- Session pack escapes `</memory>` in stored content and labels it untrusted.

### Verified / not verified
- Verified: 124 passed / 1 skipped locally; all 4 GitHub Actions jobs (Ubuntu,
  Windows; Python 3.11, 3.12) pass; real MCP handshake; desktop headless
  walkthrough; lifecycle, concurrency, crash, hooks, background jobs, importer,
  onboarding, backup/restore tests.
- Not verified: real LLM agent evaluation (no model), physical Windows desktop
  and agent apps, standalone executable build (missing shared libpython in
  build VM), 100 MB/1 GB benchmarks, `aiwg use` flows, macOS.

## [2.1.0] - 2026-12-28

### Added
- Adaptive hybrid fractal archive (`fracktal/fractal.py`, format `FRK3`):
  content-defined chunks (Gear), SHA-256 dedup, Re-Pair grammar rules with
  recursive references, parameterized templates, per-record adaptive
  inline/graph/template selection, and 512 KB best-codec data blocks.
  Deterministic lossless reconstruction with per-record SHA-256 and strict
  limits against cycles, forward references, deep recursion, decompression
  bombs, truncation and tampering.
- Store integration: per-project `fractal_archives`, new `events.codec` values,
  `compact_project()`, CLI `fracktal compact`, MCP `compact_memory`; compaction
  is skipped when an archive is not smaller; backup/restore/integrity/search
  transparently decode fractal events.
- Fractal context intelligence (`fracktal/context.py`): `build_fractal_context`
  (hierarchical cards, checkpoint/decisions/supersession, constraints and
  failures, dependency links, duplicate-context elimination, critical-item
  guarantees, outline vs expanded modes) and exact `expand_evidence`; MCP tools
  added.
- Store convenience methods `build_fractal_context`, `expand_evidence`; CLI
  `fracktal init` onboarding command; MCP `aiwg_sync` tool.
- Compression research suite: deterministic corpora (`benchmarks/corpora.py`),
  benchmark harness (`benchmarks/compression_bench.py`) with 15 methods and
  ablations, context-builder benchmark (`benchmarks/context_bench.py`),
  controlled agent-evaluation harness (`benchmarks/agent_eval/`, conditions
  A–F, held-out task, dry-run validator), and real-AIWG validation script.
- Phase 6 frozen baseline (`benchmarks/baselines/phase6_baseline.json`).
- Platform tests (`tests/test_platform.py`), CI matrix for Ubuntu + Windows
  (`.github/workflows/ci.yml`), install scripts (`scripts/install.sh`,
  `scripts/install.ps1`), per-client configs (`examples/clients/`).
- Documentation: compression research report, benchmark methodology,
  architecture, security, Windows/Linux install guides, migration guide,
  release notes, comparison tables; raw machine-readable results in `docs/`.
- Real AIWG import now supports extensionless config files such as
  `.aiwg/aiwg.config` written by `aiwg init`.

### Verified / not verified in this release
- Verified: test suite, lossless recovery, concurrency, crash recovery, MCP
  compatibility, fractal safety/tamper tests, 1 MB full compression matrix,
  10 MB `agent_memory` + quick 10 MB corpus run, context-builder benchmark,
  agent-eval dry run, real AIWG repository/CLI `init` validation.
- Not verified (documented blockers): real LLM agent task completion (no model
  available), Windows CI execution (workflow added, run pending), 100 MB / 1 GB
  fractal benchmarks, `aiwg use` deployment workflows.

### Notes
- Fractal compaction is CPU-heavy (≈7–10 s per MB at level 19; 61 s for 10 MB
  in quick mode) and intended as an offline maintenance step.
- Against whole-archive Brotli/zstd the fractal archive is not 20% smaller; it
  beats practical random-access/block baselines by 36.8% on
  `agent_memory@1mb` and beats Brotli on self-similar/document corpora by
  ~9%. See `docs/compression_report.md`.

## [2.0.0] - 2026-12-28

### Added
- SQLite WAL memory store (`fracktal/store.py`) with atomic writes, crash
  recovery, multi-process concurrency and one-file backup.
- Lossless zlib content storage with SHA-256 verification on every read.
- Deterministic SHA-256 symbolic fingerprints (`fracktal/codec.py`) that are
  stable across processes.
- SQLite FTS5 BM25 search fused with symbolic similarity.
- Project-scoped memory with shared and private (`agent_id`) visibility.
- Decision tracking with status and supersede chains.
- Checkpoints with plan, structured state and parent links; restore and
  rollback tools.
- Token-bounded selective context: `build_context`.
- MCP server on MCP Python SDK 2.x (protocol 2026-07-28) with stdio and
  Streamable HTTP transports, server instructions and resources.
- Optional AIWG adapter: import `.aiwg/` artifacts, report status, export a
  working-set snapshot to `.aiwg/fracktal/`.
- CLI commands: `migrate`, `doctor`, `aiwg import|status|export`.
- Validation harness `benchmarks/validation.py` and reports.
- Install guide, Windows/Linux MCP config examples.

### Fixed
- MCP server failed to import on current MCP SDK (`mcp.server.fastmcp`
  removed in SDK 2.x).
- Symbol IDs depended on `PYTHONHASHSEED` and changed on every start.
- Concurrent writers lost records when updating `index.json`.
- `fracktal analyze` crashed on a missing `structural_entropy` key.
- Import-time warning printed to stdout, which can break stdio MCP framing.
- `mcp_server` was not packaged and had no entry point.

### Changed
- New default store is `~/.fracktal/memory.db` (override with `FRACKTAL_DB`).
- The original JSON store, original server and original tests are kept
  unchanged for comparison.
- Version 2.0.0; requirements pin `mcp>=2.0.0,<3.0.0`.

## [1.0.0] - 2024-08-01

### Added
- **Recursive Pattern Compression**: Novel algorithm for compressing symbolic sequences
- **Perfect Reconstruction**: Bit-perfect data recovery with semantic understanding
- **CLI Interface**: Command-line tools for compression, decompression, and analysis
- **Advanced Pattern Detection**: Intelligent pattern recognition with space-saving optimization
- **Comprehensive Testing**: Unit tests, stress tests, and performance benchmarks
- **Scientific Documentation**: Research-grade documentation and theoretical foundations

### Changed
- **Package Rename**: Renamed from FRSOE to FRACKTAL for better branding
- **Enhanced Compression**: Improved from 1.00x to 2.83x average compression ratio
- **Performance Optimization**: Faster processing with reduced memory overhead
- **Professional Documentation**: Scientific tone with subtle competitive positioning

### Technical Improvements
- **Pattern Selection**: Smart algorithm that only uses patterns that save significant space
- **Memory Efficiency**: Limited pattern dictionary to prevent overhead
- **Scalability**: Linear time complexity with reasonable pattern length limits
- **Error Handling**: Robust error handling and validation

### Performance Characteristics
- **Highly Repetitive Data**: 6.28x compression ratio
- **Structured Data**: 2.46x compression ratio  
- **Mixed Content**: 1.17-1.43x compression ratio
- **Compression Speed**: 0.003-0.085s for typical datasets
- **Reconstruction Speed**: 0.001-0.003s

### Research Applications
- **Semantic Data Deduplication**: Identify structurally similar data
- **Version Control**: Track structural changes in data
- **AI/ML Preprocessing**: Compress training data while preserving meaning
- **Blockchain Optimization**: Efficient on-chain data storage
- **Knowledge Graph Compression**: Compress semantic networks

## [0.9.0] - 2024-07-31

### Added
- **Core FRSOE Implementation**: Recursive Symbolic Ontology engine
- **Symbolic Extraction**: Convert data to symbolic representations
- **Fractal Hash Collapse**: Recursive hashing for compact representation
- **Entropy Preservation**: Maintain structural entropy across transformations
- **Perfect Reconstruction**: Bit-perfect data recovery
- **Basic Testing**: Unit tests and basic functionality verification

### Technical Foundation
- **RSO Tree Construction**: Hierarchical symbolic representation
- **Codex Generation**: Mapping between original data and symbols
- **Semantic Fingerprinting**: Unique identifiers for data structures
- **Universal Applicability**: Works with any structured data format

### Limitations
- **No Actual Compression**: 1.00x compression ratio (symbolic representation only)
- **Research Focus**: Primarily a research prototype
- **Limited Documentation**: Basic documentation and examples

---

## Future Roadmap

### Planned Features
- **Advanced Pattern Recognition**: Machine learning-based pattern detection
- **Domain-Specific Optimizations**: Specialized compression for specific data types
- **Parallel Processing**: Multi-threading for large datasets
- **Streaming Support**: Real-time compression and decompression
- **Integration APIs**: Easy integration with existing systems

### Research Directions
- **Neural Integration**: Combine with neural compression methods
- **Quantum Optimization**: Explore quantum computing applications
- **Cross-Domain Transfer**: Apply patterns learned from one domain to another
- **Semantic Similarity**: Advanced similarity detection algorithms

### Performance Goals
- **Higher Compression Ratios**: Target 10x+ compression for structured data
- **Faster Processing**: Sub-millisecond compression for small datasets
- **Lower Memory Usage**: Optimize for memory-constrained environments
- **Better Scalability**: Handle datasets of any size efficiently

---

*Fracktal is a Larity Labs product. Infinite projects. Finite context.*
