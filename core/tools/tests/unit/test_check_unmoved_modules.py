"""Layer 1 — the commit checker's entry point: what it writes, and the status it returns.

`run` is handed a checked mock of `Git` and an in-memory standard error. Every line it writes is
written out here in full, so a reworded one fails.
"""

from __future__ import annotations

import io
from pathlib import Path
from unittest.mock import call, create_autospec

import pytest

from kensai.domain.unmoved_modules import MODULE_ROOTS
from kensai.entrypoints.check_unmoved_modules import run
from kensai.ports.git import Git, GitError, TreeEntry

ARGV = ["--staged", "--repo", "/r"]
QUEUE = "core/tools/unmoved_modules.md"
EMPTY_QUEUE = "**Total:** 0\n" + "".join(
    f"## Part {part} — name\n**Count:** 0\n" for part in range(1, 6)
)

CLOSING = (
    "Each line above is a reason this commit is refused. The queue of unmoved modules, "
    "core/tools/unmoved_modules.md, lists every Python and shell module under core/tools/, "
    "core/launchers/ and .claude/hooks/ that sits outside core/tools/kensai/ and "
    "core/tools/testing/, and it only shrinks. A listed module may be changed where it stands. "
    "Where a commit changes a listed module and leaves it over its budget and no smaller than at "
    "its base, the size guard refuses that commit. A piece lifted out of a listed module under "
    "core/tools/kensai/ shrinks it while it stays on the queue. Where that piece goes is "
    "core/doctrine/engineering/languages/developer_standards.md, § Topology and layout. A listed "
    "module leaves the queue by moving under one of those two folders, every caller naming its "
    "new path and nothing left at its old path, or by being deleted. The doctor, doctor.sh in "
    "core/tools/, "
    "may also leave by moving to exactly onboarding/doctor.sh on the same terms, with no other "
    "file carrying it. That permission is the doctor's alone. However a module leaves, its entry "
    "is removed, and its part's count and the total are each lowered by one. A new module goes "
    "under core/tools/kensai/ or core/tools/testing/, never onto the queue. A merge whose commit "
    "is refused is left in progress, and git merge --abort undoes it. The queue's opening lines "
    "say the rest."
)
GIT_FAILED = (
    "check_unmoved_modules: git could not read this commit or the last commit, "
    "so the commit is refused: "
)


def unlisted(path: str) -> str:
    return (
        f"{path}: this module sits outside core/tools/kensai/ and core/tools/testing/, "
        "and the queue does not list it."
    )


def git_staging(*modules: str, queue: str | None = EMPTY_QUEUE) -> Git:
    """A checked mock of `Git` on an unborn branch whose index holds `modules` and the queue."""
    entries = {path: TreeEntry("100644", f"id of {path}") for path in modules}
    if queue is not None:
        entries[QUEUE] = TreeEntry("100644", "id of the queue")
    git = create_autospec(Git, spec_set=True, instance=True)
    git.staged_entries.return_value = entries
    git.head.side_effect = GitError(128, "fatal: Needed a single revision\n")
    git.blob_text.return_value = queue
    return git


def test_a_refused_commit_writes_each_line_and_returns_one():
    """The refusal lines, then one blank line and the closing lines, once."""
    stderr = io.StringIO()
    git = git_staging("core/tools/b.py", "core/tools/a.py")

    status = run(ARGV, git=git, stderr=stderr)

    assert status == 1
    assert stderr.getvalue() == (
        f"{unlisted('core/tools/a.py')}\n{unlisted('core/tools/b.py')}\n\n{CLOSING}\n"
    )


def test_a_passing_commit_writes_nothing_and_returns_zero():
    stderr = io.StringIO()

    status = run(ARGV, git=git_staging(), stderr=stderr)

    assert status == 0
    assert stderr.getvalue() == ""


def test_a_repository_with_no_queue_is_silent():
    stderr = io.StringIO()
    git = git_staging("core/tools/x.py", queue=None)
    git.head.side_effect = None
    git.head.return_value = "abc"
    git.tree_entries.return_value = {"core/tools/x.py": TreeEntry("100644", "before")}

    status = run(ARGV, git=git, stderr=stderr)

    assert status == 0
    assert stderr.getvalue() == ""


def test_the_named_repository_is_the_one_read():
    git = git_staging()

    run(["--staged", "--repo", "/some/repo"], git=git, stderr=io.StringIO())

    repo = Path("/some/repo")
    assert git.mock_calls == [
        call.staged_entries(repo, under=MODULE_ROOTS),
        call.head(repo),
        call.blob_text(repo, "id of the queue"),
    ]


