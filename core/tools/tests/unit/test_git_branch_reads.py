"""Layer-1 tests of the five operations the branch marker guard asks of the git port.

The port is read off its class; the adapter is driven through the checked mock of `ProcessRunner`.
The cases that run the real git are in `../integration/test_adapters_git_branch_reads.py`.
"""

from __future__ import annotations

import hashlib
from unittest.mock import create_autospec

import pytest

from kensai.adapters.git import CommandLineGit
from kensai.ports.git import Git, GitError
from kensai.ports.process_runner import Completed, CompletedBytes, ProcessRunner

from test_git import (
    BUILT_ENV,
    PORT_PARAMETERS,
    PROGRAM,
    REPO,
    adapter_over,
    parameters_of,
    run_bytes_call,
    run_call,
)

FIVE_OPERATIONS = {
    "current_branch": ((REPO,), {}),
    "changed_files": ((REPO, "abc123"), {}),
    "config_values": ((REPO, "branch.x.key"), {}),
    "add_config_value": ((REPO, "branch.x.key", "v"), {}),
    "blob_id": ((REPO, b"x"), {}),
}


def bytes_adapter(stdout: bytes, *, exit_code: int = 0, stderr: str = ""):
    """The adapter over the checked mock; `run_bytes` answers the bytes, `run` the length."""
    runner = create_autospec(ProcessRunner, spec_set=True, instance=True)
    runner.run_bytes.return_value = CompletedBytes(exit_code, stdout, stderr)
    runner.run.return_value = Completed(exit_code, "", stderr)
    return CommandLineGit(runner=runner, program=PROGRAM, env=dict(BUILT_ENV)), runner


# --- the port ---------------------------------------------------------------------------------


@pytest.mark.parametrize("name", sorted(FIVE_OPERATIONS))
def test_each_new_operation_is_in_the_tables_and_raises_not_implemented_on_the_port(name):
    args, kwargs = FIVE_OPERATIONS[name]

    assert parameters_of(getattr(Git, name)) == PORT_PARAMETERS[name]
    with pytest.raises(NotImplementedError):
        getattr(Git(), name)(*args, **kwargs)


# --- the two moved cases --------------------------------------------------------------------


def test_changed_paths_is_in_the_table_of_signatures():
    assert parameters_of(Git.changed_paths) == PORT_PARAMETERS["changed_paths"]


def test_changed_paths_refuses_a_revision_that_starts_with_a_dash():
    adapter, runner = adapter_over()

    with pytest.raises(ValueError):
        adapter.changed_paths(REPO, "-x")

    assert runner.mock_calls == []


# --- merge_base, which the branch reads ask ---


def test_merge_base_runs_merge_base_with_each_revision_one_element():
    adapter, runner = adapter_over("fedc\n")

    assert adapter.merge_base(REPO, "main", "HEAD", "a b") == "fedc"
    assert runner.mock_calls == [
        run_call(["/opt/x/git", "merge-base", "main", "HEAD", "a b"]),
    ]


def test_merge_base_reads_exit_one_as_no_merge_base_and_no_error():
    """`git merge-base` exits 1, writing nothing, when the revisions share no ancestor."""
    adapter, _ = adapter_over(exit_code=1)

    assert adapter.merge_base(REPO, "main", "apart") is None


# --- current_branch ---------------------------------------------------------------------------


def test_current_branch_asks_for_the_short_name_of_head_and_returns_it():
    adapter, runner = adapter_over("feature/x\n")

    assert adapter.current_branch(REPO) == "feature/x"

    assert runner.mock_calls == [
        run_call([str(PROGRAM), "symbolic-ref", "--quiet", "--short", "HEAD"])
    ]


def test_current_branch_reads_exit_one_as_a_detached_head_and_returns_none():
    adapter, _ = adapter_over(exit_code=1)

    assert adapter.current_branch(REPO) is None


def test_current_branch_raises_git_error_outside_a_repository():
    adapter, _ = adapter_over(exit_code=128, stderr="fatal: not a git repository\n")

    with pytest.raises(GitError) as raised:
        adapter.current_branch(REPO)

    assert raised.value.exit_code == 128


# --- changed_files ----------------------------------------------------------------------------


def test_changed_files_asks_the_working_tree_against_the_revision_with_renames_paired():
    adapter, runner = bytes_adapter(b"M\0a.py\0R090\0old.py\0new.py\0")

    records = adapter.changed_files(REPO, "abc123")

    assert records == [("M", "a.py", None), ("R090", "old.py", "new.py")]
    assert runner.mock_calls == [
        run_bytes_call(
            [str(PROGRAM), "diff", "abc123", "--name-status", "--find-renames", "-z"]
        )
    ]


