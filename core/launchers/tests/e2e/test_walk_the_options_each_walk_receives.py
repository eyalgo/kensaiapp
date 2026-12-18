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
    _card,
    _flag_value,
    run,
)



# --- the options each walk receives ---------------------------------------------------------------


@pytest.mark.parametrize("channel", ["flags", "environment", "flag-beats-environment"])
def test_definition_and_change_receive_their_own_options(run, channel):
    run.project("example-product", definition="prd-and-finish-line")
    cli = ["--keep-awake", "--context-cap", "1000"]
    expected_provider = "codex"
    if channel == "flags":
        cli += ["--provider", "codex"]
    elif channel == "environment":
        run.env["KENSAIAPP_AGENT_PROVIDER"] = "codex"
    else:
        run.env["KENSAIAPP_AGENT_PROVIDER"] = "gemini"
        cli += ["--provider", "codex"]
    run.env["KENSAIAPP_NOTIFIER"] = "/bin/echo"

    assert run("example-product", *cli).returncode == 0
    definition_call = run.definition_calls("finish-line")[0]
    assert _flag_value(definition_call, "--provider") == expected_provider
    assert "--keep-awake" in definition_call
    assert "--context-cap" not in definition_call
    assert _flag_value(definition_call, "--notifier") == "/bin/echo"

    assert run.fire(definition_call, "settled").returncode == 0
    started = run.change_starts()[0]
    assert _flag_value(started, "--provider") == expected_provider
    assert "--keep-awake" in started
    assert _flag_value(started, "--context-cap") == "1000"
    assert _flag_value(started, "--notifier") == "/bin/echo"


@pytest.mark.parametrize("later_provider", ["claude", "invalid-later-provider"])
def test_continuation_uses_saved_values_after_environment_and_card_change(run, later_provider):
    run.env["KENSAIAPP_NOTIFIER"] = "/bin/echo"
    run.project("example-product", definition="full")
    assert run("example-product", "--provider", "codex", "--keep-awake", "--context-cap", "1000"
               ).returncode == 0
    call = run.definition_calls("product")[0]
    hook_env = dict(run.env)
    hook_env["KENSAIAPP_AGENT_PROVIDER"] = later_provider
    hook_env["KENSAIAPP_NOTIFIER"] = "/usr/bin/false"
    # The card moves on: another product path, and no Definition line at all. The hook reads neither
    # the line nor the new path.
    (run.card("example-product")).write_text(_card(product_path="products/elsewhere"))

    fired = run.fire(call, "settled", env=hook_env)

    assert fired.returncode == 0, fired.stderr
    started = run.change_starts()[0]
    assert _flag_value(started, "--product-path") == f"{run.root}/products/thing"
    assert _flag_value(started, "--provider") == "codex"
    assert _flag_value(started, "--notifier") == "/bin/echo"
    assert "--keep-awake" in started and _flag_value(started, "--context-cap") == "1000"


@pytest.mark.parametrize("later_provider", ["claude", "invalid-later-provider"])
def test_empty_saved_options_stay_omitted_despite_later_environment(run, later_provider):
    run.project("example-product", definition="full")
    assert run("example-product").returncode == 0
    hook_env = dict(run.env)
    hook_env["KENSAIAPP_AGENT_PROVIDER"] = later_provider
    hook_env["KENSAIAPP_NOTIFIER"] = "/bin/echo"

    fired = run.fire(run.definition_calls("product")[0], "settled", env=hook_env)

    assert fired.returncode == 0, fired.stderr
    started = run.change_starts()[0]
    for flag in ("--provider", "--notifier", "--keep-awake", "--context-cap"):
        assert flag not in started


def test_pending_values_remain_data(run, tmp_path):
    marker = tmp_path / "ran"
    hostile = f"/odd dir/a=b;touch {marker};$(touch {marker}) `touch {marker}` back\\slash & * ?"
    run.project("example-product", product_path=hostile, definition="full")
    run.env["KENSAIAPP_NOTIFIER"] = f"/n o;tify=1 $(touch {marker}) &"

    assert run("example-product").returncode == 0
    fired = run.fire(run.definition_calls("product")[0], "settled")

    assert fired.returncode == 0, fired.stderr
    started = run.change_starts()[0]
    assert _flag_value(started, "--product-path") == hostile
    assert _flag_value(started, "--notifier") == f"/n o;tify=1 $(touch {marker}) &"
    assert python3_calls_outside_uv(marker) == []


@pytest.mark.parametrize("folder", ["a core with spaces", "a\tcore", "a\ncore"],
                         ids=["space", "tab", "newline"])
def test_the_callback_survives_a_core_path_with_spaces(run, tmp_path, folder):
    run.project("example-product", definition="full")
    spaced_host = tmp_path / folder
    spaced_core = spaced_host / "core"
    for name in ("walk", "product-docs"):
        folder = spaced_core / "launchers" / name
        folder.mkdir(parents=True)
        shutil.copy(_CORE / "launchers" / name / "launcher.sh", folder / "launcher.sh")
    (spaced_core / "tools").symlink_to(_CORE / "tools")
    (spaced_host / "pin.json").write_text(json.dumps({
        "id": "spaced-self-pin",
        "source_host_root": str(spaced_host),
        "created": "1970-01-01T00:00:00+00:00",
    }) + "\n")

    result = subprocess.run([str(spaced_core / "launchers" / "walk" / "launcher.sh"),
                             "example-product"], cwd=str(tmp_path), capture_output=True, text=True,
                            env=run.env)

    assert result.returncode == 0, result.stderr
    call = run.definition_calls("product")[0]
    assert run.hook_of(call)[0] == f"{spaced_core}/launchers/walk/launcher.sh"
    fired = run.fire(call, "settled")
    assert fired.returncode == 0, fired.stderr
    assert shlex.split(_flag_value(run.change_starts()[0], "--on-end")) == [
        f"{spaced_core}/launchers/build-idea/launcher.sh", "example-product", "--chain-ended"]
