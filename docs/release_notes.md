# Fracktal MCP 2.1.0 — release notes and qualification summary

Release date: 2026-12-28. Branch: `freebuff/fracktal-mcp-production-revival-plan`
(based on `4d62f0b`; frozen Phase 6 baseline at `596db42`).

This release continues the modernization with Phases 6–12: fractal
compression, fractal context intelligence, a real-agent evaluation harness,
real AIWG validation, Windows/Linux packaging, security/docs, and a final
qualification review. **The development branch is retained; it is not promoted
to `main` because essential verification is still unavailable (see Blockers).**

## 1. What was implemented

- **Fractal compression (format FRK3)** — `fracktal/fractal.py`: CDC/Gear
  chunking, SHA-256 chunk dedup, Re-Pair grammar rules with recursive rule
  references, parameterized templates, adaptive raw/graph/template/inline
  representation choice, 512 KB best-codec data blocks, compressed header,
  per-record SHA-256, strict safety limits. Store integration via
  `compact_project`, `events.codec='fractal'`, `fractal_archives`, CLI
  `fracktal compact`, MCP `compact_memory`.
- **Fractal context intelligence** — `fracktal/context.py`:
  `build_fractal_context` (checkpoint, active + superseded decision chains,
  constraints/unresolved/failures, dependency links, duplicate elimination,
  critical-item representation guarantees, expanded vs outline modes, evidence
  IDs, references) and `expand_evidence` for exact retrieval; MCP tools and
  store methods.
- **Research/benchmarking** — deterministic corpora, 15-method compression
  benchmark with ablations, context-builder benchmark, agent-evaluation harness
  (conditions A–F, 4 tasks incl. 1 held out, objective acceptance tests + dry
  run), AIWG real-fixture/CLI validation.
- **Production integration** — `fracktal init`, install scripts for Linux and
  PowerShell, per-client MCP configs (Freebuff, Claude Code, Codex, Cursor,
  Windows), CI matrix for Ubuntu + Windows, platform tests (Unicode paths, WAL,
  backup/restore, concurrent processes), docs: architecture, security,
  compression report, benchmark methodology, validation report, install guides,
  AIWG guide, migration guide, release notes.

## 2. What was independently verified

- Full test suite: **81 passed, 1 skipped** (Linux, Python 3.12.3; skipped test
  is the optional plotly visualization check). Includes 14 fractal tests, 8
  context tests, 5 platform tests and 7 security/regression tests; original
  legacy tests still pass.
- Phase 6 frozen baseline reproduced (see `benchmarks/baselines/phase6_baseline.json`):
  legacy codex store 19,578,195 B → new SQLite 475,136 B (**41.2× smaller**),
  content compression **1.518×**, context **17,786 → 799 tokens (−95.5%)**,
  174/174 lossless, concurrency 120/120, crash recovery 130 records,
  checkpoint restore, agent isolation, MCP SDK 2.4.1 integration.
- Fresh Phase 12 validation run (`docs/validation_results.json`): 483,328 B new
  store vs 80,091 B raw JSON (6.035×) and 19,570,831 B legacy (40.5× smaller);
  content 1.518×; context 799 tokens (−95.5%); 174/174 lossless; concurrency
  120/120; crash recovery 85 records committed before kill (timing-dependent;
  baseline recorded 130); continuity/search recall ok.
- Fractal codec: lossless roundtrip and deterministic encoding across corpora;
  tamper/truncation/digest/corruption/cycle/forward-reference/depth/bomb
  rejection tests; store compaction + backup + integrity with fractal events.
- AIWG real validation: real repo fixture trees + real repo files + real
  `aiwg init` project (CLI 2026.12.6); 13 artifacts imported losslessly,
  incremental sync, export isolation, integrity. Found and fixed real gap:
  extensionless `.aiwg/aiwg.config` is now imported.
