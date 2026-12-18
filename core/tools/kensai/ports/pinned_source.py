"""The pinned-source port — where a pinned core was copied from.

`PinnedSources` is a plain class: the real adapter subclasses it. A refusal the adapter's
source raises goes out unchanged.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

__all__ = ["PinnedSource", "PinnedSources"]


@dataclass(frozen=True)
class PinnedSource:
    """The host a pin was copied from and the commit it recorded there.

    `head` is None when the pin records no commit.
    """

    host_root: Path
    head: str | None


class PinnedSources:
    def of_core(self, core: Path) -> PinnedSource | None:
        """The source of the pin that holds `core`, or None when `core` is in no pin."""
        raise NotImplementedError