@pytest.mark.parametrize("operation", ["staged_entries", "blob_text"])
def test_a_git_error_is_one_message_and_status_one(operation):
    stderr = io.StringIO()
    git = git_staging("core/tools/x.py")
    getattr(git, operation).side_effect = GitError(128, "fatal: bad index\nfatal: giving up\n")

    status = run(ARGV, git=git, stderr=stderr)

    assert status == 1
    assert stderr.getvalue() == (
        f"{GIT_FAILED}git exited with code 128: fatal: bad index fatal: giving up\n"
    )


def test_an_os_error_is_one_message_and_status_one():
    stderr = io.StringIO()
    git = git_staging()
    git.staged_entries.side_effect = PermissionError(13, "Permission denied", "/bin/git")

    status = run(ARGV, git=git, stderr=stderr)

    assert status == 1
    assert stderr.getvalue() == f"{GIT_FAILED}[Errno 13] Permission denied: '/bin/git'\n"


@pytest.mark.parametrize(
    "argv", [["--repo", "/r"], ["--staged"]], ids=["no-staged-flag", "no-repo"]
)
def test_a_missing_staged_flag_exits_two(argv):
    """A usage error: either required flag left out."""
    git = git_staging()

    with pytest.raises(SystemExit) as raised:
        run(argv, git=git, stderr=io.StringIO())

    assert raised.value.code == 2
    assert git.mock_calls == []


# The one listed module with a permitted destination outside the layer folders. Its listed path is
# composed from its root and its name, so no line here spells it whole.
DOCTOR = f"{MODULE_ROOTS[0]}/doctor.sh"
DOCTOR_TEXT = "doctor one\ndoctor two\ndoctor three\n"
QUEUE_LISTING_THE_DOCTOR = EMPTY_QUEUE.replace("**Total:** 0", "**Total:** 1").replace(
    "## Part 3 — name\n**Count:** 0\n", f"## Part 3 — name\n**Count:** 1\n- `{DOCTOR}`\n"
)


def git_moving_the_doctor(destination: str) -> Git:
    """A checked mock of `Git` whose `HEAD` lists and holds the doctor, and whose index holds it
    at `destination`, its entry removed and the counts lowered."""
    doctor = TreeEntry("100644", "id of the doctor")
    committed = {QUEUE: TreeEntry("100644", "id of the queue before"), DOCTOR: doctor}
    staged = {QUEUE: TreeEntry("100644", "id of the queue after"), destination: doctor}
    blobs = {
        "id of the queue before": QUEUE_LISTING_THE_DOCTOR,
        "id of the queue after": EMPTY_QUEUE,
        doctor.object_id: DOCTOR_TEXT,
    }

    def listed_under(entries, under):
        folders = tuple(f"{folder}/" for folder in under)
        return {
            path: entry
            for path, entry in entries.items()
            if "." in under or path.startswith(folders)
        }

    git = create_autospec(Git, spec_set=True, instance=True)
    git.staged_entries.side_effect = lambda repo, under: listed_under(staged, under)
    git.head.return_value = "abc"
    git.tree_entries.side_effect = lambda repo, revision, under: listed_under(committed, under)
    git.blob_text.side_effect = lambda repo, object_id: blobs[object_id]
    return git


def test_the_closing_lines_open_onboarding_to_the_doctors_destination_alone():
    stderr = io.StringIO()

    run(ARGV, git=git_staging("core/tools/a.py"), stderr=stderr)

    closing = stderr.getvalue().partition("\n\n")[2]
    assert closing.count("onboarding/") == closing.count("onboarding/doctor.sh") > 0
    assert "core/tools/kensai/" in closing
    assert "core/tools/testing/" in closing


def test_the_doctors_permitted_move_writes_nothing_and_returns_zero():
    stderr = io.StringIO()

    status = run(ARGV, git=git_moving_the_doctor("onboarding/doctor.sh"), stderr=stderr)

    assert status == 0
    assert stderr.getvalue() == ""


def test_the_doctor_taken_elsewhere_writes_its_line_and_the_closing_lines():
    stderr = io.StringIO()

    status = run(ARGV, git=git_moving_the_doctor("onboarding/bin/doctor.sh"), stderr=stderr)

    assert status == 1
    assert stderr.getvalue() == (
        f"{DOCTOR}: this commit takes a listed module off the queue. A file outside "
        "core/tools/kensai/ and core/tools/testing/ that is not onboarding/doctor.sh carries the "
        "module. The module may leave the queue by moving under one of those two folders, or by "
        f"moving to onboarding/doctor.sh with no other file carrying it.\n\n{CLOSING}\n"
    )
