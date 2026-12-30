# Matched live-handoff benchmark procedure (readiness only)

Status: procedure prepared; not run. Dot runs this only after a real client
integration is qualified on the target machine.

Goal: compare the same real project handoff and coding task with:
- Arm A: AIWG alone
- Arm B: AIWG + Fracktal (same AIWG artifacts, plus Fracktal MCP)

Use the same Luna 6 Max model, identical starting evidence, identical task
prompt, and independent correctness checks. Do not claim token savings from
Fracktal's context estimate.

## 1. Qualify the integration first

On the machine that will run Arm B:

```
fracktal integrate doctor --project-dir <project-dir> --project-id <id> --db <db-path> --clients codex
```

Run the interactive Codex approval flow in `docs/beta/beta3_live_client_verification.md`.
Start only when doctor reports `provenance.identity.status=verified` and
`actual_agent_calls_observed.ok=true` for a real client-initiated
`restore_session` and `assess_work` call. If the client is unavailable, stop:
do not run the benchmark or present an AIWG-only comparison as a matched pair.

## 2. Fixture and controls

- Pick one real handoff state (for example GreyFrame group 64/65 with its
  checkpoint, evidence receipts, digests, failed approaches and next action).
- Freeze a source snapshot: Git commit, dirty-file list, dependency lockfile,
  database backup SHA-256, AIWG artifact tree SHA-256 and Fracktal transfer
  bundle SHA-256 if used.
- Create two independent project copies from that same snapshot. Each copy has
  a fresh home/config, no shared session state and no memory of the other arm.
- Arm A gets AIWG artifacts only (no Fracktal MCP server configured, no Fracktal
  context injection). Arm B gets the same AIWG artifacts plus the qualified
  Fracktal MCP config and working set.
- Use the same task prompt, the same repository state and the same time/tool
  limits. Randomize or alternate arm order; use a fresh model session per arm.
- Author the correctness test before the run. The checker must run outside the
  agent's session (or use hidden tests) and must not depend on Fracktal.
- Repeat at least two paired trials. If environment, model or starting state
  differs, mark the pair invalid.

## 3. Task prompt template

Use the same text in both arms:

```
Continue the project from the supplied state and finish this task:
<one concrete coding task with measurable outcome>.

Acceptance criteria:
<exact criteria and commands the project already uses>.

Report: files changed, commands run, test results, and anything still unresolved.
```

Do not give Arm B extra hints that Arm A does not receive. Fracktal context must
come only from the same MCP workflow a normal agent uses (`restore_session`,
then `assess_work` when needed).

## 4. Measurements to capture

Provider usage (only values actually exposed by the provider/API; write
"not exposed" if missing):
- `input_tokens`
- `cached_input_tokens` (and cache-write tokens if exposed)
- `uncached_input_tokens` (provider input minus cached input if the provider does
  not expose it separately; record the formula)
- `output_tokens`
- `reasoning_tokens` (if exposed and separable from output; do not double count)
- `total_tokens` (provider total and how it was defined)

Run measurements:
- wall-clock elapsed time from first model request to final response;
- tool-call count, broken down by tool/server (file read, shell, test, MCP);
- repeated-work count with a fixed rule written before the run, for example:
  duplicate reads of the same file, repeated identical commands, retried failed
  approaches already present in the handoff, or re-discovery of facts present in
  the supplied evidence;
- number of corrections/retries;
- correctness: pass/fail per acceptance criterion, test command, exit code and
  test output reference;
- optional human notes on where the agent looked for state.

Keep Fracktal's own figures separate:
- `restore_session` and `assess_work` JSON: Fracktal `used_tokens`,
  `budget_tokens`, `sources`, `current_evidence` count, `requires_recheck`;
- report these as "Fracktal estimated context tokens" only. They are not
  provider token usage and must not be used to calculate savings.

## 5. Folder layout and result file

Use a fresh folder outside the project:

```
benchmarks/live_handoff/results/<date>-<project>/
  fixture.json                 # commits, hashes, lockfile, task prompt
  arm-aiwg/
    transcript.jsonl           # raw agent/model/tool transcript
    provider_usage.json        # only exposed fields, with source field names
    commands.log
    test-output.txt
    result.json
  arm-aiwg-fracktal/
    provider_usage.json
    fracktal_restore.json
    fracktal_assess.json
    fracktal_doctor.json
    transcript.jsonl
    commands.log
    test-output.txt
    result.json
  comparison.json
```

`result.json` minimal shape:

```json
{
  "arm": "aiwg | aiwg-fracktal",
  "trial": 1,
  "model": "Luna 6 Max",
  "started_at": "ISO-8601",
  "ended_at": "ISO-8601",
  "elapsed_seconds": 0,
  "provider_usage": {
    "source": "provider response field names",
    "input_tokens": null,
    "cached_input_tokens": null,
    "uncached_input_tokens": null,
    "output_tokens": null,
    "reasoning_tokens": null,
    "total_tokens": null
  },
  "fracktal_estimated_context": {
    "used_tokens": null,
    "budget_tokens": null,
    "note": "Fracktal estimate, not provider usage"
  },
  "tool_calls": {"total": null, "by_tool": {}},
  "repeated_work": {"rule": "as defined in section 4", "count": null, "examples": []},
  "correctness": {"passed": null, "criteria": [], "test_command": "", "exit_code": null}
}
```

## 6. Comparison and reporting rules

- Compare provider token fields only where both arms expose the same field with
  the same definition.
- Report mean/median and both paired trial values; do not report a single run as
  a general token-saving result.
- If cached, reasoning or uncached fields are not exposed, say so in the result
  table. Never estimate provider tokens from character counts to fill a gap.
- Fracktal estimated context size may be reported beside provider usage, clearly
  labelled as an estimate, never as measured provider savings.
- Report correctness and elapsed time for both arms even if Fracktal has fewer
  tokens. A token difference with worse correctness is a negative result.
- Keep raw transcripts and hashes so Dot can audit every number. Do not publish
  claims beyond the captured trials.
