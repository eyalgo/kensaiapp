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
    _DEFINITION_LINES,
    _DEFINITION_REFUSED,
    _PRODUCT_SPINE,
    _SIBLING_OF,
    _WHOLE_SPINE_ENDS,
    _after_product_path,
    _flag_value,
    _start_and_baseline,
    run,
)



# --- full and prd-and-finish-line: the definition walk is started first -------------------------------------


@pytest.mark.parametrize("definition, spine, chain_name", [
    ("full", _PRODUCT_SPINE, "product"),
    ("prd-and-finish-line", "PRD,FINISH_LINE", "finish-line"),
])
def test_a_definition_walk_is_started_before_the_change(run, definition, spine, chain_name):
    run.project("example-product", definition=definition)

    result = run("example-product")

    assert result.returncode == 0, result.stderr
    assert _after_product_path(result.stdout) == _DEFINITION_LINES[definition]
    own, other = _SIBLING_OF[definition], {"product": "finish-line", "finish-line": "product"}[
        _SIBLING_OF[definition]]
    calls = run.definition_calls(own)
    assert len(calls) == 1 and run.definition_calls(other) == []
    call = calls[0]
    assert call[0] == "--start"
    assert _flag_value(call, "--spine") == spine
    assert _flag_value(call, "--chain-name") == chain_name
    assert _flag_value(call, "--project") == "example-product"
    assert run.engine_argv() == [] and run.change_calls() == []
    hook = run.hook_of(call)
    assert hook[:2] == [f"{run.core_dir}/launchers/walk/launcher.sh", "example-product"]
    assert hook[2] == "--after-definition" and re.fullmatch(r"[A-Za-z0-9]+", hook[3])
    assert hook[4:] == ["--definition-ended"]
    assert run.pending("example-product") == [f"chain-walk-example-product-pending.{hook[3]}"]


@pytest.mark.parametrize("definition", ["full", "prd-and-finish-line"])
@pytest.mark.parametrize("end", _WHOLE_SPINE_ENDS)
def test_whole_spine_end_continues_the_same_change_launch(run, definition, end):
    """Four ends of a launch, each across both definition values. The walk is the one a
    `none` launch with the same options starts — compared argv for argv, including the build-idea
    hook."""
    run.env["KENSAIAPP_NOTIFIER"] = "/bin/echo"
    run.project("example-product")
    baseline, launched = _start_and_baseline(
        run, definition, "--provider", "codex", "--keep-awake", "--context-cap", "1000")
    assert launched.returncode == 0, launched.stderr
    assert run.change_starts() == []

    fired = run.fire(run.definition_calls(_SIBLING_OF[definition])[0], end)

    assert fired.returncode == 0, fired.stderr
    assert "walk: the definition walk ended " + end + " — starting the walk" \
        in fired.stdout
    assert run.change_starts() == [baseline]
    assert shlex.split(_flag_value(baseline, "--on-end")) == [
        f"{run.core_dir}/launchers/build-idea/launcher.sh", "example-product", "--chain-ended"]
    assert run.pending() == []


@pytest.mark.parametrize("definition", ["full", "prd-and-finish-line"])
def test_synchronous_definition_end_can_continue(run, definition):
    """The walk has nothing to launch, so it ends inside its own `--start` and runs the hook before
    the definition launcher returns. The record must already be complete when that happens."""
    run.env["KENSAIAPP_NOTIFIER"] = "/bin/echo"
    run.project("example-product")
    baseline, _ = _start_and_baseline(run, definition, "--keep-awake", "--context-cap", "7")
    run.forget_engine_calls()
    unfired = run.pending()
    run.env["DEF_STUB_FIRE"] = "settled"

    result = run("example-product", "--keep-awake", "--context-cap", "7")

    assert result.returncode == 0, result.stderr
    assert run.change_starts() == [baseline]
    assert [rc for rc, _, _ in run.hook_results()][-1] == 0
    assert run.pending() == unfired   # only the earlier, unfired launch's record is left


@pytest.mark.parametrize("end", [
    "could_not_be_settled", "machinery", "cap", "no_runnable_command", "stopped", "empty_run",
    "an_end_added_later",
])
def test_other_definition_ends_start_no_change(run, end):
    run.project("example-product", definition="full")
    assert run("example-product").returncode == 0

    fired = run.fire(run.definition_calls("product")[0], end)

    assert fired.returncode == 0, fired.stderr
    assert fired.stdout.strip().splitlines()[-1] == (
        f"walk: the definition walk ended {end} — the walk did not start. Run "
        "this launcher again to walk the definition and then the change.")
    assert run.change_calls() == []
    assert run.pending() == []


def test_refused_definition_preserves_other_pending_launches(run):
    run.project("example-product", definition="full")
    assert run("example-product").returncode == 0
    first_record = run.pending("example-product")
    first_call = run.definition_calls("product")[0]
    run.env["DEF_STUB_EXIT"] = "3"
    run.env["DEF_STUB_REFUSAL"] = "product-docs: a walk is already live on example-product"

    refused = run("example-product")

    assert refused.returncode == 3
    assert "product-docs: a walk is already live on example-product" in refused.stderr
    assert refused.stderr.strip().splitlines()[-1] == _DEFINITION_REFUSED
    assert run.change_calls() == []
    assert run.pending("example-product") == first_record
    run.env.pop("DEF_STUB_EXIT")
    assert run.fire(first_call, "settled").returncode == 0
    assert len(run.change_starts()) == 1


@pytest.mark.parametrize("definition", ["full", "prd-and-finish-line"])
def test_each_start_runs_the_definition_first(run, definition):
    run.project("example-product", definition=definition)
    journey = run.root / "system" / "projects" / "example-product" / "journey" / "tobiishi"
    (journey / "2026-09-15_part-walked").mkdir(parents=True)
    (journey / "2026-09-15_part-walked" / "change_spec.md").write_text("# spec\n")
    sibling = _SIBLING_OF[definition]

    assert run("example-product").returncode == 0
    assert run("example-product").returncode == 0

    assert len(run.definition_calls(sibling)) == 2
    assert run.change_calls() == []
    assert len(run.pending("example-product")) == 2
