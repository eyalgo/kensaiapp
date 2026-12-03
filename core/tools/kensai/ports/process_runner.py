"""The process port — start a child process and wait for it, or start one and hold a handle.

`ProcessRunner.run` runs a child to its end and returns what it wrote, decoded;
`ProcessRunner.run_bytes` does the same and returns standard output undecoded.
`ProcessRunner.spawn` starts a child and returns a `Handle` to it at once. Both are plain
classes, never a structural interface: the real adapter subclasses them, and a fake satisfies one
by subclassing it.

Nothing here reaches the machine, so a unit that is handed a runner imports no `subprocess`.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path

__all__ = ["Completed", "CompletedBytes", "Handle", "ProcessRunner"]


@dataclass(frozen=True)
class Completed:
    """What `ProcessRunner.run` returns once the child has ended."""

    exit_code: int
    stdout: str
    stderr: str


@dataclass(frozen=True)
class CompletedBytes:
    """What `ProcessRunner.run_bytes` returns: standard output is the exact bytes written."""

    exit_code: int
    stdout: bytes
    stderr: str


class Handle:
    """A started child. `pid` reads the same value on every read, whatever the subclass does."""

    def __init__(self, pid: int) -> None:
        self._pid = pid

    @property
    def pid(self) -> int:
        return self._pid

    def wait(self) -> int:
        """Block until the child has ended; return its code, `-N` when signal N ended it."""
        raise NotImplementedError

    def signal(self, sig: int) -> None:
        """Send `sig` to the child alone. Nothing happens once `wait()` has returned."""
        raise NotImplementedError

    def alive(self) -> bool:
        raise NotImplementedError


class ProcessRunner:
    def run(self, argv: list[str], *, cwd: Path, env: Mapping[str, str], input: str) -> Completed:
        """Run `argv` with `input` on standard input to its end; return its code and outputs."""
        raise NotImplementedError

    def run_bytes(
        self, argv: list[str], *, cwd: Path, env: Mapping[str, str], input: str
    ) -> CompletedBytes:
        """As `run`, but standard output is returned as the exact bytes the child wrote.

        Standard error is decoded as `run` decodes it.
        """
        raise NotImplementedError

    def spawn(
        self,
        argv: list[str],
        *,
        cwd: Path,
        env: Mapping[str, str],
        log: Path,
        new_session: bool,
    ) -> Handle:
        """Start `argv` and return at once; both outputs are appended to `log`."""
        raise NotImplementedError
