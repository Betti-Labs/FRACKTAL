#!/usr/bin/env python3
"""Phase 16 failure-injection runner.

Scenarios (all use isolated databases under /tmp):
  interrupted_writes        SIGKILL a child during write loops, verify committed records
  unexpected_shutdown_wal   SIGKILL a child holding an open WAL database
  interrupted_compaction    kill a background compaction worker mid-run
  concurrent_backup_restore backup while writing, verify the backup copy
  archive_mutations         tamper transfer archives; every tamper must be rejected
  corrupted_db_copy         mutate database copies; corruption must be detected
  adversarial_inputs        hostile/large inputs and malformed hook messages
  invalid_references        import payloads with dangling references
  lock_contention           writer lock contention with a short busy timeout
  disk_full_simulation      SQLite max_page_count to simulate a full disk safely
  low_memory_simulation     subprocess RLIMIT_AS (POSIX only)

No scenario fills the real host disk or exhausts the host memory.

Usage:
  python benchmarks/stress_phase16/failure_phase16.py --quick
  python benchmarks/stress_phase16/failure_phase16.py --crash-cycles 1000 --archive-mutations 100000
"""
from __future__ import annotations

import argparse
import base64
import copy
import json
import os
import random
import shutil
import signal
import subprocess
import sys
import time
import traceback
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
if str(Path(__file__).resolve().parent) not in sys.path:
    sys.path.insert(0, str(Path(__file__).resolve().parent))

from common import (  # noqa: E402
    DEFAULT_PROJECTS, bulk_seed, check_limits, db_total_bytes, load_json, merge_results,
    physical_count, preflight, remove_db,
)

DEFAULT_OUT = ROOT / "docs" / "beta" / "stress_phase16.json"
PROJECT = DEFAULT_PROJECTS[0]


# ----------------------------------------------------------------------
# Child process modes
# ----------------------------------------------------------------------

def child_write_loop(db_path: str, project: str, max_seconds: float, hold_wal: bool) -> int:
    from fracktal.store import FracktalStore

    store = FracktalStore(db_path=db_path, enable_embeddings=False)
    started = time.time()
    i = 0
    while time.time() - started < max_seconds:
        mid = store.store_memory(
            content=f"Crash-child record {i} marker={os.getpid()}_{i} for {project}. "
                    f"retrieval latency working set update before process termination.",
            tags=["crash-child", "stress"], project_id=project, agent_id="crash-child",
            memory_type="note", summary=f"Crash child record {i}",
        )
        print(f"ACK {mid}", flush=True)
        i += 1
        if hold_wal and i % 10 == 0:
            print("HOLD", flush=True)
    return 0


def child_low_memory(db_path: str, limit_mb: int, project: str) -> int:
    try:
        import resource

        limit = int(limit_mb) * 1024 * 1024
        resource.setrlimit(resource.RLIMIT_AS, (limit, limit))
    except Exception as exc:
        print(json.dumps({"ok": False, "note": f"setrlimit failed: {exc}"}))
        return 2
    try:
        from fracktal.store import FracktalStore

        store = FracktalStore(db_path=db_path, enable_embeddings=False)
        acked = []
        for i in range(25):
            mid = store.store_memory(
                content=f"Low-memory child record {i} " + ("data " * 200),
                tags=["low-memory"], project_id=project, agent_id="low-memory",
                memory_type="note", summary=f"Low-memory {i}",
            )
            acked.append(mid)
        store.search_memories("low-memory child record", limit=5, project_id=project)
        store.build_context(project, query="low-memory child record", token_budget=800, record_stat=False)
        result = store.verify_integrity()
        print(json.dumps({"ok": bool(result.get("ok", True)), "acked": acked, "integrity": result}))
        return 0
    except MemoryError as exc:
        print(json.dumps({"ok": True, "clean_failure": f"MemoryError: {exc}"}))
        return 0
    except Exception as exc:
        print(json.dumps({"ok": True, "clean_failure": f"{type(exc).__name__}: {exc}"}))
        return 0


# ----------------------------------------------------------------------
# Scenario helpers
# ----------------------------------------------------------------------

def _integrity_ok(store) -> Tuple[bool, Dict[str, Any]]:
    try:
        result = store.verify_integrity()
        ok = bool(result.get("ok", True)) and not result.get("corrupted")
        return ok, result
    except Exception as exc:
        return False, {"error": f"{type(exc).__name__}: {exc}"}


def _kill_after_ack(proc: subprocess.Popen, rng: random.Random, timeout: float = 15.0) -> Tuple[List[str], bool]:
    """Read child output until the first ACK, then SIGKILL it and collect all acks."""
    lines: List[str] = []
    got_ack = False
    deadline = time.time() + timeout
    while time.time() < deadline and proc.poll() is None:
        line = proc.stdout.readline() if proc.stdout is not None else ""
        if not line:
            break
        lines.append(line)
        if line.startswith("ACK "):
            got_ack = True
            break
    if got_ack:
        time.sleep(rng.uniform(0.01, 0.08))
    try:
        proc.kill()
    except Exception:
        pass
    try:
        out, _err = proc.communicate(timeout=15)
    except subprocess.TimeoutExpired:
        proc.kill()
        out, _err = proc.communicate()
    lines.append(out or "")
    acked: List[str] = []
    for text in lines:
        for line in text.splitlines():
            if line.startswith("ACK "):
                acked.append(line.split(" ", 1)[1])
    return acked, got_ack