- Validation harness: concurrency, crash recovery, checkpoint restore, agent
  isolation, retrieval latency, lossless recovery (raw results in
  `docs/validation_results.json`).

## 3. Did fractal compression improve physical storage efficiency?

**Yes vs practical random-access baselines; no vs whole-archive Brotli.**

- `agent_memory@1mb`: fractal 133,833 B vs block archive 211,785 B
  (**−36.8%**), vs zstd 64 KB dictionary 462,204 B (**−71.0%**), vs gzip per
  record 542,907 B (**−75.3%**), vs conventional CDC dedup 631,086 B
  (**−78.8%**).
- vs whole-archive Brotli 130,927 B: fractal is **+2.2% larger** on
  `agent_memory`; beats Brotli on `self_similar` (**−9.7%**) and `docs`
  (**−8.7%**); loses on `json_records` (+4.6%), `source_code` (+5.0%),
  `low_similarity` (+11.3%), `aiwg_artifacts` (+5.8%), `logs` (+1.3%).
- Across all 9 corpora at 1 MB, fractal beats the practical block archive by
  >20% only on `agent_memory` (36.8%), `json_records` (37.6%),
  `self_similar` (49.4%) and `docs` (48.4%); on `logs`, `low_similarity`,
  `random` and `aiwg_artifacts` the gain is 1–7%, and `source_code` is 1.5%
  larger. The 20% target is therefore met on some workloads, not universally.
- 10 MB quick mode (all 9 corpora): fractal is **larger than the best whole
  codec on every corpus** (+0.1% to +48.9%, zstd-19+LDM/LZMA strongest). vs
  block archive it is 27–49% smaller on `json_records`/`self_similar`/`docs`,
  1–5% smaller on four corpora, and 0.2% larger on `source_code` (on
  `agent_memory` it is 32.2% smaller than the block archive, 18.5% larger than
  zstd-19+LDM, 3.8% larger than Brotli q9). Encode took 53–69 s per 10 MB.
- Ablations (1 MB): hybrid blocks and adaptive selection are essential; CDC
  dedup is the main storage win; **templates** drive the self-similar
  (73,608→66,136 B) and docs (73,237→63,698 B) gains; **Re-Pair rules** were
  within ±62 bytes on most corpora (rules up to depth 17 appeared on
  `source_code@10mb`, but their 10 MB byte contribution was not ablated); pure
  structural storage is 5–7× worse on text.
- Random access: 0.007–0.036 ms median at 1 MB vs 1.3–37.0 ms for whole
  codecs; 0.02–1.23 ms vs 37–233 ms at 10 MB.
- Cost: encoding is slow (7–10 s/MB level 19; 61 s/10 MB quick) — compaction
  is an offline maintenance operation.

Full detail: `docs/compression_report.md`.

## 4. Did fractal context retrieval improve real agent performance?

**Not measured.** No real LLM/Ollama was available in the environment. The
complete harness for conditions A–F is provided
(`benchmarks/agent_eval/`), with 4 tasks (1 held out), objective acceptance
tests, dry-run validation confirming tests fail pre-fix and pass with reference
solutions. `docs/agent_eval_dryrun.json` is marked `not_run_no_model`; it is
not agent performance data and must not be cited as such.

Context-builder measurements on a seeded 100-event fixture
(`docs/context_bench_results.json`): both builders preserve 5/5 critical
semantics at budgets ≥800; fractal merges 3 near-duplicate failures, reports
24–42 exact references (9–10 of first 10 expandable in tests/benchmark
sampling), and provides outline mode; **no token reduction vs the current
builder was measured** on this fixture. Real-task benefit remains unproven.

## 5. Compression/token comparison table

