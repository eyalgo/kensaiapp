"""Layer 1 — the size guard's entry point: what it writes, and the status it returns.

`run` is handed a checked mock of `Git` and an in-memory standard error. Every line it writes is
written out here in full, so a reworded one fails.
"""

from __future__ import annotations

import io
from collections.abc import Mapping
from pathlib import Path
from unittest.mock import call, create_autospec

import pytest

from kensai.entrypoints.check_size_guard import branch_refusals, main, merged_heads, run
from kensai.ports.git import Git, GitError, TreeEntry

ARGV = ["--staged", "--repo", "/r"]
REPO = Path("/r")
STANDARDS = (
    Path(__file__).resolve().parents[3]
    / "doctrine" / "engineering" / "languages" / "developer_standards.md"
)

CLOSING = (
    "Each line above is a file this commit changes that the size guard refuses. A commit is "
    "judged only on the files whose content it changes from the last commit and that also differ "
    "from the base. A file that only an earlier commit on the branch changed is not judged until "
    "a commit changes it again, or until the branch is merged into main. A production file this "
    "commit changes ends the commit within its budget of 400 counted lines, or with fewer counted"
    " lines than it has at the base. A test file this commit changes ends the commit within its "
    "budget of 800 counted lines, or with fewer counted lines than it has at the base. A file "
    "over its budget need not come within it. Moving one piece out of it, or splitting it, is how"
    " it shrinks. A test file shrinks in more than one way: a piece moves out of the production "
    "file it tests, the piece's tests moving with it into that piece's own test file, or the test"
    f" file is split by topic into test files of its own, among other ways. {STANDARDS}, § One "
    "job, within a budget and § Topology and layout, says where a moved piece and its tests go. "
    "The guard refuses whatever a product's size_budget setting in code-quality.json reads. What "
    "a counted line is and which files are test files are in each language's conventions.md "
    "beside it, § File and function budget. Where the repository has a code-quality.json at its "
    "top level, its test patterns and exclusions decide which files are production files and "
    "which are test files instead, and an excluded file is never judged. A file moved whole to a "
    "new path, byte for byte, with nothing left at its old path, is not changed. On a branch, the"
    " base is the file at the merge base of main and the commit being made, the branch a merge "
    "brings in included. For a commit made on main, a merge landing there included, and in a "
    "repository with no main, the base is the file in the last commit. A merge into main is "
    "therefore judged on every file the branch changed. On a branch with no commit yet there is "
    "no base. A file the base does not hold counts as 0 lines there. A merge whose commit is "
    "refused is left in progress, and git merge --abort undoes it. check_size_guard.py --branch "
    "<branch> --repo <repo> lists every file the branch's merge into main would be refused for."
)
BRANCH_CLOSING = (
    "Each line above is a file that the size guard refuses in what this branch's merge into main "
    "would land. That merge is judged on every file whose content differs between the base and "
    "the branch's tip, and the base is the merge base of main and the branch. A production file "
    "ends the branch within its budget of 400 counted lines, or with fewer counted lines than it "
    "has at the base. A test file ends the branch within its budget of 800 counted lines, or with"
    " fewer counted lines than it has at the base. A file over its budget need not come within "
    "it. Moving one piece out of it, or splitting it, is how it shrinks. A test file shrinks in "
    "more than one way: a piece moves out of the production file it tests, the piece's tests "
    "moving with it into that piece's own test file, or the test file is split by topic into test"
    f" files of its own, among other ways. {STANDARDS}, § One job, within a budget and § Topology "
    "and layout, says where a moved piece and its tests go. A commit on the branch is judged on "
    "fewer files than the merge: only the files whose content that commit changes from the last "
    "commit and that also differ from the base. The guard refuses whatever a product's "
    "size_budget setting in code-quality.json reads. What a counted line is and which files are "
    "test files are in each language's conventions.md beside it, § File and function budget. "
    "Where the repository has a code-quality.json at its top level, its test patterns and "
    "exclusions decide which files are production files and which are test files instead, and an "
    "excluded file is never judged. A file moved whole to a new path, byte for byte, with nothing"
    " left at its old path, is not changed. A file the base does not hold counts as 0 lines "
    "there. Each file is shrunk in a commit on the branch, before the branch is merged into main."
)
CONFIGURATION = (
    "size guard: this commit changes a file the guard judges by the code-quality.json at the top "
    "of this repository, and that file could not be read, so the commit is refused: "
)
GIT_FAILED = "size guard: git could not read this commit or its base, so the commit is refused: "
BRANCH_ARGV = ["--branch", "topic", "--repo", "/r"]
BRANCH_GIT_FAILED = (
    "size guard: git could not read the branch topic, its merge base with main or main itself, "
    "so the branch is refused: "
)
BRANCH_CONFIGURATION = (
    "size guard: the branch topic changes a file the guard judges by the code-quality.json at "
    "the top of this repository, and that file could not be read, so the branch is refused: "
)
GROWN_ON_THE_BRANCH = (
    "a.py: this file has 500 counted lines at the base and 600 at the branch's tip, over its "
    "budget of 400, and the branch does not shrink it."
)


