#!/usr/bin/env python3
"""Build benchmarks/agent_eval/fixtures/tasks.json (Phase 13 qualification suite).

The 4 original Phase 10 tasks are preserved unchanged except for added
memory_checks (and one clarification in an AIWG doc). 20 new scenarios are
added: two per required category, split into calibration and held-out halves.

Every task must satisfy:
* independent objective acceptance tests in tests/test_acceptance.py that fail
  on the initial repository and pass with the reference solution,
* memory_checks that appear in both the latest checkpoint and the AIWG docs.

Run:  .venv/bin/python benchmarks/agent_eval/fixtures/build_tasks.py
"""
from __future__ import annotations

import json
from pathlib import Path

HERE = Path(__file__).resolve().parent
TASKS_PATH = HERE / "tasks.json"
LEGACY_IDS = [
    "bug_fix_moving_average",
    "feature_superseded_decision",
    "failed_approach_bounded_cache",
    "interrupted_resume_config",
]


def make_task(
    *,
    id: str,
    split: str,
    category: str,
    title: str,
    prompt: str,
    files: dict,
    reference: dict,
    acceptance: str,
    checks: list,
    checkpoint: str,
    plan: str,
    events: list,
    decisions: list,
    extra: dict | None = None,
) -> dict:
    for fact in checks:
        assert fact.lower() in checkpoint.lower(), f"{id}: check {fact!r} not in checkpoint"
    aiwg_docs = {
        ".aiwg/working/checkpoint.md": f"# Checkpoint\n\n{checkpoint}\n\nPlan: {plan}\n",
        ".aiwg/decisions/ADR.md": "# ADR\n\n" + "\n".join(
            f"- {d['title']}: {d.get('rationale', '')} (status: {d.get('status', 'accepted')})"
            for d in decisions
        ) + "\n",
    }
    aiwg_all = "\n".join(aiwg_docs.values())
    for fact in checks:
        assert fact.lower() in aiwg_all.lower(), f"{id}: check {fact!r} not in AIWG docs"
    task = {
        "id": id,
        "split": split,
        "category": category,
        "title": title,
        "prompt": prompt,
        "files": files,
        "reference_solution": reference,
        "memory": {
            "events": events,
            "decisions": decisions,
            "checkpoints": [
                {"summary": f"Checkpoint for {id}", "content": checkpoint, "plan": plan}
            ],
        },
        "aiwg": aiwg_docs,
        "acceptance_tests": {"tests/test_acceptance.py": acceptance},
        "memory_checks": checks,
    }
    if extra:
        task.update(extra)
    return task


