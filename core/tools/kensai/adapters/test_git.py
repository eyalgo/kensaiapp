"""Tests of the `Git` port, of its command-line adapter, and of the adapter against a stub git.

The port is read off its class; the adapter is driven through the checked mock of `ProcessRunner`
and through the real `SubprocessRunner`. Each test of the second kind, the layer-2 tests of the `.`
folder among them, starts only a stub git program the test writes under its own `tmp_path`, with an
empty environment.
"""

from __future__ import annotations

import abc
import dataclasses
import inspect
import json
import sys
import typing
from pathlib import Path
from unittest.mock import call, create_autospec

import pytest

from kensai.adapters import git as git_adapter
from kensai.adapters.git import CommandLineGit
from kensai.adapters.process_runner import SubprocessRunner
from kensai.ports import git as git_port
from kensai.ports.git import Git, GitError, TreeEntry
from kensai.ports.process_runner import Completed, CompletedBytes, ProcessRunner

REPO = Path("/r")
PROGRAM = Path("/opt/x/git")
BUILT_ENV = {"HOME": "/h"}
WORK_REPO = Path("/work/repo")

PORT_OPERATIONS = {
    "head": ((REPO,), {}),
    "rev_parse": ((REPO, "main"), {}),
    "log": ((REPO, "main"), {"format": "%H"}),
    "commit": ((REPO, "message"), {}),
    "worktree_add": ((REPO, Path("/w/k")), {"branch": "k", "start": "main"}),
    "staged_entries": ((REPO,), {"under": ["core/tools"]}),
    "tree_entries": ((REPO, "main"), {"under": ["core/tools"]}),
    "blob_text": ((REPO, "abc"), {}),
    "top_level": ((REPO,), {}),
    "tree_listing": ((REPO, "main"), {}),
    "blob_bytes": ((REPO, "abc"), {}),
}

# The operations that read their output as bytes, through `run_bytes`.
BYTE_OPERATIONS = {"tree_listing", "blob_bytes"}

POSITIONAL = inspect.Parameter.POSITIONAL_OR_KEYWORD
KEYWORD_ONLY = inspect.Parameter.KEYWORD_ONLY

PORT_PARAMETERS = {
    "head": [("self", POSITIONAL), ("repo", POSITIONAL)],
    "rev_parse": [("self", POSITIONAL), ("repo", POSITIONAL), ("revision", POSITIONAL)],
    "log": [
        ("self", POSITIONAL),
        ("repo", POSITIONAL),
        ("revisions", POSITIONAL),
        ("format", KEYWORD_ONLY),
    ],
    "commit": [("self", POSITIONAL), ("repo", POSITIONAL), ("message", POSITIONAL)],
    "worktree_add": [
        ("self", POSITIONAL),
        ("repo", POSITIONAL),
        ("path", POSITIONAL),
        ("branch", KEYWORD_ONLY),
        ("start", KEYWORD_ONLY),
    ],
    "staged_entries": [("self", POSITIONAL), ("repo", POSITIONAL), ("under", KEYWORD_ONLY)],
    "tree_entries": [
        ("self", POSITIONAL),
        ("repo", POSITIONAL),
        ("revision", POSITIONAL),
        ("under", KEYWORD_ONLY),
    ],
    "blob_text": [("self", POSITIONAL), ("repo", POSITIONAL), ("object_id", POSITIONAL)],
    "top_level": [("self", POSITIONAL), ("repo", POSITIONAL)],
    "tree_listing": [("self", POSITIONAL), ("repo", POSITIONAL), ("revision", POSITIONAL)],
    "blob_bytes": [("self", POSITIONAL), ("repo", POSITIONAL), ("object_id", POSITIONAL)],
}


def public_methods(cls: type) -> set[str]:
    return {name for name, _ in inspect.getmembers(cls, inspect.isfunction) if name[0] != "_"}


def public_classes_of(module) -> set[str]:
    return {
        name
        for name, obj in inspect.getmembers(module, inspect.isclass)
        if name[0] != "_" and obj.__module__ == module.__name__
    }


def parameters_of(function) -> list[tuple[str, inspect._ParameterKind]]:
    return [(p.name, p.kind) for p in inspect.signature(function).parameters.values()]


# --- the port ---------------------------------------------------------------------------------


def test_git_is_a_plain_class():
    assert type(Git) is type
    assert typing.Protocol not in Git.__mro__
    assert abc.ABC not in Git.__mro__


