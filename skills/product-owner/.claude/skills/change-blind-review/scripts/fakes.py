"""The test-support module: the one hand-written fake of `review.py`'s file port, written once.

`FakeFiles` satisfies `review.Files` by having its four methods, and inherits nothing. The file
port keeps state, so `testing_doctrine.md` § *Below end-to-end, a test's double is the language's
checked library mock* allows a hand-written fake for it. Its behaviour is held to the real port's
by the contract suite in `test_review.py`, run against both, so a unit test that hands it in relies
on a verified stand-in. The git port has no fake here: a test hands it `unittest.mock`'s checked
mock instead.
"""

from __future__ import annotations

from pathlib import Path


class FakeFiles:
    """Holds the tree as a dictionary of absolute path to exact text, and records every call.

    A path whose value is `None` is a file that is there and cannot be read as UTF-8. A folder is
    any path some file sits under, so the fake holds no empty folder."""

    def __init__(self, tree: dict[Path, str | None]) -> None:
        self.tree = {Path(path): text for path, text in tree.items()}
        self.calls: list[str] = []

    def read_text(self, path: Path) -> str | None:
        self.calls.append("read_text")
        return self.tree.get(path)

    def is_file(self, path: Path) -> bool:
        self.calls.append("is_file")
        return path in self.tree

    def is_dir(self, path: Path) -> bool:
        self.calls.append("is_dir")
        return any(path in known.parents for known in self.tree)

    def entries(self, folder: Path) -> list[Path]:
        self.calls.append("entries")
        return sorted({folder / known.relative_to(folder).parts[0]
                       for known in self.tree if folder in known.parents})
