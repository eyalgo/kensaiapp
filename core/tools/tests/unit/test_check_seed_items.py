"""Tests of the seed-item check at commit, with its git and its filesystem handed in."""

from __future__ import annotations

import io
from pathlib import Path
from unittest.mock import call, create_autospec

import pytest

from kensai.entrypoints.check_seed_items import main, run
from kensai.ports.filesystem import FileSystem
from kensai.ports.git import Git, GitError, TreeEntry

REPO = Path("/repo")
CORE = Path("/the-core")
MERGE_HEAD = Path("/repo/.git/MERGE_HEAD")
ARGV = ["--staged", "--repo", str(REPO)]
MERGING = [*ARGV, "--merging"]
SEED = "system/nemawashi/x.md"
THEIRS = "b" * 40
OTHERS = "c" * 40

TEMPLATES = (
    CORE / "templates/project-templates/setup_seed_template.md",
    CORE / "templates/project-templates/setup_seed_prd_and_finish_line_template.md",
    CORE / "templates/instance_setup_seed_template.md",
)
STAMPED = "- [ ] 1. **product-prd** — author <project>'s PRD"

CLOSING = (
    "Each line above names a seed, the line where one of its items starts, and why the commit "
    "refuses that item. The check judges only the items a commit adds to a seed or changes "
    "there. An item already committed passes, whatever its form, when the commit only ticks it "
    "from [ ] to [x] or only moves its seed. The grammar every item is held to is stated in "
    "short in the seed template, templates/journey-templates/nemawashi_template.md in the core "
    "these hooks run from, and in full in tools/kensai/domain/seed_items.py in that core, which "
    "owns it. An item named above is rewritten or removed until no line above names it. A merge "
    "whose commit is refused is left in progress, and git merge --abort undoes it."
)
UNREADABLE = (
    'shukuba-open cannot read this item, and a first line it reads is "- [ ] <slug> — <clause>" '
    "with the clause starting on that line"
)
NO_MERGED_COMMIT = (
    "check_seed_items: the commits this merge brings in could not be found, so its seeds are "
    "not judged against them and the merge's commit is refused. The merge is left in progress, "
    "and git merge --abort undoes it.\n"
)
GIT_FAILED = (
    "check_seed_items: git could not be read, so the seeds this commit records are not judged "
    "and the commit is refused: "
)


def seed(*items: str) -> bytes:
    return "\n".join(["# Seed", "", "## Stations", *items, ""]).encode()


def fake_git(content: bytes = seed(), *, path: str = SEED) -> Git:
    """A git on a branch with no commit, whose index holds `content` at `path`."""
    git = create_autospec(Git, spec_set=True, instance=True)
    git.head.side_effect = GitError(128, "no commit yet")
    git.staged_entries.return_value = {path: TreeEntry("100644", "a" * 40)}
    git.blob_bytes.return_value = content
    git.git_path.return_value = MERGE_HEAD
    git.rev_parse.side_effect = lambda repo, revision: revision.removesuffix("^{commit}")
    git.tree_entries.return_value = {}
    return git


def fake_files(*, merge_head: str | None = None, templates: str = "") -> FileSystem:
    files = create_autospec(FileSystem, spec_set=True, instance=True)
    files.exists.return_value = merge_head is not None
    files.read.side_effect = lambda path: merge_head if path == MERGE_HEAD else templates
    return files


def check(git, files=None, *, argv=ARGV, environ=None) -> tuple[int, str]:
    stderr = io.StringIO()
    status = run(
        argv,
        git=git,
        files=files or fake_files(),
        core=CORE,
        environ=environ or {},
        stderr=stderr,
    )
    return status, stderr.getvalue()


def bases(git) -> list[str]:
    return [made.args[1] for made in git.tree_entries.mock_calls]


def test_a_pass_writes_nothing_and_returns_zero():
    assert check(fake_git(seed("- [ ] a-new-station — reaches X"))) == (0, "")


def test_a_refusal_writes_one_line_per_item_and_the_closing_text_once():
    git = fake_git(seed("- [ ] **one** — x", "- [ ] **two** — y"))

    assert check(git) == (
        1,
        f"{SEED}:4: {UNREADABLE}\n{SEED}:5: {UNREADABLE}\n\n{CLOSING}\n",
    )


@pytest.mark.parametrize(
    ("operation", "error"),
    [
        pytest.param("staged_entries", GitError(128, "fatal: not\n  a repository"), id="listing"),
        pytest.param("git_path", GitError(128, "broken"), id="git-path"),
        pytest.param("staged_entries", OSError("cannot start"), id="cannot-start"),
    ],
)
def test_a_git_error_or_os_error_is_one_message_and_status_one(operation, error):
    git = fake_git()
    getattr(git, operation).side_effect = error

    status, written = check(git)

    assert status == 1
    assert written == f"{GIT_FAILED}{' '.join(str(error).split())}\n"


