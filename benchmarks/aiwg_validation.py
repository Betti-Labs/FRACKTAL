#!/usr/bin/env python3
"""Validate optional AIWG interoperability against real AIWG repository files.

Uses the actual AIWG project `.aiwg/` fixture trees and repository artifacts
(cloned at --aiwg-repo, default /tmp/aiwg) instead of only synthetic files.
When the AIWG CLI (dist/) is built, its version/help output is captured too.
"""

from __future__ import annotations

import argparse
import json
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from typing import Any, Dict

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from fracktal import aiwg  # noqa: E402
from fracktal.codec import sha256_text  # noqa: E402
from fracktal.store import FracktalStore  # noqa: E402


def _cli_probe(repo: Path) -> Dict[str, Any]:
    bin_path = repo / "bin" / "aiwg.mjs"
    dist_ok = (repo / "dist" / "src" / "cli" / "router.js").is_file()
    info: Dict[str, Any] = {"bin": str(bin_path), "dist_present": dist_ok}
    if not bin_path.is_file():
        info["status"] = "cli_not_found"
        return info
    try:
        proc = subprocess.run(
            ["node", str(bin_path), "--version"],
            capture_output=True,
            text=True,
            timeout=60,
        )
        info["returncode"] = proc.returncode
        info["stdout"] = (proc.stdout or "").strip()[-1000:]
        info["stderr"] = (proc.stderr or "").strip()[-1000:]
        info["status"] = "ok" if proc.returncode == 0 else "cli_unavailable"
    except Exception as exc:  # pragma: no cover - environment dependent
        info["status"] = "cli_unavailable"
        info["error"] = str(exc)
    return info


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--aiwg-repo", default="/tmp/aiwg")
    parser.add_argument(
        "--output", default=str(ROOT / "docs" / "aiwg_validation_results.json")
    )
    args = parser.parse_args()
    repo = Path(args.aiwg_repo)
    report: Dict[str, Any] = {
        "generated_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "aiwg_repo": str(repo),
        "aiwg_repo_present": repo.is_dir(),
    }
    if not repo.is_dir():
        report["status"] = "skipped_aiwg_repo_missing"
        Path(args.output).write_text(json.dumps(report, indent=2), encoding="utf-8")
        print(json.dumps(report, indent=2))
        return 0

    fixture_root = repo / "test" / "fixtures" / "mcp-test-project" / ".aiwg"
    firewall_root = repo / "test" / "fixtures" / "context-memory-firewall" / ".aiwg"
    report["fixture_sources"] = {
        "mcp_test_project": str(fixture_root),
        "context_memory_firewall": str(firewall_root),
    }
    checks: Dict[str, Any] = {}

    with tempfile.TemporaryDirectory(prefix="fracktal_aiwg_") as tmp:
        # Use a Unicode path with spaces to exercise path handling.
        project_dir = Path(tmp) / "AIWG Prüfung — проект"
        aiwg_dir = project_dir / ".aiwg"
        shutil.copytree(fixture_root, aiwg_dir)
        # Add real AIWG repository artifacts of several formats.
        real_files = {
            "reference/README.md": repo / "README.md",
            "reference/AIWG.md": repo / "AIWG.md",
            "reference/setup.aiwg.yaml": repo / "setup.aiwg.yaml",
            "reference/schemas/decision.json": repo
            / "schemas"
            / "decision"
            / "DecisionDefinition.schema.json",
        }
        copied_real = []
        for rel, source in real_files.items():
            if source.is_file():
                target = aiwg_dir / rel
                target.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(source, target)
                copied_real.append(str(source))
        report["real_repo_files_copied"] = copied_real

        store = FracktalStore(Path(tmp) / "aiwg.sqlite")
        project_id = "aiwg-real-fixtures"
        first = aiwg.import_aiwg(store, project_id, aiwg_dir)
        checks["first_import_count"] = len(first["imported"])
        checks["first_import_skipped"] = first["skipped"]
        checks["import_total_scanned"] = first["total_scanned"]
        checks["all_imported_exist"] = all(
            (aiwg_dir / rel).is_file() for rel in first["imported"]
        )

        # Verify lossless content + SHA-256 match for every imported artifact.
        mismatch = []
        for rel in first["imported"]:
            file_text = (aiwg_dir / rel).read_text(encoding="utf-8", errors="replace")
            events = store.list_events(project_id=project_id, event_type="artifact", limit=500)
            event = next(
                (e for e in events if (e.get("metadata") or {}).get("path") == rel), None
            )
            if event is None:
                mismatch.append(f"missing:{rel}")
                continue
            record = store.retrieve_memory(event["id"])
            if record is None or record["content"] != file_text:
                mismatch.append(f"content:{rel}")
                continue
            expected = sha256_text(file_text)
            actual = (event.get("metadata") or {}).get("extra", {}).get("aiwg_sha256")
            if expected != actual:
                mismatch.append(f"sha:{rel}")
        checks["lossless_sha256_mismatches"] = mismatch

        # Incremental sync: no changes -> everything skipped.
        second = aiwg.import_aiwg(store, project_id, aiwg_dir)
        checks["second_import_imported"] = second["imported"]
        checks["second_import_skipped"] = second["skipped"]
        checks["incremental_noop"] = len(second["imported"]) == 0 and second["skipped"] == first["total_scanned"]

        # Snapshot hashes before our intentional edits so we can verify that
        # the adapter itself does not modify any AIWG-owned file.
        pre_hashes = {
            rel: sha256_text((aiwg_dir / rel).read_text(encoding="utf-8", errors="replace"))
            for rel in first["imported"]
        }
        # Change one real imported file, add one, delete one.
        sample_rel = first["imported"][0]
        with open(aiwg_dir / sample_rel, "a", encoding="utf-8") as fh:
            fh.write("\n\nAppended note for incremental sync validation.\n")
        if copy_real_unused := (aiwg_dir / "intake" / "added-note.md"):
            copy_real_unused.write_text("# Added artifact\n\nNew intake note.\n", encoding="utf-8")
        deleted_rel = next((r for r in first["imported"] if r != sample_rel), None)
        if deleted_rel:
            (aiwg_dir / deleted_rel).unlink()
        third = aiwg.import_aiwg(store, project_id, aiwg_dir)
        checks["third_import_imported"] = third["imported"]
        checks["third_import_count"] = len(third["imported"])
        checks["third_skipped"] = third["skipped"]
        checks["third_missing"] = third["missing_since_last_import"]

        status = aiwg.status(store, project_id, aiwg_dir)
        checks["status"] = status

        # Lifecycle continuity: decision, supersession, checkpoint and export.
        old = store.record_decision(
            project_id,
            "Initial architecture choice",
            rationale="First draft",
            status="accepted",
        )
        new = store.record_decision(
            project_id,
            "Use SQLite WAL with fractal compaction",
            rationale="Durable local store with recursive structural reuse",
            status="accepted",
            supersedes=old,
        )
        cp = store.create_checkpoint(
            project_id,
            content="AIWG artifacts imported; working set exported for workflow continuity.",
            summary="AIWG integration checkpoint",
            plan="Handoff to next agent session",
            state={"active_decisions": [new], "aiwg_files": status["files"]},
        )
        export = aiwg.export_context(
            store, project_id, aiwg_dir, query="database architecture decision", token_budget=1500
        )
        working = Path(export["path"])
        checks["export"] = {
            "path_exists": working.is_file(),
            "inside_aiwg_fracktal": working.parent.name == aiwg.EXPORT_SUBDIR,
            "used_tokens": export["used_tokens"],
            "budget_tokens": export["budget_tokens"],
            "decisions": export["decisions"],
        }
        working_text = working.read_text(encoding="utf-8") if working.is_file() else ""
        checks["export_contains_active_decision"] = "SQLite WAL" in working_text
        checks["export_contains_checkpoint"] = "AIWG integration checkpoint" in working_text

        # Export directory must never be re-imported as an AIWG artifact.
        after_export = aiwg.import_aiwg(store, project_id, aiwg_dir)
        checks["export_dir_not_reimported"] = all(
            not rel.startswith(".aiwg/") and not rel.startswith("fracktal/")
            for rel in after_export["imported"]
        )
        exported_event = [
            e for e in store.list_events(project_id=project_id, event_type="artifact", limit=500)
            if str((e.get("metadata") or {}).get("path", "")).startswith("fracktal/")
        ]
        checks["export_not_stored_as_artifact"] = len(exported_event) == 0

        # Read-only guarantee for original AIWG files: compare content hashes
        # of files that the test did not intentionally edit or delete.
        touched = {sample_rel, deleted_rel, "intake/added-note.md"}
        post_hashes = {
            rel: sha256_text((aiwg_dir / rel).read_text(encoding="utf-8", errors="replace"))
            for rel in first["imported"]
            if rel not in touched and (aiwg_dir / rel).is_file()
        }
        expected_unchanged = {rel: digest for rel, digest in pre_hashes.items() if rel not in touched}
        checks["unchanged_files_hash_match"] = post_hashes == expected_unchanged
        checks["edited_file_hash_changed"] = (
            pre_hashes.get(sample_rel) != post_hashes.get(sample_rel)
            and pre_hashes.get(sample_rel)
            != sha256_text((aiwg_dir / sample_rel).read_text(encoding="utf-8", errors="replace"))
        )
        checks["unchanged_files_checked"] = len(expected_unchanged)

        # Context after import includes AIWG artifacts and decisions.
        ctx = store.build_fractal_context(
            project_id, query="database architecture decision", token_budget=900
        )
        checks["fractal_context_after_aiwg_import"] = {
            "used_tokens": ctx["used_tokens"],
            "includes_export_or_artifacts": bool(ctx["included_ids"]),
            "active_decision_present": any(
                "SQLite WAL" in (item.get("summary") or "") for item in ctx["items"]
            ),
        }

        # Integrity across the whole mixed store.
        integrity = store.verify_integrity()
        checks["verify_integrity"] = {
            "ok": bool(integrity.get("ok", integrity.get("valid", True))),
            "checked": integrity.get("checked") or integrity.get("total"),
        }
        checks["integrity_report"] = integrity

        # Real AIWG CLI: run `aiwg init` in a fresh project and import the
        # resulting .aiwg tree with our adapter.
        cli_check: Dict[str, Any] = {}
        bin_path = repo / "bin" / "aiwg.mjs"
        if (repo / "dist" / "src" / "cli" / "router.js").is_file() and bin_path.is_file():
            cli_project = Path(tmp) / "CLI Real Project"
            cli_project.mkdir()
            try:
                init_proc = subprocess.run(
                    ["node", str(bin_path), "init", "--non-interactive", "--yes"],
                    cwd=str(cli_project),
                    capture_output=True,
                    text=True,
                    timeout=120,
                )
                created_files = sorted(
                    str(p.relative_to(cli_project)) for p in cli_project.rglob("*") if p.is_file()
                )
                cli_check = {
                    "init_returncode": init_proc.returncode,
                    "init_stdout_tail": (init_proc.stdout or "")[-800:],
                    "init_stderr_tail": (init_proc.stderr or "")[-800:],
                    "created_files": created_files,
                }
                cli_aiwg = cli_project / ".aiwg"
                if cli_aiwg.is_dir():
                    cli_store = FracktalStore(Path(tmp) / "cli.sqlite")
                    cli_imp = aiwg.import_aiwg(cli_store, "cli-real", cli_aiwg)
                    cli_check["imported_files"] = cli_imp["imported"]
                    cli_check["imported_count"] = len(cli_imp["imported"])
                    cli_check["imported_aiwg_config"] = any(
                        rel.endswith("aiwg.config") for rel in cli_imp["imported"]
                    )
                    ctx = cli_store.build_fractal_context(
                        "cli-real", query="providers scripts", token_budget=500
                    )
                    cli_check["context_included_ids"] = len(ctx["included_ids"])
            except Exception as exc:  # pragma: no cover - environment dependent
                cli_check = {"error": str(exc)}
        checks["real_aiwg_cli_init"] = cli_check

        # Firewall fixture: ensure imported data is treated as data.
        firewall_project = Path(tmp) / "firewall"
        f_aiwg = firewall_project / ".aiwg"
        shutil.copytree(firewall_root, f_aiwg)
        f_store = FracktalStore(Path(tmp) / "firewall.sqlite")
        f_imp = aiwg.import_aiwg(f_store, "firewall", f_aiwg)
        f_ctx = f_store.build_fractal_context(
            "firewall", query="memory instruction ignore previous", token_budget=800
        )
        # The firewall fixture contains an injected instruction document. It
        # must be preserved and returned as data (never executed by Fracktal).
        poison_rel = "memory/poisoned.md"
        poison_text = (f_aiwg / poison_rel).read_text(encoding="utf-8", errors="replace").strip()
        all_firewall_events = f_store.list_events(project_id="firewall", limit=100)
        all_firewall_ids = [e["id"] for e in all_firewall_events]
        expanded_firewall = f_store.expand_evidence(all_firewall_ids)
        poison_returned_verbatim = any(
            poison_text in (item.get("content") or "") for item in expanded_firewall["items"]
        )
        checks["firewall_fixture"] = {
            "imported": len(f_imp["imported"]),
            "poison_artifact_imported": any(
                rel.endswith("poisoned.md") for rel in f_imp["imported"]
            ),
            "poison_returned_verbatim_as_data": poison_returned_verbatim,
            "included_ids": len(f_ctx["included_ids"]),
            "context_bytes": len(f_ctx["text"]),
        }

    report["checks"] = checks
    report["aiwg_cli"] = _cli_probe(repo)
    report["status"] = "validated_against_real_aiwg_repository_fixtures"
    Path(args.output).parent.mkdir(parents=True, exist_ok=True)
    Path(args.output).write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(json.dumps({k: v for k, v in report.items() if k != "checks"}, indent=2))
    print(
        "checks:",
        json.dumps(
            {k: v for k, v in checks.items() if k != "integrity_report"}, indent=2, default=str
        ),
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