def _git(*, staged: Mapping[str, bytes], base: Mapping[str, bytes] | None = None) -> Git:
    """A checked mock of `Git` on `main`'s own commit: `base` is committed, `staged` is staged."""
    base = base or {}
    blobs = {content.hex(): content for content in (*staged.values(), *base.values())}

    def entries(files):
        return {path: TreeEntry("100644", content.hex()) for path, content in files.items()}

    git = create_autospec(Git, spec_set=True, instance=True)
    git.rev_parse.side_effect = lambda _repo, revision: _known(revision)
    git.merge_base.return_value = "h" * 40
    git.staged_entries.return_value = entries(staged)
    git.tree_entries.return_value = entries(base)
    git.blob_bytes.side_effect = lambda _repo, object_id: blobs[object_id]
    return git


def _known(revision: str) -> str:
    if revision == "MERGE_HEAD":
        raise GitError(128, "unknown revision")
    return "h" * 40


def _run(git: Git, argv: list[str] = ARGV, heads: tuple[str, ...] = ()) -> tuple[int, str]:
    stderr = io.StringIO()
    status = run(argv, git=git, merge_heads=heads, stderr=stderr)
    return status, stderr.getvalue()


def test_a_commit_that_refuses_nothing_writes_nothing_and_exits_zero():
    git = _git(staged={"a.py": b"x\n" * 500}, base={"a.py": b"x\n" * 501})

    assert _run(git) == (0, "")


def test_each_refusal_line_then_the_closing_text_and_exit_one():
    git = _git(
        staged={"b.py": b"x\n" * 501, "a.py": b"y\n" * 401},
        base={"b.py": b"x\n" * 500},
    )

    assert _run(git) == (
        1,
        "a.py: this file has 0 counted lines at the base and 401 in this commit, so this commit "
        "takes it over its budget of 400.\n"
        "b.py: this file has 500 counted lines at the base and 501 in this commit, over its "
        "budget of 400, and this commit does not shrink it.\n"
        f"\n{CLOSING}\n",
    )


def test_a_refused_test_file_is_written_with_its_budget():
    git = _git(staged={"tests/test_a.py": b"x\n" * 801})

    assert _run(git) == (
        1,
        "tests/test_a.py: this test file has 0 counted lines at the base and 801 in this commit, "
        "so this commit takes it over its budget of 800.\n"
        f"\n{CLOSING}\n",
    )


def test_the_named_repository_and_the_merged_heads_reach_the_reader():
    git = _git(staged={})

    _run(git, ["--staged", "--repo", "/some/repo"], heads=("i" * 40,))

    assert git.merge_base.mock_calls == [
        call(Path("/some/repo"), "refs/heads/main", "HEAD", "i" * 40)
    ]


def test_the_merged_heads_are_the_ids_git_names_in_the_environment():
    environ = {
        f"GITHEAD_{'b' * 40}": "topic",
        f"GITHEAD_{'a' * 64}": "other",
        "GITHEAD_not-an-id": "x",
        "GIT_DIR": ".git",
    }

    assert merged_heads(environ) == ("a" * 64, "b" * 40)


def test_an_unreadable_configuration_is_one_message_and_exit_one():
    git = _git(staged={"a.py": b"x\n", "code-quality.json": b"[]"})

    assert _run(git) == (1, f"{CONFIGURATION}the document is not a JSON object\n")


@pytest.mark.parametrize(
    ("error", "message"),
    [
        (
            GitError(128, "fatal: bad index\nfatal: giving up\n"),
            "git exited with code 128: fatal: bad index fatal: giving up",
        ),
        (
            PermissionError(13, "Permission denied", "/bin/git"),
            "[Errno 13] Permission denied: '/bin/git'",
        ),
    ],
    ids=["git-error", "os-error"],
)
def test_a_git_that_cannot_be_read_is_one_message_and_exit_one(error, message):
    git = _git(staged={})
    git.staged_entries.side_effect = error

    assert _run(git) == (1, f"{GIT_FAILED}{message}\n")


@pytest.mark.parametrize(
    "argv", [["--repo", "/r"], ["--staged"]], ids=["no-staged-flag", "no-repo"]
)
def test_without_staged_the_usage_error_exits_two(argv):
    git = _git(staged={})

    with pytest.raises(SystemExit) as raised:
        _run(git, argv)

    assert raised.value.code == 2
    assert git.mock_calls == []


