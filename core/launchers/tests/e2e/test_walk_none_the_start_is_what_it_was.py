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
    _after_product_path,
    run,
)



# --- none: the start is what it was, plus one line ------------------------------------------------


@pytest.mark.parametrize("extra", [(), ("--dry-run",)], ids=["start", "dry-run"])
def test_none_walk_keeps_the_change_invocation(run, extra):
    run.project("example-product")

    result = run("example-product", *extra)

    assert result.returncode == 0, result.stderr
    assert _after_product_path(result.stdout) == _DEFINITION_LINES["none"]
    assert result.stdout.count("definition=") == 1
    # Everything else the launcher printed is what it printed before this change, line by line.
    others = [line for line in result.stdout.splitlines() if line != _DEFINITION_LINES["none"]]
    assert re.fullmatch(r"Pin: .+ \(inherited\)", others[0])
    assert others[1] == "walk: project=example-product"
    assert others[2].startswith("walk: product path=")
    assert others[2].endswith("/products/thing")
    assert others[3] == "walk: provider=each step's own"
    if extra:
        assert others[4:7] == ["walk: change=2026-09-15_stub",
                               "walk: entry step=design", "DRY RUN \u2014 would run:"]
        assert len(others) == 8 and "--steps  walk" in others[7]
    else:
        assert others[4:] == ["engine-stub: started"]
    assert run.definition_calls("product") == [] and run.definition_calls("finish-line") == []
    assert run.pending() == []
    if not extra:
        argv = run.engine_argv()
        assert argv[0] == "--start" and run.value("--steps") == "walk"
        assert shlex.split(run.value("--on-end")) == [
            f"{run.core_dir}/launchers/build-idea/launcher.sh", "example-product", "--chain-ended"]
