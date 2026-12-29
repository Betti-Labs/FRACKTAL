# Cross-machine continuity — Phase 15

**Status of evidence:** the transfer workflow is implemented and tested with two
independent SQLite stores on the Linux qualification VM. That demonstration is
labelled **simulated two-node local demo** in
`docs/beta/cross_machine_demo.json`. Physical CyberGeek ↔ KAMRUI execution is
still blocked (see `docs/beta/physical_qualification.md`).

## What is implemented

- Explicit, user-controlled working-set transfer. No memory server is exposed
  to the network and no automatic database synchronization exists.
- `fracktal/transfer.py` format `fracktal-transfer` v1 containing records
  (content, sha256, version revision, base_revision), decisions and checkpoints.
- **With a passphrase:** PBKDF2-HMAC-SHA256 (200,000 iterations, 16-byte salt)
  derives separate encryption/MAC keys; HMAC-SHA256 counter-mode XOR stream
  with a 16-byte nonce encrypts the JSON payload; HMAC-SHA256 encrypt-then-MAC
  authenticates it. Wrong passphrase, tampered ciphertext, truncated JSON and
  malformed envelopes are rejected before any write.
- **Without a passphrase:** the file is readable and protected only by a
  SHA-256 payload manifest for corruption detection. The UI and CLI warn users
  to use a trusted channel or set a passphrase.
- Record versioning: revision = SHA-256 over canonical content hash, summary,
  sorted tags, memory type, importance, status and scope. Each imported record
  keeps its `base_revision` in `extra.transfer`.
- Import rules:
  - unchanged record → duplicate skipped;
  - incoming `base_revision` equals local revision → fast-forward (safe update);
  - otherwise conflict → policy `skip` (default, keeps local record and
    reports conflict), `keep-both` (new local id) or `fail` (raises before any
    writes).
  - decisions and checkpoints conflict on the same id with different revisions;
    they do not silently overwrite.
- Integrity: every record content is checked against its stored SHA-256, record
  ids are verified against their project, and the report includes
  `integrity_verified`.

## CLI

```bash
# Export (prefer env/file passphrase over the command line)
fracktal transfer export --project-id fracktal --output fracktal.transfer.json \
  --passphrase-file ~/.fracktal_passphrase --machine cybergeek
fracktal transfer inspect --input fracktal.transfer.json --passphrase-file ~/.fracktal_passphrase
fracktal transfer import --input fracktal.transfer.json \
  --passphrase-file ~/.fracktal_passphrase --on-conflict skip
```

The desktop **Continuity** view exposes the same export, inspect and import
flows with a conflict-policy selector.

## Demonstration results

`scripts/demo_cross_machine.py` writes `docs/beta/cross_machine_demo.json` and
encrypted demo artifacts under `docs/beta/cross_machine_demo_artifacts/` (demo
passphrase only, not a secret). It passed all steps:

1. Create project memory, tasks, decisions, failures and a checkpoint on store A.
2. Export encrypted archive and inspect it (manifest verified, 6 records, 1
   decision, 1 checkpoint).
3. Import independently on store B (6 records imported, hashes 6/6 match).
4. Restore preview on B shows the checkpoint as latest with 0 records after it.
5. Duplicate import: 0 imported, 6 duplicates skipped.
6. Interrupted (truncated), corrupted, and wrong-passphrase archives rejected.
7. Record new progress on B: new records, decision and checkpoint.
8. Export back to A: 9/9 hashes match after return; no conflicts.
9. Conflicting edits on the same record on A and B:
   - `skip` reports conflict and keeps A's local content;
   - `keep-both` imports the incoming record under a new id;
   - `fail` raises and changes nothing.
10. Both stores remain independently usable with their own histories.

## Limits

- The encryption construction is a standard-library implementation written for
  this beta; it has not had an external cryptographic audit. Keep transfer files
  on trusted channels and use a strong passphrase.
- Transport security is the user's responsibility (USB, scp over SSH, shared
  folder). Fracktal does not transfer files itself.
- Only whole-record content conflicts are detected; field-level merging is not
  implemented. `keep-both` is intentionally explicit, not automatic.
- Physical two-machine results must be produced with the qualification scripts
  on CyberGeek and KAMRUI.