def test_no_git_on_path_is_one_message_and_exit_one(monkeypatch, tmp_path, capsys):
    monkeypatch.setenv("PATH", str(tmp_path))

    assert main(ARGV) == 1
    assert capsys.readouterr().err == (
        "size guard: no git program was found on PATH, so nothing could be read and the check "
        "refuses.\n"
    )


def _history(*, base: Mapping[str, bytes], tip: Mapping[str, bytes],
             staged: Mapping[str, bytes] | None = None) -> Git:
    """A checked mock of `Git` on a branch: `main` is at `base`, the branch's last commit at `tip`."""
    staged = tip if staged is None else staged
    contents = (*base.values(), *tip.values(), *staged.values())
    blobs = {content.hex(): content for content in contents}

    def entries(files):
        return {path: TreeEntry("100644", content.hex()) for path, content in files.items()}

    git = create_autospec(Git, spec_set=True, instance=True)
    git.rev_parse.side_effect = lambda _repo, revision: (
        "b" * 40 if revision == "refs/heads/main" else _known(revision))
    git.merge_base.return_value = "b" * 40
    git.tree_entries.side_effect = lambda _repo, commit, **_: entries(
        base if commit == "b" * 40 else tip)
    git.staged_entries.return_value = entries(staged)
    git.blob_bytes.side_effect = lambda _repo, object_id: blobs[object_id]
    return git


def _grown() -> Git:
    return _history(base={"a.py": b"x\n" * 500}, tip={"a.py": b"x\n" * 600})


def test_the_branch_mode_lists_a_file_an_earlier_commit_grew():
    assert _run(_grown(), BRANCH_ARGV) == (1, f"{GROWN_ON_THE_BRANCH}\n\n{BRANCH_CLOSING}\n")


def test_the_branch_mode_exits_0_when_nothing_is_refused():
    git = _history(base={"a.py": b"x\n" * 500}, tip={"a.py": b"x\n" * 499})

    assert _run(git, BRANCH_ARGV) == (0, "")


def test_the_branch_mode_refuses_a_repository_with_no_main_in_one_message():
    git = _grown()
    git.rev_parse.side_effect = GitError(128, "fatal: unknown revision\n")

    assert _run(git, BRANCH_ARGV) == (
        1, f"{BRANCH_GIT_FAILED}git exited with code 128: fatal: unknown revision\n")


def test_an_unreadable_configuration_in_branch_mode_is_one_message_and_exit_one():
    git = _history(base={}, tip={"a.py": b"x\n", "code-quality.json": b"[]"})

    assert _run(git, BRANCH_ARGV) == (
        1, f"{BRANCH_CONFIGURATION}the document is not a JSON object\n")


def test_staged_and_branch_together_is_a_usage_error():
    git = _grown()

    with pytest.raises(SystemExit) as raised:
        _run(git, ["--staged", *BRANCH_ARGV])

    assert raised.value.code == 2
    assert git.mock_calls == []


def test_branch_refusals_returns_the_lines_the_command_prints():
    assert branch_refusals(REPO, git=_grown(), branch="topic") == [GROWN_ON_THE_BRANCH]


def test_branch_refusals_raises_a_git_error_that_reads_as_the_commands_message():
    git = _grown()
    git.tree_entries.side_effect = GitError(128, "fatal: bad object\n")

    with pytest.raises(GitError) as raised:
        branch_refusals(REPO, git=git, branch="topic")

    assert str(raised.value) == (
        f"{BRANCH_GIT_FAILED}git exited with code 128: fatal: bad object")


def _commit_refusal_text() -> str:
    return _run(_git(staged={"a.py": b"x\n" * 401}))[1]


def test_the_closing_text_says_what_a_production_file_and_a_test_file_owe():
    written = _commit_refusal_text()

    for words in (
        "A production file this commit changes ends the commit within its budget of 400 "
        "counted lines, or with fewer counted lines than it has at the base.",
        "A test file this commit changes ends the commit within its budget of 800 counted "
        "lines, or with fewer counted lines than it has at the base.",
        "the piece's tests moving with it into that piece's own test file, or the test file "
        "is split by topic into test files of its own, among other ways.",
    ):
        assert words in written


def test_the_closing_text_says_a_commit_is_judged_on_its_own_files_and_a_merge_on_the_branch():
    written = _commit_refusal_text()

    assert ("A commit is judged only on the files whose content it changes from the last commit "
            "and that also differ from the base.") in written
    assert "A merge into main is therefore judged on every file the branch changed." in written


def test_a_staged_commit_changing_only_another_file_passes_beside_a_grown_one():
    grown = {"a.py": b"x\n" * 600}
    git = _history(base={"a.py": b"x\n" * 500}, tip=grown,
                   staged={**grown, "b.py": b"y\n"})

    assert _run(git) == (0, "")
