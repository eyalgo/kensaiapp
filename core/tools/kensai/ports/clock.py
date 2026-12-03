"""The clock port — read the time, and wait for it to pass.

`Clock` is a plain class, never a structural interface: the real adapter subclasses it, and a
fake satisfies it by subclassing it. Nothing here reaches the machine, so a unit that is handed a
clock imports no `time` and calls no `datetime.now`.
"""

from __future__ import annotations

from datetime import datetime

__all__ = ["Clock"]


class Clock:
    def now(self) -> datetime:
        """The current moment, an aware `datetime` at UTC offset zero.

        Never earlier than the previous call's while the machine's clock is not set back.
        """
        raise NotImplementedError

    def sleep(self, seconds: float) -> None:
        """Return once `now()` has moved at least `seconds`.

        `seconds` is a finite, non-negative `int` or `float`; a negative one raises `ValueError`.
        """
        raise NotImplementedError
