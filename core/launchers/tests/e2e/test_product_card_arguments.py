"""Project and instance-root argument tests for the product-card launcher."""

from __future__ import annotations

import os
import subprocess
from test_product_card import _SCRIPT, run


# --- Task 1 — the launcher takes a project name -------------------------------------------------


def test_the_script_is_executable_and_parses():
    assert os.access(_SCRIPT, os.X_OK), "the launcher must be executable"
    parsed = subprocess.run(["bash", "-n", str(_SCRIPT)], capture_output=True, text=True)
    assert parsed.returncode == 0, parsed.stderr


def test_no_argument_dies_with_the_usage_line(run):
    result = run()

    assert result.returncode != 0
    assert "usage:" in result.stderr
    assert "<project>" in result.stderr


def test_an_argument_holding_a_slash_is_refused_as_a_path(run):
    """Identity in, file derived. A path lets a caller name a directory the card never points at,
    and the two halves would then disagree about which product they are acting on."""
    result = run("system/projects/example-product")

    assert result.returncode != 0
    assert "project name" in result.stderr


def test_more_than_one_positional_is_refused(run):
    run.project("example-product")

    result = run("example-product", "extra")

    assert result.returncode != 0


def test_a_project_with_no_card_is_refused_naming_the_path(run):
    result = run("ghost")

    assert result.returncode != 0
    assert "system/projects/ghost/project.md" in result.stderr


# --- a refused argument is refused before either half --------------------------------------------


def _assert_refused_before_either_half(run, result, said):
    assert result.returncode != 0
    assert said in result.stderr
    assert "DRY RUN" not in result.stdout
    assert run.claude_argv() == []
    assert run.skeleton_argv() == []


def test_empty_instance_root_is_refused(run):
    result = run("--instance-root", "", "no-card-here", "--dry-run")

    _assert_refused_before_either_half(
        run, result, "product-card: the directory after --instance-root is empty"
    )


def test_empty_argument_before_the_project_is_refused(run):
    result = run("", "no-card-here", "--dry-run")

    _assert_refused_before_either_half(
        run, result, "product-card: unknown argument: '' — the argument is empty"
    )


def test_empty_argument_after_the_project_is_refused(run):
    result = run("no-card-here", "", "--dry-run")

    _assert_refused_before_either_half(
        run, result, "product-card: unknown argument: '' — the argument is empty"
    )


def test_late_instance_root_is_refused_naming_it(run):
    """CP-942: the flag works only first. The card resolves under the directory named, so a
    launch that dropped the flag would run."""
    run.project("example-product")

    result = run("example-product", "--dry-run", "--instance-root", str(run.root))

    _assert_refused_before_either_half(
        run, result, "product-card: unknown argument: --instance-root after the first argument"
    )


def test_project_after_a_flag_still_works(run):
    run.project("example-product")

    result = run("--dry-run", "example-product")

    assert result.returncode == 0, result.stderr
    assert "the card half would run" in result.stdout


def test_leading_instance_root_is_used_from_outside_it(run, tmp_path_factory):
    run.project("example-product")
    elsewhere = tmp_path_factory.mktemp("elsewhere")

    result = subprocess.run(
        [str(_SCRIPT), "--instance-root", str(run.root), "example-product", "--dry-run"],
        cwd=str(elsewhere),
        capture_output=True,
        text=True,
        env=run.env,
    )

    assert result.returncode == 0, result.stderr
    assert str(run.root) in result.stdout
