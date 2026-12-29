# Real-Agent Qualification

## Phase 16 real-agent runner and blocked report (2026-12-29)

The VM still has no supported real agent CLI (`freebuff`, `codex`, `claude`,
`cursor`, `ollama`) and no provider API-key environment variable.

New in Phase 16:

- `scripts/run_real_agent_eval.py` reuses the 24 scenarios (13 calibration,
  11 held-out) and 4 memory conditions (`no_memory`, `baseline_memory`,
  `session_memory`, `full_fracktal`). With an agent or provider key, run it with
  `--execute`; it keeps provider-reported token usage only when the provider
  returns it. Without an agent it writes `status: blocked` plus the full prompt
  pack (`96 prompts` = 24 scenarios x 4 conditions).
- Generated report: `docs/beta/real_agent_eval_phase16.json` with
  `status: blocked`, `measured_results: null`, and no invented numbers.
- `scripts/agent_pack/generate_pack.py` generates onboarding files for
  Freebuff, Codex, Claude Code and Cursor (AGENTS.md snippet, MCP config,
  auto-capture policy) and redacts obvious secrets before capture.
- `scripts/build_qualification_bundle.py` puts the runner, scripts and docs
  into one bundle for a machine that has a real agent.

**Status: real-agent results are still NOT measured.** Any task success,
provider token count or recovery metric below remains unverified until a real
agent run is executed and its report is stored.

---

# Real-Agent Qualification

**Status (Phase 15, 2026-12-29): STILL NOT RUN — blocked.** Checked in the Linux
qualification VM: `which codex claude cursor freebuff ollama` returned nothing,
and no provider API-key environment variables are present. No supported agent
application (Freebuff, Claude Code, Codex, Cursor) and no language model
(Ollama or OpenAI-compatible endpoint) are available here. The 24-scenario suite
(13 calibration, 11 held-out) is unchanged and ready; actual task success,
tool calls and input/output token telemetry are unknown. Dry-run output and
context-size estimates are never reported as agent performance or measured
token savings.

Phase 15 priority order remains Freebuff first, then Codex, Claude Code and
Cursor where available and authorized. Install the Freebuff skill through the
supported mechanism in `agent_packs/freebuff/`; do not invent hooks. On a
machine with a real agent/model run the 24-scenario A–F suite with
`benchmarks/agent_eval/run_agent_eval.py` (or
`scripts/qualify_windows.ps1 -WithRealAgent` for Ollama) and record actual
provider token usage. If provider usage is unavailable, state that limitation.

This document gives the exact qualification data we can report today and the
automated runner for the developer's Windows PC.

## What is verified today

| Item | Evidence |
| --- | --- |
| MCP integration (real stdio handshake, 35 tools) | `fracktal test-connection`, `tests/test_product.py`, `tests/test_desktop.py` |
| Agent config files written/merged with backups | `tests/test_product.py`, `tests/test_desktop.py` (Claude Code, Codex, Cursor, Freebuff, generic) |
| Hook payloads (Claude Code, Codex, Cursor) | `tests/test_product.py`, hook subprocess tests |
| Freebuff limitation (no SessionStart/SessionEnd hooks) | Documented in `agent_compatibility.md`; integration uses MCP tools + `AGENTS.md` + skill |
| Evaluation harness (24 scenarios: 13 calibration, 11 held-out) | Dry run only: `docs/agent_eval_dryrun.json` (`status: not_run_no_model`) |
| Actual task success, input/output tokens, tool calls, session recovery, repeated mistakes, wall-clock time, retrieval overhead with/without Fracktal | **Not measured** — requires a model |

## What is not measured (highest priority remaining item)

- Live end-to-end flows in Freebuff, Claude Code, Codex and Cursor on a real PC.
- 24-scenario evaluation results with a real model.
- End-to-end agent token savings. Only context-size reduction is estimated
  (full history 17,786 estimated tokens → `build_context` 799 estimated tokens,
  −95.5%); this is not a measured agent token saving.

