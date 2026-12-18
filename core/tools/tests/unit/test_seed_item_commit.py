"""Tests of gathering a commit's seeds, with their counterparts, through the git port."""

from __future__ import annotations

import hashlib
from pathlib import Path
from unittest.mock import create_autospec

import pytest

from kensai.domain.seed_item_commit import UnreadableSeed, check_staged
from kensai.domain.seed_item_judgment import stamped_items
from kensai.ports.git import Git, GitError, TreeEntry

REPO = Path("/repo")
HEAD = "a" * 40
THEIRS = "b" * 40
OTHERS = "c" * 40
NO_STAMP = stamped_items([])

# An item that is refused when a commit adds it, and passes when a base already holds it.
BOLD = "- [ ] **name-the-journey** — one owner for the concepts"
OTHER_BOLD = "- [ ] **another-one** — more"
NOT_UTF8 = b"## Stations\n" + BOLD.encode() + b"\n\n\xff\n"

ROOT = "system/nemawashi/x.md"
UNPICKED = "system/nemawashi/unpicked/x.md"
PROJECT = "system/projects/demo/journey/nemawashi/x.md"


def seed(*items):
    return "\n".join(["# Seed", "", "## Stations", *items, ""]).encode()


def fake_git(staged, *, head=None, merged=None):
    """A git whose index, `HEAD` and merged commits hold `{path: content}`.

    `head=None` is a branch with no commit yet. A `TreeEntry` stands for itself.
    """
    blobs = {}

    def entries(files):
        listed = {}
        for path, content in files.items():
            if isinstance(content, TreeEntry):
                listed[path] = content
                continue
            object_id = hashlib.sha1(content).hexdigest()
            blobs[object_id] = content
            listed[path] = TreeEntry("100644", object_id)
        return listed

    commits = {commit: entries(files) for commit, files in (merged or {}).items()}
    git = create_autospec(Git, spec_set=True, instance=True)
    if head is None:
        git.head.side_effect = GitError(128, "no commit yet")
    else:
        git.head.return_value = HEAD
        commits[HEAD] = entries(head)
    git.staged_entries.return_value = entries(staged)
    git.tree_entries.side_effect = lambda repo, revision, *, under: commits[revision]
    git.blob_bytes.side_effect = lambda repo, object_id: blobs[object_id]
    git.blob_text.side_effect = lambda repo, object_id: blobs[object_id].decode(errors="replace")
    return git


def check(git, *merged):
    return check_staged(REPO, git=git, merged=merged, stamped=NO_STAMP)


def refused_at(git, *merged):
    return [(path, item.line) for path, item in check(git, *merged)]


@pytest.mark.parametrize("content", [seed(BOLD), NOT_UTF8], ids=["text", "not-utf8"])
def test_an_unchanged_seed_is_not_judged(content):
    git = fake_git({ROOT: content}, head={ROOT: content})

    assert check(git) == []
    assert git.blob_bytes.mock_calls == []


def test_a_changed_seed_has_only_its_new_item_refused():
    git = fake_git({ROOT: seed(BOLD, OTHER_BOLD)}, head={ROOT: seed(BOLD)})

    assert refused_at(git) == [(ROOT, 5)]


@pytest.mark.parametrize(
    ("before", "after"),
    [
        pytest.param(ROOT, "system/nemawashi/trail/x.md", id="to-trail"),
        pytest.param(ROOT, "system/nemawashi/drop/x.md", id="to-drop"),
        pytest.param(ROOT, UNPICKED, id="to-unpicked"),
        pytest.param(UNPICKED, ROOT, id="back-to-root"),
        pytest.param(ROOT, PROJECT, id="to-another-project"),
        pytest.param(ROOT, "system/nemawashi/x/seed.md", id="to-a-folder-seed"),
    ],
)
def test_a_moved_seed_has_its_counterpart(before, after):
    git = fake_git({after: seed(BOLD)}, head={before: seed(BOLD)})

    assert check(git) == []


