#!/usr/bin/env python3
"""Real-agent qualification harness for the 24 Fracktal scenarios (Phase 16).

Reuses the 24-scenario set (13 calibration + 11 held-out) from
``benchmarks/agent_eval/fixtures/tasks.json`` (do not duplicate scenarios here).
It prepares the prompt pack for four memory conditions:

- ``no_memory``      — the agent sees only the repository and the task prompt.
- ``baseline_memory`` — raw top-5 search results (conventional retrieval).
- ``session_memory``  — the Fracktal ``session_start`` memory pack.
- ``full_fracktal``   — the token-bounded fractal context.

If a real agent or provider is available and ``--execute`` is set, the harness
runs the provider-backed subset through ``benchmarks/agent_eval/run_agent_eval.py``
and keeps the provider-reported token usage exactly as returned. Without an
agent or provider it writes a report with ``status: blocked`` plus the full
prompt pack. It never simulates model output and never reports estimates as
provider token counts.
"""
from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from typing import Any, Dict, List, Optional

ROOT = Path(__file__).resolve().parents[1]
BENCH = ROOT / "benchmarks"
for _p in (str(ROOT), str(BENCH)):
    if _p not in sys.path:
        sys.path.insert(0, _p)

from agent_eval import run_agent_eval as harness  # noqa: E402
from agent_pack.generate_pack import write_agent_pack  # noqa: E402
from fracktal.session import start_session  # noqa: E402
from fracktal.store import FracktalStore  # noqa: E402

CONDITIONS: Dict[str, str] = {
    "no_memory": "A",
    "baseline_memory": "B",
    "session_memory": "S",
    "full_fracktal": "C",
}
AGENT_CLIS = ("freebuff", "codex", "claude", "cursor", "ollama")
PROVIDER_ENV_KEYS = ("OPENAI_API_KEY", "ANTHROPIC_API_KEY", "DEEPSEEK_API_KEY", "OLLAMA_HOST")
TASKS_PATH = BENCH / "agent_eval" / "fixtures" / "tasks.json"


def detect_availability() -> Dict[str, Any]:
    clis = {name: shutil.which(name) for name in AGENT_CLIS}
    env = {key: bool(os.environ.get(key)) for key in PROVIDER_ENV_KEYS}
    return {
        "agent_clis": {k: bool(v) for k, v in clis.items()},
        "provider_env_present": env,
        "any_agent_cli": any(clis.values()),
        "any_provider": any(env.values()),
        "openai_compatible_ready": bool(os.environ.get("OPENAI_API_KEY")),
    }


def _context_for_condition(
    condition: str,
    task: Dict[str, Any],
    work_root: Path,
    token_budget: int,
    counter: harness.TokenCounter,
) -> Dict[str, Any]:
    project_id = f"task-{task['id']}"
    if condition == "no_memory":
        return harness.build_condition_context("A", task, work_root, token_budget, token_counter=counter)
    if condition == "baseline_memory":
        return harness.build_condition_context("B", task, work_root, token_budget, token_counter=counter)
    if condition == "full_fracktal":
        return harness.build_condition_context("C", task, work_root, token_budget, token_counter=counter)
    # session_memory: Fracktal session_start pack after seeding the task memory.
    store = FracktalStore(work_root / "session_memory.sqlite")
    harness.seed_memory(task, store, project_id)
    pack = start_session(
        store,
        project_id=project_id,
        agent_id="eval-agent",
        query=task["title"] + "\n" + task["prompt"],
        token_budget=token_budget,
        config={"context": {"builder": "fractal"}},
    )
    return {
        "text": pack["text"],
        "tokens": counter.count(pack["text"]),
        "refs": [],
        "references": [],
        "integration_tokens": 0,
        "retrieval_calls": 1,
        "session_sections": sorted(pack.get("sections", {}).keys()),
    }