def test_git_public_methods_are_exactly_the_eleven():
    assert public_methods(Git) == {
        "blob_bytes",
        "blob_text",
        "commit",
        "head",
        "log",
        "rev_parse",
        "staged_entries",
        "top_level",
        "tree_entries",
        "tree_listing",
        "worktree_add",
    }


@pytest.mark.parametrize("name", sorted(PORT_OPERATIONS))
def test_each_port_operation_raises_not_implemented(name):
    args, kwargs = PORT_OPERATIONS[name]
    with pytest.raises(NotImplementedError):
        getattr(Git(), name)(*args, **kwargs)


@pytest.mark.parametrize("name", sorted(PORT_PARAMETERS))
def test_port_signatures_name_parameters_and_kinds(name):
    assert parameters_of(getattr(Git, name)) == PORT_PARAMETERS[name]


def test_log_takes_format_only_by_keyword():
    with pytest.raises(TypeError):
        Git().log(REPO, "main", "%B")


def test_module_public_classes_are_git_git_error_and_tree_entry():
    assert public_classes_of(git_port) == {"Git", "GitError", "TreeEntry"}
    assert set(git_port.__all__) == {"Git", "GitError", "TreeEntry"}


def test_tree_entry_is_frozen_and_equal_by_mode_and_id():
    entry = TreeEntry("100644", "abc")

    assert entry == TreeEntry(mode="100644", object_id="abc")
    assert entry != TreeEntry("100755", "abc")
    assert entry != TreeEntry("100644", "def")
    with pytest.raises(dataclasses.FrozenInstanceError):
        entry.mode = "100755"


def test_git_error_derives_from_exception_and_holds_both_fields():
    error = GitError(128, "fatal: bad revision\n")

    assert isinstance(error, Exception)
    assert error.exit_code == 128
    assert error.stderr == "fatal: bad revision\n"


def test_git_error_message_names_exit_code_and_stderr():
    message = str(GitError(128, "fatal: bad revision\n"))

    assert "128" in message
    assert "fatal: bad revision" in message


# --- the adapter, through the checked mock of ProcessRunner -----------------------------------


def adapter_over(stdout: str = "", *, exit_code: int = 0, stderr: str = ""):
    """Build the adapter over the checked mock; `run` and `run_bytes` answer the completion."""
    runner = create_autospec(ProcessRunner, spec_set=True, instance=True)
    runner.run.return_value = Completed(exit_code, stdout, stderr)
    runner.run_bytes.return_value = CompletedBytes(exit_code, stdout.encode(), stderr)
    adapter = CommandLineGit(runner=runner, program=PROGRAM, env=dict(BUILT_ENV))
    return adapter, runner


def run_call(argv: list[str], *, cwd: Path = REPO, input: str = ""):
    """The one `run` call an operation makes, under the env the adapter was built with."""
    return call.run(argv, cwd=cwd, env=BUILT_ENV, input=input)


def run_bytes_call(argv: list[str], *, cwd: Path = REPO):
    """The one `run_bytes` call a byte-reading operation makes."""
    return call.run_bytes(argv, cwd=cwd, env=BUILT_ENV, input="")


def test_adapter_is_the_modules_only_public_class_and_a_git():
    adapter, _ = adapter_over()

    assert public_classes_of(git_adapter) == {"CommandLineGit"}
    assert isinstance(adapter, Git)


@pytest.mark.parametrize("name", sorted(PORT_PARAMETERS))
def test_adapter_methods_have_the_ports_signatures(name):
    assert parameters_of(getattr(CommandLineGit, name)) == parameters_of(getattr(Git, name))


def test_adapter_refuses_a_missing_or_positional_argument():
    runner = create_autospec(ProcessRunner, spec_set=True, instance=True)

    with pytest.raises(TypeError):
        CommandLineGit(runner=runner, program=PROGRAM)
    with pytest.raises(TypeError):
        CommandLineGit(runner, PROGRAM, BUILT_ENV)


def test_head_runs_rev_parse_verify_head_and_strips_one_newline():
    adapter, runner = adapter_over("0123abcd\n")

    assert adapter.head(WORK_REPO) == "0123abcd"
    assert runner.mock_calls == [
        run_call(["/opt/x/git", "rev-parse", "--verify", "HEAD"], cwd=WORK_REPO)
    ]


