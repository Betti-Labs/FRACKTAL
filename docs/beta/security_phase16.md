# Fracktal transfer security review — Phase 16

**Scope:** the cross-machine transfer implementation in `fracktal/transfer.py`
and its CLI/desktop callers. **Kind of review:** code-level security review
with regression tests. It is **not** a formal external cryptographic audit and
no third-party penetration test was performed.

**Verdict:** the Phase 15 construction was replaced in format version 2 with
AES-256-GCM and a memory-hard KDF from the maintained `cryptography` library.
Version 1 archives are still readable through a clearly marked legacy path.
The remaining risks are normal operational risks (passphrase strength,
transport channel, unencrypted exports when the user chooses no passphrase).

## Phase 15 construction: what was found

Phase 15 (format version 1) encrypted working-set payloads with a custom
construction built only from the Python standard library:

1. PBKDF2-HMAC-SHA256, 200,000 iterations, 16-byte salt, 64 bytes of output
   split into an encryption key and a MAC key.
2. "Encryption" by XOR with `HMAC-SHA256(enc_key, nonce || counter)` blocks
   (a custom counter-mode stream, 16-byte nonce).
3. Authentication with HMAC-SHA256 over the canonical header, nonce and
   ciphertext (encrypt-then-MAC).

Findings:

| Area | Phase 15 state | Risk |
| --- | --- | --- |
| Cipher | Custom HMAC counter-mode XOR stream | Not a vetted AEAD; no misuse-resistance or independent review; nonce reuse would leak plaintext XOR. |
| Authentication | HMAC-SHA256 encrypt-then-MAC | Correct pattern, but built and wired by hand; only the chosen header fields (`format`, `version`, `created_at`, `project_id`) were bound, not KDF parameters or algorithm name. |
| Key derivation | PBKDF2-HMAC-SHA256, 200k iterations | Acceptable but weak by current memory-hard standards; not memory-hard. |
| Nonce management | 16-byte random nonce per archive | Random 128-bit nonce was safe for the stream; no explicit check or documented guarantee. |
| Metadata exposure | Envelope held `created_at`, `project_id`, `source.machine` in plaintext | Project name and hostname visible in an encrypted archive. |
| Parameter validation | Iteration count bounded 10k–5M on open; salt length ≥ 8 | Reasonable, but no cryptographic parameter validation beyond that. |
| Replay / duplicates | Revision + `base_revision` conflict logic | Sound: replaying an old bundle cannot overwrite newer records. |
| Manifest | SHA-256 counts and per-collection hashes plus per-record SHA-256 | Sound for corruption detection (not a keyed MAC). |
| Version handling | Only version 1 accepted | No upgrade path was available. |
| Legacy compatibility | n/a | n/a |

No functional vulnerability was demonstrated in the v1 import logic. The main
problem was the construction itself: custom cryptography is not sufficient
evidence of security.

## Version 2 design

- **AEAD:** AES-256-GCM from `cryptography.hazmat.primitives.ciphers.aead.AESGCM`.
  No custom encryption code is used for new archives.
- **Key derivation:** scrypt by default (`cryptography` `Scrypt`):
  n=2^15 (32,768), r=8, p=1, 16-byte random salt, 32-byte key. Optionally
  PBKDF2-HMAC-SHA256 with 600,000 iterations (`kdf="pbkdf2-hmac-sha256"`), still
  accepted on open. Minimum accepted PBKDF2 iterations on open: 100,000.
- **Nonce:** 12-byte (96-bit) random nonce from `secrets.token_bytes(12)` for
  every archive; never derived from the passphrase, salt or content.
- **Associated data (AAD):** canonical JSON of `format`, `version`,
  `encrypted`, `algorithm`, and the normalized KDF metadata (`name`, `salt`,
  `n`/`r`/`p` or `iterations`, `length`). Tampering with any of these fields
  fails GCM authentication. Unknown envelope fields and unknown KDF fields are
  rejected so the authenticated header is unambiguous.
- **Metadata minimization:** encrypted v2 envelopes contain only
  `format`, `version`, `encrypted`, `algorithm`, `kdf`, `nonce`, `ciphertext`
  and `integrity`. `project_id`, source machine, timestamps, manifest,
  decisions, checkpoints and records are inside the ciphertext. The payload
  SHA-256 in `integrity` is a hash only and does not reveal content.
- **KDF bounds on open (DoS protection):** scrypt n must be a power of two in
  [2^14, 2^20], r in [1, 16], p in [1, 4], memory cost 128·n·r ≤ 512 MiB;
  PBKDF2 iterations in [100,000, 5,000,000]; salt length 16–64 bytes; nonce
  exactly 12 bytes; key length exactly 32 bytes; ciphertext at least 16 bytes.
  Invalid, non-integer, boolean or out-of-range values raise `TransferError`
  before any expensive derivation runs.
