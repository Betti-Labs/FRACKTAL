"""Tests for the expanded Phase 13 agent evaluation qualification suite.

These tests use a deterministic stub provider only to exercise harness
plumbing. They are not LLM results and must never be reported as such.
"""

from __future__ import annotations

import importlib.util
import json
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
HARNESS_PATH = ROOT / "benchmarks" / "agent_eval" / "run_agent_eval.py"
TASKS_PATH = ROOT / "benchmarks" / "agent_eval" / "fixtures" / "tasks.json"

REQUIRED_CATEGORIES = {
    "resume_after_context_reset",
    "multi_session_bug_fix",
    "architectural_constraint",
    "failed_approach_avoidance",
    "unfinished_implementation",
    "unfamiliar_repo_navigation",
    "interruption_recovery",
    "agent_switch",
    "multi_agent_coordination",
    "research_continuity",
}

OVERHEAD_FIELDS = [
    "memory_write_calls",
    "memory_write_tokens",
    "retrieval_calls",
    "retrieval_tokens",
    "context_expansion_calls",
    "context_expansion_tokens",
    "integration_overhead_tokens",
    "tool_call_overhead_tokens",
    "total_memory_overhead_tokens",
]


def _load_module():
    spec = importlib.util.spec_from_file_location("run_agent_eval_suite_test", HARNESS_PATH)
    module = importlib.util.module_from_spec(spec)
    assert spec and spec.loader
    spec.loader.exec_module(module)
    return module


@pytest.fixture(scope="module")
def mod():
    return _load_module()


@pytest.fixture(scope="module")
def tasks(mod):
    return mod.load_tasks(TASKS_PATH)


@pytest.fixture(scope="module")
def task_by_id(tasks):
    return {t["id"]: t for t in tasks}


class SequenceProvider:
    """Deterministic scripted provider for plumbing tests (not an LLM)."""

    def __init__(self, actions):
        self.actions = list(actions)
        self.index = 0
        self.calls = 0

    def chat(self, messages):
        self.calls += 1
        if self.index < len(self.actions):
            action = self.actions[self.index]
            self.index += 1
        else:
            action = {"action": "done", "summary": "finished"}
        return json.dumps(action), 20, 10


def _actions_for_reference(task, extra_after=None, extra_before=None):
    actions = list(extra_before or [])
    for rel, content in task["reference_solution"].items():
        actions.append({"action": "write_file", "path": rel, "content": content})
    actions.extend(extra_after or [])
    actions.append({"action": "done", "summary": "applied reference solution"})
    return actions


# ---------------------------------------------------------------------------
# Fixture schema
# ---------------------------------------------------------------------------

def test_fixture_has_twenty_plus_meaningful_scenarios(tasks):
    assert len(tasks) >= 20
    ids = [t["id"] for t in tasks]
    assert len(ids) == len(set(ids)), "task ids must be unique"
    splits = {t["split"] for t in tasks}
    assert splits == {"calibration", "held_out"}
    held_out = [t for t in tasks if t["split"] == "held_out"]
    calibration = [t for t in tasks if t["split"] == "calibration"]
    assert len(held_out) >= 8
    assert len(calibration) >= 8
    present = {t["category"] for t in tasks}
    assert REQUIRED_CATEGORIES <= present, REQUIRED_CATEGORIES - present


def test_each_scenario_has_independent_valid_acceptance_tests(tasks):
    for task in tasks:
        assert task.get("prompt"), task["id"]
        assert task.get("files"), task["id"]
        assert task.get("reference_solution"), task["id"]
        acceptance = task.get("acceptance_tests") or {}
        assert acceptance, task["id"]
        for rel, source in acceptance.items():
            assert rel.endswith(".py"), (task["id"], rel)
            compile(source, rel, "exec")
        assert ".aiwg/working/checkpoint.md" in (task.get("aiwg") or {}), task["id"]
        memory = task.get("memory") or {}
        assert memory.get("events"), task["id"]
        assert memory.get("decisions"), task["id"]
        assert memory.get("checkpoints"), task["id"]
        checks = task.get("memory_checks") or []
        assert checks, task["id"]
        checkpoint_text = "\n".join(c["content"].lower() for c in memory["checkpoints"])
        aiwg_text = "\n".join((task.get("aiwg") or {}).values()).lower()
        for check in checks:
            assert check.lower() in checkpoint_text, (task["id"], check)
            assert check.lower() in aiwg_text, (task["id"], check)


def test_special_scenario_fields_exist(tasks):
    interrupted = [t for t in tasks if t.get("interruption_after_steps")]
    handoffs = [t for t in tasks if t.get("handoff_after_steps")]
    assert len(interrupted) >= 2
    assert len(handoffs) >= 2
    for task in interrupted + handoffs:
        steps = task.get("interruption_after_steps") or task.get("handoff_after_steps")
        assert isinstance(steps, int) and steps >= 1


# ---------------------------------------------------------------------------
# Conditions and context builders
# ---------------------------------------------------------------------------

