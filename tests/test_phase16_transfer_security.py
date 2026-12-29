"""Phase 16 transfer security tests: AES-256-GCM v2 envelopes + legacy v1 read support."""

from __future__ import annotations

import base64
import copy
import hashlib
import hmac
import json
import secrets
from pathlib import Path

import pytest

from fracktal import transfer
from fracktal.store import FracktalStore

PASSPHRASE = "correct horse battery staple"


@pytest.fixture()
def store(tmp_path):
    s = FracktalStore(db_path=tmp_path / "security.sqlite", enable_embeddings=False)
    p = "secure-project"
    s.store_memory(
        "Constraint: transfer archives stay encrypted at rest and never bind a network port.",
        project_id=p, session_id="s1", agent_id="freebuff",
        summary="Constraint: encrypted transfer archives", memory_type="constraint",
        tags=["security"], importance=0.9,
    )
    s.store_memory(
        "Verified fact: local-first storage uses SQLite WAL with SHA-256 verification.",
        project_id=p, session_id="s1", agent_id="codex",
        summary="Fact: SQLite WAL storage", memory_type="verified_fact",
        tags=["verified"], importance=0.8,
    )
    s.record_decision(
        p, "Use AES-256-GCM for transfer archives",
        "Authenticated encryption from the maintained cryptography library.",
        status="accepted", session_id="s1", agent_id="freebuff",
    )
    s.create_checkpoint(
        p, "Summary: transfer v2 ready.\nOpen tasks:\n- test",
        summary="Checkpoint: transfer v2", plan="1. test",
        session_id="s1", agent_id="freebuff", state={"open_tasks": ["test"]},
    )
    return {"store": s, "p": p, "tmp": tmp_path}


def _seal(store, p, **kwargs):
    return transfer.seal_working_set(store, p, passphrase=PASSPHRASE, machine="machine-a", **kwargs)


def _legacy_v1_envelope(store, p, passphrase=PASSPHRASE, iterations=200_000):
    """Build a version 1 archive with the old Phase 15 construction (test only)."""
    payload = transfer.create_working_set(store, p)
    payload["version"] = 1
    payload.pop("bundle_id", None)
    payload["source"]["machine"] = "legacy-machine"
    payload_bytes = transfer._canonical(payload)
    payload_sha = hashlib.sha256(payload_bytes).hexdigest()
    salt = secrets.token_bytes(16)
    nonce = secrets.token_bytes(16)
    kdf = {"name": "pbkdf2-hmac-sha256", "salt": salt.hex(), "iterations": iterations}
    key = hashlib.pbkdf2_hmac("sha256", passphrase.encode("utf-8"), salt, iterations, dklen=64)
    enc_key, mac_key = key[:32], key[32:]
    ciphertext = transfer._legacy_xor_stream(enc_key, nonce, payload_bytes)
    meta = {
        "format": "fracktal-transfer", "version": 1,
        "created_at": payload["created_at"], "project_id": p,
    }
    mac_input = transfer._canonical(meta) + b"\n" + nonce + ciphertext
    mac = hmac.new(mac_key, mac_input, hashlib.sha256).hexdigest()
    return {
        "format": "fracktal-transfer",
        "version": 1,
        "created_at": payload["created_at"],
        "project_id": p,
        "source": payload["source"],
        "encrypted": True,
        "kdf": kdf,
        "nonce": nonce.hex(),
        "ciphertext": base64.b64encode(ciphertext).decode("ascii"),
        "mac": mac,
        "integrity": {
            "ciphertext_sha256": hashlib.sha256(ciphertext).hexdigest(),
            "plaintext_sha256": payload_sha,
        },
    }


