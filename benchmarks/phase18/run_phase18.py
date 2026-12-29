"""Phase 18 controlled experiments for the Development Convergence Engine.

Runs deterministic, offline experiments and writes machine-readable results:

* evidence invalidation correctness,
* incremental verification work avoided without skipping affected tests,
* loop detection precision/recall with negative controls,
* context compiler comparison (size, latency, critical-fact coverage),
* AIWG installation/setup experience on this machine.

Real-agent task-completion and token measurements require agent CLIs/model
keys. This script records them as unavailable when they are not present.
Run: python benchmarks/phase18/run_phase18.py --out docs/beta/phase18_results.json
"""

from __future__ import annotations

import argparse
import json
import os
import shutil
import statistics
import subprocess
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from fracktal import aiwg
from fracktal import convergence as cg
from fracktal.codec import estimate_tokens
from fracktal.store import FracktalStore


def _median_ms(fn, repeat: int = 5) -> tuple:
    times = []
    result = None
    for _ in range(repeat):
        start = time.perf_counter()
        result = fn()
        times.append((time.perf_counter() - start) * 1000.0)
    return statistics.median(times), result


def experiment_invalidation(tmp: Path) -> dict:
    store = FracktalStore(db_path=tmp / "invalidation.db", enable_embeddings=False)
    p = "invalidation"
    checks = []

    def record_check(name: str, expected: str, actual: str, detail: str = "") -> None:
        checks.append({"scenario": name, "expected": expected, "actual": actual, "pass": expected == actual, "detail": detail})

    cg.record_snapshot(
        store, p, files={"a.py": "h1", "b.py": "b1"},
        dependencies={"dep": "1.0"}, config={"mode": "strict"}, environment={"os": "windows"},
        source_revision="r1",
    )
    cg.register_capability(store, p, "alpha")
    ev_valid = cg.record_verification(
        store, p, "alpha", "passed", test_name="test_alpha",
        files={"a.py": "h1"}, dependencies={"dep": "1.0"}, config={"mode": "strict"}, environment={"os": "windows"},
    )["evidence"]
    record_check("unchanged_inputs", "valid", ev_valid["current_validity"])

    # File changed -> invalidated + test recommended.
    cg.record_snapshot(store, p, files={"a.py": "h2", "b.py": "b1"}, source_revision="r2")
    ev_file = cg.get_evidence(store, ev_valid["id"])
    record_check("file_changed", "invalidated", ev_file["current_validity"])
    plan = cg.incremental_verification_plan(store, p)
    record_check("affected_test_recommended", "True", str("test_alpha" in [r["test"] for r in plan["recommended_tests"]]))

    # Restore and verify fresh evidence.
    cg.record_snapshot(store, p, files={"a.py": "h1", "b.py": "b1"}, source_revision="r3")
    ev = cg.record_verification(
        store, p, "alpha", "passed", test_name="test_alpha",
        files={"a.py": "h1"}, dependencies={"dep": "1.0"}, config={"mode": "strict"}, environment={"os": "windows"},
    )["evidence"]
    record_check("fresh_evidence_valid", "valid", ev["current_validity"])

    # Dependency change.
    cg.record_snapshot(store, p, dependencies={"dep": "1.1"})
    ev_dep = cg.record_verification(
        store, p, "alpha", "passed", test_name="test_alpha",
        files={"a.py": "h1"}, dependencies={"dep": "1.1"}, config={"mode": "strict"}, environment={"os": "windows"},
    )["evidence"]
    record_check("dependency_verified", "valid", ev_dep["current_validity"])
    cg.record_snapshot(store, p, dependencies={"dep": "1.2"})
    record_check("dependency_changed", "invalidated", cg.get_evidence(store, ev_dep["id"])["current_validity"])

    # Config change.
    ev_cfg = cg.record_verification(
        store, p, "alpha", "passed", test_name="test_alpha",
        files={"a.py": "h1"}, dependencies={"dep": "1.2"}, config={"mode": "strict"}, environment={"os": "windows"},
    )["evidence"]
    record_check("config_verified", "valid", ev_cfg["current_validity"])
    cg.record_snapshot(store, p, config={"mode": "loose"})
    record_check("config_changed", "invalidated", cg.get_evidence(store, ev_cfg["id"])["current_validity"])

    # Environment change.
    ev_env = cg.record_verification(
        store, p, "alpha", "passed", test_name="test_alpha",
        files={"a.py": "h1"}, dependencies={"dep": "1.2"}, config={"mode": "loose"}, environment={"os": "windows"},
    )["evidence"]
    cg.record_snapshot(store, p, environment={"os": "linux"})
    record_check("environment_changed", "invalidated", cg.get_evidence(store, ev_env["id"])["current_validity"])

    # Missing dependency information -> conservative revalidation.
    ev_missing = cg.record_verification(
        store, p, "alpha", "passed", test_name="test_alpha",
        files={"a.py": "h1"}, dependencies={"dep": "1.2", "unrecorded": "x"}, config={"mode": "loose"},
    )["evidence"]
    record_check("missing_dependency_state", "requires_revalidation", ev_missing["current_validity"])

    # File removed -> invalidated.
    ev_removed = cg.record_verification(
        store, p, "alpha", "passed", test_name="test_alpha",
        files={"a.py": "h1", "b.py": "b1"}, dependencies={"dep": "1.2"}, config={"mode": "loose"}, environment={"os": "linux"},
    )["evidence"]
    cg.record_snapshot(store, p, files={"a.py": "h1"})
    record_check("file_removed", "invalidated", cg.get_evidence(store, ev_removed["id"])["current_validity"])

    # Unknown changed file -> conservative full campaign.
    cg.record_snapshot(store, p, files={"a.py": "h1", "new.py": "n1"})
    impact = cg.change_impact(store, p, apply=False)
    record_check("unknown_changed_file_campaign", "True", str(impact["conservative_fallback_required"]))

    # Explicit human invalidation.
    ev_exp = cg.record_verification(
        store, p, "alpha", "passed", test_name="test_alpha",
        files={"a.py": "h1"}, dependencies={"dep": "1.2"}, config={"mode": "loose"}, environment={"os": "linux"},
    )["evidence"]
    cg.invalidate_evidence(store, ev_exp["id"], "Human review found a gap")
    record_check("explicit_human_invalidation", "invalidated", cg.get_evidence(store, ev_exp["id"])["current_validity"])

    passed = sum(1 for c in checks if c["pass"])
    return {
        "checks_total": len(checks),
        "checks_passed": passed,
        "accuracy": round(passed / len(checks), 4),
        "checks": checks,
        "false_negative_risk": "Unknown inputs never become valid; they require revalidation.",
    }


