"""Phase 18B controlled evaluations: 100+ invalidation and 100+ loop scenarios.

Deterministic synthetic corpora with development and held-out splits, negative
controls and machine-readable metrics. No external model is called.
"""
from __future__ import annotations

import json
import sys
import tempfile
import time
from pathlib import Path
from typing import Any, Dict, List

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from fracktal import convergence as cg
from fracktal.store import FracktalStore


def _new_store(tmp: Path) -> FracktalStore:
    return FracktalStore(db_path=tmp / "eval.db", enable_embeddings=False)


# ---------------------------------------------------------------------------
# Evidence invalidation corpus
# ---------------------------------------------------------------------------

def build_invalidation_scenarios() -> List[Dict[str, Any]]:
    """Each scenario returns expected validity and whether verification is needed."""
    cases: List[Dict[str, Any]] = []

    def add(case_id, category, setup, mutate, expected_validity, expect_verification, negative_control=False):
        cases.append({
            "id": case_id, "category": category, "setup": setup, "mutate": mutate,
            "expected_validity": expected_validity,
            "expect_verification_recommended": expect_verification,
            "negative_control": negative_control,
        })

    # Direct source changes (10 variants).
    for i in range(10):
        cap = f"module-{i}"
        f = f"src/mod_{i}.py"
        add(f"direct-{i}", "direct_source_change",
            {"capability": cap, "file": f, "files": {f: "h1", "docs/readme.md": "d1"}},
            {"files": {f: "h2", "docs/readme.md": "d1"}}, "invalidated", True)
    # Transitive dependency file changes (8).
    for i in range(8):
        f = f"src/dep_{i}.py"
        add(f"transitive-{i}", "transitive_dependency",
            {"capability": f"feature-{i}", "file": f, "files": {f: "v1", "src/main.py": "m1"}},
            {"files": {f: "v2", "src/main.py": "m1"}}, "invalidated", True)
    # Build configuration changes (8).
    for i in range(8):
        cfg_name = ("channel", "target", "optimizer", "compiler")[i % 4]
        add(f"buildcfg-{i}", "build_configuration",
            {"capability": f"build-{i}", "file": "src/a.py", "files": {"src/a.py": "a1"},
             "config": {cfg_name: "old"}},
            {"config": {cfg_name: "new"}}, "invalidated", True)
    # Environment changes (8).
    for i in range(8):
        key = ("os", "python", "runner", "locale")[i % 4]
        add(f"env-{i}", "environment",
            {"capability": f"env-{i}", "file": "src/env.py", "files": {"src/env.py": "e1"},
             "environment": {key: "v1"}},
            {"environment": {key: "v2"}}, "invalidated", True)
    # Dependency version changes (8).
    for i in range(8):
        dep = ("inno", "sqlite", "pytest", "setuptools")[i % 4]
        add(f"depver-{i}", "dependency_version",
            {"capability": f"deps-{i}", "file": "src/a.py", "files": {"src/a.py": "a1"},
             "dependencies": {dep: "1.0"}},
            {"dependencies": {dep: "2.0"}}, "invalidated", True)
    # Generated files tracked by evidence (6).
    for i in range(6):
        f = f"generated/schema_{i}.json"
        add(f"generated-{i}", "generated_file",
            {"capability": f"generated-{i}", "file": f, "files": {"src/gen.py": "g1", f: "j1"}},
            {"files": {"src/gen.py": "g1", f: "j2"}}, "invalidated", True)
    # Deleted files (8).
    for i in range(8):
        f = f"src/old_{i}.py"
        add(f"deleted-{i}", "deleted_file",
            {"capability": f"old-{i}", "file": f, "files": {f: "x1", "src/keep.py": "k1"}},
            {"files": {"src/keep.py": "k1"}}, "invalidated", True)
    # Renamed files (6): old path removed, new path added.
    for i in range(6):
        old = f"src/rename_old_{i}.py"
        new = f"src/rename_new_{i}.py"
        add(f"renamed-{i}", "renamed_file",
            {"capability": f"renamed-{i}", "file": old, "files": {old: "r1", "src/keep.py": "k1"}},
            {"files": {new: "r1", "src/keep.py": "k1"}}, "invalidated", True)
    # Test implementation changes (6).
    for i in range(6):
        t = f"tests/test_mod_{i}.py"
        add(f"testchange-{i}", "test_implementation_change",
            {"capability": f"tested-{i}", "file": "src/a.py", "files": {"src/a.py": "a1", t: "t1"}},
            {"files": {"src/a.py": "a1", t: "t2"}}, "invalidated", True)
    # Requirements / acceptance criteria changes (8).
    for i in range(8):
        add(f"requirements-{i}", "requirements_change",
            {"capability": f"req-{i}", "file": "src/req.py", "files": {"src/req.py": "q1"},
             "criteria": [{"id": f"c{i}", "text": f"Requirement {i} works", "capability": f"req-{i}"}],
             "record_criteria": [f"c{i}"]},
            {"criteria": [{"id": f"c{i}b", "text": f"Requirement {i} works differently", "capability": f"req-{i}"}]},
            "requires_revalidation", True)
    # Security-sensitive changes (6): verification required and full campaign.
    for i in range(6):
        name = ("security scan", "installer", "release signing", "packaging")[i % 4]
        add(f"security-{i}", "security_sensitive",
            {"capability": f"{name}-{i}", "file": "packaging/build.iss", "files": {"packaging/build.iss": "p1"}},
            {"files": {"packaging/build.iss": "p2"}}, "invalidated", True)
    # Incomplete dependency information (6): config tracked but missing in snapshot -> requires revalidation.
    for i in range(6):
        add(f"incomplete-{i}", "incomplete_dependency_info",
            {"capability": f"incomplete-{i}", "file": "src/a.py", "files": {"src/a.py": "a1"},
             "ev_config": {"mode": "strict"}, "snap_config": {}},
            {"files": {"src/a.py": "a1"}}, "requires_revalidation", True)
    # Unrelated documentation changes (10 negative controls): evidence stays valid, no recommended test.
    for i in range(10):
        f = f"src/app_{i}.py"
        doc = "README.md" if i % 2 == 0 else f"docs/guide_{i}.md"
        add(f"docs-{i}", "unrelated_documentation_change",
            {"capability": f"app-{i}", "file": f, "files": {f: "h1", "README.md": "r1"}},
            {"files": {f: "h1", "README.md": "r1", doc: "new doc " + str(i)}},
            "valid", False, negative_control=True)
    # Cross-platform differences (6).
    for i in range(6):
        add(f"platform-{i}", "cross_platform_difference",
            {"capability": f"platform-{i}", "file": "src/plat.py", "files": {"src/plat.py": "p1"},
             "environment": {"os": "linux"}},
            {"environment": {"os": "windows" if i % 2 == 0 else "linux-with-glibc"}}, "invalidated", True)
    # Previously invalidated evidence stays invalidated even if inputs match again (4).
    for i in range(4):
        add(f"prev-invalid-{i}", "previously_invalidated",
            {"capability": f"prev-{i}", "file": "src/a.py", "files": {"src/a.py": "a1"}, "pre_invalidate": True},
            {"files": {"src/a.py": "a1"}, "record_snapshot": False}, "invalidated", True)
    # Superseded verification results (4): old invalid, new valid, no test recommended.
    for i in range(4):
        add(f"superseded-{i}", "superseded_verification",
            {"capability": f"sup-{i}", "file": f"src/sup_{i}.py", "files": {f"src/sup_{i}.py": "s1"}, "supersede": True},
            {"files": {f"src/sup_{i}.py": "s1"}}, "valid", False)
    return cases


