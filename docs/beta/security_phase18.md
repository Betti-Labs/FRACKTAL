# Fracktal Phase 18 Security and Correctness Review

**Scope:** schema v7, `fracktal/convergence.py`, `fracktal/aiwg.py` integration,
CLI, MCP tools, desktop Convergence Center.

## Design safeguards

- **Evidence cannot be self-declared.** `verified`, `accepted` and `completed`
  states raise `ValueError` unless current passed evidence exists. A passed
  verification only sets the capability to `verified` when its recorded inputs
  match the current project snapshot.
- **Evidence is append-only.** Verification rows are never edited except for
  invalidation metadata (`status`, `invalidated_at`, `invalidated_reason`).
  Explicit invalidation is audited in `audit_log`.
- **Conservative invalidation.** Changed/removed files, dependencies, config or
  environment values invalidate evidence. Missing dependency/config/environment
  data returns `requires_revalidation`, never `valid`. Evidence with no tracked
  inputs is never treated as current. Changed files with no evidence mapping
  force a full verification campaign. Release/security-sensitive capabilities
  force a full campaign when affected.
- **Human invalidation and overrides.** `invalidate_evidence` works without
  agent permission. Loop interventions are advisory; `override_intervention`
  records `overridden` or `accepted` with a note and never blocks work.
- **Scope authority.** `evaluate_scope_change` returns `mandatory: false`
  always. New requirements and optional improvements require human approval and
  are not written into acceptance criteria.
- **Completion is a recommendation.** `assess_completion` derives readiness
  from recorded criteria and current evidence. Public beta and production need
  explicit project policy. No publishing action exists.
- **Failed approaches are advisory.** A previous failure never prohibits an
  experiment; results include conditions, evidence, `viable_if` and whether
  conditions changed.
- **Prompt injection.** Stored summaries/descriptions are returned as text.
  The context compiler separates `FACTS` from `RECOMMENDATIONS (advisory)` and
  keeps the untrusted-content policy note. No stored text is executed.
- **Project isolation.** All convergence tables are keyed by `project_id`.
  AIWG import is project-scoped. No cross-project queries in convergence APIs.
- **AIWG boundary.** Integration reads `.aiwg/` and writes only
  `.aiwg/fracktal/integration.json` (and optional `working-set.md`).
  `.aiwg/aiwg.config` is never written; the test checks it is byte-identical.
  `--disable` removes only Fracktal-owned files and preserves foreign files and
  the directory when other files exist. Paths stay inside `.aiwg/fracktal/`.
- **No secrets or external calls.** Loop detection, context compilation,
  invalidation and completion run offline. No model call, cloud account or
  telemetry. AIWG version detection reads `package.json` or runs
  `aiwg --version` with an 8-second timeout.
- **Desktop.** New endpoints use the existing loopback, token, Host/Origin and
  CSRF protections. The new view renders text with DOM `textContent` helpers
  and does not use `innerHTML` for stored data.
- **Input bounds.** Context compiler enforces a minimum budget of 200 tokens,
  keeps critical facts first, and reports truncation. Evidence map sizes are
  bounded by local API callers; no remote access.

## Residual risks and limits

- Deterministic loop detection can flag legitimate repeated work; this is why
  interventions are advisory and every finding carries evidence, confidence and
  limitations. A template-note false positive found during UI seeding was fixed
  by restricting repeated-task detection to explicit plan records; field
  precision with real agent conversations is unmeasured.
- `evaluate_scope_change` and failed-approach matching use token similarity and
  keywords. They can miss paraphrases or classify weakly. They never enforce.
- A malicious local caller with write access to the database can add evidence
  rows. Provenance is recorded but not cryptographically signed. External
  attestation is not implemented.
- `aiwg` executable discovery can run a local `aiwg --version` process when no
  package.json is found. It uses a timeout and never passes shell input.
- MCP tools were syntax-checked locally; this host lacks the `mcp` package, so
  CI must confirm the tool set tests.

## Verification

- `tests/test_phase18_convergence.py`: 14 tests covering evidence-required
  states, file/dependency/config/environment invalidation, missing-input
  revalidation, unknown-file full campaign, explicit invalidation, failed
  approach retrieval, loop detection positive/negative controls and override,
  scope classification, completion policy, compiler sections/budget, efficiency
  telemetry honesty, AIWG safe setup/removal, CLI round trip and desktop data.
- `benchmarks/phase18/run_phase18.py`: controlled fixture results in
  `docs/beta/phase18_results.json`.
