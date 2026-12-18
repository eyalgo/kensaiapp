"""Argument tests for the skill-evals launcher."""

from __future__ import annotations

from test_launch_skill_evals import run


# --- guards ------------------------------------------------------------------


def test_no_skill_arg_dies_with_usage(run):
    result = run()
    assert result.returncode != 0
    assert "usage: launch-skill-evals" in result.stderr


def test_unknown_skill_dies_before_launching(run):
    result = run("nope")
    assert result.returncode != 0
    assert "no skill at" in result.stderr
    assert run.launched_argv() == []


def test_skill_without_evals_json_dies_before_launching(run):
    run.skill("demo-skill", evals=False)
    result = run("demo-skill")
    assert result.returncode != 0
    assert "nothing to benchmark" in result.stderr
    assert run.launched_argv() == []


def test_a_path_shaped_argument_is_rejected(run):
    # The launcher takes a skill NAME, not a path. Accepting a path would let a caller point the
    # round at a directory outside the instance.
    run.skill("demo-skill")
    result = run(".claude/skills/demo-skill")
    assert result.returncode != 0
    assert "is a skill NAME, not a path" in result.stderr
    assert run.launched_argv() == []


def _assert_refused_before_any_run(run, result, said):
    assert result.returncode != 0
    assert said in result.stderr
    assert "DRY RUN — would launch" not in result.stdout
    assert run.launched_argv() == []


def test_empty_instance_root_is_refused(run):
    run.skill("demo-skill")
    result = run("--instance-root", "", "demo-skill", "--dry-run")
    _assert_refused_before_any_run(
        run, result, "launch-skill-evals: the directory after --instance-root is empty"
    )


def test_unknown_flag_after_the_skill_is_refused(run):
    run.skill("demo-skill")
    result = run("demo-skill", "--dry-run", "--bogus")
    _assert_refused_before_any_run(run, result, "launch-skill-evals: unknown argument: '--bogus'")


def test_spare_positional_is_refused(run):
    run.skill("demo-skill")
    result = run("demo-skill", "spare", "--dry-run")
    _assert_refused_before_any_run(run, result, "launch-skill-evals: unknown argument: 'spare'")


def test_an_empty_argument_after_the_skill_is_refused(run):
    run.skill("demo-skill")
    result = run("demo-skill", "", "--dry-run")
    _assert_refused_before_any_run(
        run, result, "launch-skill-evals: unknown argument: '' — the argument is empty"
    )


def test_late_instance_root_is_refused_naming_it(run):
    run.skill("demo-skill")
    result = run("demo-skill", "--dry-run", "--instance-root", str(run.root))
    _assert_refused_before_any_run(run, result, "unknown argument: --instance-root")


def test_leading_instance_root_is_used_from_outside_it(run, tmp_path_factory):
    run.skill("demo-skill")
    elsewhere = tmp_path_factory.mktemp("elsewhere")
    result = run("--instance-root", str(run.root), "demo-skill", "--dry-run", cwd=str(elsewhere))
    assert result.returncode == 0, result.stderr
    assert "DRY RUN" in result.stdout
    assert str(run.root) in result.stdout


def test_caller_cannot_append_to_the_prompt(run):
    # The whole reason the launcher exists. Trailing words are refused; they never reach a run.
    run.skill("demo-skill")
    result = run("demo-skill", "and", "also", "rewrite", "the", "skill")
    _assert_refused_before_any_run(run, result, "launch-skill-evals: unknown argument: 'and'")
