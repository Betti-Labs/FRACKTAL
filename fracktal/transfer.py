"""User-controlled cross-machine project transfer (Phase 15).

Fracktal does not expose a memory server to the network and does not run
automatic database synchronization. Transfer is an explicit file the user
moves through a channel they control (USB drive, scp/SSH, shared folder).

Two integrity layers are available:

* Without a passphrase: a SHA-256 manifest lets the receiver detect corruption
  and incomplete files. Transport security depends on the user's channel.
* With a passphrase: the payload is encrypted and authenticated with AES-256-GCM
  from the maintained ``cryptography`` library. The key comes from scrypt
  (default, n=2^15, r=8, p=1) or PBKDF2-HMAC-SHA256 (600,000 iterations,
  optional). Every archive uses a fresh random 96-bit nonce and binds the
  envelope header as associated data (AAD). A wrong passphrase or a modified
  file is rejected before any write.

Archive format version 2 is written. Version 1 archives (the Phase 15
PBKDF2/HMAC-SHA256 construction) are still accepted for reading only, in a
clearly marked legacy code path, so users can import old bundles and re-export
them as version 2.

Imports are conflict aware. Each record carries a revision. When a machine
receives an update for a record it imported earlier and did not change, the
update is applied safely (fast-forward). When both machines changed the same
record, the import reports a conflict and the caller chooses ``skip``,
``keep-both`` or ``fail``. Nothing is overwritten silently.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import math
import os
import secrets
import socket
import time
import uuid
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.scrypt import Scrypt

from .codec import sha256_text
from .store import MEMORY_STATUSES, MEMORY_TYPES, StoreError, FracktalStore

TRANSFER_FORMAT = "fracktal-transfer"
TRANSFER_VERSION = 2
LEGACY_TRANSFER_VERSION = 1
SUPPORTED_TRANSFER_VERSIONS = (LEGACY_TRANSFER_VERSION, TRANSFER_VERSION)
ENCRYPTION_ALGORITHM = "aes-256-gcm"
NONCE_BYTES = 12
PBKDF2_SALT_BYTES = 16
KEY_BYTES = 32
KDF_SCRYPT = "scrypt"
KDF_PBKDF2 = "pbkdf2-hmac-sha256"
SCRYPT_N = 1 << 15
SCRYPT_R = 8
SCRYPT_P = 1
KDF_ITERATIONS = 600_000  # PBKDF2-HMAC-SHA256 option (optional)
SCRYPT_MIN_N = 1 << 14
SCRYPT_MAX_N = 1 << 20
SCRYPT_MAX_MEM_BYTES = 512 * 1024 * 1024
PBKDF2_MIN_ITERATIONS = 100_000
PBKDF2_MAX_ITERATIONS = 5_000_000
MIN_SALT_BYTES = 16
MAX_SALT_BYTES = 64

# Legacy (version 1, read-only) constants.
LEGACY_NONCE_BYTES = 16
LEGACY_MIN_ITERATIONS = 10_000
LEGACY_MAX_ITERATIONS = 5_000_000
CONFLICT_POLICIES = ("skip", "keep-both", "fail")

_ENVELOPE_V2_ENCRYPTED_KEYS = {
    "format", "version", "encrypted", "algorithm", "kdf", "nonce", "ciphertext", "integrity",
}
_ENVELOPE_V2_PLAIN_KEYS = {
    "format", "version", "encrypted", "created_at", "project_id", "source", "integrity", "payload",
}
_ENVELOPE_V1_ENCRYPTED_KEYS = {
    "format", "version", "created_at", "project_id", "source", "encrypted", "kdf", "nonce",
    "ciphertext", "mac", "integrity",
}
_ENVELOPE_V1_PLAIN_KEYS = {
    "format", "version", "created_at", "project_id", "source", "encrypted", "integrity", "payload",
}


class TransferError(Exception):
    """Transfer bundle error: bad format, integrity failure or conflict."""


def _canonical(value: Any) -> bytes:
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False, default=str).encode("utf-8")


def _sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _record_revision(record: Dict[str, Any]) -> str:
    fields = {
        "content_sha256": record.get("sha256") or sha256_text(record.get("content") or ""),
        "summary": record.get("summary") or "",
        "tags": sorted(str(t) for t in (record.get("tags") or [])),
        "memory_type": record.get("memory_type") or "note",
        "importance": record.get("importance"),
        "status": record.get("status") or "active",
        "scope": record.get("scope") or "shared",
    }
    return _sha256_bytes(_canonical(fields))


def _decision_revision(decision: Dict[str, Any]) -> str:
    return _sha256_bytes(
        _canonical(
            {
                "title": decision.get("title") or "",
                "rationale": decision.get("rationale") or "",
                "status": decision.get("status") or "open",
                "supersedes": decision.get("supersedes"),
                "superseded_by": decision.get("superseded_by"),
                "tags": sorted(str(t) for t in (decision.get("tags") or [])),
            }
        )
    )


def _checkpoint_revision(checkpoint: Dict[str, Any]) -> str:
    return _sha256_bytes(
        _canonical(
            {
                "summary": checkpoint.get("summary") or "",
                "plan": checkpoint.get("plan") or "",
                "state": checkpoint.get("state") or {},
                "content_event_id": checkpoint.get("content_event_id"),
                "parent_id": checkpoint.get("parent_id"),
            }
        )
    )


# Structured convergence intelligence carried with a working set.
CONVERGENCE_TRANSFER_VERSION = 1
_CONV_JSON_COLUMNS: Dict[str, Tuple[str, ...]] = {
    "project_missions": ("acceptance_criteria", "deferred", "blockers", "scope_changes", "acceptance_policy"),
    "capabilities": ("requirements", "limitations", "dependencies", "metadata"),
    "evidence": ("files", "modules", "dependencies", "config", "environment", "acceptance_criteria"),
    "project_snapshots": ("files", "modules", "dependencies", "config", "environment"),
    "snapshot_history": ("files", "modules", "dependencies", "config", "environment"),
    "failed_approaches": ("evidence", "conditions", "alternatives"),
    "loop_interventions": ("evidence",),
    "blockers": ("scope", "extra"),
    "blocker_events": ("evidence_ids",),
}
_CONV_COLUMNS: Dict[str, Tuple[str, ...]] = {
    "project_missions": (
        "project_id", "objective", "milestone", "acceptance_criteria", "deferred", "blockers",
        "scope_changes", "acceptance_policy", "created_at", "updated_at",
    ),
    "capabilities": (
        "id", "project_id", "name", "description", "state", "requirements", "limitations",
        "dependencies", "metadata", "created_at", "updated_at",
    ),
    "evidence": (
        "id", "project_id", "capability_id", "kind", "summary", "result", "source_revision",
        "test_name", "files", "modules", "dependencies", "config", "environment",
        "acceptance_criteria", "content_sha256", "provenance", "status", "invalidated_at",
        "invalidated_reason", "created_at",
    ),
    "project_snapshots": (
        "project_id", "source_revision", "files", "modules", "dependencies", "config",
        "environment", "updated_at", "created_at",
    ),
    "snapshot_history": (
        "id", "project_id", "source_revision", "files", "modules", "dependencies", "config",
        "environment", "created_at",
    ),
    "failed_approaches": (
        "id", "project_id", "objective", "approach", "implementation", "observed_failure",
        "evidence", "root_cause", "conditions", "alternatives", "viable_if", "confidence",
        "status", "created_at",
    ),
    "loop_interventions": (
        "id", "project_id", "loop_key", "kind", "subject", "occurrences", "evidence",
        "diagnosis", "recommendation", "what_changed", "confidence", "status", "override_note",
        "created_at", "updated_at",
    ),
    "blockers": ("id", "project_id", "text", "scope", "extra", "created_at"),
    "blocker_events": (
        "id", "blocker_id", "project_id", "action", "evidence_ids", "reason",
        "superseded_by", "agent_id", "created_at",
    ),
}


def _normalize_conv_row(table: str, raw: Dict[str, Any]) -> Dict[str, Any]:
    row: Dict[str, Any] = {}
    for col in _CONV_COLUMNS[table]:
        value = raw.get(col)
        if col in _CONV_JSON_COLUMNS[table]:
            default: Any = {} if col in {"files", "modules", "dependencies", "config", "environment", "conditions", "acceptance_policy", "metadata", "scope", "extra"} else []
            value = _json_value(value, default)
        row[col] = value
    return row


def _conv_revision(item: Dict[str, Any]) -> str:
    body = {k: v for k, v in item.items() if k not in {"revision", "project_id"}}
    return _sha256_bytes(_canonical(body))


def _export_convergence(store: FracktalStore, project_id: str) -> Dict[str, Any]:
    with store._read() as conn:
        mission_row = conn.execute("SELECT * FROM project_missions WHERE project_id = ?", (project_id,)).fetchone()
        snapshot_row = conn.execute("SELECT * FROM project_snapshots WHERE project_id = ?", (project_id,)).fetchone()
        tables = {
            table: [dict(r) for r in conn.execute(
                f"SELECT * FROM {table} WHERE project_id = ? ORDER BY created_at, id" if table not in {"project_missions", "project_snapshots"}
                else f"SELECT * FROM {table} WHERE project_id = ?",
                (project_id,),
            ).fetchall()]
            for table in ("capabilities", "evidence", "snapshot_history", "failed_approaches", "loop_interventions", "blockers", "blocker_events")
        }

    def stamped(table: str, row: Dict[str, Any]) -> Dict[str, Any]:
        item = _normalize_conv_row(table, row)
        item["revision"] = _conv_revision(item)
        return item

    return {
        "version": CONVERGENCE_TRANSFER_VERSION,
        "mission": stamped("project_missions", dict(mission_row)) if mission_row is not None else None,
        "capabilities": [stamped("capabilities", r) for r in tables["capabilities"]],
        "evidence": [stamped("evidence", r) for r in tables["evidence"]],
        "snapshot": stamped("project_snapshots", dict(snapshot_row)) if snapshot_row is not None else None,
        "snapshot_history": [stamped("snapshot_history", r) for r in tables["snapshot_history"]],
        "failed_approaches": [stamped("failed_approaches", r) for r in tables["failed_approaches"]],
        "interventions": [stamped("loop_interventions", r) for r in tables["loop_interventions"]],
        "blockers": [stamped("blockers", r) for r in tables["blockers"]],
        "blocker_events": [stamped("blocker_events", r) for r in tables["blocker_events"]],
    }


def create_working_set(store: FracktalStore, project_id: str) -> Dict[str, Any]:
    """Build a versioned, integrity-hashed working set from one project."""
    exported = store.export_memories(project_id=project_id, include_private=True)
    records: List[Dict[str, Any]] = []
    for raw in exported.get("records") or []:
        record = dict(raw)
        record["project_id"] = project_id
        extra = record.get("extra") if isinstance(record.get("extra"), dict) else {}
        transfer_meta = extra.get("transfer") if isinstance(extra.get("transfer"), dict) else None
        current_rev = _record_revision(record)
        stored_rev = transfer_meta.get("revision") if transfer_meta else None
        if transfer_meta and stored_rev:
            if stored_rev == current_rev:
                base_revision = transfer_meta.get("based_on") or stored_rev
            else:
                # Local edit after import: this is the base the other side knows.
                base_revision = stored_rev
        else:
            base_revision = None
        record["revision"] = current_rev
        record["base_revision"] = base_revision
        records.append(record)
    decisions: List[Dict[str, Any]] = []
    for raw in exported.get("decisions") or []:
        decision = dict(raw)
        decision["revision"] = _decision_revision(decision)
        decisions.append(decision)
    checkpoints: List[Dict[str, Any]] = []
    for raw in exported.get("checkpoints") or []:
        checkpoint = dict(raw)
        checkpoint["revision"] = _checkpoint_revision(checkpoint)
        checkpoints.append(checkpoint)
    convergence = _export_convergence(store, project_id)
    payload = {
        "format": TRANSFER_FORMAT,
        "version": TRANSFER_VERSION,
        "kind": "working-set",
        "bundle_id": str(uuid.uuid4()),
        "created_at": time.time(),
        "source": {
            "machine": socket.gethostname(),
            "project_id": project_id,
            "db_schema": 3,
        },
        "project_id": project_id,
        "records": records,
        "decisions": decisions,
        "checkpoints": checkpoints,
        "convergence": convergence,
        "manifest": {
            "records": len(records),
            "decisions": len(decisions),
            "checkpoints": len(checkpoints),
            "records_sha256": _sha256_bytes(_canonical(records)),
            "decisions_sha256": _sha256_bytes(_canonical(decisions)),
            "checkpoints_sha256": _sha256_bytes(_canonical(checkpoints)),
            "convergence": {
                "version": convergence["version"],
                "mission": 1 if convergence["mission"] else 0,
                "capabilities": len(convergence["capabilities"]),
                "evidence": len(convergence["evidence"]),
                "snapshot": 1 if convergence["snapshot"] else 0,
                "snapshot_history": len(convergence["snapshot_history"]),
                "failed_approaches": len(convergence["failed_approaches"]),
                "interventions": len(convergence["interventions"]),
                "sha256": _sha256_bytes(_canonical(convergence)),
            },
        },
    }
    return payload


def _require_int(value: Any, field: str, minimum: int, maximum: int) -> int:
    if isinstance(value, bool) or not isinstance(value, int):
        raise TransferError(f"Malformed encryption parameters in transfer archive: {field} must be an integer")
    if value < minimum or value > maximum:
        raise TransferError(f"Malformed encryption parameters in transfer archive: {field} is out of range")
    return value


def _hex_field(value: Any, field: str, *, min_bytes: int, max_bytes: Optional[int] = None) -> bytes:
    if not isinstance(value, str) or not value:
        raise TransferError(f"Malformed encryption parameters in transfer archive: {field} is missing")
    try:
        raw = bytes.fromhex(value)
    except ValueError as exc:
        raise TransferError(f"Malformed encryption parameters in transfer archive: {field} is not valid hex") from exc
    if len(raw) < min_bytes or (max_bytes is not None and len(raw) > max_bytes):
        raise TransferError(f"Malformed encryption parameters in transfer archive: {field} has an invalid length")
    return raw


def _derive_key_scrypt(passphrase: str, salt: bytes, *, n: int, r: int, p: int) -> bytes:
    return Scrypt(salt=salt, length=KEY_BYTES, n=n, r=r, p=p).derive(passphrase.encode("utf-8"))


def _derive_key_pbkdf2(passphrase: str, salt: bytes, *, iterations: int) -> bytes:
    return hashlib.pbkdf2_hmac("sha256", passphrase.encode("utf-8"), salt, int(iterations), dklen=KEY_BYTES)


def _validate_kdf(raw: Any) -> Dict[str, Any]:
    """Validate KDF parameters from an envelope and return normalized metadata.

    Bounds prevent a hostile archive from forcing excessive memory or CPU use.
    Unknown fields are rejected so the associated data is unambiguous.
    """
    if not isinstance(raw, dict):
        raise TransferError("Malformed transfer archive: key derivation parameters are missing")
    name = raw.get("name")
    if not isinstance(name, str) or not name.strip():
        raise TransferError("Malformed transfer archive: key derivation name is missing")
    name = name.strip().lower()
    if name == KDF_SCRYPT:
        allowed = {"name", "salt", "n", "r", "p", "length"}
        extra = set(raw) - allowed
        if extra:
            raise TransferError("Malformed transfer archive: unexpected key derivation field(s): " + ", ".join(sorted(extra)))
        salt = _hex_field(raw.get("salt"), "salt", min_bytes=MIN_SALT_BYTES, max_bytes=MAX_SALT_BYTES)
        n = _require_int(raw.get("n"), "n", SCRYPT_MIN_N, SCRYPT_MAX_N)
        if n & (n - 1):
            raise TransferError("Malformed encryption parameters in transfer archive: n must be a power of two")
        r = _require_int(raw.get("r"), "r", 1, 16)
        p = _require_int(raw.get("p"), "p", 1, 4)
        length = _require_int(raw.get("length"), "length", KEY_BYTES, KEY_BYTES)
        if 128 * n * r > SCRYPT_MAX_MEM_BYTES:
            raise TransferError("Malformed encryption parameters in transfer archive: scrypt memory cost is too large")
        return {"name": KDF_SCRYPT, "salt": salt.hex(), "n": n, "r": r, "p": p, "length": length}
    if name == KDF_PBKDF2:
        allowed = {"name", "salt", "iterations", "length"}
        extra = set(raw) - allowed
        if extra:
            raise TransferError("Malformed transfer archive: unexpected key derivation field(s): " + ", ".join(sorted(extra)))
        salt = _hex_field(raw.get("salt"), "salt", min_bytes=MIN_SALT_BYTES, max_bytes=MAX_SALT_BYTES)
        iterations = _require_int(raw.get("iterations"), "iterations", PBKDF2_MIN_ITERATIONS, PBKDF2_MAX_ITERATIONS)
        length = _require_int(raw.get("length"), "length", KEY_BYTES, KEY_BYTES)
        return {"name": KDF_PBKDF2, "salt": salt.hex(), "iterations": iterations, "length": length}
    raise TransferError("Unsupported key derivation function in transfer archive: " + name)


def _derive_key(passphrase: str, kdf_meta: Dict[str, Any]) -> bytes:
    salt = bytes.fromhex(kdf_meta["salt"])
    if kdf_meta["name"] == KDF_SCRYPT:
        try:
            return _derive_key_scrypt(passphrase, salt, n=kdf_meta["n"], r=kdf_meta["r"], p=kdf_meta["p"])
        except (ValueError, MemoryError) as exc:
            raise TransferError(f"Key derivation failed: {exc}") from exc
    return _derive_key_pbkdf2(passphrase, salt, iterations=kdf_meta["iterations"])


def _aad_v2(kdf_meta: Dict[str, Any]) -> bytes:
    """Associated data binding the v2 envelope header fields to the ciphertext."""
    return _canonical(
        {
            "format": TRANSFER_FORMAT,
            "version": TRANSFER_VERSION,
            "encrypted": True,
            "algorithm": ENCRYPTION_ALGORITHM,
            "kdf": kdf_meta,
        }
    )


def _reject_extra_keys(envelope: Dict[str, Any], allowed: set, label: str) -> None:
    extra = set(envelope) - allowed
    if extra:
        raise TransferError(
            f"Transfer archive contains unexpected field(s) in {label}: " + ", ".join(sorted(extra))
        )


# ----------------------------------------------------------------------
# Legacy version 1 (READ-ONLY) construction.
# PBKDF2-HMAC-SHA256 + HMAC-SHA256 counter-mode XOR stream + HMAC-SHA256
# tag (encrypt-then-MAC). This path is kept only so old Phase 15 bundles
# can be imported. seal_working_set never creates version 1 archives.
# ----------------------------------------------------------------------

def _legacy_derive_keys(passphrase: str, salt: bytes, iterations: int) -> Tuple[bytes, bytes]:
    key = hashlib.pbkdf2_hmac("sha256", passphrase.encode("utf-8"), salt, int(iterations), dklen=64)
    return key[:32], key[32:]


def _legacy_xor_stream(enc_key: bytes, nonce: bytes, data: bytes) -> bytes:
    out = bytearray(len(data))
    counter = 0
    pos = 0
    while pos < len(data):
        block = hmac.new(enc_key, nonce + counter.to_bytes(8, "big"), hashlib.sha256).digest()
        take = min(len(block), len(data) - pos)
        chunk = data[pos : pos + take]
        for i in range(take):
            out[pos + i] = chunk[i] ^ block[i]
        pos += take
        counter += 1
    return bytes(out)


def _legacy_mac_input(header: Dict[str, Any], nonce: bytes, ciphertext: bytes) -> bytes:
    meta = {
        "format": TRANSFER_FORMAT,
        "version": LEGACY_TRANSFER_VERSION,
        "created_at": header.get("created_at"),
        "project_id": header.get("project_id"),
    }
    return _canonical(meta) + b"\n" + nonce + ciphertext


def _open_envelope_v1(envelope: Dict[str, Any], *, passphrase: Optional[str]) -> Dict[str, Any]:
    """Open a legacy version 1 archive (read-only compatibility path)."""
    encrypted = envelope.get("encrypted")
    if not isinstance(encrypted, bool):
        raise TransferError("Malformed legacy transfer archive: encrypted flag must be true or false")
    if encrypted:
        _reject_extra_keys(envelope, _ENVELOPE_V1_ENCRYPTED_KEYS, "legacy encrypted envelope")
        if not passphrase:
            raise TransferError("This transfer archive is encrypted. A passphrase is required.")
        try:
            kdf = envelope.get("kdf") or {}
            if not isinstance(kdf, dict) or str(kdf.get("name") or "").lower() != KDF_PBKDF2:
                raise TransferError("Malformed legacy transfer archive: unsupported key derivation")
            salt = bytes.fromhex(kdf.get("salt") or "")
            nonce = bytes.fromhex(envelope.get("nonce") or "")
            ciphertext = base64.b64decode(envelope.get("ciphertext") or "", validate=True)
            iterations = int(kdf.get("iterations") or 0)
        except TransferError:
            raise
        except Exception as exc:
            raise TransferError(f"Malformed legacy encrypted transfer archive: {exc}") from exc
        if (
            len(salt) < 8
            or len(nonce) != LEGACY_NONCE_BYTES
            or iterations < LEGACY_MIN_ITERATIONS
            or iterations > LEGACY_MAX_ITERATIONS
        ):
            raise TransferError("Malformed encryption parameters in legacy transfer archive")
        enc_key, mac_key = _legacy_derive_keys(passphrase, salt, iterations)
        expected = hmac.new(mac_key, _legacy_mac_input(envelope, nonce, ciphertext), hashlib.sha256).hexdigest()
        actual = str(envelope.get("mac") or "")
        if not hmac.compare_digest(expected, actual):
            raise TransferError("Transfer archive authentication failed: wrong passphrase or corrupted file.")
        try:
            payload_bytes = _legacy_xor_stream(enc_key, nonce, ciphertext)
            payload = json.loads(payload_bytes.decode("utf-8"))
        except Exception as exc:
            raise TransferError(f"Legacy transfer payload could not be decoded: {exc}") from exc
        integrity = envelope.get("integrity") or {}
        if not isinstance(integrity, dict):
            raise TransferError("Malformed legacy transfer archive: invalid integrity block")
        if integrity.get("ciphertext_sha256") and integrity["ciphertext_sha256"] != _sha256_bytes(ciphertext):
            raise TransferError("Transfer ciphertext checksum mismatch")
        if integrity.get("plaintext_sha256") and integrity["plaintext_sha256"] != _sha256_bytes(payload_bytes):
            raise TransferError("Transfer payload checksum mismatch")
    else:
        _reject_extra_keys(envelope, _ENVELOPE_V1_PLAIN_KEYS, "legacy envelope")
        payload = envelope.get("payload")
        if not isinstance(payload, dict):
            raise TransferError("Transfer archive has no payload")
        payload_bytes = _canonical(payload)
        integrity = envelope.get("integrity") or {}
        if not isinstance(integrity, dict):
            raise TransferError("Malformed legacy transfer archive: invalid integrity block")
        expected_sha = integrity.get("payload_sha256")
        if not expected_sha:
            raise TransferError("Transfer archive has no payload checksum")
        if _sha256_bytes(payload_bytes) != expected_sha:
            raise TransferError("Transfer payload checksum mismatch: the file is corrupted or incomplete.")
    if not isinstance(payload, dict):
        raise TransferError("Transfer archive payload is not a JSON object")
    if payload.get("format") != TRANSFER_FORMAT or payload.get("version") != LEGACY_TRANSFER_VERSION:
        raise TransferError("Transfer payload format or version mismatch")
    return payload


def _open_envelope_v2(envelope: Dict[str, Any], *, passphrase: Optional[str]) -> Dict[str, Any]:
    encrypted = envelope.get("encrypted")
    if not isinstance(encrypted, bool):
        raise TransferError("Malformed transfer archive: encrypted flag must be true or false")
    if encrypted:
        _reject_extra_keys(envelope, _ENVELOPE_V2_ENCRYPTED_KEYS, "encrypted envelope")
        if not passphrase:
            raise TransferError("This transfer archive is encrypted. A passphrase is required.")
        if envelope.get("algorithm") != ENCRYPTION_ALGORITHM:
            raise TransferError(f"Unsupported transfer encryption algorithm: {envelope.get('algorithm')!r}")
        kdf_meta = _validate_kdf(envelope.get("kdf"))
        nonce = _hex_field(envelope.get("nonce"), "nonce", min_bytes=NONCE_BYTES, max_bytes=NONCE_BYTES)
        raw_ciphertext = envelope.get("ciphertext")
        if not isinstance(raw_ciphertext, str) or not raw_ciphertext:
            raise TransferError("Malformed encrypted transfer archive: ciphertext is missing")
        try:
            ciphertext = base64.b64decode(raw_ciphertext, validate=True)
        except Exception as exc:
            raise TransferError("Malformed encrypted transfer archive: ciphertext is not valid base64") from exc
        if len(ciphertext) < 16:
            raise TransferError("Malformed encrypted transfer archive: ciphertext is too short")
        integrity = envelope.get("integrity")
        if not isinstance(integrity, dict) or not isinstance(integrity.get("ciphertext_sha256"), str):
            raise TransferError("Malformed encrypted transfer archive: integrity block is missing or incomplete")
        if not hmac.compare_digest(str(integrity["ciphertext_sha256"]), _sha256_bytes(ciphertext)):
            raise TransferError("Transfer ciphertext checksum mismatch")
        key = _derive_key(passphrase, kdf_meta)
        try:
            payload_bytes = AESGCM(key).decrypt(nonce, ciphertext, _aad_v2(kdf_meta))
        except InvalidTag as exc:
            raise TransferError("Transfer archive authentication failed: wrong passphrase or corrupted file.") from exc
        except Exception as exc:
            raise TransferError(f"Transfer archive could not be decrypted: {exc}") from exc
        if integrity.get("payload_sha256") and not hmac.compare_digest(
            str(integrity["payload_sha256"]), _sha256_bytes(payload_bytes)
        ):
            raise TransferError("Transfer payload checksum mismatch")
        try:
            payload = json.loads(payload_bytes.decode("utf-8"))
        except (ValueError, UnicodeDecodeError) as exc:
            raise TransferError(f"Transfer payload could not be decoded: {exc}") from exc
    else:
        _reject_extra_keys(envelope, _ENVELOPE_V2_PLAIN_KEYS, "envelope")
        payload = envelope.get("payload")
        if not isinstance(payload, dict):
            raise TransferError("Transfer archive has no payload")
        payload_bytes = _canonical(payload)
        integrity = envelope.get("integrity")
        if not isinstance(integrity, dict):
            raise TransferError("Malformed transfer archive: invalid integrity block")
        expected_sha = integrity.get("payload_sha256")
        if not expected_sha:
            raise TransferError("Transfer archive has no payload checksum")
        if not hmac.compare_digest(str(expected_sha), _sha256_bytes(payload_bytes)):
            raise TransferError("Transfer payload checksum mismatch: the file is corrupted or incomplete.")
    if not isinstance(payload, dict):
        raise TransferError("Transfer archive payload is not a JSON object")
    if payload.get("format") != TRANSFER_FORMAT or payload.get("version") != TRANSFER_VERSION:
        raise TransferError("Transfer payload format or version mismatch")
    return payload


def seal_working_set(
    store: FracktalStore,
    project_id: str,
    *,
    passphrase: Optional[str] = None,
    machine: Optional[str] = None,
    kdf: str = KDF_SCRYPT,
    iterations: int = KDF_ITERATIONS,
) -> Dict[str, Any]:
    """Create an authenticated (and optionally encrypted) version 2 transfer envelope.

    With a passphrase, the payload is encrypted with AES-256-GCM. The key is
    derived with scrypt by default (``kdf='scrypt'``) or PBKDF2-HMAC-SHA256
    (``kdf='pbkdf2-hmac-sha256'``). A fresh random 96-bit nonce is generated
    for every archive. The envelope header is bound as associated data.
    """
    payload = create_working_set(store, project_id)
    if machine:
        payload["source"]["machine"] = str(machine)
    payload_bytes = _canonical(payload)
    payload_sha = _sha256_bytes(payload_bytes)
    if not passphrase:
        return {
            "format": TRANSFER_FORMAT,
            "version": TRANSFER_VERSION,
            "created_at": payload["created_at"],
            "project_id": project_id,
            "source": payload["source"],
            "encrypted": False,
            "integrity": {"payload_sha256": payload_sha},
            "payload": payload,
        }
    kdf_name = (kdf or KDF_SCRYPT).strip().lower()
    salt = secrets.token_bytes(PBKDF2_SALT_BYTES)
    if kdf_name == KDF_SCRYPT:
        kdf_meta: Dict[str, Any] = {
            "name": KDF_SCRYPT,
            "salt": salt.hex(),
            "n": SCRYPT_N,
            "r": SCRYPT_R,
            "p": SCRYPT_P,
            "length": KEY_BYTES,
        }
    elif kdf_name == KDF_PBKDF2:
        strong_iterations = max(PBKDF2_MIN_ITERATIONS, min(PBKDF2_MAX_ITERATIONS, int(iterations)))
        kdf_meta = {
            "name": KDF_PBKDF2,
            "salt": salt.hex(),
            "iterations": strong_iterations,
            "length": KEY_BYTES,
        }
    else:
        raise TransferError(f"Unsupported key derivation function: {kdf!r}")
    key = _derive_key(passphrase, kdf_meta)
    nonce = secrets.token_bytes(NONCE_BYTES)
    ciphertext = AESGCM(key).encrypt(nonce, payload_bytes, _aad_v2(kdf_meta))
    return {
        "format": TRANSFER_FORMAT,
        "version": TRANSFER_VERSION,
        "encrypted": True,
        "algorithm": ENCRYPTION_ALGORITHM,
        "kdf": kdf_meta,
        "nonce": nonce.hex(),
        "ciphertext": base64.b64encode(ciphertext).decode("ascii"),
        "integrity": {
            "ciphertext_sha256": _sha256_bytes(ciphertext),
            "payload_sha256": payload_sha,
        },
    }


def open_envelope(envelope: Dict[str, Any], *, passphrase: Optional[str] = None) -> Dict[str, Any]:
    """Validate and open a transfer envelope. Raises TransferError on any problem.

    Version 2 is authenticated with AES-256-GCM. Version 1 (legacy) is still
    accepted for reading. The payload manifest is verified before returning.
    """
    if not isinstance(envelope, dict):
        raise TransferError("Transfer archive is not a JSON object")
    if envelope.get("format") != TRANSFER_FORMAT:
        raise TransferError("Not a Fracktal transfer archive (format mismatch)")
    version = envelope.get("version")
    if isinstance(version, bool) or version not in SUPPORTED_TRANSFER_VERSIONS:
        raise TransferError(f"Unsupported transfer archive version: {version}")
    if version == LEGACY_TRANSFER_VERSION:
        payload = _open_envelope_v1(envelope, passphrase=passphrase)
    else:
        payload = _open_envelope_v2(envelope, passphrase=passphrase)
    _verify_manifest(payload)
    return payload


def _verify_manifest(payload: Dict[str, Any]) -> None:
    records = payload.get("records")
    decisions = payload.get("decisions")
    checkpoints = payload.get("checkpoints")
    if not isinstance(records, list) or not isinstance(decisions, list) or not isinstance(checkpoints, list):
        raise TransferError("Transfer payload is missing records, decisions or checkpoints")
    manifest = payload.get("manifest") or {}
    checks = [
        ("records", len(records), manifest.get("records")),
        ("decisions", len(decisions), manifest.get("decisions")),
        ("checkpoints", len(checkpoints), manifest.get("checkpoints")),
    ]
    for name, actual_count, expected_count in checks:
        if expected_count is not None and int(expected_count) != actual_count:
            raise TransferError(f"Transfer manifest count mismatch for {name}")
    for name, items, key in (
        ("records", records, "records_sha256"),
        ("decisions", decisions, "decisions_sha256"),
        ("checkpoints", checkpoints, "checkpoints_sha256"),
    ):
        expected = manifest.get(key)
        if expected and _sha256_bytes(_canonical(items)) != expected:
            raise TransferError(f"Transfer manifest checksum mismatch for {name}")
    for index, record in enumerate(records):
        if not isinstance(record, dict) or not isinstance(record.get("content"), str):
            raise TransferError(f"Transfer record {index} is malformed")
        digest = record.get("sha256")
        if digest and digest != sha256_text(record["content"]):
            raise TransferError(f"Transfer record {index} content SHA-256 mismatch")
    convergence = payload.get("convergence")
    manifest_conv = manifest.get("convergence")
    if convergence is not None:
        if not isinstance(convergence, dict):
            raise TransferError("Transfer convergence section is malformed")
        if not isinstance(manifest_conv, dict):
            raise TransferError("Transfer manifest is missing convergence metadata")
        if convergence.get("version") != CONVERGENCE_TRANSFER_VERSION:
            raise TransferError("Unsupported transfer convergence version")
        for key in ("capabilities", "evidence", "snapshot_history", "failed_approaches", "interventions"):
            items = convergence.get(key)
            if not isinstance(items, list):
                raise TransferError(f"Transfer convergence section is missing {key}")
            expected = manifest_conv.get(key)
            if expected is not None and int(expected) != len(items):
                raise TransferError(f"Transfer manifest count mismatch for convergence {key}")
        for key in ("mission", "snapshot"):
            value = convergence.get(key)
            if value is not None and not isinstance(value, dict):
                raise TransferError(f"Transfer convergence {key} is malformed")
            expected = manifest_conv.get(key)
            if expected is not None and int(expected) != (1 if value is not None else 0):
                raise TransferError(f"Transfer manifest count mismatch for convergence {key}")
        expected_sha = manifest_conv.get("sha256")
        if not expected_sha or _sha256_bytes(_canonical(convergence)) != expected_sha:
            raise TransferError("Transfer manifest checksum mismatch for convergence")
    elif manifest_conv is not None:
        raise TransferError("Transfer manifest lists convergence data that is missing from the payload")


def inspect_transfer(source: Dict[str, Any] | str | os.PathLike, *, passphrase: Optional[str] = None) -> Dict[str, Any]:
    envelope = _load_envelope(source)
    payload = open_envelope(envelope, passphrase=passphrase)
    records = payload.get("records") or []
    decisions = payload.get("decisions") or []
    checkpoints = payload.get("checkpoints") or []
    convergence = payload.get("convergence") if isinstance(payload.get("convergence"), dict) else {}
    encrypted = bool(envelope.get("encrypted"))
    version = payload.get("version")
    kdf_block = envelope.get("kdf")
    integrity_block = envelope.get("integrity") or {}
    return {
        "valid": True,
        "format": TRANSFER_FORMAT,
        "version": version,
        "encrypted": encrypted,
        "encryption": (
            {
                "algorithm": envelope.get("algorithm"),
                "kdf": kdf_block.get("name") if isinstance(kdf_block, dict) else None,
                "legacy": version == LEGACY_TRANSFER_VERSION,
            }
            if encrypted
            else None
        ),
        "bundle_id": payload.get("bundle_id"),
        "created_at": payload.get("created_at"),
        "project_id": payload.get("project_id"),
        "source": payload.get("source") or {},
        "manifest": payload.get("manifest") or {},
        "counts": {
            "records": len(records),
            "decisions": len(decisions),
            "checkpoints": len(checkpoints),
            "capabilities": len(convergence.get("capabilities") or []),
            "evidence": len(convergence.get("evidence") or []),
            "snapshot_history": len(convergence.get("snapshot_history") or []),
            "failed_approaches": len(convergence.get("failed_approaches") or []),
            "interventions": len(convergence.get("interventions") or []),
            "mission": 1 if convergence.get("mission") else 0,
            "snapshot": 1 if convergence.get("snapshot") else 0,
        },
        "structured_intelligence_included": bool(convergence),
        "sample_records": [
            {
                "id": r.get("id"),
                "summary": r.get("summary"),
                "memory_type": r.get("memory_type"),
                "status": r.get("status"),
                "revision": r.get("revision"),
            }
            for r in records[:8]
        ],
        "integrity": {
            "verified": True,
            "payload_sha256": integrity_block.get("payload_sha256"),
            "mac_present": bool(envelope.get("mac")),
            "aead": bool(encrypted and envelope.get("algorithm") == ENCRYPTION_ALGORITHM),
        },
    }


def _load_envelope(source: Dict[str, Any] | str | os.PathLike) -> Dict[str, Any]:
    if isinstance(source, dict):
        return source
    path = Path(source).expanduser()
    try:
        raw = path.read_bytes()
    except OSError as exc:
        raise TransferError(f"Cannot read transfer archive: {exc}") from exc
    if not raw:
        raise TransferError("Transfer archive is empty")
    try:
        data = json.loads(raw.decode("utf-8"))
    except (ValueError, UnicodeDecodeError) as exc:
        raise TransferError(f"Transfer archive is not valid JSON (interrupted or corrupted file): {exc}") from exc
    if not isinstance(data, dict):
        raise TransferError("Transfer archive must be a JSON object")
    return data


def _local_event_revision(row: Any) -> str:
    return _record_revision(
        {
            "sha256": row["content_sha256"],
            "summary": row["summary"] or "",
            "tags": _json_value(row["tags"], []),
            "memory_type": row["memory_type"] or "note",
            "importance": row["importance"],
            "status": row["status"] or "active",
            "scope": row["scope"] or "shared",
        }
    )


def _json_value(value: Any, default: Any) -> Any:
    if value is None:
        return default
    if isinstance(value, (list, dict)):
        return value
    try:
        return json.loads(value)
    except Exception:
        return default


def _set_transfer_meta(store: FracktalStore, event_id: str, meta: Dict[str, Any]) -> None:
    with store._read() as conn:
        row = conn.execute("SELECT extra FROM events WHERE id = ?", (event_id,)).fetchone()
    if row is None:
        return
    extra = _json_value(row["extra"], {})
    if not isinstance(extra, dict):
        extra = {}
    extra["transfer"] = meta
    with store._write() as conn:
        conn.execute("UPDATE events SET extra = ? WHERE id = ?", (json.dumps(extra, default=str), event_id))


def import_working_set(
    store: FracktalStore,
    payload: Dict[str, Any],
    *,
    project_id: Optional[str] = None,
    on_conflict: str = "skip",
    source_machine: Optional[str] = None,
) -> Dict[str, Any]:
    """Import a validated transfer payload with conflict detection."""
    if on_conflict not in CONFLICT_POLICIES:
        raise TransferError(f"on_conflict must be one of {CONFLICT_POLICIES}")
    if not isinstance(payload, dict) or payload.get("format") != TRANSFER_FORMAT:
        raise TransferError("Not a Fracktal transfer payload")
    _verify_manifest(payload)
    target_project = project_id or payload.get("project_id")
    if not isinstance(target_project, str) or not target_project:
        raise TransferError("Transfer payload has no project_id and no override was given")
    source = payload.get("source") or {}
    machine = source_machine or source.get("machine") or "unknown"
    incoming_records = [r for r in payload.get("records") or [] if isinstance(r, dict)]
    incoming_decisions = [d for d in payload.get("decisions") or [] if isinstance(d, dict)]
    incoming_checkpoints = [c for c in payload.get("checkpoints") or [] if isinstance(c, dict)]

    # ---- Load local state for pre-scan --------------------------------
    incoming_ids = [r["id"] for r in incoming_records if isinstance(r.get("id"), str) and r.get("id")]
    with store._read() as conn:
        if incoming_ids:
            placeholders = ",".join("?" for _ in incoming_ids)
            local_rows = conn.execute(
                f"SELECT id, project_id, content_sha256, summary, tags, memory_type, importance, status, scope, extra "
                f"FROM events WHERE project_id = ? OR id IN ({placeholders})",
                (target_project, *incoming_ids),
            ).fetchall()
        else:
            local_rows = conn.execute(
                "SELECT id, project_id, content_sha256, summary, tags, memory_type, importance, status, scope, extra "
                "FROM events WHERE project_id = ?",
                (target_project,),
            ).fetchall()
        decision_rows = {
            row["id"]: row for row in conn.execute("SELECT * FROM decisions").fetchall()
        }
        checkpoint_rows = {
            row["id"]: row for row in conn.execute("SELECT * FROM checkpoints").fetchall()
        }
    local_by_id = {row["id"]: row for row in local_rows}
    local_by_content = {
        (row["project_id"] or "", row["content_sha256"]): row["id"] for row in local_rows
    }

    plans: List[Dict[str, Any]] = []
    conflicts: List[Dict[str, Any]] = []
    rejected: List[Dict[str, str]] = []
    for index, record in enumerate(incoming_records[:50_000]):
        content = record.get("content")
        if not isinstance(content, str):
            rejected.append({"index": str(index), "error": "missing content"})
            continue
        digest = sha256_text(content)
        if record.get("sha256") and record["sha256"] != digest:
            rejected.append({"index": str(index), "error": "sha256 mismatch"})
            continue
        rid = record.get("id") if isinstance(record.get("id"), str) and record.get("id") else None
        revision = record.get("revision") or _record_revision({**record, "sha256": digest})
        base_revision = record.get("base_revision")
        existing = local_by_id.get(rid) if rid else None
        if existing is not None and existing["project_id"] != target_project:
            # Same id lives in another project; import as a new local id.
            existing = None
        if existing is None:
            plans.append({"action": "insert", "record": record, "digest": digest, "revision": revision})
            continue
        local_rev = _local_event_revision(existing)
        if local_rev == revision:
            plans.append({"action": "duplicate", "record": record, "existing": existing, "revision": revision})
        elif base_revision and base_revision == local_rev:
            plans.append({"action": "fast_forward", "record": record, "existing": existing, "digest": digest, "revision": revision})
        else:
            conflict = {
                "kind": "record",
                "id": rid,
                "summary": record.get("summary") or "",
                "local_revision": local_rev,
                "incoming_revision": revision,
                "incoming_base_revision": base_revision,
                "reason": (
                    "Local record changed and the incoming record is based on an older revision."
                    if base_revision else
                    "Record id exists with different content and no shared base revision."
                ),
            }
            conflicts.append(conflict)
            plans.append({"action": "conflict", "record": record, "existing": existing, "digest": digest, "revision": revision})

    decision_plans: List[Dict[str, Any]] = []
    for decision in incoming_decisions:
        did = decision.get("id")
        if not isinstance(did, str) or not did:
            continue
        revision = decision.get("revision") or _decision_revision(decision)
        existing = decision_rows.get(did)
        incoming_project = target_project
        if existing is None:
            decision_plans.append({"action": "insert", "decision": decision, "revision": revision})
        elif existing["project_id"] != incoming_project:
            decision_plans.append({"action": "insert", "decision": decision, "revision": revision, "remap": True})
        else:
            local_rev = _decision_revision(store._decision_row(existing))
            if local_rev == revision:
                decision_plans.append({"action": "duplicate", "decision": decision, "revision": revision})
            else:
                conflicts.append(
                    {
                        "kind": "decision", "id": did, "summary": decision.get("title") or "",
                        "local_revision": local_rev, "incoming_revision": revision,
                        "reason": "Decision id exists with different title, rationale or status.",
                    }
                )
                decision_plans.append({"action": "conflict", "decision": decision, "revision": revision})

    checkpoint_plans: List[Dict[str, Any]] = []
    for checkpoint in incoming_checkpoints:
        cid = checkpoint.get("id")
        if not isinstance(cid, str) or not cid:
            continue
        revision = checkpoint.get("revision") or _checkpoint_revision(checkpoint)
        existing = checkpoint_rows.get(cid)
        if existing is None:
            checkpoint_plans.append({"action": "insert", "checkpoint": checkpoint, "revision": revision})
        elif existing["project_id"] != target_project:
            checkpoint_plans.append({"action": "insert", "checkpoint": checkpoint, "revision": revision, "remap": True})
        else:
            local_rev = _checkpoint_revision(
                {
                    "summary": existing["summary"],
                    "plan": existing["plan"],
                    "state": _json_value(existing["state"], {}),
                    "content_event_id": existing["content_event_id"],
                    "parent_id": existing["parent_id"],
                }
            )
            if local_rev == revision:
                checkpoint_plans.append({"action": "duplicate", "checkpoint": checkpoint, "revision": revision})
            else:
                conflicts.append(
                    {
                        "kind": "checkpoint", "id": cid, "summary": checkpoint.get("summary") or "",
                        "local_revision": local_rev, "incoming_revision": revision,
                        "reason": "Checkpoint id exists with different content.",
                    }
                )
                checkpoint_plans.append({"action": "conflict", "checkpoint": checkpoint, "revision": revision})

    convergence_payload = payload.get("convergence")
    convergence_included = isinstance(convergence_payload, dict)
    conv_plans: Dict[str, List[Dict[str, Any]]] = {}
    conv_mission_plan: Optional[Dict[str, Any]] = None
    conv_snapshot_plan: Optional[Dict[str, Any]] = None
    if convergence_included:
        if convergence_payload.get("version") != CONVERGENCE_TRANSFER_VERSION:
            raise TransferError("Unsupported transfer convergence version")
        with store._read() as conn:
            existing_tables = {
                table: {
                    r["id"]: _normalize_conv_row(table, dict(r))
                    for r in conn.execute(f"SELECT * FROM {table}").fetchall()
                }
                for table in ("capabilities", "evidence", "snapshot_history", "failed_approaches", "loop_interventions", "blockers", "blocker_events")
            }
            mission_row = conn.execute(
                "SELECT * FROM project_missions WHERE project_id = ?", (target_project,)
            ).fetchone()
            snapshot_row = conn.execute(
                "SELECT * FROM project_snapshots WHERE project_id = ?", (target_project,)
            ).fetchone()
        existing_mission = _normalize_conv_row("project_missions", dict(mission_row)) if mission_row else None
        existing_snapshot = _normalize_conv_row("project_snapshots", dict(snapshot_row)) if snapshot_row else None
        existing_cap_names = {
            (row["project_id"], row["name"]): rid for rid, row in existing_tables["capabilities"].items()
        }

        def _plan_table(table: str, items: Any) -> List[Dict[str, Any]]:
            plans: List[Dict[str, Any]] = []
            for raw in items if isinstance(items, list) else []:
                if not isinstance(raw, dict) or not isinstance(raw.get("id"), str) or not raw.get("id"):
                    rejected.append({"index": f"convergence:{table}", "error": "malformed row"})
                    continue
                norm = _normalize_conv_row(table, raw)
                rid = norm["id"]
                incoming_rev = raw.get("revision") if isinstance(raw.get("revision"), str) and raw.get("revision") else _conv_revision(norm)
                existing = existing_tables[table].get(rid)
                if existing is None and table == "capabilities":
                    name_id = existing_cap_names.get((target_project, norm.get("name")))
                    if name_id:
                        existing = existing_tables[table].get(name_id)
                if existing is None:
                    plans.append({"action": "insert", "row": norm, "revision": incoming_rev})
                elif existing["project_id"] != target_project:
                    # The same id belongs to another project: keep that project untouched and remap.
                    plans.append({"action": "remap", "row": norm, "revision": incoming_rev})
                else:
                    local_rev = _conv_revision(existing)
                    if local_rev == incoming_rev:
                        plans.append({"action": "duplicate", "row": norm, "existing": existing, "revision": incoming_rev})
                    else:
                        conflicts.append({
                            "kind": table, "id": rid,
                            "summary": str(norm.get("summary") or norm.get("name") or norm.get("approach") or norm.get("loop_key") or ""),
                            "local_revision": local_rev, "incoming_revision": incoming_rev,
                            "reason": f"{table} record exists in this project with different content.",
                        })
                        plans.append({"action": "conflict", "row": norm, "existing": existing, "revision": incoming_rev})
            return plans

        conv_plans = {
            table: _plan_table(table, convergence_payload.get(key) or [])
            for table, key in (
                ("capabilities", "capabilities"), ("evidence", "evidence"),
                ("snapshot_history", "snapshot_history"), ("failed_approaches", "failed_approaches"),
                ("loop_interventions", "interventions"), ("blockers", "blockers"),
                ("blocker_events", "blocker_events"),
            )
        }

        def _plan_singleton(table: str, raw: Any, existing_row: Optional[Dict[str, Any]]) -> Optional[Dict[str, Any]]:
            if raw is None:
                return None
            if not isinstance(raw, dict):
                raise TransferError(f"Transfer convergence section has a malformed {table} record")
            norm = _normalize_conv_row(table, raw)
            incoming_rev = raw.get("revision") if isinstance(raw.get("revision"), str) and raw.get("revision") else _conv_revision(norm)
            if existing_row is None:
                return {"action": "insert", "row": norm, "revision": incoming_rev}
            local_rev = _conv_revision(existing_row)
            if local_rev == incoming_rev:
                return {"action": "duplicate", "row": norm, "existing": existing_row, "revision": incoming_rev}
            conflicts.append({
                "kind": table, "id": str(norm.get("project_id") or target_project),
                "summary": str(norm.get("objective") or norm.get("source_revision") or table),
                "local_revision": local_rev, "incoming_revision": incoming_rev,
                "reason": f"{table} exists in this project with different content.",
            })
            return {"action": "conflict", "row": norm, "existing": existing_row, "revision": incoming_rev}

        conv_mission_plan = _plan_singleton("project_missions", convergence_payload.get("mission"), existing_mission)
        conv_snapshot_plan = _plan_singleton("project_snapshots", convergence_payload.get("snapshot"), existing_snapshot)

    if conflicts and on_conflict == "fail":
        raise TransferError(
            "Transfer import stopped: " + str(len(conflicts)) + " conflict(s) found. "
            "No changes were written. Resolve them or use on_conflict='skip' or 'keep-both'."
        )

    # ---- Apply ---------------------------------------------------------
    imported = fast_forwarded = duplicates = keep_both = rejected_count = len(rejected)
    id_map: Dict[str, str] = {}
    now = time.time()
    for plan in plans:
        action = plan["action"]
        record = plan["record"]
        if action == "duplicate":
            duplicates += 1
            if isinstance(record.get("id"), str) and record.get("id"):
                id_map[record["id"]] = plan["existing"]["id"]
            continue
        if action == "conflict" and on_conflict == "skip":
            if isinstance(record.get("id"), str) and record.get("id"):
                id_map[record["id"]] = plan["existing"]["id"]
            continue
        try:
            if action == "fast_forward":
                existing = plan["existing"]
                updated = store.update_memory(
                    existing["id"],
                    content=record["content"],
                    summary=record.get("summary"),
                    tags=list(record.get("tags") or []),
                    memory_type=record.get("memory_type") if record.get("memory_type") in MEMORY_TYPES else None,
                    importance=record.get("importance") if isinstance(record.get("importance"), (int, float)) else None,
                    agent_id="transfer",
                )
                target_status = record.get("status") if record.get("status") in MEMORY_STATUSES else "active"
                if target_status == "archived" and updated.get("status") != "archived":
                    store.archive_memory(existing["id"], archived=True, agent_id="transfer")
                elif target_status == "active" and updated.get("status") == "archived":
                    store.archive_memory(existing["id"], archived=False, agent_id="transfer")
                _set_transfer_meta(
                    store, existing["id"],
                    {
                        "revision": plan["revision"], "based_on": plan["revision"],
                        "source_machine": machine, "imported_at": now, "fast_forward": True,
                        "bundle_created_at": payload.get("created_at"),
                    },
                )
                with store._write() as conn:
                    if isinstance(record.get("updated_at"), (int, float)) and math.isfinite(record["updated_at"]):
                        conn.execute("UPDATE events SET updated_at = ? WHERE id = ?", (float(record["updated_at"]), existing["id"]))
                id_map[record["id"]] = existing["id"]
                fast_forwarded += 1
                continue
            # insert or keep-both
            requested_id = record.get("id") if isinstance(record.get("id"), str) and record.get("id") else None
            if action == "conflict" and on_conflict == "keep-both":
                requested_id = None
            if requested_id:
                with store._read() as conn:
                    exists = conn.execute("SELECT 1 FROM events WHERE id = ?", (requested_id,)).fetchone()
                if exists:
                    requested_id = None
            memory_type = record.get("memory_type") if record.get("memory_type") in MEMORY_TYPES else "note"
            visibility = record.get("scope") if record.get("scope") in {"shared", "private"} else "shared"
            agent_id = record.get("agent_id") if isinstance(record.get("agent_id"), str) else None
            if visibility == "private" and not agent_id:
                visibility = "shared"
            extra = record.get("extra") if isinstance(record.get("extra"), dict) else {}
            extra = {
                **extra,
                "imported": True,
                "transfer": {
                    "revision": plan["revision"],
                    "based_on": record.get("base_revision"),
                    "source_machine": machine,
                    "imported_at": now,
                    "bundle_created_at": payload.get("created_at"),
                    "conflict_copy_of": record.get("id") if action == "conflict" else None,
                },
            }
            importance = record.get("importance") if isinstance(record.get("importance"), (int, float)) else None
            new_id = store.store_memory(
                content=record["content"],
                tags=[str(t) for t in (record.get("tags") or [])][:100],
                session_id=record.get("session_id") if isinstance(record.get("session_id"), str) else None,
                kind=record.get("kind") if isinstance(record.get("kind"), str) else "text",
                project_id=target_project,
                event_type=record.get("event_type") if isinstance(record.get("event_type"), str) else "note",
                source=record.get("source") if isinstance(record.get("source"), str) else "transfer",
                path=record.get("path") if isinstance(record.get("path"), str) else None,
                summary=record.get("summary") if isinstance(record.get("summary"), str) else None,
                extra_metadata=extra,
                agent_id=agent_id,
                visibility=visibility,
                memory_id=requested_id,
                memory_type=memory_type,
                importance=importance,
            )
            created_at = record.get("created_at")
            updated_at = record.get("updated_at")
            status = record.get("status") if record.get("status") in MEMORY_STATUSES else "active"
            if isinstance(created_at, (int, float)) and math.isfinite(created_at):
                with store._write() as conn:
                    conn.execute(
                        "UPDATE events SET created_at = ?, updated_at = ?, status = ? WHERE id = ?",
                        (
                            float(created_at),
                            float(updated_at) if isinstance(updated_at, (int, float)) and math.isfinite(updated_at) else float(created_at),
                            status, new_id,
                        ),
                    )
            elif status != "active":
                store.archive_memory(new_id, archived=True, agent_id="transfer")
            if isinstance(record.get("id"), str) and record.get("id"):
                id_map[record["id"]] = new_id
            if action == "conflict":
                keep_both += 1
            imported += 1
        except Exception as exc:
            rejected.append({"index": str(record.get("id") or "?"), "error": str(exc)})
            rejected_count += 1

    decision_id_map: Dict[str, str] = {}
    decisions_imported = 0
    decisions_duplicates = 0
    decisions_keep_both = 0
    for plan in decision_plans:
        action = plan["action"]
        decision = plan["decision"]
        did = decision["id"]
        if action == "duplicate":
            decision_id_map[did] = did
            decisions_duplicates += 1
            continue
        if action == "conflict" and on_conflict == "skip":
            decision_id_map[did] = did
            continue
        try:
            new_did = did
            if action == "conflict" and on_conflict == "keep-both":
                new_did = f"{did}-incoming-{uuid.uuid4().hex[:6]}"
                decisions_keep_both += 1
            elif plan.get("remap") or any(
                row["id"] == did for row in decision_rows.values()
            ):
                new_did = f"{did}-imported-{uuid.uuid4().hex[:6]}"
            event_id = decision.get("event_id")
            event_id = id_map.get(event_id, event_id) if event_id else None
            if event_id:
                with store._read() as conn:
                    if not conn.execute("SELECT 1 FROM events WHERE id = ?", (event_id,)).fetchone():
                        event_id = None
            status = decision.get("status") if decision.get("status") in {"open", "accepted", "rejected", "superseded"} else "open"
            supersedes = decision.get("supersedes")
            supersedes = decision_id_map.get(supersedes, supersedes) if supersedes else None
            superseded_by = decision.get("superseded_by")
            superseded_by = decision_id_map.get(superseded_by, superseded_by) if superseded_by else None
            with store._write() as conn:
                conn.execute(
                    "INSERT OR IGNORE INTO decisions (id, project_id, session_id, agent_id, title, rationale, status, "
                    "supersedes, superseded_by, tags, event_id, created_at, updated_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                    (
                        new_did, target_project,
                        decision.get("session_id") if isinstance(decision.get("session_id"), str) else None,
                        decision.get("agent_id") if isinstance(decision.get("agent_id"), str) else None,
                        str(decision.get("title") or "Imported decision"),
                        str(decision.get("rationale") or ""), status, supersedes, superseded_by,
                        json.dumps(decision.get("tags") or []), event_id,
                        float(decision.get("created_at") or now),
                        float(decision.get("updated_at") or now),
                    ),
                )
            decision_id_map[did] = new_did
            decisions_imported += 1
        except Exception as exc:
            rejected.append({"index": f"decision:{did}", "error": str(exc)})
            rejected_count += 1

    checkpoint_id_map: Dict[str, str] = {}
    checkpoints_imported = 0
    checkpoints_duplicates = 0
    checkpoints_keep_both = 0
    for plan in checkpoint_plans:
        action = plan["action"]
        checkpoint = plan["checkpoint"]
        cid = checkpoint["id"]
        if action == "duplicate":
            checkpoint_id_map[cid] = cid
            checkpoints_duplicates += 1
            continue
        if action == "conflict" and on_conflict == "skip":
            checkpoint_id_map[cid] = cid
            continue
        try:
            new_cid = cid
            if action == "conflict" and on_conflict == "keep-both":
                new_cid = f"{cid}-incoming-{uuid.uuid4().hex[:6]}"
                checkpoints_keep_both += 1
            elif plan.get("remap") or cid in checkpoint_rows:
                new_cid = f"{cid}-imported-{uuid.uuid4().hex[:6]}"
            parent_id = checkpoint.get("parent_id")
            parent_id = checkpoint_id_map.get(parent_id, parent_id) if parent_id else None
            content_event_id = checkpoint.get("content_event_id")
            content_event_id = id_map.get(content_event_id, content_event_id) if content_event_id else None
            if content_event_id:
                with store._read() as conn:
                    if not conn.execute("SELECT 1 FROM events WHERE id = ?", (content_event_id,)).fetchone():
                        content_event_id = None
            with store._write() as conn:
                conn.execute(
                    "INSERT OR IGNORE INTO checkpoints (id, project_id, session_id, agent_id, summary, plan, state, "
                    "content_event_id, parent_id, created_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                    (
                        new_cid, target_project,
                        checkpoint.get("session_id") if isinstance(checkpoint.get("session_id"), str) else None,
                        checkpoint.get("agent_id") if isinstance(checkpoint.get("agent_id"), str) else None,
                        str(checkpoint.get("summary") or "Imported checkpoint"),
                        checkpoint.get("plan") if isinstance(checkpoint.get("plan"), str) else None,
                        json.dumps(checkpoint.get("state") or {}, default=str),
                        content_event_id, parent_id,
                        float(checkpoint.get("created_at") or now),
                    ),
                )
            checkpoint_id_map[cid] = new_cid
            checkpoints_imported += 1
        except Exception as exc:
            rejected.append({"index": f"checkpoint:{cid}", "error": str(exc)})
            rejected_count += 1

    conv_report: Dict[str, Any] = {
        "included": convergence_included,
        "version": convergence_payload.get("version") if convergence_included else None,
        "mission_imported": 0, "mission_duplicates_skipped": 0, "mission_conflict_kept_local": 0,
        "snapshot_imported": 0, "snapshot_duplicates_skipped": 0, "snapshot_conflict_kept_local": 0,
        "capabilities_imported": 0, "capabilities_duplicates_skipped": 0, "capabilities_keep_both": 0,
        "evidence_imported": 0, "evidence_duplicates_skipped": 0, "evidence_keep_both": 0,
        "snapshot_history_imported": 0, "snapshot_history_duplicates_skipped": 0, "snapshot_history_keep_both": 0,
        "failed_approaches_imported": 0, "failed_approaches_duplicates_skipped": 0, "failed_approaches_keep_both": 0,
        "interventions_imported": 0, "interventions_duplicates_skipped": 0, "interventions_keep_both": 0,
        "blockers_imported": 0, "blockers_duplicates_skipped": 0, "blockers_keep_both": 0,
        "blocker_events_imported": 0, "blocker_events_duplicates_skipped": 0, "blocker_events_keep_both": 0,
    }
    if convergence_included:
        transient_json_cols = {"files", "modules", "dependencies", "config", "environment", "conditions", "acceptance_policy", "metadata", "scope", "extra"}

        def _conv_db_value(table: str, col: str, value: Any) -> Any:
            if col in _CONV_JSON_COLUMNS[table]:
                if value is None:
                    value = {} if col in transient_json_cols else []
                return json.dumps(value, default=str)
            return value

        def _apply_conv_table(table: str, key: str, plans: List[Dict[str, Any]], id_map_local: Dict[str, str]) -> None:
            nonlocal rejected_count
            columns = _CONV_COLUMNS[table]
            placeholders = ",".join("?" for _ in columns)
            for plan in plans:
                action = plan["action"]
                row = dict(plan["row"])
                rid = row["id"]
                if action == "duplicate":
                    conv_report[f"{key}_duplicates_skipped"] += 1
                    id_map_local[rid] = plan["existing"]["id"]
                    continue
                if action == "conflict" and on_conflict == "skip":
                    id_map_local[rid] = rid
                    continue
                new_id = rid
                if action == "remap" or (action == "conflict" and on_conflict == "keep-both"):
                    new_id = str(uuid.uuid4())
                    if action == "conflict":
                        conv_report[f"{key}_keep_both"] += 1
                row["id"] = new_id
                row["project_id"] = target_project
                if table == "evidence":
                    cap_id = row.get("capability_id")
                    mapped_cap = cap_id_map_.get(cap_id, cap_id)
                    if mapped_cap not in target_cap_ids:
                        rejected.append({"index": f"evidence:{rid}", "error": "missing capability for evidence"})
                        rejected_count += 1
                        continue
                    row["capability_id"] = mapped_cap
                if table == "failed_approaches":
                    row["evidence"] = [
                        ev_map.get(item, item) if isinstance(item, str) else item
                        for item in (row.get("evidence") or [])
                    ]
                if table == "blocker_events":
                    row["blocker_id"] = blocker_id_map.get(row.get("blocker_id"), row.get("blocker_id"))
                    row["evidence_ids"] = [
                        ev_map.get(item, item) if isinstance(item, str) else item
                        for item in (row.get("evidence_ids") or [])
                    ]
                    if row.get("superseded_by"):
                        row["superseded_by"] = blocker_id_map.get(row["superseded_by"], row["superseded_by"])
                values = [_conv_db_value(table, col, row.get(col)) for col in columns]
                with store._write() as conn:
                    conn.execute(
                        f"INSERT OR IGNORE INTO {table} ({','.join(columns)}) VALUES ({placeholders})",
                        values,
                    )
                id_map_local[rid] = new_id
                conv_report[f"{key}_imported"] += 1

        cap_id_map_: Dict[str, str] = {}
        _apply_conv_table("capabilities", "capabilities", conv_plans.get("capabilities") or [], cap_id_map_)
        with store._read() as conn:
            target_cap_ids = {
                r["id"] for r in conn.execute(
                    "SELECT id FROM capabilities WHERE project_id = ?", (target_project,)
                ).fetchall()
            }
        ev_map: Dict[str, str] = {}
        _apply_conv_table("evidence", "evidence", conv_plans.get("evidence") or [], ev_map)
        sh_map: Dict[str, str] = {}
        _apply_conv_table("snapshot_history", "snapshot_history", conv_plans.get("snapshot_history") or [], sh_map)
        fa_map: Dict[str, str] = {}
        _apply_conv_table("failed_approaches", "failed_approaches", conv_plans.get("failed_approaches") or [], fa_map)
        iv_map: Dict[str, str] = {}
        _apply_conv_table("loop_interventions", "interventions", conv_plans.get("loop_interventions") or [], iv_map)
        blocker_id_map: Dict[str, str] = {}
        _apply_conv_table("blockers", "blockers", conv_plans.get("blockers") or [], blocker_id_map)
        be_map: Dict[str, str] = {}
        _apply_conv_table("blocker_events", "blocker_events", conv_plans.get("blocker_events") or [], be_map)

        for table, key, plan in (
            ("project_missions", "mission", conv_mission_plan),
            ("project_snapshots", "snapshot", conv_snapshot_plan),
        ):
            if plan is None:
                continue
            action = plan["action"]
            if action == "duplicate":
                conv_report[f"{key}_duplicates_skipped"] += 1
                continue
            if action == "conflict":
                # Single-row records: never overwrite the local record.
                conv_report[f"{key}_conflict_kept_local"] += 1
                continue
            row = dict(plan["row"])
            row["project_id"] = target_project
            columns = _CONV_COLUMNS[table]
            placeholders = ",".join("?" for _ in columns)
            values = [_conv_db_value(table, col, row.get(col)) for col in columns]
            with store._write() as conn:
                conn.execute(
                    f"INSERT OR IGNORE INTO {table} ({','.join(columns)}) VALUES ({placeholders})", values
                )
            conv_report[f"{key}_imported"] += 1

    report = {
        "project_id": target_project,
        "source_project_id": payload.get("project_id"),
        "source_machine": machine,
        "bundle_created_at": payload.get("created_at"),
        "on_conflict": on_conflict,
        "imported": imported,
        "fast_forwarded": fast_forwarded,
        "duplicates_skipped": duplicates,
        "conflicts": conflicts,
        "conflict_count": len(conflicts),
        "conflicts_resolved_keep_both": keep_both,
        "decisions_imported": decisions_imported,
        "decisions_duplicates_skipped": decisions_duplicates,
        "decisions_keep_both": decisions_keep_both,
        "checkpoints_imported": checkpoints_imported,
        "checkpoints_duplicates_skipped": checkpoints_duplicates,
        "checkpoints_keep_both": checkpoints_keep_both,
        "structured_intelligence_included": convergence_included,
        "convergence": conv_report,
        "rejected": rejected[:100],
        "rejected_count": rejected_count,
        "integrity_verified": True,
        "note": (
            "Conflicts are reported and never overwritten silently. Skipped conflicts keep the local record unchanged. "
            "keep-both stores the incoming record with a new local id."
        ),
    }
    try:
        store.audit(
            "transfer_import",
            project_id=target_project,
            detail={
                "source_machine": machine,
                "imported": imported,
                "fast_forwarded": fast_forwarded,
                "duplicates": duplicates,
                "conflicts": len(conflicts),
                "conflict_policy": on_conflict,
                "structured_intelligence_included": convergence_included,
            },
        )
    except Exception:
        pass
    return report


def export_to_file(
    store: FracktalStore,
    project_id: str,
    output: str | os.PathLike,
    *,
    passphrase: Optional[str] = None,
    machine: Optional[str] = None,
) -> Dict[str, Any]:
    envelope = seal_working_set(store, project_id, passphrase=passphrase, machine=machine)
    path = Path(output).expanduser()
    path.parent.mkdir(parents=True, exist_ok=True)
    # Atomic write: write to a temporary file and replace only on success.
    tmp = path.with_name(path.name + f".tmp-{secrets.token_hex(4)}")
    raw = json.dumps(envelope, indent=2, ensure_ascii=False, default=str).encode("utf-8")
    tmp.write_bytes(raw)
    tmp.replace(path)
    return {
        "output": str(path),
        "bytes": len(raw),
        "format": TRANSFER_FORMAT,
        "version": TRANSFER_VERSION,
        "encrypted": bool(passphrase),
        "encryption": (
            {
                "algorithm": envelope.get("algorithm"),
                "kdf": (envelope.get("kdf") or {}).get("name") if isinstance(envelope.get("kdf"), dict) else None,
            }
            if passphrase
            else None
        ),
        "project_id": project_id,
        "file_sha256": _sha256_bytes(raw),
        "integrity": envelope.get("integrity"),
        "manifest": envelope.get("payload", {}).get("manifest") if not passphrase else None,
    }


def import_from_file(
    store: FracktalStore,
    input_path: str | os.PathLike,
    *,
    passphrase: Optional[str] = None,
    project_id: Optional[str] = None,
    on_conflict: str = "skip",
) -> Dict[str, Any]:
    envelope = _load_envelope(input_path)
    payload = open_envelope(envelope, passphrase=passphrase)
    return import_working_set(store, payload, project_id=project_id, on_conflict=on_conflict)
