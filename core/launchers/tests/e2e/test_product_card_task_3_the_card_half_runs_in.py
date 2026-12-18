"""The setup step's launcher: the card half, then the skeleton half, in that order.

Layer 5 throughout (`<CORE>/doctrine/engineering/languages/shell/testing.md` § The layers) — the real
script through its real entry point, with the outside world stubbed. Two things are stubbed and
nothing else: a fake `claude` on `PATH` that records the argv it was handed, in the shape
`core/launchers/tests/e2e/test_launch_eval_fix.py` uses one; and the skeleton launcher, reached through
`LAUNCH_PRODUCT_CARD_SKELETON`, which records its own argv and replays a scripted stdout so a test
can say what its dry run found.

No case pays for a model run.
"""


from __future__ import annotations
import os
import re
import shlex
import subprocess
from pathlib import Path
import pytest
import test_support_instance_root
from test_support_python3_stub import python3_calls_outside_uv, python3_that_only_fails
import launcher_telemetry_test_support as support
from kensaiapp_launchers_conftest import _plugin_skills
from path_test_support import path_without_caffeinate
from provenance_test_support import (
    assert_provenance_stamped,
    REFUSED_OWN_INTELLIGENCE,
    place_own_skill,
    place_refused_own_skill,
)
from test_skill_launcher_telemetry import install_telemetry_command

from test_product_card import (
    run,
)



# --- Task 3 — the card half runs in Principal PM posture, in the foreground ---------------------


def test_dry_run_prints_the_pin_line(run):
    # Task 15: pin_enter runs right after the CORE_DIR guard, ahead of everything else.
    run.project("example-product")

    result = run("example-product", "--dry-run")

    assert result.returncode == 0, result.stderr
    assert re.search(r"^Pin: .+\(inherited\)$", result.stdout, re.MULTILINE)


def test_the_command_carries_the_pin_delivery_and_the_launchers_own_flags(run):
    # Task 15: the card half's argv comes from the adapter's --print-argv, carrying the pin
    # delivery alongside the launcher's own --agent (the group --add-dir is covered by the
    # existing satellite test above — Sub-job I keeps it, unlike the skill launcher's own).
    run.project("example-product")

    result = run("example-product", "--dry-run")

    assert result.returncode == 0, result.stderr
    line = next(l for l in result.stdout.splitlines() if l.strip().startswith("claude"))
    argv = shlex.split(line.strip())
    assert argv[argv.index("--agent") + 1] == "principal-pm"
    assert argv[argv.index("--setting-sources") + 1] == "user"
    assert "--plugin-dir" in argv


def test_the_claude_launch_grants_product_card(run):
    run.project("example-product")

    result = run("example-product", "--dry-run")

    assert result.returncode == 0, result.stderr
    line = next(l for l in result.stdout.splitlines() if l.strip().startswith("claude"))
    listed, groups = _plugin_skills(shlex.split(line.strip()))
    assert "product-card" in listed
    assert groups == {"interactive-product"}


def test_the_variable_is_no_force_and_the_command_is_unchanged(run):
    """product-card reads no force: an exported provider neither changes the command nor
    refuses."""
    run.project("example-product")
    env = dict(run.env, KENSAIAPP_AGENT_PROVIDER="codex")

    result = run("example-product", "--dry-run", use_env=env)

    assert result.returncode == 0, result.stderr
    line = next(l for l in result.stdout.splitlines() if l.strip().startswith("claude"))
    argv = shlex.split(line.strip())
    assert "-p" in argv


def test_product_card_still_runs_in_the_foreground(run):
    # Task 15: shape print for product-card (claude -p), never background — the card half's
    # output gates the skeleton half, so it cannot be a detached run (see the launcher's header).
    run.project("example-product")

    result = run("example-product", "--dry-run")

    assert result.returncode == 0, result.stderr
    line = next(l for l in result.stdout.splitlines() if l.strip().startswith("claude"))
    argv = shlex.split(line.strip())
    assert "-p" in argv
    assert "--bg" not in argv


def test_dry_run_prints_the_card_command_and_launches_nothing(run):
    run.project("example-product")

    result = run("example-product", "--dry-run")

    assert result.returncode == 0, result.stderr
    assert "product-card" in result.stdout
    assert "principal-pm" in result.stdout
    assert run.claude_argv() == []
    assert run.skeleton_argv() == []


def test_the_card_command_carries_print_mode_and_never_bg(run):
    """`--bg` would detach the half whose output the skeleton half reads, so the skeleton would run
    against the card as it stood before. `-p` is the foreground form. Read as TOKENS, never a raw
    substring of stdout — the pin delivery's own `--agents` JSON (Task 15) carries `claude --bg` in
    an agent file's own prose, which a substring check would misread as the card command itself."""
    run.project("example-product")

    result = run("example-product", "--dry-run")

    line = next(l for l in result.stdout.splitlines() if l.strip().startswith("claude"))
    argv = shlex.split(line.strip())
    assert "-p" in argv
    assert "--bg" not in argv


def test_a_real_run_hands_claude_what_the_dry_run_printed(run):
    run.project("example-product")

    planned = run("example-product", "--dry-run")
    actual = run("example-product")

    assert actual.returncode == 0, actual.stderr
    recorded = run.claude_argv()
    assert recorded, "the card half must actually run"
    for token in ("-p", "--agent", "principal-pm"):
        assert token in recorded, recorded
        assert token in planned.stdout



def test_a_satellite_is_granted_the_hosts_product_card_group(run, tmp_path_factory):
    """A satellite holds no skills: product-card is found in the host, and its group there is
    what the card half is granted."""
    run.project("example-product")
    host = tmp_path_factory.mktemp("host")
    test_support_instance_root.give_python(host)
    skill_dir = host / "skills" / "principal-pm" / ".claude" / "skills" / "product-card"
    skill_dir.mkdir(parents=True)
    (skill_dir / "SKILL.md").write_text("---\nname: product-card\n---\n")
    run.env["LAUNCH_PRODUCT_CARD_SKILLS_ROOT"] = str(host)
    assert not (run.root / "skills").exists()

    result = run("example-product", "--dry-run")

    assert result.returncode == 0, result.stderr
    # `--add-dir` and its value, whichever spelling the adapter wrote (`b7fe07e8d`: the pin's own
    # is one token, but a group grant like this one is not required to be).
    assert re.search(
        rf"--add-dir[= ]{re.escape(str(host / 'skills' / 'principal-pm'))}",
        " ".join(result.stdout.split()),
    )