def test_v2_uses_aes_gcm_and_scrypt_roundtrip(store, tmp_path):
    s, p = store["store"], store["p"]
    env = _seal(s, p)
    assert env["format"] == "fracktal-transfer"
    assert env["version"] == 2 == transfer.TRANSFER_VERSION
    assert env["encrypted"] is True
    assert env["algorithm"] == "aes-256-gcm"
    assert env["kdf"]["name"] == "scrypt"
    assert env["kdf"]["n"] == transfer.SCRYPT_N and env["kdf"]["r"] == 8 and env["kdf"]["p"] == 1
    assert env["kdf"]["length"] == 32
    assert len(bytes.fromhex(env["nonce"])) == 12
    assert "mac" not in env
    # Header metadata stays out of the encrypted envelope.
    for key in ("project_id", "created_at", "source", "payload"):
        assert key not in env
    payload = transfer.open_envelope(env, passphrase=PASSPHRASE)
    assert payload["format"] == "fracktal-transfer" and payload["version"] == 2
    assert payload["project_id"] == p
    assert payload.get("bundle_id")
    assert payload["source"]["machine"] == "machine-a"
    assert len(payload["records"]) == 4  # 2 memories + decision event + checkpoint event
    # Import into a second, independent store.
    s2 = FracktalStore(db_path=tmp_path / "machine_b.sqlite", enable_embeddings=False)
    report = transfer.import_working_set(s2, payload, project_id=p, on_conflict="skip")
    assert report["integrity_verified"] is True
    assert report["imported"] == len(payload["records"])
    assert report["decisions_imported"] == 1 and report["checkpoints_imported"] == 1
    assert len(s2.export_memories(project_id=p)["records"]) == len(s.export_memories(project_id=p)["records"])


def test_pbkdf2_option_roundtrip(store):
    s, p = store["store"], store["p"]
    env = _seal(s, p, kdf="pbkdf2-hmac-sha256", iterations=120_000)
    assert env["algorithm"] == "aes-256-gcm"
    assert env["kdf"]["name"] == "pbkdf2-hmac-sha256"
    assert env["kdf"]["iterations"] == 120_000
    payload = transfer.open_envelope(env, passphrase=PASSPHRASE)
    assert payload["project_id"] == p


def test_nonce_and_salt_are_unique_per_archive(store):
    s, p = store["store"], store["p"]
    env1 = _seal(s, p)
    env2 = _seal(s, p)
    assert env1["nonce"] != env2["nonce"]
    assert env1["kdf"]["salt"] != env2["kdf"]["salt"]
    assert env1["ciphertext"] != env2["ciphertext"]
    assert transfer.open_envelope(env1, passphrase=PASSPHRASE)["bundle_id"] != transfer.open_envelope(env2, passphrase=PASSPHRASE)["bundle_id"]


def test_wrong_passphrase_and_tampering_are_rejected(store):
    s, p = store["store"], store["p"]
    env = _seal(s, p)
    with pytest.raises(transfer.TransferError):
        transfer.open_envelope(env, passphrase="wrong passphrase")
    with pytest.raises(transfer.TransferError):
        transfer.open_envelope(env, passphrase=None)

    def flip_ciphertext(e):
        e["ciphertext"] = ("A" if e["ciphertext"][0] != "A" else "B") + e["ciphertext"][1:]

    def flip_nonce(e):
        raw = bytearray.fromhex(e["nonce"])
        raw[0] ^= 0xFF
        e["nonce"] = raw.hex()

    def change_algorithm(e):
        e["algorithm"] = "aes-128-cbc"

    def change_kdf_n(e):
        e["kdf"]["n"] = 1 << 16  # valid parameter, different key and AAD

    def change_kdf_r(e):
        e["kdf"]["r"] = 16

    def drop_integrity(e):
        e.pop("integrity")

    def bad_ciphertext_checksum(e):
        e["integrity"]["ciphertext_sha256"] = "0" * 64

    def add_unknown_field(e):
        e["project_id"] = "leak"

    def downgrade_version(e):
        e["version"] = 3

    tamperings = [
        flip_ciphertext, flip_nonce, change_algorithm, change_kdf_n, change_kdf_r,
        drop_integrity, bad_ciphertext_checksum, add_unknown_field, downgrade_version,
    ]
    for mutate in tamperings:
        tampered = copy.deepcopy(env)
        mutate(tampered)
        with pytest.raises(transfer.TransferError):
            transfer.open_envelope(tampered, passphrase=PASSPHRASE)