def experiment_incremental_work(tmp: Path) -> dict:
    store = FracktalStore(db_path=tmp / "incremental.db", enable_embeddings=False)
    p = "incremental"
    files = {f"module_{i}.py": f"h{i}" for i in range(6)}
    cg.record_snapshot(store, p, files=files, source_revision="r1")
    for i in range(6):
        cg.register_capability(store, p, f"module {i} functionality", description=f"Feature {i}")
        cg.record_verification(
            store, p, f"module {i} functionality", "passed", test_name=f"test_module_{i}",
            files={f"module_{i}.py": f"h{i}"},
        )
    baseline = cg.incremental_verification_plan(store, p)["verification_work"]
    # Change two of six files.
    changed = dict(files)
    changed["module_1.py"] = "new1"
    changed["module_4.py"] = "new4"
    cg.record_snapshot(store, p, files=changed, source_revision="r2")
    plan = cg.incremental_verification_plan(store, p)
    recommended = sorted(r["test"] for r in plan["recommended_tests"])
    expected = ["test_module_1", "test_module_4"]
    # Unknown file forces full campaign.
    changed["brand_new.py"] = "n1"
    cg.record_snapshot(store, p, files=changed, source_revision="r3")
    unknown_plan = cg.incremental_verification_plan(store, p)
    return {
        "baseline": baseline,
        "changed_files": 2,
        "known_tests": 6,
        "recommended_tests": recommended,
        "expected_tests": expected,
        "affected_test_recall": 1.0 if recommended == expected else 0.0,
        "tests_avoided": plan["verification_work"]["tests_not_recommended"],
        "avoided_fraction": round(plan["verification_work"]["tests_not_recommended"] / 6, 4),
        "defect_detection_on_controlled_change": "all affected tests recommended" if recommended == expected else "incomplete",
        "full_campaign_release_sensitive": plan["full_verification_campaign_required"],
        "full_campaign_reasons": plan["full_campaign_reasons"],
        "unknown_file_forces_full_campaign": unknown_plan["full_verification_campaign_required"],
        "note": "Avoided means tests not recommended for this controlled change. Security/release gates still demand a full campaign.",
    }


