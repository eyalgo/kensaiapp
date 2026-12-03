"""Layer 1 — the command that refuses a file of the server: its output and its exit status.

`run` is handed a checked mock of `Git` and an in-memory `stderr`. Every line it writes is written
out here in full, so a reworded one fails.

The check the command runs judges this file too, so no line of it begins as an import of the
server's package.
"""

from __future__ import annotations

import io
from pathlib import Path
from unittest.mock import call, create_autospec

import pytest

from kensai.entrypoints.check_server_marks import main, run
from kensai.ports.git import Git, GitError, TreeEntry

REPO = Path("/r")
ARGV = ["--staged", "--repo", str(REPO)]
CLOSING = (
    "Each line above names a file below core/tools/kensai/ and one sign that it may be a file of "
    "the kensaiapp server. The kensaiapp server lives in core/mcp/, and no file of it may return "
    "to core/tools/kensai/. The check reads every file git holds below core/tools/kensai/, not "
    "only those a commit adds or changes. A file of the server belongs under core/mcp/. A file "
    "that is not the server's is renamed, moved or changed until no line above names it. A merge "
    "whose commit is refused is left in progress, and git merge --abort undoes it."
)
UNREAD = (
    "check_server_marks: git could not be read, so the files below core/tools/kensai/ are not "
    "judged and the check refuses: "
)


def git_holding(*paths: str) -> Git:
    """A checked mock of `Git` whose index holds `paths`, each an empty file, and no commit."""
    git = create_autospec(Git, spec_set=True, instance=True)
    git.staged_entries.return_value = {
        path: TreeEntry("100644", f"id of {path}") for path in paths
    }
    git.head.return_value = "abc"
    git.tree_entries.return_value = {}
    git.blob_text.return_value = ""
    return git


def test_a_passing_index_returns_zero_and_writes_nothing(capsys):
    stderr = io.StringIO()

    status = run(ARGV, git=git_holding("core/tools/kensai/domain/x.py"), stderr=stderr)

    assert status == 0
    assert stderr.getvalue() == ""
    assert capsys.readouterr() == ("", "")


def test_a_refused_index_writes_the_lines_and_the_closing_paragraph(capsys):
    git = git_holding(
        "core/tools/kensai/ports/journey.py", "core/tools/kensai/domain/journey/notes.md"
    )
    stderr = io.StringIO()

    status = run(ARGV, git=git, stderr=stderr)

    assert status == 1
    assert stderr.getvalue() == (
        "core/tools/kensai/domain/journey/notes.md: sits in core/tools/kensai/domain/journey/\n"
        "core/tools/kensai/ports/journey.py: is journey.py below core/tools/kensai/ports/\n"
        "\n"
        f"{CLOSING}\n"
    )
    assert capsys.readouterr() == ("", "")


def test_the_named_repository_is_the_one_read():
    git = git_holding("core/tools/kensai/domain/x.py")

    run(["--staged", "--repo", "/another/repo"], git=git, stderr=io.StringIO())

    repo = Path("/another/repo")
    assert [read.args[0] for read in git.mock_calls] == [repo] * 4
    assert git.blob_text.mock_calls == [call(repo, "id of core/tools/kensai/domain/x.py")]


@pytest.mark.parametrize("operation", ["staged_entries", "blob_text"])
def test_a_git_error_is_one_line_and_status_one(operation):
    # The first path carries a folder mark, so a refusal line would show if one were written.
    git = git_holding(
        "core/tools/kensai/domain/journey/a.py", "core/tools/kensai/domain/journey/b.py"
    )
    error = GitError(128, "fatal: bad object\nfatal: the index is corrupt\n")
    getattr(git, operation).side_effect = (
        error if operation == "staged_entries" else ["", error]
    )
    stderr = io.StringIO()

    status = run(ARGV, git=git, stderr=stderr)

    assert status == 1
    assert stderr.getvalue() == (
        f"{UNREAD}git exited with code 128: fatal: bad object fatal: the index is corrupt\n"
    )


def test_an_os_error_is_one_line_and_status_one():
    git = git_holding()
    git.staged_entries.side_effect = PermissionError(13, "Permission denied", "/usr/bin/git")
    stderr = io.StringIO()

    status = run(ARGV, git=git, stderr=stderr)

    assert status == 1
    assert stderr.getvalue() == f"{UNREAD}[Errno 13] Permission denied: '/usr/bin/git'\n"


@pytest.mark.parametrize("argv", [["--repo", "/r"], ["--staged"]], ids=["staged", "repo"])
def test_a_missing_flag_exits_two(argv):
    git = git_holding()

    with pytest.raises(SystemExit) as raised:
        run(argv, git=git, stderr=io.StringIO())

    assert raised.value.code == 2
    assert git.mock_calls == []


def test_main_with_no_git_on_path_is_refused_with_one_line(tmp_path, monkeypatch, capsys):
    empty = tmp_path / "no-programs"
    empty.mkdir()
    monkeypatch.setenv("PATH", str(empty))

    status = main(ARGV)

    assert status == 1
    assert capsys.readouterr() == (
        "",
        "check_server_marks: no git program was found on PATH, so the files below "
        "core/tools/kensai/ are not judged and the check refuses.\n",
    )
