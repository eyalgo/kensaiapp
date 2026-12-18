"""marker_report.py — what the `markers` operation prints: a marker, or what moved since a ref.

Both reports come straight out of `locate_marker` and `locate_marker_at_ref`, never re-derived,
so the two answers a session can compare are one answer. `_changed_paths` gives an empty list when
git gives no answer, as the builder always has. `_moved_markers` checks the ref first, so that an
unknown ref never reads as "nothing changed".
"""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path

from kensai.domain.commit_builder.kensaiapp_paths import is_kensaiapp_path
from kensai.domain.commit_builder.marker_at_ref import (
    UnknownRefError,
    locate_marker_at_ref,
    resolved_commit,
)
from kensai.domain.commit_builder.marker_location import locate_marker, marker_pair
from kensai.ports.git import Git, GitError
from kensai.ports.marker_files import MarkerFiles

__all__: list[str] = []


def markers_report(paths: list[str], *, read_marker_text: Callable[[Path], str]) -> str:
    """One line per `path`, in the order given — straight out of
    `locate_marker`, never re-derived. An absent, unreadable, or
    marker-less path is answered `<path>: no marker`, the same shape
    `locate_marker` already gives all three (its own docstring):
    a question about a file's marker gets an answer, not a traceback."""
    lines = []
    for path in paths:
        located = locate_marker(Path(path), read_marker_text=read_marker_text)
        if located is None:
            lines.append(f"{path}: no marker")
        else:
            form, index, semver = located
            # `locate_marker` returns a 0-BASED index (its docstring: "line
            # index"); the report prints a 1-BASED line, because every other
            # answer a session can compare this against is 1-based — `grep -n`,
            # an editor, and every `path:line` citation in the doctrine. A
            # session that cross-checked the two would otherwise find them
            # disagreeing, which is the two-answers-standing this subcommand
            # exists to remove.
            lines.append(f"{path}: {form} line {index + 1} semver {semver}")
    return "\n".join(lines)


def _changed_paths(repo: str, ref: str, *, git: Git) -> list[str]:
    """Every path that differs between `ref` and the working tree in `repo`
    — added, modified or deleted since `ref`, repo-relative, in git's own
    order. **Never `--cached`** (unlike the staged-set guard's read,
    `kensai.ports.git.Git.staged_paths`): a branch's own moved marker must be
    caught whether the edit is staged or not, since `git diff <ref>` (no
    `--cached`) already folds the index and the working tree together against
    an arbitrary ref. An
    untracked file is not part of this set until it is staged — a git
    property, not a choice this function makes."""
    try:
        return git.changed_paths(Path(repo), ref)
    except (GitError, OSError, ValueError):
        return []


def _moved_markers(
    repo: str, ref: str, *, git: Git, files: MarkerFiles
) -> list[tuple[str, tuple[str, str] | None, tuple[str, str] | None]]:
    """`(path, base, now)` for every path in `_changed_paths(repo, ref)`
    whose marker's `(form, semver)` differs between `ref` and the working
    tree — a file whose content changed but whose marker did not is not
    "moved" and is not included, per `versioning.md` § Bump semantics: the
    marker being edited is what counts, not the file. `ref` not resolving
    raises `UnknownRefError`, checked once here rather than left to
    `locate_marker_at_ref`'s own per-path check — `_changed_paths` would
    otherwise answer "nothing changed" against a ref git itself refused,
    which is a wrong answer, not a caught one."""
    if resolved_commit(repo, ref, git=git) is None:
        raise UnknownRefError(
            f"unknown ref {ref!r} does not resolve in {repo!r} — refusing "
            "to compare markers against a commit that isn't there"
        )
    moved = []
    for path in _changed_paths(repo, ref, git=git):
        if not is_kensaiapp_path(repo, path, git=git, files=files):
            continue
        base = marker_pair(locate_marker_at_ref(repo, path, ref, git=git))
        now = marker_pair(locate_marker(Path(repo) / path, read_marker_text=files.read_text))
        if base != now:
            moved.append((path, base, now))
    return moved


def semver_or_no_marker(pair: tuple[str, str] | None) -> str:
    return "no marker" if pair is None else pair[1]


def moved_markers_report(repo: str, ref: str, *, git: Git, files: MarkerFiles) -> tuple[str, int]:
    """The `markers --base <ref>` report text and exit code — non-zero when
    at least one marker moved, so a gate reads the exit code rather than
    parsing the text (Reached-when 1-2)."""
    moved = _moved_markers(repo, ref, git=git, files=files)
    if not moved:
        return "", 0
    lines = [
        f"{path}: {semver_or_no_marker(base)} -> {semver_or_no_marker(now)}"
        for path, base, now in moved
    ]
    return "\n".join(lines), 1
