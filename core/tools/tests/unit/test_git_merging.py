"""Layer-1 tests of the five operations the commit builder asks of the git port.

The port is read off its class. The adapter's half is added beside it, and the cases that run the
real git are in `../integration/test_adapters_git_merging.py`.
"""

from __future__ import annotations

import abc
import typing
from pathlib import Path
from unittest.mock import call

import pytest

from kensai.ports import git as git_port
from kensai.ports.git import Git, GitError
from kensai.ports.git_merging import MergingGit
from kensai.ports.process_runner import Completed

from test_git import BUILT_ENV, PROGRAM, adapter_over, parameters_of

REPO = Path("/r")

FIVE_OPERATIONS = {
    "merge": ((REPO, "feature"), {"message": "m", "verbatim": False}),
    "commit_staged": ((REPO, "m"), {"verbatim": True}),
    "is_ancestor": ((REPO, "main", "feature"), {}),
    "short_id": ((REPO, "main"), {}),
    "one_line_log": ((REPO, "main"), {}),
}

FIVE_PARAMETERS = {
    "merge": [
        ("self", "POSITIONAL_OR_KEYWORD"),
        ("repo", "POSITIONAL_OR_KEYWORD"),
        ("revision", "POSITIONAL_OR_KEYWORD"),
        ("message", "KEYWORD_ONLY"),
        ("verbatim", "KEYWORD_ONLY"),
    ],
    "commit_staged": [
        ("self", "POSITIONAL_OR_KEYWORD"),
        ("repo", "POSITIONAL_OR_KEYWORD"),
        ("message", "POSITIONAL_OR_KEYWORD"),
        ("verbatim", "KEYWORD_ONLY"),
    ],
    "is_ancestor": [
        ("self", "POSITIONAL_OR_KEYWORD"),
        ("repo", "POSITIONAL_OR_KEYWORD"),
        ("ancestor", "POSITIONAL_OR_KEYWORD"),
        ("descendant", "POSITIONAL_OR_KEYWORD"),
    ],
    "short_id": [
        ("self", "POSITIONAL_OR_KEYWORD"),
        ("repo", "POSITIONAL_OR_KEYWORD"),
        ("revision", "POSITIONAL_OR_KEYWORD"),
    ],
    "one_line_log": [
        ("self", "POSITIONAL_OR_KEYWORD"),
        ("repo", "POSITIONAL_OR_KEYWORD"),
        ("revision", "POSITIONAL_OR_KEYWORD"),
    ],
}


def test_git_is_still_a_plain_class_that_subclasses_merging_git():
    assert type(Git) is type
    assert MergingGit in Git.__mro__
    assert typing.Protocol not in Git.__mro__
    assert abc.ABC not in Git.__mro__


def test_merging_git_all_is_unchanged():
    assert "MergingGit" not in git_port.__all__
    assert set(git_port.__all__) == {"FileChange", "Git", "GitError", "IndexEntry", "TreeEntry"}


@pytest.mark.parametrize("name", sorted(FIVE_OPERATIONS))
def test_each_merging_operation_raises_not_implemented(name):
    args, kwargs = FIVE_OPERATIONS[name]
    with pytest.raises(NotImplementedError):
        getattr(Git(), name)(*args, **kwargs)


@pytest.mark.parametrize("name", sorted(FIVE_PARAMETERS))
def test_merging_signatures_name_parameters_and_kinds(name):
    read = [(parameter, kind.name) for parameter, kind in parameters_of(getattr(Git, name))]
    assert read == FIVE_PARAMETERS[name]


# --- the adapter's half: each call is one `git -C <repo> …` runner call from the own folder ------


def own_folder_call(arguments: list[str], *, method: str = "run"):
    """The one runner call a merging operation makes: `-C <repo>` and a `cwd` of `Path()`."""
    argv = [str(PROGRAM), "-C", str(REPO), *arguments]
    return getattr(call, method)(argv, cwd=Path(), env=BUILT_ENV, input="")


def test_merge_with_a_message_runs_no_ff_revision_then_the_message():
    adapter, runner = adapter_over()

    adapter.merge(REPO, "feature", message="the message", verbatim=False)

    assert runner.mock_calls == [
        own_folder_call(["merge", "--no-ff", "feature", "-m", "the message"])
    ]


