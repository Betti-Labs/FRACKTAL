# FRACKTAL MCP — local-first, lossless memory for AI agents

Fracktal MCP is a local persistent memory server for long-running software and
research work. Every tool run, file diff, test result, decision and checkpoint
is stored with metadata, compressed losslessly, and checked with SHA-256.
Agents resume a project with a small context pack instead of loading the whole
history.

- **Version 2.0.0** — SQLite WAL store, current MCP protocol (2026-07-28,
  MCP Python SDK 2.x), decisions, reversible checkpoints, token-bounded
  context, shared/private agent memory, crash recovery.
- **Fully local** — no account, no API key, no network calls. One SQLite file.
- **Lossless and verifiable** — zlib-compressed content, SHA-256 on every read;
  `verify_store` checks every record.
- **Built on the original FRACKTAL engine** — the original code, store and
  benchmark are preserved for comparison (see `docs/modernization_report.md`).

## Install

Linux / macOS:

```bash
git clone https://github.com/Betti-Labs/FRACKTAL.git
cd FRACKTAL
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -e .
```

Windows PowerShell:

```powershell
git clone https://github.com/Betti-Labs/FRACKTAL.git
cd FRACKTAL
py -3 -m venv .venv
.venv\Scripts\Activate.ps1
python -m pip install -e .
```

Full steps, MCP client config, environment variables and migration of old
memories: [`docs/install.md`](docs/install.md).

## Connect an MCP client

```json
{
  "mcpServers": {
    "fracktal-memory": {
      "command": "/home/you/FRACKTAL/.venv/bin/python",
      "args": ["-m", "mcp_server.server"],
      "env": { "FRACKTAL_DB": "/home/you/.fracktal/memory.db" }
    }
  }
}
```

More examples: `examples/mcp_config.json`, `examples/mcp_config_windows.json`.
Streamable HTTP is available with `FRACKTAL_TRANSPORT=streamable-http`.

## Tools

| Tool | Purpose |
|------|---------|
| `store_memory` | Store content losslessly with tags, path, summary, visibility. |
| `retrieve_memory` | Get content by ID; fails on SHA-256 mismatch. |
| `search_memories` | Hybrid search: symbolic fingerprints + FTS5 BM25 (+ optional embeddings). |
| `list_recent_memories`, `list_events` | Browse the event history with filters. |
| `build_context` | Token-bounded context pack: checkpoint + decisions + search hits + recent events. |
| `record_tool_run`, `record_file_change`, `record_test_result` | Execution history. |
| `record_decision`, `update_decision_status`, `list_decisions` | Decision log with supersede chains. |
| `create_checkpoint`, `get_latest_checkpoint`, `list_checkpoints` | Checkpoints with plan, state and parent links. |
| `restore_checkpoint`, `rollback_to_checkpoint` | Recover an earlier state; history stays append-only. |
| `restore_working_set` | Latest checkpoint, open decisions and grouped recent events. |
| `get_memory_stats`, `optimize_corpus`, `verify_store` | Storage stats, maintenance, integrity checks. |

Resources: `fracktal://projects`,
`fracktal://project/{project_id}/working-set`,
`fracktal://project/{project_id}/context`.

Everything is scoped by `project_id`. `agent_id` plus
`visibility="private"` keeps one agent's scratch memory hidden from other
agents; the default `shared` memory is visible to all agents in the project.

## Agent policy (short)

1. Start: `restore_working_set(project_id)` or, for a focused question,
   `build_context(project_id, query=..., token_budget=1500)`.
2. Work: call `record_tool_run`, `record_file_change`, `record_test_result`.
3. Decide: call `record_decision`; supersede old decisions instead of editing.
4. Milestones: call `create_checkpoint` with summary, plan and state.
5. Check: `verify_store` when you suspect damage.

Details and JSON examples: [`docs/mcp_usage.md`](docs/mcp_usage.md).

## Verified results

From [`docs/validation_report.md`](docs/validation_report.md) (174 events,
12 sessions, realistic text; shared Linux VM, Python 3.12):

| Measure | Result |
|---------|--------|
| Storage vs legacy codex store | new database is 41x smaller (475 KB vs 19.6 MB) |
| Storage vs raw JSON | 475 KB = 5.93x raw JSON (full-text index and symbols included) |
| Content compression | 1.518x (zlib) with exact SHA-256 reconstruction |
| Tokens, 800-token context pack vs full history | 799 vs 17,786 estimated tokens (-95.5%) |
| Fact coverage on 5 tasks | 1.00 for all strategies on this workload |
| Concurrent agents (4 processes, 120 records) | 0 lost writes, 0 errors, isolation ok |
| Crash test (SIGTERM mid-write) | all committed records survived, integrity ok |
| Cross-session reopen | checkpoint, decision and root-cause fact recovered |

Not measured: real-LLM task completion, optional embeddings, a live AIWG run.
See the report for limits.

## Common commands

```bash
python -m pytest                                   # test suite
fracktal doctor                                    # integrity report
fracktal migrate ./fracktal_memories               # import old JSON memories
fracktal aiwg import --project-id my-project       # optional AIWG sync
python benchmarks/validation.py --work-dir .validation_work
```

## AIWG interoperability (optional)

[AIWG](https://github.com/jmagly/aiwg) manages agent workflows and project
governance under `.aiwg/`. FRACKTAL can import those artifacts, keep verified
copies, and export a working-set snapshot to `.aiwg/fracktal/`. No AIWG
dependency is added. See [`docs/aiwg_integration.md`](docs/aiwg_integration.md).

## Documentation

- [`docs/install.md`](docs/install.md) — Windows/Linux install and config
- [`docs/mcp_usage.md`](docs/mcp_usage.md) — tools, policies, examples
- [`docs/validation_report.md`](docs/validation_report.md) — benchmark methods and results
- [`docs/modernization_report.md`](docs/modernization_report.md) — audit, changes, limits
- [`docs/aiwg_integration.md`](docs/aiwg_integration.md) — optional AIWG adapter
- [`PROGRESS_LEDGER.md`](PROGRESS_LEDGER.md) — status of each phase item
- [`docs/concepts.md`](docs/concepts.md) — original FRSOE concepts (background)

## Original FRSOE engine

The repository still contains the original FRSOE symbolic engine and
recursive compressor (`fracktal/core.py`, `fracktal/recursive_compression.py`).
Its codex format stores 2-character chunks in a JSON data frame, so it expands
data instead of compressing it (measured: 244-428x the raw JSON size). It is
kept for research and comparison. The new store keeps the symbolic idea
(deterministic 2-character symbol IDs, recursive SHA-256 fingerprints) and adds
real byte compression and verification.

## License

MIT License for non-commercial use. Commercial licensing:
gorygrey@protonmail.com. Original author: Gregory Betti / Betti Labs.
