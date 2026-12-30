# Optional AIWG interoperability

[AIWG](https://github.com/jmagly/aiwg) (AI Working Group) gives an AI assistant
reusable agents, skills, commands and workflow rules. It saves project
artifacts such as requirements, architecture decisions and test plans in a
`.aiwg/` folder in the project. AIWG is the workflow and governance layer: it
decides what a role does, what to check, and which documents must exist.

FRACKTAL is the memory layer. It keeps a compressed, hash-verified record of
work events and artifacts, and it returns a small, token-bounded context pack
for a specific question.

The two tools complement each other:

| Concern | Owner |
|---------|-------|
| Agent roles, workflow steps, approvals, document rules | AIWG |
| Long-term event history, decisions, checkpoints, context packs | FRACKTAL |
| Authoritative project documents (requirements, architecture, test plans) | AIWG (`.aiwg/`) |
| Verified copy of those documents, searchable and packed with event context | FRACKTAL |

FRACKTAL does not depend on AIWG. No AIWG code is imported and no AIWG
package is installed. The adapter only reads files in `.aiwg/` and, when asked,
writes inside `.aiwg/fracktal/`.

## What the adapter does

`fracktal/aiwg.py` provides three functions and three CLI commands.

### 1. Import artifacts

```bash
fracktal aiwg import --project-id my-project
```

- Finds the nearest `.aiwg/` folder from the current directory (or use
  `--aiwg-dir`).
- Reads `.md`, `.markdown`, `.txt`, `.json`, `.yaml`, `.yml`, `.rst` files up
  to 5 MB each. Skips `.aiwg/fracktal/` so its own exports are not re-imported.
- Stores each file as an `artifact` event with `source=aiwg`, the relative
  path, the directory names as tags, and the SHA-256 in metadata.
- Files with the same path and hash are skipped. Changed files are imported
  again. Repeated runs are cheap.

### 2. Show sync status

```bash
fracktal aiwg status --project-id my-project
```

Reports which `.aiwg/` artifacts are new, changed, unchanged, or missing since
the last import. Use it to see when FRACKTAL's memory is behind the documents.

### 3. Export a working-set snapshot

```bash
fracktal aiwg export --project-id my-project --query "auth regression" --token-budget 1500
```

Writes `.aiwg/fracktal/working-set.md`. It contains the active decisions and a
token-bounded context pack built by `build_context`. AIWG workflows can read
this file at the start of a task. FRACKTAL never edits other AIWG files.

## Python API

```python
from pathlib import Path
from fracktal.store import FracktalStore
from fracktal import aiwg

store = FracktalStore()  # ~/.fracktal/memory.db
aiwg_dir = Path("my-repo/.aiwg")
aiwg.import_aiwg(store, "my-project", aiwg_dir)
context = store.build_context("my-project", query="what must the API return?", token_budget=1200)
aiwg.export_context(store, "my-project", aiwg_dir, query="API contract", token_budget=1200)
```

## Suggested combined workflow

1. AIWG deploys the workflows and creates `.aiwg/` documents as usual.
2. At the start of a session, the agent calls `restore_working_set` and
   `build_context` from FRACKTAL.
3. During the session, the agent records tool runs, diffs, tests and decisions
   in FRACKTAL.
4. After AIWG writes or updates a document under `.aiwg/`, run
   `fracktal aiwg import` so the memory stays current.
5. When an AIWG workflow needs a compact history, run
   `fracktal aiwg export`.

## What was verified and what was not

Verified in this repository:

- Reading a `.aiwg/` tree, importing artifacts, skipping unchanged files,
  detecting changed files, and searching imported artifacts (`tests/test_store.py`).
- Exporting `.aiwg/fracktal/working-set.md` and not re-importing it.
- The adapter runs with no AIWG package installed.

## Phase 11 real AIWG validation (update)

The earlier limitation above is superseded by Phase 11 validation:

- The AIWG repository was cloned and its CLI was built (`npm ci` +
  `npm run build:cli`, version `aiwg 2026.12.6`).
- `aiwg init --non-interactive --yes` was run in a fresh temporary project; it
  created `.aiwg/aiwg.config`, `AIWG.md` and `WORKSPACE.md`. This uncovered a
  real integration gap: the adapter initially ignored the extensionless
  `.aiwg/aiwg.config` file. `fracktal/aiwg.py` now imports `aiwg.config` and
  `storage.config` as well as the existing text suffixes.
- The adapter was run against real AIWG repository fixture trees
  (`test/fixtures/mcp-test-project/.aiwg` and
  `test/fixtures/context-memory-firewall/.aiwg`) plus real repo artifacts
  (`README.md`, `AIWG.md`, `setup.aiwg.yaml`, a JSON schema) in a project path
  containing spaces and Unicode (`AIWG Prüfung — проект`).
- Verified: 13 artifacts imported losslessly with matching SHA-256; repeated
  import skipped all 13; modifying one file + adding one + deleting one gave
  imported=2, skipped=11, missing=[deleted file]; `status` matched; Unicode
  paths worked; `export_context` wrote `.aiwg/fracktal/working-set.md` with
  active decision and checkpoint; the export directory was not re-imported;
  `verify_integrity` passed on the mixed store; firewall fixture artifacts were
  stored and returned as reference data only.
- Still not exercised: AIWG `use`/framework deployment workflows and live
  multi-agent AIWG orchestration. Fracktal never modifies AIWG-owned files and
  only writes under `.aiwg/fracktal/`.

Raw results: `docs/aiwg_validation_results.json`. Reproduce with
`python benchmarks/aiwg_validation.py` when the AIWG repository (with built
`dist/`) is at `/tmp/aiwg`.

## Phase 18: `fracktal integrate aiwg`

AIWG stays the workflow owner. Fracktal reads `.aiwg/` artifacts and writes only
inside `.aiwg/fracktal/`. It never edits `.aiwg/aiwg.config`.

```bash
fracktal integrate aiwg                 # detect AIWG, import .aiwg artifacts, write manifest
fracktal integrate aiwg --dry-run       # show what would be written
fracktal integrate aiwg --export        # also write .aiwg/fracktal/working-set.md
fracktal integrate aiwg --status        # installation, version, connection and sync health
fracktal integrate aiwg --disable       # remove only Fracktal-owned files under .aiwg/fracktal/
```

- Discovery checks `aiwg`, `aiwg.cmd` and common npm global locations (fixes
  Windows Python where the extensionless launcher is not resolved by
  `shutil.which`). Version and package path come from `node_modules/aiwg/package.json`.
- Validated on this machine with AIWG `2026.11.0`: real `aiwg init` created
  `.aiwg/aiwg.config`, `AIWG.md` and `WORKSPACE.md`; integration imported
  `.aiwg/aiwg.config`, wrote `.aiwg/fracktal/integration.json` and
  `working-set.md`, left `aiwg.config` byte-identical, reported connected, and
  `--disable` removed only Fracktal-owned files.
- Phase 18B: `aiwg init` writes `AIWG.md` and `WORKSPACE.md` at project root.
  The adapter now imports both read-only as `project-root/AIWG.md` and
  `project-root/WORKSPACE.md` with provenance and revision hashes, alongside
  `.aiwg/` artifacts. AIWG remains authoritative; Fracktal never edits root
  instructions. Status detects changed, deleted and renamed artifacts (rename =
  old missing path + new path with identical SHA-256). Dry-run disconnect plans
  removal without deleting files.
- `fracktal integrate aiwg --status` reports installation, version, manifest,
  artifact sync, root instruction sync and existing-config preservation checks.
  Compatibility levels per AIWG mechanism are in
  `docs/beta/compatibility_matrix.md`. No AIWG lifecycle hook API is assumed or
  called; workflow/governance stays owned by AIWG.
- Latest stable release was not checked online in this offline session. The
  installed version and the earlier validated `2026.12.6` CLI are the tested
  versions; other versions are reported as unknown, not rejected.
- Optional desktop view **Convergence → AIWG Integration** and the new
  **Integration Center** show installation, version, connection, manifest,
  root instructions and artifact sync health.

## What remains unverified

- Running AIWG deployment/workflow commands together with FRACKTAL on a live
  project beyond `aiwg init` + artifact import/export (see above).
- AIWG lifecycle hook integration would need an upstream-supported mechanism
  and cooperation; no official partnership or endorsement is claimed.
- Modified-and-renamed files appear as deleted + new (hash pairing only detects
  pure renames).

---

*Fracktal is a Larity Labs product. Infinite projects. Finite context.*
