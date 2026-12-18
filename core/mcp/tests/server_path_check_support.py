"""What the path check needs to read a passage of the server: what a path is, and where it is
looked for.

Moved out of `server_test_support.py`, which was over its test-file budget. The check reads the
header and every file the server imports, lists each path they name, and tests whether it exists
in the tree, is made at run time, or is dead.
"""

from __future__ import annotations

import posixpath
import re
import subprocess
from collections.abc import Callable
from dataclasses import dataclass
from enum import Enum
from pathlib import Path

from server_test_support import (
    DOMAIN_FOLDER,
    ENTRY_FILE,
    PACKAGE_FOLDER,
    PLACEHOLDER,
    server_files,
)

HEADER_SOURCE = f"{PACKAGE_FOLDER}/server.py"
ROOTED_FIRST_SEGMENTS = ("core", "skills", "system")
CHANGELOG_NAME = "CHANGELOG.md"  # a record of what stood where when an entry was written
PLACEHOLDER_CHARACTERS = "<>*$"
_WRAPPING = "`\"'[]()"
_PATH_CHARACTERS = re.compile(r"^[A-Za-z0-9._\-/<>*$]+$")
_EMPHASIS = re.compile(r"(\*+)(.+?)\1")
_LINK = re.compile(r"\[[^\]]*\]\(([^)\s]+)\)")
_LIST_MARKER = re.compile(r"^(\s*)(?:[-*+]|\d+[.)])\s+")
_FENCE = re.compile(r"^\s*(```|~~~)")


class GitIgnoreError(Exception):
    """`git check-ignore` answered with an exit status that means neither ignored nor not."""


class GitIgnore:
    """Whether the repository's ignore rules cover a path: the one place this file starts git."""

    def __init__(self, instance_root: Path, run: Callable[..., subprocess.CompletedProcess]):
        self._instance_root = instance_root
        self._run = run

    def ignores(self, relative_path: str) -> bool:
        command = ["git", "-C", str(self._instance_root), "check-ignore", "-q", "--", relative_path]
        done = self._run(command, capture_output=True, text=True, check=False)
        if done.returncode == 0:
            return True
        if done.returncode == 1:
            return False
        raise GitIgnoreError(f"git check-ignore exited {done.returncode} for {relative_path}")


class PathOutcome(str, Enum):
    EXISTS = "exists"
    PLACEHOLDER = "placeholder"
    RUN_TIME = "run-time"
    DEAD = "dead"


class PathKind(Enum):
    ROOTED = "rooted"
    RELATIVE = "relative"
    BARE_PYTHON_FILE = "bare-python-file"


@dataclass(frozen=True)
class ListedPath:
    token: str
    source: str
    passage: str  # the passage's first line
    outcome: PathOutcome

    @property
    def message(self) -> str:
        return f"{self.token}: not found; named in {self.source}, in the passage {self.passage!r}"


def markdown_blocks(text: str) -> list[str]:
    """The passages of a Markdown text: a paragraph, a list entry with its nested lines, a table
    row, a heading, a fenced block, or a run of quoted lines."""
    lines = text.split("\n")
    blocks = []
    index = 0
    while index < len(lines):
        if not lines[index].strip():
            index += 1
            continue
        end = _block_end(lines, index)
        blocks.append("\n".join(lines[index:end]).rstrip())
        index = end
    return blocks


def _indent(line: str) -> int:
    return len(line) - len(line.lstrip())


def _starts_a_block_of_its_own(line: str) -> bool:
    stripped = line.lstrip()
    return bool(
        _FENCE.match(line)
        or _LIST_MARKER.match(line)
        or re.match(r"#{1,6}\s", stripped)
        or stripped.startswith(("|", ">"))
    )


def _block_end(lines: list[str], start: int) -> int:
    line = lines[start]
    stripped = line.lstrip()
    if fence := _FENCE.match(line):
        end = start + 1
        while end < len(lines) and not lines[end].lstrip().startswith(fence.group(1)):
            end += 1
        return min(end + 1, len(lines))
    if re.match(r"#{1,6}\s", stripped) or stripped.startswith("|"):
        return start + 1
    if stripped.startswith(">"):
        end = start + 1
        while end < len(lines) and lines[end].lstrip().startswith(">"):
            end += 1
        return end
    if marker := _LIST_MARKER.match(line):
        marker_indent, last, probe = len(marker.group(1)), start + 1, start + 1
        while probe < len(lines) and (
            not lines[probe].strip() or _indent(lines[probe]) > marker_indent
        ):
            probe += 1
            last = probe if lines[probe - 1].strip() else last
        return last
    end = start + 1
    while end < len(lines) and lines[end].strip() and not _starts_a_block_of_its_own(lines[end]):
        end += 1
    return end


def _cleaned(raw: str) -> str:
    token = raw
    while True:
        cleaned = token.strip(_WRAPPING).rstrip(".,;:")
        if found := _EMPHASIS.fullmatch(cleaned):
            cleaned = found.group(2)
        if cleaned == token:
            return token
        token = cleaned


