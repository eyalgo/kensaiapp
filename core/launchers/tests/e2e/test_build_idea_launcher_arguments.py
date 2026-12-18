"""Positional arguments and usage tests for the build-idea launcher."""

import pytest

from test_build_idea_launcher import _SCRIPT, run


def test_no_key_is_passed_unless_one_is_given(run):
    run.project("example-product")

    run("example-product")

    assert "--key" not in run.engine_argv()


def test_an_empty_unit_key_answers_as_none(run):
    run.project("example-product")

    with_none = run("example-product", "--dry-run")
    described_with_none = run.describe_argv()
    with_empty = run("example-product", "", "--dry-run")

    assert with_empty.returncode == with_none.returncode == 0, with_empty.stderr
    assert with_empty.stdout == with_none.stdout
    assert with_empty.stderr == with_none.stderr
    assert run.describe_argv() == described_with_none
    assert "--key" not in described_with_none


def test_a_unit_key_is_passed_as_key(run):
    run.project("example-product")

    result = run("example-product", "2026-09-18_a-unit")

    assert result.returncode == 0
    assert run.value("--key") == "2026-09-18_a-unit"


def test_a_second_positional_dies(run):
    run.project("example-product")

    result = run("example-product", "2026-09-18_a-unit", "another")

    assert result.returncode != 0
    assert "unexpected argument" in result.stderr
    assert run.engine_argv() == []


def test_no_project_arg_dies_with_usage(run):
    result = run()

    assert result.returncode != 0
    assert "usage:" in result.stderr
    assert run.engine_argv() == []


def test_an_unknown_project_dies_naming_the_card(run):
    result = run("nope")

    assert result.returncode != 0
    assert f"no project card at {run.root}/system/projects/nope/project.md" in result.stderr
    assert run.engine_argv() == []


@pytest.mark.parametrize("cli, said", [
    (("example-product", "--dry-run", "--instance-root", "{root}"),
     "build-idea: unknown flag: --instance-root"),
    # First, the flag is read as the project and the directory as the unit key, so the next word
    # is the one refused.
    (("--instance-root", "{root}", "example-product"),
     "build-idea: unexpected argument: example-product"),
], ids=["late", "first"])
def test_instance_root_is_refused_late_and_first(run, cli, said):
    """CP-953: this launcher takes no `--instance-root`. The directory named is a real instance
    root, so a launch that dropped the flag would run."""
    run.project("example-product")

    result = run(*(word.format(root=run.root) for word in cli))

    assert result.returncode != 0
    assert said.format(root=run.root) in result.stderr, result.stderr
    assert run.engine_argv() == []


def test_an_unknown_flag_dies(run):
    run.project("example-product")

    result = run("example-product", "--wat")

    assert result.returncode != 0
    assert "unknown flag" in result.stderr
    assert run.engine_argv() == []


def test_the_usage_line_and_the_usage_block_name_every_flag(run):
    result = run()

    header = _SCRIPT.read_text().split("set -euo pipefail", 1)[0]
    usage = header.split("# USAGE", 1)[1]
    for flag in ("--provider", "--dry-run", "--keep-awake", "--context-cap", "--gate-owners-mac",
                 "--chain-ended", "--stop"):
        assert flag in result.stderr and flag in usage, flag