def test_rev_parse_passes_the_revision_as_one_element():
    adapter, runner = adapter_over("fedc\n")

    assert adapter.rev_parse(REPO, "main") == "fedc"
    assert adapter.rev_parse(REPO, "a b") == "fedc"
    assert runner.mock_calls == [
        run_call(["/opt/x/git", "rev-parse", "--verify", "main"]),
        run_call(["/opt/x/git", "rev-parse", "--verify", "a b"]),
    ]


@pytest.mark.parametrize(
    ("stdout", "expected"),
    [("abc\n\n", "abc\n"), ("abc", "abc")],
)
def test_head_and_rev_parse_remove_only_one_trailing_newline(stdout, expected):
    adapter, _ = adapter_over(stdout)

    assert adapter.head(REPO) == expected
    assert adapter.rev_parse(REPO, "main") == expected


def test_log_runs_with_nul_separator_and_returns_entries_whole():
    adapter, runner = adapter_over("subject\n\nbody\0second\0")

    assert adapter.log(REPO, "main", format="%B") == ["subject\n\nbody", "second"]
    # Each commit is rendered from `format` alone: a `log.showSignature` setting would otherwise
    # print a signed commit's verification text into the same output.
    assert runner.mock_calls == [
        run_call(
            [
                "/opt/x/git",
                "log",
                "-z",
                "--no-show-signature",
                "--format=tformat:%B",
                "main",
                "--",
            ]
        )
    ]


def test_adapter_log_takes_format_only_by_keyword_and_runs_nothing():
    adapter, runner = adapter_over()

    with pytest.raises(TypeError):
        adapter.log(REPO, "main", "%B")

    assert runner.mock_calls == []


def test_log_with_empty_output_returns_an_empty_list():
    adapter, _ = adapter_over("")

    assert adapter.log(REPO, "main", format="%H") == []


def test_log_without_a_trailing_nul_keeps_every_entry():
    adapter, _ = adapter_over("a\0b")

    assert adapter.log(REPO, "main", format="%H") == ["a", "b"]


def test_commit_sends_the_message_on_input_exactly():
    adapter, runner = adapter_over()

    assert adapter.commit(REPO, "subject\n\nbody\n") is None
    assert runner.mock_calls == [
        run_call(
            ["/opt/x/git", "commit", "--file=-", "--cleanup=verbatim"],
            input="subject\n\nbody\n",
        )
    ]


def test_commit_message_reaches_input_unchanged():
    message = "subject\r\n\r\nfirst\n\nsecond, no final newline"
    adapter, runner = adapter_over()

    adapter.commit(REPO, message)

    assert runner.run.call_args.kwargs["input"] == message


def test_worktree_add_runs_worktree_add_with_each_value_one_element():
    adapter, runner = adapter_over()

    assert adapter.worktree_add(REPO, Path("/w/k"), branch="k", start="main") is None
    assert runner.mock_calls == [
        run_call(["/opt/x/git", "worktree", "add", "-b", "k", "/w/k", "main"])
    ]


# --- the three read operations ----------------------------------------------------------------


def test_staged_entries_runs_ls_files_stage_with_each_folder_one_element():
    adapter, runner = adapter_over("100644 aaa 0\tcore/tools/a.py\0")

    entries = adapter.staged_entries(WORK_REPO, under=("core/tools", "core/launch ers"))

    assert entries == {"core/tools/a.py": TreeEntry("100644", "aaa")}
    assert runner.mock_calls == [
        run_call(
            ["/opt/x/git", "ls-files", "--stage", "-z", "--", "core/tools", "core/launch ers"],
            cwd=WORK_REPO,
        )
    ]


def test_staged_entries_keeps_stage_zero_and_paths_whole():
    records = [
        "100644 aaa 0\tcore/tools/a b.py",
        "100755 bbb 0\tcore/tools/tab\there.sh",
        "100644 ccc 1\tcore/tools/conflicted.py",
        "100644 ddd 2\tcore/tools/conflicted.py",
        "100644 eee 3\tcore/tools/conflicted.py",
    ]
    adapter, _ = adapter_over("".join(f"{record}\0" for record in records))

    assert adapter.staged_entries(REPO, under=["core/tools"]) == {
        "core/tools/a b.py": TreeEntry("100644", "aaa"),
        "core/tools/tab\there.sh": TreeEntry("100755", "bbb"),
    }


