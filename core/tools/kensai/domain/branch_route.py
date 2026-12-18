"""Decide whether a branch the commit checks refuse goes back to the developer.

The walk judges its change branch at two points, and each has one repair: a first refusal there
sends the walk back to the developer, and a refusal at a point whose repair is spent halts it. The
chain asks the checks and acts; the decision and its words are here.
"""
from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from enum import Enum

__version__ = "1.0.0"


class Point(str, Enum):
    """Where a walk judges its branch; the value is written on the walk's state."""

    CODE_QUALITY = "code-quality"
    CLOSE = "close"


class Move(Enum):
    GO_ON = "go-on"
    ROUTE = "route"
    HALT = "halt"


@dataclass(frozen=True)
class Decision:
    """`words` is the history line of a route, the reason of a halt, and empty otherwise."""

    move: Move
    words: str = ""


_ROUTE = "{found} found the branch refused — {lines} — running implementation again"
_AFTER_SEAL = "seal ended without sealing, and "
_REFUSED = "branch-refused — {lines}"
_UNAVAILABLE = "branch-check-unavailable — {message}"


def decide(lines: Sequence[str], *, point: Point, spent: bool,
           after_seal: bool = False) -> Decision:
    """What the walk does with the refusal `lines` the checks gave at `point`.

    `spent` says the point's one repair is used; `after_seal` that a seal run ended without
    sealing, which is judged at the close's point.
    """
    if not lines:
        return Decision(Move.GO_ON)
    joined = " ".join(lines)
    if spent:
        return Decision(Move.HALT, _REFUSED.format(lines=joined))
    found = f"{_AFTER_SEAL if after_seal else ''}{point.value}"
    return Decision(Move.ROUTE, _ROUTE.format(found=found, lines=joined))


def unavailable(message: str) -> str:
    """The halt reason when the checks cannot read the branch."""
    return _UNAVAILABLE.format(message=message)
