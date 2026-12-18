"""Instance-root argument tests for the companion self-answer launcher."""

from __future__ import annotations

from test_companion_self_answer_shared_helpers_3 import (
    _ABSENT_WAIT,
    run,
)


# --- --instance-root override ----------------------------------------------------------------


def test_instance_root_override_is_honoured(run, tmp_path_factory):
    elsewhere = tmp_path_factory.mktemp("elsewhere")
    product = run.project("example-product")
    run.document(product, "fdr")

    result = run("--instance-root", str(run.root), "example-product", "fdr", cwd=str(elsewhere))

    assert result.returncode == 0
    assert run.launched_argv() != []


def _assert_refused_before_any_run(run, result, said):
    assert result.returncode != 0
    assert said in result.stderr
    assert "DRY RUN — would launch" not in result.stdout
    assert run.launched_argv(wait=_ABSENT_WAIT) == []


def test_empty_instance_root_is_refused(run):
    result = run("--instance-root", "", "no-card-here", "fdr", "--dry-run")

    _assert_refused_before_any_run(
        run, result, "companion-self-answer: the directory after --instance-root is empty"
    )


def test_instance_root_after_the_project_is_refused(run):
    result = run("no-card-here", "--instance-root", str(run.root), "fdr", "--dry-run")

    _assert_refused_before_any_run(run, result, "unknown argument: --instance-root")
