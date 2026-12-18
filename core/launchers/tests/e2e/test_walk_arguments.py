"""Argument and card validation tests for the walk launcher."""

from __future__ import annotations

import pytest
from test_walk_shared_helpers_1 import (
    run,
)


# --- the guards -------------------------------------------------------------------------------


def test_no_project_arg_dies_with_usage(run):
    result = run()

    assert result.returncode != 0
    assert "usage:" in result.stderr
    assert run.engine_argv() == []


def test_an_unknown_project_dies_naming_the_card_it_looked_for(run):
    result = run("ghost")

    assert result.returncode != 0
    assert "system/projects/ghost/project.md" in result.stderr
    assert run.engine_argv() == []


def test_a_card_with_no_product_path_dies_rather_than_guessing(run):
    run.project("example-product", card="# example-product\n\nno path here\n**Behave:** none — a test card\n")

    result = run("example-product")

    assert result.returncode != 0
    assert "Product path" in result.stderr
    assert run.engine_argv() == []


def test_an_unknown_flag_dies(run):
    run.project("example-product")

    result = run("example-product", "--steps")

    assert result.returncode != 0
    assert "unknown flag" in result.stderr
    assert run.engine_argv() == []


def test_a_second_positional_dies_saying_the_change_is_discovered(run):
    """Nothing is named to this launcher but the project: the station and the change are both
    read off the disk, which is what makes a relaunch resume rather than restart."""
    run.project("example-product")

    result = run("example-product", "2026-09-17_something")

    assert result.returncode != 0
    assert "unexpected argument" in result.stderr
    assert run.engine_argv() == []


@pytest.mark.parametrize("cli, said", [
    (("example-product", "--dry-run", "--instance-root", "{root}"),
     "walk: unknown flag: --instance-root"),
    (("--instance-root", "{root}", "example-product"), "walk: unexpected argument: {root}"),
], ids=["late", "first"])
def test_instance_root_is_refused_late_and_first(run, cli, said):
    """This launcher takes no `--instance-root`. The directory named is a real instance root, so a
    launch that dropped the flag would run."""
    run.project("example-product")

    result = run(*(word.format(root=run.root) for word in cli))

    assert result.returncode != 0
    assert said.format(root=run.root) in result.stderr, result.stderr
    assert run.engine_argv() == []
    assert run.describe_argv() == []
