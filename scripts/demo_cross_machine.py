#!/usr/bin/env python3
"""Cross-machine continuity demonstration (simulated two-node local demo, Phase 16 format v2).

IMPORTANT: This runs two completely independent SQLite stores on this Linux
qualification VM (store A and store B). It demonstrates the real export,
authenticated transfer file, import, integrity checks and conflict handling,
but it is NOT evidence of physical CyberGeek <-> KAMRUI execution. Physical
qualification requires running the scripts on those machines.

Usage: python scripts/demo_cross_machine.py [--out docs/beta/cross_machine_demo.json]
"""

from __future__ import annotations

import argparse
import hashlib
import json
import shutil
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from fracktal import intelligence, transfer  # noqa: E402
from fracktal.session import end_session  # noqa: E402
from fracktal.store import FracktalStore  # noqa: E402

PROJECT = "fracktal-demo"
DEMO_PASSPHRASE = "fracktal-phase15-demo-passphrase"  # demo only; never use in production


def record_hashes(store: FracktalStore) -> dict[str, str]:
    """Content hashes of every stored memory on a node, by record id."""
    records = store.export_memories(project_id=PROJECT)["records"]
    return {r["id"]: hashlib.sha256(r["content"].encode("utf-8")).hexdigest() for r in records}


def count(store: FracktalStore) -> int:
    return len(store.export_memories(project_id=PROJECT)["records"])


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--out", default=str(ROOT / "docs" / "beta" / "cross_machine_demo.json"))
    args = parser.parse_args()
    out_path = Path(args.out)
    artifacts = out_path.parent / "cross_machine_demo_artifacts"
    if artifacts.exists():
        shutil.rmtree(artifacts)
    artifacts.mkdir(parents=True)

    a_db = artifacts / "machine_a.sqlite"
    b_db = artifacts / "machine_b.sqlite"
    store_a = FracktalStore(db_path=a_db, enable_embeddings=False)
    store_b = FracktalStore(db_path=b_db, enable_embeddings=False)
    steps: list[dict] = []
    started = time.time()

    def step(name: str, ok: bool, detail: dict) -> None:
        steps.append({"step": name, "ok": bool(ok), "detail": detail})
        print(("[PASS] " if ok else "[FAIL] ") + name, detail.get("summary", ""))

    # 1-2. Create project memory on simulated machine A: tasks, decisions, failures, checkpoint.
    m1 = store_a.store_memory(
        "Constraint: the local memory database must never bind to a public network interface. Desktop uses loopback with a per-run token.",
        project_id=PROJECT, session_id="cyber-session-1", agent_id="freebuff",
        summary="Constraint: loopback-only local memory", memory_type="constraint", tags=["security", "verified"], importance=0.94,
    )
    m2 = store_a.store_memory(
        "Task: finish the Memory Atlas label collision pass and then run browser screenshots.",
        project_id=PROJECT, session_id="cyber-session-1", agent_id="freebuff",
        summary="Task: Atlas labels and screenshots", memory_type="plan", tags=["phase15", "task"], importance=0.8,
    )
    m3 = store_a.store_memory(
        "Failed approach: automatic database sync daemon over LAN. Rejected because it is unsafe without explicit permissions and conflict handling.",
        project_id=PROJECT, session_id="cyber-session-1", agent_id="codex",
        summary="Failed approach: unsafe LAN auto-sync", memory_type="failed_approach", tags=["sync", "security"], importance=0.86,
    )
    m4 = store_a.store_memory(
        "Verified discovery: encryption envelope rejects wrong passphrase and tampered ciphertext before any write occurs.",
        project_id=PROJECT, session_id="cyber-session-1", agent_id="codex",
        summary="Discovery: transfer tamper rejection verified", memory_type="verified_fact", tags=["transfer", "verified"], importance=0.88,
    )
    d1 = store_a.record_decision(PROJECT, "Use explicit user-controlled encrypted working-set transfer", "No unauthenticated memory server and no automatic DB sync.", status="accepted", session_id="cyber-session-1", agent_id="freebuff")
    c1 = store_a.create_checkpoint(
        PROJECT,
        "Summary: Working set prepared on machine A.\nOpen tasks:\n- Move working set to machine B\n- Record new progress on B\nVerification: 157 tests passed; transfer smoke tests passed.",
        summary="Working set prepared on machine A",
        plan="1. Export working set\n2. Import on machine B\n3. Record new progress on B\n4. Transfer back to A",
        session_id="cyber-session-1", agent_id="freebuff",
        state={"open_tasks": ["Move working set to machine B", "Record new progress on B"], "next_action": "Import on machine B", "verification": "157 tests passed"},
    )
    a_hashes_1 = record_hashes(store_a)
    step("1-2_create_memory_tasks_decisions_failures_checkpoint_on_A", len(a_hashes_1) >= 4 and len(store_a.list_decisions(PROJECT)) == 1 and len(store_a.list_checkpoints(PROJECT)) == 1, {
        "summary": f"{len(a_hashes_1)} records (4 memories plus decision/checkpoint evidence events), 1 decision, 1 checkpoint created on store A",
        "project_id": PROJECT, "records": len(a_hashes_1), "record_hashes": a_hashes_1,
        "checkpoint_id": c1, "source": "simulated machine A (CyberGeek role)",
    })

    # 3-4. Export encrypted working set from A and inspect the transfer archive.
    bundle_ab = artifacts / "a_to_b.transfer.json"
    env_ab = transfer.export_to_file(store_a, PROJECT, bundle_ab, passphrase=DEMO_PASSPHRASE, machine="simulated-cybergeek-A")
    info_ab = transfer.inspect_transfer(str(bundle_ab), passphrase=DEMO_PASSPHRASE)
    step("3-4_export_A_and_inspect_archive", info_ab["valid"] and info_ab["encrypted"] and info_ab["counts"]["records"] == len(a_hashes_1), {
        "summary": "Encrypted transfer archive exported and inspected; manifest verified",
        "archive": str(bundle_ab), "bytes": bundle_ab.stat().st_size, "encrypted": env_ab["encrypted"],
        "integrity": env_ab.get("integrity", {}), "counts": info_ab["counts"], "valid": info_ab["valid"],
    })

    # 5-6. Import independently on B and restore the working set preview.
    b_empty = count(store_b)
    payload_ab = transfer.open_envelope(json.loads(bundle_ab.read_text(encoding="utf-8")), passphrase=DEMO_PASSPHRASE)
    report_ab = transfer.import_working_set(store_b, payload_ab, on_conflict="skip")
    a_hashes_now = record_hashes(store_a)
    b_hashes_1 = record_hashes(store_b)
    preview_b = intelligence.preview_restore(store_b, c1)
    step("5-6_import_on_B_restore_preview", report_ab["imported"] == len(a_hashes_1) and report_ab["integrity_verified"] and preview_b["is_latest"] and count(store_b) == len(a_hashes_1), {
        "summary": "Working set imported independently on store B; checkpoint preview available",
        "before_records": b_empty, "imported": report_ab["imported"], "decisions_imported": report_ab["decisions_imported"],
        "checkpoints_imported": report_ab["checkpoints_imported"], "duplicates_skipped": report_ab["duplicates_skipped"],
        "integrity_verified": report_ab["integrity_verified"], "preview": {
            "checkpoint": preview_b["checkpoint"]["summary"], "is_latest": preview_b["is_latest"],
            "records_after_count": preview_b["records_after"]["count"],
        },
    })

    # 7. Verify evidence hashes and project continuity.
    matched = sum(1 for rid, h in a_hashes_now.items() if b_hashes_1.get(rid) == h)
    step("7_verify_evidence_hashes_and_continuity", matched == len(a_hashes_now) and set(b_hashes_1) == set(a_hashes_now), {
        "summary": f"{matched}/{len(a_hashes_now)} evidence hashes match after transfer",
        "a_record_count": len(a_hashes_now), "b_record_count": len(b_hashes_1), "matched_hashes": matched,
        "record_hashes_b": b_hashes_1,
    })

    # Duplicate import is a no-op; interrupted and corrupted archives are rejected.
    dup_report = transfer.import_working_set(store_b, payload_ab, on_conflict="skip")
    truncated = artifacts / "interrupted.transfer.json"
    raw_archive = bundle_ab.read_text(encoding="utf-8")
    truncated.write_text(raw_archive[: max(20, len(raw_archive) // 2)], encoding="utf-8")
    corrupted = artifacts / "corrupted.transfer.json"
    bad_env = json.loads(raw_archive)
    bad_env["ciphertext"] = ("A" if bad_env["ciphertext"][0] != "A" else "B") + bad_env["ciphertext"][1:]
    corrupted.write_text(json.dumps(bad_env), encoding="utf-8")
    checks = {}
    for name, fn in (
        ("duplicate_import", lambda: transfer.import_working_set(store_b, payload_ab, on_conflict="skip")),
        ("interrupted_transfer", lambda: transfer.inspect_transfer(str(truncated), passphrase=DEMO_PASSPHRASE)),
        ("corrupted_archive", lambda: transfer.open_envelope(json.loads(corrupted.read_text(encoding="utf-8")), passphrase=DEMO_PASSPHRASE)),
        ("wrong_passphrase", lambda: transfer.open_envelope(json.loads(raw_archive), passphrase="wrong passphrase")),
    ):
        try:
            res = fn()
            checks[name] = {"raised": False, "result": res if name == "duplicate_import" else "unexpected success"}
        except transfer.TransferError as exc:
            checks[name] = {"raised": True, "error": str(exc)}
    step("7b_reject_duplicate_interrupted_corrupted_wrong_passphrase", (
        checks["duplicate_import"]["raised"] is False
        and checks["duplicate_import"]["result"]["imported"] == 0
        and checks["duplicate_import"]["result"]["duplicates_skipped"] == len(payload_ab["records"])
        and checks["interrupted_transfer"]["raised"]
        and checks["corrupted_archive"]["raised"]
        and checks["wrong_passphrase"]["raised"]
    ), {"summary": "Duplicate import skipped; interrupted, corrupted and wrong-passphrase archives rejected", "checks": checks})

    # 8. Record new progress on B.
    m5 = store_b.store_memory(
        "Progress on machine B: imported the working set, verified all record hashes and inspected the checkpoint preview. Next: exercise conflict handling.",
        project_id=PROJECT, session_id="kamrui-session-1", agent_id="freebuff",
        summary="Progress on B: working set verified", memory_type="verified_fact", tags=["phase15", "progress", "verified"], importance=0.82,
    )
    d2 = store_b.record_decision(PROJECT, "Record progress on machine B before transferring back", "Both machines stay independently usable; every transfer is explicit.", status="accepted", session_id="kamrui-session-1", agent_id="freebuff")
    end = end_session(
        store_b, PROJECT, summary="Checkpoint on B: new progress recorded", session_id="kamrui-session-1", agent_id="freebuff",
        unfinished_tasks=["Transfer updated working set back to A", "Test conflicting updates"],
        modified_files=["fracktal/intelligence.py"], verification="Hashes verified on B", next_action="Transfer back to A",
    )
    b_new_hashes = record_hashes(store_b)
    step("8_record_new_progress_on_B", count(store_b) > len(a_hashes_1) and d2 and end.get("checkpoint_id"), {
        "summary": "New verified progress, decision and checkpoint recorded on store B",
        "records_after_B": len(b_new_hashes), "new_checkpoint_id": end.get("checkpoint_id"),
        "decisions_on_B": len(store_b.list_decisions(PROJECT)), "checkpoints_on_B": len(store_b.list_checkpoints(PROJECT)),
    })

    # 9-10. Transfer updated working set back to A and verify continuity.
    bundle_ba = artifacts / "b_to_a.transfer.json"
    transfer.export_to_file(store_b, PROJECT, bundle_ba, passphrase=DEMO_PASSPHRASE, machine="simulated-kamrui-B")
    payload_ba = transfer.open_envelope(json.loads(bundle_ba.read_text(encoding="utf-8")), passphrase=DEMO_PASSPHRASE)
    report_ba = transfer.import_working_set(store_a, payload_ba, on_conflict="skip")
    a_hashes_2 = record_hashes(store_a)
    new_matches = sum(1 for rid, h in b_new_hashes.items() if a_hashes_2.get(rid) == h)
    step("9-10_transfer_back_to_A_and_verify_continuity", report_ba["imported"] >= 2 and report_ba["conflict_count"] == 0 and new_matches == len(b_new_hashes), {
        "summary": f"Updated working set imported back to A; {new_matches}/{len(b_new_hashes)} hashes now match",
        "imported": report_ba["imported"], "fast_forwarded": report_ba["fast_forwarded"],
        "duplicates_skipped": report_ba["duplicates_skipped"], "conflict_count": report_ba["conflict_count"],
        "decisions_imported": report_ba["decisions_imported"], "checkpoints_imported": report_ba["checkpoints_imported"],
        "matched_hashes_after_return": new_matches, "a_records": len(a_hashes_2), "b_records": len(b_new_hashes),
    })

    # Conflict handling: both sides edit the same record differently.
    store_a.update_memory(m1, content="Constraint: loopback-only local memory. Edited on machine A after the first round trip.", summary="Constraint: loopback-only (edited on A)")
    store_b.update_memory(m1, content="Constraint: loopback-only local memory. Edited on machine B after the first round trip.", summary="Constraint: loopback-only (edited on B)")
    bundle_conflict = artifacts / "b_to_a_conflict.transfer.json"
    transfer.export_to_file(store_b, PROJECT, bundle_conflict, passphrase=DEMO_PASSPHRASE, machine="simulated-kamrui-B")
    conflict_payload = transfer.open_envelope(json.loads(bundle_conflict.read_text(encoding="utf-8")), passphrase=DEMO_PASSPHRASE)
    a_before = len(record_hashes(store_a))
    skip_report = transfer.import_working_set(store_a, conflict_payload, on_conflict="skip")
    a_after_skip = store_a.retrieve_memory(m1)["content"]
    both_report = transfer.import_working_set(store_a, conflict_payload, on_conflict="keep-both")
    a_after_both = len(record_hashes(store_a))
    fail_before = len(record_hashes(store_a))
    fail_error = None
    try:
        transfer.import_working_set(store_a, conflict_payload, on_conflict="fail")
    except transfer.TransferError as exc:
        fail_error = str(exc)
    fail_after = len(record_hashes(store_a))
    step("10_conflict_detection_skip_keep_both_fail", (
        skip_report["conflict_count"] >= 1
        and a_after_skip.endswith("Edited on machine A after the first round trip.")
        and both_report["imported"] >= 1
        and a_after_both > a_before
        and fail_error is not None
        and fail_after == fail_before
    ), {
        "summary": "Conflicting edits detected; skip keeps local A record, keep-both adds a new record, fail aborts before writes",
        "conflict_skip": {"conflicts": skip_report["conflict_count"], "imported": skip_report["imported"], "local_record_kept": a_after_skip.endswith("Edited on machine A after the first round trip.")},
        "keep_both": {"imported": both_report["imported"], "records_before": a_before, "records_after": a_after_both},
        "fail_policy": {"raised": fail_error is not None, "error": fail_error, "records_unchanged": fail_after == fail_before},
    })

    # Final independent usability check: both stores still work and keep their own history.
    preview_a = intelligence.preview_restore(store_a, c1)
    preview_b2 = intelligence.preview_restore(store_b, c1)
    both_independent = (
        count(store_a) > len(a_hashes_1) and count(store_b) > len(a_hashes_1)
        and len(store_a.list_checkpoints(PROJECT)) >= 2
        and len(store_b.list_checkpoints(PROJECT)) >= 2
        and preview_a["is_latest"] is False  # newer checkpoints exist on A
        and preview_b2["is_latest"] is False  # newer checkpoint exists on B
    )
    step("both_machines_continue_independently", both_independent, {
        "summary": "Both independent stores remain usable with their own checkpoints and histories",
        "store_a_records": count(store_a), "store_b_records": count(store_b),
        "store_a_checkpoints": len(store_a.list_checkpoints(PROJECT)),
        "store_b_checkpoints": len(store_b.list_checkpoints(PROJECT)),
    })

    report = {
        "demo_kind": "simulated two-node local demo (two independent SQLite stores on the qualification Linux VM)",
        "physical_machines_used": False,
        "note": (
            "This demonstrates the real transfer, integrity and conflict workflow with two independent databases. "
            "It is NOT physical CyberGeek or KAMRUI execution. Physical results must come from scripts/qualify_cybergeek.ps1 "
            "and scripts/qualify_kamrui.sh on those machines."
        ),
        "started_at": started,
        "finished_at": time.time(),
        "project_id": PROJECT,
        "stores": {"store_a": str(a_db), "store_b": str(b_db)},
        "transfer_format": {
            "format": "fracktal-transfer",
            "version": 2,
            "encryption": "AES-256-GCM (96-bit random nonce, envelope header bound as AAD) with scrypt KDF (n=2^15, r=8, p=1)",
            "legacy_read_support": "version 1 archives (Phase 15 PBKDF2 + HMAC stream) open read-only and are re-exported as version 2",
            "passphrase_used": "demo passphrase (not a secret)",
        },
        "artifacts": {"a_to_b": str(bundle_ab), "b_to_a": str(bundle_ba), "b_to_a_conflict": str(bundle_conflict), "interrupted": str(truncated), "corrupted": str(corrupted)},
        "steps": steps,
        "all_ok": all(s["ok"] for s in steps),
    }
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(report, indent=2), encoding="utf-8")
    print("Wrote", out_path, "all_ok:", report["all_ok"])
    return 0 if report["all_ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