| System / workload | Storage | Ratio | Context tokens | Notes |
|---|---|---:|---:|---|
| Original Fracktal legacy codex (validation workload, 174 events) | 19,578,195 B | 244× vs raw JSON (expansion) | 1,007 (working set) | Slow, no integrity verification |
| Modernized Fracktal 2.0 SQLite/zlib (same workload) | 475,136 B | 5.93× vs raw JSON; 1.518× content zlib | 799 at budget 800 (−95.5% vs 17,786 full history) | SHA-256 verified |
| Fractal Fracktal 2.1 (`agent_memory@1mb`, 1,331 records) | 133,833 B | 7.84× vs raw framing | Context builder: see §4 (real agent tokens unmeasured) | Lossless, random access 0.009 ms |
| gzip whole (`agent_memory@1mb`) | 169,523 B | 6.19× | — | Full decode per access |
| zstd whole level 19 (`agent_memory@1mb`) | 138,984 B | 7.55× | — | Full decode per access |
| Brotli quality 11 (`agent_memory@1mb`) | 130,927 B | 8.02× | — | Strongest whole-archive on this corpus |
| Block archive, 512 KB blocks (`agent_memory@1mb`) | 211,785 B | 4.96× | — | Practical random-access baseline |
| zstd + 64 KB dictionary (`agent_memory@1mb`) | 462,204 B | 2.27× | — | Per-record random access |

## 6. Runtime and RAM

- Store operations: `store_memory` mean ~12.8 ms, `retrieve_memory` mean
  ~0.58 ms, `build_context` median ~16.4 ms (Phase 4/6 validation workload).
- Fractal encode: 7–10 s/MB at level 19; 61 s/10 MB quick; traced peak Python
  RAM 4.4–6.4 MB at 1 MB; decode-all 0.006–0.40 s/MB; random access
  0.007–0.53 ms median across 1 MB/10 MB.
- Memory target 16 GB consumer hardware: measurements stayed well below 1 GB
  RSS; no 100 MB/1 GB fractal run completed.
- Linux Python 3.12.3 verified; Windows configured via CI/platform tests but
  not executed here.

## 7. Windows and Linux compatibility status

- **Linux:** verified (tests, benchmarks, CLI, AIWG validation).
- **Windows:** code is cross-platform; 5 platform tests cover Unicode/space
  paths, WAL, backup/restore, concurrent processes, clean reopen; PowerShell
  install script and `.github/workflows/ci.yml` (ubuntu-latest + windows-latest,
  Python 3.11/3.12) are provided. **Windows checks are pending** because no
  Windows runner or remote Actions run was available in this environment.

## 8. AIWG integration status

Optional and independent from Fracktal core. Validated against real AIWG
repository fixtures and a real `aiwg init` project from built CLI 2026.12.6
(import, incremental sync, status, export, hashes, Unicode paths, integrity);
fixed extensionless `.aiwg/aiwg.config` import. `aiwg use` deployment flows and
live multi-agent AIWG workflows remain unverified. Fracktal never modifies
existing AIWG files; exports only to `.aiwg/fracktal/`.

## 8b. Independent final review and fixes

A separate reviewer pass audited the implementation and probes. It found and
we fixed before commit:

1. **Concurrent compaction data loss**: `compact_project` now moves only the
   snapshot event IDs into the archive inside the write transaction; records
   inserted during compression stay inline. Regression test simulates a
   concurrent insert inside encode.
2. **Untrusted reader limits**: `FractalReader` now clamps header-declared
   limits to reader-owned `FractalConfig` maxima, rejects non-object/malformed
   headers and invalid limit values, and Brotli decompression streams input in
   small chunks with an output cap. Regression tests cover crafted limits,
   oversized blocks, non-object headers and Brotli bombs.
3. **Context traceability/stale decisions**: decision `dependency_ids` now use
   the superseded decision's *event* ID (expandable via `expand_evidence`), and
   raw decision events are excluded from the generic evidence/recent/search
   pool so superseded decisions are never shown as neutral current evidence.
