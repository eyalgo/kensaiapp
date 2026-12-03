"""The environment port — read the variables a tool is given, and nothing else.

`Environment` is a plain class, never a structural interface: the real adapter subclasses it, and a
fake satisfies it by subclassing it. It only reads. A variable is never set, deleted or cleared
through it, so a unit that is handed an environment cannot change what another holder of the same
environment sees.
"""

from __future__ import annotations

__all__ = ["Environment"]


class Environment:
    def get(self, name: str) -> str | None:
        """The value of the variable called `name`, exactly as held, or `None` when none is held.

        Names match exactly, character for character, so `"home"` does not find `"HOME"`. A
        variable whose value is the empty string answers `""`, never `None`. An implementer
        raises nothing for a name it does not hold.
        """
        raise NotImplementedError