def test_kdf_parameter_bounds_reject_hostile_archives(store):
    s, p = store["store"], store["p"]
    env = _seal(s, p)
    cases = [
        {"n": 1 << 30},          # too large
        {"n": 1 << 12},          # too small
        {"n": 100_000},          # not a power of two
        {"n": "32768"},          # wrong type
        {"n": True},             # bool is not an int here
        {"r": 99},
        {"p": 0},
        {"length": 16},
        {"salt": "00" * 4},      # salt too short
        {"name": "md5"},
        {"extra": 1},
    ]
    for change in cases:
        bad = copy.deepcopy(env)
        bad["kdf"].update(change)
        with pytest.raises(transfer.TransferError):
            transfer.open_envelope(bad, passphrase=PASSPHRASE)
    bad = copy.deepcopy(env)
    bad["kdf"] = "scrypt"
    with pytest.raises(transfer.TransferError):
        transfer.open_envelope(bad, passphrase=PASSPHRASE)
    # Malformed nonce lengths are rejected.
    for nonce in ("", "00", "00" * 16, "zz" * 12, 12):
        bad = copy.deepcopy(env)
        bad["nonce"] = nonce
        with pytest.raises(transfer.TransferError):
            transfer.open_envelope(bad, passphrase=PASSPHRASE)
    # Plain PBKDF2 parameters are bounded too.
    env2 = _seal(s, p, kdf="pbkdf2-hmac-sha256", iterations=100_000)
    bad = copy.deepcopy(env2)
    bad["kdf"]["iterations"] = 1_000
    with pytest.raises(transfer.TransferError):
        transfer.open_envelope(bad, passphrase=PASSPHRASE)
    bad = copy.deepcopy(env2)
    bad["kdf"]["iterations"] = 10_000_000
    with pytest.raises(transfer.TransferError):
        transfer.open_envelope(bad, passphrase=PASSPHRASE)


def test_unencrypted_manifest_integrity(store):
    s, p = store["store"], store["p"]
    plain = transfer.seal_working_set(s, p, passphrase=None, machine="machine-a")
    assert plain["version"] == 2 and plain["encrypted"] is False
    payload = transfer.open_envelope(plain)
    assert payload["format"] == "fracktal-transfer" and payload["version"] == 2
    assert len(payload["records"]) == 4
    tampered = copy.deepcopy(plain)
    tampered["payload"]["records"][0]["content"] += " tampered"
    with pytest.raises(transfer.TransferError):
        transfer.open_envelope(tampered)
    tampered = copy.deepcopy(plain)
    tampered["integrity"]["payload_sha256"] = "0" * 64
    with pytest.raises(transfer.TransferError):
        transfer.open_envelope(tampered)
    tampered = copy.deepcopy(plain)
    tampered.pop("integrity")
    with pytest.raises(transfer.TransferError):
        transfer.open_envelope(tampered)
    # A valid payload checksum is not enough: the manifest is still checked.
    tampered = copy.deepcopy(plain)
    tampered["payload"]["manifest"]["records"] = 99
    tampered["integrity"]["payload_sha256"] = hashlib.sha256(transfer._canonical(tampered["payload"])).hexdigest()
    with pytest.raises(transfer.TransferError):
        transfer.open_envelope(tampered)
    # Record content hash mismatch inside a valid manifest envelope.
    tampered = copy.deepcopy(plain)
    tampered["payload"]["records"][0]["content"] += " tampered"
    tampered["payload"]["manifest"]["records_sha256"] = hashlib.sha256(
        transfer._canonical(tampered["payload"]["records"])
    ).hexdigest()
    tampered["integrity"]["payload_sha256"] = hashlib.sha256(transfer._canonical(tampered["payload"])).hexdigest()
    with pytest.raises(transfer.TransferError):
        transfer.open_envelope(tampered)