@pytest.mark.parametrize(
    "error",
    [
        pytest.param(PermissionError("denied"), id="not-permitted"),
        pytest.param(
            UnicodeDecodeError("utf-8", b"\xff", 0, 1, "invalid start byte"), id="not-utf8"
        ),
    ],
)
def test_an_unreadable_merge_head_is_one_message_and_status_one(error):
    # The tech lead's note: a `MERGE_HEAD` that cannot be read is refused, never a traceback.
    files = fake_files(merge_head="")
    files.read.side_effect = error

    assert check(fake_git(), files) == (1, f"{GIT_FAILED}{error}\n")


def test_main_with_no_git_on_path_is_refused_with_one_message(tmp_path, monkeypatch, capsys):
    empty = tmp_path / "no-programs"
    empty.mkdir()
    monkeypatch.setenv("PATH", str(empty))

    status = main(ARGV)

    assert status == 1
    assert capsys.readouterr() == (
        "",
        "check_seed_items: no git program was found on PATH, so the seeds this commit records "
        "are not judged and the commit is refused.\n",
    )


def test_an_unreadable_seed_is_one_message_naming_it_escaped():
    git = fake_git(b"\xff", path="system/nemawashi/a\x1bb\n.md")

    assert check(git) == (
        1,
        "check_seed_items: system/nemawashi/a\\x1bb\\x0a.md is not UTF-8 text, so its items "
        "cannot be read and the commit is refused.\n",
    )


@pytest.mark.parametrize(
    "argv",
    [[], ["--repo", "/repo"], ["--staged"], [*ARGV, "--unknown"]],
    ids=["nothing", "no-staged", "no-repo", "unknown"],
)
def test_bad_arguments_exit_two(argv):
    git = fake_git()

    with pytest.raises(SystemExit) as raised:
        check(git, argv=argv)

    assert raised.value.code == 2
    assert git.mock_calls == []


@pytest.mark.parametrize(
    ("merge_head", "expected"),
    [
        pytest.param(f"{THEIRS}\n{OTHERS}\n", [THEIRS, OTHERS], id="two-ids"),
        pytest.param(None, [], id="no-file"),
    ],
)
def test_merge_head_ids_are_handed_on(merge_head, expected):
    git = fake_git()
    files = fake_files(merge_head=merge_head)

    assert check(git, files)[0] == 0

    assert bases(git) == expected
    assert git.git_path.mock_calls == [call(REPO, "MERGE_HEAD")]


def test_merging_takes_the_githead_variables_and_skips_one_that_is_no_commit():
    no_commit = "d" * 40

    def rev_parse(repo, revision):
        if revision.startswith(no_commit):
            raise GitError(128, "not a commit")
        return revision.removesuffix("^{commit}")

    git = fake_git()
    git.rev_parse.side_effect = rev_parse
    environ = {
        f"GITHEAD_{THEIRS}": "work",
        f"GITHEAD_{no_commit}": "gone",
        "GITHEAD_work": "work",
        f"GITHEAD_{OTHERS[:12]}": "short",
        f"OTHER_{OTHERS}": "other",
    }

    assert check(git, argv=MERGING, environ=environ)[0] == 0

    assert bases(git) == [THEIRS]
    assert sorted(made.args[1] for made in git.rev_parse.mock_calls) == [
        f"{THEIRS}^{{commit}}",
        f"{no_commit}^{{commit}}",
    ]


def test_the_githead_variables_count_only_when_merging():
    git = fake_git()

    assert check(git, environ={f"GITHEAD_{THEIRS}": "work"})[0] == 0

    assert bases(git) == []


def test_merging_with_no_commit_found_is_refused():
    git = fake_git(seed("- [ ] a-new-station — reaches X"))

    assert check(git, argv=MERGING) == (1, NO_MERGED_COMMIT)


def test_an_item_stamped_from_a_template_passes():
    git = fake_git(seed("- [ ] 1. **product-prd** — author demo's PRD"))
    files = fake_files(templates=seed(STAMPED).decode())

    assert check(git, files) == (0, "")


@pytest.mark.parametrize(
    "error",
    [FileNotFoundError("gone"), UnicodeDecodeError("utf-8", b"\xff", 0, 1, "bad")],
    ids=["missing", "not-utf8"],
)
def test_an_unreadable_template_grants_no_stamp(error):
    git = fake_git(seed("- [ ] 1. **product-prd** — author demo's PRD"))
    files = fake_files()
    files.read.side_effect = error

    status, written = check(git, files)

    assert status == 1
    assert written.startswith(f"{SEED}:4: {UNREADABLE}\n")


def test_only_the_three_templates_and_merge_head_are_read():
    files = fake_files(merge_head=f"{THEIRS}\n")

    check(fake_git(), files)

    assert files.mock_calls == [
        call.exists(MERGE_HEAD),
        call.read(MERGE_HEAD),
        *(call.read(template) for template in TEMPLATES),
    ]