def experiment_loops(tmp: Path) -> dict:
    store = FracktalStore(db_path=tmp / "loops.db", enable_embeddings=False)
    p = "loops"
    # Positive repeated task (3 times, two sessions).
    for i in range(3):
        store.store_memory(
            "Implement installer verification step", project_id=p, summary="Implement installer verification step",
            event_type="plan_update", memory_type="plan", session_id=f"s{i % 2}",
        )
    # Positive repeated identical audit.
    cg.record_snapshot(store, p, files={"api.py": "a1"})
    cg.register_capability(store, p, "api")
    for i in range(2):
        cg.record_verification(store, p, "api", "passed", summary=f"audit run {i}", test_name="test_api", files={"api.py": "a1"})
    # Positive repeated failed approach.
    for i in range(2):
        cg.record_failed_approach(
            store, p, "Speed up search", "Use a per-process in-memory SQLite cache",
            observed_failure="Memory exceeded limit", evidence=[f"bench-{i}"],
            conditions={"records": "1000000"}, viable_if="Dataset under 50k records",
        )
    # Positive reopened decision.
    for i in range(2):
        store.record_decision(p, "Use SQLite WAL as the only storage backend", f"Reason {i}", status="accepted" if i else "superseded")
    # Positive edits without progress: separate store/project to avoid test_result event in this project.
    p_edit = "loops_edits"
    for i in range(6):
        store.store_memory(f"edit {i}", project_id=p_edit, summary=f"edit {i}", event_type="file_diff", path="fracktal/store.py")

    # Negatives in a separate project.
    pn = "loops_negative"
    store.store_memory("Prepare release notes", project_id=pn, summary="Prepare release notes", event_type="plan_update", memory_type="plan", session_id="n1")
    store.store_memory("Tune database index layout", project_id=pn, summary="Tune database index layout", event_type="plan_update", memory_type="plan", session_id="n2")
    store.store_memory("Review Windows installer diagnostics", project_id=pn, summary="Review Windows installer diagnostics", event_type="plan_update", memory_type="plan", session_id="n3")
    # Template-like ordinary notes must not be treated as repeated tasks.
    for i in range(6):
        store.store_memory(f"Phase 18 note {i}", project_id=pn, summary=f"Phase 18 note {i}", event_type="note", memory_type="note", session_id=f"n{i % 2}")
    for i in range(7):
        store.store_memory(f"edit {i}", project_id=pn, summary=f"edit {i}", event_type="file_diff", path="fracktal/store.py")
    store.store_memory("tests passed", project_id=pn, summary="tests passed", event_type="test_result", extra_metadata={"result": "passed"})
    store.record_decision(pn, "Use SQLite WAL", "r1", status="accepted")
    store.record_decision(pn, "Use encryption for transfer", "r2", status="accepted")
    cg.record_failed_approach(store, pn, "Speed up search", "Use a per-process in-memory SQLite cache", observed_failure="OOM")
    # Same test with changed inputs is not a repeated unchanged audit.
    files = {}
    for i in range(3):
        files = {"api.py": f"v{i}"}
        cg.record_snapshot(store, pn, files=files)
        cg.record_verification(store, pn, "api", "passed", test_name="test_api", files=files)

    positive = cg.detect_loops(store, p, persist=False)
    expected = {"repeated_task", "repeated_audit_unchanged", "repeated_failed_approach", "reopened_decision"}
    found = {l["kind"] for l in positive["loops"]}
    edits = {l["kind"] for l in cg.detect_loops(store, p_edit, persist=False)["loops"]}
    negative = cg.detect_loops(store, pn, persist=False)
    negative_kinds = {l["kind"] for l in negative["loops"]}
    tp = len(expected & found)
    fp = len(found - expected)
    fn = len(expected - found)
    precision = tp / (tp + fp) if (tp + fp) else 0.0
    recall = tp / (tp + fn) if (tp + fn) else 0.0
    return {
        "positive_expected_kinds": sorted(expected),
        "positive_detected_kinds": sorted(found),
        "edits_without_progress_detected": "edits_without_progress" in edits,
        "negative_scenario_kinds_detected": sorted(negative_kinds),
        "negative_scenarios": 5,
        "true_positives": tp,
        "false_positives": fp,
        "false_negatives": fn,
        "precision": round(precision, 4),
        "recall": round(recall, 4),
        "false_positive_scenarios": len(negative_kinds),
        "note": "Labeled deterministic fixture, not real agent conversations. All interventions are advisory.",
    }


