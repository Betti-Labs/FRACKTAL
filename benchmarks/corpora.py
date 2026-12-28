"""Deterministic benchmark corpora for FRACKTAL compression research.

Every generator returns ``(records: dict[str, bytes], meta: dict)``. Corpora
are generated from fixed seeds except ``source_code`` (Python stdlib files on
the machine) and ``aiwg_artifacts`` (an optional local AIWG checkout). Their
metadata records the source so results can be interpreted correctly.
"""

from __future__ import annotations

import hashlib
import json
import os
import random
import sys
import sysconfig
from pathlib import Path
from typing import Callable, Dict, Tuple

ROOT = Path(__file__).resolve().parents[1]


def _hash_text(text: str) -> str:
    return hashlib.sha256(text.encode()).hexdigest()


CODE_SNIPPETS = [
    "def handle_request(request, config):\n"
    "    if not request.user:\n"
    "        raise AuthError('missing user')\n"
    "    token = request.headers.get('authorization')\n"
    "    if token is None or token.expired:\n"
    "        return unauthorized('missing token')\n"
    "    return service.lookup(request.user.id, config)\n",
    "class MemoryStore:\n"
    "    def __init__(self, path, enable_cache=True):\n"
    "        self.path = path\n"
    "        self.enable_cache = enable_cache\n"
    "        self.entries = {}\n"
    "    def get(self, key):\n"
    "        entry = self.entries.get(key)\n"
    "        if entry is None:\n"
    "            return None\n"
    "        return entry.value\n"
    "    def put(self, key, value):\n"
    "        self.entries[key] = Entry(key, value)\n"
    "        return key\n",
    "def run_migration(connection, logger):\n"
    "    logger.info('starting migration')\n"
    "    connection.execute('BEGIN IMMEDIATE')\n"
    "    connection.execute('ALTER TABLE events ADD COLUMN codec TEXT')\n"
    "    connection.execute('CREATE INDEX idx_events_project_time')\n"
    "    connection.execute('COMMIT')\n"
    "    logger.info('migration finished')\n",
    "def evaluate(model, dataset, metric):\n"
    "    scores = []\n"
    "    for batch in dataset.batches(size=32):\n"
    "        predictions = model.predict(batch.inputs)\n"
    "        scores.append(metric(batch.labels, predictions))\n"
    "    return sum(scores) / max(1, len(scores))\n",
]
LOG_LINES = [
    "[{ts}] INFO worker-{worker} job={job} status=ok elapsed={ms}ms cache_hit={hit}",
    "[{ts}] DEBUG scheduler picked shard {shard} with {n} pending tasks and {m} retries",
    "[{ts}] WARN retry {retry}/3 for upload chunk {chunk} checksum={hash}",
    "[{ts}] ERROR pytest::test_case_{job} FAILED AssertionError: expected 200 got 401",
    "[{ts}] INFO connection pool size={pool} idle={idle} active={active}",
]
PROMPTS = [
    "You are a careful software engineering agent. Read the latest checkpoint, confirm the plan,"
    " record tool runs, record decisions, and never repeat a failed approach without new evidence.",
    "You are a research assistant. Track datasets, seeds, metrics and failed hypotheses."
    " Cite exact evidence and keep the report short.",
    "You are a reviewer. Check requirements, edge cases, security boundaries and rollback plans.",
]


