"""Layer 1 — the moved-tests check's entry point: what it writes, and the status it returns.

`run` is handed a checked mock of `Git` and an in-memory standard error. Every line it writes is
written out here in full, so a reworded one fails.
"""

from __future__ import annotations

import io
from collections.abc import Mapping
from pathlib import Path
from unittest.mock import call, create_autospec

import pytest

from kensai.domain.staged_change import BranchUnreadable
from kensai.entrypoints.check_moved_tests import branch_refusals, main, run
from kensai.ports.git import Git, GitError, TreeEntry

ARGV = ["--staged", "--repo", "/r"]
TESTING = Path(__file__).resolve().parents[3] / "doctrine" / "engineering" / "testing_doctrine.md"

CLOSING = (
    "Each line above is a piece this commit moves out of a production file without its "
    "tests. When a piece moves out of a production file, its tests move with it, in the "
    "commit that moves it, into the test file named for the piece's new file. That holds "
    "whether or not the old file still re-exports the piece, and a moved test's assertions "
    f'do not change. {TESTING}, § Layers 1–5, "A moved piece\'s tests move with it", states '
    "the rule. A commit moves a piece when a top-level definition the old file holds at the"
    " base and in the last commit is gone from it in this commit, and a production file of "
    "the same language that the base does not hold defines it. A piece that only an earlier"
    " commit on the branch moved is not judged again until the branch is merged into main. "
    "A test file holds a piece's tests when it names the piece as a whole word, bare, "
    "through the old file's module name, or through a name it binds to that module by "
    "import. The module name of a file named __init__, index or mod is its folder's name. "
    "Each line names the tests to move by the name each test's definition gives it, and a "
    "mention outside every test by its line. A piece the old file's test file did not name "
    "at the base has no tests to move, and the check does not judge it. A Shell file is "
    "never judged. The check refuses whatever a product's size_budget setting in "
    "code-quality.json reads. Where the repository has a code-quality.json at its top "
    "level, its test patterns and exclusions decide which files are test files, and an "
    "excluded file is never judged. Elsewhere each language's conventions.md, § File and "
    "function budget, decides. On a branch, the base is the merge base of main and the "
    "commit being made, the branch a merge brings in included. For a commit made on main, a"
    " merge landing there included, and in a repository with no main, the base is the last "
    "commit. A merge into main is therefore judged on every piece the branch moved. A merge"
    " whose commit is refused is left in progress, and git merge --abort undoes it. "
    "check_moved_tests.py --branch <branch> --repo <repo> lists every piece the branch's "
    "merge into main would be refused for."
)
BRANCH_CLOSING = (
    "Each line above is a piece that this branch's merge into main would move out of a "
    "production file without its tests. That merge is judged on every piece moved between "
    "the base and the branch's tip, and the base is the merge base of main and the branch. "
    "A piece is moved when a top-level definition the old file holds at the base is gone "
    "from it at the branch's tip, and a production file of the same language that the base "
    "does not hold defines it. When a piece moves out of a production file, its tests move "
    "with it into the test file named for the piece's new file. That holds whether or not "
    "the old file still re-exports the piece, and a moved test's assertions do not change. "
    f'{TESTING}, § Layers 1–5, "A moved piece\'s tests move with it", states the rule. A test'
    " file holds a piece's tests when it names the piece as a whole word, bare, through the"
    " old file's module name, or through a name it binds to that module by import. The "
    "module name of a file named __init__, index or mod is its folder's name. Each line "
    "names the tests to move by the name each test's definition gives it, and a mention "
    "outside every test by its line. A piece the old file's test file did not name at the "
    "base has no tests to move, and the check does not judge it. A Shell file is never "
    "judged. The check refuses whatever a product's size_budget setting in "
    "code-quality.json reads. Where the repository has a code-quality.json at its top "
    "level, its test patterns and exclusions decide which files are test files, and an "
    "excluded file is never judged. Elsewhere each language's conventions.md, § File and "
    "function budget, decides. The tests are moved in a commit on the branch, before the "
    "branch is merged into main."
)
CONFIGURATION = (
    "moved-tests check: this commit changes a file the check judges by the code-quality.json at "
    "the top of this repository, and that file could not be read, so the commit is refused: "
)
GIT_FAILED = (
    "moved-tests check: git could not read this commit or its base, so the commit is refused: "
)