def build_prompt_pack(
    tasks: List[Dict[str, Any]],
    conditions: List[str],
    *,
    token_budget: int = 1200,
    pack_dir: Optional[Path] = None,
) -> Dict[str, Any]:
    counter = harness.TokenCounter()
    work_root = Path(tempfile.mkdtemp(prefix="fracktal_agent_pack_"))
    entries: List[Dict[str, Any]] = []
    try:
        for task in tasks:
            for condition in conditions:
                if condition not in CONDITIONS:
                    raise ValueError(f"Unknown condition: {condition}")
                ctx = _context_for_condition(condition, task, work_root, token_budget, counter)
                entries.append({
                    "scenario_id": task["id"],
                    "split": task.get("split"),
                    "category": task.get("category"),
                    "condition": condition,
                    "title": task["title"],
                    "prompt": task["prompt"],
                    "system_prompt": harness.SYSTEM_PROMPT,
                    "memory_context": ctx["text"],
                    "context_tokens": ctx["tokens"],
                    "token_source": counter.method,
                    "retrieval_calls": ctx.get("retrieval_calls", 0),
                })
    finally:
        shutil.rmtree(work_root, ignore_errors=True)
    pack = {
        "format": "fracktal-real-agent-prompt-pack",
        "generated_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "scenario_count": len(tasks),
        "held_out_count": sum(1 for t in tasks if t.get("split") == "held_out"),
        "calibration_count": sum(1 for t in tasks if t.get("split") == "calibration"),
        "conditions": CONDITIONS,
        "selected_conditions": conditions,
        "token_budget": token_budget,
        "tokenizer_method": counter.method,
        "tokenizer_exact": counter.exact,
        "note": "context_tokens are estimates from the recorded tokenizer. They are not provider token usage.",
        "prompts": entries,
    }
    if pack_dir is not None:
        pack_dir.mkdir(parents=True, exist_ok=True)
        path = pack_dir / "prompt_pack.json"
        path.write_text(json.dumps(pack, indent=2), encoding="utf-8")
        pack["path"] = str(path)
    return pack


def _blocked_reason(availability: Dict[str, Any]) -> str:
    if not availability["any_agent_cli"] and not availability["any_provider"]:
        return (
            "No supported real agent CLI (freebuff, codex, claude, cursor, ollama) and no "
            "provider API key environment variable is present in this environment."
        )
    if availability["any_agent_cli"] and not availability["openai_compatible_ready"] and not availability["provider_env_present"].get("OLLAMA_HOST"):
        return (
            "An agent CLI is installed, but no non-interactive provider is configured. "
            "Set OPENAI_API_KEY (or start Ollama) and rerun with --execute."
        )
    return "Execution was not requested (--execute not set)."