def test_merge_without_a_message_stops_before_the_commit():
    adapter, runner = adapter_over()

    adapter.merge(REPO, "feature", message=None, verbatim=False)

    assert runner.mock_calls == [own_folder_call(["merge", "--no-ff", "--no-commit", "feature"])]


def test_merge_verbatim_adds_the_cleanup_flag_after_the_message_only():
    adapter, runner = adapter_over()

    adapter.merge(REPO, "-odd", message="m", verbatim=True)
    adapter.merge(REPO, "-odd", message=None, verbatim=True)

    assert runner.mock_calls == [
        own_folder_call(["merge", "--no-ff", "-odd", "-m", "m", "--cleanup=verbatim"]),
        own_folder_call(["merge", "--no-ff", "--no-commit", "-odd"]),
    ]


@pytest.mark.parametrize("exit_code", [1, 128])
def test_merge_and_commit_staged_return_gits_refusal_and_never_raise(exit_code):
    adapter, _ = adapter_over("out", exit_code=exit_code, stderr="refused")

    merged = adapter.merge(REPO, "feature", message="m", verbatim=False)
    committed = adapter.commit_staged(REPO, "m", verbatim=False)

    assert (merged, committed) == (Completed(exit_code, "out", "refused"),) * 2


def test_commit_staged_runs_git_commit_with_the_message_and_the_verbatim_flag():
    adapter, runner = adapter_over()

    adapter.commit_staged(REPO, "the message", verbatim=False)
    adapter.commit_staged(REPO, "the message", verbatim=True)

    assert runner.mock_calls == [
        own_folder_call(["commit", "-m", "the message"]),
        own_folder_call(["commit", "-m", "the message", "--cleanup=verbatim"]),
    ]


@pytest.mark.parametrize(("exit_code", "answer"), [(0, True), (1, False)])
def test_is_ancestor_reads_exit_zero_as_true_and_one_as_false(exit_code, answer):
    adapter, runner = adapter_over(exit_code=exit_code)

    assert adapter.is_ancestor(REPO, "main", "feature") is answer
    assert runner.mock_calls == [
        own_folder_call(["merge-base", "--is-ancestor", "main", "feature"])
    ]


@pytest.mark.parametrize("exit_code", [2, 128])
def test_is_ancestor_raises_git_error_with_gits_stderr_on_any_other_exit(exit_code):
    adapter, _ = adapter_over(exit_code=exit_code, stderr="fatal: no such ref")

    with pytest.raises(GitError) as raised:
        adapter.is_ancestor(REPO, "main", "feature")

    assert (raised.value.exit_code, raised.value.stderr) == (exit_code, "fatal: no such ref")


def test_short_id_returns_the_stripped_id_and_one_line_log_the_log_line():
    short, short_runner = adapter_over("abc1234\n")
    line, line_runner = adapter_over("abc1234 the subject\n")

    assert short.short_id(REPO, "feature") == "abc1234"
    assert line.one_line_log(REPO, "feature") == "abc1234 the subject"
    assert short_runner.mock_calls == [own_folder_call(["rev-parse", "--short", "feature"])]
    assert line_runner.mock_calls == [own_folder_call(["log", "-1", "--format=%h %s", "feature"])]


@pytest.mark.parametrize("name", ["short_id", "one_line_log"])
def test_short_id_and_one_line_log_raise_git_error_on_a_failed_run(name):
    adapter, _ = adapter_over(exit_code=128, stderr="fatal: bad revision")

    with pytest.raises(GitError) as raised:
        getattr(adapter, name)(REPO, "feature")

    assert (raised.value.exit_code, raised.value.stderr) == (128, "fatal: bad revision")


@pytest.mark.parametrize("name", sorted(FIVE_OPERATIONS))
def test_the_five_calls_run_from_the_process_own_folder(name):
    adapter, runner = adapter_over("0 x\n")
    args, kwargs = FIVE_OPERATIONS[name]

    getattr(adapter, name)(*args, **kwargs)

    (made,) = runner.run.call_args_list
    assert made.kwargs["cwd"] == Path()
    assert made.args[0][:3] == [str(PROGRAM), "-C", str(REPO)]