def test_tree_entries_runs_ls_tree_and_keeps_blobs_alone():
    records = [
        "100644 blob aaa\tcore/tools/a b.py",
        "160000 commit bbb\tcore/tools/submodule",
        "100755 blob ccc\tcore/launchers/tab\there.sh",
    ]
    adapter, runner = adapter_over("".join(f"{record}\0" for record in records))

    entries = adapter.tree_entries(WORK_REPO, "fedc", under=["core/tools", "core/launchers"])

    assert entries == {
        "core/tools/a b.py": TreeEntry("100644", "aaa"),
        "core/launchers/tab\there.sh": TreeEntry("100755", "ccc"),
    }
    assert runner.mock_calls == [
        run_call(
            [
                "/opt/x/git",
                "ls-tree",
                "-r",
                "-z",
                "fedc",
                "--",
                "core/tools",
                "core/launchers",
            ],
            cwd=WORK_REPO,
        )
    ]


@pytest.mark.parametrize("content", ["line\n", "a\r\nb\r\n", "no final newline", "two\n\n", ""])
def test_blob_text_runs_cat_file_and_returns_stdout_unchanged(content):
    adapter, runner = adapter_over(content)

    assert adapter.blob_text(WORK_REPO, "abc") == content
    assert runner.mock_calls == [
        run_call(["/opt/x/git", "cat-file", "blob", "abc"], cwd=WORK_REPO)
    ]


# --- the work tree, the whole tree and a blob's bytes -------------------------------------------


@pytest.mark.parametrize(
    ("stdout", "expected"),
    [("/work/repo\n", Path("/work/repo")), ("/work/re po\n\n", Path("/work/re po\n"))],
)
def test_top_level_runs_rev_parse_show_toplevel_and_strips_one_newline(stdout, expected):
    adapter, runner = adapter_over(stdout)

    top = adapter.top_level(WORK_REPO)

    assert isinstance(top, Path)
    assert top == expected
    assert runner.mock_calls == [
        run_call(["/opt/x/git", "rev-parse", "--show-toplevel"], cwd=WORK_REPO)
    ]


def test_tree_listing_runs_ls_tree_full_tree_with_no_pathspec():
    adapter, runner = adapter_over()

    assert adapter.tree_listing(WORK_REPO, "fedc") == {}
    assert runner.mock_calls == [
        run_bytes_call(
            ["/opt/x/git", "ls-tree", "-r", "-z", "--full-tree", "fedc"], cwd=WORK_REPO
        )
    ]


def test_tree_listing_keeps_blobs_and_submodules_with_paths_whole():
    records = [
        "100644 blob aaa\ta/b c.md",
        "100755 blob bbb\ta/tab\there.sh",
        "120000 blob ccc\ta/link",
        "160000 commit ddd\tvendor/sub",
        "040000 tree eee\ta",
    ]
    adapter, _ = adapter_over("".join(f"{record}\0" for record in records))

    assert adapter.tree_listing(REPO, "main") == {
        "a/b c.md": TreeEntry("100644", "aaa"),
        "a/tab\there.sh": TreeEntry("100755", "bbb"),
        "a/link": TreeEntry("120000", "ccc"),
        "vendor/sub": TreeEntry("160000", "ddd"),
    }


def test_tree_listing_keeps_two_paths_that_differ_only_in_non_utf8_bytes():
    paths = [b"a/\xff.md", b"a/\xfe.md"]
    adapter, runner = adapter_over()
    listing = b"".join(b"100644 blob aaa\t" + path + b"\0" for path in paths)
    runner.run_bytes.return_value = CompletedBytes(0, listing, "")

    entries = adapter.tree_listing(REPO, "main")

    assert sorted(key.encode("utf-8", "surrogateescape") for key in entries) == sorted(paths)


@pytest.mark.parametrize("content", [b"line\n", b"a\r\nb", b"\xff\xfe\x00", b""])
def test_blob_bytes_runs_cat_file_and_returns_run_bytes_stdout_unchanged(content):
    adapter, runner = adapter_over()
    runner.run_bytes.return_value = CompletedBytes(0, content, "")

    assert adapter.blob_bytes(WORK_REPO, "abc") == content
    assert runner.mock_calls == [
        run_bytes_call(["/opt/x/git", "cat-file", "blob", "abc"], cwd=WORK_REPO)
    ]


LISTING_OPERATIONS = {
    "staged_entries": lambda adapter, under: adapter.staged_entries(REPO, under=under),
    "tree_entries": lambda adapter, under: adapter.tree_entries(REPO, "main", under=under),
}


@pytest.mark.parametrize("name", sorted(LISTING_OPERATIONS))
def test_an_empty_listing_is_an_empty_mapping(name):
    adapter, _ = adapter_over("")

    assert LISTING_OPERATIONS[name](adapter, ["core/tools"]) == {}


