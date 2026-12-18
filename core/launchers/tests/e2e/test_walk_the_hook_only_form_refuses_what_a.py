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
    run,
)



# --- the hook-only form refuses what a start could not have written -------------------------------


def _hook(run, *args):
    return subprocess.run([str(_SCRIPT), "example-product", *args], cwd=str(run.root), capture_output=True,
                          text=True, env=run.env)


_PAIR = ("walk: --after-definition and --definition-ended go together — they are the "
         "definition walk's end hook, which passes both")
_NO_OTHER_FLAG = ("walk: --after-definition and --definition-ended are the definition "
                  "walk's end hook and take no other flag")
_TOKEN_NEEDED = "walk: --after-definition needs the pending-launch token the start wrote"
_END_NEEDED = ("walk: --definition-ended needs the end the definition walk reported "
               "(settled, left_for_the_owner, ...)")


@pytest.mark.parametrize("args, message", [
    (("--after-definition", "Abc123"), _PAIR),
    (("--definition-ended", "settled"), _PAIR),
    (("--after-definition", "Abc123", "--definition-ended", "settled", "--dry-run"),
     _NO_OTHER_FLAG),
    (("--after-definition", "Abc123", "--definition-ended", "settled", "--keep-awake"),
     _NO_OTHER_FLAG),
    (("--after-definition", "Abc123", "--definition-ended", "settled", "--provider", "claude"),
     _NO_OTHER_FLAG),
    (("--after-definition", "Abc123", "--definition-ended", "settled", "--context-cap", "5"),
     _NO_OTHER_FLAG),
    (("--after-definition", "Abc123", "--definition-ended", "settled", "--stop"), _NO_OTHER_FLAG),
    (("--stop", "--after-definition", "Abc123", "--definition-ended", "settled"), _NO_OTHER_FLAG),
    (("--after-definition",), _TOKEN_NEEDED),
    (("--after-definition", "", "--definition-ended", "settled"), _TOKEN_NEEDED),
    (("--after-definition", "Abc123", "--definition-ended"), _END_NEEDED),
    (("--after-definition", "Abc123", "--definition-ended", ""), _END_NEEDED),
], ids=["token-alone", "end-alone", "dry-run", "keep-awake", "provider", "context-cap",
        "stop-after", "stop-before", "token-missing", "token-empty", "end-missing", "end-empty"])
def test_hook_only_arguments_are_validated(run, args, message):
    run.project("example-product", definition="full")
    assert run("example-product").returncode == 0
    pending = run.pending()
    run.forget_engine_calls()

    result = _hook(run, *args)

    assert result.returncode == 1
    assert result.stderr.strip().splitlines()[-1] == message
    assert run.change_calls() == [] and run.pending() == pending


@pytest.mark.parametrize("token", ["a/b", "..", ".", "a.b", "../x", "d/../../../sentinel.txt",
                                   "ab cd", "ab;cd", "a$b"])
def test_a_token_a_start_could_not_have_written_is_refused_before_any_file_is_read(run, token):
    run.project("example-product", definition="full")
    logs = run.root / "system" / "logs"
    logs.mkdir(parents=True, exist_ok=True)
    (logs / "chain-walk-example-product-pending.d").mkdir()
    sentinel = run.root / "sentinel.txt"
    sentinel.write_text("keep")

    result = _hook(run, "--after-definition", token, "--definition-ended", "settled")

    assert result.returncode == 1
    assert result.stderr.strip().splitlines()[-1] == (
        f"walk: '{token}' is not a pending-launch token — refusing to read a file for it")
    assert sentinel.read_text() == "keep"
    assert run.change_calls() == []
