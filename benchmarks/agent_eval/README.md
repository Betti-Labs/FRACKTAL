# Agentic coding evaluation harness (Phase 10)

This harness compares six context conditions with the **same local model, task
repo, prompt, token budget and objective acceptance tests**:

| ID | Condition | Context source |
|---|---|---|
| A | `full_history` | Entire seeded project history, no retrieval |
| B | `conventional_retrieval` | Raw top-5 search results (BM25 + symbolic), no budget logic |
| C | `fracktal_current` | `FracktalStore.build_context` (token-bounded pack) |
| D | `fractal_context` | `FracktalStore.build_fractal_context` (Phase 9) |
| E | `aiwg_alone` | `.aiwg/` workflow artifacts only |
| F | `aiwg_plus_fractal` | `.aiwg/` artifacts imported to Fracktal + fractal context |

Tasks cover bug fixes, feature work, superseded decisions, previously failed
approaches, and interruption/resume. Tasks 1–3 are calibration tasks; task 4
(`interrupted_resume_config`) is **held out** and was not used to tune the
context builders.

## Honesty note

No language model is installed in the build/qualification environment, so
**no real agent-completion numbers exist yet**. `docs/agent_eval_results.json`
contains only the dry-run validation (`"status": "not_run_no_model"`). The
harness never simulates model output. Do not quote dry-run data as agent
performance.

## Dry run (no model needed)

```bash
.venv/bin/python benchmarks/agent_eval/run_agent_eval.py --dry-run \
  --output docs/agent_eval_dryrun.json
```

The dry run checks that:

- every acceptance test fails on the broken repository and passes with the
  reference solution (objective criteria are valid),
- each condition's context builder produces non-empty, model-readable text,
- C and D stay inside the token budget.

## Running with a local model

### Ollama (recommended, free, offline)

```bash
# 1. Install Ollama from https://ollama.com and start it
ollama serve
ollama pull llama3.1:8b

# 2. Run all conditions on all tasks (budget 1200 estimated tokens)
.venv/bin/python benchmarks/agent_eval/run_agent_eval.py \
  --provider ollama --model llama3.1:8b \
  --token-budget 1200 --max-steps 12 \
  --output docs/agent_eval_results.json

# Held-out tasks only, held-out run:
.venv/bin/python benchmarks/agent_eval/run_agent_eval.py \
  --provider ollama --model llama3.1:8b --split held_out \
  --output docs/agent_eval_results_heldout.json
```

### Any OpenAI-compatible local server (vLLM, llama.cpp `server`, LM Studio)

```bash
export OPENAI_BASE_URL=http://127.0.0.1:8000/v1
export OPENAI_API_KEY=local-unused
.venv/bin/python benchmarks/agent_eval/run_agent_eval.py \
  --provider openai --model your-local-model \
  --output docs/agent_eval_results_openai.json
```

### Costs

Local models cost nothing. For paid endpoints set
`--price-input-per-mtok` and `--price-output-per-mtok`; `estimated_cost_usd`
is computed from provider-reported token usage (or the `ceil(chars/4)`
estimate when a provider omits usage).

## Measured per run

- `completion`: all objective acceptance tests pass after the agent finishes.
- `input_tokens`, `output_tokens`, `total_tokens` (provider usage, estimated
  fallback reported in code).
- `tool_calls` (model turns plus executed tools), `wall_seconds`.
- `repeated_failure_signatures`: a failed test run with the same normalized
  output as an earlier failure in the same run.
- `recovered_after_interrupt` for interrupted tasks (the harness persists
  progress to the store/AIWG files, starts a fresh session for conditions
  A–F as configured, and reports whether the task still completes).
- `acceptance_passed` / `acceptance_failed` test names.
- `estimated_cost_usd`.

## Task fixture format

`fixtures/tasks.json` holds each task's initial repository files, seeded project
memory (events, decisions with supersession, checkpoints), `.aiwg/` artifacts,
independent acceptance tests, and a reference solution used only by `--dry-run`
to validate that the acceptance tests are correct.

To add a held-out task, add an entry with `"split": "held_out"`; do not modify
the context builders to fit that task's acceptance tests.
