"""copy_check.py — whether a file's bytes equal a file at a declared copy source.

The check asks the shared git port. "Does not resolve" is the answer for a listing or an id git
cannot give, and "different" the answer for a read-back git cannot give; both keep what the
builder answered before the check moved. A `GitError` or an `OSError` (the folder is missing or is
a file) is how git gives no answer.
"""

from __future__ import annotations

from collections.abc import Sequence
from enum import Enum, auto
from pathlib import Path

from kensai.ports.git import Git, GitError

_SUBMODULE_MODE = "160000"

COPY_HINT_LINES = (
    "An added file may keep a version other than 1.0.0 only if it is a verbatim copy of a "
    "file in another git repository.",
    "Declare that source with --copied-from <repo> <revision>, and the builder compares each "
    "added file's bytes with the files at that revision.",
)


class CopyCheck(Enum):
    """What `check_copy` found for one file against the declared copy sources."""

    MATCHED = auto()
    NO_MATCH = auto()
    UNRESOLVABLE = auto()


def _blob_ids_at(source_repo: str, commit_sha: str, *, git: Git) -> set[str] | None:
    """Every blob id in `commit_sha`'s tree, at any path, or ``None`` when the source's path or
    commit does not resolve. A submodule entry pins a commit and is no blob, so it is left out."""
    try:
        listing = git.tree_listing(Path(source_repo), commit_sha)
    except (GitError, OSError):
        return None
    return {entry.object_id for entry in listing.values() if entry.mode != _SUBMODULE_MODE}


def _source_holds(
    file_bytes: bytes, source_repo: str, commit_sha: str, *, git: Git
) -> bool | None:
    """Whether a blob at `commit_sha` in `source_repo` equals `file_bytes`; ``None`` when the
    source does not resolve.

    Matches by blob identity first — hashed in the source repository, with no clean filter or
    line-ending conversion altering the bytes — then confirms by reading the blob back, so the
    verdict rests on the bytes and never on the hash alone.
    """
    blob_ids = _blob_ids_at(source_repo, commit_sha, git=git)
    if blob_ids is None:
        return None
    try:
        blob_id = git.blob_id(Path(source_repo), file_bytes)
    except (GitError, OSError):
        return None
    if blob_id not in blob_ids:
        return False
    try:
        return git.blob_bytes(Path(source_repo), blob_id) == file_bytes
    except (GitError, OSError):
        return False


def check_copy(
    file_bytes: bytes, copy_sources: Sequence[tuple[str, str]], *, git: Git
) -> tuple[CopyCheck, tuple[str, str] | None]:
    """Judge a file's bytes against the declared `(source_repo, commit_sha)` pairs.

    A file passes on any source it matches, even when another declared source does not resolve.
    Otherwise a source that did not resolve is reported with the verdict, since a file that
    matched nothing the builder could read was not compared at all rather than found different.
    """
    unresolved: tuple[str, str] | None = None
    for source in copy_sources:
        held = _source_holds(file_bytes, *source, git=git)
        if held:
            return CopyCheck.MATCHED, None
        if held is None and unresolved is None:
            unresolved = source
    if unresolved is not None:
        return CopyCheck.UNRESOLVABLE, unresolved
    return CopyCheck.NO_MATCH, None


def staged_bytes(repo: str, path: str, *, git: Git) -> bytes | None:
    """The bytes `path` carries in the index — what the commit lands — or ``None`` when the index
    holds no blob for it."""
    try:
        return git.blob_bytes(Path(repo), git.rev_parse(Path(repo), f":{path}"))
    except (GitError, OSError):
        return None
