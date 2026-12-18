"""What one sealed change counts as: its files, the new ones among them, its lines and its kind."""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass, replace

from kensai.domain.labelled_line import labelled_value
from kensai.ports.git import FileChange

__all__ = [
    "SealedSize", "biggest_first", "files_by_path", "kind_of", "outside_the_records", "sealed_size"]

# The instance's folders that hold its journey and its records. A change's own documents land
# there, so they say how much was written about the change and not how much the change was.
_RECORD_FOLDERS = (
    "system/contexts/", "system/logs/", "system/nemawashi/", "system/projects/", "system/shukuba/")

_NO_KIND = "kind not stated"


@dataclass(frozen=True)
class SealedSize:
    project: str
    key: str
    kind: str
    files: int
    new_files: int
    added: int
    removed: int


def outside_the_records(changes: Iterable[FileChange]) -> list[FileChange]:
    """The changes to the instance's repository that are not to its journey or records folders."""
    return [change for change in changes if not change.path.startswith(_RECORD_FOLDERS)]


def files_by_path(changes: Iterable[FileChange]) -> list[FileChange]:
    """One entry for each path of one repository, its lines summed; new when any merge made it."""
    merged: dict[str, FileChange] = {}
    for change in changes:
        earlier = merged.get(change.path)
        merged[change.path] = change if earlier is None else replace(
            change,
            is_new=earlier.is_new or change.is_new,
            added=earlier.added + change.added,
            removed=earlier.removed + change.removed,
        )
    return list(merged.values())


def sealed_size(project: str, key: str, kind: str, files: list[FileChange]) -> SealedSize:
    return SealedSize(
        project, key, kind,
        files=len(files),
        new_files=sum(file.is_new for file in files),
        added=sum(file.added for file in files),
        removed=sum(file.removed for file in files),
    )


def kind_of(request: str) -> str:
    """The first word of each label a change request carries: its category, behaviour and lane."""
    lines = request.splitlines()
    values = [(labelled_value(lines, f"**{label}:**") or "").split() for label in (
        "Category", "Behaviour", "Lane")]
    category, behaviour, lane = (words[0] if words else "" for words in values)
    stated = [category, behaviour, f"{lane} lane" if lane else ""]
    return ", ".join(word for word in stated if word) or _NO_KIND


def biggest_first(sizes: Iterable[SealedSize]) -> list[SealedSize]:
    """Most files first, then most lines, then by key, so the same changes always list the same."""
    return sorted(sizes, key=lambda size: (-size.files, -size.added - size.removed, size.key))
