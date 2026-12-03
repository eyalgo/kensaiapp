#!/usr/bin/env python3
"""Say whether this run holds a seat, by the stamp its launcher wrote — never by judgment.

A skill limited to one seat runs `seat.py <seat>` as its posture gate; one that a second seat may
also run, as the PM's park runs the Scrum Master's station close, names both. The agent runner stamps
the seat a launched run holds (`agent_run.SEAT_VARIABLE`) into the environment of every command
that run starts, so a launched run's seat is a fact this program reads rather than a question the
model answers.

Exit codes, one line on stdout each:

- 0 — `seat: <seat> — stamped by the launcher; the posture gate passes`
- 1 — `seat: launched as <other>, not <seat>[ or <seat>…] — halt: the posture is wrong`
- 2 — `seat: none stamped — not a launched run; judge the posture by the session`. A session the
  owner opened, or a subagent it started, carries no stamp; its gate is the skill's own words.
- 64 — a usage error.
"""

from __future__ import annotations

import os
import sys
from collections.abc import Mapping, Sequence

__version__ = "1.0.0"

SEAT_VARIABLE = "KENSAIAPP_SEAT"

PASSES, WRONG_SEAT, NOT_STAMPED, USAGE = 0, 1, 2, 64


def verdict(wanted: Sequence[str], environ: Mapping[str, str]) -> tuple[int, str]:
    """The exit code and the line for a gate that any seat in `wanted` passes, read off `environ`."""
    stamped = environ.get(SEAT_VARIABLE, "").strip()
    if not stamped:
        return NOT_STAMPED, (
            "seat: none stamped — not a launched run; judge the posture by the session"
        )
    if stamped in wanted:
        return PASSES, f"seat: {stamped} — stamped by the launcher; the posture gate passes"
    return WRONG_SEAT, (
        f"seat: launched as {stamped}, not {' or '.join(wanted)} — halt: the posture is wrong"
    )


def main(argv: Sequence[str] | None = None, environ: Mapping[str, str] | None = None) -> int:
    args = [arg.strip() for arg in (sys.argv[1:] if argv is None else argv)]
    if not args or not all(args):
        print("usage: seat.py <seat> [<seat> ...]", file=sys.stderr)
        return USAGE
    code, line = verdict(args, os.environ if environ is None else environ)
    print(line)
    return code


if __name__ == "__main__":
    raise SystemExit(main())
