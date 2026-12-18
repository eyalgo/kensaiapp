"""Contract tests for `launch-fix-author.sh`.

Deliberately small — the guards, the fixed-prompt guarantee, and the one piece of
real logic (picking the newest version). Everything else the launcher does is
covered by its siblings' suites.

Isolation, as in `test_launch_product_prd.py`: the core-resident launcher resolves its
instance root from its cwd (`$PWD`), so the fixture runs it with `<tmp>/example-satellite/`
as cwd — making that the instance root, with `<tmp>/example-host/` — the host its `.env` binds — for its
`--add-dir` to resolve to. (The fixture runs a copy under that tree; the copy's location
is incidental — cwd is what selects the instance.) A fake `claude` on PATH records the
argv it was handed, the assertion surface for the fixed-prompt guarantee: a dry run proves
what the script *would* print, the stub proves what it *does* pass.

Fixture is local — product-prd's own `run` fixture lives in its test file (env var names
specific to it), so this suite keeps its own.

Isolation, extended for Task 18: the launcher's own core is `SCRIPT_DIR/..`, and the pin
machinery it now unconditionally reaches (`pin_enter`, `pin.py`, `agent_run.py`, and the one
Claude builder's own two module imports) lives in a THIRD tree, `<tmp>/pin/`, kept apart from
`<tmp>/example-satellite/` — the shape a real pin always has — so the adapter's own trailing
`--add-dir <pin root>` (Task 7) can never coincide with an instance path a test asserts about.
`<tmp>/pin/` carries a `pin.json`, the same trick `core/launchers/tests/e2e/test_skill_shared_helpers_1.py`'s
`_isolated_core` uses, so `pin_enter` finds it already its own pin and neither re-execs nor
copies a host.
"""


from __future__ import annotations
import json
import os
import re
import shutil
import subprocess
import time
from pathlib import Path
import pytest
import test_support_instance_root
from test_support_python3_stub import python3_calls_outside_uv, python3_that_only_fails

from test_launch_fix_author import (
    _DELIVERED_PROVIDERS,
    _ENTRY,
    _toml_with,
    _toml_without,
    run,
)



# --- the provider: what the spec states and the cases above leave unasserted -------------------
#
# Added by the integrity review (development-code-integrity), each from the rule it names.


def test_an_entry_naming_an_unknown_provider_is_refused_by_name(run):
    """CP-350: a value that is not a known provider is refused, naming the entry and the value."""
    run.set_providers(_toml_with(_ENTRY, "grok"))
    run.round("1.0.0")

    result = run("thing", "1.0.0", "--dry-run")

    assert result.returncode != 0
    assert f"launchers.{_ENTRY}" in result.stderr and "grok" in result.stderr
    assert "DRY RUN" not in result.stdout
    assert run.adapter_calls() == []


def test_a_provider_file_that_is_not_toml_is_refused_naming_the_file(run):
    """CP-350: a file that cannot be read as TOML is refused, naming its path."""
    run.set_providers("[launchers\nlaunch-fix-author = = claude\n")
    run.round("1.0.0")

    result = run("thing", "1.0.0", "--dry-run")

    assert result.returncode != 0
    assert str(run.providers_file) in result.stderr
    assert "DRY RUN" not in result.stdout
    assert run.adapter_calls() == []


def test_a_dry_run_refuses_with_the_launch_s_own_message(run):
    """CP-351: the dry run refuses exactly where the launch would, with the same message."""
    run.set_providers(_toml_without(_ENTRY))
    run.round("1.0.0")

    launch = run("thing", "1.0.0")
    dry = run("thing", "1.0.0", "--dry-run")

    assert launch.returncode != 0 and dry.returncode != 0
    assert dry.stderr == launch.stderr
    assert run.adapter_calls() == []


def test_a_missing_entry_with_invalid_arguments_still_launches_nothing(run):
    """CP-349: with the entry missing and the skill not there either, the script exits non-zero
    and launches nothing, whichever message it prints first."""
    run.set_providers(_toml_without(_ENTRY))

    result = run("no-such-skill", "1.0.0")

    assert result.returncode != 0
    assert run.launched_argv() == []
    assert run.adapter_calls() == []


def test_a_provider_file_outside_the_instance_is_not_read(run):
    """CP-483: the script reads the file at the root of the instance it launches for. A complete
    `.providers.toml` at the pin root or in the host folder does not stand in for an
    instance file lacking the entry."""
    run.set_providers(_toml_without(_ENTRY))
    decoys = [run.pin_root / ".providers.toml", run.host / ".providers.toml"]
    for decoy in decoys:
        decoy.parent.mkdir(parents=True, exist_ok=True)
        decoy.write_text(_DELIVERED_PROVIDERS)
    run.round("1.0.0")

    result = run("thing", "1.0.0", "--dry-run")

    assert result.returncode != 0
    assert f"launchers.{_ENTRY}" in result.stderr
    assert str(run.providers_file) in result.stderr
    assert all(str(decoy) not in result.stderr for decoy in decoys)
    assert run.adapter_calls() == []


def test_launch_fix_author_runs_no_python3(run, tmp_path):
    run.round("1.0.0")
    path, marker = python3_that_only_fails(tmp_path, run.env["PATH"])
    run.env["PATH"] = path

    result = run("thing", "1.0.0")

    assert result.returncode == 0, result.stderr
    assert run.launched_argv() != []
    assert python3_calls_outside_uv(marker) == []