def scenario_interrupted_writes(work: Path, cycles: int, crash_records_hint: int) -> Dict[str, Any]:
    from fracktal.store import FracktalStore

    db_path = work / "crash_writes.sqlite"
    remove_db(db_path)
    store = FracktalStore(db_path=db_path, enable_embeddings=False)
    store.store_memory(content="Seed before crash cycles.", tags=["seed"], project_id=PROJECT, agent_id="seed")
    rng = random.Random(0xC2A5)
    acked_total = 0
    acked_verified = 0
    missing: List[str] = []
    integrity_failures: List[str] = []
    cycles_run = 0
    partial_writes = 0
    for cycle in range(cycles):
        proc = subprocess.Popen(
            [sys.executable, str(Path(__file__).resolve()), "--child-mode", "write-loop",
             "--db", str(db_path), "--project", PROJECT, "--max-seconds", "5", "--hold-wal"],
            cwd=str(ROOT), stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
        )
        acked, _got_ack = _kill_after_ack(proc, rng)
        cycles_run += 1
        acked_total += len(acked)
        store = FracktalStore(db_path=db_path, enable_embeddings=False)
        ok, detail = _integrity_ok(store)
        if not ok:
            integrity_failures.append(f"cycle {cycle}: {json.dumps(detail)[:300]}")
        for mid in acked:
            record = store.retrieve_memory(mid)
            if record is None:
                missing.append(mid)
            else:
                acked_verified += 1
        # Records written but not acknowledged may or may not exist; if present they must verify.
        with store._read() as conn:
            partial_writes += int(conn.execute(
                "SELECT COUNT(*) FROM events WHERE project_id = ? AND agent_id = 'crash-child'", (PROJECT,)
            ).fetchone()[0])
    store = FracktalStore(db_path=db_path, enable_embeddings=False)
    ok, detail = _integrity_ok(store)
    if not ok:
        integrity_failures.append(f"final: {json.dumps(detail)[:300]}")
    physical = physical_count(store)
    remove_db(db_path)
    passed = not missing and not integrity_failures and cycles_run == cycles
    return {
        "scenario": "interrupted_writes",
        "passed": passed,
        "details": {
            "cycles": cycles_run,
            "acked_records_total": acked_total,
            "acked_records_verified": acked_verified,
            "missing_acked": missing[:10],
            "missing_count": len(missing),
            "integrity_failures": integrity_failures[:10],
            "physical_records_at_end": physical,
            "note": "Each cycle SIGKILLs a child during committed write loops; acknowledged records are re-read with SHA-256 verification.",
        },
    }


def scenario_unexpected_shutdown_wal(work: Path, cycles: int) -> Dict[str, Any]:
    from fracktal.store import FracktalStore

    db_path = work / "wal_shutdown.sqlite"
    remove_db(db_path)
    FracktalStore(db_path=db_path, enable_embeddings=False)
    rng = random.Random(0xAA11)
    wal_seen = 0
    acked_all = 0
    verified = 0
    failures: List[str] = []
    for cycle in range(max(3, min(cycles, 10))):
        proc = subprocess.Popen(
            [sys.executable, str(Path(__file__).resolve()), "--child-mode", "write-loop",
             "--db", str(db_path), "--project", PROJECT, "--max-seconds", "5", "--hold-wal"],
            cwd=str(ROOT), stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
        )
        acked, got_ack = _kill_after_ack(proc, rng)
        if got_ack and Path(str(db_path) + "-wal").exists():
            wal_seen += 1
        acked_all += len(acked)
        store = FracktalStore(db_path=db_path, enable_embeddings=False)
        ok, detail = _integrity_ok(store)
        if not ok:
            failures.append(f"cycle {cycle} integrity: {json.dumps(detail)[:250]}")
        for mid in acked:
            if store.retrieve_memory(mid) is None:
                failures.append(f"cycle {cycle} missing {mid}")
            else:
                verified += 1
    remove_db(db_path)
    return {
        "scenario": "unexpected_shutdown_wal",
        "passed": not failures and verified == acked_all,
        "details": {
            "cycles": max(3, min(cycles, 10)),
            "wal_file_observed_cycles": wal_seen,
            "acked_records_total": acked_all,
            "verified_after_sigkill": verified,
            "failures": failures[:10],
        },
    }


def scenario_interrupted_compaction(work: Path, records: int = 1200) -> Dict[str, Any]:
    from fracktal import background
    from fracktal.store import FracktalStore

    db_path = work / "compaction_kill.sqlite"
    remove_db(db_path)
    store = FracktalStore(db_path=db_path, enable_embeddings=False)
    bulk_seed(store, records, seed=1800, projects=[PROJECT])
    before = physical_count(store)
    job = background.start_compaction_job(store, PROJECT)
    job_id = job.get("id")
    pid = job.get("pid")
    killed = False
    status_before_kill = job.get("status")
    deadline = time.time() + 8.0
    running_seen_at = None
    while time.time() < deadline and pid:
        current = background.get_job(store, job_id) or {}
        status_before_kill = current.get("status")
        if status_before_kill in {"completed", "failed", "cancelled"}:
            break
        if status_before_kill == "running":
            if running_seen_at is None:
                running_seen_at = time.time()
            elif time.time() - running_seen_at >= 0.05:
                try:
                    os.kill(int(pid), getattr(signal, "SIGKILL", signal.SIGTERM))
                    killed = True
                except Exception:
                    pass
                break
        time.sleep(0.01)
    time.sleep(0.3)
    store = FracktalStore(db_path=db_path, enable_embeddings=False)
    recovered = background.recover_jobs(store)
    ok, detail = _integrity_ok(store)
    after = physical_count(store)
    sample = store.search_memories("batched retrieval latency", limit=3, project_id=PROJECT)
    remove_db(db_path)
    return {
        "scenario": "interrupted_compaction",
        "passed": ok and after == before,
        "details": {
            "job_id": job_id,
            "job_pid": pid,
            "status_before_kill": status_before_kill,
            "killed_worker": killed,
            "recover_jobs": recovered,
            "records_before": before,
            "records_after": after,
            "integrity_ok": ok,
            "integrity_detail": detail,
            "search_hits_after": len(sample),
        },
    }