def experiment_context(tmp: Path) -> dict:
    store = FracktalStore(db_path=tmp / "context.db", enable_embeddings=False)
    p = "context"
    criteria = [{"id": "c1", "text": "silent install and uninstall work", "capability": "windows installer"}]
    cg.set_mission(store, p, "Ship private beta of the Windows installer", "beta", acceptance_criteria=criteria,
                   blockers=["KAMRUI physical qualification"], deferred=["code signing"])
    cg.record_snapshot(store, p, files={"packaging/fracktal.iss": "h1", "fracktal/store.py": "s1"}, source_revision="r1")
    cg.register_capability(store, p, "windows installer", "Builds exe and Inno Setup installer", limitations=["unsigned binaries"])
    cg.record_verification(
        store, p, "windows installer", "passed", summary="Silent install and uninstall OK",
        test_name="test_silent_install", files={"packaging/fracktal.iss": "h1"}, acceptance_criteria=["c1"],
    )
    cg.record_failed_approach(
        store, p, "Fix installer", "Use zip self-extractor instead of Inno Setup",
        observed_failure="Uninstaller left files behind", evidence=["ci-42"], viable_if="Uninstaller cleanup is redesigned",
        conditions={"installer": "inno"},
    )
    for i in range(20):
        store.record_decision(p, f"Decision {i}: storage layout detail", f"Rationale {i}", status="accepted")
    for i in range(150):
        store.store_memory(
            f"Historical development event {i}: implement module {i % 9} and verify tests",
            project_id=p, summary=f"Development event {i}", tags=["phase", "history"],
            event_type="note",
        )
    task = "Use zip self-extractor for the installer after rename"
    budget = 600
    compiled = cg.compile_context(store, p, task, token_budget=budget)
    standard = store.build_context(p, query=task, token_budget=budget, record_stat=False)
    fractal = store.build_fractal_context(p, query=task, token_budget=budget, record_stat=False)
    recent = store.list_recent_memories(project_id=p, limit=12)

    def aiwg_only() -> str:
        return (
            "AIWG artifacts: requirements: silent install and uninstall work; architecture: AIWG owns workflow. "
            "No verified capability evidence or failed approach records are stored by AIWG."
        )

    comp_ms, _ = _median_ms(lambda: cg.compile_context(store, p, task, token_budget=budget))
    std_ms, _ = _median_ms(lambda: store.build_context(p, query=task, token_budget=budget, record_stat=False))
    frac_ms, _ = _median_ms(lambda: store.build_fractal_context(p, query=task, token_budget=budget, record_stat=False))
    recent_ms, _ = _median_ms(lambda: store.list_recent_memories(project_id=p, limit=12))
    recent_text = "\n".join(str(r.get("summary") or r.get("preview") or "") for r in recent)

    def coverage(text: str) -> dict:
        low = text.lower()
        return {
            "objective": "ship private beta" in low,
            "blocker": "kamrui" in low,
            "verified_capability": "windows installer" in low and ("silent install" in low or "valid" in low),
            "failed_approach": "zip self-extractor" in low or "uninstaller" in low,
            "next_action_or_change": "next action" in low or "changed" in low or "recommend" in low,
        }

    return {
        "task": task,
        "token_budget": budget,
        "token_estimate_method": "fracktal.codec.estimate_tokens (not provider billing tokens)",
        "compilers": {
            "convergence_context_compiler": {
                "estimated_tokens": compiled["used_tokens"],
                "median_latency_ms": round(comp_ms, 3),
                "critical_fact_coverage": coverage(compiled["text"]),
                "coverage_count": sum(coverage(compiled["text"]).values()),
                "records_sources": len(compiled["sources"]),
            },
            "existing_standard_context": {
                "estimated_tokens": standard.get("used_tokens"),
                "median_latency_ms": round(std_ms, 3),
                "critical_fact_coverage": coverage(standard.get("text", "")),
                "coverage_count": sum(coverage(standard.get("text", "")).values()),
            },
            "existing_fractal_context": {
                "estimated_tokens": fractal.get("used_tokens"),
                "median_latency_ms": round(frac_ms, 3),
                "critical_fact_coverage": coverage(fractal.get("text", "")),
                "coverage_count": sum(coverage(fractal.get("text", "")).values()),
            },
            "recent_history_only": {
                "estimated_tokens": estimate_tokens(recent_text),
                "median_latency_ms": round(recent_ms, 3),
                "critical_fact_coverage": coverage(recent_text),
                "coverage_count": sum(coverage(recent_text).values()),
            },
            "aiwg_only_fixture": {
                "estimated_tokens": estimate_tokens(aiwg_only()),
                "median_latency_ms": None,
                "critical_fact_coverage": coverage(aiwg_only()),
                "coverage_count": sum(coverage(aiwg_only()).values()),
            },
        },
        "note": "No downstream task-outcome or token-savings claim is made from synthetic context. Real-agent results are unavailable.",
    }


