"""Words the sealed sizes as the plain text a PM run reads."""

from __future__ import annotations

from collections.abc import Sequence

from kensai.domain.sealed_sizes.history import ProjectHistory, Yardstick
from kensai.domain.sealed_sizes.size import SealedSize, biggest_first

__all__ = ["report"]

_NOT_COUNTED = "Files in the instance's journey and records folders are not counted."


def report(yardstick: Yardstick, *, limit: int) -> str:
    """The `limit` biggest changes, then what was left out or could not be read."""
    own, others = yardstick.own, yardstick.others
    if not yardstick.sizes:
        lines = [
            f"There is no sealed change to compare with, in {own.project} or in the rest of the "
            "instance."
        ]
        return _text(
            [*lines, _NOT_COUNTED, *_left_out([own, *others]), *_not_read([own, *others])])
    lines = [] if own.sizes else [_stand_in(own)]
    shown = biggest_first(yardstick.sizes)[:limit]
    lines.append(
        f"The biggest sealed changes of {_whose(yardstick)}, most files first "
        f"({len(shown)} of {len(yardstick.sizes)}):"
    )
    lines += [_row(size, with_project=bool(others)) for size in shown]
    lines.append(_NOT_COUNTED)
    return _text([*lines, *_left_out([own, *others]), *_not_read(others)])


def _text(lines: Sequence[str]) -> str:
    return "".join(f"{line}\n" for line in lines)


def _whose(yardstick: Yardstick) -> str:
    if not yardstick.others:
        return yardstick.own.project
    if yardstick.own.sizes:
        return f"the whole instance, {yardstick.own.project} included"
    return "the instance's other projects"


def _stand_in(own: ProjectHistory) -> str:
    """Why the instance's changes are listed in place of the project's."""
    if own.unread is not None:
        why = f"The sealed changes of {own.project} could not be read ({own.unread})"
    else:
        why = f"{own.project} has no sealed change of its own to compare with"
    return f"{why}, so these are the instance's."


def _row(size: SealedSize, *, with_project: bool) -> str:
    name = f"{size.project}, {size.key}" if with_project else size.key
    files = "1 file" if size.files == 1 else f"{size.files} files"
    lines = f"+{size.added} -{size.removed} lines"
    return f"- {name}: {files}, {size.new_files} new; {lines}; {size.kind}"


def _left_out(histories: Sequence[ProjectHistory]) -> list[str]:
    unmerged = sum(history.unmerged for history in histories)
    records_only = sum(history.records_only for history in histories)
    reasons = []
    if unmerged:
        reasons.append(f"{unmerged} that no merge on main names")
    if records_only:
        reasons.append(f"{records_only} that changed nothing outside those two kinds of folder")
    return [f"Sealed changes left out: {', '.join(reasons)}."] if reasons else []


def _not_read(histories: Sequence[ProjectHistory]) -> list[str]:
    unread = [f"{one.project} ({one.unread})" for one in histories if one.unread is not None]
    return [f"Not read: {'; '.join(unread)}."] if unread else []