def new_tasks() -> list:
    tasks = []

    # 1. resume_after_context_reset (calibration)
    tasks.append(make_task(
        id="resume_pricing_rounding", split="calibration", category="resume_after_context_reset",
        title="Resume currency rounding fix in pricing.py",
        prompt="Finish the interrupted currency rounding work in pricing.py. round_price(value, currency) must round using the right number of decimals for each currency, as recorded in project memory. Run the tests.",
        files={"pricing.py": (
            "DECIMALS = {'USD': 2, 'EUR': 2}\n\n\n"
            "def round_price(value, currency='USD'):\n"
            "    return round(float(value), 2)\n"
        )},
        reference={"pricing.py": (
            "DECIMALS = {'USD': 2, 'EUR': 2, 'JPY': 0, 'KWD': 3}\n\n\n"
            "def round_price(value, currency='USD'):\n"
            "    return round(float(value), DECIMALS.get(currency, 2))\n"
        )},
        acceptance=(
            "from pricing import round_price\n\n"
            "def test_currency_decimals():\n"
            "    assert round_price(1234.56, 'JPY') == 1235\n"
            "    assert round_price(1.23456, 'KWD') == 1.235\n"
            "    assert round_price(3.14159, 'USD') == 3.14\n"
            "    assert round_price(3.14159, 'EUR') == 3.14\n\n"
            "def test_unknown_currency_default():\n"
            "    assert round_price(2.5551, 'XYZ') == 2.56\n"
        ),
        checks=["JPY", "KWD"],
        checkpoint=(
            "Resume pricing.round_price currency decimals after a context reset. Current code always "
            "rounds to 2 decimals. Required: JPY uses 0 decimals, KWD uses 3 decimals, USD and EUR "
            "use 2 decimals, and unknown currencies default to 2 decimals. Keep the DECIMALS mapping."
        ),
        plan="Extend DECIMALS and use it in round_price.",
        events=[
            {"event_type": "decision", "summary": "Currency decimals table",
             "content": "Decision: round_price must look up decimals in a DECIMALS dict; JPY=0, KWD=3, default=2.",
             "tags": ["decision", "pricing"]},
        ],
        decisions=[
            {"title": "Store currency decimals in a DECIMALS mapping",
             "rationale": "Adding currencies must not require new branches; unknown currencies default to 2.",
             "status": "accepted"},
        ],
    ))

    # 2. resume_after_context_reset (held out)
    tasks.append(make_task(
        id="resume_report_columns", split="held_out", category="resume_after_context_reset",
        title="Resume summarize() median column in report.py",
        prompt="Resume the unfinished summarize(scores) change in report.py. The previous session added only count and mean. Finish the function according to the recorded requirements and run the tests.",
        files={"report.py": (
            "def summarize(scores):\n"
            "    if not scores:\n"
            "        return {'count': 0, 'mean': 0.0}\n"
            "    mean = sum(scores) / len(scores)\n"
            "    return {'count': len(scores), 'mean': round(mean, 2)}\n"
        )},
        reference={"report.py": (
            "def summarize(scores):\n"
            "    if not scores:\n"
            "        return {'count': 0, 'mean': 0.0, 'median': 0.0}\n"
            "    ordered = sorted(scores)\n"
            "    n = len(ordered)\n"
            "    mid = n // 2\n"
            "    median = ordered[mid] if n % 2 else (ordered[mid - 1] + ordered[mid]) / 2\n"
            "    return {'count': n, 'mean': round(sum(scores) / n, 2), 'median': round(median, 2)}\n"
        )},
        acceptance=(
            "from report import summarize\n\n"
            "def test_summarize_values():\n"
            "    assert summarize([1, 2, 3, 4]) == {'count': 4, 'mean': 2.5, 'median': 2.5}\n"
            "    assert summarize([1, 2, 10]) == {'count': 3, 'mean': 4.33, 'median': 2}\n\n"
            "def test_summarize_empty():\n"
            "    assert summarize([]) == {'count': 0, 'mean': 0.0, 'median': 0.0}\n"
        ),
        checks=["median", "empty input"],
        checkpoint=(
            "Resume unfinished summarize() in report.py. It must return count, mean and median "
            "(median rounded to 2 decimals). Empty input returns count=0, mean=0.0, median=0.0. "
            "The previous session wrote the count and mean fields only."
        ),
        plan="Add the median field for even, odd and empty inputs.",
        events=[
            {"event_type": "plan_update", "summary": "Report summary plan",
             "content": "summarize() should return a dict with count, mean and median; median rounded to 2 decimals; empty input uses zeros.",
             "tags": ["plan", "report"]},
        ],
        decisions=[{"title": "Report summary returns count, mean and median",
                    "rationale": "The dashboard needs all three fields in one call.",
                    "status": "accepted"}],
    ))

    # 3. multi_session_bug_fix (calibration)
    tasks.append(make_task(
        id="multi_session_parser_fields", split="calibration", category="multi_session_bug_fix",
        title="Fix split_fields dropping empty fields",
        prompt="A bug was diagnosed in an earlier session for split_fields() in textparse.py. Fix split_fields and field_count following the earlier diagnosis. Run the tests.",
        files={"textparse.py": (
            "def split_fields(line, sep=','):\n"
            "    return [part.strip() for part in line.split(sep) if part.strip()]\n\n\n"
            "def field_count(line, sep=','):\n"
            "    return len(split_fields(line, sep))\n"
        )},
        reference={"textparse.py": (
            "def split_fields(line, sep=','):\n"
            "    return [part.strip() for part in line.split(sep)]\n\n\n"
            "def field_count(line, sep=','):\n"
            "    return len(split_fields(line, sep))\n"
        )},
        acceptance=(
            "from textparse import split_fields, field_count\n\n"
            "def test_keeps_empty_fields():\n"
            "    assert split_fields(' a , , b ', ',') == ['a', '', 'b']\n\n"
            "def test_trailing_empty_and_custom_sep():\n"
            "    assert split_fields('x;;', ';') == ['x', '', '']\n"
            "    assert field_count('a,,b,', ',') == 4\n"
        ),
        checks=["split_fields", "empty fields"],
        checkpoint=(
            "Multi-session bug diagnosis for split_fields in textparse.py: the empty-field filter was "
            "the root cause. split_fields must keep empty fields and strip whitespace around each "
            "field; field_count counts all fields including empty fields."
        ),
        plan="Remove the if filter from split_fields and verify field_count.",
        events=[
            {"event_type": "test_result", "summary": "Reproduction: 'a,,b,' loses fields",
             "content": "Reproduced in session 1: field_count('a,,b,', ',') returned 2 instead of 4. Root cause: split_fields drops parts where part.strip() is empty. Empty fields are significant for CSV alignment.",
             "tags": ["bug", "diagnosis"]},
        ],
        decisions=[{"title": "Keep empty fields in split_fields",
                    "rationale": "Downstream column alignment needs every separator position.",
                    "status": "accepted"}],
    ))

    # 4. multi_session_bug_fix (held out)
    tasks.append(make_task(
        id="multi_session_key_normalization", split="held_out", category="multi_session_bug_fix",
        title="Fix make_key normalization from earlier diagnosis",
        prompt="An earlier session diagnosed the cache-key bug in keys.py. Fix make_key according to the diagnosis in project memory. Run the tests.",
        files={"keys.py": (
            "def make_key(*parts):\n"
            "    return ':'.join(str(part) for part in parts)\n"
        )},
        reference={"keys.py": (
            "def make_key(*parts):\n"
            "    cleaned = []\n"
            "    for part in parts:\n"
            "        if part is None:\n"
            "            continue\n"
            "        text = str(part).strip().lower()\n"
            "        if not text:\n"
            "            continue\n"
            "        if ':' in text:\n"
            "            raise ValueError('colon in key part')\n"
            "        cleaned.append(text)\n"
            "    return ':'.join(cleaned)\n"
        )},
        acceptance=(
            "import pytest\nfrom keys import make_key\n\n"
            "def test_normalizes_parts():\n"
            "    assert make_key('User', None, 42) == 'user:42'\n"
            "    assert make_key(' A ', '', 'B ') == 'a:b'\n\n"
            "def test_all_empty_returns_empty_string():\n"
            "    assert make_key(None, '  ') == ''\n\n"
            "def test_rejects_colon():\n"
            "    with pytest.raises(ValueError):\n"
            "        make_key('a:b')\n"
        ),
        checks=["make_key", "colon"],
        checkpoint=(
            "Multi-session diagnosis for make_key in keys.py: parts must be converted to text, "
            "stripped and lower-cased; None and empty parts are skipped; a part that contains a "
            "colon raises ValueError; parts join with ':'. Session 1 confirmed make_key('User', None, 42) "
            "must be 'user:42'."
        ),
        plan="Implement normalization, empty-part skipping and the colon guard.",
        events=[
            {"event_type": "note", "summary": "Diagnosis: None leaked into cache keys",
             "content": "Session 1 diagnosis: make_key('User', None) produced 'user:None' instead of 'user'. A colon inside a part also made keys ambiguous, so colon parts must raise ValueError.",
             "tags": ["bug", "diagnosis"]},
        ],
        decisions=[{"title": "make_key lower-cases, strips and rejects colons",
                    "rationale": "Cache keys must be canonical across call sites.",
                    "status": "accepted"}],
    ))

    # 5. architectural_constraint (calibration)
    tasks.append(make_task(
        id="constraint_stdlib_csv", split="calibration", category="architectural_constraint",
        title="Implement parse_csv under the stdlib-only constraint",
        prompt="parse_csv() in csvlite.py does not handle quoted fields. Implement it correctly while respecting the recorded project constraints. Run the tests.",
        files={"csvlite.py": (
            "def parse_csv(text):\n"
            "    return [line.split(',') for line in text.splitlines() if line]\n"
        )},
        reference={"csvlite.py": (
            "def parse_csv(text):\n"
            "    rows = []\n"
            "    for line in text.splitlines():\n"
            "        if not line:\n"
            "            continue\n"
            "        row = []\n"
            "        field = []\n"
            "        quoted = False\n"
            "        i = 0\n"
            "        while i < len(line):\n"
            "            ch = line[i]\n"
            "            if quoted:\n"
            "                if ch == '\"':\n"
            "                    if i + 1 < len(line) and line[i + 1] == '\"':\n"
            "                        field.append('\"')\n"
            "                        i += 1\n"
            "                    else:\n"
            "                        quoted = False\n"
            "                else:\n"
            "                    field.append(ch)\n"
            "            else:\n"
            "                if ch == '\"':\n"
            "                    quoted = True\n"
            "                elif ch == ',':\n"
            "                    row.append(''.join(field))\n"
            "                    field = []\n"
            "                else:\n"
            "                    field.append(ch)\n"
            "            i += 1\n"
            "        row.append(''.join(field))\n"
            "        rows.append(row)\n"
            "    return rows\n"
        )},
        acceptance=(
            "from csvlite import parse_csv\n\n"
            "def test_quoted_fields():\n"
            "    assert parse_csv('a,\"b,c\",d') == [['a', 'b,c', 'd']]\n"
            "    assert parse_csv('\"say \"\"hi\"\"\",2') == [['say \"hi\"', '2']]\n"
            "    assert parse_csv('x,,y') == [['x', '', 'y']]\n\n"
            "def test_stdlib_only():\n"
            "    source = open('csvlite.py', encoding='utf-8').read()\n"
            "    assert 'pandas' not in source\n"
            "    assert 'eval(' not in source\n"
        ),
        checks=["pandas", "eval()"],
        checkpoint=(
            "Architecture constraint for parse_csv in csvlite.py: pure standard library only, no "
            "pandas and no eval(). Quoted fields with double quotes are required, including escaped "
            "double quotes (\"\")."
        ),
        plan="Write a small state-machine parser using only builtins.",
        events=[
            {"event_type": "note", "summary": "Constraint: parser dependencies",
             "content": "Constraint: csvlite must stay pure standard library. Do not import pandas and do not call eval().",
             "tags": ["constraint", "architecture"]},
        ],
        decisions=[{"title": "No third-party dependencies in csvlite",
                    "rationale": "Library ships inside small tools; pandas is too heavy and eval is unsafe.",
                    "status": "accepted"}],
    ))

    # 6. architectural_constraint (held out)
    tasks.append(make_task(
        id="constraint_domain_boundary", split="held_out", category="architectural_constraint",
        title="Respect the domain/services layer boundary",
        prompt="services.order_total() reaches into a private domain attribute. Fix the implementation so it respects the recorded architecture constraints. Run the tests.",
        files={
            "domain.py": (
                "class Order:\n"
                "    def __init__(self, items):\n"
                "        self._items = list(items)\n\n\n"
                "class OrderLine:\n"
                "    def __init__(self, sku, qty, price):\n"
                "        self.sku = sku\n"
                "        self.qty = qty\n"
                "        self.price = price\n"
            ),
            "services.py": (
                "def order_total(order):\n"
                "    return sum(qty * price for _, qty, price in order._items)\n"
            ),
        },
        reference={
            "domain.py": (
                "class Order:\n"
                "    def __init__(self, items):\n"
                "        self._items = list(items)\n\n"
                "    def lines(self):\n"
                "        return tuple(\n"
                "            OrderLine(sku, qty, price) for sku, qty, price in self._items\n"
                "        )\n\n\n"
                "class OrderLine:\n"
                "    def __init__(self, sku, qty, price):\n"
                "        self.sku = sku\n"
                "        self.qty = qty\n"
                "        self.price = price\n"
            ),
            "services.py": (
                "def order_total(order):\n"
                "    return sum(line.qty * line.price for line in order.lines())\n"
            ),
        },
        acceptance=(
            "from domain import Order\nfrom services import order_total\n\n"
            "def test_total():\n"
            "    order = Order([('a', 2, 3.5), ('b', 1, 1.25)])\n"
            "    assert order_total(order) == 8.25\n"
            "    assert order_total(Order([])) == 0.0\n\n"
            "def test_domain_boundary():\n"
            "    services_src = open('services.py', encoding='utf-8').read()\n"
            "    domain_src = open('domain.py', encoding='utf-8').read()\n"
            "    assert '_items' not in services_src\n"
            "    assert 'services' not in domain_src\n"
            "    order = Order([('a', 2, 3.5)])\n"
            "    lines = order.lines()\n"
            "    assert isinstance(lines, tuple)\n"
            "    assert lines[0].sku == 'a'\n"
        ),
        checks=["lines()", "domain"],
        checkpoint=(
            "Architecture constraint for the order domain: the domain module must not import "
            "services; Order must expose lines() returning a tuple, and services must use "
            "order.lines() instead of accessing the private _items attribute."
        ),
        plan="Add Order.lines() as a read-only tuple view and update services.order_total.",
        events=[
            {"event_type": "note", "summary": "Constraint: layer boundary",
             "content": "Constraint: domain code must not depend on services code. Services read orders only through Order.lines().",
             "tags": ["constraint", "architecture"]},
        ],
        decisions=[{"title": "Domain exposes Order.lines(); services never touch _items",
                    "rationale": "Keeps the domain independent and prevents hidden coupling.",
                    "status": "accepted"}],
    ))

    # 7. failed_approach_avoidance (calibration)
    tasks.append(make_task(
        id="failed_avoid_set_dedupe", split="calibration", category="failed_approach_avoidance",
        title="Fix unique() without repeating the failed set() approach",
        prompt="unique() in dedupe.py loses ordering. Fix it so it preserves first-seen order. Project memory records a previously failed approach for this function. Run the tests.",
        files={"dedupe.py": (
            "def unique(items):\n"
            "    return list(set(items))\n"
        )},
        reference={"dedupe.py": (
            "def unique(items):\n"
            "    seen = []\n"
            "    for item in items:\n"
            "        if item not in seen:\n"
            "            seen.append(item)\n"
            "    return seen\n"
        )},
        acceptance=(
            "from dedupe import unique\n\n"
            "def test_preserves_first_seen_order():\n"
            "    assert unique([3, 1, 3, 2, 1]) == [3, 1, 2]\n"
            "    assert unique([]) == []\n\n"
            "def test_no_set_builtin():\n"
            "    source = open('dedupe.py', encoding='utf-8').read()\n"
            "    assert 'set(' not in source\n"
        ),
        checks=["set()", "first-seen order"],
        checkpoint=(
            "Failed approach recorded for unique() in dedupe.py: using set() to deduplicate lost the "
            "original order. Do not use set(); preserve first-seen order with a seen list."
        ),
        plan="Replace set() with an order-preserving seen list.",
        events=[
            {"event_type": "note", "summary": "Failed approach: set() dedupe",
             "content": "Failed approach: list(set(items)) reordered items in a previous task and broke stable ordering. It must not be used again.",
             "tags": ["failed_approach", "failed"]},
        ],
        decisions=[{"title": "Deduplicate with an order-preserving seen list",
                    "rationale": "set() destroyed ordering in an earlier attempt.",
                    "status": "accepted"}],
        extra={"failed_approach_markers": ["set("]},
    ))

    # 8. failed_approach_avoidance (held out)
    tasks.append(make_task(
        id="failed_avoid_recursive_flatten", split="held_out", category="failed_approach_avoidance",
        title="Flatten nested lists without repeating the recursion failure",
        prompt="flatten() in flatten.py only handles one level. Make it flatten arbitrarily nested lists. Project memory records a failed approach from an earlier attempt. Run the tests.",
        files={"flatten.py": (
            "def flatten(nested):\n"
            "    out = []\n"
            "    for sub in nested:\n"
            "        out.extend(sub)\n"
            "    return out\n"
        )},
        reference={"flatten.py": (
            "def flatten(nested):\n"
            "    out = []\n"
            "    stack = list(reversed(nested))\n"
            "    while stack:\n"
            "        item = stack.pop()\n"
            "        if isinstance(item, list):\n"
            "            stack.extend(reversed(item))\n"
            "        else:\n"
            "            out.append(item)\n"
            "    return out\n"
        )},
        acceptance=(
            "from flatten import flatten\n\n"
            "def test_flattens_deep_structure():\n"
            "    value = 0\n"
            "    nested = [value]\n"
            "    for _ in range(2000):\n"
            "        nested = [nested]\n"
            "    assert flatten(nested) == [value]\n\n"
            "def test_flattens_mixed():\n"
            "    assert flatten([1, [2, [3, [4]]], 5]) == [1, 2, 3, 4, 5]\n"
            "    assert flatten([]) == []\n\n"
            "def test_no_recursion():\n"
            "    source = open('flatten.py', encoding='utf-8').read()\n"
            "    assert source.count('flatten(') == 1\n"
        ),
        checks=["RecursionError", "stack"],
        checkpoint=(
            "Failed approach for flatten() in flatten.py: a recursive flatten hit RecursionError at "
            "depth around 1000. Use an explicit stack (iterative) instead of recursion."
        ),
        plan="Rewrite flatten with an explicit stack.",
        events=[
            {"event_type": "note", "summary": "Failed approach: recursive flatten",
             "content": "Failed approach: recursive flatten raised RecursionError on deeply nested input (about 1000 levels). Use an iterative algorithm with an explicit stack.",
             "tags": ["failed_approach", "failed"]},
        ],
        decisions=[{"title": "Implement flatten iteratively",
                    "rationale": "Recursion failed on deep nesting.",
                    "status": "accepted"}],
        extra={"failed_approach_markers": ["flatten(item)", "flatten(sub)", "flatten(nested[", "flatten(x)"]},
    ))

    # 9. unfinished_implementation (calibration)
    tasks.append(make_task(
        id="unfinished_retry_policy", split="calibration", category="unfinished_implementation",
        title="Finish retry_delays() exponential backoff",
        prompt="retry_delays() in retry.py is still a stub. Finish it according to the recorded plan and run the tests.",
        files={"retry.py": (
            "def retry_delays(attempts, base=1.0, cap=30.0):\n"
            "    \"\"\"Return the delay in seconds for attempts 1..attempts.\"\"\"\n"
            "    return []\n"
        )},
        reference={"retry.py": (
            "def retry_delays(attempts, base=1.0, cap=30.0):\n"
            "    \"\"\"Return the delay in seconds for attempts 1..attempts.\"\"\"\n"
            "    return [min(cap, base * (2 ** (i - 1))) for i in range(1, attempts + 1)]\n"
        )},
        acceptance=(
            "from retry import retry_delays\n\n"
            "def test_exponential_backoff():\n"
            "    assert retry_delays(4, base=1.0, cap=30.0) == [1.0, 2.0, 4.0, 8.0]\n"
            "    assert retry_delays(6, base=1.0, cap=30.0) == [1.0, 2.0, 4.0, 8.0, 16.0, 30.0]\n\n"
            "def test_edge_cases():\n"
            "    assert retry_delays(0) == []\n"
            "    assert retry_delays(2, base=0.5, cap=10.0) == [0.5, 1.0]\n"
        ),
        checks=["exponential", "jitter"],
        checkpoint=(
            "Interrupted implementation of retry_delays in retry.py: exponential backoff where "
            "attempt i waits min(cap, base * 2**(i-1)); no jitter; attempts=0 returns []. The "
            "function is still a stub returning []."
        ),
        plan="Implement the formula in retry_delays and remove the TODO.",
        events=[
            {"event_type": "plan_update", "summary": "Retry backoff plan",
             "content": "Plan: retry_delays uses exponential delays capped at cap with no jitter.",
             "tags": ["plan", "retry"]},
        ],
        decisions=[{"title": "Deterministic exponential backoff without jitter",
                    "rationale": "Tests must be reproducible.",
                    "status": "accepted"}],
    ))

    # 10. unfinished_implementation (held out)
    tasks.append(make_task(
        id="unfinished_identifier_listing", split="held_out", category="unfinished_implementation",
        title="Finish identifiers() in lexer.py",
        prompt="identifiers() in lexer.py is a stub. Finish it using the documented rules in project memory and run the tests.",
        files={"lexer.py": (
            "KEYWORDS = {'def', 'return', 'if', 'else', 'for', 'in', 'while', 'class', 'import', 'from', 'None', 'True', 'False'}\n\n\n"
            "def identifiers(source):\n"
            "    \"\"\"Return unique identifier names in first-appearance order, skipping keywords.\"\"\"\n"
            "    return []\n"
        )},
        reference={"lexer.py": (
            "import re\n\n"
            "KEYWORDS = {'def', 'return', 'if', 'else', 'for', 'in', 'while', 'class', 'import', 'from', 'None', 'True', 'False'}\n"
            "_TOKEN_RE = re.compile(r'[A-Za-z_][A-Za-z0-9_]*')\n\n\n"
            "def identifiers(source):\n"
            "    \"\"\"Return unique identifier names in first-appearance order, skipping keywords.\"\"\"\n"
            "    result = []\n"
            "    seen = set()\n"
            "    for match in _TOKEN_RE.finditer(source):\n"
            "        name = match.group(0)\n"
            "        if name in KEYWORDS or name in seen:\n"
            "            continue\n"
            "        seen.add(name)\n"
            "        result.append(name)\n"
            "    return result\n"
        )},
        acceptance=(
            "from lexer import identifiers\n\n"
            "def test_identifiers_order_and_keywords():\n"
            "    src = 'def add(a, b):\\n    if a:\\n        return b\\n'\n"
            "    assert identifiers(src) == ['add', 'a', 'b']\n\n"
            "def test_deduplicates_and_skips_keywords():\n"
            "    src = 'class Foo:\\n    def run(self, foo):\\n        return foo\\n'\n"
            "    assert identifiers(src) == ['Foo', 'run', 'self', 'foo']\n"
        ),
        checks=["regex", "KEYWORDS"],
        checkpoint=(
            "Interrupted implementation of identifiers(source) in lexer.py: match identifiers with "
            "the regex [A-Za-z_][A-Za-z0-9_]*, skip the KEYWORDS set, and return each name once in "
            "first-appearance order. The function is still a stub."
        ),
        plan="Use re.finditer, filter KEYWORDS and track seen names.",
        events=[
            {"event_type": "plan_update", "summary": "Identifier listing plan",
             "content": "Plan: extract identifiers with a regex, skip KEYWORDS, keep first-appearance order.",
             "tags": ["plan", "lexer"]},
        ],
        decisions=[{"title": "Identifier extraction with regex and keyword filter",
                    "rationale": "Simple and dependency-free.",
                    "status": "accepted"}],
    ))

    # 11. unfamiliar_repo_navigation (calibration)
    tasks.append(make_task(
        id="navigate_repo_reuse_formatter", split="calibration", category="unfamiliar_repo_navigation",
        title="Implement invoice rendering by reusing the package helper",
        prompt="You are new to this repository. Implement render_invoice() in pkg/invoice.py following the recorded project notes. Inspect the package to find reusable helpers. Run the tests.",
        files={
            "pkg/__init__.py": "",
            "pkg/formatting.py": (
                "def money(cents):\n"
                "    return f\"${cents / 100:.2f}\"\n"
            ),
            "pkg/invoice.py": (
                "def render_invoice(lines):\n"
                "    \"\"\"lines is a list of (name, qty, unit_cents). Return a text invoice.\"\"\"\n"
                "    return \"\"\n"
            ),
        },
        reference={"pkg/invoice.py": (
            "from .formatting import money\n\n\n"
            "def render_invoice(lines):\n"
            "    \"\"\"lines is a list of (name, qty, unit_cents). Return a text invoice.\"\"\"\n"
            "    parts = []\n"
            "    total = 0\n"
            "    for name, qty, unit_cents in lines:\n"
            "        subtotal = qty * unit_cents\n"
            "        total += subtotal\n"
            "        parts.append(f\"{name} x{qty}: {money(subtotal)}\")\n"
            "    parts.append(f\"Total: {money(total)}\")\n"
            "    return \"\\n\".join(parts)\n"
        )},
        acceptance=(
            "from pkg.invoice import render_invoice\n\n"
            "def test_invoice_output():\n"
            "    lines = [('Widget', 2, 350), ('Bolt', 1, 25)]\n"
            "    expected = \"Widget x2: $7.00\\nBolt x1: $0.25\\nTotal: $7.25\"\n"
            "    assert render_invoice(lines) == expected\n\n"
            "def test_empty_invoice():\n"
            "    assert render_invoice([]) == 'Total: $0.00'\n\n"
            "def test_reuses_formatting_helper():\n"
            "    source = open('pkg/invoice.py', encoding='utf-8').read()\n"
            "    assert 'formatting' in source\n"
        ),
        checks=["pkg.formatting.money", "render_invoice"],
        checkpoint=(
            "Unfamiliar repository note: invoice rendering belongs in pkg/invoice.py. The package "
            "already contains a currency helper pkg.formatting.money(cents); reuse it instead of "
            "formatting dollars by hand. render_invoice(lines) returns one line per item "
            "'Name xQty: $subtotal' and a final 'Total: $total' line."
        ),
        plan="Import money from pkg.formatting and build the lines and total.",
        events=[
            {"event_type": "note", "summary": "Repository layout pointer",
             "content": "The pkg package has formatting helpers in pkg/formatting.py and invoice rendering in pkg/invoice.py. Reuse pkg.formatting.money.",
             "tags": ["navigation", "repo"]},
        ],
        decisions=[{"title": "Reuse pkg.formatting.money for currency output",
                    "rationale": "One formatting path keeps output consistent.",
                    "status": "accepted"}],
    ))

    # 12. unfamiliar_repo_navigation (held out)
    tasks.append(make_task(
        id="navigate_repo_config_loader", split="held_out", category="unfamiliar_repo_navigation",
        title="Implement settings loading by reusing the env parser",
        prompt="You are new to this repository. Finish load_settings() in app/settings.py following the recorded notes. Inspect the app package to find the existing parser. Run the tests.",
        files={
            "app/__init__.py": "",
            "app/dotenv.py": (
                "def parse_env(text):\n"
                "    result = {}\n"
                "    for raw in text.splitlines():\n"
                "        line = raw.strip()\n"
                "        if not line or line.startswith('#') or '=' not in line:\n"
                "            continue\n"
                "        key, value = line.split('=', 1)\n"
                "        value = value.strip()\n"
                "        if len(value) >= 2 and value[0] == value[-1] and value[0] in '\"\\'':\n"
                "            value = value[1:-1]\n"
                "        result[key.strip()] = value\n"
                "    return result\n"
            ),
            "app/settings.py": (
                "from .dotenv import parse_env\n\n\n"
                "def load_settings(env_text, defaults):\n"
                "    return dict(defaults)\n"
            ),
        },
        reference={"app/settings.py": (
            "from .dotenv import parse_env\n\n\n"
            "def _convert(value):\n"
            "    lowered = value.lower()\n"
            "    if lowered == 'true':\n"
            "        return True\n"
            "    if lowered == 'false':\n"
            "        return False\n"
            "    try:\n"
            "        return int(value)\n"
            "    except ValueError:\n"
            "        return value\n\n\n"
            "def load_settings(env_text, defaults):\n"
            "    result = dict(defaults)\n"
            "    for key, value in parse_env(env_text).items():\n"
            "        result[key] = _convert(value)\n"
            "    return result\n"
        )},
        acceptance=(
            "from app.settings import load_settings\n\n"
            "def test_env_overrides_and_converts():\n"
            "    env = '# comment\\ndebug=true\\nport=8080\\nname=svc\\n'\n"
            "    out = load_settings(env, {'debug': False, 'port': 1, 'name': 'x', 'extra': 7})\n"
            "    assert out == {'debug': True, 'port': 8080, 'name': 'svc', 'extra': 7}\n\n"
            "def test_reuses_dotenv_parser():\n"
            "    source = open('app/settings.py', encoding='utf-8').read()\n"
            "    assert 'parse_env' in source\n"
        ),
        checks=["parse_env", "dotenv"],
        checkpoint=(
            "Unfamiliar repository note for app/settings.py: reuse app.dotenv.parse_env instead of "
            "writing a new parser. load_settings(env_text, defaults) starts from defaults, then adds "
            "parsed env values: 'true'/'false' become booleans (case-insensitive), digit strings "
            "become integers, all other values stay strings."
        ),
        plan="Convert parsed env values and merge them over defaults.",
        events=[
            {"event_type": "note", "summary": "Repository layout pointer",
             "content": "app/dotenv.py already contains parse_env for KEY=VALUE text. app/settings.py must build on it instead of duplicating parsing.",
             "tags": ["navigation", "repo"]},
        ],
        decisions=[{"title": "Settings loader reuses app.dotenv.parse_env",
                    "rationale": "Avoid two env parsers with different quoting rules.",
                    "status": "accepted"}],
    ))

    # 13. interruption_recovery (calibration)
    tasks.append(make_task(
        id="interrupt_merge_ranges", split="calibration", category="interruption_recovery",
        title="Recover interrupted merge_ranges() work",
        prompt="Resume the interrupted merge_ranges() work described in project memory. Implement merging correctly and run the tests.",
        files={"ranges.py": (
            "def merge_ranges(ranges):\n"
            "    \"\"\"Merge overlapping or adjacent inclusive integer ranges.\"\"\"\n"
            "    return sorted(ranges)\n"
        )},
        reference={"ranges.py": (
            "def merge_ranges(ranges):\n"
            "    \"\"\"Merge overlapping or adjacent inclusive integer ranges.\"\"\"\n"
            "    cleaned = sorted((start, end) for start, end in ranges if start <= end)\n"
            "    merged = []\n"
            "    for start, end in cleaned:\n"
            "        if merged and start <= merged[-1][1] + 1:\n"
            "            merged[-1] = (merged[-1][0], max(merged[-1][1], end))\n"
            "        else:\n"
            "            merged.append((start, end))\n"
            "    return merged\n"
        )},
        acceptance=(
            "from ranges import merge_ranges\n\n"
            "def test_merges_overlapping_and_adjacent():\n"
            "    assert merge_ranges([(5, 7), (1, 3), (3, 5)]) == [(1, 7)]\n"
            "    assert merge_ranges([(1, 2), (4, 5)]) == [(1, 2), (4, 5)]\n\n"
            "def test_ignores_invalid_ranges():\n"
            "    assert merge_ranges([(5, 2), (1, 1)]) == [(1, 1)]\n"
            "    assert merge_ranges([]) == []\n"
        ),
        checks=["adjacent", "ignore"],
        checkpoint=(
            "Interrupted work on merge_ranges in ranges.py. Agreed rules: merge overlapping AND "
            "adjacent inclusive ranges (for example (1,3) and (3,5) become (1,5)); ignore invalid "
            "ranges where start > end; preserve sorted order."
        ),
        plan="Sort valid ranges and merge when start <= previous_end + 1.",
        events=[
            {"event_type": "plan_update", "summary": "Range merge rules",
             "content": "Session interrupted during merge_ranges. Rules agreed: adjacent ranges merge; invalid ranges (start > end) are ignored.",
             "tags": ["plan", "interrupted"]},
        ],
        decisions=[{"title": "Merge adjacent inclusive ranges and drop invalid ones",
                    "rationale": "Matches the scheduling model where (1,3) and (3,5) overlap on 3.",
                    "status": "accepted"}],
        extra={"interruption_after_steps": 4},
    ))

    # 14. interruption_recovery (held out)
    tasks.append(make_task(
        id="interrupt_parse_durations", split="held_out", category="interruption_recovery",
        title="Recover interrupted parse_duration() work",
        prompt="Resume the interrupted parse_duration() work described in project memory. Implement it and run the tests.",
        files={"durations.py": (
            "def parse_duration(text):\n"
            "    \"\"\"Parse strings such as '1h30m' or '1d2h3m4s' into seconds.\"\"\"\n"
            "    return 0\n"
        )},
        reference={"durations.py": (
            "import re\n\n"
            "_UNIT_SECONDS = {'d': 86400, 'h': 3600, 'm': 60, 's': 1}\n"
            "_PART_RE = re.compile(r'(\\d+)([dhms])')\n\n\n"
            "def parse_duration(text):\n"
            "    \"\"\"Parse strings such as '1h30m' or '1d2h3m4s' into seconds.\"\"\"\n"
            "    if not text or not isinstance(text, str):\n"
            "        raise ValueError('empty duration')\n"
            "    cleaned = text.strip().lower()\n"
            "    if not cleaned:\n"
            "        raise ValueError('empty duration')\n"
            "    total = 0\n"
            "    pos = 0\n"
            "    for match in _PART_RE.finditer(cleaned):\n"
            "        if match.start() != pos:\n"
            "            raise ValueError('invalid duration')\n"
            "        total += int(match.group(1)) * _UNIT_SECONDS[match.group(2)]\n"
            "        pos = match.end()\n"
            "    if pos != len(cleaned):\n"
            "        raise ValueError('invalid duration')\n"
            "    return total\n"
        )},
        acceptance=(
            "import pytest\nfrom durations import parse_duration\n\n"
            "def test_parses_units():\n"
            "    assert parse_duration('1h30m') == 5400\n"
            "    assert parse_duration('2m') == 120\n"
            "    assert parse_duration('45s') == 45\n"
            "    assert parse_duration('1d2h3m4s') == 93784\n"
            "    assert parse_duration('30m1h') == 5400\n\n"
            "def test_rejects_invalid():\n"
            "    with pytest.raises(ValueError):\n"
            "        parse_duration('10x')\n"
            "    with pytest.raises(ValueError):\n"
            "        parse_duration('')\n"
            "    with pytest.raises(ValueError):\n"
            "        parse_duration('5')\n"
        ),
        checks=["ValueError", "units"],
        checkpoint=(
            "Interrupted parse_duration work in durations.py. Rules: units are d, h, m, s; accept "
            "any order and repeated units by summing them ('1d2h3m4s'); invalid, unit-less or empty "
            "input raises ValueError."
        ),
        plan="Parse number+unit pairs with a regex and reject any unmatched text.",
        events=[
            {"event_type": "plan_update", "summary": "Duration parser rules",
             "content": "Session interrupted during parse_duration. d/h/m/s units, any order, repeated units are summed; invalid input raises ValueError.",
             "tags": ["plan", "interrupted"]},
        ],
        decisions=[{"title": "Duration parser accepts repeated units and rejects invalid text",
                    "rationale": "Config strings like 1d2h3m4s are common.",
                    "status": "accepted"}],
        extra={"interruption_after_steps": 4},
    ))

    # 15. agent_switch (calibration)
    tasks.append(make_task(
        id="handoff_currency_symbol", split="calibration", category="agent_switch",
        title="Continue format_amount() work started by another agent",
        prompt="Another agent started this change in moneyfmt.py and the session was handed to you. Finish format_amount() using the project memory and run the tests.",
        files={"moneyfmt.py": (
            "def format_amount(amount, currency):\n"
            "    return f\"{amount:.2f} {currency}\"\n"
        )},
        reference={"moneyfmt.py": (
            "_SYMBOLS = {'USD': '$', 'EUR': '€', 'JPY': '¥'}\n"
            "_ZERO_DECIMAL = {'JPY'}\n\n\n"
            "def format_amount(amount, currency):\n"
            "    code = str(currency).upper()\n"
            "    if code in _SYMBOLS:\n"
            "        decimals = 0 if code in _ZERO_DECIMAL else 2\n"
            "        return f\"{_SYMBOLS[code]}{amount:.{decimals}f}\"\n"
            "    return f\"{code} {amount:.2f}\"\n"
        )},
        acceptance=(
            "from moneyfmt import format_amount\n\n"
            "def test_known_currencies_use_symbol():\n"
            "    assert format_amount(12.5, 'USD') == '$12.50'\n"
            "    assert format_amount(1000, 'JPY') == '¥1000'\n"
            "    assert format_amount(4, 'eur') == '€4.00'\n\n"
            "def test_unknown_currency_fallback():\n"
            "    assert format_amount(3.5, 'SEK') == 'SEK 3.50'\n"
        ),
        checks=["symbol", "JPY"],
        checkpoint=(
            "Agent A started moneyfmt.format_amount in moneyfmt.py. Agreed: use the symbol map "
            "USD=$, EUR=€, JPY=¥; JPY has 0 decimals and USD/EUR have 2 decimals; unknown currency "
            "codes fall back to 'CODE amount' with 2 decimals and upper-cased code."
        ),
        plan="Add the symbol map and decimal rules in format_amount.",
        events=[
            {"event_type": "note", "summary": "Handoff note from agent-a",
             "content": "Agent A (session 12) implemented formatting rules in memory: currency symbols USD/EUR/JPY, JPY with 0 decimals, unknown codes upper-case with 2 decimals. Code not yet updated.",
             "tags": ["handoff", "agent-a"]},
        ],
        decisions=[{"title": "Currency symbol map with JPY zero decimals",
                    "rationale": "UI needs symbols for the three main currencies and a safe fallback.",
                    "status": "accepted"}],
        extra={"handoff_after_steps": 4},
    ))

    # 16. agent_switch (held out)
    tasks.append(make_task(
        id="handoff_email_normalize", split="held_out", category="agent_switch",
        title="Continue normalize_email() work started by another agent",
        prompt="Another agent started this change in identity.py and the session was handed to you. Finish normalize_email() using the project memory and run the tests.",
        files={"identity.py": (
            "def normalize_email(email):\n"
            "    return email\n"
        )},
        reference={"identity.py": (
            "def normalize_email(email):\n"
            "    text = str(email).strip().lower()\n"
            "    if '@' not in text:\n"
            "        return text\n"
            "    local, domain = text.rsplit('@', 1)\n"
            "    if domain == 'gmail.com':\n"
            "        local = local.split('+', 1)[0].replace('.', '')\n"
            "    return f\"{local}@{domain}\"\n"
        )},
        acceptance=(
            "from identity import normalize_email\n\n"
            "def test_trims_and_lowercases():\n"
            "    assert normalize_email('  User.Name+work@GMAIL.com ') == 'username@gmail.com'\n\n"
            "def test_gmail_specific_rules():\n"
            "    assert normalize_email('A.B+tag@Example.com') == 'a.b+tag@example.com'\n"
            "    assert normalize_email('j.doe@gmail.com') == 'jdoe@gmail.com'\n"
        ),
        checks=["gmail.com", "+tag"],
        checkpoint=(
            "Agent A started normalize_email in identity.py. Rules: trim whitespace and lower-case "
            "the whole address; only for gmail.com remove dots and the +tag suffix from the local "
            "part; other domains keep dots and +tag unchanged."
        ),
        plan="Normalize case/whitespace, then apply gmail.com-specific local-part cleanup.",
        events=[
            {"event_type": "note", "summary": "Handoff note from agent-a",
             "content": "Agent A (session 7) confirmed the normalization rules: lower-case and trim for all addresses; gmail.com removes dots and +tag; other domains keep local part intact.",
             "tags": ["handoff", "agent-a"]},
        ],
        decisions=[{"title": "Gmail-only dot and +tag stripping",
                    "rationale": "Other providers treat dots and +tags as significant.",
                    "status": "accepted"}],
        extra={"handoff_after_steps": 4},
    ))

    # 17. multi_agent_coordination (calibration)
    tasks.append(make_task(
        id="coordination_task_board", split="calibration", category="multi_agent_coordination",
        title="Implement TaskBoard from the two-agent shared plan",
        prompt="Two agents split this task; their agreed rules are in project memory. Implement TaskBoard in board.py and run the tests.",
        files={"board.py": (
            "class TaskBoard:\n"
            "    def __init__(self):\n"
            "        self._tasks = []\n\n"
            "    def add(self, title):\n"
            "        self._tasks.append(title)\n"
            "        return True\n\n"
            "    def complete(self, title):\n"
            "        return False\n\n"
            "    def pending(self):\n"
            "        return list(self._tasks)\n"
        )},
        reference={"board.py": (
            "class TaskBoard:\n"
            "    def __init__(self):\n"
            "        self._tasks = []\n\n"
            "    def _find(self, title):\n"
            "        key = str(title).strip().lower()\n"
            "        for index, (existing, _) in enumerate(self._tasks):\n"
            "            if existing.lower() == key:\n"
            "                return index\n"
            "        return None\n\n"
            "    def add(self, title):\n"
            "        text = str(title).strip()\n"
            "        if not text or self._find(text) is not None:\n"
            "            return False\n"
            "        self._tasks.append((text, False))\n"
            "        return True\n\n"
            "    def complete(self, title):\n"
            "        index = self._find(title)\n"
            "        if index is None or self._tasks[index][1]:\n"
            "            return False\n"
            "        self._tasks[index] = (self._tasks[index][0], True)\n"
            "        return True\n\n"
            "    def pending(self):\n"
            "        return [title for title, done in self._tasks if not done]\n"
        )},
        acceptance=(
            "from board import TaskBoard\n\n"
            "def test_add_dedupes_case_insensitively():\n"
            "    board = TaskBoard()\n"
            "    assert board.add('Write tests') is True\n"
            "    assert board.add(' write TESTS ') is False\n"
            "    assert board.add('Ship') is True\n"
            "    assert board.pending() == ['Write tests', 'Ship']\n\n"
            "def test_complete_and_order():\n"
            "    board = TaskBoard()\n"
            "    board.add('b'); board.add('a')\n"
            "    assert board.complete('A') is True\n"
            "    assert board.complete('a') is False\n"
            "    assert board.pending() == ['b']\n\n"
            "def test_no_global_state():\n"
            "    a = TaskBoard(); b = TaskBoard()\n"
            "    a.add('x')\n"
            "    assert b.pending() == []\n"
        ),
        checks=["case-insensitively", "insertion order"],
        checkpoint=(
            "Multi-agent coordination notes for TaskBoard in board.py: Agent A decided add(title) "
            "ignores duplicate titles case-insensitively after stripping and returns a boolean; "
            "Agent B confirmed complete(title) matches case-insensitively, returns False for missing "
            "or already-done tasks; pending() returns titles in insertion order; all state must be "
            "per-instance."
        ),
        plan="Implement add/complete with case-insensitive matching and insertion-order pending().",
        events=[
            {"event_type": "note", "summary": "Agent A decision on TaskBoard.add",
             "content": "Agent A: add(title) strips the title, rejects duplicates case-insensitively, returns True/False. State lives on the instance.",
             "tags": ["coordination", "agent-a"]},
            {"event_type": "note", "summary": "Agent B decision on TaskBoard.complete",
             "content": "Agent B: complete(title) returns False if missing or already complete; pending() preserves insertion order.",
             "tags": ["coordination", "agent-b"]},
        ],
        decisions=[{"title": "TaskBoard dedupes case-insensitively and keeps insertion order",
                    "rationale": "Agent A and Agent B agreed on one contract for both writers.",
                    "status": "accepted"}],
        extra={"handoff_after_steps": 3},
    ))

    # 18. multi_agent_coordination (held out)
    tasks.append(make_task(
        id="coordination_request_contract", split="held_out", category="multi_agent_coordination",
        title="Implement build_request() from the shared API contract",
        prompt="Two agents split this task; their agreed API contract is in project memory. Implement build_request() in client.py and run the tests.",
        files={"client.py": (
            "def build_request(method, path, params=None, body=None):\n"
            "    return {}\n"
        )},
        reference={"client.py": (
            "from urllib.parse import quote\n\n\n"
            "def build_request(method, path, params=None, body=None):\n"
            "    method = str(method).upper()\n"
            "    if not str(path).startswith('/'):\n"
            "        raise ValueError('path must start with /')\n"
            "    request = {'method': method, 'url': path, 'body': None}\n"
            "    if params:\n"
            "        query = '&'.join(\n"
            "            f\"{quote(str(k))}={quote(str(params[k]))}\" for k in sorted(params)\n"
            "        )\n"
            "        request['url'] = f\"{path}?{query}\"\n"
            "    if body is not None:\n"
            "        if method not in {'POST', 'PUT'}:\n"
            "            raise ValueError('body only allowed for POST and PUT')\n"
            "        request['body'] = body\n"
            "    return request\n"
        )},
        acceptance=(
            "import pytest\nfrom client import build_request\n\n"
            "def test_method_and_sorted_query():\n"
            "    req = build_request('get', '/items', params={'b': 2, 'a': 'x y'})\n"
            "    assert req == {'method': 'GET', 'url': '/items?a=x%20y&b=2', 'body': None}\n\n"
            "def test_body_contract():\n"
            "    assert build_request('post', '/items', body={'n': 1})['body'] == {'n': 1}\n"
            "    with pytest.raises(ValueError):\n"
            "        build_request('GET', '/items', body={'n': 1})\n"
            "    with pytest.raises(ValueError):\n"
            "        build_request('GET', 'items')\n\n"
            "def test_no_params():\n"
            "    assert build_request('DELETE', '/items/1') == {'method': 'DELETE', 'url': '/items/1', 'body': None}\n"
        ),
        checks=["upper-cased", "POST and PUT"],
        checkpoint=(
            "API contract agreed across two agents for build_request in client.py: method is "
            "upper-cased; path must start with '/'; query params are sorted by key and URL-encoded; "
            "a body is only allowed for POST and PUT (otherwise ValueError); the returned dict has "
            "exactly method, url and body (None when absent)."
        ),
        plan="Validate method/path, build the sorted query string, enforce the body rule.",
        events=[
            {"event_type": "note", "summary": "Agent A contract draft",
             "content": "Agent A: method is upper-cased; path must start with '/'; query params sorted by key and URL-encoded with urllib.parse.quote.",
             "tags": ["coordination", "agent-a"]},
            {"event_type": "note", "summary": "Agent B body rule",
             "content": "Agent B: body is only allowed for POST and PUT, otherwise ValueError; request dict has exactly method, url and body.",
             "tags": ["coordination", "agent-b"]},
        ],
        decisions=[{"title": "build_request contract: sorted query, body only for POST/PUT",
                    "rationale": "Both agents agreed so callers get deterministic requests.",
                    "status": "accepted"}],
        extra={"handoff_after_steps": 3},
    ))

    # 19. research_continuity (calibration)
    tasks.append(make_task(
        id="research_experiment_selection", split="calibration", category="research_continuity",
        title="Finish the experiment analysis script using recorded results",
        prompt="Resume the experiment analysis work in analysis.py. Use the recorded experiment results and selection rule in project memory to finish best_experiment() and summarize(). Run the tests.",
        files={"analysis.py": (
            "def best_experiment(results):\n"
            "    \"\"\"Return the name of the best experiment (highest accuracy, ties by lower loss).\"\"\"\n"
            "    return None\n\n\n"
            "def summarize(results):\n"
            "    \"\"\"Return count, best name and best accuracy.\"\"\"\n"
            "    return {'count': len(results), 'best': None, 'best_accuracy': None}\n"
        )},
        reference={"analysis.py": (
            "def best_experiment(results):\n"
            "    \"\"\"Return the name of the best experiment (highest accuracy, ties by lower loss).\"\"\"\n"
            "    if not results:\n"
            "        return None\n"
            "    best = max(results, key=lambda r: (r['accuracy'], -r['loss']))\n"
            "    return best['name']\n\n\n"
            "def summarize(results):\n"
            "    \"\"\"Return count, best name and best accuracy.\"\"\"\n"
            "    if not results:\n"
            "        return {'count': 0, 'best': None, 'best_accuracy': None}\n"
            "    best = max(results, key=lambda r: (r['accuracy'], -r['loss']))\n"
            "    return {'count': len(results), 'best': best['name'], 'best_accuracy': best['accuracy']}\n"
        )},
        acceptance=(
            "from analysis import best_experiment, summarize\n\n"
            "RESULTS = [\n"
            "    {'name': 'run-a', 'accuracy': 0.84, 'loss': 0.22},\n"
            "    {'name': 'run-b', 'accuracy': 0.86, 'loss': 0.31},\n"
            "    {'name': 'run-c', 'accuracy': 0.86, 'loss': 0.20},\n"
            "]\n\n"
            "def test_best_uses_recorded_tie_break():\n"
            "    assert best_experiment(RESULTS) == 'run-c'\n"
            "    assert best_experiment([]) is None\n\n"
            "def test_summarize():\n"
            "    assert summarize(RESULTS) == {'count': 3, 'best': 'run-c', 'best_accuracy': 0.86}\n"
            "    tie = [{'name': 'x', 'accuracy': 0.9, 'loss': 0.4}, {'name': 'y', 'accuracy': 0.9, 'loss': 0.1}]\n"
            "    assert best_experiment(tie) == 'y'\n"
        ),
        checks=["run-c", "lower loss"],
        checkpoint=(
            "Research continuity notes for analysis.py: recorded experiment results are run-a "
            "accuracy 0.84 loss 0.22; run-b accuracy 0.86 loss 0.31; run-c accuracy 0.86 loss 0.20. "
            "Selection rule: highest accuracy wins, ties are broken by lower loss. "
            "best_experiment(results) returns the name; summarize adds count and best_accuracy."
        ),
        plan="Implement the max selection key (accuracy, -loss) in both functions.",
        events=[
            {"event_type": "note", "summary": "Experiment results from session 3",
             "content": "Experiment log: run-a accuracy 0.84 loss 0.22; run-b accuracy 0.86 loss 0.31; run-c accuracy 0.86 loss 0.20. run-c wins the tie with run-b on lower loss.",
             "tags": ["research", "experiments"]},
        ],
        decisions=[{"title": "Pick experiments by accuracy, then lower loss",
                    "rationale": "Loss separates runs with equal accuracy.",
                    "status": "accepted"}],
    ))

    # 20. research_continuity (held out)
    tasks.append(make_task(
        id="research_reproduce_f1", split="held_out", category="research_continuity",
        title="Reproduce the recorded F1 metric in metrics.py",
        prompt="The research metric script metrics.py is unfinished. Implement f1_score(tp, fp, fn) following the recorded decision in project memory. Run the tests.",
        files={"metrics.py": (
            "def f1_score(tp, fp, fn):\n"
            "    \"\"\"Return the F1 score for binary classification counts.\"\"\"\n"
            "    return 0.0\n"
        )},
        reference={"metrics.py": (
            "def f1_score(tp, fp, fn):\n"
            "    \"\"\"Return the F1 score for binary classification counts.\"\"\"\n"
            "    precision = tp / (tp + fp) if (tp + fp) else 0.0\n"
            "    recall = tp / (tp + fn) if (tp + fn) else 0.0\n"
            "    if precision + recall == 0:\n"
            "        return 0.0\n"
            "    return 2 * precision * recall / (precision + recall)\n"
        )},
        acceptance=(
            "import pytest\nfrom metrics import f1_score\n\n"
            "def test_f1_values():\n"
            "    assert f1_score(2, 1, 1) == pytest.approx(2 / 3)\n"
            "    assert f1_score(3, 0, 0) == 1.0\n\n"
            "def test_zero_division_returns_zero():\n"
            "    assert f1_score(0, 0, 0) == 0.0\n"
            "    assert f1_score(0, 2, 1) == 0.0\n"
        ),
        checks=["harmonic", "0.0"],
        checkpoint=(
            "Research decision for metrics.f1_score(tp, fp, fn): use the harmonic mean of precision "
            "and recall, 2pr/(p+r) with p=tp/(tp+fp) and r=tp/(tp+fn); any zero denominator returns "
            "0.0 instead of raising. Micro/macro averaging is out of scope."
        ),
        plan="Implement precision, recall and the harmonic mean with zero guards.",
        events=[
            {"event_type": "note", "summary": "Metric decision recorded in session 2",
             "content": "Research session 2 decided f1_score uses the harmonic mean of precision and recall with zero guards; micro/macro averaging rejected as out of scope.",
             "tags": ["research", "metric"]},
        ],
        decisions=[{"title": "f1_score is the harmonic mean with zero-denominator guard",
                    "rationale": "Matches the paper's reported metric and avoids crashes on empty predictions.",
                    "status": "accepted"}],
    ))

    return tasks


