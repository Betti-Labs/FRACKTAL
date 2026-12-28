# Migration guide

## From the original JSON-codex Fracktal (pre-2.0)

1. **Back up** the old memory directory (`~/.fracktal/codex` or wherever the
   original `mcp_server/memory_store.py` wrote JSON files).
2. Initialize a new SQLite database (or reuse an existing one):
   ```bash
   python -m fracktal.cli init --project-id my-project --db ~/.fracktal/memory.db
   ```
3. Import legacy records:
   ```bash
   python -m fracktal.cli migrate /path/to/old/codex --db ~/.fracktal/memory.db --project-id my-project
   ```
   Already imported legacy IDs are skipped on re-run. Each legacy record is
   re-stored losslessly with SHA-256 and searchable text.
4. Verify:
   ```bash
   python -m fracktal.cli doctor --db ~/.fracktal/memory.db
   ```
5. Point the MCP client at `mcp_server.server` instead of
   `mcp_server.legacy_server`. Old tools remain available in
   `mcp_server/legacy_server.py` for reference, and old tests/benchmarks are
   unchanged.

## From Fracktal MCP 2.0.0 (SQLite) to 2.1.0

Schema changes are automatic on first open of an existing database:

- `events.codec` column is added (default zlib; old rows keep working);
- `fractal_archives` table is created (empty until you compact a project).

No data rewrite is required; existing records remain readable and
`verify_store` passes. Take a backup anyway:

```python
from fracktal.store import FracktalStore
FracktalStore("~/.fracktal/memory.db").backup("/backup/pre-2.1.sqlite")
```

### Enable fractal compaction per project

```bash
python -m fracktal.cli compact --project-id my-project --db ~/.fracktal/memory.db --level 9
```

Compaction is skipped automatically when the archive would not be smaller than
inline storage. Events stay searchable and `retrieve_memory` decodes them
transparently. Use `--no-repair`, `--no-templates`, `--no-adaptive` for
ablation/debug only.

### Enable fractal context (optional)

Call `build_fractal_context` (or use the CLI/library) instead of
`build_context`; both remain available and backward compatible. References that
do not fit the token budget can be expanded exactly with
`expand_evidence(ids)`.

### AIWG artifacts

```bash
python -m fracktal.cli aiwg status --project-id my-project --aiwg-dir /path/to/project/.aiwg
python -m fracktal.cli aiwg import --project-id my-project --aiwg-dir /path/to/project/.aiwg
python -m fracktal.cli aiwg export --project-id my-project --aiwg-dir /path/to/project/.aiwg
```

Fracktal does not modify existing AIWG files; it only writes under
`.aiwg/fracktal/`. Re-running import is incremental (unchanged files skipped).

## Rollback

- Database schema: restore the pre-2.1 backup (or any backup made with
  `backup()`); the old 2.0 code opens its own schema fine.
- Compaction: there is no automatic "uncompact" command; the archive and
  inline data are equivalent. To revert a compacted project, restore a backup
  taken before compaction, or re-store events via export/import of full
  content (retrieved records are identical).
- Legacy data: original directory is untouched by `migrate`.
- MCP client: revert the client's server command to
  `mcp_server.legacy_server` to use the original store.

## Integrity checks after migration

`fracktal doctor` reports SQLite integrity (`ok`), events checked, digest
failures, FTS row counts and repaired status. A non-empty `failures` list means
data is corrupted; restore from backup before continuing.

---

*Fracktal is a Larity Labs product. Infinite projects. Finite context.*
