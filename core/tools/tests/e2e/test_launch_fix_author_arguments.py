"""Skill, version and instance-root argument tests for the fix-author launcher."""

from __future__ import annotations

from test_launch_fix_author import run


# --- version resolution ------------------------------------------------------


def test_newest_version_wins_numerically_not_lexically(run):
    """v3.17.0 beats v3.4.0 — a lexical sort gets this pair backwards."""
    run.round("3.4.0")
    run.round("3.17.0")
    result = run("thing", "--dry-run")
    assert "round v3.17.0" in result.stdout
    assert "v3.4.0" not in result.stdout


def test_a_version_without_an_audit_is_not_chosen_as_newest(run):
    run.round("1.0.0")
    run.round("2.0.0", audit=False)
    result = run("thing", "--dry-run")
    assert "round v1.0.0" in result.stdout


def test_an_explicit_version_is_honoured(run):
    run.round("1.0.0")
    run.round("2.0.0")
    result = run("thing", "1.0.0", "--dry-run")
    assert "round v1.0.0" in result.stdout


# --- arguments ---------------------------------------------------------------
#
# Each refused launch below would run if the refused argument were dropped: rounds 1.0.0 and
# 1.1.0 both exist, both are audited and neither has a packet.


def _two_rounds(run):
    run.round("1.0.0")
    run.round("1.1.0")


def _assert_refused_before_any_run(run, result, said):
    assert result.returncode != 0
    assert said in result.stderr, result.stderr
    assert "DRY RUN — would launch" not in result.stdout
    assert run.adapter_calls() == []
    assert run.launched_argv() == []


def test_empty_instance_root_is_refused(run):
    _two_rounds(run)
    result = run("--instance-root", "", "thing", "--dry-run")
    _assert_refused_before_any_run(
        run, result, "launch-fix-author: the directory after --instance-root is empty"
    )


def test_unknown_flag_is_not_read_as_the_version(run):
    _two_rounds(run)
    result = run("thing", "--bogus", "1.0.0", "--dry-run")
    _assert_refused_before_any_run(run, result, "launch-fix-author: unknown argument: '--bogus'")
    assert "round v1.0.0" not in result.stdout


def test_second_version_is_refused(run):
    _two_rounds(run)
    result = run("thing", "1.1.0", "1.0.0", "--dry-run")
    _assert_refused_before_any_run(run, result, "launch-fix-author: unknown argument: '1.0.0'")


def test_version_after_an_empty_version_is_refused(run):
    _two_rounds(run)
    result = run("thing", "", "1.0.0", "--dry-run")
    _assert_refused_before_any_run(run, result, "launch-fix-author: unknown argument: '1.0.0'")


def test_an_empty_argument_after_the_version_is_refused(run):
    _two_rounds(run)
    result = run("thing", "1.0.0", "", "--dry-run")
    _assert_refused_before_any_run(
        run, result, "launch-fix-author: unknown argument: '' — the argument is empty"
    )


def test_late_instance_root_is_refused_naming_it(run):
    _two_rounds(run)
    result = run("thing", "--dry-run", "--instance-root", str(run.root))
    _assert_refused_before_any_run(run, result, "unknown argument: --instance-root")


def test_an_empty_version_works_as_no_version(run):
    _two_rounds(run)
    with_empty = run("thing", "", "--dry-run")
    with_none = run("thing", "--dry-run")
    assert with_empty.returncode == 0, with_empty.stderr
    assert "round v1.1.0" in with_empty.stdout
    assert with_empty.stdout == with_none.stdout
