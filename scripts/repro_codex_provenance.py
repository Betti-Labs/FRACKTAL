"""Reproduce the CLI-only Codex verification defect and check the fixed behavior.

Before fix: configure Codex, run only `fracktal lifecycle create-handoff ... --agent-id codex`,
then `integrate doctor --clients codex` reports verified_end_to_end=true.

After fix: the same CLI-only flow stays unverified. A real MCP stdio call with
Codex clientInfo and an exact project scope records a verified interaction
(actual_agent_calls_observed=true); it is not proof of a live native Codex
client when no Codex executable/client is present on this host.

Usage:
    python scripts/repro_codex_provenance.py --work-dir <empty-dir>
    python scripts/repro_codex_provenance.py --work-dir <empty-dir> --exe <fracktal.exe>
    Add --expect-buggy for the old executable, or --expect-fixed for fixed code.
"""
from __future__ import annotations

import argparse
import asyncio
import hashlib
import json
import os
import stat
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def run(base: list[str], args: list[str], env: dict[str, str], expect: int = 0):
    proc = subprocess.run(base + args, cwd=ROOT, capture_output=True, text=True, env=env)
    if proc.returncode != expect:
        raise AssertionError(
            f"exit {proc.returncode} expected {expect}: {args}\nstdout={proc.stdout}\nstderr={proc.stderr}"
        )
    return proc


def mcp_calls(command: list[str], env: dict[str, str], calls):
    from mcp import ClientSession, StdioServerParameters
    from mcp.client.stdio import stdio_client
    from mcp.types import Implementation

    async def run_async():
        params = StdioServerParameters(command=command[0], args=command[1:], env=env, cwd=str(ROOT))
        out = []
        async with stdio_client(params) as (read, write):
            async with ClientSession(
                read, write,
                client_info=Implementation(name="codex-mcp-client", version="fixture-1.0"),
            ) as session:
                await session.initialize()
                for tool, arguments in calls:
                    result = await session.call_tool(tool, arguments)
                    text = getattr(result.content[0], "text", "") if getattr(result, "content", None) else ""
                    out.append(json.loads(text))
        return out

    return asyncio.run(run_async())


def summary(doctor_json: dict) -> dict:
    c = doctor_json["clients"]["codex"]
    checks = {x["name"]: x for x in c["checks"]}
    return {
        "verified_end_to_end": c["verified_end_to_end"],
        "actual_agent_calls_observed": checks["actual_agent_calls_observed"]["ok"],
        "tool_invocation_verified": checks["tool_invocation_verified"]["ok"],
        "actual_detail": checks["actual_agent_calls_observed"]["detail"],
        "provenance_identity": (c.get("provenance") or {}).get("identity", {}).get("status"),
        "verified_interactions": [
            {"operation": r.get("operation"), "transport": r.get("transport"),
             "client_name": r.get("client_name"), "project_id": r.get("project_id")}
            for r in ((c.get("provenance") or {}).get("verified_interactions") or [])
        ],
        "claimed_identity_rows": ((c.get("provenance") or {}).get("claimed_identity_records") or {}).get("total_rows"),
        "approval": c.get("approval", {}).get("status"),
        "launch_preflight_executed": (c.get("launch_preflight") or {}).get("executed"),
    }


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--work-dir", required=True)
    ap.add_argument("--exe")
    ap.add_argument("--expect-fixed", action="store_true")
    ap.add_argument("--expect-buggy", action="store_true")
    args = ap.parse_args()
    if args.expect_fixed and args.expect_buggy:
        raise SystemExit("choose one of --expect-fixed or --expect-buggy")

    work = Path(args.work_dir).resolve()
    work.mkdir(parents=True, exist_ok=True)
    home = work / "home"
    home.mkdir(exist_ok=True)
    project = work / "project"
    (project / ".codex").mkdir(parents=True, exist_ok=True)
    db = work / "scratch.sqlite"
    env = {**os.environ, "FRACKTAL_HOME": str(home), "PYTHONPATH": str(ROOT)}
    if args.exe:
        base = [str(Path(args.exe).resolve())]
        server_cmd = [str(Path(args.exe).resolve()), "serve-mcp"]
        receipt_exe = {
            "path": str(Path(args.exe).resolve()),
            "sha256": hashlib.sha256(Path(args.exe).resolve().read_bytes()).hexdigest(),
        }
    else:
        base = [sys.executable, "-m", "fracktal.cli"]
        server_cmd = [sys.executable, "-m", "mcp_server.server"]
        receipt_exe = {"path": "python -m fracktal.cli", "sha256": None}

    project_id = "QA-no-client"
    run(base, ["integrate", "codex", "--project-dir", str(project), "--project-id", project_id,
               "--db", str(db), "--yes", "--no-hooks", "--no-instructions"], env)
    before = json.loads(run(base, ["integrate", "doctor", "--project-dir", str(project),
                                   "--project-id", project_id, "--db", str(db), "--clients", "codex"],
                            env, expect=2).stdout)
    run(base, ["lifecycle", "create-handoff", "--project-id", project_id, "--db", str(db),
               "--summary", "Synthetic CLI-only control; no actual Codex process",
               "--next-action", "None", "--agent-id", "codex"], env)
    after_cli = json.loads(run(base, ["integrate", "doctor", "--project-dir", str(project),
                                      "--project-id", project_id, "--db", str(db), "--clients", "codex"],
                               env, expect=2).stdout)
    result = {
        "exe": receipt_exe,
        "project_id": project_id,
        "before_cli_only": summary(before),
        "after_cli_only_handoff": summary(after_cli),
    }

    # Real MCP transport with Codex clientInfo for the exact project.
    try:
        calls = mcp_calls(
            server_cmd, {**env, "FRACKTAL_DB": str(db)},
            [
                ("restore_session", {"project_id": project_id, "task": "Continue", "agent_id": "codex"}),
                ("assess_work", {"project_id": project_id, "proposal": "Continue work", "agent_id": "codex"}),
            ],
        )
        result["mcp_calls"] = [
            {"operation": r.get("operation"), "project_id": r.get("project_id")} for r in calls
        ]
    except Exception as exc:
        result["mcp_calls_error"] = f"{type(exc).__name__}: {exc}"
    after_mcp = json.loads(run(base, ["integrate", "doctor", "--project-dir", str(project),
                                      "--project-id", project_id, "--db", str(db), "--clients", "codex"],
                               env, expect=2).stdout)
    result["after_mcp_declared_codex_clientinfo"] = summary(after_mcp)

    if args.expect_fixed:
        assert result["before_cli_only"]["verified_end_to_end"] is False
        assert result["after_cli_only_handoff"]["verified_end_to_end"] is False
        assert result["after_cli_only_handoff"]["actual_agent_calls_observed"] is False
        assert result["after_mcp_declared_codex_clientinfo"]["actual_agent_calls_observed"] is True
        assert result["after_mcp_declared_codex_clientinfo"]["provenance_identity"] == "verified"
    if args.expect_buggy:
        assert result["after_cli_only_handoff"]["verified_end_to_end"] is True
        assert result["after_cli_only_handoff"]["actual_agent_calls_observed"] is True
        assert result["after_cli_only_handoff"]["approval"] == "user_approval_required"
        assert result["after_cli_only_handoff"]["launch_preflight_executed"] is False

    print(json.dumps(result, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