def run_provider_subset(
    *,
    provider: str,
    model: str,
    base_url: Optional[str],
    api_key_env: str,
    split: str,
    token_budget: int,
    max_steps: int,
    output_path: Path,
    pack_dir: Path,
) -> Dict[str, Any]:
    """Run the provider-backed conditions with the existing 24-scenario harness."""
    subset_out = pack_dir / "provider_harness_results.json"
    cmd = [
        sys.executable, str(BENCH / "agent_eval" / "run_agent_eval.py"),
        "--provider", provider, "--model", model,
        # A, B, C = no_memory, baseline_memory, full_fracktal.
        "--conditions", "ABC", "--split", split,
        "--token-budget", str(token_budget), "--max-steps", str(max_steps),
        "--output", str(subset_out),
    ]
    if base_url:
        cmd += ["--base-url", base_url]
    if provider == "openai":
        cmd += ["--api-key-env", api_key_env]
    proc = subprocess.run(cmd, cwd=str(ROOT), capture_output=True, text=True)
    result: Dict[str, Any] = {
        "conditions_executed": ["no_memory", "baseline_memory", "full_fracktal"],
        "session_memory_condition": "not_executed_by_provider_harness",
        "returncode": proc.returncode,
        "command": cmd,
        "stdout_tail": proc.stdout[-1500:],
        "stderr_tail": proc.stderr[-1500:],
        "token_source": "provider_reported_when_available_else_harness_tokenizer",
    }
    if subset_out.is_file():
        try:
            data = json.loads(subset_out.read_text(encoding="utf-8"))
            result["status"] = data.get("status")
            result["model"] = data.get("model")
            result["provider"] = data.get("provider")
            result["summary"] = data.get("summary")
            result["runs_count"] = len(data.get("runs", []))
            result["results_path"] = str(subset_out)
        except Exception as exc:  # pragma: no cover - defensive
            result["status"] = "error"
            result["parse_error"] = str(exc)
    else:
        result["status"] = "provider_error" if proc.returncode else "no_output"
    return result


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", default=str(ROOT / "docs" / "beta" / "real_agent_eval_report.json"))
    parser.add_argument("--pack-dir", default=None)
    parser.add_argument("--tasks", default=str(TASKS_PATH))
    parser.add_argument("--split", default="all", choices=["all", "calibration", "held_out"])
    parser.add_argument("--conditions", default=",".join(CONDITIONS))
    parser.add_argument("--token-budget", type=int, default=1200)
    parser.add_argument("--max-steps", type=int, default=12)
    parser.add_argument("--provider", choices=["openai", "ollama"], default="openai")
    parser.add_argument("--model", default="")
    parser.add_argument("--base-url", default=None)
    parser.add_argument("--api-key-env", default="OPENAI_API_KEY")
    parser.add_argument("--agent", default="freebuff")
    parser.add_argument("--project-id", default="fracktal")
    parser.add_argument("--execute", action="store_true",
                        help="Run real providers when one is configured. Never simulates output.")
    parser.add_argument("--pack-only", action="store_true", help="Only write the prompt pack.")
    args = parser.parse_args()

    output_path = Path(args.output)
    pack_dir = Path(args.pack_dir) if args.pack_dir else output_path.parent / (output_path.stem + "_pack")
    conditions = [c.strip() for c in args.conditions.split(",") if c.strip()]
    tasks = harness.load_tasks(Path(args.tasks))
    if args.split != "all":
        tasks = [t for t in tasks if t.get("split") == args.split]
    availability = detect_availability()
    started = time.time()

    pack = build_prompt_pack(tasks, conditions, token_budget=args.token_budget, pack_dir=pack_dir)
    agent_pack = write_agent_pack(
        pack_dir / "agent_pack", project_id=args.project_id, agent=args.agent,
        python=sys.executable,
    )

    report: Dict[str, Any] = {
        "harness": "scripts/run_real_agent_eval.py",
        "scenario_source": "benchmarks/agent_eval/fixtures/tasks.json (not duplicated)",
        "scenario_count": pack["scenario_count"],
        "held_out_count": pack["held_out_count"],
        "calibration_count": pack["calibration_count"],
        "split": args.split,
        "conditions": CONDITIONS,
        "selected_conditions": conditions,
        "availability": availability,
        "prompt_pack": {"path": pack.get("path"), "prompts": len(pack["prompts"]),
                        "tokenizer_method": pack["tokenizer_method"]},
        "agent_pack": agent_pack,
        "token_measurement_note": (
            "Provider-reported token usage is used when the provider exposes it. "
            "Context token counts in the prompt pack are tokenizer estimates and are labelled as such."
        ),
        "started_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(started)),
    }

    should_run = args.execute and not args.pack_only and availability["openai_compatible_ready"] or (
        args.execute and not args.pack_only and args.provider == "ollama" and availability["any_agent_cli"]
    )
    if should_run and args.model:
        result = run_provider_subset(
            provider=args.provider, model=args.model, base_url=args.base_url,
            api_key_env=args.api_key_env, split=args.split, token_budget=args.token_budget,
            max_steps=args.max_steps, output_path=output_path, pack_dir=pack_dir,
        )
        report["execution"] = result
        report["status"] = "completed" if result.get("status") == "completed" else "provider_error"
        if result.get("status") != "completed":
            report["reason"] = "Provider run did not complete. No measurements are reported."
    else:
        report["status"] = "blocked" if not args.execute or not args.pack_only else "prompt_pack_only"
        report["reason"] = (
            "Prompt pack only was requested." if args.pack_only
            else _blocked_reason(availability)
        )
        if args.execute and not args.model:
            report["reason"] = "No model was given (--model). Nothing was executed."
        report["measured_results"] = None
        report["note"] = (
            "No real agent run happened in this environment. Actual task success, tool calls "
            "and provider token usage are unknown. The prompt pack is ready to run."
        )

    report["finished_at"] = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(f"Wrote {output_path} (status={report['status']})")
    print(f"Prompt pack: {pack.get('path')} ({len(pack['prompts'])} prompts)")
    print(f"Agent pack: {pack_dir / 'agent_pack'}")
    if report.get("reason"):
        print(f"Reason: {report['reason']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
