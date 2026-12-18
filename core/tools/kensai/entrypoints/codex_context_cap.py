#!/usr/bin/env python3
"""Best-effort registered Codex hook, with explicit bounded interpreter transitions.

The registered interpreter bootstraps the locked runner; an optional-package interpreter is
tried once only when the locked reader cannot construct telemetry. Modes prevent recursion.
"""
from __future__ import annotations

import json
import os
import re
import sys
from collections.abc import Callable, Mapping
from enum import Enum
from pathlib import Path

_TOOLS = Path(__file__).resolve().parents[2]
if str(_TOOLS) not in sys.path:
    sys.path.insert(0, str(_TOOLS))

from kensai.domain.codex_context_cap import pause_notice, requested_check
from kensai.ports.process_runner import ProcessRunner, Completed
from telemetry_gateway import Telemetry, TelemetryUnavailable, build_telemetry


class Mode(Enum):
    """The only interpreter states; terminal reads cannot dispatch again."""

    BOOTSTRAP = "bootstrap"
    READ = "--read"
    READ_PACKAGE = "--read-package"


def _child_notice(completed: Completed, cap: int) -> str:
    if completed.exit_code or completed.stderr or not completed.stdout:
        return ""
    try:
        envelope = json.loads(completed.stdout)
        context = envelope["hookSpecificOutput"]["additionalContext"]
        match = re.match(r"Context is ([0-9]+) tokens, over the ([0-9]+)-token cap", context)
        if match is None or int(match[2]) != cap:
            return ""
        expected = pause_notice(int(match[1]), cap)
        if expected is not None and envelope == json.loads(expected):
            return expected
    except (ValueError, TypeError, KeyError):
        pass
    return ""


def run(
    stdin: bytes,
    environ: Mapping[str, str],
    *,
    build_telemetry: Callable[[], Telemetry],
    runner: ProcessRunner,
    script: Path,
    locked_runner: Path,
    package_python: Path | None,
    cwd: Path,
    mode: Mode,
) -> str:
    """Run an eligible request with supplied collaborators; unexpected failures reach main."""
    check = requested_check(stdin, environ.get("KENSAIAPP_CONTEXT_CAP", ""))
    if check is None or not isinstance(mode, Mode):
        return ""
    if mode is Mode.BOOTSTRAP:
        argv = [str(locked_runner), str(script), Mode.READ.value]
    else:
        try:
            telemetry = build_telemetry()
        except TelemetryUnavailable:
            if mode is Mode.READ_PACKAGE or package_python is None:
                return ""
            argv = [str(package_python), str(script), Mode.READ_PACKAGE.value]
        else:
            return pause_notice(
                telemetry.codex_context(check.transcript, telemetry.files), check.cap
            ) or ""
    completed = runner.run(argv, cwd=cwd, env=environ, input=stdin.decode("utf-8"))
    return _child_notice(completed, check.cap)


def main(argv: list[str] | None = None) -> int:
    """Best-effort boundary: malformed input, missing tools and read failures stay silent."""
    try:
        args = sys.argv[1:] if argv is None else argv
        mode = Mode.BOOTSTRAP if not args else Mode(args[0])
        if len(args) > 1:
            return 0
        stdin = sys.stdin.buffer.read()
        environ = dict(os.environ)
        if requested_check(stdin, environ.get("KENSAIAPP_CONTEXT_CAP", "")) is None:
            return 0
        from kensai.adapters.process_runner import SubprocessRunner

        package_python = Path.home() / ".kensaiapp/venv/bin/python"
        retry = (
            package_python
            if package_python.is_file() and os.access(package_python, os.X_OK) else None
        )
        output = run(
            stdin, environ, build_telemetry=build_telemetry, runner=SubprocessRunner(),
            script=Path(__file__).resolve(), locked_runner=_TOOLS / "locked_python.sh",
            package_python=retry, cwd=Path.cwd(), mode=mode,
        )
        if output:
            sys.stdout.write(output)
    except Exception:
        pass
    return 0


if __name__ == "__main__":
    sys.exit(main())
