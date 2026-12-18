"""Tests for `development-bash-approve.py` — what the hook does with the walk launcher.

WHY THIS FILE EXISTS: these tests sat in `test_development_bash_approve.py`, a file over its test
file budget, which the rename of the commit builder had to touch. The section moved here with every
assertion unchanged. `verdict` and the walk launcher's path, which the entry-point tests that stayed
also use, stay in `test_development_bash_approve.py`, and this file imports them from there; that
module loads the hook from its path.
"""

from __future__ import annotations

import pytest

from test_development_bash_approve import _WALK, verdict


# --- the walk launcher's dry run, and nothing else about it ---------------------------
#
# `<CORE>/launchers/walk/launcher.sh <project> --dry-run` prints what a walk would run and
# starts nothing. A session with no gitignored permission file has no other way to be let
# run it, so exactly that shape is approved. The launcher itself, with any other argument,
# starts a walk, so every other call to it defers like any head the safe set does not hold.

_WALK_ABSOLUTE = f"/opt/work/instance/{_WALK}"


def test_walk_launcher_dry_run_absolute_is_allowed():
    assert verdict(f"{_WALK_ABSOLUTE} product-development --dry-run") == "allow"


def test_walk_launcher_dry_run_relative_is_allowed():
    assert verdict(f"./{_WALK} product-development --dry-run") == "allow"
    assert verdict(f"{_WALK} product-development --dry-run") == "allow"


@pytest.mark.parametrize(
    "arguments",
    [
        "product-development",
        "--stop",
        "--stop --dry-run",
        "--provider codex --dry-run",
        "--keep-awake",
        "product-development --keep-awake",
        "product-development --dry-run --keep-awake",
        "",
    ],
)
def test_walk_launcher_without_dry_run_defers(arguments):
    assert verdict(f"{_WALK_ABSOLUTE} {arguments}") == "defer"


def test_walk_launcher_with_two_project_tokens_defers():
    assert verdict(f"{_WALK_ABSOLUTE} product-development other-project --dry-run") == "defer"


@pytest.mark.parametrize(
    "command",
    [
        f"{_WALK_ABSOLUTE} product-development --dry-run; rm x",
        f"{_WALK_ABSOLUTE} product-development --dry-run && ls",
        f"{_WALK_ABSOLUTE} product-development --dry-run | head -3",
        f"{_WALK_ABSOLUTE} product-development --dry-run > out.txt",
        f"ls && {_WALK_ABSOLUTE} product-development --dry-run",
        f"echo $({_WALK_ABSOLUTE} product-development --dry-run)",
    ],
)
def test_walk_launcher_dry_run_with_a_second_command_defers(command):
    assert verdict(command) == "defer"


@pytest.mark.parametrize(
    "head",
    [
        "core/launchers/change/launcher.sh",
        "x/walk/launcher.sh",
        "walk/launcher.sh",
        "core/launchers/walk/launcher.bash",
        "/opt/work/instance/core/launchers/walk-extra/launcher.sh",
    ],
)
def test_other_launcher_paths_defer(head):
    assert verdict(f"{head} product-development --dry-run") == "defer"


def test_computed_walk_launcher_head_defers():
    assert verdict(f"$X/{_WALK} product-development --dry-run") == "defer"
    assert verdict(f"${{ROOT}}/{_WALK} product-development --dry-run") == "defer"


def test_walk_launcher_head_with_a_parent_segment_defers():
    assert verdict(f"/opt/work/../other/{_WALK} product-development --dry-run") == "defer"
    assert verdict(f"../{_WALK} product-development --dry-run") == "defer"


def test_walk_launcher_dry_run_before_the_project_token_defers():
    assert verdict(f"{_WALK_ABSOLUTE} --dry-run product-development") == "defer"


def test_existing_safe_set_and_risky_cases_are_unchanged():
    assert verdict("ls -la") == "allow"
    assert verdict("cat a.txt && head -5 b.txt | wc -l") == "allow"
    assert verdict("npx @google/design.md@0.4.0 lint docs/DESIGN.md") == "allow"
    assert verdict("git push origin main") == "defer"
    assert verdict("rm -rf /") == "defer"
    assert verdict("uuidgen | tr -d '-'") == "defer"
