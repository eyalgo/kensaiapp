"""Tests for owner_launchers: the closed list of the five launchers, and the judging and the one
run of a call. The process port is a checked mock, so no launcher runs."""

from __future__ import annotations

import dataclasses
from pathlib import Path
from unittest.mock import call, create_autospec

import pytest

from kensai_mcp.domain.journey.launcher_call import LauncherEnding
from kensai_mcp.domain.journey.owner_launchers import (
    LAUNCHERS,
    LauncherOperation,
    LauncherRefusalReason,
    LauncherRefused,
    LauncherRunner,
)
from kensai_mcp.domain.journey.launcher_call import LauncherProcess

FIVE = ("walk", "change", "build-idea", "product-docs", "prd-and-finish-line")
EXTRA_ARGUMENTS = {
    LauncherOperation.START: (),
    LauncherOperation.STOP: ("--stop",),
    LauncherOperation.PREVIEW: ("--dry-run",),
}
ENDING = LauncherEnding(
    exit_status=0, signal=None, stdout="a line\n", stderr="", launch_error=None
)
REASONS = LauncherRefusalReason


def _runner(folder: Path):
    """A runner over a checked mock of the process port, and the mock."""
    process = create_autospec(LauncherProcess, spec_set=True, instance=True)
    process.run.return_value = ENDING
    return LauncherRunner(process, folder), process


def test_the_launchers_are_exactly_the_five_in_order():
    assert LAUNCHERS == FIVE


@pytest.mark.parametrize("operation", list(LauncherOperation))
@pytest.mark.parametrize("launcher", FIVE)
def test_each_operation_runs_its_launcher_once_with_its_arguments(tmp_path, launcher, operation):
    runner, process = _runner(tmp_path / "launchers")
    root = tmp_path / "instance"

    ending = runner.run(operation, root, {"project": "widgets", "launcher": launcher})

    program = str(tmp_path / "launchers" / launcher / "launcher.sh")
    assert process.mock_calls == [
        call.run((program, "widgets", *EXTRA_ARGUMENTS[operation]), root)
    ]
    assert ending is ENDING


def test_a_start_passes_no_flag_and_no_call_passes_an_option(tmp_path):
    runner, process = _runner(tmp_path)
    for operation in LauncherOperation:
        for launcher in FIVE:
            runner.run(operation, tmp_path, {"project": "widgets", "launcher": launcher})

    argvs = [made.args[0] for made in process.run.call_args_list]
    starts = argvs[: len(FIVE)]
    assert len(argvs) == 15
    assert all("--stop" not in argv and "--dry-run" not in argv for argv in starts)
    for argv in argvs:
        assert "--instance-root" not in argv
        options = [part for part in argv[2:] if part.startswith("-")]
        assert options in ([], ["--stop"], ["--dry-run"])


@pytest.mark.parametrize(
    ("root", "values", "reason", "refused_input"),
    [
        # the root
        ("/a\0b", {"project": "p", "launcher": "walk"}, REASONS.HOLDS_A_NUL, "instance_root"),
        # project
        ("/r", {"launcher": "walk"}, REASONS.MISSING, "project"),
        ("/r", {"project": 5, "launcher": "walk"}, REASONS.NOT_A_STRING, "project"),
        ("/r", {"project": None, "launcher": "walk"}, REASONS.NOT_A_STRING, "project"),
        ("/r", {"project": "", "launcher": "walk"}, REASONS.EMPTY, "project"),
        ("/r", {"project": ".", "launcher": "walk"}, REASONS.IS_DOT, "project"),
        ("/r", {"project": "..", "launcher": "walk"}, REASONS.IS_DOT, "project"),
        ("/r", {"project": "a/b", "launcher": "walk"}, REASONS.HOLDS_A_SEPARATOR, "project"),
        ("/r", {"project": "a\\b", "launcher": "walk"}, REASONS.HOLDS_A_SEPARATOR, "project"),
        ("/r", {"project": "a\0b", "launcher": "walk"}, REASONS.HOLDS_A_NUL, "project"),
        ("/r", {"project": "-x", "launcher": "walk"}, REASONS.LOOKS_LIKE_A_FLAG, "project"),
        ("/r", {"project": "--stop", "launcher": "walk"}, REASONS.LOOKS_LIKE_A_FLAG, "project"),
        ("/r", {"project": "- x", "launcher": "walk"}, REASONS.LOOKS_LIKE_A_FLAG, "project"),
        ("/r", {"project": "-", "launcher": "walk"}, REASONS.LOOKS_LIKE_A_FLAG, "project"),
        # launcher
        ("/r", {"project": "p"}, REASONS.MISSING, "launcher"),
        ("/r", {"project": "p", "launcher": 3}, REASONS.NOT_A_STRING, "launcher"),
        ("/r", {"project": "p", "launcher": None}, REASONS.NOT_A_STRING, "launcher"),
        *[
            ("/r", {"project": "p", "launcher": name}, REASONS.NOT_A_LAUNCHER, "launcher")
            for name in (
                "skill",
                "product-card",
                "product-skeleton",
                "cold-read",
                "ratify",
                "launch-eval-fix",
                "launch-skill-evals",
                "",
                "Walk",
                "walk ",
            )
        ],
    ],
)
def test_a_refused_call_returns_its_reason_and_input_and_makes_no_call(
    tmp_path, root, values, reason, refused_input
):
    runner, process = _runner(tmp_path)

    refused = runner.run(LauncherOperation.START, Path(root), values)

    assert refused == LauncherRefused(reason=reason, input=refused_input)
    assert process.mock_calls == []


def test_a_project_with_whitespace_that_does_not_begin_with_a_dash_is_run(tmp_path):
    runner, process = _runner(tmp_path)

    ending = runner.run(
        LauncherOperation.START, tmp_path, {"project": "my project", "launcher": "walk"}
    )

    assert ending is ENDING
    assert process.run.call_args.args[0][1] == "my project"


def test_a_value_failing_two_checks_gets_the_earlier_reason(tmp_path):
    runner, process = _runner(tmp_path)

    root_and_project = runner.run(
        LauncherOperation.START, Path("/a\0b"), {"project": "..", "launcher": "skill"}
    )
    project_and_launcher = runner.run(
        LauncherOperation.START, tmp_path, {"project": "a/b", "launcher": "skill"}
    )
    nul_and_dash = runner.run(
        LauncherOperation.START, tmp_path, {"project": "-\0", "launcher": "walk"}
    )

    assert root_and_project == LauncherRefused(REASONS.HOLDS_A_NUL, "instance_root")
    assert project_and_launcher == LauncherRefused(REASONS.HOLDS_A_SEPARATOR, "project")
    assert nul_and_dash == LauncherRefused(REASONS.HOLDS_A_NUL, "project")
    assert process.mock_calls == []


def test_a_refusal_is_a_frozen_value_naming_its_reason_and_input():
    refused = LauncherRefused(reason=REASONS.EMPTY, input="project")

    with pytest.raises(dataclasses.FrozenInstanceError):
        refused.input = "launcher"  # type: ignore[misc]
    assert REASONS.EMPTY == "empty"


def test_the_runner_never_resolves_the_launchers_folder(tmp_path):
    real = tmp_path / "real"
    real.mkdir()
    link = tmp_path / "link"
    link.symlink_to(real)
    folders = [link, tmp_path / "a" / ".." / "launchers", Path("relative") / "launchers"]

    for folder in folders:
        runner, process = _runner(folder)
        runner.run(LauncherOperation.START, tmp_path, {"project": "p", "launcher": "walk"})
        assert process.run.call_args.args[0][0] == str(folder / "walk" / "launcher.sh")
