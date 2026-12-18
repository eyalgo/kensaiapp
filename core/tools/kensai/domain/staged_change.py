"""Read what a commit or a branch changes from its base, and what each side holds.

The base is the file as it stands on `main` where the change last took it: the merge base of
`main` and the commit being made, or of `main` and the branch's tip. A commit's own files are
those whose content it changes from the last commit and that also differ from the base. Git is
reached only through the `Git` handed in.
"""

from __future__ import annotations

import json
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from functools import cached_property
from pathlib import Path, PurePosixPath

from kensai.domain.code_quality.model import Population, QualityConfig
from kensai.domain.code_quality.scope import (
    EXTENSIONS, TEST_PATTERNS, classify, config_from_json,
)
from kensai.domain.run_sizes.sizing import counted_lines
from kensai.domain.size_guard import TouchedFile
from kensai.ports.git import Git, GitError, TreeEntry

__all__ = [
    "BranchUnreadable",
    "ChangedSource", "ConfigurationError", "StagedChange", "read_branch_change",
    "read_branch_files", "read_change", "read_touched_files",
]

__version__ = "1.2.0"

_MAIN = "refs/heads/main"
_BRANCHES = "refs/heads/"
# The exit code git gives a run it could not make, which the reader's own refusal carries too.
_GIT_FATAL = 128
_CONFIG_PATH = "code-quality.json"
_SUBMODULE_MODE = "160000"
_PATTERN_KEYS = ("exclusions", "production_patterns", "test_patterns")
_SOURCE_EXTENSIONS = frozenset(
    extension for extensions in EXTENSIONS.values() for extension in extensions
)
# What a repository with no configuration of its own is classified by. A configuration has to name
# an analyzer manifest, and classifying reads none.
_CONVENTIONAL = QualityConfig(
    language_roots=(),
    exclusions=(),
    production_patterns=("*", *(f"!{pattern}" for pattern in TEST_PATTERNS)),
    test_patterns=TEST_PATTERNS,
    tools_manifest="none",
)


class BranchUnreadable(GitError):
    """A branch a commit check cannot judge; its text is the check's own one-line message."""

    def __init__(self, message: str) -> None:
        super().__init__(_GIT_FATAL, message)

    def __str__(self) -> str:
        return self.stderr


class ConfigurationError(Exception):
    """The repository's `code-quality.json` cannot be read; the command turns it into a refusal."""

    def __init__(self, path: str, reason: str) -> None:
        super().__init__(f"{path} cannot be read: {reason}")
        self.path = path
        self.reason = reason


@dataclass(frozen=True)
class ChangedSource:
    """A source file of a registered language, as the repository classifies it."""

    path: str
    """From the repository's top folder, with forward slashes."""
    language: str
    population: Population


class StagedChange:
    """What a commit or a branch holds, beside its base and the last commit before it.

    A file's content is read only when asked for. `sources` are the source files whose content
    differs from the base, production and test files alike, by path. A file moved byte for byte
    is not among them, and neither is an excluded one. `base_paths`, `last_paths` and `paths`
    are every source file the base, the last commit and the commit hold. With no `last`, the
    last commit is the base.
    """

    def __init__(
        self, repo: Path, *, git: Git, base: Mapping[str, TreeEntry],
        index: Mapping[str, TreeEntry], last: Mapping[str, TreeEntry] | None = None,
    ) -> None:
        self._repo = repo
        self._git = git
        self._base = _sources(base)
        self._staged = _sources(index)
        self._last = self._base if last is None else _sources(last)
        self._config_entry = index.get(_CONFIG_PATH)
        self.base_paths = frozenset(self._base)
        self.last_paths = frozenset(self._last)
        self.paths = frozenset(self._staged)
        self.sources = tuple(
            source
            for path in _without_moves(self._staged, self._base)
            if (source := self.classify(path))
        )

    def classify(self, path: str) -> ChangedSource | None:
        """The path as a source file; None when it is excluded or of no registered language.

        `ConfigurationError` when the repository's configuration cannot classify it.
        """
        try:
            classified = classify(path, self._config)
        except ValueError as error:
            raise ConfigurationError(_CONFIG_PATH, str(error)) from error
        return None if classified is None else ChangedSource(path, *classified[:2])

    def differs_from_last(self, path: str) -> bool:
        """Whether the commit changes the file's content from the last commit."""
        return _object_id(self._staged.get(path)) != _object_id(self._last.get(path))

    def last_text(self, path: str) -> str | None:
        """The file as the last commit holds it; None when it holds no such source file."""
        return self._text(self._last.get(path))

    def base_text(self, path: str) -> str | None:
        """The file as the base holds it; None when it holds no such source file."""
        return self._text(self._base.get(path))

    def text(self, path: str) -> str | None:
        """The file as the commit holds it; None when it holds no such source file."""
        return self._text(self._staged.get(path))

    def base_line_count(self, path: str) -> int:
        """The file's counted lines at the base; 0 when the base does not hold it."""
        return self._line_count(self._base.get(path))

    def line_count(self, path: str) -> int:
        """The file's counted lines in the commit; 0 when the commit does not hold it."""
        return self._line_count(self._staged.get(path))

    @cached_property
    def _config(self) -> QualityConfig:
        return _configuration(self._repo, self._git, self._config_entry)

    def _content(self, entry: TreeEntry) -> bytes:
        return self._git.blob_bytes(self._repo, entry.object_id)

    def _text(self, entry: TreeEntry | None) -> str | None:
        return self._content(entry).decode("utf-8", errors="replace") if entry else None

    def _line_count(self, entry: TreeEntry | None) -> int:
        return counted_lines(self._content(entry)) if entry else 0