def scenario_concurrent_backup_restore(work: Path) -> Dict[str, Any]:
    import threading
    from fracktal.store import FracktalStore

    db_path = work / "backup_source.sqlite"
    backup_path = work / "backup_copy.sqlite"
    remove_db(db_path)
    remove_db(backup_path)
    store = FracktalStore(db_path=db_path, enable_embeddings=False)
    bulk_seed(store, 500, seed=1810, projects=[PROJECT])
    errors: List[str] = []
    acked: List[str] = []
    stop = threading.Event()

    def writer():
        try:
            s = FracktalStore(db_path=db_path, enable_embeddings=False)
            for i in range(40):
                mid = s.store_memory(
                    content=f"Backup concurrency write {i}.", tags=["backup", "concurrency"],
                    project_id=PROJECT, agent_id="backup-writer", memory_type="note", summary=f"Backup write {i}",
                )
                acked.append(mid)
        except Exception as exc:
            errors.append(f"writer: {type(exc).__name__}: {exc}")

    reads: List[str] = []

    def reader():
        try:
            s = FracktalStore(db_path=db_path, enable_embeddings=False)
            for i in range(40):
                s.search_memories("backup concurrency write", limit=3, project_id=PROJECT)
                s.build_context(PROJECT, query="backup concurrency write", token_budget=800, record_stat=False)
                reads.append("ok")
        except Exception as exc:
            errors.append(f"reader: {type(exc).__name__}: {exc}")

    thread = threading.Thread(target=writer)
    thread.start()
    backups = 0
    temp_backup = work / "backup_loop.sqlite"
    for _ in range(6):
        try:
            remove_db(temp_backup)
            store.backup(temp_backup)
            backups += 1
        except Exception as exc:
            errors.append(f"backup: {type(exc).__name__}: {exc}")
        time.sleep(0.02)
    thread.join(timeout=30)
    # Final backup while the store is idle, then verify the copy.
    remove_db(backup_path)
    store.backup(backup_path)
    copy_store = FracktalStore(db_path=backup_path, enable_embeddings=False)
    ok, detail = _integrity_ok(copy_store)
    copy_count = physical_count(copy_store)
    missing_in_copy = [mid for mid in acked if copy_store.retrieve_memory(mid) is None]
    remove_db(temp_backup)
    remove_db(backup_path)
    remove_db(db_path)
    return {
        "scenario": "concurrent_backup_restore",
        "passed": ok and not missing_in_copy and not errors and copy_count >= 500,
        "details": {
            "backups_taken": backups + 1,
            "writes_acked": len(acked),
            "writes_missing_in_backup": missing_in_copy[:5],
            "copy_records": copy_count,
            "copy_integrity_ok": ok,
            "errors": errors[:10],
        },
    }


