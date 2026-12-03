"""The warm-stub facility: executable stubs written and exec'd once, then shared by symlink.

Why the facility exists is `core/launchers/conftest.py`'s module docstring. Each conftest that
offers the `warm_executables` fixture builds it with `build_warm_executables`.
"""

from __future__ import annotations

import errno
import hashlib
import os
import re
import signal
import subprocess
import time
from collections.abc import Mapping
from pathlib import Path
from typing import IO, Any

# Variables a warm-up leaves alone: pointing `PATH` at a scratch file would stop the stub finding
# any command, and `HOME` is not a log a stub writes.
_KEPT_VARIABLES = frozenset({"PATH", "HOME"})
_VARIABLE_REFERENCE = re.compile(r"\$\{?([A-Z_][A-Z0-9_]*)")
_WARM_FILE_MODE = 0o555
_ENV_LAUNCHER = "/usr/bin/env"
_HANDOVER_POLL_SECONDS = 0.01
# A stub that holds (`exec sleep …`) never exits on its own; its first exec is long finished by
# the time the handover is over, so this is only how long it is given to exit before it is killed.
_HOLDING_STUB_GRACE_SECONDS = 0.5
# A stub with any other shebang (`#!/bin/sh`) has no `/usr/bin/env` phase to watch, so its first
# exec can only be seen finishing by the process exiting. The suites' such stubs all exit at once;
# this bound only stops a body that does not from holding fixture setup.
_DIRECT_INTERPRETER_EXIT_SECONDS = 30.0
# An `open` mode with any of these characters writes; every other mode only reads.
_WRITE_MODE_CHARACTERS = frozenset("wxa+")


class _ReadOnlyLink(Path):
    """The path `WarmExecutables.link` returns: a `Path` that refuses a write itself.

    The refusal is raised here, not left to the warm file's mode, because root writes through a
    mode of `0o555` and the guarantee must hold whoever runs the suite. Only this path refuses.
    A path derived from it (`resolve()`, `parent`, `/`) is a plain `Path`, so a case that
    resolves the link to read what it points at is not held to the refusal.
    """

    def with_segments(self, *path_segments: str | os.PathLike[str]) -> Path:
        return Path(*path_segments)

    def open(self, mode: str = "r", *arguments: Any, **options: Any) -> IO[Any]:
        if _WRITE_MODE_CHARACTERS.intersection(mode):
            raise self._refusal()
        return super().open(mode, *arguments, **options)

    def write_text(self, *arguments: object, **options: object) -> int:
        raise self._refusal()

    def write_bytes(self, *arguments: object, **options: object) -> int:
        raise self._refusal()

    def _refusal(self) -> PermissionError:
        return PermissionError(errno.EACCES, os.strerror(errno.EACCES), str(self))


class WarmFiles:
    """The filesystem `WarmExecutables` writes each warm file and links each case through."""

    def write_executable(self, path: Path, body: str, mode: int) -> None:
        path.write_text(body)
        path.chmod(mode)

    def symlink(self, destination: Path, target: Path) -> None:
        destination.parent.mkdir(parents=True, exist_ok=True)
        destination.symlink_to(target)