## Run on the developer's Windows PC

### Automated qualification runner

```powershell
git clone https://github.com/LarityLabs/FRACKTAL.git
cd FRACKTAL
git checkout freebuff/fracktal-mcp-production-revival-plan
powershell -ExecutionPolicy Bypass -File .\scripts\qualify_windows.ps1 `
  -ProjectDir C:\src\FRACKTAL -ProjectId fracktal-mcp -Agent freebuff
```

With a local model (recommended for the real-agent requirement):

```powershell
# Install Ollama from https://ollama.com and pull a model first, for example:
#   ollama pull llama3.1:8b
powershell -ExecutionPolicy Bypass -File .\scripts\qualify_windows.ps1 `
  -ProjectDir C:\src\FRACKTAL -ProjectId fracktal-mcp -Agent freebuff `
  -WithRealAgent -OllamaModel llama3.1:8b
```

The runner:

1. Creates a virtual environment and installs test/build requirements.
2. Runs `pytest` (all regression coverage).
3. Runs `benchmarks/interactive_perf.py` (context retrieval latency).
4. Runs `benchmarks/validation.py` (lossless, concurrency, crash recovery).
5. Runs `fracktal onboard --yes` for the selected project and agent, which
   includes a real MCP stdio handshake.
6. Checks which agent configs exist in the project.
7. With `-WithRealAgent`, runs the 24-scenario suite
   (`benchmarks/agent_eval/run_agent_eval.py --split all`) and writes
   `docs/beta/agent_eval_results.windows.json`.
8. Writes `docs/beta/windows_qualification.json`.

Optional installer/exe verification: add `-BuildInstaller`.

For an OpenAI-compatible endpoint instead of Ollama, run the harness directly:

```powershell
$env:OPENAI_API_KEY = "<your key>"   # keep it out of files and this repository
.venv\Scripts\python.exe benchmarks\agent_eval\run_agent_eval.py `
  --provider openai --model <model> --base-url <url> --split all `
  --output docs\beta\agent_eval_results.windows.json
```

### Live integration check per agent (manual, 5 minutes each)

Use a scratch project, not LARI/GreyFrame/SymGo/Fracktal OS unless you choose
to onboard them.

```powershell
.venv\Scripts\python.exe -m fracktal.cli onboard `
  --project-dir C:\src\scratch-project --project-id scratch --agent claude_code
```

Then in the agent application:

1. Open `C:\src\scratch-project` and confirm the Fracktal MCP server is listed
   and exposes 35 tools.
2. Start a session. For Claude Code, Codex and Cursor confirm the session-start
   hook injects the memory pack. For Freebuff call `session_start` manually
   (hook events are not available).
3. Ask the agent to record one decision with Fracktal. Confirm it appears in
   `fracktal desktop` → Memories.
4. End the session (or call `session_end`) and start a second session. Confirm
   the checkpoint and decision are recovered.
5. Record the agent, version, OS, wall-clock times, tool calls, token usage
   (from the agent's usage display) and any failure in the beta feedback
   template.

Repeat with `--agent codex`, `--agent cursor` and `--agent freebuff`.

### Freebuff integration pack

Freebuff is the primary development environment. Because it runs only
`PreToolUse` / `PostToolUse` hooks, Fracktal integrates through:

- `.agents/mcp.json` (MCP server over stdio),
- the `AGENTS.md` marked instruction block,
- the `fracktal-memory` skill in `agent_packs/freebuff/fracktal-memory/SKILL.md`
  (save it as a Freebuff account skill or paste it into project rules).

See `agent_packs/freebuff/README.md`.

## Reporting the results

When the runner completes, copy the model, commit hash, dataset split and raw
JSON report into the beta acceptance report. Report measured task completion
and token use exactly as produced. If the run fails or is incomplete, say so.
