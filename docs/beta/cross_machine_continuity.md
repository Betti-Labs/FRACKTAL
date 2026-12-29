# Cross-machine continuity — Phase 16

**Status of evidence:** the transfer workflow is implemented and tested with two
independent SQLite stores on the Linux qualification VM. That demonstration is
labelled **simulated two-node local demo** in
`docs/beta/cross_machine_demo.json`. Physical CyberGeek ↔ KAMRUI execution is
still blocked (see `docs/beta/physical_qualification.md`).

## What is implemented

- Explicit, user-controlled working-set transfer. No memory server is exposed
  to the network and no automatic database synchronization exists.
- `fracktal/transfer.py` format `fracktal-transfer` **version 2** containing
  records (content, sha256, version revision, base_revision), decisions,
  checkpoints, a `bundle_id` and a SHA-256 manifest.
- **With a passphrase (version 2):** the payload is encrypted and authenticated
  with **AES-256-GCM** from the maintained `cryptography` library.
  - Key derivation: **scrypt** (n=2^15, r=8, p=1, 16-byte random salt, 32-byte
    key) by default. PBKDF2-HMAC-SHA256 (600,000 iterations) is available with
    `kdf="pbkdf2-hmac-sha256"` and is accepted when opening.
  - Nonce: a fresh random 96-bit nonce for every archive. No nonce is reused.
  - Associated data (AAD): the envelope header (`format`, `version`,
    `encrypted`, `algorithm`, normalized KDF parameters) is bound to the
    ciphertext. Any change to these fields fails authentication.
  - Encrypted envelopes carry no plaintext metadata (`project_id`, source
    machine, timestamps, manifest and records stay inside the ciphertext).
  - KDF parameter bounds protect against hostile archives (scrypt memory cost up
    to 512 MB, PBKDF2 iterations 100,000–5,000,000, nonces and salts fixed
    length). Unknown fields are rejected.
  - Wrong passphrase, tampered ciphertext, nonce, AAD, KDF parameters or
    truncated files are rejected before any write.
- **Without a passphrase (version 2):** the file is readable and protected only
  by a SHA-256 payload manifest for corruption detection. The UI and CLI warn
  users to use a trusted channel or set a passphrase.
- **Backward compatibility:** version 1 archives (the Phase 15
  PBKDF2-HMAC-SHA256 + HMAC-SHA256 XOR stream construction) are still opened
  and imported through a clearly marked **read-only legacy path**. New exports
  are always version 2. Re-export an old bundle to upgrade it. Legacy v1
  tampering, wrong passphrase and malformed archives are still rejected.
- Record versioning: revision = SHA-256 over canonical content hash, summary,
  sorted tags, memory type, importance, status and scope. Each imported record
  keeps its `base_revision` in `extra.transfer`. Replaying an old bundle after
  local edits is detected as a conflict and cannot overwrite newer records.
- Import rules:
  - unchanged record → duplicate skipped;
  - incoming `base_revision` equals local revision → fast-forward (safe update);
  - otherwise conflict → policy `skip` (default, keeps local record and
    reports conflict), `keep-both` (new local id) or `fail` (raises before any
    writes).
  - decisions and checkpoints conflict on the same id with different revisions;
    they do not silently overwrite.
- Integrity: every record content is checked against its stored SHA-256, the
  manifest counts and checksums are verified, and the report includes
  `integrity_verified`.

Security review details: `docs/beta/security_phase16.md`.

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
flows with a conflict-policy selector. Its help text now names AES-256-GCM and
scrypt (see `fracktal/desktop_assets/views-ops.js`).

## Demonstration results

`scripts/demo_cross_machine.py` writes `docs/beta/cross_machine_demo.json` and
encrypted demo artifacts under `docs/beta/cross_machine_demo_artifacts/` (demo
passphrase only, not a secret). It passed all 9/9 steps with version 2
archives:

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

- The version 2 construction uses maintained library primitives
  (`cryptography`: AES-256-GCM, scrypt, PBKDF2) and has unit tests, but it has
  not had a formal external cryptographic audit.
- Transport security is the user's responsibility (USB, scp over SSH, shared
  folder). Fracktal does not transfer files itself.
- Passphrase strength matters: an attacker with a copy of the file and a weak
  passphrase can try offline guesses. Use a long passphrase or a password
  manager.
- Legacy version 1 archives keep the old construction for reading only. Do not
  create new version 1 archives.
- Only whole-record content conflicts are detected; field-level merging is not
  implemented. `keep-both` is intentionally explicit, not automatic.
- Physical two-machine results must be produced with the qualification scripts
  on CyberGeek and KAMRUI.
