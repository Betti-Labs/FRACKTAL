# FRACKTAL MCP — local-first, lossless fractal memory for AI agents

Fracktal MCP is a local persistent memory and context server for long-running
software and research work. Every tool run, file diff, test result, decision
and checkpoint is stored losslessly, verified with SHA-256, and retrievable in
bounded context packs. Project memory can additionally be compacted into a
recursive structural archive (content-defined chunks → deduplicated chunks →
Re-Pair grammar rules → parameterized templates → compressed blocks) and read
back through an evidence-traceable fractal context builder.

- **Version 2.1.0** — SQLite WAL store, MCP protocol 2026-07-28 (SDK 2.x),
  hybrid fractal compression, fractal context intelligence, optional AIWG
  integration, Windows/Linux setup scripts and CI.
- **Fully local** — no account, API key or network call at runtime. One SQLite
  file; optional `.aiwg/` import.
- **Lossless and verifiable** — zlib inline storage or fractal archive,
  SHA-256 on every read; `verify_store` / `fracktal doctor` check every record.
- **Original engine preserved** — legacy store/server/engine and original tests
  remain for comparison and migration.

## Install

Linux/macOS:

```bash
git clone https://github.com/Betti-Labs/FRACKTAL.git
cd FRACKTAL
./scripts/install.sh my-project
```

Windows PowerShell:

```powershell
git clone https://github.com/Betti-Labs/FRACKTAL.git
cd FRACKTAL
powershell -ExecutionPolicy Bypass -File .\scripts\install.ps1 -ProjectId my-project
```

Manual steps, environment variables, backup and troubleshooting:
[Linux](docs/install_linux.md) · [Windows](docs/install_windows.md).

## Connect an MCP client

Configs: [`examples/clients/`](examples/clients/) (Freebuff, Claude Code, Codex,
Cursor, Windows).

```json
{
  "mcpServers": {
    "fracktal-memory": {
      "command": "/absolute/path/to/FRACKTAL/.venv/bin/python",
      "args": ["-m", "mcp_server.server"],
      "env": { "FRACKTAL_DB": "/home/you/.fracktal/memory.db" }
    }
  }
}
```

Ask the agent to call `restore_working_set(project_id="my-project")` at the
start of a session. Streamable HTTP is opt-in and binds `127.0.0.1` by default.

## What it does

| Tool | Purpose |
|---|---|
| `store_memory`, `retrieve_memory`, `search_memories` | Lossless storage, SHA-256 verified reads, hybrid FTS5/BM25 + symbolic search. |
| `list_recent_memories`, `list_events` | Browse project history with filters. |
| `build_context` | Token-bounded context pack (v2.0 builder). |
| `build_fractal_context`, `expand_evidence` | Phase 9 builder: checkpoint + active/superseded decisions + constraints/failures + search + recent, duplicate merging, evidence IDs, references expandable exactly. |
| `record_tool_run`, `record_file_change`, `record_test_result` | Execution history. |
| `record_decision`, `update_decision_status`, `list_decisions` | Decision log with supersede chains. |
| `create_checkpoint`, `get_latest_checkpoint`, `list_checkpoints`, `restore_checkpoint`, `rollback_to_checkpoint` | Reversible checkpoints with plan/state/parent chain. |
| `restore_working_set` | Latest checkpoint, open decisions, grouped recent events. |
| `compact_memory` | Adaptive fractal compaction for one project (offline/CPU-heavy). |
| `aiwg_sync` | Optional AIWG import/status/export. |
| `get_memory_stats`, `optimize_corpus`, `verify_store` | Stats, maintenance, integrity. |

Resources: `fracktal://projects`,
`fracktal://project/{project_id}/working-set`,
`fracktal://project/{project_id}/context`.

## Fractal compression — measured results

Full report: [`docs/compression_report.md`](docs/compression_report.md). Raw
data: `docs/compression_results.json` (1 MB full matrix, 9 corpora × 15
methods), `docs/compression_results_10mb_*.json`.

`agent_memory@1mb` (1,177,921 B raw framing, 1,331 records):

| Method | Archive bytes | Ratio | Random access |
|---|---:|---:|---:|
| Original legacy Fracktal codex store (validation workload, not same corpus) | 19,578,195 B on 174 events | — | slow, no verification |
| Modernized SQLite/zlib (same validation workload) | 475,136 B | 1.518× content | ~0.58 ms retrieve |
| Raw framing | 1,177,921 | 0.89× | 2.9 ms |
| gzip per record | 542,907 | 1.93× | 0.01 ms |
| zstd with 64 KB dictionary | 462,204 | 2.27× | 0.01 ms |
| Block archive (512 KB blocks, no dedup) | 211,785 | 4.96× | 0.004 ms |
| Whole gzip / zstd 19 / LZMA 6 | 169,523 / 138,984 / 134,700 | 6.2–7.8× | 3–13 ms |
| **Fractal hybrid (`fractal_full`)** | **133,833** | **7.84×** | **0.009 ms** |
| Whole Brotli quality 11 | 130,927 | 8.02× | 4.2 ms * |

