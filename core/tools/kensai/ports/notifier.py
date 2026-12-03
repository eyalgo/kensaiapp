"""The notification port — tell the owner something happened, and learn whether it was delivered.

`Notifier` is a plain class, never a structural interface: the real adapter subclasses it, and a
fake satisfies it by subclassing it. It only sends. Nothing here reaches the machine, so a unit
that is handed a notifier starts no process itself.
"""

from __future__ import annotations

__all__ = ["Notifier"]


class Notifier:
    def send(self, message: str) -> bool:
        """Deliver `message`; answer `True` when it was delivered and `False` when it was not.

        The answer is always one of those two values, on every implementer, and a delivery that
        failed is `False`, never an exception the caller has to know the cause of.
        """
        raise NotImplementedError
