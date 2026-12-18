"""Instance-root argument tests for the skill launcher."""

from test_skill_shared_helpers_1 import (
    _ABSENT_WAIT,
    demo,
    run,
)


def _assert_refused_with_no_plan(run, result, said):
    assert result.returncode != 0
    assert said in result.stderr, result.stderr
    assert "DRY RUN — would launch" not in result.stdout
    assert run.launched_argv(wait=_ABSENT_WAIT) == []
    assert run.watcher_argv(wait=_ABSENT_WAIT) == []


def test_empty_instance_root_is_refused(demo):
    # A project with no card, so the start-of-run checks let the launch reach the launcher's parse.
    result = demo("--instance-root", "", "demo", "no-card-here", "--dry-run")

    _assert_refused_with_no_plan(demo, result, "skill: the directory after --instance-root is empty")


def test_a_second_instance_root_is_refused(demo, tmp_path_factory):
    other = tmp_path_factory.mktemp("other")

    result = demo(
        "--instance-root", str(demo.root), "demo", "--instance-root", str(other), "--dry-run"
    )

    _assert_refused_with_no_plan(demo, result, "unknown argument: --instance-root")


def test_instance_root_as_the_first_argument_sets_the_root(demo, tmp_path_factory):
    elsewhere = tmp_path_factory.mktemp("elsewhere")

    result = demo("--instance-root", str(demo.root), "demo", "some-project", "--dry-run", cwd=str(elsewhere))

    assert result.returncode == 0, result.stderr
    assert "Argument:  <project> some-project" in result.stdout
