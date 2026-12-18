"""setup_seed_test_support.py — the hand-written fakes for `setup_seed`'s two ports.

One fake per port that keeps state: `FakeSeedFiles` is a file system, `FakeSeedRepository` is a
repository's `HEAD` and index. Each is verified against its port's contract suite in
`tests/integration/test_setup_seed_on_disk.py`, so a test that hands one in is holding something
the real adapter also does.
"""

from __future__ import annotations

__version__ = "1.0.1"


class FakeSeedFiles:
    """An in-memory tree. `files` maps a path to its text; a folder exists when something lives
    under it. A path in `unreadable` reads as `None`, `write_error` is raised by the next
    writes, and `list_error` by every listing — the three ways the real port can fail."""

    def __init__(self, files: dict[str, str] | None = None):
        self.files = dict(files or {})
        self.unreadable: set[str] = set()
        self.write_error: OSError | None = None
        self.list_error: OSError | None = None
        self.writes: list[str] = []

    def _children(self, path: str) -> list[str]:
        prefix = path.rstrip("/") + "/"
        names = {key[len(prefix):].split("/")[0] for key in self.files if key.startswith(prefix)}
        return sorted(names)

    def list_dir(self, path: str) -> list[str]:
        if self.list_error is not None:
            raise self.list_error
        return self._children(path)

    def is_file(self, path: str) -> bool:
        return path in self.files

    def is_dir(self, path: str) -> bool:
        return bool(self._children(path))

    def read(self, path: str) -> str | None:
        if path in self.unreadable:
            return None
        return self.files.get(path)

    def write(self, path: str, text: str) -> None:
        if self.write_error is not None:
            raise self.write_error
        self.files[path] = text
        self.writes.append(path)


class FakeSeedRepository:
    """A repository's `HEAD` and index, over the same `FakeSeedFiles` the seed is read from.

    `head` maps a repository-relative path to its committed text and `staged` is the index. A
    `commit` of `relative` commits the text now in `files` at `repo/relative`, and is refused
    when anything but `relative` is staged, as the real builder's staged-set guard refuses it.
    `committed_error`, `staged_error` and `refusal` make each call fail the way the real port can:
    git not answering, and a refused commit. Every commit made is kept in `commits`."""

    def __init__(self, files: FakeSeedFiles, head: dict[str, str] | None = None):
        self.files = files
        self.head = dict(head or {})
        self.staged: list[str] = []
        self.committed_error: Exception | None = None
        self.staged_error: Exception | None = None
        self.refusal: str | None = None
        self.commits: list[dict[str, str]] = []

    def committed_text(self, repo: str, relative: str) -> str | None:
        if self.committed_error is not None:
            raise self.committed_error
        return self.head.get(relative)

    def staged_paths(self, repo: str) -> list[str]:
        if self.staged_error is not None:
            raise self.staged_error
        return sorted(self.staged)

    def commit(self, *, repo: str, core_dir: str, relative: str, subject: str, body: str,
               directional: str) -> str | None:
        if self.refusal is not None:
            return self.refusal
        others = [path for path in self.staged if path != relative]
        if others:
            return f"staged paths not declared: {', '.join(others)}"
        self.head[relative] = self.files.read(f"{repo.rstrip('/')}/{relative}") or ""
        self.commits.append({"repo": repo, "core_dir": core_dir, "relative": relative,
                             "subject": subject, "body": body, "directional": directional})
        return None