def test_changed_files_returns_none_when_the_listing_ends_inside_a_record():
    adapter, _ = bytes_adapter(b"R100\0old.py")

    assert adapter.changed_files(REPO, "abc123") is None


def test_changed_files_raises_git_error_for_a_comparison_git_fails():
    adapter, _ = bytes_adapter(b"", exit_code=128, stderr="fatal: bad revision\n")

    with pytest.raises(GitError) as raised:
        adapter.changed_files(REPO, "abc123")

    assert raised.value.stderr == "fatal: bad revision\n"


def test_changed_files_refuses_a_revision_starting_with_a_dash_before_running_git():
    adapter, runner = bytes_adapter(b"")

    with pytest.raises(ValueError):
        adapter.changed_files(REPO, "-x")

    assert runner.mock_calls == []


def test_changed_files_reads_a_carriage_return_in_a_path_as_a_newline():
    adapter, _ = bytes_adapter(b"M\0one\r\ntwo\0A\0three\rfour\0")

    assert adapter.changed_files(REPO, "abc123") == [
        ("M", "one\ntwo", None),
        ("A", "three\nfour", None),
    ]


def test_changed_files_decodes_strictly():
    adapter, _ = bytes_adapter(b"M\0caf\xe9.py\0")

    with pytest.raises(UnicodeDecodeError):
        adapter.changed_files(REPO, "abc123")


# --- config_values ----------------------------------------------------------------------------


def test_config_values_returns_every_value_under_a_key_in_order():
    adapter, runner = bytes_adapter(b"aaa /a path/with space\nbbb /b\n")

    assert adapter.config_values(REPO, "branch.x.key") == ["aaa /a path/with space", "bbb /b"]

    assert runner.mock_calls == [
        run_bytes_call([str(PROGRAM), "config", "--get-all", "branch.x.key"])
    ]


def test_config_values_reads_exit_one_as_unset_and_returns_an_empty_list():
    adapter, _ = bytes_adapter(b"", exit_code=1)

    assert adapter.config_values(REPO, "branch.x.key") == []


def test_config_values_raises_git_error_for_any_other_failure():
    adapter, _ = bytes_adapter(b"", exit_code=128, stderr="fatal: bad config\n")

    with pytest.raises(GitError) as raised:
        adapter.config_values(REPO, "branch.x.key")

    assert raised.value.exit_code == 128


def test_config_values_refuses_a_key_starting_with_a_dash_before_running_git():
    adapter, runner = bytes_adapter(b"")

    with pytest.raises(ValueError):
        adapter.config_values(REPO, "--unset")

    assert runner.mock_calls == []


# --- add_config_value -------------------------------------------------------------------------


def test_add_config_value_adds_one_value_under_the_key():
    adapter, runner = adapter_over()

    assert adapter.add_config_value(REPO, "branch.x.key", "aaa /a path") is None

    assert runner.mock_calls == [
        run_call([str(PROGRAM), "config", "--add", "branch.x.key", "aaa /a path"])
    ]


def test_add_config_value_raises_git_error_carrying_gits_reason():
    adapter, _ = adapter_over(
        exit_code=255, stderr="error: could not lock config file .git/config: File exists\n"
    )

    with pytest.raises(GitError) as raised:
        adapter.add_config_value(REPO, "branch.x.key", "v")

    assert "could not lock config file" in str(raised.value)


# --- blob_id ----------------------------------------------------------------------------------

EMPTY_BLOB_SHA1 = "e69de29bb2d1d6434b8b29ae775ad8c2e48c5391"


def test_blob_id_hashes_git_blob_header_and_the_bytes_in_the_repositorys_object_format():
    sha1_adapter, runner = adapter_over("sha1\n")
    sha256_adapter, _ = adapter_over("sha256\n")

    assert sha1_adapter.blob_id(REPO, b"") == EMPTY_BLOB_SHA1
    assert sha256_adapter.blob_id(REPO, b"abc") == hashlib.sha256(b"blob 3\0abc").hexdigest()
    assert runner.mock_calls == [
        run_call([str(PROGRAM), "rev-parse", "--show-object-format"])
    ]


def test_blob_id_takes_the_bytes_exactly_as_they_are():
    adapter, _ = adapter_over("sha1\n")
    content = b"one\r\ntwo\xff"

    assert adapter.blob_id(REPO, content) == hashlib.sha1(b"blob 9\0" + content).hexdigest()


def test_blob_id_raises_git_error_outside_a_repository():
    adapter, _ = adapter_over(exit_code=128, stderr="fatal: not a git repository\n")

    with pytest.raises(GitError):
        adapter.blob_id(REPO, b"x")
