"""The nearest instance root at or above a folder.

The walk goes up through the folder's own parents and asks one port, `InstanceRootMarks`, whether
each is an instance root. It reaches the disk through nothing else, and it returns a folder as it
was written, never resolved through a link.
"""

from __future__ import annotations

from pathlib import Path

from kensai_mcp.ports.journey import InstanceRootMarks


def nearest_instance_root(start: Path, marks: InstanceRootMarks) -> Path | None:
    """`start` when it is an instance root, else the first folder above it that is, else None."""
    for folder in (start, *start.parents):
        if marks.is_instance_root(folder):
            return folder
    return None
