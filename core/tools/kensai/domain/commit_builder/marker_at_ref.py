"""marker_at_ref.py — a file's version marker as it stood at a commit.

The git port answers `rev_parse` for a tree or a file's content as well as for a commit, so the
question "is this a commit" is put as `<ref>^{commit}`. "No answer" is a `GitError`, an `OSError`
(the folder is missing or is a file) or a `ValueError` (the ref starts with `-`), as
`version_source.py` already takes it. The blob is `rev_parse` of `<ref>:<path>`, the path as it was
given, and then `blob_bytes`, which finds the same spellings of a path as `git show` does.
`blob_text` is not the read to use, because it turns bad bytes into U+FFFD where the answer here is
"no marker".
"""

from __future__ import annotations

import io
from pathlib import Path

from kensai.domain.commit_builder.marker_location import locate_marker
from kensai.ports.git import Git, GitError

__all__ = [
    "UnknownRefError",
    "blob_at_ref",
    "blob_text",
    "locate_marker_at_ref",
    "resolved_commit",
]


class UnknownRefError(ValueError):
    """`ref` given to `markers --base` does not resolve in the repo — a
    caller mistake (a typo, a deleted branch), not a file's absence. Raised
    by `locate_marker_at_ref` so its caller prints a clean refusal naming
    `ref` (per `resolved_commit`'s resolve-or-None shape), never a raw git
    failure surfacing as a traceback."""


def resolved_commit(repo: str, ref: str, *, git: Git) -> str | None:
    """The commit `ref` names in `repo`, or None when it names none — an unknown name, an empty
    one, one that starts with `-`, one that names a tree or a file's content, and a `repo` git
    cannot answer for. Never raises: an absent `MERGE_HEAD` and a deleted branch are both "no
    answer", which is what every caller here branches on."""
    try:
        return git.rev_parse(Path(repo), f"{ref}^{{commit}}")
    except (GitError, OSError, ValueError):
        return None


def blob_text(blob: bytes) -> str:
    """`blob` decoded as `MarkerFiles.read_text` decodes a file: UTF-8, with the same newline
    translation, so `\\r\\n` and `\\r` read as `\\n`. Raises `UnicodeDecodeError` for bytes that
    are not UTF-8."""
    return io.TextIOWrapper(io.BytesIO(blob), encoding="utf-8").read()


def blob_at_ref(repo: str, path: str, ref: str, *, git: Git) -> bytes | None:
    """The bytes of the blob at `<ref>:<path>`, or `None` when git cannot read a blob there."""
    try:
        object_id = git.rev_parse(Path(repo), f"{ref}:{path}")
        return git.blob_bytes(Path(repo), object_id)
    except (GitError, OSError, ValueError):
        return None


def locate_marker_at_ref(
    repo: str, path: str, ref: str, *, git: Git
) -> tuple[str, int, str] | None:
    """`locate_marker`'s answer for `path` **as it stood at** `ref` — the
    blob at `<ref>:<path>`, decoded as a file of that name is (UTF-8, with
    the newline translation `MarkerFiles.read_text` makes) and resolved
    through `locate_marker` itself, never re-derived.

    A path that did not exist at `ref` (or whose blob git cannot read there)
    answers `None`, the same "no marker" shape `locate_marker` gives an
    absent file — a question about the past gets an answer, not a traceback. `ref` failing to
    resolve in `repo` at all is the different failure `UnknownRefError` names."""
    if resolved_commit(repo, ref, git=git) is None:
        raise UnknownRefError(
            f"unknown ref {ref!r} does not resolve in {repo!r} — refusing "
            "to answer a marker as of a commit that isn't there"
        )
    blob = blob_at_ref(repo, path, ref, git=git)
    if blob is None:
        return None
    return locate_marker(Path(path), read_marker_text=lambda _: blob_text(blob))
