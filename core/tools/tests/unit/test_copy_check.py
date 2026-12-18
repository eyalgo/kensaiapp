"""Layer-1 tests of `copy_check`: whether a file's bytes equal a file at a declared source, over a
checked `Git`."""

from __future__ import annotations

from pathlib import Path
from unittest.mock import create_autospec

import pytest

from kensai.domain.commit_builder.copy_check import (
    COPY_HINT_LINES,
    CopyCheck,
    _blob_ids_at,
    check_copy,
    _source_holds,
    staged_bytes,
)
from kensai.ports.git import Git, GitError, TreeEntry

SOURCE = "/the/source"
COMMIT = "c0ffee"
FILE = b"print('hi')\r\n"
FILE_ID = "a" * 40
OTHER_ID = "b" * 40


def _git(
    *,
    listing: dict[str, TreeEntry] | None = None,
    blob_id: str = FILE_ID,
    blobs: dict[str, bytes] | None = None,
) -> Git:
    """A checked `Git` answering one source: its listing, the id it gives `FILE`, its blobs."""
    git = create_autospec(Git, spec_set=True, instance=True)
    git.tree_listing.return_value = (
        listing if listing is not None else {"pkg/a.py": TreeEntry("100644", FILE_ID)}
    )
    git.blob_id.return_value = blob_id
    held = blobs if blobs is not None else {FILE_ID: FILE}
    git.blob_bytes.side_effect = lambda repo, object_id: held[object_id]
    return git


def _raise_unresolved() -> dict[str, TreeEntry]:
    raise GitError(128, "bad object")


def test_a_file_equal_to_a_blob_at_the_source_matches():
    git = _git()

    assert check_copy(FILE, [(SOURCE, COMMIT)], git=git) == (CopyCheck.MATCHED, None)
    git.tree_listing.assert_called_once_with(Path(SOURCE), COMMIT)
    git.blob_bytes.assert_called_once_with(Path(SOURCE), FILE_ID)


def test_a_file_with_no_equal_blob_is_no_match():
    git = _git(listing={"pkg/a.py": TreeEntry("100644", OTHER_ID)})

    assert check_copy(FILE, [(SOURCE, COMMIT)], git=git) == (CopyCheck.NO_MATCH, None)


def test_a_matching_id_with_other_bytes_read_back_is_not_a_match():
    git = _git(blobs={FILE_ID: b"something else"})

    assert _source_holds(FILE, SOURCE, COMMIT, git=git) is False
    assert check_copy(FILE, [(SOURCE, COMMIT)], git=git) == (CopyCheck.NO_MATCH, None)


def test_a_source_that_does_not_resolve_is_reported_as_not_compared():
    git = _git()
    git.tree_listing.side_effect = GitError(128, "bad object")

    assert _source_holds(FILE, SOURCE, COMMIT, git=git) is None
    assert check_copy(FILE, [(SOURCE, COMMIT)], git=git) == (
        CopyCheck.UNRESOLVABLE,
        (SOURCE, COMMIT),
    )


def test_a_source_folder_that_is_missing_reads_as_not_resolving():
    git = _git()
    git.tree_listing.side_effect = FileNotFoundError(SOURCE)

    assert _blob_ids_at(SOURCE, COMMIT, git=git) is None


@pytest.mark.parametrize("error", [GitError(128, "not a repository"), OSError("gone")])
def test_an_id_git_cannot_give_reads_as_does_not_resolve(error):
    git = _git()
    git.blob_id.side_effect = error

    assert _source_holds(FILE, SOURCE, COMMIT, git=git) is None


@pytest.mark.parametrize("error", [GitError(128, "bad object"), OSError("gone")])
def test_a_read_back_git_cannot_give_reads_as_different(error):
    git = _git()
    git.blob_bytes.side_effect = error

    assert _source_holds(FILE, SOURCE, COMMIT, git=git) is False