@pytest.mark.parametrize("name", sorted(LISTING_OPERATIONS))
def test_an_empty_under_runs_nothing(name):
    # Handed to git as no path at all, an empty `under` would list the whole repository.
    adapter, runner = adapter_over("100644 aaa 0\ta.py\0")

    assert LISTING_OPERATIONS[name](adapter, []) == {}
    assert runner.mock_calls == []


@pytest.mark.parametrize(
    "operation",
    [
        lambda adapter: adapter.rev_parse(REPO, "--all"),
        lambda adapter: adapter.log(REPO, "-x", format="%H"),
        lambda adapter: adapter.worktree_add(REPO, Path("/w/k"), branch="-D", start="main"),
        lambda adapter: adapter.worktree_add(REPO, Path("/w/k"), branch="k", start="-x"),
        lambda adapter: adapter.staged_entries(REPO, under=["core/tools", "--others"]),
        lambda adapter: adapter.tree_entries(REPO, "--full-tree", under=["core/tools"]),
        lambda adapter: adapter.tree_entries(REPO, "main", under=["-x"]),
        lambda adapter: adapter.blob_text(REPO, "--batch"),
        lambda adapter: adapter.tree_listing(REPO, "--full-name"),
        lambda adapter: adapter.blob_bytes(REPO, "--batch"),
    ],
    ids=[
        "revision",
        "revisions",
        "branch",
        "start",
        "staged-under",
        "tree-revision",
        "tree-under",
        "object-id",
        "listing-revision",
        "bytes-object-id",
    ],
)
def test_a_leading_dash_revision_or_object_id_is_refused_before_any_run(operation):
    adapter, runner = adapter_over()

    with pytest.raises(ValueError):
        operation(adapter)

    assert runner.mock_calls == []


@pytest.mark.parametrize("name", sorted(PORT_OPERATIONS))
def test_a_non_zero_exit_raises_git_error_for_every_operation(name):
    adapter, _ = adapter_over(exit_code=128, stderr="fatal: bad revision\n")
    args, kwargs = PORT_OPERATIONS[name]

    with pytest.raises(GitError) as raised:
        getattr(adapter, name)(*args, **kwargs)

    assert raised.value.exit_code == 128
    assert raised.value.stderr == "fatal: bad revision\n"


# What git writes for each operation, in that operation's own format, and what it reads back as.
EXIT_ZERO_OUTPUTS = {
    "head": "abc\n",
    "rev_parse": "abc\n",
    "log": "abc\0",
    "commit": "abc\n",
    "worktree_add": "abc\n",
    "staged_entries": "100644 abc 0\tcore/tools/a.py\0",
    "tree_entries": "100644 blob abc\tcore/tools/a.py\0",
    "blob_text": "abc\n",
    "top_level": "/r\n",
    "tree_listing": "100644 blob abc\ta.py\0",
    "blob_bytes": "abc\n",
}

EXIT_ZERO_RESULTS = {
    "head": "abc",
    "rev_parse": "abc",
    "log": ["abc"],
    "commit": None,
    "worktree_add": None,
    "staged_entries": {"core/tools/a.py": TreeEntry("100644", "abc")},
    "tree_entries": {"core/tools/a.py": TreeEntry("100644", "abc")},
    "blob_text": "abc\n",
    "top_level": Path("/r"),
    "tree_listing": {"a.py": TreeEntry("100644", "abc")},
    "blob_bytes": b"abc\n",
}


@pytest.mark.parametrize("name", sorted(PORT_OPERATIONS))
def test_exit_zero_with_standard_error_raises_no_git_error(name):
    # git writes progress to stderr on success, as `worktree add` does with "Preparing worktree".
    adapter, _ = adapter_over(EXIT_ZERO_OUTPUTS[name], stderr="warning: x\n")
    args, kwargs = PORT_OPERATIONS[name]

    assert getattr(adapter, name)(*args, **kwargs) == EXIT_ZERO_RESULTS[name]


@pytest.mark.parametrize("name", sorted(PORT_OPERATIONS))
def test_an_exception_from_run_reaches_the_caller_unchanged(name):
    adapter, runner = adapter_over()
    failure = FileNotFoundError("no such program")
    runner.run.side_effect = failure
    runner.run_bytes.side_effect = failure
    args, kwargs = PORT_OPERATIONS[name]

    with pytest.raises(FileNotFoundError) as raised:
        getattr(adapter, name)(*args, **kwargs)

    assert raised.value is failure