- **Integrity:** GCM tag covers ciphertext + AAD. In addition, the envelope
  carries `ciphertext_sha256` and `payload_sha256`; both are verified when
  present (and required for v2 encrypted archives, where
  `ciphertext_sha256` is mandatory). The payload manifest is then verified:
  collection counts, per-collection canonical SHA-256, record shape and
  per-record content SHA-256.
- **Unencrypted v2 archives:** no encryption; a SHA-256 over the canonical
  payload detects corruption and incomplete files. The UI and CLI state that
  transport security is the user's responsibility in this mode.
- **Version handling:** `TRANSFER_VERSION = 2`. `seal_working_set` and
  `export_to_file` only create version 2. `open_envelope` accepts versions 1
  and 2. Payload version must match the envelope version. Unknown versions and
  version booleans are rejected.
- **Legacy v1 read-only path:** `_open_envelope_v1` keeps the old
  PBKDF2-HMAC-SHA256 + HMAC-SHA256 XOR stream + encrypt-then-MAC check so old
  bundles still import. It is clearly labelled legacy in code and docs. Known
  envelope fields are allow-listed; wrong passphrase, tampered ciphertext,
  tampered `created_at` or `project_id`, malformed base64 and bad parameters
  are rejected. The legacy encryption helpers are never called by
  `seal_working_set`.
- **Replay and duplicate imports:** each payload now has a random `bundle_id`
  (informational). Replay is handled by record revisions and `base_revision`:
  importing the same bundle twice skips duplicates; importing an old bundle
  after a local edit reports a conflict and, with the default `skip` policy,
  leaves local content unchanged. `keep-both` stores the incoming copy under a
  new id; `fail` raises before any write.
- **File writes:** `export_to_file` writes to a temporary file next to the
  target and atomically replaces it after writing. Failed exports leave no
  partial target file.
- **Inspect output:** `inspect_transfer` decrypts first and then reports
  metadata, plus `version`, `bundle_id`, `encryption` (`algorithm`, `kdf`,
  `legacy`) and `integrity.aead`. For an encrypted archive, `inspect` requires
  the passphrase.

## Tests added

`tests/test_phase16_transfer_security.py` (12 tests, all passing):

- AES-256-GCM/scrypt roundtrip, header metadata not exposed, independent
  import, counts and content equality;
- PBKDF2 option roundtrip;
- unique nonce, salt and ciphertext per archive;
- wrong passphrase and missing passphrase rejected; tampering with ciphertext,
  nonce, algorithm, scrypt n/r, dropping the integrity block, bad ciphertext
  checksum, unknown envelope field and unsupported version all rejected;
- hostile/out-of-range KDF parameters and malformed nonce values rejected;
- unencrypted manifest integrity (payload tamper, checksum tamper, manifest
  count mismatch, record hash mismatch);
- encrypted archive JSON contains no project id, host name or record content;
- legacy v1 archive opens, imports, reports `legacy: true`, wrong passphrase
  and tamper rejected, new seals are always v2;
- duplicate import idempotency and replay-after-edit conflict handling;
- malformed/truncated/empty/non-JSON inputs raise `TransferError`;
- atomic file export/import roundtrip and temporary-file cleanup.

`tests/test_phase15_intelligence.py` was updated only for the new format
version and envelope fields; its roundtrip, tamper and conflict tests still
pass. `scripts/demo_cross_machine.py` passed 9/9 steps with v2 archives.

## Residual risks and recommendations

- No formal external audit. The primitives are maintained and the usage is
  standard (AES-GCM with random 96-bit nonces and AAD), but an independent
  review of the full transfer flow is still recommended before a 1.0 release.
- Passphrase strength is the main offline-attack surface. Scrypt n=2^15 costs
  about 33 MiB and ~50–90 ms per guess on the qualification VM; weak
  passphrases remain guessable. Use a long unique passphrase and a password
  manager.
- Transport security stays with the user's channel (USB, scp/SSH, shared
  folder). Fracktal never opens a network memory service.
- Unencrypted transfers are readable by design; they are useful only for
  corruption detection on trusted channels.
- Legacy v1 archives keep the old construction for reading. Users should
  re-export them as v2. A future release may drop v1 read support.
- Archive size is bounded only by available memory (the whole payload is
  encrypted in one GCM message); very large working sets are not streamed.
  This is a scalability limitation, not a confidentiality break.
- Nonces are random 96-bit values. The probability of collision across an
  archive count far below 2^32 is negligible; no persistent nonce counter is
  kept. If a random source fails, the archive creation fails rather than
  falling back to a weak value (`secrets` is used).
- The desktop Continuity help text (`fracktal/desktop_assets/views-ops.js`)
  is owned by another Phase 16 workstream and must be updated to name
  AES-256-GCM and scrypt instead of the old HMAC stream.

## Packaging note

The maintained `cryptography` package is now a runtime dependency
(`requirements.txt`). PyInstaller builds must include its binary backends
(for example `cryptography.hazmat.bindings._rust` and the `cryptography`
package data); verify `fracktal.exe transfer` on Windows CI.
