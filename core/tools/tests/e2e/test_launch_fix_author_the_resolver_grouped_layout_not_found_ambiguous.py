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
    run,
)



# --- the resolver: grouped layout, not-found, ambiguous, missing resolver ----
#
# The skill directory comes from core/tools/skill_path.py instead of the flat literal, so a
# skill present only under skills/<group>/.claude/skills/<name> resolves and runs exactly like
# a flat one. The fixture copies the real resolver beside the launcher (trap 1, ad_hoc_plan.md
# § Two traps) — the launcher's own SCRIPT_DIR is the fake tree, not the real repo.


def test_a_grouped_skill_resolves_and_runs(run):
    d = run.grouped_round("1.0.0")
    result = run("thing", "1.0.0")
    assert result.returncode == 0
    argv = run.launched_argv()
    assert argv[:2] == ["--bg", f"author the fix packet for the thing skill from the audit at "
                                f"{d / 'audit.md'}. write it to {d / 'fix_packet.md'}."]
    assert "--agent" in argv and argv[argv.index("--agent") + 1] == "kaizen-fix-author"


def test_grouped_fixture_builds_no_flat_path(run):
    run.grouped_round("1.0.0")
    assert not (run.root / ".claude" / "skills").exists()


def test_the_flat_case_still_resolves_with_no_grouped_layer_present(run):
    """The existing flat-layout behaviour, unchanged by the resolver adoption."""
    d = run.round("1.0.0")
    result = run("thing", "1.0.0")
    assert result.returncode == 0
    argv = run.launched_argv()
    assert argv[:2] == ["--bg", f"author the fix packet for the thing skill from the audit at "
                                f"{d / 'audit.md'}. write it to {d / 'fix_packet.md'}."]


def test_unknown_skill_dies_before_launching_naming_no_layout(run):
    result = run("nope")
    assert result.returncode != 0
    assert "no skill at" in result.stderr
    assert str(run.root) in result.stderr          # the root searched
    assert "'nope'" in result.stderr                # the skill name
    assert ".claude/skills" not in result.stderr
    assert "skills/" not in result.stderr
    assert run.launched_argv() == []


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


def test_stderr_noise_on_a_clean_resolve_never_reaches_the_captured_path(run):
    """The resolver's own stderr is folded into the captured value today (2>&1), so any text a
    future resolver version prints on a successful exit would land INSIDE skill_dir. A stub
    resolver here — exit 0, a real directory on stdout, a line of noise on stderr — proves the
    fold does not happen: the launcher proceeds against the stdout path alone, and the noise
    reaches neither the launched argv nor stdout."""
    d = run.round("1.0.0")
    skill_dir = run.root / ".claude" / "skills" / "thing"
    stub = run.root.parent / "stub_resolver.py"
    stub.write_text(
        "import sys\n"
        f"print({str(skill_dir)!r})\n"
        "print('resolver: a future warning', file=sys.stderr)\n"
    )
    run.env["LAUNCH_AUTHOR_RESOLVER"] = str(stub)
    result = run("thing", "1.0.0")
    assert result.returncode == 0, result.stderr
    argv = run.launched_argv()
    assert argv[:2] == ["--bg", f"author the fix packet for the thing skill from the audit at "
                                f"{d / 'audit.md'}. write it to {d / 'fix_packet.md'}."]
    assert "resolver: a future warning" not in " ".join(argv)
    assert "resolver: a future warning" not in result.stdout


def test_a_missing_resolver_dies_as_this_launcher_not_a_traceback(run):
    run.remove_resolver()
    result = run("thing")
    assert result.returncode != 0
    assert "launch-fix-author:" in result.stderr
    assert "usage: launch-fix-author.sh" in result.stderr
    assert "Traceback" not in result.stderr
    assert run.launched_argv() == []
