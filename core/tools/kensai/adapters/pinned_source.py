"""The manifest-backed `PinnedSources` — the one module under `kensai/` that asks `pin`."""

from __future__ import annotations

from pathlib import Path

import pin
from kensai.ports.pinned_source import PinnedSource, PinnedSources

__all__ = ["ManifestPinnedSources"]


class ManifestPinnedSources(PinnedSources):
    """The pin's recorded source, read from the manifest `pin.of_core` finds."""

    def of_core(self, core: Path) -> PinnedSource | None:
        found = pin.of_core(core)
        if found is None:
            return None
        return PinnedSource(host_root=found.source_host_root, head=found.source_head)
