# Backup and Recovery

Everything lives in one local SQLite database and one config file:

```text
~/.fracktal/memory.db          (FRACKTAL_DB overrides this path)
~/.fracktal/config.json
~/.fracktal/backups/
```

## Create a backup

```bash
python -m fracktal.cli backup
# -> ~/.fracktal/backups/manual-YYYYMMDD-HHMMSS.sqlite (keeps newest 7 by default)

python -m fracktal.cli backup --output D:\backups\fracktal-2026-12-28.sqlite
```

The backup uses SQLite's online backup API, so it is consistent while agents
are running. Do not copy the live `.db` file together with its `-wal` file by
hand while a process is writing.

Automatic backups: `fracktal upgrade` and `fracktal setup` create
`pre-upgrade-<timestamp>.sqlite` before touching an older schema. Change
`storage.backup_keep` in Settings or `config.json` to keep more or fewer.

## Restore a backup

```bash
python -m fracktal.cli restore --backup ~/.fracktal/backups/manual-2026-12-28.sqlite
# If a database already exists, pass --force; a safety copy is made first.
```

`restore` checks the backup first (`PRAGMA integrity_check`) and refuses a
damaged file. Stop agents before restoring. After restore, run:

```bash
python -m fracktal.cli doctor --repair
python -m fracktal.cli diagnostics
```

## Export and import one project

JSON export is portable across machines and independent of SQLite files:

```bash
python -m fracktal.cli export --project-id my-project --output my-project.json
python -m fracktal.cli import --input my-project.json --project-id my-project
python -m fracktal.cli import --input my-project.json --project-id restored-copy
```

- The export contains records, decisions and checkpoints with SHA-256 digests.
- Import verifies every digest and rejects modified or malformed records.
- Importing into the same project skips duplicates. Importing into another
  project in the same database remaps colliding ids.
- Imported text is stored as untrusted data; nothing is executed.
- Private records require an `agent_id`; use `--shared-only` to exclude them.

## Reversible checkpoints and rollback

Every `session_end` and every manual checkpoint is kept in append-only
history. In the dashboard (Projects → checkpoints) or via MCP:

- `restore_checkpoint` returns the exact content, plan and state and logs the
  restore.
- `rollback_to_checkpoint` creates a new checkpoint that points back to the
  old one; older checkpoints stay.

Archive vs delete: archiving a memory is reversible (`archive_memory`), and
retention only archives. Deleting is permanent and is disabled for agents
unless `agent_permissions.allow_delete` is true. Every archive, edit, delete,
restore and import writes an entry to the local audit log (metadata only, no
content).

## Crash and interruption recovery

- SQLite WAL replays committed transactions on the next open. A killed writer
  cannot leave a half-written record visible.
- Background compaction runs in a separate process and applies its archive in
  one short transaction. If the worker dies, the job is marked `interrupted`
  on the next maintenance call; stored data is unchanged. Start it again.
- Search index problems: `fracktal doctor --repair` rebuilds the full-text
  index from stored records; content hashes are still verified.

---

*Fracktal is a Larity Labs product. Infinite projects. Finite context.*
