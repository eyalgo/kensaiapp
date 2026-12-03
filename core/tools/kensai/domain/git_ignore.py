"""Git's ignore rules, as `git help gitignore` states them, in plain Python.

One `IgnoreRules` holds one ignore file's patterns, and `is_ignored` puts several in their order of
precedence. A path is relative to the work tree's top, with `/` between its parts. Nothing here
reads a file: the caller hands the text in.

Two choices lean one way on purpose, toward ignoring less, because the caller lists what is not
ignored and a file left out is worse than a file taken along. A negation is matched ignoring case,
as git matches it where `core.ignorecase` is on, and a positive pattern case-sensitively. A pattern
that cannot be turned into a matcher exactly raises, rather than being skipped.
"""

from __future__ import annotations

import re
from collections.abc import Sequence
from dataclasses import dataclass

__all__ = ["IgnoreRules", "UntranslatablePattern", "is_ignored"]

_BYTE_ORDER_MARK = "﻿"
_ANY_FOLDERS = "(?:.*/)?"


class UntranslatablePattern(Exception):
    """A pattern this module cannot turn into a matcher."""


@dataclass(frozen=True)
class _Pattern:
    matcher: re.Pattern[str]
    negated: bool
    directory_only: bool
    # An anchored pattern matches the whole path below its file's folder, and any other matches
    # the path's last part at any depth.
    anchored: bool


@dataclass(frozen=True)
class IgnoreRules:
    """The patterns of one ignore file, and the folder they apply below."""

    base: str
    patterns: tuple[_Pattern, ...]

    @classmethod
    def parse(cls, text: str, *, base: str) -> IgnoreRules:
        """The rules `text` states. `base` is the ignore file's folder relative to the top, and
        `""` for the top and for `info/exclude`. Raises `UntranslatablePattern`.
        """
        lines = text.removeprefix(_BYTE_ORDER_MARK).split("\n")
        parsed = (_parse_line(line.removesuffix("\r")) for line in lines)
        return cls(base, tuple(pattern for pattern in parsed if pattern is not None))

    def decide(self, relpath: str, *, is_directory: bool) -> bool | None:
        """`True` when the last pattern matching `relpath` ignores it, `False` when that pattern is
        a negation, and `None` when no pattern here matches.
        """
        prefix = f"{self.base}/" if self.base else ""
        if not relpath.startswith(prefix):
            return None
        below = relpath[len(prefix) :]
        name = below.rpartition("/")[2]
        for pattern in reversed(self.patterns):
            if pattern.directory_only and not is_directory:
                continue
            if pattern.matcher.fullmatch(below if pattern.anchored else name):
                return not pattern.negated
        return None


def is_ignored(relpath: str, *, is_directory: bool, rules: Sequence[IgnoreRules]) -> bool:
    """Whether `relpath` is ignored. `rules` runs from lowest precedence to highest, and the
    highest one with an answer decides.
    """
    for each in reversed(rules):
        answer = each.decide(relpath, is_directory=is_directory)
        if answer is not None:
            return answer
    return False


def _parse_line(line: str) -> _Pattern | None:
    """The pattern on one line, or `None` for a line that holds none."""
    if line.startswith("#"):
        return None
    line = _without_trailing_spaces(line)
    negated = line.startswith("!")
    body = line.removeprefix("!")
    directory_only = body.endswith("/")
    body = body.removesuffix("/")
    anchored = "/" in body
    body = body.removeprefix("/")
    if not body:
        return None
    flags = re.DOTALL | (re.IGNORECASE if negated else 0)
    matcher = re.compile(_expression(body), flags)
    return _Pattern(matcher, negated, directory_only, anchored)


def _without_trailing_spaces(line: str) -> str:
    """`line` without its unescaped trailing spaces."""
    end = 0
    position = 0
    while position < len(line):
        if line[position] == "\\":
            position += 2
            end = position
            continue
        position += 1
        if line[position - 1] != " ":
            end = position
    return line[:end]


def _expression(body: str) -> str:
    """The regular expression that matches exactly what the pattern `body` matches."""
    parts: list[str] = []
    position = 0
    while position < len(body):
        character = body[position]
        if character == "*":
            part, position = _stars(body, position)
        elif character == "?":
            part, position = "[^/]", position + 1
        elif character == "[":
            part, position = _class(body, position)
        else:
            literal, position = _literal(body, position)
            part = re.escape(literal)
        parts.append(part)
    return "".join(parts)


def _stars(body: str, start: int) -> tuple[str, int]:
    """The expression for the run of asterisks at `start`, and the position after what it takes.

    Two or more that make up a whole part of the path cross folders; any other run is one `*`, as
    the documentation has it. Git itself also lets such a run cross folders when only plain text
    precedes it, as in `x/a**`, so there this ignores less than git does.
    """
    end = start
    while end < len(body) and body[end] == "*":
        end += 1
    opens_a_part = start == 0 or body[start - 1] == "/"
    if end - start >= 2 and opens_a_part:
        if end == len(body):
            # A trailing `/**` is everything inside the folder, and never the folder itself.
            return (".+" if start else ".*"), end
        if body[end] == "/":
            return _ANY_FOLDERS, end + 1
    return "[^/]*", end


def _class(body: str, start: int) -> tuple[str, int]:
    """The expression for the bracket class opening at `start`, and the position after it."""
    position = start + 1
    negated = body[position : position + 1] in ("!", "^")
    if negated:
        position += 1
    members: list[str] = []
    # A `]` that comes first is a member and does not close the class.
    while position < len(body) and (body[position] != "]" or not members):
        if body.startswith("[:", position):
            raise UntranslatablePattern(f"{body!r} holds a named character class")
        low, position = _literal(body, position)
        if body[position : position + 1] == "-" and body[position + 1 : position + 2] not in (
            "",
            "]",
        ):
            high, position = _literal(body, position + 1)
            if high < low:
                raise UntranslatablePattern(f"{body!r} holds the reversed range {low}-{high}")
            members.append(f"{re.escape(low)}-{re.escape(high)}")
        else:
            members.append(re.escape(low))
    if position >= len(body):
        raise UntranslatablePattern(f"{body!r} opens a class it never closes")
    # No class matches the separator, a negated one or a range around it included.
    return f"(?!/)[{'^' if negated else ''}{''.join(members)}]", position + 1


def _literal(body: str, position: int) -> tuple[str, int]:
    """The one character at `position`, a backslash escaping the next, and the position after."""
    if body[position] == "\\":
        position += 1
        if position >= len(body):
            raise UntranslatablePattern(f"{body!r} ends in a lone backslash")
    return body[position], position + 1