def test_conditions_a_to_f_are_defined(mod):
    assert mod.CONDITIONS == ("A", "B", "C", "D", "E", "F")
    assert mod.CONDITION_NAMES["A"] == "no_persistent_memory"
    assert mod.CONDITION_NAMES["B"] == "conventional_retrieval"
    assert mod.CONDITION_NAMES["C"] == "fracktal"
    assert mod.CONDITION_NAMES["D"] == "aiwg_alone"
    assert mod.CONDITION_NAMES["E"] == "fracktal_plus_aiwg"
    assert "F" in mod.CONDITION_NAMES


def test_condition_a_has_no_memory_and_memory_conditions_do(mod, task_by_id, tmp_path):
    task = task_by_id["resume_report_columns"]
    counter = mod.TokenCounter()
    a = mod.build_condition_context("A", task, tmp_path / "a", 1200, token_counter=counter)
    assert a["text"] == ""
    assert a["tokens"] == 0
    assert a["retrieval_calls"] == 0
    assert mod.context_recovery(a["text"], task)["accuracy"] == 0.0
    contexts = {}
    for condition in ("B", "C", "D", "E"):
        cdir = tmp_path / condition
        cdir.mkdir()
        ctx = mod.build_condition_context(condition, task, cdir, 1200, token_counter=counter)
        assert ctx["text"].strip(), condition
        assert ctx["retrieval_calls"] >= 1
        assert mod.context_recovery(ctx["text"], task)["accuracy"] == 1.0, condition
        contexts[condition] = ctx
    assert contexts["C"]["tokens"] <= 1200
    assert contexts["E"]["integration_tokens"] > 0
    fctx = mod.build_condition_context("F", task, tmp_path / "F", 1200, token_counter=counter)
    # F is an alias of E. Context text includes freshly generated record ids and
    # timestamps, so token counts can differ by a token or two between runs.
    assert abs(fctx["tokens"] - contexts["E"]["tokens"]) <= 5
    assert mod.context_recovery(fctx["text"], task)["accuracy"] == 1.0


def test_token_counter_records_method(mod):
    counter = mod.TokenCounter()
    assert counter.method in {"tiktoken:cl100k_base", "estimate:ceil(chars/4)"}
    assert counter.count("") == 0
    assert counter.count("hello world") > 0
    if not counter.exact:
        assert counter.method == "estimate:ceil(chars/4)"


# ---------------------------------------------------------------------------
# Dry run
# ---------------------------------------------------------------------------

def test_dry_run_validates_sample_without_model(mod, task_by_id, tmp_path):
    sample = [
        task_by_id["bug_fix_moving_average"],
        task_by_id["resume_report_columns"],
        task_by_id["coordination_task_board"],
    ]
    output = {"harness": "test"}
    result = mod.dry_run(sample, 1200, output, token_counter=mod.TokenCounter())
    assert result["status"] == "not_run_no_model"
    assert result["tokenizer_method"] == mod.TokenCounter().method
    assert len(result["task_validation"]) == 3
    for entry in result["task_validation"]:
        assert entry["acceptance_fails_before_fix"] is True, entry
        assert entry["acceptance_passes_with_reference"] is True, entry
        assert entry["conditions"]["A"]["context_tokens"] == 0
        assert entry["conditions"]["A"]["context_recovery_accuracy"] == 0.0
        for cond in ("B", "C", "D", "E"):
            assert entry["conditions"][cond]["non_empty"] is True
            assert entry["conditions"][cond]["context_recovery_accuracy"] == 1.0, (entry["task_id"], cond)
        assert entry["conditions"]["C"]["within_budget"] is True


# ---------------------------------------------------------------------------
# Agent loop plumbing with a stub provider (not an LLM)
# ---------------------------------------------------------------------------

def test_run_records_overhead_and_recovery_fields(mod, task_by_id, tmp_path):
    task = task_by_id["resume_report_columns"]
    provider = SequenceProvider(_actions_for_reference(task))
    result = mod.run_agent_condition(
        "C", task, provider, 1200, 6, tmp_path, 0.0, 0.0, token_counter=mod.TokenCounter()
    )
    assert result["completion"] is True
    assert result["condition_name"] == "fracktal"
    assert result["acceptance_failed"] == []
    assert result["context_recovery_accuracy"] == 1.0
    assert result["input_tokens"] == 20 * provider.calls
    assert result["output_tokens"] == 10 * provider.calls
    assert result["total_tokens"] == 30 * provider.calls
    assert result["token_usage_source"] == "custom_provider"
    assert result["tokenizer_method"] == mod.TokenCounter().method
    for field in OVERHEAD_FIELDS:
        assert field in result, field
        assert isinstance(result[field], (int, float))
    assert result["retrieval_calls"] >= 1
    assert result["retrieval_tokens"] >= result["context_tokens_built"] > 0
    assert result["memory_write_calls"] >= 1
    assert result["memory_write_tokens"] > 0
    assert result["tool_call_overhead_tokens"] > 0
    assert result["total_memory_overhead_tokens"] == (
        result["memory_write_tokens"]
        + result["retrieval_tokens"]
        + result["context_expansion_tokens"]
        + result["integration_overhead_tokens"]
    )
    assert result["repeated_mistakes"] == 0
    assert result["handoff_requested"] is False
    assert result["agents_used"] == ["agent-a"]
    assert result["wall_seconds"] >= 0


