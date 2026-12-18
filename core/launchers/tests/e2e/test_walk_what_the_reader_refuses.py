"""Contract tests for `walk/launcher.sh`.

**Named for the identity, `test_walk.py`** (`kensaiapp_structure.md` § Owner-run launcher
folder).

**The engine is stubbed, never run for real, except where a test says otherwise.** A real `--start`
would open a station and launch a real `claude --bg` run. What the engine does with its argv is
`core/tools/test_chain_development.py`'s to pin; this suite pins the argv this launcher builds.

**No test invokes a real notifier.** `KENSAIAPP_NOTIFIER` is cleared on every call — to a spy when a
test asks for one, to nothing otherwise.
"""


from __future__ import annotations
import json
import os
import re
import shlex
import shutil
import subprocess
from pathlib import Path
import pytest
from test_support_python3_stub import python3_calls_outside_uv, python3_that_only_fails

from test_walk_shared_helpers_1 import (
    _BAD_VALUE,
    _DEFINITION_LINES,
    _DUPLICATE,
    _NO_LINE,
    _after_product_path,
    _card,
    run,
)



# --- what the reader refuses ----------------------------------------------------------------------


@pytest.mark.parametrize("extra", [(), ("--dry-run",)], ids=["start", "dry-run"])
def test_missing_definition_refuses_before_any_engine_call(run, extra):
    run.project("example-product", card=_card())
    card = run.card("example-product")

    result = run("example-product", *extra)

    assert result.returncode == 1
    assert result.stderr.strip().splitlines()[-1] == _NO_LINE.format(card=card)
    assert "DRY RUN" not in result.stdout
    assert run.engine_argv() == [] and run.describe_argv() == []
    assert run.definition_calls("product") == [] and run.definition_calls("finish-line") == []
    assert run.pending() == []


@pytest.mark.parametrize("line", [
    "Definition: full",
    "**definition:** full",
    "  **Definition:** full",
    "*Definition:* full",
], ids=["unbolded", "lowercase", "indented", "italic"])
def test_only_the_exact_definition_label_is_read(run, line):
    run.project("example-product", card=_card(line))

    result = run("example-product")

    assert result.returncode == 1
    assert result.stderr.strip().splitlines()[-1] == _NO_LINE.format(card=run.card("example-product"))
    assert run.engine_argv() == [] and run.definition_calls("product") == []


@pytest.mark.parametrize("line, value", [
    ("**Definition:**    none     ", "none"),
    ("**Definition:** none      <!-- full | prd-and-finish-line | none — a comment -->", "none"),
    ("**Definition:**\tprd-and-finish-line\t<!-- c -->", "prd-and-finish-line"),
    ("**Definition:** full<!-- c -->", "full"),
], ids=["trailing-blanks", "comment", "tabs", "tight-comment"])
def test_surrounding_whitespace_and_a_comment_are_stripped(run, line, value):
    run.project("example-product", card=_card(line))

    result = run("example-product", "--dry-run")

    assert result.returncode == 0, result.stderr
    assert _after_product_path(result.stdout) == _DEFINITION_LINES[value]


@pytest.mark.parametrize("retired", ["prd-agari", "prd-and-dod"])
def test_a_retired_name_for_the_prd_and_finish_line_value_is_refused(run, retired):
    """`prd-agari` is the value's name before 2026-11-02 and `prd-and-dod` its name until
    2026-11-03. Each is refused like any value outside the three, so a card that still carries one
    is caught rather than run."""
    run.project("example-product", definition=retired)

    for extra in ((), ("--dry-run",)):
        result = run("example-product", *extra)

        assert result.returncode == 1
        assert result.stderr.strip().splitlines()[-1] == _BAD_VALUE.format(
            card=run.card("example-product"), value=retired)
        assert run.definition_calls("finish-line") == []


@pytest.mark.parametrize("type_line, definition", [
    ("**Type:** no-code", "full"),
    ("**Type:** software", "none"),
    ("**Type:** software", "prd-and-finish-line"),
    ("**Type:** no-code", "none"),
])
def test_the_value_controls_the_dispatch_whatever_the_type_says(run, type_line, definition):
    run.project("example-product", card=_card(type_line, f"**Definition:** {definition}"))

    result = run("example-product", "--dry-run")

    assert result.returncode == 0, result.stderr
    assert _after_product_path(result.stdout) == _DEFINITION_LINES[definition]


@pytest.mark.parametrize("raw, shown", [
    ("", ""),
    ("   ", ""),
    ("Full", "Full"),
    ("NONE", "NONE"),
    ("partial", "partial"),
    ("full prd-and-finish-line", "full prd-and-finish-line"),
    (" Full   <!-- c -->", "Full"),
    ("<!-- only a comment -->", ""),
])
def test_invalid_definition_is_refused(run, raw, shown):
    run.project("example-product", card=_card(f"**Definition:**{(' ' + raw) if raw else ''}"))

    for extra in ((), ("--dry-run",)):
        result = run("example-product", *extra)

        assert result.returncode == 1
        assert result.stderr.strip().splitlines()[-1] == _BAD_VALUE.format(
            card=run.card("example-product"), value=shown)
        assert run.engine_argv() == [] and run.describe_argv() == []
        assert run.definition_calls("product") == [] and run.definition_calls("finish-line") == []
        assert run.pending() == []


@pytest.mark.parametrize("lines", [
    ("**Definition:** none", "**Definition:** full"),
    ("**Definition:** none", "**Definition:** none"),
    ("**Definition:** full", "**Definition:** full", "**Definition:** full"),
], ids=["differ", "agree", "three"])
def test_duplicate_definition_is_refused(run, lines):
    run.project("example-product", card=_card(*lines))

    for extra in ((), ("--dry-run",)):
        result = run("example-product", *extra)

        assert result.returncode == 1
        assert result.stderr.strip().splitlines()[-1] == _DUPLICATE.format(
            card=run.card("example-product"), n=len(lines))
        assert run.engine_argv() == [] and run.definition_calls("product") == []
        assert run.pending() == []


def test_definition_cannot_be_overridden(run):
    run.project("example-product", card=_card())
    run.env["KENSAIAPP_DEFINITION"] = "none"

    flag = run("example-product", "--definition", "none")
    env_only = run("example-product")

    assert flag.returncode != 0 and "unknown flag: --definition" in flag.stderr
    assert env_only.returncode == 1
    assert env_only.stderr.strip().splitlines()[-1] == _NO_LINE.format(card=run.card("example-product"))
    assert run.engine_argv() == [] and run.definition_calls("product") == []

    run.project("sonar", card=_card("**Definition:** full").replace("example-product", "sonar"))
    kept = run("sonar", "--dry-run")
    assert _after_product_path(kept.stdout) == _DEFINITION_LINES["full"]
