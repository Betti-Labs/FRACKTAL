"""User-controlled cross-machine project transfer (Phase 15).

Fracktal does not expose a memory server to the network and does not run
automatic database synchronization. Transfer is an explicit file the user
moves through a channel they control (USB drive, scp/SSH, shared folder).

Two integrity layers are available:

* Without a passphrase: a SHA-256 manifest lets the receiver detect corruption
  and incomplete files. Transport security depends on the user's channel.
* With a passphrase: the payload is encrypted and authenticated with
  PBKDF2-HMAC-SHA256 (key derivation), an HMAC-SHA256 counter-mode stream
  (encryption) and HMAC-SHA256 (encrypt-then-MAC). The receiver needs the
  passphrase. A wrong passphrase or a modified file is rejected.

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

from .codec import sha256_text
from .store import MEMORY_STATUSES, MEMORY_TYPES, StoreError, FracktalStore

TRANSFER_FORMAT = "fracktal-transfer"
TRANSFER_VERSION = 1
KDF_ITERATIONS = 200_000
PBKDF2_SALT_BYTES = 16
NONCE_BYTES = 16
CONFLICT_POLICIES = ("skip", "keep-both", "fail")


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
    payload = {
        "format": TRANSFER_FORMAT,
        "version": TRANSFER_VERSION,
        "kind": "working-set",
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
        "manifest": {
            "records": len(records),
            "decisions": len(decisions),
            "checkpoints": len(checkpoints),
            "records_sha256": _sha256_bytes(_canonical(records)),
            "decisions_sha256": _sha256_bytes(_canonical(decisions)),
            "checkpoints_sha256": _sha256_bytes(_canonical(checkpoints)),
        },
    }
    return payload


def _derive_keys(passphrase: str, salt: bytes, iterations: int) -> Tuple[bytes, bytes]:
    key = hashlib.pbkdf2_hmac("sha256", passphrase.encode("utf-8"), salt, int(iterations), dklen=64)
    return key[:32], key[32:]


def _xor_stream(enc_key: bytes, nonce: bytes, data: bytes) -> bytes:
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


def _mac_input(header: Dict[str, Any], nonce: bytes, ciphertext: bytes) -> bytes:
    meta = {
        "format": TRANSFER_FORMAT,
        "version": TRANSFER_VERSION,
        "created_at": header.get("created_at"),
        "project_id": header.get("project_id"),
    }
    return _canonical(meta) + b"\n" + nonce + ciphertext


def seal_working_set(
    store: FracktalStore,
    project_id: str,
    *,
    passphrase: Optional[str] = None,
    machine: Optional[str] = None,
    iterations: int = KDF_ITERATIONS,
) -> Dict[str, Any]:
    """Create a signed (and optionally encrypted) transfer envelope."""
    payload = create_working_set(store, project_id)
    if machine:
        payload["source"]["machine"] = str(machine)
    payload_bytes = _canonical(payload)
    payload_sha = _sha256_bytes(payload_bytes)
    envelope: Dict[str, Any] = {
        "format": TRANSFER_FORMAT,
        "version": TRANSFER_VERSION,
        "created_at": payload["created_at"],
        "project_id": project_id,
        "source": payload["source"],
        "encrypted": False,
        "integrity": {"payload_sha256": payload_sha},
    }
    if passphrase:
        salt = secrets.token_bytes(PBKDF2_SALT_BYTES)
        nonce = secrets.token_bytes(NONCE_BYTES)
        iterations = max(10_000, int(iterations))
        enc_key, mac_key = _derive_keys(passphrase, salt, iterations)
        ciphertext = _xor_stream(enc_key, nonce, payload_bytes)
        mac = hmac.new(mac_key, _mac_input(envelope, nonce, ciphertext), hashlib.sha256).hexdigest()
        envelope.update(
            {
                "encrypted": True,
                "kdf": {"name": "pbkdf2-hmac-sha256", "salt": salt.hex(), "iterations": iterations},
                "nonce": nonce.hex(),
                "ciphertext": base64.b64encode(ciphertext).decode("ascii"),
                "mac": mac,
                "integrity": {"ciphertext_sha256": _sha256_bytes(ciphertext), "plaintext_sha256": payload_sha},
            }
        )
    else:
        envelope["payload"] = payload
        envelope["integrity"] = {"payload_sha256": payload_sha}
    return envelope


def open_envelope(envelope: Dict[str, Any], *, passphrase: Optional[str] = None) -> Dict[str, Any]:
    """Validate and open a transfer envelope. Raises TransferError on any problem."""
    if not isinstance(envelope, dict):
        raise TransferError("Transfer archive is not a JSON object")
    if envelope.get("format") != TRANSFER_FORMAT:
        raise TransferError("Not a Fracktal transfer archive (format mismatch)")
    if envelope.get("version") != TRANSFER_VERSION:
        raise TransferError(f"Unsupported transfer archive version: {envelope.get('version')}")
    if envelope.get("encrypted"):
        if not passphrase:
            raise TransferError("This transfer archive is encrypted. A passphrase is required.")
        try:
            kdf = envelope.get("kdf") or {}
            salt = bytes.fromhex(kdf.get("salt") or "")
            nonce = bytes.fromhex(envelope.get("nonce") or "")
            ciphertext = base64.b64decode(envelope.get("ciphertext") or "", validate=True)
            iterations = int(kdf.get("iterations") or 0)
        except Exception as exc:
            raise TransferError(f"Malformed encrypted transfer archive: {exc}") from exc
        if len(salt) < 8 or len(nonce) != NONCE_BYTES or iterations < 10_000 or iterations > 5_000_000:
            raise TransferError("Malformed encryption parameters in transfer archive")
        enc_key, mac_key = _derive_keys(passphrase, salt, iterations)
        expected = hmac.new(mac_key, _mac_input(envelope, nonce, ciphertext), hashlib.sha256).hexdigest()
        actual = str(envelope.get("mac") or "")
        if not hmac.compare_digest(expected, actual):
            raise TransferError("Transfer archive authentication failed: wrong passphrase or corrupted file.")
        try:
            payload_bytes = _xor_stream(enc_key, nonce, ciphertext)
            payload = json.loads(payload_bytes.decode("utf-8"))
        except Exception as exc:
            raise TransferError(f"Transfer payload could not be decoded: {exc}") from exc
        integrity = envelope.get("integrity") or {}
        if integrity.get("ciphertext_sha256") and integrity["ciphertext_sha256"] != _sha256_bytes(ciphertext):
            raise TransferError("Transfer ciphertext checksum mismatch")
        if integrity.get("plaintext_sha256") and integrity["plaintext_sha256"] != _sha256_bytes(payload_bytes):
            raise TransferError("Transfer payload checksum mismatch")
    else:
        payload = envelope.get("payload")
        if not isinstance(payload, dict):
            raise TransferError("Transfer archive has no payload")
        payload_bytes = _canonical(payload)
        integrity = envelope.get("integrity") or {}
        expected_sha = integrity.get("payload_sha256")
        if not expected_sha:
            raise TransferError("Transfer archive has no payload checksum")
        if _sha256_bytes(payload_bytes) != expected_sha:
            raise TransferError("Transfer payload checksum mismatch: the file is corrupted or incomplete.")
    if payload.get("format") != TRANSFER_FORMAT or payload.get("version") != TRANSFER_VERSION:
        raise TransferError("Transfer payload format or version mismatch")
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


def inspect_transfer(source: Dict[str, Any] | str | os.PathLike, *, passphrase: Optional[str] = None) -> Dict[str, Any]:
    envelope = _load_envelope(source)
    payload = open_envelope(envelope, passphrase=passphrase)
    records = payload.get("records") or []
    decisions = payload.get("decisions") or []
    checkpoints = payload.get("checkpoints") or []
    return {
        "valid": True,
        "format": TRANSFER_FORMAT,
        "version": TRANSFER_VERSION,
        "encrypted": bool(envelope.get("encrypted")),
        "created_at": payload.get("created_at"),
        "project_id": payload.get("project_id"),
        "source": payload.get("source") or {},
        "manifest": payload.get("manifest") or {},
        "counts": {
            "records": len(records),
            "decisions": len(decisions),
            "checkpoints": len(checkpoints),
        },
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
            "payload_sha256": (envelope.get("integrity") or {}).get("payload_sha256"),
            "mac_present": bool(envelope.get("mac")),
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
        "encrypted": bool(passphrase),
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
