"""Git's ``--name-status -z`` listing read into change records.

Pure: it is handed the listing's text and reaches nothing.
"""

from __future__ import annotations


def parse_name_status(output: str) -> list[tuple[str, str, str | None]] | None:
    """The ``(status, old_path, new_path)`` records of a ``--name-status -z`` listing, rename
    identity preserved, or ``None`` when the listing ends inside a record."""
    fields = output.split("\0")
    changes: list[tuple[str, str, str | None]] = []
    index = 0
    while index < len(fields) and fields[index]:
        status = fields[index]
        index += 1
        if status.startswith(("R", "C")):
            if index + 1 >= len(fields):
                return None
            changes.append((status, fields[index], fields[index + 1]))
            index += 2
        else:
            if index >= len(fields):
                return None
            changes.append((status, fields[index], None))
            index += 1
    return changes
