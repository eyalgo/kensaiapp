"""Size one touched path at the revision its run saw, counted the way the budget counts.

A path is mapped to a repository, a repository-relative path and a line of work: a change's
branch, or `main`. The revision is the line's newest commit no later than the run's start, or no
later than its end for a file the run created. Everything is read from git, never from a work tree.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
import json
from pathlib import Path, PurePosixPath

from kensai.domain.code_quality.model import Population, QualityConfig, ScopeError
from kensai.domain.code_quality.scope import EXTENSIONS, classify, config_from_json
from kensai.domain.run_sizes.claude_log import RunActivity
from kensai.domain.run_sizes.launches import Launch
from kensai.domain.run_sizes.model import Access, FileSize, NotSized
from kensai.domain.seal_merge import sealed_key
from kensai.ports.git import Git, GitError

_FORMAT = "%H|%P|%cI|%s"
_CONFIG_NAME = "code-quality.json"
_PIN_FOLDERS = ("core", "skills")
_EXTENSIONS = {extension for extensions in EXTENSIONS.values() for extension in extensions}


def counted_lines(content: bytes) -> int:
    """The newline count, plus one when the content does not end in a newline."""
    return content.count(b"\n") + (1 if content and not content.endswith(b"\n") else 0)


@dataclass(frozen=True)
class Roots:
    instance: Path
    pins: Path


@dataclass(frozen=True)
class Sized:
    files: tuple[FileSize, ...]
    uncounted_read: int
    uncounted_changed: int


@dataclass(frozen=True)
class _Commit:
    sha: str
    parents: tuple[str, ...]
    moment: datetime
    subject: str


@dataclass(frozen=True)
class _Line:
    """A line of work, newest commit first, with the commit it started from."""

    commits: tuple[_Commit, ...]
    base: str | None

    def at(self, moment: datetime) -> str | None:
        return next((c.sha for c in self.commits if c.moment <= moment), self.base)


@dataclass(frozen=True)
class _Where:
    repo: Path
    relative: str
    change: str | None


def _moment(text: str) -> datetime:
    parsed = datetime.fromisoformat(text)
    return parsed if parsed.tzinfo else parsed.replace(tzinfo=timezone.utc)


def _parse(rows: list[str]) -> tuple[_Commit, ...]:
    commits = []
    for row in rows:
        sha, parents, moment, subject = row.split("|", 3)
        commits.append(_Commit(sha, tuple(parents.split()), _moment(moment), subject))
    return tuple(commits)


def _under(path: PurePosixPath, root: Path) -> PurePosixPath | None:
    try:
        return path.relative_to(PurePosixPath(root))
    except ValueError:
        return None


class Sizer:
    def __init__(self, git: Git, roots: Roots) -> None:
        self._git = git
        self._roots = roots
        self._main: dict[Path, tuple[_Commit, ...]] = {}
        self._lines: dict[tuple[Path, str | None], _Line | None] = {}
        self._trees: dict[tuple[Path, str], dict] = {}
        self._configs: dict[tuple[Path, str, str], QualityConfig | None] = {}

    def size(self, activity: RunActivity, launch: Launch) -> Sized:
        product = self._product(launch)
        product_dir = self._product_dir(launch)
        files, uncounted = [], {Access.READ: 0, Access.CHANGED: 0}
        for access, paths in ((Access.READ, activity.read), (Access.CHANGED, activity.changed)):
            for path in paths:
                item = self._size_one(path, access, activity, product, product_dir)
                if item is None:
                    uncounted[access] += 1
                else:
                    files.append(item)
        return Sized(tuple(files), uncounted[Access.READ], uncounted[Access.CHANGED])

    def _product(self, launch: Launch) -> Path | None:
        if not launch.product_path:
            return None
        product = Path(launch.product_path)
        return None if _under(PurePosixPath(product), self._roots.instance) is not None else product

    def _product_dir(self, launch: Launch) -> str:
        """The product's folder inside the instance, or an empty string when it is not there."""
        inside = _under(PurePosixPath(launch.product_path or "/"), self._roots.instance)
        return "" if inside is None or str(inside) == "." else str(inside)

    def _where(self, path: str, product: Path | None) -> _Where | None:
        posix = PurePosixPath(path)
        for repo in (self._roots.instance, product):
            if repo is None:
                continue
            inside = _under(posix, repo)
            if inside is None:
                continue
            parts = inside.parts
            if len(parts) > 2 and parts[0] == ".worktrees":
                return _Where(repo, str(PurePosixPath(*parts[2:])), parts[1])
            return _Where(repo, str(inside), None)
        inside = _under(posix, self._roots.pins)
        if inside is not None and len(inside.parts) > 2 and inside.parts[1] in _PIN_FOLDERS:
            return _Where(self._roots.instance, str(PurePosixPath(*inside.parts[1:])), None)
        return None

    def _size_one(self, path: str, access: Access, activity: RunActivity,
                  product: Path | None, product_dir: str) -> FileSize | None:
        if PurePosixPath(path).suffix not in _EXTENSIONS:
            return None
        where = self._where(path, product)
        if where is None:
            return FileSize(path, access, None, None, None, NotSized.OUTSIDE)
        start = self._revision(where, activity.began)
        if start is None:
            return FileSize(where.relative, access, None, None, None, NotSized.NO_REVISION)
        config, folder = self._config(where, start, product_dir)
        if config is None:
            return FileSize(where.relative, access, None, None, None, NotSized.NO_CONFIG)
        try:
            classified = classify(where.relative.removeprefix(folder), config)
        except ScopeError:
            return FileSize(where.relative, access, None, None, None, NotSized.NO_CONFIG)
        if classified is None:
            return None
        language, population = classified
        content = self._content(where, start)
        if content is None:
            end = self._revision(where, activity.ended)
            content = self._content(where, end) if end else None
        if content is None:
            return FileSize(where.relative, access, language, population, None,
                            NotSized.NOT_IN_REVISION)
        return FileSize(where.relative, access, language, population, counted_lines(content), None)

    def _revision(self, where: _Where, moment: str | None) -> str | None:
        if moment is None:
            return None
        line = self._line(where.repo, where.change)
        return line.at(_moment(moment)) if line else None

    def _line(self, repo: Path, change: str | None) -> _Line | None:
        if (repo, change) not in self._lines:
            self._lines[(repo, change)] = self._find_line(repo, change)
        return self._lines[(repo, change)]

    def _main_listing(self, repo: Path) -> tuple[_Commit, ...]:
        if repo not in self._main:
            try:
                self._main[repo] = _parse(self._git.log(repo, "main", format=_FORMAT))
            except GitError:
                self._main[repo] = ()
        return self._main[repo]

    def _find_line(self, repo: Path, change: str | None) -> _Line | None:
        listing = self._main_listing(repo)
        if change is None:
            by_sha = {commit.sha: commit for commit in listing}
            walk, current = [], listing[0] if listing else None
            while current is not None:
                walk.append(current)
                current = by_sha.get(current.parents[0]) if current.parents else None
            return _Line(tuple(walk), None) if walk else None
        try:
            return self._branch_line(repo, self._git.rev_parse(repo, change), "main")
        except GitError:
            pass
        merge = next((c for c in listing if sealed_key(c.subject) == change
                      and len(c.parents) == 2), None)
        return self._branch_line(repo, merge.parents[1], merge.parents[0]) if merge else None

    def _branch_line(self, repo: Path, tip: str, excluded: str) -> _Line | None:
        try:
            commits = _parse(self._git.log(repo, f"{excluded}..{tip}", format=_FORMAT))
        except GitError:
            return None
        base = commits[-1].parents[0] if commits and commits[-1].parents else (
            None if commits else tip)
        return _Line(commits, base)

    def _tree(self, repo: Path, revision: str) -> dict:
        if (repo, revision) not in self._trees:
            self._trees[(repo, revision)] = self._git.tree_listing(repo, revision)
        return self._trees[(repo, revision)]

    def _content(self, where: _Where, revision: str) -> bytes | None:
        entry = self._tree(where.repo, revision).get(where.relative)
        return self._git.blob_bytes(where.repo, entry.object_id) if entry else None

    def _config(self, where: _Where, revision: str,
                product_dir: str) -> tuple[QualityConfig | None, str]:
        """The code-quality configuration that governs the path, with the folder it sits in.

        A path inside the product's folder is governed by the product's own configuration when
        the revision holds one, and is classified by its path inside that folder, as the step
        classifies it; any other path by the repository's, by its repository-relative path.
        """
        tree = self._tree(where.repo, revision)
        folder = f"{product_dir}/" if product_dir and where.repo == self._roots.instance else ""
        if not (folder and where.relative.startswith(folder) and folder + _CONFIG_NAME in tree):
            folder = ""
        key = (where.repo, revision, folder)
        if key not in self._configs:
            entry = tree.get(folder + _CONFIG_NAME)
            self._configs[key] = config_from_json(
                json.loads(self._git.blob_bytes(where.repo, entry.object_id))) if entry else None
        return self._configs[key], folder
