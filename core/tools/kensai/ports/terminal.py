"""What a command shows its caller: the text on standard output and the text on standard error.

`Terminal` is a plain class, like the other ports: the real adapter subclasses it and a fake
satisfies it the same way. A unit that is handed a `Terminal` writes to no stream of the machine
itself. Neither call adds a newline: the caller writes the text exactly as it means it to appear.
"""

from __future__ import annotations


class Terminal:
    def out(self, text: str) -> None:
        """Show `text` on standard output exactly as given, flushed, so anything shown after it
        comes after it."""
        raise NotImplementedError

    def err(self, text: str) -> None:
        """Show `text` on standard error exactly as given."""
        raise NotImplementedError