def test_env_is_copied_when_the_adapter_is_built():
    runner = create_autospec(ProcessRunner, spec_set=True, instance=True)
    runner.run.return_value = Completed(0, "abc\n", "")
    env = {"HOME": "/h"}
    adapter = CommandLineGit(runner=runner, program=PROGRAM, env=env)

    env["HOME"] = "/changed-after-build"
    adapter.head(REPO)

    assert runner.run.call_args.kwargs["env"] == {"HOME": "/h"}


def test_a_runner_changing_the_env_it_was_given_does_not_change_the_next_call():
    adapter, runner = adapter_over("abc\n")

    adapter.head(REPO)
    runner.run.call_args_list[0].kwargs["env"]["HOME"] = "/changed-by-the-runner"
    adapter.head(REPO)

    assert runner.run.call_args_list[1].kwargs["env"] == BUILT_ENV


# --- the adapter against a stub git program the test writes ------------------------------------


def adapter_over_stub_git(directory: Path, script: str) -> CommandLineGit:
    """The adapter over the real runner, its program a stub git running `script` in `directory`."""
    stub = directory / "git"
    stub.write_text(f"#!{sys.executable}\n{script}")
    stub.chmod(0o755)
    return CommandLineGit(runner=SubprocessRunner(), program=stub, env={})


def test_head_runs_only_a_stub_git_program_written_under_tmp_path(tmp_path):
    adapter = adapter_over_stub_git(tmp_path, "print('fedcba98')\n")

    assert adapter.head(tmp_path) == "fedcba98"


def test_blob_bytes_returns_non_utf8_content_through_the_real_runner(tmp_path):
    adapter = adapter_over_stub_git(
        tmp_path, "import sys\nsys.stdout.buffer.write(bytes([0xff, 0xfe, 0x00]))\n"
    )

    assert adapter.blob_bytes(tmp_path, "abc") == b"\xff\xfe\x00"


# --- layer 2: a folder of `.` handed to a stub git -----------------------------------------------

# One path at the top level, one in a folder outside every module root, one under `core/tools/`.
ENTRIES_ACROSS_THE_REPOSITORY = {
    "core/tools/tool.py": TreeEntry("100644", "aaa"),
    "docs/note.md": TreeEntry("100644", "bbb"),
    "top.txt": TreeEntry("100644", "ccc"),
}

# The stub records its arguments, and prints its listing only when `.` is one of them.
LISTING_STUB = """\
import json
import sys
from pathlib import Path

partial = Path({record!r} + ".partial")
partial.write_text(json.dumps(sys.argv[1:]))
partial.rename({record!r})
if "." in sys.argv[1:]:
    sys.stdout.write({listing!r})
"""


def adapter_over_listing_stub(directory: Path, listing: str) -> tuple[CommandLineGit, Path]:
    """The adapter over a stub git holding `listing`, and the file it records its arguments in."""
    record = directory / "arguments.json"
    script = LISTING_STUB.format(record=str(record), listing=listing)
    return adapter_over_stub_git(directory, script), record


def test_staged_entries_under_dot_lists_every_path(tmp_path):
    # As `git ls-files --stage -z` writes it: mode, object id and stage, then the path.
    listing = (
        "100644 aaa 0\tcore/tools/tool.py\0"
        "100644 bbb 0\tdocs/note.md\0"
        "100644 ccc 0\ttop.txt\0"
    )
    adapter, record = adapter_over_listing_stub(tmp_path, listing)

    entries = adapter.staged_entries(tmp_path, under=(".",))

    assert entries == ENTRIES_ACROSS_THE_REPOSITORY
    assert json.loads(record.read_text()) == ["ls-files", "--stage", "-z", "--", "."]


def test_tree_entries_under_dot_lists_every_blob(tmp_path):
    # As `git ls-tree -r -z` writes it: mode, kind and object id, then the path.
    listing = (
        "100644 blob aaa\tcore/tools/tool.py\0"
        "100644 blob bbb\tdocs/note.md\0"
        "100644 blob ccc\ttop.txt\0"
    )
    adapter, record = adapter_over_listing_stub(tmp_path, listing)

    entries = adapter.tree_entries(tmp_path, "HEAD", under=(".",))

    assert entries == ENTRIES_ACROSS_THE_REPOSITORY
    assert json.loads(record.read_text()) == ["ls-tree", "-r", "-z", "HEAD", "--", "."]
