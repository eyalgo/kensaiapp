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
    _CORE,
    _SCRIPT,
    _SIBLING_OF,
    _flag_value,
    _start_and_baseline,
    run,
)



# --- where the walk's end goes ------------------------------------------------------------------
#
# The walk ends by running a command the launcher hands the engine, which appends the end
# (`sealed` or `halted`). That command is `build-idea`, which starts the next queue only on `sealed`
# — the loop the refine report's After column and the queue engine close.


def test_the_walk_is_given_an_on_end_naming_build_idea_for_the_project(run):
    run.project("example-product")

    run("example-product")

    assert shlex.split(run.value("--on-end")) == [
        f"{run.core_dir}/launchers/build-idea/launcher.sh", "example-product", "--chain-ended"]


def test_chain_change_end_hook_names_the_pins_build_idea(run):
    """Beyond `test_the_walk_is_given_an_on_end_naming_build_idea_for_the_project` — this is the
    same fact stated for Task 20's own reason: `--on-end` is built AFTER the launcher enters the
    pin, so it can only ever name the pin's own `build-idea/launcher.sh`, never the live host's."""
    run.project("example-product")

    run("example-product")

    on_end = shlex.split(run.value("--on-end"))
    assert on_end[0] == str(run.core_dir / "launchers" / "build-idea" / "launcher.sh")
    assert Path(on_end[0]).is_relative_to(run.pin_root)


@pytest.mark.parametrize("folder", ["a core with spaces", "a\tcore", "a\ncore"],
                         ids=["space", "tab", "newline"])
def test_the_on_end_path_survives_a_core_path_with_spaces(run, tmp_path, folder):
    """The hook is one string the engine splits the way a shell does, so a `<CORE>` whose path
    holds a space must arrive as one word — not as two, the second a command that does not exist.
    A tab or a newline too: bash's `printf '%q'` writes those as `$'…'`, which `shlex.split` does
    not read (the K4 cold read of 2026-10-29)."""
    run.project("example-product")
    spaced_host = tmp_path / folder
    spaced_core = spaced_host / "core"
    spaced = spaced_core / "launchers" / "walk"
    spaced.mkdir(parents=True)
    shutil.copy(_SCRIPT, spaced / "launcher.sh")
    # `pin_enter` (Task 20) sources `<CORE_DIR>/tools/pin_run.sh` before anything else, so this
    # synthetic core needs a `tools/` to source it from — nested under a literal `core/` segment,
    # since that is what a pin's own layout (and `pin_run.sh`'s own self-pin check) assumes, the
    # space living in the ancestor `spaced_host` segment instead. `<spaced_host>/pin.json` marks
    # the tree already its own pin, so `pin_enter` neither re-execs nor makes a real one (which
    # would walk the symlink below into the whole real `core/tools/`, copied file by file).
    (spaced_core / "tools").symlink_to(_CORE / "tools")
    (spaced_host / "pin.json").write_text(json.dumps({
        "id": "spaced-self-pin",
        "source_host_root": str(spaced_host),
        "created": "1970-01-01T00:00:00+00:00",
    }) + "\n")

    result = subprocess.run([str(spaced / "launcher.sh"), "example-product"], cwd=str(tmp_path),
                            capture_output=True, text=True, env=run.env)

    assert result.returncode == 0, result.stderr
    # Read from the engine stub's JSON history, not its one-argument-per-line log, which a
    # newline inside a value would split.
    assert shlex.split(_flag_value(run.change_starts()[0], "--on-end")) == [
        f"{tmp_path}/{folder}/core/launchers/build-idea/launcher.sh", "example-product",
        "--chain-ended"]


def test_the_on_end_is_given_beside_a_notifier_and_keep_awake_and_stays_one_argument(run):
    run.project("example-product")
    run.env["KENSAIAPP_NOTIFIER"] = "/bin/echo"

    run("example-product", "--keep-awake")

    argv = run.engine_argv()
    assert argv.count("--on-end") == 1
    assert "--notifier" in argv and "--keep-awake" in argv
    assert shlex.split(argv[argv.index("--on-end") + 1])[-1] == "--chain-ended"


def test_a_walk_with_the_owners_mac_ask_hands_it_to_build_idea(run):
    """The ask reaches the next change's walk through the queue the end starts. The end is
    appended after `--chain-ended`, so the ask sits before it."""
    run.project("example-product")

    run("example-product", "--gate-owners-mac")

    assert shlex.split(run.value("--on-end")) == [
        f"{run.core_dir}/launchers/build-idea/launcher.sh", "example-product",
        "--gate-owners-mac", "--chain-ended"]


@pytest.mark.parametrize("definition", ["full", "prd-and-finish-line"])
def test_a_definition_first_walk_with_the_ask_hands_it_to_build_idea(run, definition):
    """The walk the definition walk's end starts is the `none` launch's, its build-idea hook
    and its ask included, though the hook's own invocation takes no ask flag."""
    run.env["KENSAIAPP_NOTIFIER"] = "/bin/echo"
    run.project("example-product")
    baseline, launched = _start_and_baseline(run, definition, "--gate-owners-mac")
    assert launched.returncode == 0, launched.stderr

    fired = run.fire(run.definition_calls(_SIBLING_OF[definition])[0], "settled")

    assert fired.returncode == 0, fired.stderr
    assert run.change_starts() == [baseline]
    assert "--gate-owners-mac" in shlex.split(_flag_value(baseline, "--on-end"))


def test_the_dry_run_prints_the_on_end(run):
    run.project("example-product")

    result = run("example-product", "--dry-run")

    assert "--on-end" in result.stdout
    assert "build-idea/launcher.sh" in result.stdout and "--chain-ended" in result.stdout
    assert run.engine_argv() == []


def test_the_header_says_where_the_loop_closes():
    header = _SCRIPT.read_text().split("set -euo pipefail", 1)[0]

    assert "WHERE THE LOOP CLOSES" in header
    assert "build-idea" in header.split("WHERE THE LOOP CLOSES", 1)[1]