\* whole-archive codecs must decompress the whole archive per access.

**Honest reading:** fractal is **36.8% smaller** than the practical block
archive with the same random-access model and 71–79% smaller than
per-record/dictionary/dedup baselines, but **2.2% larger than whole-archive
Brotli** on this corpus. It beats Brotli on `self_similar` (−9.7%) and `docs`
(−8.7%), and is +1–11% larger on the other corpora. At 10 MB (`agent_memory`,
quick mode) fractal is 32.2% smaller than the block archive but 3.8% larger
than Brotli q9 and 18.5% larger than zstd-19+LDM. Fractal encoding is slow
(7–10 s/MB at level 19; 61 s/10 MB quick) and meant as an offline compaction
step. 100 MB and 1 GB fractal runs were not completed.

At 10 MB in quick mode across all 9 corpora, fractal is **larger than the best
whole-archive codec on every corpus** (+0.1% to +48.9%, zstd-19+LDM or LZMA
strongest). It is smaller than the block archive on 7 of 9 corpora (27–49% on
`json_records`/`self_similar`/`docs`, 1–5% on four others; 0.2% larger on
`source_code`). Structural statistics show recursive rules up to depth 17 on
real source code at 10 MB, but templates — not rules — drive the 1 MB
self-similar/document gains; Re-Pair rules were within ±62 bytes on most 1 MB
corpora. Full honest analysis: `docs/compression_report.md`.

Context token reduction (Phase 6 validation workload): full history 17,786
tokens → 799 tokens at an 800-token budget (**−95.5%**), lossless recovery and
critical facts preserved. Fractal context benchmark and real-agent evaluation
status: see [`docs/release_notes.md`](docs/release_notes.md).

## What was verified — and what was not

- **Verified on Linux:** 81 tests passing (fractal safety, context builder,
  store, legacy, MCP integration, platform tests); lossless recovery;
  concurrency and crash recovery; backup/restore; Unicode/space paths; fractal
  tamper/cycle/bomb rejection; 1 MB full compression matrix; 10 MB quick
  mode for all 9 corpora; context-builder benchmark; agent-eval dry run; real
  AIWG repository fixtures and real `aiwg init` (CLI 2026.12.6).
- **Not verified / pending:** real LLM agent task-completion evaluation (no
  LLM/Ollama in environment — harness and instructions provided, dry run
  marked `not_run_no_model`); Windows CI execution (workflow added, run
  pending); 100 MB and 1 GB fractal benchmarks; `aiwg use` deployment flows;
  optional local embeddings. Also not measured: incremental-update cost,
  storage growth over time, separate CPU-time metric, real git-history corpus,
  delta/dictionary adaptive modes, incremental context-update API.
- **Independent final review:** a separate reviewer pass found and we fixed
  concurrent-compaction data loss, untrusted header limit escalation, bounded
  Brotli output, context dependency IDs/stale-decision leakage, harness result
  parsing/tool counting, PowerShell `py -3` invocation, and tautological AIWG
  checks; each has a regression test where applicable.

## Docs

- [Architecture](docs/architecture.md) · [Security](docs/security.md)
- [Compression research report](docs/compression_report.md) · [Benchmark methodology](docs/benchmark_methodology.md)
- [Validation report](docs/validation_report.md) · [Release notes](docs/release_notes.md)
- [Windows install](docs/install_windows.md) · [Linux install](docs/install_linux.md)
- [AIWG integration](docs/aiwg_integration.md) · [Migration guide](docs/migration_guide.md)
- [MCP usage](docs/mcp_usage.md) · [Client configs](examples/clients/README.md)
- [Agent evaluation harness](benchmarks/agent_eval/README.md) · [Modernization report](docs/modernization_report.md)

## Reproduce

```bash
.venv/bin/python -m pytest -q
.venv/bin/python benchmarks/validation.py --work-dir /tmp/phase6_work --output docs/validation_results.json
.venv/bin/python benchmarks/compression_bench.py --sizes 1mb --output docs/compression_results.json
.venv/bin/python benchmarks/compression_bench.py --sizes 10mb --quick --output docs/compression_results_10mb.json
.venv/bin/python benchmarks/context_bench.py
.venv/bin/python benchmarks/agent_eval/run_agent_eval.py --dry-run --output docs/agent_eval_dryrun.json
.venv/bin/python benchmarks/aiwg_validation.py   # requires AIWG clone at /tmp/aiwg
```
