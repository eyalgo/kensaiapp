"""Skill, version and instance-root argument tests for the audit launcher."""

from __future__ import annotations

import pytest
from test_launch_audit import _SCRIPT, run


# --- guards ------------------------------------------------------------------


def test_no_skill_arg_dies_with_usage(run):
    result = run()
    assert result.returncode == 1
    assert "usage: launch-audit.sh <skill>" in result.stderr


def test_unknown_skill_dies_before_launching(run):
    result = run("nope")
    assert result.returncode == 1
    assert "is 'nope' a real skill?" in result.stderr
    assert run.launched_argv() == []


def test_skill_without_evidence_vault_dies(run):
    run.skill("thing")
    result = run("thing")
    assert result.returncode == 1
    assert "nothing has been audited" in result.stderr
    assert run.launched_argv() == []


# --- arguments -----------------------------------------------------------------
#
# Each refused launch below would run if the refused argument were dropped: rounds 1.0.0 and
# 1.1.0 both exist and neither is audited.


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
        run, result, "launch-audit: the directory after --instance-root is empty"
    )


def test_unknown_flag_is_not_read_as_the_version(run):
    _two_rounds(run)
    result = run("thing", "--bogus", "1.0.0", "--dry-run")
    _assert_refused_before_any_run(run, result, "launch-audit: unknown argument: '--bogus'")


def test_second_version_is_refused(run):
    _two_rounds(run)
    result = run("thing", "1.1.0", "1.0.0", "--dry-run")
    _assert_refused_before_any_run(run, result, "launch-audit: unknown argument: '1.0.0'")


def test_version_after_an_empty_version_is_refused(run):
    _two_rounds(run)
    result = run("thing", "", "1.0.0", "--dry-run")
    _assert_refused_before_any_run(run, result, "launch-audit: unknown argument: '1.0.0'")


def test_an_empty_argument_after_the_version_is_refused(run):
    _two_rounds(run)
    result = run("thing", "1.0.0", "", "--dry-run")
    _assert_refused_before_any_run(
        run, result, "launch-audit: unknown argument: '' — the argument is empty"
    )


@pytest.mark.parametrize("version", [["1.0.0"], []], ids=["with-a-version", "with-none"])
def test_late_instance_root_is_refused_naming_it_not_a_round(run, version):
    _two_rounds(run)
    result = run("thing", *version, "--dry-run", "--instance-root", str(run.root))
    _assert_refused_before_any_run(run, result, "unknown argument: --instance-root")
    assert "no round" not in result.stderr


def test_unknown_flag_is_refused_before_the_skill_is_looked_up(run):
    result = run("nope", "--bogus")
    _assert_refused_before_any_run(run, result, "launch-audit: unknown argument: '--bogus'")
    assert "no skill at" not in result.stderr


def test_leading_instance_root_naming_no_directory_is_refused(run):
    _two_rounds(run)
    result = run("--instance-root", str(run.tmp / "missing"), "thing", "--dry-run")
    assert result.returncode != 0
    assert result.stderr.strip()
    assert "DRY RUN — would launch" not in result.stdout
    assert run.adapter_calls() == []


@pytest.mark.parametrize(
    "args",
    [["", "--dry-run"], ["--dry-run"], ["1.0.0", "--dry-run", "--keep-awake"]],
    ids=["empty-version", "no-version", "version-and-flags"],
)
def test_forms_that_work_today_still_work(run, args):
    _two_rounds(run)
    result = run("thing", *args)
    assert result.returncode == 0, result.stderr
    assert "DRY RUN — would launch" in result.stdout


_USAGE_LINE = (
    "usage: launch-audit.sh <skill> [version] [--dry-run] [--keep-awake] [--audit-only] "
    "[--surfaces-owner-work]"
)

_USAGE_HEADER = """# USAGE
#   <CORE>/tools/launch-audit.sh [--instance-root <dir>] <skill> [version] [--dry-run]
#                                 [--keep-awake] [--audit-only] [--surfaces-owner-work]
#                                                                       (run from the instance root)
#     --instance-root <dir>   override the instance root (default: cwd); must come first
#     <skill>                a skill with an evidence vault, e.g. product-prd
#     [version]              e.g. 3.17.0 — omitted means the NEWEST evidence/v*/ with no audit.md
#     --dry-run               print the exact claude command, but do not launch
#     --keep-awake            keep the Mac awake (caffeinate) across the foreground watch
#     --audit-only             stop after the audit lands — never chain into launch-fix-author.sh
#     --surfaces-owner-work   this round's evidence surfaces the owner's own work (never inferred
#                             from the evidence itself — a caller-supplied fact only)
#
"""


@pytest.mark.parametrize("args", [[], ["not/a/skill"]], ids=["no-argument", "rejected-skill-name"])
def test_usage_never_shows_instance_root_late(run, args):
    result = run(*args)
    assert result.returncode != 0
    assert f"launch-audit: {_USAGE_LINE}\n" in result.stderr, result.stderr


def test_the_header_usage_block_shows_instance_root_first():
    text = _SCRIPT.read_text()
    block = text[text.index("# USAGE\n") : text.index("# PERMISSIONS\n")]
    assert block == _USAGE_HEADER
