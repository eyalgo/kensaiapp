"""The pin a test session makes of the checkout, made without starting git.

Both `_session_pin` fixtures call `make_session_pin`. A session's verdict must not depend on the
machine's `git`, so the pin's listing is read off git's own files by `work_tree_listing`, and the
session pin records no `source_head`: reading `HEAD` without git would mean resolving refs, and a
pin that records none is a state every reader already takes. `pin.make` is not called, because it
lists and reads `HEAD` through git. Where git's files do not settle the listing, every file of the
pinned names is taken, as `pin.make` does for a host that is not a git work tree.
"""

from __future__ import annotations

from pathlib import Path

import pin
from kensai.adapters.tree_reader import DiskTreeReader
from kensai.domain.work_tree_listing import ListingUnavailable, work_tree_listing

__all__ = ["make_session_pin"]


def make_session_pin(host_root: Path, pins_home: Path) -> pin.Pin:
    """A pin of `host_root` under `pins_home`, holding what git would list of the pinned names
    there, or every file of them when git's files do not say. It starts no process.

    This is a wiring function: it builds the collaborators the listing and the pin are handed.
    """
    host_root = Path(host_root).resolve()
    try:
        relpaths = work_tree_listing(host_root, names=pin.PINNED_NAMES, reader=DiskTreeReader())
    except ListingUnavailable:
        relpaths = pin.tree_files(host_root)
    return pin.make_listed(
        host_root,
        pins_home,
        relpaths=relpaths,
        source_head=None,
        files=pin.PinFiles(),
        clock=pin.PinClock(),
    )
