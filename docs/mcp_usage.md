# Fracktal MCP usage guide

This guide shows how an MCP-capable agent uses Fracktal memory. All tools are
scoped by `project_id`, so several repositories or research tracks can share
one database without mixing.

## 1. Vocabulary

| Term | Meaning |
|------|---------|
| `project_id` | Stable ID for a repo, workspace or research track. |
| `session_id` | Optional ID for one agent run. |
| `agent_id` | Optional ID for one agent. Needed for private memory. |
| `visibility` | `shared` (default) or `private` (only the same `agent_id` sees it). |
| `event_type` | `note`, `tool_run`, `file_diff`, `test_result`, `checkpoint`, `plan_update`, `decision`, `artifact`. |
| `kind` | Data subtype such as `text`, `log`, `file_diff`, `checkpoint`, `decision`, `document`. |

## 2. Agent policy

1. **Start a session**
   - Call `restore_working_set(project_id=...)` to get the latest checkpoint,
     open decisions and recent events.
   - For a focused question, call
     `build_context(project_id=..., query="...", token_budget=1500)`. Use the
     returned `text` directly in the prompt. It stays under the budget.
2. **While working**
   - Log tool calls with `record_tool_run`.
   - Log edits with `record_file_change`.
   - Log test runs with `record_test_result`.
3. **Decisions**
   - Call `record_decision(project_id, title, rationale)`.
   - Change status with `update_decision_status` (`accepted`, `rejected`,
     `superseded`).
   - To replace a decision, call `record_decision(..., supersedes=<old id>)`.
     The old decision is marked `superseded` automatically.
4. **Milestones**
   - Call `create_checkpoint` with `content`, `summary`, `plan`, and optional
     `state` (for example `{"open_tasks": [...], "next_steps": [...]}`).
   - Use `parent_id` when the checkpoint builds on an earlier one.
5. **Recover or undo**
   - `restore_checkpoint(checkpoint_id)` returns the exact old checkpoint and
     logs the restore.
   - `rollback_to_checkpoint(checkpoint_id)` creates a new checkpoint from the
     old one, so the current working set reverts without deleting history.
6. **Parallel agents**
   - Pass `agent_id="worker-1"` on every call.
   - Shared notes use the default `visibility="shared"`.
   - Scratch notes use `visibility="private"` and stay hidden from other
     agents.
7. **Check integrity**
   - `verify_store()` checks every stored record against its SHA-256 digest.

## 3. Tool examples

### Store and retrieve

```jsonc
{"tool_name": "store_memory",
 "arguments": {"content": "API returns 401 after token rotation",
               "project_id": "alpha-app", "tags": ["auth"],
               "summary": "Auth observation"}}
```

```jsonc
{"tool_name": "retrieve_memory", "arguments": {"memory_id": "<id>"}}
```

### Search

```jsonc
{"tool_name": "search_memories",
 "arguments": {"query": "refresh token 401",
               "project_id": "alpha-app",
               "event_types": ["test_result"], "limit": 5}}
```

### Build a context pack

```jsonc
{"tool_name": "build_context",
 "arguments": {"project_id": "alpha-app",
               "query": "why does the login test fail",
               "token_budget": 1000}}
```

The result has `text` (the prompt block), `used_tokens`, `budget_tokens`,
`sections` (checkpoint, decisions, relevant, recent), `included_ids`,
`omitted_items` and `truncated`. Token counts are estimated as
`ceil(chars / 4)`.

### Execution history

```jsonc
{"tool_name": "record_tool_run",
 "arguments": {"project_id": "alpha-app", "tool_name": "pytest",
               "input_data": "pytest -q tests/test_auth.py",
               "output_data": "1 failed, 42 passed",
               "status": "failure", "tags": ["tests"]}}
```

```jsonc
{"tool_name": "record_file_change",
 "arguments": {"project_id": "alpha-app", "file_path": "src/auth.py",
               "diff": "diff --git a/src/auth.py b/src/auth.py ..."}}
```

```jsonc
{"tool_name": "record_test_result",
 "arguments": {"project_id": "alpha-app", "test_name": "test_login",
               "result": "failed", "output": "AssertionError: 401"}}
```

### Decisions

```jsonc
{"tool_name": "record_decision",
 "arguments": {"project_id": "alpha-app",
               "title": "Keep SQLite WAL as storage backend",
               "rationale": "Local, crash-safe, fits 16 GB laptops",
               "status": "accepted"}}
```

### Checkpoints

```jsonc
{"tool_name": "create_checkpoint",
 "arguments": {"project_id": "alpha-app",
               "content": "Fixed refresh flow; open: mobile test",
               "summary": "Checkpoint after auth fix",
               "plan": "1) add mobile test 2) update docs",
               "state": {"open_tasks": ["add mobile test", "update docs"]}}}
```

```jsonc
{"tool_name": "restore_checkpoint", "arguments": {"checkpoint_id": "<id>"}}
{"tool_name": "rollback_to_checkpoint", "arguments": {"checkpoint_id": "<id>"}}
```

### Parallel agents

```jsonc
{"tool_name": "store_memory",
 "arguments": {"content": "scratch hypothesis for parser bug",
               "project_id": "alpha-app",
               "agent_id": "worker-2", "visibility": "private"}}
```

## 4. Resources

| URI | Content |
|-----|---------|
| `fracktal://projects` | Storage stats and per-project counts. |
| `fracktal://project/{project_id}/working-set` | Working set for a project. |
| `fracktal://project/{project_id}/context` | Default 2000-token context pack. |

## 5. Troubleshooting

- **Missing old memories** — run `fracktal migrate <old codex dir>`.
- **Integrity error on retrieve** — the stored bytes no longer match the
  recorded SHA-256. Run `verify_store` to list all affected records.
- **Search returns nothing for a new record** — wait for the write call to
  return before searching; writes are committed before the tool responds.
- **Concurrent agents** — the store uses SQLite WAL and retries lock waits for
  up to 30 seconds. Keep `project_id` and `agent_id` stable per agent.

## Phase 9–11 tools and client configs (v2.1.0)

New MCP tools:

- `build_fractal_context(project_id, query=None, token_budget=2000, session_id=None,
  agent_id=None, max_items=12, mode="expanded"|"outline")` — evidence-traceable
  context pack with checkpoint, active/superseded decisions, constraints and
  failures, duplicate merging and explicit references. `mode="outline"` returns
  only the compact working set.
- `expand_evidence(ids, agent_id=None, project_id=None, token_budget=None)` —
  expand reference IDs into exact, SHA-256-verified, model-readable content.
  Missing/private/other-agent IDs are reported in `missing_ids`; budget-deferred
  IDs in `deferred_ids`.
- `compact_memory(project_id, use_repair=True, use_templates=True,
  adaptive=True, level=3)` — offline fractal compaction for one project; skipped
  if not smaller. `fracktal compact --project-id ... --level 9` is equivalent.
- `aiwg_sync(action, project_id, aiwg_dir=None, query=None, token_budget=1500)`
  — optional AIWG `import`, `status`, `export`.

CLI onboarding: `python -m fracktal.cli init --project-id my-project` (creates
the database and prints next steps). Legacy tools/resources are unchanged.

Client configuration examples: `examples/clients/` (Freebuff, Claude Code,
Codex, Cursor, Windows). Streamable HTTP remains opt-in and binds
`127.0.0.1:8765` by default; there is no built-in HTTP authentication, so keep
it on loopback or front it with an authenticated proxy.

---

*Fracktal is a Larity Labs product. Infinite projects. Finite context.*