PIECE = b"def moved():\n    pass\n"
PIECE_TEST = b"moved()\n"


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
    git = _git(
        base={"big.py": PIECE, "tests/test_big.py": PIECE_TEST},
        staged={"big.py": b"", "small.py": PIECE, "tests/test_small.py": PIECE_TEST},
    )

    assert _run(git) == (0, "")


def test_each_refusal_line_then_the_closing_text_and_exit_one():
    other = b"def other():\n    pass\n"
    git = _git(
        base={
            "z.py": other, "tests/test_z.py": b"other()\n",
            "big.py": PIECE, "tests/test_big.py": PIECE_TEST,
        },
        staged={
            "z.py": b"", "y.py": other, "tests/test_z.py": b"other()\n",
            "big.py": b"", "small.py": PIECE, "tests/test_big.py": PIECE_TEST,
            "tests/test_small.py": PIECE_TEST,
        },
    )

    assert _run(git) == (
        1,
        "big.py: this commit moves moved out of this file into small.py. tests/test_big.py still "
        "names moved in line 1. Those tests move, every assertion unchanged, into the test file "
        "named test_small.py.\n"
        "z.py: this commit moves other out of this file into y.py. tests/test_z.py still names "
        "other in line 1. Those tests move, every assertion unchanged, into a test file named "
        "test_y.py, which this commit neither creates nor changes.\n"
        f"\n{CLOSING}\n",
    )


def test_the_named_repository_and_the_merged_heads_reach_the_reader():
    git = _git(staged={})

    _run(git, ["--staged", "--repo", "/some/repo"], heads=("i" * 40,))

    assert git.merge_base.mock_calls == [
        call(Path("/some/repo"), "refs/heads/main", "HEAD", "i" * 40)
    ]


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


def test_a_blob_git_cannot_read_while_judging_is_the_same_message():
    git = _git(base={"big.py": PIECE}, staged={"big.py": b"", "small.py": PIECE})
    git.blob_bytes.side_effect = GitError(128, "fatal: bad object")

    assert _run(git) == (1, f"{GIT_FAILED}git exited with code 128: fatal: bad object\n")


@pytest.mark.parametrize(
    "argv", [["--repo", "/r"], ["--staged"]], ids=["no-staged-flag", "no-repo"]
)
def test_without_staged_or_branch_the_usage_error_exits_two(argv):
    git = _git(staged={})

    with pytest.raises(SystemExit) as raised:
        _run(git, argv)

    assert raised.value.code == 2
    assert git.mock_calls == []


def test_the_help_says_what_the_check_and_its_options_do(capsys, monkeypatch):
    monkeypatch.setenv("COLUMNS", "200")

    with pytest.raises(SystemExit):
        _run(_git(staged={}), ["--help"])

    text = " ".join(capsys.readouterr().out.split())
    assert (
        "The commit hook's moved-tests check: a piece moved out of a production file takes its "
        "tests with it." in text
    )
    assert "judge the commit the index would make; exit 1 when it is refused" in text
    assert (
        "judge what this branch's merge into main would land; exit 1 when it is refused" in text
    )
    assert "the repository to read" in text


def test_no_git_on_path_is_one_message_and_exit_one(monkeypatch, tmp_path, capsys):
    monkeypatch.setenv("PATH", str(tmp_path))

    assert main(ARGV) == 1
    assert capsys.readouterr().err == (
        "moved-tests check: no git program was found on PATH, so nothing could be read and the "
        "check refuses.\n"
    )


BRANCH_ARGV = ["--branch", "work", "--repo", "/r"]
LEFT_BEHIND = (
    "big.py: this branch moves moved out of this file into small.py. tests/test_big.py still "
    "names moved in line 1. Those tests move, every assertion unchanged, into a test file named "
    "test_small.py, which this branch neither creates nor changes."
)


def _branch_git(*, tip: Mapping[str, bytes], base: Mapping[str, bytes]) -> Git:
    """A checked mock of `Git` where the branch's tip holds `tip` and its merge base `base`."""
    blobs = {content.hex(): content for content in (*tip.values(), *base.values())}

    def entries(files):
        return {path: TreeEntry("100644", content.hex()) for path, content in files.items()}

    commits = {"refs/heads/main": "m" * 40, "refs/heads/work": "t" * 40}
    trees = {"b" * 40: entries(base), "t" * 40: entries(tip)}
    git = create_autospec(Git, spec_set=True, instance=True)
    git.rev_parse.side_effect = lambda _repo, revision: commits[revision]
    git.merge_base.return_value = "b" * 40
    git.tree_entries.side_effect = lambda _repo, revision, **_under: trees[revision]
    git.blob_bytes.side_effect = lambda _repo, object_id: blobs[object_id]
    return git


