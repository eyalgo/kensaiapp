"""The words that relabel a small change full.

WHY THIS EXISTS: the chain found the relabel commit by these words and wrote the relabelled request
with them, and both sat in a module far over its size budget. They are lifted out unchanged so
that module can shrink before it is edited. The word `small` stays the chain's own: it is handed in.

Pure: it reaches nothing outside what it is handed.
"""

from __future__ import annotations

__version__ = "1.0.0"

# The words the relabel commit's subject carries after the key
# (`senior-engineer: <key> — relabelled full`). A reader finds the commit by the key and these
# words together, nothing else of the subject.
RELABELLED = "relabelled full"
_LANE_LABEL = "**Lane:**"


def relabelled_request(text: str, *, small: str) -> str:
    """`text` with the one `**Lane:**` line's `small` made `full`, the rest of the line and of the
    file as it was, line endings included. Only the first `small` after the label is touched."""
    lines = text.splitlines(keepends=True)
    for position, line in enumerate(lines):
        if line.startswith(_LANE_LABEL):
            start = line.index(small, len(_LANE_LABEL))
            lines[position] = f"{line[:start]}full{line[start + len(small):]}"
            break
    return "".join(lines)


def is_relabel(key: str, subject: str) -> bool:
    """Whether `subject` is the relabel commit of change `key`."""
    return f"{key} — {RELABELLED}" in subject