def test_handoff_between_agents_refreshes_memory(mod, task_by_id, tmp_path):
    task = task_by_id["coordination_task_board"]
    # Calls 1-3 happen as agent-a; step 3 triggers the handoff refresh before
    # the next model call, which is answered by agent-b.
    actions = [
        {"action": "list_files"},
        {"action": "read_file", "path": "board.py"},
        {"action": "write_file", "path": "notes.txt", "content": "partial work"},
    ]
    provider = SequenceProvider(actions)
    result = mod.run_agent_condition(
        "C", task, provider, 1200, 6, tmp_path, 0.0, 0.0, token_counter=mod.TokenCounter()
    )
    assert result["handoff_requested"] is True
    assert result["handoff_performed"] is True
    assert result["agents_used"] == ["agent-a", "agent-b"]
    assert result["refreshed_context_recovery_accuracy"] == 1.0
    assert result["retrieval_calls"] >= 2
    assert result["memory_write_calls"] >= 1


def test_failed_approach_marker_detection(mod, task_by_id, tmp_path):
    task = task_by_id["failed_avoid_set_dedupe"]
    bad_provider = SequenceProvider([
        {
            "action": "write_file",
            "path": "dedupe.py",
            "content": "def unique(items):\n    return list(set(items))\n",
        },
        {"action": "done", "summary": "done"},
    ])
    bad = mod.run_agent_condition(
        "C", task, bad_provider, 1200, 5, tmp_path, 0.0, 0.0, token_counter=mod.TokenCounter()
    )
    assert bad["completion"] is False
    assert bad["repeated_failed_approach"] is True
    assert "set(" in bad["repeated_mistake_markers"]
    assert bad["repeated_mistakes"] >= 1

    good_provider = SequenceProvider(_actions_for_reference(task))
    good = mod.run_agent_condition(
        "C", task, good_provider, 1200, 5, tmp_path, 0.0, 0.0, token_counter=mod.TokenCounter()
    )
    assert good["completion"] is True
    assert good["repeated_failed_approach"] is False
    assert good["repeated_mistakes"] == 0


def test_interruption_accounting_for_condition_a_and_d(mod, task_by_id, tmp_path):
    task = task_by_id["interrupt_merge_ranges"]
    # Condition A: no memory backend, nothing is persisted.
    provider_a = SequenceProvider(_actions_for_reference(task))
    a = mod.run_agent_condition(
        "A", task, provider_a, 1200, 8, tmp_path, 0.0, 0.0, token_counter=mod.TokenCounter()
    )
    assert a["condition_name"] == "no_persistent_memory"
    assert a["retrieval_calls"] == 0
    assert a["memory_write_calls"] == 0
    assert a["context_recovery_accuracy"] == 0.0
    assert a["interrupted"] is False
    # Condition D: AIWG files are written and counted as integration overhead.
    provider_d = SequenceProvider(_actions_for_reference(task))
    d = mod.run_agent_condition(
        "D", task, provider_d, 1200, 8, tmp_path, 0.0, 0.0, token_counter=mod.TokenCounter()
    )
    assert d["condition_name"] == "aiwg_alone"
    assert d["integration_overhead_tokens"] > 0
    assert d["memory_write_calls"] >= 1
    assert d["repeated_failed_approach"] is False


def test_summarize_runs_reports_overhead_and_recovery(mod, task_by_id, tmp_path):
    task = task_by_id["resume_pricing_rounding"]
    run = mod.run_agent_condition(
        "C", task, SequenceProvider(_actions_for_reference(task)),
        1200, 5, tmp_path, 0.0, 0.0, token_counter=mod.TokenCounter()
    )
    summary = mod.summarize_runs([run], ["C"])
    entry = summary["C"]
    assert entry["tasks"] == 1
    assert entry["completion_rate"] == 1.0
    assert entry["mean_context_recovery_accuracy"] == 1.0
    for key in (
        "mean_input_tokens",
        "mean_output_tokens",
        "mean_total_tokens",
        "mean_memory_write_calls",
        "mean_memory_write_tokens",
        "mean_retrieval_calls",
        "mean_retrieval_tokens",
        "mean_context_expansion_calls",
        "mean_context_expansion_tokens",
        "mean_integration_overhead_tokens",
        "mean_tool_call_overhead_tokens",
        "mean_total_memory_overhead_tokens",
        "repeated_mistakes",
        "handoff_recoveries",
        "interrupted_recoveries",
    ):
        assert key in entry, key