def test_a_copy_passes_on_one_source_when_another_does_not_resolve():
    git = _git()
    git.tree_listing.side_effect = [
        GitError(128, "bad object"),
        {"a.py": TreeEntry("100644", FILE_ID)},
    ]

    sources = [("/gone", "deadbeef"), (SOURCE, COMMIT)]
    assert check_copy(FILE, sources, git=git) == (CopyCheck.MATCHED, None)


def test_the_first_source_that_did_not_resolve_is_the_one_reported():
    git = _git(listing={"a.py": TreeEntry("100644", OTHER_ID)})
    git.tree_listing.side_effect = [
        GitError(128, "bad object"),
        GitError(128, "bad object"),
    ]

    sources = [("/first", "1"), ("/second", "2")]
    assert check_copy(FILE, sources, git=git) == (CopyCheck.UNRESOLVABLE, ("/first", "1"))


@pytest.mark.parametrize("gone_first", [True, False])
def test_a_file_one_source_differs_from_and_another_could_not_judge_is_not_compared(gone_first):
    """I-12: nothing matched and one source did not resolve, so the verdict names that source
    rather than saying the bytes differ, whichever of the two was declared first."""
    git = _git()
    gone, held = ("/gone", "deadbeef"), (SOURCE, COMMIT)
    git.tree_listing.side_effect = lambda repo, commit: (
        {"a.py": TreeEntry("100644", OTHER_ID)} if repo == Path(SOURCE) else _raise_unresolved()
    )
    sources = [gone, held] if gone_first else [held, gone]

    assert check_copy(FILE, sources, git=git) == (CopyCheck.UNRESOLVABLE, gone)


def test_submodule_entries_are_left_out_of_the_blob_ids():
    git = _git(listing={"vendor/lib": TreeEntry("160000", FILE_ID)})

    assert _blob_ids_at(SOURCE, COMMIT, git=git) == set()
    assert check_copy(FILE, [(SOURCE, COMMIT)], git=git) == (CopyCheck.NO_MATCH, None)
    git.blob_bytes.assert_not_called()


def test_the_blob_ids_are_those_of_every_blob_at_any_path():
    git = _git(
        listing={
            "a.py": TreeEntry("100644", FILE_ID),
            "deep/er/b.sh": TreeEntry("100755", OTHER_ID),
            "link": TreeEntry("120000", "c" * 40),
        }
    )

    assert _blob_ids_at(SOURCE, COMMIT, git=git) == {FILE_ID, OTHER_ID, "c" * 40}


def test_the_bytes_are_compared_raw():
    git = _git()

    _source_holds(FILE, SOURCE, COMMIT, git=git)

    git.blob_id.assert_called_once_with(Path(SOURCE), b"print('hi')\r\n")


def test_staged_bytes_reads_the_blob_the_index_holds():
    git = create_autospec(Git, spec_set=True, instance=True)
    git.rev_parse.return_value = FILE_ID
    git.blob_bytes.return_value = FILE

    assert staged_bytes("/repo", "pkg/a.py", git=git) == FILE
    git.rev_parse.assert_called_once_with(Path("/repo"), ":pkg/a.py")
    git.blob_bytes.assert_called_once_with(Path("/repo"), FILE_ID)


@pytest.mark.parametrize("error", [GitError(128, "not in the index"), OSError("gone")])
def test_staged_bytes_is_none_when_the_index_holds_no_blob(error):
    git = create_autospec(Git, spec_set=True, instance=True)
    git.rev_parse.side_effect = error

    assert staged_bytes("/repo", "pkg/a.py", git=git) is None


def test_the_copy_hint_lines_read_as_they_did_in_the_builder():
    assert COPY_HINT_LINES == (
        "An added file may keep a version other than 1.0.0 only if it is a verbatim copy of a "
        "file in another git repository.",
        "Declare that source with --copied-from <repo> <revision>, and the builder compares each "
        "added file's bytes with the files at that revision.",
    )
