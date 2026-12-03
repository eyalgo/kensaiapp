"""How one program ended, as the journey server reports any program it runs.

The ending says how the program ended: with an exit status, by a signal, or not at all because it
could not be started, with the operating system's reason. The ending counts as started only when the
exit status is 0. The two streams are kept apart, and each is decoded as UTF-8, with any byte that
is not UTF-8 replaced by U+FFFD.

The port that returns an ending is `LauncherProcess` in ports.py, and `SubprocessLauncherProcess`
in adapters.py runs the program, directly with no shell, with the server's environment and standard
input from the null device, its two streams going to temporary files so that the call returns when
the program itself exits and waits for nothing it left running. This module knows nothing of moves,
skills or the protocol. It uses Python's standard library alone.
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class LauncherEnding:
    """How one program ended: it exited, a signal ended it, or it could not be started."""

    exit_status: int | None
    signal: int | None
    stdout: str
    stderr: str
    launch_error: str | None

    @property
    def started(self) -> bool:
        return self.exit_status == 0