def test_inspect_does_not_leak_plaintext_metadata_for_encrypted_archive(store, tmp_path):
    s, p = store["store"], store["p"]
    out = tmp_path / "secure.transfer.json"
    result = transfer.export_to_file(s, p, out, passphrase=PASSPHRASE, machine="cybergeek-secret-host")
    assert result["version"] == 2 and result["encrypted"] is True
    assert result["encryption"] == {"algorithm": "aes-256-gcm", "kdf": "scrypt"}
    raw = out.read_text(encoding="utf-8")
    lowered = raw.lower()
    assert p not in raw
    assert "cybergeek-secret-host" not in raw
    assert "transfer archives stay encrypted" not in lowered
    assert "aes-256-gcm" in raw  # algorithm name is public header metadata
    info = transfer.inspect_transfer(str(out), passphrase=PASSPHRASE)
    assert info["valid"] is True and info["encrypted"] is True and info["version"] == 2
    assert info["project_id"] == p and info["source"]["machine"] == "cybergeek-secret-host"
    assert info["counts"]["records"] == 4 and info["counts"]["decisions"] == 1 and info["counts"]["checkpoints"] == 1
    assert info["encryption"] == {"algorithm": "aes-256-gcm", "kdf": "scrypt", "legacy": False}
    assert info["integrity"]["verified"] is True and info["integrity"]["aead"] is True
    assert info["bundle_id"]
    with pytest.raises(transfer.TransferError):
        transfer.inspect_transfer(str(out), passphrase="wrong")


def test_legacy_v1_archive_still_opens_imports_and_reports_legacy(store, tmp_path):
    s, p = store["store"], store["p"]
    legacy = _legacy_v1_envelope(s, p)
    assert legacy["version"] == 1 and "mac" in legacy
    payload = transfer.open_envelope(legacy, passphrase=PASSPHRASE)
    assert payload["version"] == 1 and payload["project_id"] == p
    with pytest.raises(transfer.TransferError):
        transfer.open_envelope(legacy, passphrase="wrong passphrase")
    legacy_path = tmp_path / "legacy_v1.json"
    legacy_path.write_text(json.dumps(legacy), encoding="utf-8")
    info = transfer.inspect_transfer(str(legacy_path), passphrase=PASSPHRASE)
    assert info["version"] == 1 and info["valid"] is True
    assert info["encryption"]["legacy"] is True and info["encryption"]["kdf"] == "pbkdf2-hmac-sha256"
    assert info["integrity"]["aead"] is False
    s2 = FracktalStore(db_path=tmp_path / "legacy_import.sqlite", enable_embeddings=False)
    report = transfer.import_working_set(s2, payload, project_id=p, on_conflict="skip")
    assert report["integrity_verified"] is True and report["imported"] == 4
    # New archives are always version 2, never version 1.
    assert transfer.seal_working_set(s, p, passphrase=PASSPHRASE)["version"] == 2


def test_legacy_v1_tamper_still_rejected(store):
    s, p = store["store"], store["p"]
    legacy = _legacy_v1_envelope(s, p)
    tampered = copy.deepcopy(legacy)
    tampered["ciphertext"] = ("A" if tampered["ciphertext"][0] != "A" else "B") + tampered["ciphertext"][1:]
    with pytest.raises(transfer.TransferError):
        transfer.open_envelope(tampered, passphrase=PASSPHRASE)
    tampered = copy.deepcopy(legacy)
    tampered["created_at"] = float(tampered["created_at"]) + 1.0
    with pytest.raises(transfer.TransferError):
        transfer.open_envelope(tampered, passphrase=PASSPHRASE)