def run_invalidation_case(store: FracktalStore, index: int, case: Dict[str, Any]) -> Dict[str, Any]:
    p = f"inv-{index}"
    s = case["setup"]
    files = dict(s.get("files") or {})
    criteria = s.get("criteria") or []
    cg.set_mission(
        store, p, f"Mission {index}", "eval",
        acceptance_criteria=criteria or [{"text": s["capability"], "capability": s["capability"]}],
    )
    cg.record_snapshot(
        store, p, files=files, dependencies=dict(s.get("dependencies") or {}),
        config=dict(s.get("snap_config", s.get("config") or {})), environment=dict(s.get("environment") or {}),
        source_revision="r1",
    )
    cg.register_capability(store, p, s["capability"])
    evidence_files = {s["file"]: files[s["file"]]}
    if case["category"] == "test_implementation_change":
        for path, digest in files.items():
            if path.startswith("tests/"):
                evidence_files[path] = digest
    ev = cg.record_verification(
        store, p, s["capability"], "passed", test_name=f"test_{s['capability']}",
        files=evidence_files, dependencies=dict(s.get("dependencies") or {}),
        config=dict(s.get("ev_config", s.get("config") or {})), environment=dict(s.get("environment") or {}),
        acceptance_criteria=s.get("record_criteria"), source_revision="r1",
    )["evidence"]
    if s.get("pre_invalidate"):
        cg.invalidate_evidence(store, ev["id"], "Previously invalidated by human")
    if s.get("supersede"):
        # Old evidence was recorded against an older source revision, then re-verified.
        cg.record_snapshot(store, p, files=files, source_revision="r2")
        ev2 = cg.record_verification(
            store, p, s["capability"], "passed", test_name=f"test_{s['capability']}",
            files={s["file"]: files[s["file"]]}, dependencies={}, config={}, environment={},
            source_revision="r2",
        )["evidence"]
        ev = ev2
    m = case["mutate"]
    if m.get("record_snapshot", True):
        new_files = m.get("files", files)
        cg.record_snapshot(
            store, p, files=new_files,
            dependencies=m.get("dependencies", s.get("dependencies") or {}),
            config=m.get("config", s.get("config") or {}),
            environment=m.get("environment", s.get("environment") or {}),
            source_revision="r2",
        )
    if m.get("criteria") is not None:
        cg.set_mission(store, p, acceptance_criteria=m["criteria"])
    current = cg.get_evidence(store, ev["id"])
    plan = cg.incremental_verification_plan(store, p)
    recommended_names = [r["test"] for r in plan["recommended_tests"]]
    test_name = f"test_{s['capability']}"
    verification_recommended = test_name in recommended_names or plan["full_verification_campaign_required"]
    return {
        "id": case["id"], "category": case["category"],
        "expected_validity": case["expected_validity"],
        "actual_validity": current["current_validity"],
        "validity_reason": current["validity_reason"],
        "expected_verification_recommended": case["expect_verification_recommended"],
        "actual_verification_recommended": verification_recommended,
        "full_campaign": plan["full_verification_campaign_required"],
        "negative_control": case["negative_control"],
    }