def agent_memory(target_bytes: int, seed: int = 7) -> Tuple[Dict[str, bytes], Dict]:
    """Realistic AI agent memory: repeated prompts, logs, diffs, JSON, notes."""
    rng = random.Random(seed)
    records: Dict[str, bytes] = {}
    total = 0
    i = 0
    while total < target_bytes:
        kind = i % 10
        session = i // 12
        prompt = PROMPTS[session % len(PROMPTS)]
        ts = f"2026-12-28T{session % 24:02d}:{i % 60:02d}:{(i * 7) % 60:02d}Z"
        if kind in (0, 1, 2):
            body = f"SYSTEM PROMPT (session {session}):\n{prompt}\n\n"
            body += "\n".join(
                LOG_LINES[rng.randrange(len(LOG_LINES))].format(
                    ts=ts, worker=rng.randint(1, 16), job=i * 5 + k, ms=rng.randint(5, 900),
                    hit=rng.choice([True, False]), shard=rng.randint(0, 64),
                    n=rng.randint(1, 500), m=rng.randint(0, 4),
                    retry=rng.randint(1, 3), chunk=rng.randint(1, 9999),
                    hash=_hash_text(f"{i}-{k}")[:16], pool=rng.randint(4, 32),
                    idle=rng.randint(0, 8), active=rng.randint(0, 8),
                )
                for k in range(rng.randint(8, 24))
            )
            content = body
            kind_name = "log"
        elif kind in (3, 4):
            snippet = CODE_SNIPPETS[(i // 10) % len(CODE_SNIPPETS)]
            lines = snippet.splitlines()
            var = rng.randint(1, 999)
            diff = [f"diff --git a/src/module_{i % 17}.py b/src/module_{i % 17}.py", "@@ -1,6 +1,8 @@"]
            for line in lines:
                diff.append("-" + line)
                diff.append("+" + line.replace("config", f"config_{var % 5}").replace("value", f"value_{var}"))
            content = "\n".join(diff) + "\n"
            kind_name = "file_diff"
        elif kind == 5:
            content = (
                f"### Tool Execution: pytest\n\nStatus: {rng.choice(['success', 'failure'])}\n\n"
                f"Input:\npytest -q tests/test_module_{i % 17}.py\n\n"
                f"Output:\n{rng.randint(20, 200)} passed, {rng.randint(0, 3)} failed, "
                f"{rng.randint(1, 8)} warnings in {rng.randint(1, 40)}.{rng.randint(0, 9)}s\n"
                f"tests/test_module_{i % 17}.py::test_case_{i % 23} "
                f"{'FAILED' if i % 3 == 0 else 'PASSED'}\n"
            )
            kind_name = "test_result"
        elif kind == 6:
            data = {
                "id": f"evt-{session}-{i}",
                "type": rng.choice(["checkpoint", "decision", "note"]),
                "project": f"project-{i % 5}",
                "timestamp": ts,
                "tags": rng.sample(["auth", "cache", "parser", "storage", "ui", "tests"], 2),
                "metrics": [round(rng.random(), 4) for _ in range(6)],
                "summary": f"Session {session} update {i}",
                "payload": {"ok": rng.choice([True, False]), "retries": rng.randint(0, 3)},
            }
            content = json.dumps(data, indent=2) + "\n"
            kind_name = "json"
        elif kind == 7:
            content = (
                f"Checkpoint session {session}\n"
                f"Summary: investigated issue {i % 11}, updated plan.\n"
                f"Plan:\n1. add regression test for case {i % 23}\n"
                f"2. document behavior for module {i % 17}\n"
                f"3. verify cache flag tenant beta={rng.choice(['true', 'false'])}\n"
                f"Open risks: risk-{i % 7}, risk-{i % 5}, risk-{i % 3}\n"
            )
            kind_name = "checkpoint"
        elif kind == 8:
            content = (
                f"Experiment {i}\ndataset=corpus-{i % 7} lr={rng.choice(['0.001', '0.003', '0.01'])} "
                f"batch={rng.choice([32, 64, 128])} seed={rng.randint(1, 100)}\n"
                f"metrics: accuracy={round(rng.uniform(0.7, 0.95), 3)} "
                f"loss={round(rng.uniform(0.1, 0.6), 3)} f1={round(rng.uniform(0.6, 0.93), 3)}\n"
                f"notes: compare with run {i - 1} and keep the better checkpoint.\n"
            )
            kind_name = "note"
        else:
            words = ["the", "agent", "context", "memory", "project", "decision", "failed",
                     "approach", "cache", "parser", "token", "storage", "verify", "test"]
            content = " ".join(
                f"{rng.choice(words)}{rng.randint(0, 9)}" if rng.random() < 0.25 else rng.choice(words)
                for _ in range(rng.randint(80, 220))
            ) + "\n"
            kind_name = "note"
        data = content.encode("utf-8")
        records[f"{kind_name}-{i:06d}"] = data
        total += len(data)
        i += 1
    return records, {"source": "generated agent_memory", "seed": seed, "records": len(records)}


def logs(target_bytes: int, seed: int = 11) -> Tuple[Dict[str, bytes], Dict]:
    rng = random.Random(seed)
    records: Dict[str, bytes] = {}
    total = 0
    i = 0
    while total < target_bytes:
        lines = []
        for k in range(rng.randint(40, 120)):
            ts = f"2026-12-28T{i % 24:02d}:{(i + k) % 60:02d}:{(k * 3) % 60:02d}Z"
            lines.append(
                LOG_LINES[rng.randrange(len(LOG_LINES))].format(
                    ts=ts, worker=rng.randint(1, 32), job=i * 10 + k, ms=rng.randint(1, 5000),
                    hit=rng.choice([True, False]), shard=rng.randint(0, 256), n=rng.randint(1, 900),
                    m=rng.randint(0, 9), retry=rng.randint(1, 3), chunk=rng.randint(1, 99999),
                    hash=_hash_text(f"log-{i}-{k}")[:16], pool=rng.randint(4, 64),
                    idle=rng.randint(0, 16), active=rng.randint(0, 16),
                )
            )
        data = ("\n".join(lines) + "\n").encode("utf-8")
        records[f"build-log-{i:06d}"] = data
        total += len(data)
        i += 1
    return records, {"source": "generated build/test logs", "seed": seed, "records": len(records)}


def json_records(target_bytes: int, seed: int = 13) -> Tuple[Dict[str, bytes], Dict]:
    rng = random.Random(seed)
    records: Dict[str, bytes] = {}
    total = 0
    i = 0
    while total < target_bytes:
        payload = {
            "event_id": f"00000000-0000-4000-8000-{i:012d}",
            "project": f"repo-{i % 7}",
            "kind": rng.choice(["tool_run", "file_diff", "test_result", "note"]),
            "created_at": f"2026-12-{1 + i % 28:02d}T{i % 24:02d}:{i % 60:02d}:00Z",
            "tags": rng.sample(["auth", "cache", "ui", "api", "db", "tests", "docs"], 3),
            "metrics": {"tokens": rng.randint(100, 9000), "latency_ms": rng.randint(1, 900),
                        "ok": rng.choice([True, False])},
            "items": [
                {"id": j, "name": f"item-{i}-{j}", "value": round(rng.random(), 3)}
                for j in range(rng.randint(4, 10))
            ],
            "message": f"Record {i} for project {i % 7} completed with status ok",
        }
        data = (json.dumps(payload, indent=2) + "\n").encode("utf-8")
        records[f"record-{i:06d}"] = data
        total += len(data)
        i += 1
    return records, {"source": "generated structured JSON records", "seed": seed, "records": len(records)}


def self_similar(target_bytes: int, seed: int = 17) -> Tuple[Dict[str, bytes], Dict]:
    rng = random.Random(seed)
    records: Dict[str, bytes] = {}
    total = 0
    i = 0
    while total < target_bytes:
        # Nested repeated structures with small parameter changes.
        template = (
            "TASK {i}\nGOAL: implement feature {feature} with constraint {constraint}\n"
            "PLAN:\n"
            + "".join(
                f"  step {s}: call tool_{s % 6}(arg={rng.randint(1, 99)}) and check result_{s % 4}\n"
                for s in range(12)
            )
            + "EVIDENCE:\n"
            + "".join(
                f"  fact {f}: see file src/core/module_{f % 8}.py line {rng.randint(1, 400)}\n"
                for f in range(10)
            )
        )
        data = template.format(
            i=i, feature=f"feature-{i % 9}", constraint=f"constraint-{i % 4}"
        ).encode("utf-8")
        records[f"structured-{i:06d}"] = data
        total += len(data)
        i += 1
    return records, {"source": "generated self-similar structured tasks", "seed": seed, "records": len(records)}


def low_similarity(target_bytes: int, seed: int = 19) -> Tuple[Dict[str, bytes], Dict]:
    rng = random.Random(seed)
    # Large vocabulary of unique-ish words to avoid cross-record repetition.
    vocab = [
        "".join(rng.choice("abcdefghijklmnopqrstuvwxyz") for _ in range(rng.randint(5, 11)))
        for _ in range(60000)
    ]
    records: Dict[str, bytes] = {}
    total = 0
    i = 0
    while total < target_bytes:
        text = " ".join(vocab[rng.randrange(len(vocab))] for _ in range(rng.randint(120, 300)))
        data = (f"note {i}: {text}\n").encode("utf-8")
        records[f"prose-{i:06d}"] = data
        total += len(data)
        i += 1
    return records, {"source": "generated near-unique prose", "seed": seed, "records": len(records)}


def random_data(target_bytes: int, seed: int = 23) -> Tuple[Dict[str, bytes], Dict]:
    rng = random.Random(seed)
    records: Dict[str, bytes] = {}
    total = 0
    i = 0
    while total < target_bytes:
        size = rng.randint(2000, 6000)
        data = rng.randbytes(size)
        records[f"blob-{i:06d}"] = data
        total += len(data)
        i += 1
    return records, {"source": "pseudo-random bytes (seeded)", "seed": seed, "records": len(records)}


def source_code(target_bytes: int, seed: int = 0) -> Tuple[Dict[str, bytes], Dict]:
    stdlib = Path(sysconfig.get_paths()["stdlib"])
    records: Dict[str, bytes] = {}
    total = 0
    files = sorted(stdlib.rglob("*.py")) if stdlib.exists() else []
    for path in files:
        try:
            if path.stat().st_size > 2_000_000:
                continue
            data = path.read_bytes()
        except OSError:
            continue
        try:
            data.decode("utf-8")
        except UnicodeDecodeError:
            continue
        rel = path.relative_to(stdlib).as_posix()
        records[rel] = data
        total += len(data)
        if total >= target_bytes:
            break
    return records, {
        "source": f"Python stdlib .py files under {stdlib} (capped by target size)",
        "records": len(records),
        "available_bytes": total,
        "note": "actual bytes may be lower than the target if the stdlib is smaller",
    }


def aiwg_artifacts(target_bytes: int, seed: int = 0) -> Tuple[Dict[str, bytes], Dict]:
    candidates = [Path(os.environ.get("AIWG_DIR", "/tmp/aiwg"))]
    directory = next((p for p in candidates if p.is_dir()), None)
    if directory is None:
        # Deterministic fallback so the benchmark stays reproducible.
        records, meta = self_similar(target_bytes, seed=29)
        return records, {**meta, "source": "fallback: generated artifacts (no local AIWG checkout)"}
    records: Dict[str, bytes] = {}
    total = 0
    for path in sorted(directory.rglob("*.md")):
        if not path.is_file():
            continue
        rel = path.relative_to(directory).as_posix()
        if any(part.startswith(".") or part == "node_modules" for part in Path(rel).parts):
            continue
        try:
            data = path.read_bytes()
        except OSError:
            continue
        if len(data) > 500_000:
            continue
        records[rel] = data
        total += len(data)
        if total >= target_bytes:
            break
    return records, {
        "source": f"local AIWG markdown artifacts under {directory}",
        "records": len(records),
        "available_bytes": total,
    }


def docs(target_bytes: int, seed: int = 0) -> Tuple[Dict[str, bytes], Dict]:
    records: Dict[str, bytes] = {}
    total = 0
    files = sorted(
        p for p in ROOT.rglob("*") if p.is_file() and p.suffix.lower() in {".md", ".rst", ".txt"}
        and ".venv" not in p.parts and ".git" not in p.parts and ".validation_work" not in p.parts
    )
    for path in files:
        try:
            data = path.read_bytes()
        except OSError:
            continue
        rel = path.relative_to(ROOT).as_posix()
        records[rel] = data
        total += len(data)
    # Add deterministic sections of generated documentation until the target.
    i = 0
    while total < target_bytes:
        data = (
            f"# Reference section {i}\n\n"
            + "".join(
                f"## Topic {i}-{k}\nThis section documents configuration option `opt_{k}` "
                f"for module {i % 13} with default value {k % 7}.\n\n"
                for k in range(12)
            )
        ).encode("utf-8")
        records[f"generated/doc-{i:05d}.md"] = data
        total += len(data)
        i += 1
    return records, {
        "source": "repository docs plus generated reference sections",
        "records": len(records),
        "available_bytes": total,
    }


CORPORA: Dict[str, Callable[[int, int], Tuple[Dict[str, bytes], Dict]]] = {
    "agent_memory": agent_memory,
    "logs": logs,
    "json_records": json_records,
    "self_similar": self_similar,
    "low_similarity": low_similarity,
    "random": random_data,
    "source_code": source_code,
    "docs": docs,
    "aiwg_artifacts": aiwg_artifacts,
}


def build(name: str, target_bytes: int) -> Tuple[Dict[str, bytes], Dict]:
    return CORPORA[name](target_bytes)
