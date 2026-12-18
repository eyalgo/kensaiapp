"""Finds the changes a project sealed and sizes each from the merges that landed it on `main`.

A change is sealed when its folder is in its project's `journey/tobiishi/trail/`. What it changed
is read from the merge on `main` whose subject names its key, in the instance's repository and,
where the product has one of its own, in the product's too. Nothing is read from a work tree but
those folders' names, the change requests and the project cards.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from kensai.domain.seal_merge import sealed_key
from kensai.domain.sealed_sizes.size import (
    SealedSize, files_by_path, kind_of, outside_the_records, sealed_size)
from kensai.ports.filesystem import FileSystem
from kensai.ports.git import FileChange, Git, GitError
from kensai.ports.product_home import ProductHome, ProductHomeError

__all__ = ["ProjectHistory", "SealedHistory", "Yardstick"]

_MAIN = "main"
_LOG_FORMAT = "%H|%P|%s"
_PROJECTS = Path("system", "projects")
_CARD = "project.md"
_TRAIL = Path("journey", "tobiishi", "trail")
_REQUEST = "change_request.md"

# For each change key, each of its seal merges and the first parent that merge is read against.
_SealMerges = dict[str, dict[str, str]]


@dataclass(frozen=True)
class ProjectHistory:
    """What a project sealed, as far as it could be read."""

    project: str
    sizes: tuple[SealedSize, ...]
    unmerged: int = 0
    """Sealed changes that no merge on `main` names."""
    records_only: int = 0
    """Sealed changes that changed nothing but the instance's journey and records folders."""
    unread: str | None = None
    """Why nothing the project sealed could be read, or None when it was read."""


@dataclass(frozen=True)
class Yardstick:
    """The sealed changes a project's next change is set beside."""

    own: ProjectHistory
    others: tuple[ProjectHistory, ...]
    """The instance's other projects, when their changes are listed too; otherwise empty."""

    @property
    def sizes(self) -> tuple[SealedSize, ...]:
        return tuple(size for one in (self.own, *self.others) for size in one.sizes)


class SealedHistory:
    def __init__(
        self, *, git: Git, files: FileSystem, product_home: ProductHome, instance: Path
    ) -> None:
        self._git = git
        self._files = files
        self._product_home = product_home
        self._instance = instance
        self._merges: dict[Path, _SealMerges] = {}

    def projects(self) -> list[str]:
        """The instance's projects, by name: each folder that holds a project card."""
        return [
            entry.name for entry in self._entries(self._instance / _PROJECTS)
            if self._files.exists(entry / _CARD)
        ]

    def yardstick(self, project: str, *, whole_instance: bool = False) -> Yardstick:
        """The project's own sizes, and the other projects' too where it has none or on request."""
        own = self.of_project(project)
        if own.sizes and not whole_instance:
            return Yardstick(own, ())
        names = (name for name in self.projects() if name != project)
        return Yardstick(own, tuple(self.of_project(name) for name in names))

    def of_project(self, project: str) -> ProjectHistory:
        folder = self._instance / _PROJECTS / project
        requests = [
            entry / _REQUEST for entry in self._entries(folder / _TRAIL)
            if self._files.exists(entry / _REQUEST)
        ]
        if not requests:
            return ProjectHistory(project, ())
        try:
            return self._sized(project, folder, requests)
        except ProductHomeError as error:
            return ProjectHistory(project, (), unread=str(error))
        except GitError as error:
            return ProjectHistory(project, (), unread=f"git: {error.stderr.strip()}")
        except (OSError, UnicodeDecodeError) as error:
            return ProjectHistory(project, (), unread=str(error))

    def _sized(self, project: str, folder: Path, requests: list[Path]) -> ProjectHistory:
        keys = [request.parent.name for request in requests]
        in_instance = self._landed(self._instance, keys)
        product = self._product_home.repository(self._instance, self._files.read(folder / _CARD))
        in_product = self._landed(product, keys) if product else {}
        sizes, unmerged, records_only = [], 0, 0
        for key, request in zip(keys, requests, strict=True):
            if key not in in_instance and key not in in_product:
                unmerged += 1
                continue
            files = outside_the_records(in_instance.get(key, [])) + in_product.get(key, [])
            if files:
                kind = kind_of(self._files.read(request))
                sizes.append(sealed_size(project, key, kind, files))
            else:
                records_only += 1
        return ProjectHistory(project, tuple(sizes), unmerged, records_only)

    def _landed(self, repo: Path, keys: list[str]) -> dict[str, list[FileChange]]:
        """What each of `keys` that has a seal merge in `repo` changed there."""
        merges = {key: found for key in keys if (found := self._seal_merges(repo).get(key))}
        parents = {merge: parent for found in merges.values() for merge, parent in found.items()}
        changes = self._git.changes_against(repo, parents)
        return {
            key: files_by_path(change for merge in found for change in changes.get(merge, []))
            for key, found in merges.items()
        }

    def _seal_merges(self, repo: Path) -> _SealMerges:
        if repo not in self._merges:
            merges: _SealMerges = {}
            for row in self._git.log(repo, _MAIN, format=_LOG_FORMAT):
                commit, parents, subject = row.split("|", 2)
                key = sealed_key(subject)
                if key is not None and len(parents.split()) == 2:
                    merges.setdefault(key, {})[commit] = parents.split()[0]
            self._merges[repo] = merges
        return self._merges[repo]

    def _entries(self, folder: Path) -> list[Path]:
        return self._files.list(folder) if self._files.exists(folder) else []