def test_duplicate_import_is_idempotent_and_replay_cannot_overwrite(store, tmp_path):
    s, p = store["store"], store["p"]
    env = _seal(s, p)
    payload = transfer.open_envelope(env, passphrase=PASSPHRASE)
    s2 = FracktalStore(db_path=tmp_path / "machine_b.sqlite", enable_embeddings=False)
    first = transfer.import_working_set(s2, payload, project_id=p, on_conflict="skip")
    second = transfer.import_working_set(s2, payload, project_id=p, on_conflict="skip")
    assert first["imported"] == 4 and first["duplicates_skipped"] == 0
    assert second["imported"] == 0 and second["duplicates_skipped"] == 4 and second["conflict_count"] == 0
    # Replay of the old bundle after local edits must not overwrite newer local content.
    rid = payload["records"][0]["id"]
    original = payload["records"][0]["content"]
    s2.update_memory(rid, content=original + " Local newer edit on B.", summary="Edited on B")
    replay = transfer.import_working_set(s2, payload, project_id=p, on_conflict="skip")
    assert replay["conflict_count"] >= 1 and replay["imported"] == 0
    assert s2.retrieve_memory(rid)["content"].endswith("Local newer edit on B.")
    with pytest.raises(transfer.TransferError):
        transfer.import_working_set(s2, payload, project_id=p, on_conflict="fail")
    assert s2.retrieve_memory(rid)["content"].endswith("Local newer edit on B.")


def test_malformed_inputs_raise_transfer_error(store, tmp_path):
    s, p = store["store"], store["p"]
    env = _seal(s, p)
    cases = [
        None, [], "not an object", {},
        {"format": "other", "version": 2},
        {**env, "format": "other"},
        {**env, "version": True},
        {**env, "version": 0},
        {k: v for k, v in env.items() if k != "ciphertext"},
        {**env, "ciphertext": ""},
        {**env, "ciphertext": "!!!not-base64!!!"},
        {**env, "ciphertext": base64.b64encode(b"short").decode("ascii")},
        {**env, "encrypted": "yes"},
        {**env, "encrypted": False, "payload": {"format": "fracktal-transfer", "version": 2}},
    ]
    for case in cases:
        with pytest.raises(transfer.TransferError):
            transfer.open_envelope(case, passphrase=PASSPHRASE)
    empty = tmp_path / "empty.json"
    empty.write_text("", encoding="utf-8")
    with pytest.raises(transfer.TransferError):
        transfer.inspect_transfer(empty, passphrase=PASSPHRASE)
    truncated = tmp_path / "truncated.json"
    truncated.write_text(json.dumps(env)[:120], encoding="utf-8")
    with pytest.raises(transfer.TransferError):
        transfer.inspect_transfer(truncated, passphrase=PASSPHRASE)
    not_json = tmp_path / "notjson.json"
    not_json.write_bytes(b"\x00\xff\xfe garbage")
    with pytest.raises(transfer.TransferError):
        transfer.inspect_transfer(not_json, passphrase=PASSPHRASE)
    with pytest.raises(transfer.TransferError):
        transfer.inspect_transfer(tmp_path / "missing.json", passphrase=PASSPHRASE)


def test_export_to_file_and_import_from_file_roundtrip(store, tmp_path):
    s, p = store["store"], store["p"]
    out = tmp_path / "bundle.transfer.json"
    result = transfer.export_to_file(s, p, out, passphrase=PASSPHRASE, machine="machine-a")
    assert out.exists() and result["bytes"] == out.stat().st_size
    assert result["file_sha256"] == hashlib.sha256(out.read_bytes()).hexdigest()
    assert result["format"] == "fracktal-transfer" and result["version"] == 2
    assert result["manifest"] is None  # encrypted payload metadata is not exposed in the return value
    assert not list(tmp_path.glob("*.tmp-*")), "atomic export must not leave temporary files"
    s2 = FracktalStore(db_path=tmp_path / "target.sqlite", enable_embeddings=False)
    report = transfer.import_from_file(s2, out, passphrase=PASSPHRASE, on_conflict="skip")
    assert report["imported"] == 4 and report["integrity_verified"] is True
    with pytest.raises(transfer.TransferError):
        transfer.import_from_file(s2, out, passphrase="wrong", on_conflict="skip")
    # Unencrypted export reports its manifest.
    plain_out = tmp_path / "plain.transfer.json"
    plain = transfer.export_to_file(s, p, plain_out, passphrase=None)
    assert plain["manifest"]["records"] == 4 and plain["encryption"] is None
    info = transfer.inspect_transfer(str(plain_out))
    assert info["valid"] is True and info["encrypted"] is False and info["encryption"] is None
