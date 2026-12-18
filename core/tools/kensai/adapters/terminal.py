"""The real terminals: `StandardStreams` writes to the two text streams it is handed, and
`FileDescriptors` writes to the process's descriptors 1 and 2 through the write it is handed.

The builder's own messages go to `StandardStreams` over `sys.stdout` and `sys.stderr`. The output
of a git step the builder once let git write straight to the process's descriptors goes to
`FileDescriptors`, so it lands where git itself wrote it, never in a replaced `sys.stdout`.
Neither adapter finds a stream or the write itself, so a test hands in in-memory streams or a
recording write.
"""

from __future__ import annotations

from collections.abc import Callable
from typing import TextIO

from kensai.ports.terminal import Terminal

_STANDARD_OUTPUT = 1
_STANDARD_ERROR = 2


class StandardStreams(Terminal):
    def __init__(self, *, stdout: TextIO, stderr: TextIO) -> None:
        self._stdout = stdout
        self._stderr = stderr

    def out(self, text: str) -> None:
        self._stdout.write(text)
        self._stdout.flush()

    def err(self, text: str) -> None:
        self._stderr.write(text)


class FileDescriptors(Terminal):
    """Handed `write`, which is `os.write` outside a test: it takes a descriptor and bytes and
    returns how many of the bytes it wrote. The text is written as UTF-8, the encoding the process
    runner decoded git's output from."""

    def __init__(self, *, write: Callable[[int, bytes], int]) -> None:
        self._write = write

    def out(self, text: str) -> None:
        self._write_all(_STANDARD_OUTPUT, text)

    def err(self, text: str) -> None:
        self._write_all(_STANDARD_ERROR, text)

    def _write_all(self, descriptor: int, text: str) -> None:
        remaining = memoryview(text.encode("utf-8"))
        while remaining:
            remaining = remaining[self._write(descriptor, remaining) :]
