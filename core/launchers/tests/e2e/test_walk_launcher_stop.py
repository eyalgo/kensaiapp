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
    _SCRIPT,
    _STOP_NOTICE,
    _card,
    run,
)



# --- --stop ---------------------------------------------------------------------------------------


@pytest.mark.parametrize("card_lines", [
    (),
    ("**Definition:** Full",),
    ("**Definition:** none", "**Definition:** none"),
], ids=["missing", "invalid", "duplicated"])
def test_stop_ignores_the_definition_field(run, card_lines):
    run.project("example-product", card=_card(*card_lines))
    run.env["KENSAIAPP_NOTIFIER"] = "/bin/echo"

    result = run("example-product", "--stop")

    assert result.returncode == 0, result.stderr
    assert run.engine_argv() == ["--stop", f"{run.root}/system/logs/chain-walk-example-product-state.json",
                                 "--steps", "walk", "--notifier", "/bin/echo"]
    assert _STOP_NOTICE not in result.stdout


def test_stop_cancels_every_pending_launch_of_its_project(run):
    run.project("example-product", definition="full")
    run.project("sonar", definition="prd-and-finish-line", card=None)
    assert run("example-product").returncode == 0 and run("example-product").returncode == 0
    assert run("sonar").returncode == 0
    product_calls = run.definition_calls("product")
    sonar_call = run.definition_calls("finish-line")[0]
    assert len(run.pending("example-product")) == 2 and len(run.pending("sonar")) == 1
    run.env["ENGINE_STUB_EXIT"] = "3"
    run.env["ENGINE_STUB_LINE"] = "engine: no walk to stop"

    stopped = run("example-product", "--stop")

    assert stopped.returncode == 3
    assert stopped.stdout.splitlines().index(_STOP_NOTICE) < stopped.stdout.splitlines().index(
        "engine: no walk to stop")
    assert run.pending("example-product") == [] and len(run.pending("sonar")) == 1
    for call in product_calls:
        late = run.fire(call, "settled")
        assert late.returncode == 0
    assert run.change_starts() == []
    run.env.pop("ENGINE_STUB_EXIT")
    assert run.fire(sonar_call, "settled").returncode == 0
    assert len(run.change_starts()) == 1


def test_a_claimed_callback_cannot_start_twice(run):
    run.project("example-product", definition="full")
    assert run("example-product").returncode == 0
    call = run.definition_calls("product")[0]

    first = run.fire(call, "settled")
    second = run.fire(call, "settled")

    assert first.returncode == 0 and second.returncode == 0
    assert len(run.change_starts()) == 1
    assert second.stdout.strip().splitlines()[-1] == (
        "walk: the definition walk ended settled, and no walk is waiting on it — "
        "nothing to start")


def test_a_callback_with_no_record_starts_nothing(run):
    run.project("example-product", definition="full")

    result = subprocess.run(
        [str(_SCRIPT), "example-product", "--after-definition", "Abc123", "--definition-ended", "settled"],
        cwd=str(run.root), capture_output=True, text=True, env=run.env)

    assert result.returncode == 0, result.stderr
    assert "no walk is waiting on it — nothing to start" in result.stdout
    assert run.change_calls() == []


def test_continuation_propagates_change_engine_status(run):
    run.project("example-product", definition="full")
    assert run("example-product").returncode == 0
    call = run.definition_calls("product")[0]
    run.env["ENGINE_STUB_EXIT"] = "7"

    failed = run.fire(call, "settled")
    again = run.fire(call, "settled")

    assert failed.returncode == 7
    assert run.pending() == []
    assert again.returncode == 0
    assert len(run.change_starts()) == 1