class WarmProcesses:
    """The process `WarmExecutables` starts: a warm file's one exec, leaving nothing running."""

    def run_once(self, path: Path, *, cwd: Path, env: dict[str, str], waits_out_handover: bool,
                 exit_wait_seconds: float) -> None:
        """Exec `path` once, wait out its interpreter handover when asked, and kill what is left.

        The slow part of a first exec is not `Popen` returning: the process then sits as
        `/usr/bin/env bash <file>` until the interpreter takes the file over, and a warm-up that
        killed it there measured no faster than no warm-up at all (246 ms against 257 ms, where
        a file run to completion measured 7 ms). So a run that waits out the handover does that
        first, then lets a stub that exits do so within `exit_wait_seconds`, and kills one that
        holds.
        """
        process = subprocess.Popen(
            [str(path)],
            cwd=str(cwd),
            env=env,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            start_new_session=True,
        )
        if waits_out_handover:
            self._wait_out_interpreter_handover(process)
        try:
            process.wait(timeout=exit_wait_seconds)
        except subprocess.TimeoutExpired:
            pass
        try:
            os.killpg(process.pid, signal.SIGKILL)
        except (ProcessLookupError, PermissionError):
            pass  # the group already exited; macOS reports a finished group as EPERM
        process.wait()

    @staticmethod
    def _wait_out_interpreter_handover(process: subprocess.Popen) -> None:
        while process.poll() is None:
            command = subprocess.run(
                ["ps", "-o", "command=", "-p", str(process.pid)],
                capture_output=True,
                text=True,
            ).stdout.strip()
            if not command.startswith(_ENV_LAUNCHER):
                return
            time.sleep(_HANDOVER_POLL_SECONDS)


class WarmExecutables:
    """Executable stubs that are written and exec'd once, then shared through symlinks.

    One warm file per distinct body, kept in this worker's own directory, so two xdist workers
    never write the same file. A case takes a stub with `link`; it never receives the warm file
    itself. The link it receives refuses a write itself, so that a write through it fails loudly
    instead of changing the stub every later case on the worker sees. The warm file's read-only
    mode is the second fence, for a write that does not go through the returned link.

    It reaches the filesystem, a process and the environment only through what it is handed;
    `build_warm_executables` is where the real ones are built.
    """

    def __init__(self, directory: Path, *, files: WarmFiles, processes: WarmProcesses,
                 environ: Mapping[str, str]) -> None:
        self._directory = directory
        self._scratch = directory / "warm-up.scratch"
        self._files = files
        self._processes = processes
        self._environ = environ
        self._warm: dict[str, Path] = {}

    def over(self, directory: Path) -> WarmExecutables:
        """A facility of its own over `directory`, handed the same collaborators as this one."""
        return WarmExecutables(directory, files=self._files, processes=self._processes,
                               environ=self._environ)

    def link(self, destination: Path, body: str) -> Path:
        """Make `destination` a symlink to the warm file for `body`, and return it as a link that
        refuses a write."""
        self._files.symlink(destination, self._warm_file(body))
        return _ReadOnlyLink(destination)

    def _warm_file(self, body: str) -> Path:
        digest = hashlib.sha256(body.encode("utf-8")).hexdigest()[:16]
        if digest not in self._warm:
            path = self._directory / f"stub-{digest}"
            self._files.write_executable(path, body, _WARM_FILE_MODE)
            self._exec_once(path, body)
            self._warm[digest] = path
        return self._warm[digest]

    def _exec_once(self, path: Path, body: str) -> None:
        """Exec `path` so its first exec happens here, and leave no trace of it in any case.

        A body opening with `/usr/bin/env` has an interpreter handover to wait out before a stub
        that holds is killed (`WarmProcesses.run_once`). A body with another shebang shows no such
        phase, so it is simply run to its exit. Every variable the body references points at a
        scratch file of this worker's own, so anything the stub writes lands there and in no
        case's log.
        """
        env = {
            name: str(self._scratch)
            for name in _VARIABLE_REFERENCE.findall(body)
            if name not in _KEPT_VARIABLES
        }
        env["PATH"] = self._environ["PATH"]
        handover = body.startswith(f"#!{_ENV_LAUNCHER}")
        self._processes.run_once(
            path,
            cwd=self._directory,
            env=env,
            waits_out_handover=handover,
            exit_wait_seconds=(
                _HOLDING_STUB_GRACE_SECONDS if handover else _DIRECT_INTERPRETER_EXIT_SECONDS
            ),
        )


def build_warm_executables(directory: Path) -> WarmExecutables:
    """The composition root: the one place `WarmExecutables`' real collaborators are built."""
    return WarmExecutables(directory, files=WarmFiles(), processes=WarmProcesses(),
                           environ=os.environ)