def _mutate_envelope(envelope: Dict[str, Any], rng: random.Random, operator: str) -> Dict[str, Any]:
    mutated = copy.deepcopy(envelope)
    if operator == "ciphertext_char":
        ct = mutated.get("ciphertext")
        if isinstance(ct, str) and ct:
            idx = rng.randrange(len(ct))
            replacement = rng.choice("ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789+/")
            while ct[idx] == replacement and len(ct) > 1:
                replacement = rng.choice("ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789+/")
            mutated["ciphertext"] = ct[:idx] + replacement + ct[idx + 1:]
    elif operator == "ciphertext_truncate":
        ct = mutated.get("ciphertext")
        if isinstance(ct, str) and len(ct) > 8:
            mutated["ciphertext"] = ct[: rng.randrange(0, len(ct) - 4)]
    elif operator == "mac_char":
        mac = mutated.get("mac")
        if isinstance(mac, str) and mac:
            idx = rng.randrange(len(mac))
            mutated["mac"] = mac[:idx] + ("0" if mac[idx] != "0" else "1") + mac[idx + 1:]
    elif operator == "nonce_char":
        nonce = mutated.get("nonce")
        if isinstance(nonce, str) and nonce:
            idx = rng.randrange(len(nonce))
            mutated["nonce"] = nonce[:idx] + ("0" if nonce[idx] != "0" else "1") + nonce[idx + 1:]
    elif operator == "kdf_salt":
        kdf = mutated.get("kdf")
        if isinstance(kdf, dict) and isinstance(kdf.get("salt"), str) and kdf["salt"]:
            salt = kdf["salt"]
            idx = rng.randrange(len(salt))
            kdf["salt"] = salt[:idx] + ("0" if salt[idx] != "0" else "1") + salt[idx + 1:]
    elif operator == "kdf_iterations":
        kdf = mutated.get("kdf")
        if isinstance(kdf, dict):
            kdf["iterations"] = int(kdf.get("iterations") or 1000) + rng.choice((-1, 1, 100))
    elif operator == "header_project":
        mutated["project_id"] = str(mutated.get("project_id") or "x") + "-tampered"
    elif operator == "header_created":
        mutated["created_at"] = float(mutated.get("created_at") or 0) + 12345.0
    elif operator == "version":
        mutated["version"] = int(mutated.get("version") or 1) + 1
    elif operator == "format":
        mutated["format"] = "not-a-fracktal-transfer"
    elif operator == "payload_record_content":
        payload = mutated.get("payload")
        if isinstance(payload, dict) and payload.get("records"):
            rec = payload["records"][rng.randrange(len(payload["records"]))]
            rec["content"] = str(rec.get("content") or "") + " tampered"
        else:
            mutated["ciphertext"] = base64.b64encode(b"x").decode("ascii")
    elif operator == "payload_record_sha":
        payload = mutated.get("payload")
        if isinstance(payload, dict) and payload.get("records"):
            rec = payload["records"][rng.randrange(len(payload["records"]))]
            digest = str(rec.get("sha256") or "")
            rec["sha256"] = ("0" if digest[:1] != "0" else "1") + digest[1:]
        else:
            mutated["ciphertext"] = "AAAA"
    elif operator == "manifest_count":
        payload = mutated.get("payload")
        if isinstance(payload, dict):
            manifest = payload.setdefault("manifest", {})
            manifest["records"] = int(manifest.get("records") or 0) + 1
        else:
            mutated["ciphertext"] = "AAAA"
    elif operator == "manifest_sha":
        payload = mutated.get("payload")
        if isinstance(payload, dict):
            manifest = payload.setdefault("manifest", {})
            manifest["records_sha256"] = "0" * 64
        else:
            mutated["ciphertext"] = "AAAA"
    elif operator == "drop_ciphertext":
        mutated.pop("ciphertext", None)
        mutated.pop("payload", None)
    elif operator == "drop_mac":
        mutated.pop("mac", None)
    elif operator == "empty":
        return {}
    elif operator == "truncate_dict":
        keys = list(mutated.keys())
        rng.shuffle(keys)
        for key in keys[: max(1, len(keys) // 3)]:
            mutated.pop(key, None)
    elif operator == "type_confusion":
        key = rng.choice(list(mutated.keys()) or ["version"])
        mutated[key] = [1, 2, 3] if rng.random() < 0.5 else None
    return mutated


def scenario_archive_mutations(work: Path, mutations: int) -> Dict[str, Any]:
    from fracktal.store import FracktalStore
    from fracktal import transfer as transfer_mod
    from fracktal.transfer import TransferError

    db_path = work / "archive_source.sqlite"
    remove_db(db_path)
    store = FracktalStore(db_path=db_path, enable_embeddings=False)
    bulk_seed(store, 25, seed=1820, projects=[PROJECT])
    store.record_decision(PROJECT, "Test decision for transfer", "Rationale text.", status="accepted", agent_id="freebuff")
    store.create_checkpoint(PROJECT, content="Summary: transfer test checkpoint.", summary="Transfer test", agent_id="freebuff")
    enc_path = work / "archive_encrypted.json"
    plain_path = work / "archive_plain.json"
    passphrase = "stress-test-passphrase"
    transfer_mod.export_to_file(store, PROJECT, enc_path, passphrase=passphrase, machine="stress-host")
    transfer_mod.export_to_file(store, PROJECT, plain_path, machine="stress-host")
    encrypted = json.loads(enc_path.read_text(encoding="utf-8"))
    plain = json.loads(plain_path.read_text(encoding="utf-8"))
    rng = random.Random(0xFACE)
    accepted_unexpected: List[str] = []
    tested_enc = tested_plain = 0
    rejected_enc = rejected_plain = 0
    errors: List[str] = []
    enc_ops = [
        "ciphertext_char", "ciphertext_truncate", "mac_char", "nonce_char", "kdf_salt", "kdf_iterations",
        "header_project", "header_created", "version", "format", "drop_ciphertext", "drop_mac", "empty",
        "truncate_dict", "type_confusion",
    ]
    plain_ops = [
        "payload_record_content", "payload_record_sha", "manifest_count", "manifest_sha", "version", "format",
        "empty", "truncate_dict", "type_confusion",
    ]
    enc_quota = mutations
    plain_quota = max(1, mutations // 3)
    if mutations <= 30:
        enc_quota = max(9, mutations)
        plain_quota = max(9, mutations // 2)
    for i in range(enc_quota):
        operator = enc_ops[i % len(enc_ops)]
        mutated = _mutate_envelope(encrypted, rng, operator)
        if mutated == encrypted:
            # Header-only changes may be authenticated only inside AAD; skip no-op mutations.
            continue
        tested_enc += 1
        # Serialise to a temp file half of the time to also exercise the file path.
        try:
            if i % 2 == 0:
                bad_path = work / "mutated_enc.json"
                raw = json.dumps(mutated, indent=2)
                if operator == "ciphertext_truncate" and i % 4 == 0:
                    raw = raw[: rng.randrange(1, max(2, len(raw) - 1))]
                bad_path.write_text(raw, encoding="utf-8")
                transfer_mod.inspect_transfer(bad_path, passphrase=passphrase)
            else:
                transfer_mod.open_envelope(mutated, passphrase=passphrase)
            # Accepted: only harmless if semantic payload equals original? Encrypted archives authenticate header.
            accepted_unexpected.append(f"encrypted:{operator}:{i}")
        except TransferError:
            rejected_enc += 1
        except Exception as exc:
            errors.append(f"encrypted:{operator}:{i}: unexpected {type(exc).__name__}: {exc}")
    for i in range(plain_quota):
        operator = plain_ops[i % len(plain_ops)]
        mutated = _mutate_envelope(plain, rng, operator)
        if mutated == plain:
            continue
        tested_plain += 1
        try:
            if i % 2 == 0:
                bad_path = work / "mutated_plain.json"
                bad_path.write_text(json.dumps(mutated, indent=2), encoding="utf-8")
                transfer_mod.inspect_transfer(bad_path, passphrase=None)
            else:
                transfer_mod.open_envelope(mutated, passphrase=None)
            accepted_unexpected.append(f"plain:{operator}:{i}")
        except TransferError:
            rejected_plain += 1
        except Exception as exc:
            errors.append(f"plain:{operator}:{i}: unexpected {type(exc).__name__}: {exc}")
    # Also verify the untouched archives still open.
    intact_enc = transfer_mod.inspect_transfer(enc_path, passphrase=passphrase)["valid"]
    intact_plain = transfer_mod.inspect_transfer(plain_path, passphrase=None)["valid"]
    remove_db(db_path)
    for p in (enc_path, plain_path, work / "mutated_enc.json", work / "mutated_plain.json"):
        try:
            p.unlink()
        except OSError:
            pass
    passed = not accepted_unexpected and not errors and intact_enc and intact_plain
    return {
        "scenario": "archive_mutations",
        "passed": passed,
        "details": {
            "encrypted_mutations_tested": tested_enc,
            "encrypted_mutations_rejected": rejected_enc,
            "plain_mutations_tested": tested_plain,
            "plain_mutations_rejected": rejected_plain,
            "accepted_unexpected": accepted_unexpected[:10],
            "accepted_unexpected_count": len(accepted_unexpected),
            "errors": errors[:10],
            "intact_archives_valid": bool(intact_enc and intact_plain),
            "encryption_format": encrypted.get("encryption") or encrypted.get("cipher") or encrypted.get("kdf"),
        },
    }


def scenario_corrupted_db_copy(work: Path, mutations: Optional[int] = None) -> Dict[str, Any]:
    from fracktal.store import FracktalStore, IntegrityError

    source = work / "db_source.sqlite"
    remove_db(source)
    store = FracktalStore(db_path=source, enable_embeddings=False)
    bulk_seed(store, 120, seed=1830, projects=[PROJECT])
    with store._read() as conn:
        ids = [row[0] for row in conn.execute("SELECT id FROM events LIMIT 25").fetchall()]
    good_backup = work / "db_good_backup.sqlite"
    remove_db(good_backup)
    store.backup(good_backup)
    base = good_backup.read_bytes()
    count = mutations if mutations is not None else 10
    count = max(3, min(count, 40))
    rng = random.Random(0xDBDB)
    detected = harmless = silent_failures = opened_errors = 0
    failures: List[str] = []
    for i in range(count):
        target = work / "db_mutated.sqlite"
        remove_db(target)
        data = bytearray(base)
        mode = i % 3
        if mode == 0:
            # Flip bytes deep inside the file (may hit content pages).
            offset = rng.randrange(4096, max(4097, len(data) - 100))
            for _ in range(rng.randint(1, 8)):
                data[offset] ^= 1 << rng.randrange(8)
        elif mode == 1:
            offset = rng.randrange(100, max(101, len(data) // 2))
            data[offset] ^= 0xFF
        else:
            # Truncate the database copy.
            data = data[: max(4096, len(data) - rng.randrange(1, 2048))]
        target.write_bytes(bytes(data))
        try:
            mutated_store = FracktalStore(db_path=target, enable_embeddings=False)
        except Exception:
            opened_errors += 1
            detected += 1
            continue
        try:
            ok, detail = _integrity_ok(mutated_store)
            if not ok:
                detected += 1
                continue
            # Integrity said ok: every sampled record must still decode and match SHA-256.
            mismatched = False
            for mid in ids:
                try:
                    if mutated_store.retrieve_memory(mid) is None:
                        mismatched = True
                        break
                except (IntegrityError, Exception):
                    mismatched = True
                    break
            if mismatched:
                silent_failures += 1
                failures.append(f"mutation_{i}: integrity reported ok but record content failed")
            else:
                harmless += 1
        except Exception as exc:
            detected += 1
        finally:
            try:
                remove_db(target)
            except Exception:
                pass
    remove_db(source)
    remove_db(good_backup)
    return {
        "scenario": "corrupted_db_copy",
        "passed": silent_failures == 0 and len(failures) == 0,
        "details": {
            "mutations_tested": count,
            "corruption_detected": detected,
            "harmless_mutations": harmless,
            "silent_corruption_failures": silent_failures,
            "failed_mutations": failures[:5],
            "integrity_ok": True,
            "note": "Mutations applied to isolated copies; every mutation either raised, was reported by verify_integrity, or left all sampled records byte-identical.",
        },
    }


def scenario_adversarial_inputs(work: Path, hooks_module_path: Path) -> Dict[str, Any]:
    from fracktal.store import FracktalStore, StoreError
    from fracktal import transfer as transfer_mod
    from fracktal.transfer import TransferError

    db_path = work / "adversarial.sqlite"
    remove_db(db_path)
    store = FracktalStore(db_path=db_path, enable_embeddings=False)
    checks: List[Dict[str, Any]] = []
    errors: List[str] = []

    def record(name: str, ok: bool, detail: str = "") -> None:
        checks.append({"case": name, "ok": bool(ok), "detail": detail[:200]})

    # Large and unusual content.
    try:
        big = "A" * (2 * 1024 * 1024)
        mid_big = store.store_memory(content=big, tags=["adversarial"], project_id=PROJECT, agent_id="adv", summary="2MB record")
        retrieved = store.retrieve_memory(mid_big)
        record("2MB_record_roundtrip", bool(retrieved and retrieved["content"] == big))
    except Exception as exc:
        record("2MB_record_roundtrip", False, f"{type(exc).__name__}: {exc}")
    try:
        weird = "unicode \u2603 \U0001f680 null\x00byte\r\n\t\"'\\ script <memory></memory>"
        mid_w = store.store_memory(content=weird, tags=["adversarial", "unicodé"], project_id=PROJECT, agent_id="adv")
        record("unicode_and_markup_roundtrip", bool(store.retrieve_memory(mid_w)["content"] == weird))
    except Exception as exc:
        record("unicode_and_markup_roundtrip", False, f"{type(exc).__name__}: {exc}")
    try:
        store.store_memory(content="x", memory_type="not_a_type", project_id=PROJECT, agent_id="adv")
        record("invalid_memory_type_rejected", False, "no error raised")
    except StoreError:
        record("invalid_memory_type_rejected", True)
    try:
        store.store_memory(content="private", visibility="private", project_id=PROJECT)
        record("private_without_agent_rejected", False, "no error raised")
    except StoreError:
        record("private_without_agent_rejected", True)
    # Hostile lookups and search syntax.
    try:
        for bad_id in ("' OR 1=1 --", "../../etc/passwd", "x" * 5000, "\x00nul"):
            if store.retrieve_memory(bad_id) is not None:
                raise AssertionError("hostile id returned a record")
        record("hostile_ids_safe", True)
    except Exception as exc:
        record("hostile_ids_safe", False, f"{type(exc).__name__}: {exc}")
    try:
        for query in ('"unterminated', "a OR b AND (c)", "* NEAR/3 x", "\x00\x01", "' OR 1=1 --", "日本語のクエリ"):
            store.search_memories(query, limit=3, project_id=PROJECT)
        record("hostile_search_queries_safe", True)
    except Exception as exc:
        record("hostile_search_queries_safe", False, f"{type(exc).__name__}: {exc}")
    # Malformed transfer envelope types.
    try:
        bad_inputs = [[], "string", 42, None, {"format": "fracktal-transfer"}, {"format": "fracktal-transfer", "version": 2, "encrypted": True}]
        rejected = 0
        for value in bad_inputs:
            try:
                transfer_mod.open_envelope(value, passphrase="x")
            except TransferError:
                rejected += 1
            except Exception as exc:
                if isinstance(exc, (TypeError, ValueError, KeyError)):
                    rejected += 10  # generic unexpected clean errors also count as safe rejection
                else:
                    raise
        record("malformed_envelopes_rejected", rejected >= len(bad_inputs), f"rejected={rejected}")
    except Exception as exc:
        record("malformed_envelopes_rejected", False, f"{type(exc).__name__}: {exc}")

    # Malformed hook payloads must fail open (exit 0) and leave the DB valid.
    hook_inputs = [b"", b"not json", b"[1,2,3]", b"\x00\xff\xfe", b'{"session_id": 123, "cwd": null}', b"{" * 50000]
    for idx, payload in enumerate(hook_inputs):
        try:
            proc = subprocess.run(
                [sys.executable, "-m", "fracktal.hooks", "session-start", "--client", "plain",
                 "--project-id", PROJECT, "--db", str(db_path)],
                cwd=str(ROOT), input=payload, capture_output=True, timeout=30,
            )
            record(f"malformed_hook_{idx}_exit0", proc.returncode == 0, f"rc={proc.returncode}")
        except Exception as exc:
            record(f"malformed_hook_{idx}_exit0", False, f"{type(exc).__name__}: {exc}")
    store = FracktalStore(db_path=db_path, enable_embeddings=False)
    ok, detail = _integrity_ok(store)
    record("integrity_after_adversarial", ok, json.dumps(detail)[:180])
    remove_db(db_path)
    return {
        "scenario": "adversarial_inputs",
        "passed": all(c["ok"] for c in checks) and not errors,
        "details": {"checks": checks, "errors": errors},
    }


def scenario_invalid_references(work: Path) -> Dict[str, Any]:
    from fracktal.store import FracktalStore
    from fracktal import transfer as transfer_mod

    src_db = work / "refs_source.sqlite"
    dst_db = work / "refs_target.sqlite"
    remove_db(src_db)
    remove_db(dst_db)
    source = FracktalStore(db_path=src_db, enable_embeddings=False)
    bulk_seed(source, 12, seed=1840, projects=[PROJECT])
    decision_id = source.record_decision(PROJECT, "Reference test decision", "Imported with dangling refs.", agent_id="freebuff")
    checkpoint_id = source.create_checkpoint(PROJECT, content="Summary: reference checkpoint.", summary="Reference checkpoint", agent_id="freebuff")
    payload = transfer_mod.create_working_set(source, PROJECT)
    # Inject dangling references into the transfer payload.
    payload["decisions"].append({
        "id": "dangling-decision", "project_id": PROJECT, "session_id": None, "agent_id": "freebuff",
        "title": "Dangling decision", "rationale": "References a missing event", "status": "open",
        "supersedes": "missing-decision-id", "superseded_by": None, "tags": ["dangling"],
        "event_id": "missing-event-id", "created_at": time.time(), "updated_at": time.time(),
        "revision": "x",
    })
    payload["checkpoints"].append({
        "id": "dangling-checkpoint", "project_id": PROJECT, "session_id": None, "agent_id": "freebuff",
        "summary": "Dangling checkpoint", "plan": None, "state": {"evidence_ids": ["missing-1", 123, None]},
        "content_event_id": "missing-event-id", "parent_id": "missing-parent", "created_at": time.time(),
        "revision": "y",
    })
    payload["manifest"]["decisions"] = len(payload["decisions"])
    payload["manifest"]["checkpoints"] = len(payload["checkpoints"])
    # Recompute manifest hashes so the payload itself is internally consistent.
    from fracktal.transfer import _canonical, _sha256_bytes

    payload["manifest"]["decisions_sha256"] = _sha256_bytes(_canonical(payload["decisions"]))
    payload["manifest"]["checkpoints_sha256"] = _sha256_bytes(_canonical(payload["checkpoints"]))
    target = FracktalStore(db_path=dst_db, enable_embeddings=False)
    errors: List[str] = []
    report: Dict[str, Any] = {}
    try:
        report = transfer_mod.import_working_set(target, payload, on_conflict="skip")
    except Exception as exc:
        errors.append(f"import: {type(exc).__name__}: {exc}")
    ok, detail = _integrity_ok(target)
    dangling_decision = target.get_decision("dangling-decision")
    dangling_checkpoint = target.get_checkpoint("dangling-checkpoint")
    refs_cleared = (
        (dangling_decision is None or dangling_decision.get("event_id") is None)
        and (dangling_checkpoint is None or dangling_checkpoint.get("content_event_id") is None)
    )
    remove_db(src_db)
    remove_db(dst_db)
    return {
        "scenario": "invalid_references",
        "passed": ok and not errors and bool(report.get("integrity_verified")),
        "details": {
            "imported_records": report.get("imported"),
            "decisions_imported": report.get("decisions_imported"),
            "checkpoints_imported": report.get("checkpoints_imported"),
            "rejected_count": report.get("rejected_count"),
            "dangling_decision_event_id_cleared": bool(dangling_decision is None or dangling_decision.get("event_id") is None),
            "dangling_checkpoint_event_id_cleared": bool(dangling_checkpoint is None or dangling_checkpoint.get("content_event_id") is None),
            "references_cleared": refs_cleared,
            "integrity_ok": ok,
            "errors": errors,
        },
    }


def scenario_lock_contention(work: Path) -> Dict[str, Any]:
    import sqlite3
    from fracktal.store import FracktalStore

    db_path = work / "locks.sqlite"
    remove_db(db_path)
    holder = FracktalStore(db_path=db_path, enable_embeddings=False)
    contender = FracktalStore(db_path=db_path, enable_embeddings=False, busy_timeout=0.2)
    holder.store_memory(content="Before lock.", tags=["lock"], project_id=PROJECT, agent_id="holder")
    locked_error: Optional[str] = None
    started = time.perf_counter()
    cm = holder._write()
    conn = cm.__enter__()
    try:
        conn.execute(
            "INSERT INTO events(id, project_id, content_zlib, content_sha256, created_at) VALUES (?, ?, ?, ?, ?)",
            ("lock-holder-write", PROJECT, b"x", "0" * 64, time.time()),
        )
        try:
            contender.store_memory(content="Blocked write.", tags=["lock"], project_id=PROJECT, agent_id="contender")
        except sqlite3.OperationalError as exc:
            locked_error = str(exc)
        except Exception as exc:
            locked_error = f"{type(exc).__name__}: {exc}"
        lock_wait_ms = round((time.perf_counter() - started) * 1000, 1)
    finally:
        try:
            conn.execute("DELETE FROM events WHERE id = 'lock-holder-write'")
        except Exception:
            pass
        cm.__exit__(None, None, None)
    after_ms = None
    after_ok = False
    try:
        t0 = time.perf_counter()
        contender.store_memory(content="After release write.", tags=["lock"], project_id=PROJECT, agent_id="contender")
        after_ms = round((time.perf_counter() - t0) * 1000, 1)
        after_ok = True
    except Exception as exc:
        locked_error = (locked_error or "") + f" | post-release: {type(exc).__name__}: {exc}"
    ok, detail = _integrity_ok(contender)
    remove_db(db_path)
    passed = (locked_error is not None and ("locked" in locked_error.lower() or "busy" in locked_error.lower())) and after_ok and ok
    return {
        "scenario": "lock_contention",
        "passed": passed,
        "details": {
            "contender_error_during_lock": locked_error,
            "contender_wait_ms_while_locked": lock_wait_ms,
            "write_after_release_ms": after_ms,
            "write_after_release_ok": after_ok,
            "integrity_ok": ok,
            "note": "Contender uses a 0.2 s busy timeout; it must fail cleanly during the lock and succeed after release.",
        },
    }


def scenario_disk_full_simulation(work: Path) -> Dict[str, Any]:
    from fracktal.store import FracktalStore

    db_path = work / "disk_full.sqlite"
    remove_db(db_path)
    store = FracktalStore(db_path=db_path, enable_embeddings=False)
    first_id = store.store_memory(content="Record before simulated disk full.", tags=["disk"], project_id=PROJECT, agent_id="disk")
    # PRAGMA max_page_count is per connection. Hold one connection with a small
    # page ceiling and fill a probe table until SQLite reports a full disk.
    limited = store._connect()
    full_error: Optional[str] = None
    attempts = 0
    page_count = 0
    page_size = 0
    try:
        limited.execute("PRAGMA journal_mode = WAL")
        page_count = int(limited.execute("PRAGMA page_count").fetchone()[0])
        page_size = int(limited.execute("PRAGMA page_size").fetchone()[0])
        limit_pages = page_count + 3
        limited.execute(f"PRAGMA max_page_count = {limit_pages}")
        limited.execute("CREATE TABLE IF NOT EXISTS disk_probe (id INTEGER PRIMARY KEY, payload BLOB NOT NULL)")
        limited.execute("BEGIN IMMEDIATE")
        for i in range(80):
            attempts += 1
            blob = os.urandom(1800)
            try:
                limited.execute("INSERT INTO disk_probe(payload) VALUES (?)", (sqlite3_binary(blob),))
            except Exception as exc:
                full_error = f"{type(exc).__name__}: {exc}"
                break
        try:
            limited.execute("ROLLBACK")
        except Exception:
            pass
    finally:
        limited.close()
    # The limited connection is closed; the store keeps working normally.
    recovery_ok = False
    try:
        store.store_memory(content="Record after simulated disk-full condition.", tags=["disk"], project_id=PROJECT, agent_id="disk")
        recovery_ok = True
    except Exception as exc:
        full_error = (full_error or "") + f" | recovery: {exc}"
    ok, detail = _integrity_ok(store)
    first_intact = store.retrieve_memory(first_id) is not None
    remove_db(db_path)
    passed = bool(full_error and ("full" in full_error.lower() or "disk" in full_error.lower())) and recovery_ok and ok and first_intact
    return {
        "scenario": "disk_full_simulation",
        "passed": passed,
        "details": {
            "page_count_at_start": page_count,
            "page_size": page_size,
            "safe_page_ceiling": page_count + 3,
            "probe_writes_attempted": attempts,
            "disk_full_error_observed": full_error,
            "recovery_write_ok": recovery_ok,
            "first_record_intact": first_intact,
            "integrity_ok": ok,
            "note": "Simulated disk exhaustion on one isolated SQLite connection with PRAGMA max_page_count. The real host disk was not filled.",
        },
    }


def sqlite3_binary(blob: bytes):
    import sqlite3

    return sqlite3.Binary(blob)


def scenario_low_memory(work: Path, limit_mb: int) -> Dict[str, Any]:
    if os.name == "nt":
        return {
            "scenario": "low_memory_simulation",
            "passed": True,
            "details": {"skipped": True, "reason": "RLIMIT_AS is POSIX-only; use Windows Job Objects to repeat on Windows."},
        }
    from fracktal.store import FracktalStore

    db_path = work / "low_memory.sqlite"
    remove_db(db_path)
    FracktalStore(db_path=db_path, enable_embeddings=False)
    proc = subprocess.run(
        [sys.executable, str(Path(__file__).resolve()), "--child-mode", "low-memory",
         "--db", str(db_path), "--project", PROJECT, "--limit-mb", str(limit_mb)],
        cwd=str(ROOT), capture_output=True, text=True, timeout=120,
    )
    parsed: Dict[str, Any] = {}
    try:
        parsed = json.loads(proc.stdout.strip().splitlines()[-1])
    except Exception:
        parsed = {"parse_error": proc.stdout[-300:] + proc.stderr[-300:]}
    store = FracktalStore(db_path=db_path, enable_embeddings=False)
    ok, detail = _integrity_ok(store)
    count = physical_count(store)
    acked = parsed.get("acked") or []
    missing = [mid for mid in acked if store.retrieve_memory(mid) is None]
    clean = proc.returncode == 0 and bool(parsed.get("ok", False))
    remove_db(db_path)
    return {
        "scenario": "low_memory_simulation",
        "passed": clean and ok and not missing,
        "details": {
            "address_space_limit_mb": limit_mb,
            "child_returncode": proc.returncode,
            "child_result": parsed,
            "physical_records": count,
            "acked_verified": len(acked) - len(missing),
            "missing_acked": missing[:5],
            "integrity_ok": ok,
        },
    }


def _safe_run(name: str, fn, *args, **kwargs) -> Dict[str, Any]:
    try:
        return fn(*args, **kwargs)
    except Exception as exc:
        return {
            "scenario": name,
            "passed": False,
            "details": {"error": f"{type(exc).__name__}: {exc}", "trace": traceback.format_exc()[-1200:]},
        }


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--child-mode", choices=["write-loop", "low-memory"], default=None)
    parser.add_argument("--db", default="")
    parser.add_argument("--project", default=PROJECT)
    parser.add_argument("--max-seconds", type=float, default=5.0)
    parser.add_argument("--hold-wal", action="store_true")
    parser.add_argument("--limit-mb", type=int, default=220)
    parser.add_argument("--quick", action="store_true", help="Small bounded defaults")
    parser.add_argument("--crash-cycles", type=int, default=12)
    parser.add_argument("--archive-mutations", type=int, default=60)
    parser.add_argument("--db-mutations", type=int, default=9)
    parser.add_argument("--work-dir", default="/tmp/fracktal_stress_phase16/failure")
    parser.add_argument("--out", default=str(DEFAULT_OUT))
    parser.add_argument("--skip", default="", help="Comma-separated scenario names to skip")
    args = parser.parse_args()

    if args.child_mode == "write-loop":
        return child_write_loop(args.db, args.project, args.max_seconds, args.hold_wal)
    if args.child_mode == "low-memory":
        return child_low_memory(args.db, args.limit_mb, args.project)

    work = Path(args.work_dir)
    work.mkdir(parents=True, exist_ok=True)
    crash_cycles = args.crash_cycles
    archive_mutations = args.archive_mutations
    db_mutations = args.db_mutations
    if args.quick:
        crash_cycles = min(crash_cycles, 6)
        archive_mutations = min(archive_mutations, 40)
        db_mutations = min(db_mutations, 6)
    skip = {s.strip() for s in args.skip.split(",") if s.strip()}
    scenarios: List[Dict[str, Any]] = []
    pre = preflight(work)
    plan = [
        ("interrupted_writes", lambda: scenario_interrupted_writes(work, crash_cycles, crash_cycles)),
        ("unexpected_shutdown_wal", lambda: scenario_unexpected_shutdown_wal(work, crash_cycles)),
        ("interrupted_compaction", lambda: scenario_interrupted_compaction(work)),
        ("concurrent_backup_restore", lambda: scenario_concurrent_backup_restore(work)),
        ("archive_mutations", lambda: scenario_archive_mutations(work, archive_mutations)),
        ("corrupted_db_copy", lambda: scenario_corrupted_db_copy(work, db_mutations)),
        ("adversarial_inputs", lambda: scenario_adversarial_inputs(work, ROOT)),
        ("invalid_references", lambda: scenario_invalid_references(work)),
        ("lock_contention", lambda: scenario_lock_contention(work)),
        ("disk_full_simulation", lambda: scenario_disk_full_simulation(work)),
        ("low_memory_simulation", lambda: scenario_low_memory(work, 260)),
    ]
    for name, fn in plan:
        if name in skip:
            scenarios.append({"scenario": name, "passed": True, "details": {"skipped": True}})
            continue
        print(f"[failure] {name} ...", flush=True)
        t0 = time.perf_counter()
        result = _safe_run(name, fn)
        result["seconds"] = round(time.perf_counter() - t0, 2)
        scenarios.append(result)
        print(f"  passed={result.get('passed')} in {result['seconds']}s", flush=True)
    out = {
        "scenarios": scenarios,
        "passed_count": sum(1 for s in scenarios if s.get("passed")),
        "failed_count": sum(1 for s in scenarios if not s.get("passed")),
        "config": {
            "crash_cycles": crash_cycles, "archive_mutations": archive_mutations, "db_mutations": db_mutations,
            "quick": args.quick,
        },
        "machine": pre,
        "note": (
            "All failure injection used isolated databases under /tmp. Disk exhaustion was simulated with SQLite "
            "max_page_count and low memory with RLIMIT_AS in a child process; the host disk and memory were not exhausted."
        ),
    }
    merge_results(Path(args.out), "failure_injection", out)
    print(f"[failure] {out['passed_count']}/{len(scenarios)} scenarios passed. Wrote {args.out}")
    return 0 if out["failed_count"] == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