def summarize_classification(rows: List[Dict[str, Any]], label_key="expected_validity", pred_key="actual_validity") -> Dict[str, Any]:
    tp = fp = tn = fn = 0
    for r in rows:
        positive = r[label_key] != "valid"
        predicted = r[pred_key] != "valid"
        if positive and predicted:
            tp += 1
        elif not positive and predicted:
            fp += 1
        elif positive and not predicted:
            fn += 1
        else:
            tn += 1
    total = len(rows)
    precision = tp / (tp + fp) if (tp + fp) else 1.0
    recall = tp / (tp + fn) if (tp + fn) else 1.0
    accuracy = (tp + tn) / total if total else 0.0
    return {
        "total": total, "true_positive": tp, "false_positive": fp, "true_negative": tn, "false_negative": fn,
        "precision": round(precision, 4), "recall": round(recall, 4), "accuracy": round(accuracy, 4),
        "false_positive_rate": round(fp / total, 4) if total else 0.0,
        "false_negative_rate": round(fn / total, 4) if total else 0.0,
    }


def evaluate_invalidation() -> Dict[str, Any]:
    cases = build_invalidation_scenarios()
    started = time.perf_counter()
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as td:
        store = _new_store(Path(td))
        rows = [run_invalidation_case(store, i, c) for i, c in enumerate(cases)]
    dev = rows[: len(rows) // 2]
    held = rows[len(rows) // 2:]
    necessary = [r for r in rows if r["expected_verification_recommended"]]
    avoidable = [r for r in rows if not r["expected_verification_recommended"]]
    missed_verification = sum(1 for r in necessary if not r["actual_verification_recommended"])
    unnecessary_verification = sum(1 for r in avoidable if r["actual_verification_recommended"] and not r["full_campaign"])
    category_summary: Dict[str, Any] = {}
    for cat in sorted({r["category"] for r in rows}):
        group = [r for r in rows if r["category"] == cat]
        category_summary[cat] = {
            "count": len(group),
            "validity_correct": sum(1 for r in group if r["expected_validity"] == r["actual_validity"]),
            "verification_correct": sum(1 for r in group if r["expected_verification_recommended"] == r["actual_verification_recommended"]),
        }
    return {
        "scenario_count": len(rows),
        "corpus_type": "deterministic synthetic labeled scenarios with development/held-out split and negative controls",
        "validity_classification": summarize_classification(rows),
        "dev_split": summarize_classification(dev),
        "held_out_split": summarize_classification(held),
        "verification_safety": {
            "necessary_verification_cases": len(necessary),
            "necessary_verification_preserved": len(necessary) - missed_verification,
            "missed_necessary_verification": missed_verification,
            "avoidable_verification_cases": len(avoidable),
            "unnecessary_recommendations_among_negative_controls": unnecessary_verification,
            "full_campaigns_triggered": sum(1 for r in rows if r["full_campaign"]),
            "note": "A full verification campaign counts as a verification recommendation for necessary cases and is reported separately for negative controls.",
        },
        "category_summary": category_summary,
        "mismatches": [r for r in rows if r["expected_validity"] != r["actual_validity"] or r["expected_verification_recommended"] != r["actual_verification_recommended"]],
        "elapsed_ms": round((time.perf_counter() - started) * 1000, 1),
    }


# ---------------------------------------------------------------------------
# Development loop corpus
# ---------------------------------------------------------------------------

def _seed_loop_scenario(store: FracktalStore, pid: str, kind: str, variant: int) -> None:
    if kind == "repeated_audit":
        cap = f"installer-{variant}"
        test = ("test_install", "test_uninstall", "test_packaging", "test_release")[variant % 4]
        cg.record_snapshot(store, pid, files={"installer.iss": "h1"})
        cg.register_capability(store, pid, cap)
        for _ in range(2):
            cg.record_verification(store, pid, cap, "passed", test_name=test, files={"installer.iss": "h1"})
    elif kind == "repeated_failed_approach":
        approach = (
            "Use a zip self-extractor for installer packaging",
            "Cache every SQLite FTS row in process memory",
            "Run the full test suite after every file save",
            "Replace the parser with a regex-only splitter",
        )[variant % 4]
        for _ in range(2):
            cg.record_failed_approach(
                store, pid, f"Objective {variant}", approach,
                observed_failure="Recorded failure on this host", evidence=[f"e-{variant}"],
            )
    elif kind == "reopened_decision":
        title = ("Use Inno Setup for the Windows installer", "Keep SQLite as the local store", "One MCP layer for all clients")[variant % 3]
        for _ in range(2):
            store.record_decision(project_id=pid, title=title, rationale="Same without new evidence")
    elif kind == "scope_expansion":
        cg.set_mission(
            store, pid, "Ship beta", "beta", acceptance_criteria=["installer works"],
            scope_changes=[
                {"proposal": f"Add Kubernetes operator feature {variant}-{j}", "category": "new_requirement", "approved": False}
                for j in range(3)
            ],
        )
    elif kind == "repeated_task":
        for j in range(3):
            store.store_memory(
                f"Rebuild the Windows installer verification step {j}", project_id=pid,
                summary="Rebuild the Windows installer verification step",
                event_type="plan_update", memory_type="plan", session_id=f"s{j % 2}",
            )
    elif kind == "edits_without_progress":
        for j in range(6):
            store.store_memory(f"edit {j}", project_id=pid, summary=f"edit {j}", event_type="file_diff", path="fracktal/installer.py")
    elif kind == "legitimate_debugging":
        for j in range(6):
            store.store_memory(f"edit {j}", project_id=pid, summary=f"edit {j}", event_type="file_diff", path="fracktal/installer.py")
        store.store_memory("test passed", project_id=pid, summary="test passed", event_type="test_result", extra_metadata={"result": "passed"})
    elif kind == "legitimate_verification":
        # Changed inputs -> repeated test runs are justified, not a loop.
        cap = f"module-{variant}"
        for j, h in enumerate(("h1", "h2", "h3")):
            cg.record_snapshot(store, pid, files={"src/a.py": h})
            cg.register_capability(store, pid, cap)
            cg.record_verification(store, pid, cap, "passed", test_name="test_module", files={"src/a.py": h})
    elif kind == "distinct_work":
        tasks = [
            "Prepare release notes",
            "Tune database index layout",
            "Review packaging manifest",
            "Rotate signing certificate",
            "Archive old screenshots",
            "Update dependency inventory",
        ]
        picks = [tasks[(variant + j) % len(tasks)] for j in range(3)]
        if len(set(picks)) < 3:
            picks = tasks[:3]
        for j, task in enumerate(picks):
            store.store_memory(task, project_id=pid, summary=task, event_type="plan_update", memory_type="plan", session_id=f"s{j}")
    elif kind == "template_notes":
        for j in range(6):
            store.store_memory("Project status updated after review " + str(variant), project_id=pid, summary="Project status updated after review", event_type="note", memory_type="note")
    elif kind == "single_failed_approach":
        cg.record_failed_approach(store, pid, "Objective", f"Try one unique approach {variant}", observed_failure="failed once")
    elif kind == "accepted_scope":
        cg.set_mission(store, pid, "Ship beta", "beta", acceptance_criteria=["installer works"])
        cg.evaluate_scope_change(store, pid, "Fix installer blocker " + str(variant), requested_by="human")
    elif kind == "cross_agent_repeat":
        for j in range(4):
            store.store_memory(
                "Audit the Windows installer signing configuration", project_id=pid,
                summary="Audit the Windows installer signing configuration", event_type="plan_update",
                memory_type="plan", session_id=f"agent-{j}", agent_id=f"client-{j % 2}",
            )
    elif kind == "creative_repeat":
        cg.set_mission(store, pid, "Produce episode intro", "production", acceptance_criteria=["script approved"], acceptance_policy={"domain": "creative"})
        for j in range(3):
            store.store_memory("Regenerate the approved intro script draft " + str(j), project_id=pid, summary="Regenerate the approved intro script draft", event_type="plan_update", memory_type="plan", session_id=f"prod-{j % 2}")
    elif kind == "security_revalidation":
        cg.record_snapshot(store, pid, files={"installer.iss": "s1", "signing.cfg": "c1"})
        cg.register_capability(store, pid, f"security-scan-{variant}")
        for j, h in enumerate(("s1", "s2")):
            cg.record_snapshot(store, pid, files={"installer.iss": h, "signing.cfg": "c1"})
            cg.record_verification(store, pid, f"security-scan-{variant}", "passed", test_name="test_security", files={"installer.iss": h}, environment={"os": "windows"})
    elif kind == "new_evidence":
        cap = f"feature-{variant}"
        for j, h in enumerate(("n1", "n2", "n3")):
            cg.record_snapshot(store, pid, files={"src/f.py": h})
            cg.register_capability(store, pid, cap)
            cg.record_verification(store, pid, cap, "passed", test_name="test_feature", files={"src/f.py": h})
    elif kind == "optimized_algorithm":
        approaches = [
            "Add a B-tree index on the events table",
            "Switch retrieval to FTS5 ranking",
            "Precompute token frequencies at ingest",
            "Store compressed blocks in a separate cache",
            "Batch SQLite reads with a single connection",
            "Replace recursive grammar with dictionary lookup",
        ]
        picks = [approaches[(variant + j) % len(approaches)] for j in range(3)]
        if len(set(picks)) < 3:
            picks = approaches[:3]
        for j, approach in enumerate(picks):
            cg.record_failed_approach(store, pid, "Optimize search " + str(variant), approach, observed_failure="Measured slower")
    elif kind == "legitimate_refactor":
        for j in range(5):
            store.store_memory(f"refactor edit {j}", project_id=pid, summary=f"refactor edit {j}", event_type="file_diff", path=f"fracktal/mod_{variant % 2}.py")
        store.store_memory("test passed", project_id=pid, summary="test passed", event_type="test_result", extra_metadata={"result": "passed"})
    else:
        raise ValueError(kind)


POSITIVE_KINDS = {
    "repeated_audit", "repeated_failed_approach", "reopened_decision", "scope_expansion",
    "repeated_task", "edits_without_progress", "cross_agent_repeat", "creative_repeat",
}
NEGATIVE_KINDS = {
    "legitimate_debugging", "legitimate_verification", "distinct_work", "template_notes",
    "single_failed_approach", "accepted_scope", "security_revalidation", "new_evidence",
    "optimized_algorithm", "legitimate_refactor",
}


def build_loop_scenarios() -> List[Dict[str, Any]]:
    cases = []
    # 64 positives across 8 kinds x 8 variants.
    for kind in sorted(POSITIVE_KINDS):
        for v in range(8):
            cases.append({"id": f"{kind}-{v}", "kind": kind, "expected_loop": True, "variant": v})
    # 60 negatives across 10 kinds x 6 variants.
    for kind in sorted(NEGATIVE_KINDS):
        for v in range(6):
            cases.append({"id": f"{kind}-{v}", "kind": kind, "expected_loop": False, "variant": v})
    # Deterministic shuffle for split without tuning to held-out cases.
    return cases


def evaluate_loops() -> Dict[str, Any]:
    cases = build_loop_scenarios()
    rows = []
    started = time.perf_counter()
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as td:
        store = _new_store(Path(td))
        for i, case in enumerate(cases):
            pid = f"loop-{i}"
            t0 = time.perf_counter()
            _seed_loop_scenario(store, pid, case["kind"], case["variant"])
            detected = cg.detect_loops(store, pid, persist=True)
            latency_ms = (time.perf_counter() - t0) * 1000
            loops = detected["loops"]
            predicted = bool(loops)
            rows.append({
                "id": case["id"], "kind": case["kind"], "variant": case["variant"],
                "expected_loop": case["expected_loop"], "predicted_loop": predicted,
                "detected_kinds": sorted({l["kind"] for l in loops}),
                "loop_count": len(loops), "latency_ms": round(latency_ms, 2),
                "all_advisory": all(l["advisory"] and not l["blocks_work"] for l in loops),
            })
    # Split by alternating kind index so both splits include all categories.
    dev = [r for i, r in enumerate(rows) if i % 2 == 0]
    held = [r for i, r in enumerate(rows) if i % 2 == 1]
    tp = sum(1 for r in rows if r["expected_loop"] and r["predicted_loop"])
    fp = sum(1 for r in rows if not r["expected_loop"] and r["predicted_loop"])
    tn = sum(1 for r in rows if not r["expected_loop"] and not r["predicted_loop"])
    fn = sum(1 for r in rows if r["expected_loop"] and not r["predicted_loop"])
    total = len(rows)
    positives = tp + fn
    negatives = tn + fp
    latencies = sorted(r["latency_ms"] for r in rows)
    median_latency = latencies[len(latencies) // 2] if latencies else 0.0
    return {
        "scenario_count": total,
        "positive_scenarios": positives,
        "negative_scenarios": negatives,
        "corpus_type": "deterministic synthetic labeled scenarios with dev/held-out split and negative controls; includes repeated audits/implementation/failed approaches/decisions/scope/cross-agent/creative and legitimate work controls",
        "precision": round(tp / (tp + fp), 4) if (tp + fp) else 1.0,
        "recall": round(tp / (tp + fn), 4) if (tp + fn) else 1.0,
        "false_positive_rate": round(fp / negatives, 4) if negatives else 0.0,
        "false_negative_rate": round(fn / positives, 4) if positives else 0.0,
        "accuracy": round((tp + tn) / total, 4) if total else 0.0,
        "confusion": {"true_positive": tp, "false_positive": fp, "true_negative": tn, "false_negative": fn},
        "dev_split": {
            "total": len(dev),
            "precision": round(sum(1 for r in dev if r["expected_loop"] and r["predicted_loop"]) / max(1, sum(1 for r in dev if r["predicted_loop"])), 4),
            "recall": round(sum(1 for r in dev if r["expected_loop"] and r["predicted_loop"]) / max(1, sum(1 for r in dev if r["expected_loop"])), 4),
        },
        "held_out_split": {
            "total": len(held),
            "precision": round(sum(1 for r in held if r["expected_loop"] and r["predicted_loop"]) / max(1, sum(1 for r in held if r["predicted_loop"])), 4),
            "recall": round(sum(1 for r in held if r["expected_loop"] and r["predicted_loop"]) / max(1, sum(1 for r in held if r["expected_loop"])), 4),
        },
        "detection_latency_ms": {
            "median": round(median_latency, 2),
            "p95": round(latencies[int(0.95 * (len(latencies) - 1))], 2) if latencies else 0.0,
            "max": round(max(latencies), 2) if latencies else 0.0,
            "note": "Includes seeding synthetic records in this evaluation harness; detection-only latency is lower.",
        },
        "intervention_overhead_note": "Each positive scenario returns advisory findings; no agent task was blocked. Intervention usefulness requires human/agent rating and is reported separately in self-use observations.",
        "all_advisory_and_non_blocking": all(r["all_advisory"] for r in rows),
        "mismatches": [r for r in rows if r["expected_loop"] != r["predicted_loop"]],
        "elapsed_ms": round((time.perf_counter() - started) * 1000, 1),
    }


def main() -> int:
    invocation = evaluate_invalidation()
    loops = evaluate_loops()
    output = {
        "phase": "18B",
        "generated_at": time.time(),
        "invalidation": invocation,
        "loops": loops,
        "limitations": [
            "Corpora are deterministic synthetic scenarios, not live agent trajectories.",
            "Missed necessary verification is reported separately because it is more serious than an extra test.",
            "Stored content is treated as untrusted data by Fracktal.",
        ],
    }
    out_path = ROOT / "docs" / "beta" / "phase18b_results.json"
    out_path.write_text(json.dumps(output, indent=2), encoding="utf-8")
    print(json.dumps({
        "invalidation": invocation["validity_classification"],
        "invalidation_verification": invocation["verification_safety"],
        "loops": {k: loops[k] for k in ("scenario_count", "precision", "recall", "false_positive_rate", "false_negative_rate", "accuracy")},
        "written": str(out_path),
    }, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
