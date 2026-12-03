"""The files git would list in a work tree, found by reading git's own files in plain Python.

`work_tree_listing` gives what `git ls-files -co --exclude-standard -- <names>` prints at the top of
a work tree: every path the index records under the names, then every untracked file under them that
no ignore rule hides. It starts no process, and reaches the disk only through the `TreeReader` it is
handed. The one line git prints that is left out here is the `<dir>/` of a nested repository,
because a directory is not a file a caller can copy.

Where git's files do not settle the answer it raises `ListingUnavailable` and gives no partial one.
Where it has to choose, it lists more rather than less: `core.excludesFile` is not read, an
`info/exclude` that is not a regular file is no rules, and only a directory whose `.git` really is
a repository is passed over.
"""

from __future__ import annotations

import os.path
import re
from collections.abc import Sequence
from pathlib import Path

from kensai.domain.git_ignore import IgnoreRules, UntranslatablePattern, is_ignored
from kensai.domain.git_index import UnreadableIndex, index_paths
from kensai.ports.tree_reader import DiskEntry, EntryKind, TreeReader

__all__ = ["ListingUnavailable", "work_tree_listing"]

_GIT_ENTRY = ".git"
_IGNORE_FILE = ".gitignore"
_GITDIR_PREFIX = b"gitdir: "
_REPOSITORY_ENTRIES = ("HEAD", "objects", "refs")
_ONLY_OBJECT_FORMAT = "sha1"
# A configuration line that sets `objectformat`, a section header on the same line or not.
_OBJECT_FORMAT_LINE = re.compile(
    r"\s*(?:\[[^\]]*\]\s*)?objectformat(?![\w-])\s*=?(?P<value>[^#;]*)", re.IGNORECASE
)
_LISTED_KINDS = (EntryKind.FILE, EntryKind.LINK)


class ListingUnavailable(Exception):
    """Git's files do not settle what a work tree's listing is."""


def work_tree_listing(top: Path, *, names: Sequence[str], reader: TreeReader) -> list[str]:
    """The paths under `names` that git would list at the work tree `top`, none of them twice.

    Each name is one entry directly inside `top`, and each path is relative to `top` with `/`
    between its parts. A tracked path is listed whether or not it is on disk. Raises
    `ListingUnavailable`.
    """
    git_dir = _git_dir(top, reader)
    common_dir = _common_dir(git_dir, reader)
    _require_sha1(common_dir, reader)
    tracked = [path for path in _index_paths(git_dir, reader) if path.split("/")[0] in names]
    rules = _exclude_rules(common_dir, reader) + _ignore_file_rules(top, "", reader)
    untracked = _untracked(top, names=names, tracked=tracked, rules=rules, reader=reader)
    return [*tracked, *untracked]


def _git_dir(top: Path, reader: TreeReader) -> Path:
    """The git directory of the work tree at `top`: its `.git`, or the folder that file names."""
    entry = top / _GIT_ENTRY
    kind = reader.kind(entry)
    if kind is EntryKind.DIRECTORY:
        return entry
    if kind is not EntryKind.FILE:
        raise ListingUnavailable(f"{top} holds no {_GIT_ENTRY} folder or file")
    content = _git_file(entry, reader)
    named = None if content is None else _named_by_gitdir(content)
    if named is None:
        raise ListingUnavailable(f"{entry} names no git directory")
    return _directory(top, named, reader)


def _common_dir(git_dir: Path, reader: TreeReader) -> Path:
    """The directory a linked work tree's git directory shares, or `git_dir` itself."""
    content = _git_file(git_dir / "commondir", reader)
    if content is None:
        return git_dir
    return _directory(git_dir, _text(content.rstrip(b"\r\n")), reader)


def _directory(base: Path, named: str, reader: TreeReader) -> Path:
    """The folder `named`, read from `base` when it is relative. Raises when there is none."""
    path = Path(os.path.normpath(base / named))
    if not named or reader.kind(path) is not EntryKind.DIRECTORY:
        raise ListingUnavailable(f"{base} points at {named!r}, which is no folder")
    return path


def _named_by_gitdir(content: bytes) -> str | None:
    """The path a `.git` file's `gitdir:` line gives, or `None` when it gives none."""
    if not content.startswith(_GITDIR_PREFIX):
        return None
    named = content[len(_GITDIR_PREFIX) :].rstrip(b"\r\n")
    return _text(named) or None


def _git_file(path: Path, reader: TreeReader) -> bytes | None:
    """The content of one of git's files, or `None` when nothing is there.

    The read decides that, not `kind`, which also answers `None` for a path the system will not
    look up, and a file that cannot be read must not pass for a missing one.
    """
    try:
        return reader.read_bytes(path)
    except FileNotFoundError:
        return None
    except OSError as error:
        raise ListingUnavailable(f"{path} cannot be read") from error


