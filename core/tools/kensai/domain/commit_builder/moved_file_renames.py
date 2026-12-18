"""moved_file_renames.py — a file the branch moved and grew, listed as the rename git did not pair.

Git pairs a rename only while the two files stay alike. A file moved and then grown past that
point is listed as a deletion and an addition, and the guard would judge the addition as a new
artifact. This reads what the two paths hold (`moved_files`) and lists the pair as a rename.
"""

from __future__ import annotations

from collections.abc import Sequence
from pathlib import Path

from kensai.domain.commit_builder.marker_location import locate_marker
from kensai.domain.commit_builder.marker_observer import GitMarkerObserver
from kensai.domain.commit_builder.moved_files import DeletedFile, moved_files


def _deleted_marked_file(path: str, text: str | None) -> DeletedFile | None:
    """The deleted path as the moved-file rule reads it, or `None` when its text could not be
    read or carried no marker: only a file with a marker has a version identity to keep."""
    if text is None:
        return None
    located = locate_marker(Path(path), read_marker_text=lambda _: text)
    return None if located is None else DeletedFile(text=text, marker_line=located[1])


def with_moved_files_as_renames(
    repo: str,
    ref: str,
    changes: Sequence[tuple[str, str, str | None]],
    *,
    observer: GitMarkerObserver,
) -> list[tuple[str, str, str | None]]:
    """`changes` with each added path that is a moved file (`moved_files`) listed as the rename
    git did not pair. Its deletion stays listed. No text is read unless the listing holds both an
    addition and a deletion."""
    deleted_paths = [path for status, path, _ in changes if status == "D"]
    added_paths = [path for status, path, _ in changes if status == "A"]
    if not deleted_paths or not added_paths:
        return list(changes)
    deleted = {
        path: deleted_file
        for path in deleted_paths
        if (deleted_file := _deleted_marked_file(path, observer.text_at_ref(repo, path, ref)))
        is not None
    }
    added = {
        path: text
        for path in added_paths
        if (text := observer.text_in_tree(repo, path)) is not None
    }
    old_paths = moved_files(deleted, added)
    return [
        ("R", old_paths[path], path) if status == "A" and path in old_paths
        else (status, path, new_path)
        for status, path, new_path in changes
    ]