def _left_behind() -> Git:
    return _branch_git(
        base={"big.py": PIECE, "tests/test_big.py": PIECE_TEST},
        tip={"big.py": b"", "small.py": PIECE, "tests/test_big.py": PIECE_TEST},
    )


def test_the_branch_mode_lists_a_move_that_left_its_tests():
    assert _run(_left_behind(), BRANCH_ARGV) == (1, f"{LEFT_BEHIND}\n\n{BRANCH_CLOSING}\n")


def test_the_branch_mode_words_a_move_into_a_changed_test_file_for_the_branch():
    git = _branch_git(
        base={"big.py": PIECE, "tests/test_big.py": PIECE_TEST},
        tip={
            "big.py": b"", "small.py": PIECE, "tests/test_big.py": PIECE_TEST,
            "tests/test_small.py": PIECE_TEST,
        },
    )

    assert branch_refusals(Path("/r"), git=git, branch="work") == [
        "big.py: this branch moves moved out of this file into small.py. tests/test_big.py "
        "still names moved in line 1. Those tests move, every assertion unchanged, into the "
        "test file named test_small.py."
    ]


def test_the_branch_mode_exits_0_when_nothing_is_refused():
    git = _branch_git(
        base={"big.py": PIECE, "tests/test_big.py": PIECE_TEST},
        tip={"big.py": b"", "small.py": PIECE, "tests/test_small.py": PIECE_TEST},
    )

    assert _run(git, BRANCH_ARGV) == (0, "")


def test_the_branch_mode_refuses_a_repository_with_no_main_in_one_message():
    git = _branch_git(base={}, tip={})
    git.rev_parse.side_effect = GitError(128, "fatal: Needed a single revision")

    assert _run(git, BRANCH_ARGV) == (
        1,
        "moved-tests check: git could not read the branch work, its merge base with main or "
        "main itself, so the branch is refused: git exited with code 128: fatal: Needed a "
        "single revision\n",
    )


def test_an_unreadable_configuration_in_branch_mode_is_one_message_and_exit_one():
    git = _branch_git(base={}, tip={"a.py": b"x\n", "code-quality.json": b"[]"})

    assert _run(git, BRANCH_ARGV) == (
        1,
        "moved-tests check: the branch work changes a file the check judges by the "
        "code-quality.json at the top of this repository, and that file could not be read, so "
        "the branch is refused: the document is not a JSON object\n",
    )


def test_branch_refusals_returns_the_lines_the_command_prints():
    assert branch_refusals(Path("/r"), git=_left_behind(), branch="work") == [LEFT_BEHIND]


def test_branch_refusals_raises_a_git_error_that_reads_as_the_commands_message():
    git = _branch_git(base={}, tip={})
    git.merge_base.side_effect = OSError("gone")

    with pytest.raises(BranchUnreadable) as raised:
        branch_refusals(Path("/r"), git=git, branch="work")

    assert isinstance(raised.value, GitError)
    assert str(raised.value) == (
        "moved-tests check: git could not read the branch work, its merge base with main or "
        "main itself, so the branch is refused: gone"
    )


def test_staged_and_branch_together_is_a_usage_error():
    git = _branch_git(base={}, tip={})

    with pytest.raises(SystemExit) as raised:
        _run(git, ["--staged", "--branch", "work", "--repo", "/r"])

    assert raised.value.code == 2
    assert git.mock_calls == []


def test_the_closing_text_says_a_commit_is_judged_on_its_own_moves_and_a_merge_on_the_branch():
    git = _git(
        base={"big.py": PIECE, "tests/test_big.py": PIECE_TEST},
        staged={"big.py": b"", "small.py": PIECE, "tests/test_big.py": PIECE_TEST},
    )

    _, written = _run(git)

    assert (
        "A piece that only an earlier commit on the branch moved is not judged again until the "
        "branch is merged into main." in written
    )
    assert "A merge into main is therefore judged on every piece the branch moved." in written