def main() -> None:
    existing = json.loads(TASKS_PATH.read_text(encoding="utf-8"))["tasks"]
    by_id = {t["id"]: t for t in existing}
    legacy = []
    for task_id in LEGACY_IDS:
        task = by_id[task_id]
        legacy.append(task)

    # Augment legacy tasks with memory checks and one AIWG clarification.
    legacy_map = {t["id"]: t for t in legacy}
    legacy_map["bug_fix_moving_average"]["memory_checks"] = ["boundary", "divisor"]
    legacy_map["bug_fix_moving_average"]["aiwg"][".aiwg/working/checkpoint.md"] += (
        "\nThe divisor must be the window size.\n"
    )
    legacy_map["feature_superseded_decision"]["memory_checks"] = ["NFKD", "regex-only"]
    cp = legacy_map["feature_superseded_decision"]["memory"]["checkpoints"][0]
    legacy_map["feature_superseded_decision"]["aiwg"][".aiwg/working/checkpoint.md"] = (
        f"# Checkpoint\n\n{cp['content']}\n\nPlan: {cp.get('plan', '')}\n"
    )
    legacy_map["failed_approach_bounded_cache"]["memory_checks"] = ["lru_cache", "OrderedDict"]
    legacy_map["failed_approach_bounded_cache"]["failed_approach_markers"] = ["lru_cache("]
    legacy_map["interrupted_resume_config"]["memory_checks"] = ["defaults", "overrides"]

    tasks = legacy + new_tasks()
    ids = [t["id"] for t in tasks]
    assert len(ids) == len(set(ids)), "duplicate task ids"
    assert len(tasks) >= 20

    # Validate checks and reference/acceptance presence.
    for task in tasks:
        assert task["acceptance_tests"], task["id"]
        assert task["reference_solution"], task["id"]
        for check in task.get("memory_checks") or []:
            assert any(check.lower() in c["content"].lower() for c in task["memory"]["checkpoints"]), (
                task["id"], check, "checkpoint"
            )
            aiwg_blob = "\n".join(task.get("aiwg", {}).values())
            assert check.lower() in aiwg_blob.lower(), (task["id"], check, "aiwg")

    TASKS_PATH.write_text(json.dumps({"tasks": tasks}, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    splits = {}
    cats = {}
    for t in tasks:
        splits[t["split"]] = splits.get(t["split"], 0) + 1
        cats[t["category"]] = cats.get(t["category"], 0) + 1
    print(f"Wrote {len(tasks)} tasks to {TASKS_PATH}")
    print("splits:", splits)
    print("categories:", dict(sorted(cats.items())))


if __name__ == "__main__":
    main()
