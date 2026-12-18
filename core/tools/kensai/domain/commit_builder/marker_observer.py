"""marker_observer.py — what the branch marker guard learns from the repository and its tree.

Each method composes decisions of this package over the two ports the observer is handed, and
makes no call of its own: git is asked through the shared `Git` port and the disk through
`MarkerFiles`. The guard and the moved-file listing are written against the observer, so this
module imports neither of them.
"""

from __future__ import annotations

from collections.abc import Sequence
from pathlib import Path

from kensai.domain.commit_builder.branch_reads import (
    branch_changes,
    checked_out_branch,
    merge_base,
)
from kensai.domain.commit_builder.copy_check import CopyCheck, check_copy, staged_bytes
from kensai.domain.commit_builder.kensaiapp_paths import is_kensaiapp_path
from kensai.domain.commit_builder.marker_at_ref import (
    blob_at_ref,
    blob_text,
    locate_marker_at_ref,
    resolved_commit,
)
from kensai.domain.commit_builder.marker_location import marker_pair, read_marker_semver
from kensai.ports.git import Git
from kensai.ports.marker_files import MarkerFiles


class GitMarkerObserver:
    """What the branch marker guard learns from the repository and its working tree. A plain
    class: its methods are the port the guard is handed, and each is a decision of this package
    over the `Git` and `MarkerFiles` ports it is built with."""

    def __init__(self, *, git: Git, files: MarkerFiles) -> None:
        self._git = git
        self._files = files

    def current_branch(self, repo: str) -> str | None:
        return checked_out_branch(repo, git=self._git)

    def resolves(self, repo: str, revision: str) -> bool:
        return resolved_commit(repo, revision, git=self._git) is not None

    def merge_base(self, repo: str, base: str) -> str | None:
        return merge_base(repo, base, git=self._git)

    def changes(self, repo: str, ref: str) -> list[tuple[str, str, str | None]]:
        return branch_changes(repo, ref, git=self._git)

    def is_kensaiapp_path(self, repo: str, path: str) -> bool:
        return is_kensaiapp_path(repo, path, git=self._git, files=self._files)

    def marker_at_ref(self, repo: str, path: str, ref: str) -> tuple[str, str] | None:
        return marker_pair(locate_marker_at_ref(repo, path, ref, git=self._git))

    def marker_in_tree(self, repo: str, path: str) -> tuple[str, str] | None:
        return read_marker_semver(Path(repo) / path, read_marker_text=self._files.read_text)

    def text_at_ref(self, repo: str, path: str, ref: str) -> str | None:
        """The text of `<ref>:<path>`, decoded as a file of the working tree is; `None` when the
        path is absent at `ref` or its bytes are not UTF-8."""
        blob = blob_at_ref(repo, path, ref, git=self._git)
        if blob is None:
            return None
        try:
            return blob_text(blob)
        except UnicodeDecodeError:
            return None

    def text_in_tree(self, repo: str, path: str) -> str | None:
        """The text of the working-tree file; `None` when it cannot be read or is not UTF-8."""
        try:
            return self._files.read_text(Path(repo) / path)
        except (OSError, UnicodeDecodeError):
            return None

    def staged_bytes(self, repo: str, path: str) -> bytes | None:
        return staged_bytes(repo, path, git=self._git)

    def copy_check(
        self, file_bytes: bytes, copy_sources: Sequence[tuple[str, str]]
    ) -> tuple[CopyCheck, tuple[str, str] | None]:
        return check_copy(file_bytes, copy_sources, git=self._git)

    def is_file(self, path: Path) -> bool:
        return self._files.is_file(path)