def path_kind(token: str) -> PathKind | None:
    """What kind of path the token is, or None when it is a name and not a path."""
    if "://" in token or token.startswith(("/", "-", "~")) or not _PATH_CHARACTERS.match(token):
        return None
    segments = [segment for segment in token.split("/") if segment]
    if "/" in token and token.split("/")[0] in ROOTED_FIRST_SEGMENTS:
        return PathKind.ROOTED
    if len(segments) >= 2 and (token.endswith("/") or "." in segments[-1][1:]):
        return PathKind.RELATIVE
    if "/" not in token and token.endswith(".py") and len(token) > len(".py"):
        return PathKind.BARE_PYTHON_FILE
    return None


def paths_in(passage: str) -> list[tuple[str, PathKind]]:
    """Every path the passage writes, each with its kind, in the order written."""
    found = []
    for raw in _LINK.sub(r" \1 ", passage).split():
        token = _cleaned(raw)
        if token and (kind := path_kind(token)):
            found.append((token, kind))
    return found


def _candidates(
    token: str,
    kind: PathKind,
    source_folders: list[str],
    named_folders: list[str],
    project_folder: str,
) -> list[str]:
    """Where the token is looked for, as paths from the instance root, in the order tried."""
    if kind is PathKind.ROOTED:
        folders = [""]
    elif kind is PathKind.BARE_PYTHON_FILE:
        folders = [PACKAGE_FOLDER, DOMAIN_FOLDER, "core/mcp", "core/tools", *named_folders]
    else:
        folders = [*source_folders, project_folder, *named_folders]
    joined = (posixpath.normpath(posixpath.join(folder, token)) for folder in folders)
    return [
        candidate + ("/" if token.endswith("/") else "")
        for candidate in joined
        if not candidate.startswith("..")
    ]


def _folders_above(source_folder: str) -> list[str]:
    folders = [source_folder]
    while folders[-1]:
        folders.append(posixpath.dirname(folders[-1]))
    return folders


def _is_a_placeholder(token: str) -> bool:
    return any(mark in token for mark in PLACEHOLDER_CHARACTERS)


def _named_folders(
    root: Path,
    entries: list[tuple[str, PathKind]],
    source_folders: list[str],
    project_folder: str,
) -> list[str]:
    named = []
    for token, kind in entries:
        if kind is PathKind.BARE_PYTHON_FILE or _is_a_placeholder(token):
            continue
        for candidate in _candidates(token, kind, source_folders, [], project_folder):
            if (root / candidate).is_dir():
                named.append(candidate.rstrip("/"))
    return named


def _the_candidate_and_its_folders(candidate: str) -> list[str]:
    folders_above = _folders_above(posixpath.dirname(candidate.rstrip("/")))
    return [candidate, *(folder + "/" for folder in folders_above if folder)]


def _outcome(root: Path, token: str, candidates: list[str], ignore: GitIgnore) -> PathOutcome:
    if _is_a_placeholder(token):
        return PathOutcome.PLACEHOLDER
    if any((root / candidate).exists() for candidate in candidates):
        return PathOutcome.EXISTS
    for candidate in candidates:
        if any(ignore.ignores(path) for path in _the_candidate_and_its_folders(candidate)):
            return PathOutcome.RUN_TIME
    return PathOutcome.DEAD


def path_report(
    root: Path, header: str, ignore: GitIgnore, project_folder: str
) -> list[ListedPath]:
    """Every path the header writes, and every path of a doc or doctrine passage that names a
    server file, each with what became of it. A changelog is read by none: its earlier entries
    name the paths of the day they were written. A relative path is also looked for under
    `project_folder`, an instance-root path the caller names."""
    # A package's `__init__.py` names no one file, so a passage naming one is not read for it.
    server_names = {path.name for path in server_files(root / ENTRY_FILE)} - {"__init__.py"}
    sources = [(HEADER_SOURCE, header, False)]
    for pattern in ("core/docs/**/*.md", "core/doctrine/**/*.md"):
        sources.extend(
            (path.relative_to(root).as_posix(), path.read_text(encoding="utf-8"), True)
            for path in sorted(root.glob(pattern))
            if path.name != CHANGELOG_NAME
        )
    report = []
    for source, text, only_where_a_server_file_is_named in sources:
        source_folders = _folders_above(posixpath.dirname(source))
        for passage in markdown_blocks(text):
            entries = paths_in(passage)
            names_a_server_file = any(
                token.rstrip("/").split("/")[-1] in server_names for token, _ in entries
            )
            if only_where_a_server_file_is_named and not names_a_server_file:
                continue
            named = _named_folders(root, entries, source_folders, project_folder)
            first_line = passage.split("\n")[0].strip()
            for token, kind in entries:
                candidates = _candidates(token, kind, source_folders, named, project_folder)
                report.append(
                    ListedPath(token, source, first_line, _outcome(root, token, candidates, ignore))
                )
    return report


def _tokens(report) -> list[str]:
    return [entry.token for entry in report]


def _dead(report) -> list:
    return [entry for entry in report if entry.outcome is PathOutcome.DEAD]