def test_a_moved_seed_has_only_its_new_item_refused():
    git = fake_git({UNPICKED: seed(BOLD, OTHER_BOLD)}, head={ROOT: seed(BOLD)})

    assert refused_at(git) == [(UNPICKED, 5)]


def test_a_seed_at_the_same_path_is_the_only_counterpart():
    git = fake_git(
        {ROOT: seed(BOLD)}, head={ROOT: seed(), UNPICKED: seed(BOLD)}
    )

    assert refused_at(git) == [(ROOT, 4)]


def test_a_copy_beside_the_kept_original_is_judged_in_full():
    git = fake_git(
        {ROOT: seed(BOLD, OTHER_BOLD), PROJECT: seed(BOLD, OTHER_BOLD)},
        head={ROOT: seed(BOLD, OTHER_BOLD)},
    )

    assert refused_at(git) == [(PROJECT, 4), (PROJECT, 5)]


def test_an_unborn_branch_judges_every_item():
    git = fake_git({ROOT: seed(BOLD, OTHER_BOLD)})

    assert refused_at(git) == [(ROOT, 4), (ROOT, 5)]


def test_each_merged_commit_is_a_base():
    git = fake_git(
        {ROOT: seed(BOLD, OTHER_BOLD)},
        head={ROOT: seed()},
        merged={THEIRS: {ROOT: seed(BOLD)}, OTHERS: {UNPICKED: seed(OTHER_BOLD)}},
    )

    assert refused_at(git, THEIRS, OTHERS) == []
    assert refused_at(git, THEIRS) == [(ROOT, 5)]


def test_a_deleted_seed_is_not_judged():
    git = fake_git({}, head={ROOT: seed(BOLD)})

    assert check(git) == []


def test_a_mode_only_change_passes():
    git = fake_git({ROOT: seed(BOLD)}, head={ROOT: seed(BOLD)})
    staged = git.staged_entries.return_value
    staged[ROOT] = TreeEntry("100755", staged[ROOT].object_id)

    assert check(git) == []


def test_a_gitlink_at_a_seed_path_is_skipped():
    gitlink = TreeEntry("160000", "d" * 40)
    git = fake_git({ROOT: gitlink}, head={UNPICKED: gitlink})

    assert check(git) == []
    assert git.blob_bytes.mock_calls == []
    assert git.blob_text.mock_calls == []


def test_non_seed_paths_are_never_read():
    paths = [
        "system/archive/projects/demo/old/journey/nemawashi/a.md",
        "core/templates/journey-templates/nemawashi_template.md",
        "system/projects/demo/journey/shukuba/2026-01-01_a.md",
        "system/nemawashi/README.md",
    ]
    git = fake_git(dict.fromkeys(paths, seed(BOLD)))

    assert check(git) == []
    assert git.blob_bytes.mock_calls == []
    assert git.blob_text.mock_calls == []


def test_a_judged_seed_that_is_not_utf8_raises_unreadable_seed_naming_it():
    git = fake_git({ROOT: NOT_UTF8})

    with pytest.raises(UnreadableSeed) as raised:
        check(git)

    assert raised.value.path == ROOT


def test_a_counterpart_that_is_not_utf8_is_still_read():
    git = fake_git({ROOT: seed(BOLD)}, head={ROOT: NOT_UTF8})

    assert check(git) == []


@pytest.mark.parametrize("listing", ["staged_entries", "tree_entries"])
def test_a_git_error_from_a_listing_reaches_the_caller(listing):
    git = fake_git({ROOT: seed(BOLD)}, head={})
    getattr(git, listing).side_effect = GitError(128, "broken")

    with pytest.raises(GitError):
        check(git)


def test_no_git_call_carries_a_seed_path():
    dashed = "system/nemawashi/-x.md"
    git = fake_git({dashed: seed(BOLD, OTHER_BOLD)}, head={dashed: seed(BOLD)})

    assert refused_at(git) == [(dashed, 5)]
    assert git.mock_calls
    assert not any("-x" in repr(call) for call in git.mock_calls)
