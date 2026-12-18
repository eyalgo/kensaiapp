"""Reads which change a merge subject on `main` sealed.

The seal's merge reads `merge: <key> → main`, then ` — <title>` when the change has one. Every
reader that finds a sealed change by its merge asks here.
"""

from __future__ import annotations

import re

__all__ = ["sealed_key"]

_SEAL_MERGE = re.compile(r"merge: (?P<key>\S+) → main(?: — .*)?", re.DOTALL)


def sealed_key(subject: str) -> str | None:
    """The key of the change whose seal merge has this subject, or None for any other subject."""
    found = _SEAL_MERGE.fullmatch(subject)
    return found["key"] if found else None