def _require_sha1(common_dir: Path, reader: TreeReader) -> None:
    config = _git_file(common_dir / "config", reader)
    for line in _text(config or b"").splitlines():
        setting = _OBJECT_FORMAT_LINE.match(line)
        if setting is None:
            continue
        value = setting["value"].strip().strip('"')
        if value.lower() != _ONLY_OBJECT_FORMAT:
            raise ListingUnavailable(f"{common_dir} stores objects as {value!r}")


def _index_paths(git_dir: Path, reader: TreeReader) -> list[str]:
    """Every path the index records. A repository with no index yet records none."""
    data = _git_file(git_dir / "index", reader)
    if data is None:
        return []
    try:
        return index_paths(data)
    except UnreadableIndex as error:
        raise ListingUnavailable(f"the index in {git_dir} cannot be read") from error


def _exclude_rules(common_dir: Path, reader: TreeReader) -> list[IgnoreRules]:
    path = common_dir / "info" / "exclude"
    if reader.kind(path) is not EntryKind.FILE:
        return []
    return _rules(path, _git_file(path, reader), base="")


def _ignore_file_rules(directory: Path, base: str, reader: TreeReader) -> list[IgnoreRules]:
    """The rules of `directory`'s own `.gitignore`. Git does not follow one that is a link."""
    path = directory / _IGNORE_FILE
    if reader.kind(path) is not EntryKind.FILE:
        return []
    return _rules(path, _git_file(path, reader), base=base)


def _rules(path: Path, content: bytes | None, *, base: str) -> list[IgnoreRules]:
    if content is None:
        return []
    try:
        return [IgnoreRules.parse(_text(content), base=base)]
    except UntranslatablePattern as error:
        raise ListingUnavailable(f"{path} holds a pattern that cannot be matched") from error


def _text(content: bytes) -> str:
    # As the index's paths are decoded, so that a byte outside UTF-8 still matches itself, or
    # names on disk what git wrote.
    return content.decode("utf-8", "surrogateescape")


def _untracked(
    top: Path,
    *,
    names: Sequence[str],
    tracked: Sequence[str],
    rules: list[IgnoreRules],
    reader: TreeReader,
) -> list[str]:
    """The files and links under `names` that the index does not record and no rule ignores."""
    recorded = set(tracked)
    holding_recorded = {
        path[:at] for path in recorded for at, char in enumerate(path) if char == "/"
    }
    found: list[str] = []
    pending = [
        (DiskEntry(name, kind), name, rules)
        for name in names
        if (kind := reader.kind(top / name)) is not None
    ]
    while pending:
        entry, relpath, above = pending.pop()
        if entry.kind is EntryKind.DIRECTORY:
            # A rule that ignores a folder hides all of it: nothing below can re-include a file.
            if is_ignored(relpath, is_directory=True, rules=above):
                continue
            directory = top / relpath
            inside = _entries(directory, reader)
            if relpath not in holding_recorded and _is_repository_root(directory, inside, reader):
                continue
            here = above
            if any(child.name == _IGNORE_FILE for child in inside):
                here = above + _ignore_file_rules(directory, relpath, reader)
            pending.extend(
                (child, f"{relpath}/{child.name}", here)
                for child in inside
                if child.name != _GIT_ENTRY
            )
        elif (
            entry.kind in _LISTED_KINDS
            and relpath not in recorded
            and not is_ignored(relpath, is_directory=False, rules=above)
        ):
            found.append(relpath)
    return found


def _entries(directory: Path, reader: TreeReader) -> list[DiskEntry]:
    """What sits in `directory`, which the walk saw a moment ago and may no longer be able to
    list. Other processes write in a checkout while it is walked, so one that has gone holds
    nothing, and git passes over one the system refuses to open.
    """
    try:
        return reader.entries(directory)
    except (FileNotFoundError, NotADirectoryError, PermissionError):
        return []


def _is_repository_root(directory: Path, inside: list[DiskEntry], reader: TreeReader) -> bool:
    """Whether `directory`, holding `inside`, is the top of a repository of its own.

    A `.git` that cannot be read, or that leads to no repository, makes it an ordinary folder, as
    git has it.
    """
    kind = next((child.kind for child in inside if child.name == _GIT_ENTRY), None)
    entry = directory / _GIT_ENTRY
    if kind is EntryKind.DIRECTORY:
        return all(reader.kind(entry / name) is not None for name in _REPOSITORY_ENTRIES)
    if kind is not EntryKind.FILE:
        return False
    try:
        named = _named_by_gitdir(reader.read_bytes(entry))
    except OSError:
        return False
    if named is None:
        return False
    git_dir = Path(os.path.normpath(directory / named))
    return reader.kind(git_dir / "HEAD") is not None
