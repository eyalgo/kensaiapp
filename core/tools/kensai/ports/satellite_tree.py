"""The satellite tree port — what the satellites checker reads off the machine.

`SatelliteTree` is a plain class: the real adapter subclasses it. Every path is absolute.
"""

from __future__ import annotations

from pathlib import Path

__all__ = ["SatelliteTree"]


class SatelliteTree:
    def is_link(self, path: Path) -> bool:
        """A link is at `path`. The link is never followed."""
        raise NotImplementedError

    def is_directory(self, path: Path) -> bool:
        """A directory is at `path`, a link to one included."""
        raise NotImplementedError

    def is_file(self, path: Path) -> bool:
        """A regular file is at `path`, a link to one included."""
        raise NotImplementedError

    def is_present(self, path: Path) -> bool:
        """Anything is at `path`. A link counts and is never followed."""
        raise NotImplementedError

    def names(self, directory: Path) -> list[str]:
        """The names directly inside `directory`, dot-names included, in no stated order."""
        raise NotImplementedError

    def read_text(self, path: Path) -> str:
        """The file's text as UTF-8."""
        raise NotImplementedError

    def resolved(self, path: Path) -> Path:
        """`path` with every link followed."""
        raise NotImplementedError

    def home_expanded(self, path_text: str) -> Path:
        """The path `path_text` names, a leading `~` read as the home folder."""
        raise NotImplementedError