4. **Agent harness metrics**: pytest parsing now uses `-q -rA` and parses
   PASSED/FAILED/ERROR lines; `tool_calls` counts executed tools only with a
   separate `model_turns`; condition A no longer claims interruption; condition
   E refreshes its `.aiwg` resume note like F. Unit test uses a stub provider
   to test plumbing only (not LC validation).
5. **Windows/Linux install**: PowerShell now invokes `py -3` correctly instead
   of treating `"py -3"` as one executable; install scripts install `pytest`.
6. **AIWG validation tautologies removed**: unchanged-file hash comparison and
   swapped-file hash change are real checks; firewall test verifies the
   injected artifact text is imported and returned verbatim as data.

Latest validation after fixes: **81 passed, 1 skipped**; AIWG validation and
agent-eval dry run re-run clean. Remaining spec gaps are listed under
limitations; they are not claimed as delivered.

## 9. Remaining limitations

- Real LLM task-completion/cost comparisons not run (no model available).
- Windows CI run pending; installer PowerShell not executed here.
- 100 MB and 1 GB compression benchmarks not run; fractal encode is too slow
  for hot paths and is an offline maintenance step.
- Whole-archive Brotli/zstd remains stronger than fractal on several corpora;
  the 20% whole-archive target is not met.
- Templates give the measurable structural gain on self-similar/document
  corpora; Re-Pair rules gave <0.1% on most 1 MB corpora. Rules reached depth
  17 on real source code at 10 MB, but no 10 MB ablation isolated their byte
  contribution.
- Not implemented/measured from the brief: delta encoding and a
  dictionary-compression adaptive mode (zstd dictionary exists as a baseline,
  not as an archive selector); incremental context-update API and task-level
  context scope; incremental-update cost, storage-growth-over-time, separate
  CPU-time metric, real git-history corpus; agent-eval tasks for multi-agent
  coordination, research and repository navigation (4 tasks cover bug fix,
  feature, failed-approach avoidance and interrupted resume).
- Header overhead (per-record SHA-256) is significant for small records.
- No streaming encoder; no encryption at rest; no multi-user auth; optional
  embeddings path untested; no third-party external security audit.

## 10. Exact installation instructions

See `docs/install_linux.md` and `docs/install_windows.md`. Short form:

```bash
git clone https://github.com/LarityLabs/FRACKTAL.git && cd FRACKTAL
./scripts/install.sh my-project
# then add examples/clients/<client> config and call restore_working_set
```

```powershell
git clone https://github.com/LarityLabs/FRACKTAL.git; cd FRACKTAL
powershell -ExecutionPolicy Bypass -File .\scripts\install.ps1 -ProjectId my-project
```

## 11. Recommended next steps

1. Run real-agent evaluation on a machine with Ollama/a local model:
   `python benchmarks/agent_eval/run_agent_eval.py --provider ollama --model <model> --output docs/agent_eval_results.json`,
   including held-out tasks and larger seeded histories.
2. Run the GitHub Actions workflow on a pushed branch/PR and confirm
   `windows-latest` passes; then execute `scripts/install.ps1` on a real
   Windows machine.
3. Optimize fractal encode speed and implement streaming for 100 MB–1 GB;
   benchmark those sizes and compare against zstd-19+LDM at scale.
4. Add a binary header / shorter digest section; investigate adaptive turning
   off Re-Pair/templates when the compressed-size estimate says no gain.
5. Decide whether whole-archive mode should be offered for cold archival
   alongside random-access fractal archives.

## Blockers (why this branch is not merged to `main`)

1. Phase 10 requires real-agent validation; no LLM runtime exists here. Only
   the harness + dry-run self-check are verified.
2. Windows execution is pending CI; the workflow is added but has not run.
3. 100 MB / 1 GB benchmarks are incomplete.

Per instructions, the verified work is committed on the development branch and
the branch is retained; `main` is untouched.

---

*Fracktal is a Larity Labs product. Infinite projects. Finite context.*