def read_change(repo: Path, *, git: Git, merge_heads: Sequence[str]) -> StagedChange:
    """Return what the index of `repo` holds beside its base and the last commit.

    `merge_heads` are the commits a merge is bringing in that git has not recorded in
    `MERGE_HEAD`, which is the case while its `pre-merge-commit` hook runs. `ConfigurationError`
    when a touched source cannot be classified; `GitError` when git cannot be read.
    """
    head = _resolve(repo, git, "HEAD")
    base = _base_commit(repo, git, head, merge_heads)
    index = git.staged_entries(repo, under=(".",))
    last = _tree(repo, git, head)
    before = last if base == head else _tree(repo, git, base)
    return StagedChange(repo, git=git, base=before, index=index, last=last)


def read_branch_change(repo: Path, *, git: Git, branch: str) -> StagedChange:
    """Return what the tip of `branch` holds beside its merge base with `main`.

    That is what the branch's merge into `main` would land, so the merge base stands for the
    last commit too. `ConfigurationError` when a touched source cannot be classified;
    `GitError` for a repository with no `main`, a branch git cannot read, and one that shares
    no history with `main`.
    """
    git.rev_parse(repo, _MAIN)
    tip = git.rev_parse(repo, _BRANCHES + branch)
    base = git.merge_base(repo, _MAIN, tip)
    if base is None:
        raise GitError(_GIT_FATAL, f"the branch {branch} shares no history with main")
    return StagedChange(repo, git=git, base=_tree(repo, git, base), index=_tree(repo, git, tip))


def read_touched_files(
    repo: Path, *, git: Git, merge_heads: Sequence[str]
) -> list[TouchedFile]:
    """Return the commit's own source files, by path, each sized at the base and in the commit.

    The arguments and errors are `read_change`'s.
    """
    change = read_change(repo, git=git, merge_heads=merge_heads)
    return _sized(
        change, [source for source in change.sources if change.differs_from_last(source.path)])


def read_branch_files(repo: Path, *, git: Git, branch: str) -> list[TouchedFile]:
    """Return every source file `branch` changes, by path, sized at its base and at its tip.

    The arguments and errors are `read_branch_change`'s.
    """
    change = read_branch_change(repo, git=git, branch=branch)
    return _sized(change, change.sources)


def _sized(change: StagedChange, sources: Sequence[ChangedSource]) -> list[TouchedFile]:
    return [
        TouchedFile(
            source.path, source.language, source.population,
            change.base_line_count(source.path), change.line_count(source.path),
        )
        for source in sources
    ]


def _tree(repo: Path, git: Git, commit: str | None) -> dict[str, TreeEntry]:
    """What a commit holds; nothing for a branch with no commit yet."""
    return git.tree_entries(repo, commit, under=(".",)) if commit else {}


def _resolve(repo: Path, git: Git, revision: str) -> str | None:
    try:
        return git.rev_parse(repo, revision)
    except GitError:
        return None


def _base_commit(
    repo: Path, git: Git, head: str | None, merge_heads: Sequence[str]
) -> str | None:
    """The commit the change is measured against; None on a branch with no commit yet.

    A repository with no `main`, and a branch that shares no history with it, are measured
    against the last commit.
    """
    if head is None or _resolve(repo, git, _MAIN) is None:
        return head
    recorded = ("MERGE_HEAD",) if _resolve(repo, git, "MERGE_HEAD") else ()
    return git.merge_base(repo, _MAIN, "HEAD", *recorded, *merge_heads) or head


def _sources(entries: Mapping[str, TreeEntry]) -> dict[str, TreeEntry]:
    return {
        path: entry
        for path, entry in entries.items()
        if PurePosixPath(path).suffix in _SOURCE_EXTENSIONS and entry.mode != _SUBMODULE_MODE
    }


def _without_moves(
    staged: Mapping[str, TreeEntry], before: Mapping[str, TreeEntry]
) -> list[str]:
    """The paths whose content differs, less both ends of every byte-for-byte move."""
    changed = sorted(
        path for path in staged.keys() | before.keys()
        if _object_id(staged.get(path)) != _object_id(before.get(path))
    )
    deleted: dict[str, list[str]] = {}
    for path in changed:
        if path not in staged:
            deleted.setdefault(before[path].object_id, []).append(path)
    moved: set[str] = set()
    for path in changed:
        if path in staged and path not in before and deleted.get(staged[path].object_id):
            moved.update((path, deleted[staged[path].object_id].pop(0)))
    return [path for path in changed if path not in moved]


def _object_id(entry: TreeEntry | None) -> str | None:
    return entry.object_id if entry else None


def _configuration(repo: Path, git: Git, entry: TreeEntry | None) -> QualityConfig:
    """The `code-quality.json` the commit holds at its top level, else the conventions."""
    if entry is None:
        return _CONVENTIONAL
    content = git.blob_bytes(repo, entry.object_id)
    try:
        document = json.loads(content.decode("utf-8"))
        _require_pattern_lists(document)
        return config_from_json(document)
    except KeyError as error:
        raise ConfigurationError(_CONFIG_PATH, f"the key {error} is missing") from error
    except (ValueError, TypeError, AttributeError) as error:
        raise ConfigurationError(_CONFIG_PATH, str(error)) from error


def _require_pattern_lists(document: object) -> None:
    """Refuse a shape that would classify by accident, such as one string read letter by letter."""
    if not isinstance(document, dict):
        raise ValueError("the document is not a JSON object")
    for key in _PATTERN_KEYS:
        patterns = document[key]
        if not isinstance(patterns, list) or not all(isinstance(item, str) for item in patterns):
            raise ValueError(f'"{key}" is not a list of patterns')