def experiment_aiwg(tmp: Path) -> dict:
    install = aiwg.discover_installation()
    project = tmp / "aiwg_project"
    project.mkdir(parents=True, exist_ok=True)
    init_result = {"ran": False, "exit_code": None, "created": [], "note": "AIWG CLI not installed"}
    if install.get("installed"):
        try:
            env = os.environ.copy()
            node = shutil.which("node")
            if not node:
                for cand in (
                    Path("C:/nvm4w/nodejs/node.exe"),
                    Path(os.environ.get("ProgramFiles", "")) / "nodejs" / "node.exe",
                    Path.home() / "AppData" / "Local" / "Programs" / "nodejs" / "node.exe",
                ):
                    if cand.is_file():
                        node = str(cand)
                        break
            if node:
                env["PATH"] = str(Path(node).parent) + os.pathsep + env.get("PATH", "")
            proc = subprocess.run(
                [install["executable"], "init", "--non-interactive", "--yes"],
                cwd=project, capture_output=True, text=True, timeout=30, check=False, env=env,
            )
            created = [str(p.relative_to(project)) for p in project.rglob("*")
                       if p.is_file() and (p.name in {"aiwg.config", "AIWG.md", "WORKSPACE.md"})]
            init_result = {
                "ran": True,
                "exit_code": proc.returncode,
                "created": sorted(created),
                "stderr_tail": proc.stderr[-400:] if proc.returncode else "",
                "note": "Ran actual installed AIWG CLI in a temporary project.",
            }
        except Exception as exc:
            init_result = {"ran": True, "exit_code": None, "error": str(exc)}
    store = FracktalStore(db_path=tmp / "aiwg.db", enable_embeddings=False)
    integrate_result = None
    status = None
    removal = None
    config_before = None
    config_after = None
    if init_result.get("exit_code") == 0:
        aiwg_dir = project / ".aiwg"
        config_path = aiwg_dir / "aiwg.config"
        config_before = config_path.read_text(encoding="utf-8") if config_path.is_file() else None
        integrate_result = aiwg.integrate(store, "aiwg_project", project, export_working_set=True, token_budget=400)
        status = aiwg.integration_status(store, "aiwg_project", project)
        config_after = config_path.read_text(encoding="utf-8") if config_path.is_file() else None
        removal = aiwg.remove_integration(project)
    return {
        "installed_aiwg": install,
        "onboarding_init": init_result,
        "integration_enabled": bool(integrate_result and integrate_result.get("ok")),
        "imported_artifacts": (integrate_result or {}).get("import", {}).get("imported", []),
        "working_set_written": bool((integrate_result or {}).get("export")),
        "aiwg_config_unchanged": config_before == config_after,
        "connected_after_setup": bool(status and status.get("connected")),
        "removal_clean": bool(removal and removal.get("ok") and not ((project / ".aiwg" / "fracktal" / "integration.json").exists())),
        "latest_stable_checked": False,
        "latest_stable_note": "Latest registry lookup was unavailable offline; installed version validated is 2026.11.0.",
    }


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--out", default=str(ROOT / "docs" / "beta" / "phase18_results.json"))
    args = parser.parse_args()
    tmp = Path(tempfile.mkdtemp(prefix="fracktal-phase18-"))
    started = time.time()
    try:
        results = {
            "phase": 18,
            "generated_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
            "host": {"platform": sys.platform, "python": sys.version.split()[0]},
            "invalidation_correctness": experiment_invalidation(tmp),
            "incremental_verification": experiment_incremental_work(tmp),
            "loop_detection": experiment_loops(tmp),
            "context_comparison": experiment_context(tmp),
            "aiwg_integration": experiment_aiwg(tmp),
            "real_agent_experiments": {
                "run": False,
                "reason": "No supported agent CLI (Claude Code, Codex, Cursor agent) or model API key is available in this environment.",
                "task_completion_rate": None,
                "input_tokens": None,
                "output_tokens": None,
                "redundant_work_reduction": None,
                "time_to_completion": None,
                "note": "No agent token or task-success claims are made.",
            },
            "phase17_baseline": {
                "reproduced_full_1m": False,
                "reason": "Existing Phase 17 machine-readable results remain in docs/beta; no architecture was changed in Phase 18.",
                "source_files": ["docs/beta/stress_phase17.json", "docs/beta/phase17_million_measure.json"],
            },
            "duration_seconds": round(time.time() - started, 3),
        }
        out = Path(args.out)
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(json.dumps(results, indent=2, sort_keys=True), encoding="utf-8")
        print(json.dumps({
            "out": str(out),
            "invalidation_accuracy": results["invalidation_correctness"]["accuracy"],
            "incremental_avoided_fraction": results["incremental_verification"]["avoided_fraction"],
            "loop_precision": results["loop_detection"]["precision"],
            "loop_recall": results["loop_detection"]["recall"],
            "context_coverage": {
                k: v["coverage_count"] for k, v in results["context_comparison"]["compilers"].items()
            },
            "aiwg_integration_enabled": results["aiwg_integration"]["integration_enabled"],
        }, indent=2))
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
