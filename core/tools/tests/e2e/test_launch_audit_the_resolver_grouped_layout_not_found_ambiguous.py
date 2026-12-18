"""Contract tests for `launch-audit.sh`.

Deliberately small — the guards, the round resolution delegated to `auditrun`, the fixed-prompt
guarantee, and the fail-closed handoff (chain into `launch-fix-author.sh`, or halt+notify) that
reads the round's own `audit.md` after the completion watch returns. Unlike the detach-and-return
siblings, this launcher always watches FOREGROUND — there is no `--wait` flag, because acting
after the run stops is what the launcher exists to do.

Isolation, as in `test_launch_fix_author.py`: the core-resident launcher derives its own core as
`SCRIPT_DIR/..` (Task 18) and resolves its instance root from its cwd (`$PWD`), so the fixture
copies the launcher and the pin machinery it now unconditionally reaches — `pin_enter` sources
`pin_run.sh`, which shells out to `pin.py`, and the one Claude builder `agent_run.py` (and its own
three module imports `model_assignment.py`, `task_context.py` and `env_file.py`) — into `<tmp>/example-satellite/core/tools/`,
and runs the script from there with `<tmp>/example-satellite/` as cwd, making that the instance root,
with `<tmp>/example-host/` — the host its `.env` binds — for its `--add-dir` to resolve to. `<tmp>/example-satellite/`
itself carries a `pin.json`, the same trick `core/launchers/tests/e2e/test_skill_shared_helpers_1.py`'s `_isolated_core`
uses — so `pin_enter` finds this tree already its own pin and neither re-execs nor copies the host:
what the fixture builds is exactly what runs. A fake `claude` on PATH records the argv it was
handed — the assertion surface for the fixed-prompt guarantee. The completion watch is always
stubbed via `$LAUNCH_AUDIT_WATCHER` (a recording, instantly-terminal Python stub — there is no
"real watcher" path to test here, since the watch is unconditional). The fail-closed handoff reads
`audit.md` off disk AFTER the watch returns — a test simulating a landed audit sets
`CLAUDE_WRITES_AUDIT_AT` so the stub `claude` writes the file as its one side effect (mirroring
what the real run would produce), never pre-creating it before the resolve step, which would trip
the refuse-to-overwrite guard on an explicit version instead. `launch-fix-author.sh` is likewise
stubbed as a sibling script beside the copied launcher, recording its own argv.
"""


from __future__ import annotations
import json
import os
import re
import shutil
import subprocess
from pathlib import Path
import pytest
import test_support_instance_root
from test_support_python3_stub import python3_calls_outside_uv, python3_that_only_fails

from test_launch_audit import (
    _DELIVERED_PROVIDERS,
    run,
)



# --- the resolver: grouped layout, not-found, ambiguous, missing resolver ----


def test_a_grouped_skill_resolves_and_the_prompt_names_the_grouped_round(run):
    d = run.grouped_round("1.0.0")
    result = run("thing", "--dry-run")
    assert result.returncode == 0
    assert str(d) in result.stdout


def test_grouped_fixture_builds_no_flat_path(run):
    run.grouped_round("1.0.0")
    assert not (run.root / ".claude" / "skills").exists()


def test_the_instance_root_override_still_honours_the_flat_layout(run):
    """condition 2's own test, unchanged — must keep passing after the resolver adoption."""
    alt_root = run.tmp / "alt-instance"
    d = alt_root / ".claude" / "skills" / "thing" / "evidence" / "v1.0.0"
    d.mkdir(parents=True)
    (alt_root / ".providers.toml").write_text(_DELIVERED_PROVIDERS)
    empty_cwd = run.tmp / "elsewhere"
    empty_cwd.mkdir()
    result = run("--instance-root", str(alt_root), "thing", "--dry-run", cwd=empty_cwd)
    assert result.returncode == 0
    assert "v1.0.0" in result.stdout


def test_unknown_skill_dies_before_launching_naming_no_layout(run):
    result = run("nope")
    assert result.returncode != 0
    assert "no skill at" in result.stderr
    assert str(run.root) in result.stderr          # the root searched
    assert "'nope'" in result.stderr                # the skill name
    assert ".claude/skills" not in result.stderr
    assert "skills/" not in result.stderr
    assert run.launched_argv() == []


def test_stderr_noise_on_a_clean_resolve_never_reaches_the_captured_path(run):
    """The resolver's own stderr is folded into the captured value today (2>&1), so any text a
    future resolver version prints on a successful exit would land INSIDE skill_dir. A stub
    resolver here — exit 0, a real directory on stdout, a line of noise on stderr — proves the
    fold does not happen: the launcher proceeds against the stdout path alone."""
    d = run.round("1.0.0", audit=False)
    skill_dir = d.parents[1]
    stub = run.tmp / "stub_resolver.py"
    stub.write_text(
        "import sys\n"
        f"print({str(skill_dir)!r})\n"
        "print('resolver: a future warning', file=sys.stderr)\n"
    )
    result = run("thing", "--dry-run", extra_env={"LAUNCH_AUDIT_RESOLVER": str(stub)})
    assert result.returncode == 0, result.stderr
    assert "resolver: a future warning" not in result.stdout
    assert str(skill_dir) in result.stdout


def test_ambiguous_skill_dies_naming_both_matching_directories(run):
    d1 = run.grouped_skill("g1")
    d2 = run.grouped_skill("g2")
    result = run("thing")
    assert result.returncode != 0
    assert str(d1) in result.stderr
    assert str(d2) in result.stderr
    assert run.launched_argv() == []


def test_ambiguous_message_differs_from_not_found_message(run):
    run.grouped_skill("g1")
    run.grouped_skill("g2")
    ambiguous = run("thing")
    not_found = run("nope")
    assert ambiguous.stderr != not_found.stderr
    assert ambiguous.returncode != 0
    assert not_found.returncode != 0


def test_a_missing_resolver_dies_as_this_launcher_not_a_traceback(run):
    run.remove_resolver()
    result = run("thing")
    assert result.returncode != 0
    assert "launch-audit:" in result.stderr
    assert "usage: launch-audit.sh" in result.stderr
    assert "Traceback" not in result.stderr
    assert run.launched_argv() == []
