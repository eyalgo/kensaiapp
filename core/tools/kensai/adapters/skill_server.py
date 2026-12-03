"""The real skill server — the journey server started as a child process and spoken to line by
line.

`start_skill_server` refuses a start file that is not there. It starts the server's command with
`KENSAIAPP_SEAT` left out of the environment, so the seat stamp of the run that starts it never
empties the listing. `LineSkillServer` sends one JSON line per request, each with its own id, and
waits for the reply with that id for at most `limit_seconds`, `REQUEST_LIMIT_SECONDS` unless it is
handed another. A reader thread feeds it the server's lines. The server's standard error is read
apart, so a server that writes much there never blocks, and its last line can be quoted when the
server closes its output early. `close` closes the server's standard input, waits a bounded time
for it to exit, and kills it if it has not.
"""

from __future__ import annotations

import json
import queue
import subprocess
import threading
from collections import deque
from collections.abc import Mapping, Sequence
from contextlib import suppress
from pathlib import Path
from typing import TextIO

from kensai.ports.skill_server import SkillServer, SkillServerError
from seat import SEAT_VARIABLE

__all__ = ["REQUEST_LIMIT_SECONDS", "LineSkillServer", "start_skill_server"]

REQUEST_LIMIT_SECONDS = 60

# How long `close` waits at each step for a child to go, and for a thread to finish reading it.
_EXIT_WAIT_SECONDS = 10
# What the reader puts on the queue once the server's output has ended.
_END_OF_OUTPUT = None


class LineSkillServer(SkillServer):
    """A skill server spoken to over two text streams, one JSON-RPC message per line."""

    def __init__(self, from_server: TextIO, to_server: TextIO, limit_seconds: float) -> None:
        self._to_server = to_server
        self._limit_seconds = limit_seconds
        self._last_id = 0
        # Lines the server wrote, the end of its output, and each request's expiry marker, in the
        # order they happened.
        self._replies: queue.Queue[object] = queue.Queue()
        self._reader = threading.Thread(target=self._read_replies, args=(from_server,), daemon=True)
        self._reader.start()

    def request(self, method: str, params: dict) -> dict:
        self._last_id += 1
        message = {"jsonrpc": "2.0", "id": self._last_id, "method": method, "params": params}
        asked = _named(method, params)
        try:
            self._to_server.write(json.dumps(message) + "\n")
            self._to_server.flush()
        except (OSError, ValueError):
            raise self._closed_before(asked) from None
        # One expiry for the whole request, rather than a limit on each line waited for, so lines
        # answering something else never extend it.
        expired = object()
        timer = threading.Timer(self._limit_seconds, self._replies.put, args=(expired,))
        timer.daemon = True
        timer.start()
        try:
            return self._result(asked, self._last_id, expired)
        finally:
            timer.cancel()

    def close(self) -> None:
        # A server that already went breaks the pipe when the stream flushes on closing.
        with suppress(OSError):
            self._to_server.close()

    def _result(self, asked: str, request_id: int, expired: object) -> dict:
        while True:
            line = self._replies.get()
            if line is expired:
                raise SkillServerError(
                    f"the journey server did not answer {asked} within "
                    f"{self._limit_seconds:g} seconds"
                )
            if line is _END_OF_OUTPUT:
                # Left for the next request, which finds the same end.
                self._replies.put(_END_OF_OUTPUT)
                raise self._closed_before(asked)
            # An earlier request's expiry marker, which fired as its reply arrived.
            if not isinstance(line, str):
                continue
            reply = _json_object(asked, line)
            if reply.get("id") == request_id:
                return _result_of(asked, reply)

    def _read_replies(self, from_server: TextIO) -> None:
        try:
            for line in from_server:
                self._replies.put(line)
        # A stream that can no longer be read has ended as far as a request can tell.
        except (OSError, ValueError):
            pass
        finally:
            self._replies.put(_END_OF_OUTPUT)

    def _closed_before(self, asked: str) -> SkillServerError:
        last_line = self._last_error_line()
        ending = (
            "wrote nothing to standard error"
            if last_line is None
            else f"its last line on standard error was: {last_line}"
        )
        return SkillServerError(
            f"the journey server closed its output before it answered {asked}, and {ending}"
        )

    def _last_error_line(self) -> str | None:
        """The last line the server wrote to standard error. Bare streams carry none."""
        return None


class _ChildSkillServer(LineSkillServer):
    """The skill server over a child process's pipes, which `close` also ends."""

    def __init__(self, process: subprocess.Popen[str], limit_seconds: float) -> None:
        super().__init__(process.stdout, process.stdin, limit_seconds)
        self._process = process
        self._error_lines: deque[str] = deque(maxlen=1)
        self._error_reader = threading.Thread(target=self._read_errors, daemon=True)
        self._error_reader.start()

    def close(self) -> None:
        super().close()
        self._end_process()
        for reader, stream in (
            (self._reader, self._process.stdout),
            (self._error_reader, self._process.stderr),
        ):
            reader.join(timeout=_EXIT_WAIT_SECONDS)
            # Closing a stream another thread is still reading would wait on that thread's read.
            if not reader.is_alive():
                stream.close()

    def _end_process(self) -> None:
        # The command may be a runner that starts the server as its own child. It passes a
        # termination on, and cannot pass a kill on, so the child is asked to terminate first.
        for end in (self._process.terminate, self._process.kill):
            try:
                self._process.wait(timeout=_EXIT_WAIT_SECONDS)
                return
            except subprocess.TimeoutExpired:
                end()
        self._process.wait()

    def _read_errors(self) -> None:
        for line in self._process.stderr:
            words = " ".join(line.split())
            if words:
                self._error_lines.append(words)

    def _last_error_line(self) -> str | None:
        # The end of the output can arrive before the last error line has been read.
        self._error_reader.join(timeout=self._limit_seconds)
        return self._error_lines[-1] if self._error_lines else None


def start_skill_server(
    command: Sequence[str],
    cwd: Path,
    environ: Mapping[str, str],
    limit_seconds: float = REQUEST_LIMIT_SECONDS,
) -> LineSkillServer:
    """Start `command`, whose second element is the server's start file, in `cwd` with `environ`
    less the seat stamp, and answer the skill server over its pipes. Raises `SkillServerError`.
    """
    start_file = command[1]
    if not (cwd / start_file).is_file():
        raise SkillServerError(f"the journey server's start file is not at {start_file}")
    try:
        process = subprocess.Popen(
            list(command),
            cwd=cwd,
            env={name: value for name, value in environ.items() if name != SEAT_VARIABLE},
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            # The server writes UTF-8 whatever the locale. A byte that is not UTF-8 is replaced,
            # so it fails the file's digest or the line's parse and never ends a reader.
            encoding="utf-8",
            errors="replace",
        )
    # A command the system cannot run has no published line, so the system's words say why.
    except (OSError, ValueError) as error:
        raise SkillServerError(str(error)) from error
    return _ChildSkillServer(process, limit_seconds)


def _named(method: str, params: dict) -> str:
    """The request as a failure names it: the method, and the file a read asks for."""
    uri = params.get("uri")
    return f"{method} {uri}" if isinstance(uri, str) else method


def _json_object(asked: str, line: str) -> dict:
    try:
        reply = json.loads(line)
    # `RecursionError` is the parser's answer to a line nested deeper than it can read.
    except (ValueError, RecursionError):
        reply = None
    if not isinstance(reply, dict):
        raise SkillServerError(
            f"the journey server answered {asked} with a line that is not a JSON object"
        )
    return reply


def _result_of(asked: str, reply: dict) -> dict:
    if "error" in reply:
        error = reply["error"]
        message = error.get("message") if isinstance(error, dict) else None
        said = message if isinstance(message, str) else json.dumps(error)
        raise SkillServerError(f"the journey server refused {asked}: {' '.join(said.split())}")
    result = reply.get("result")
    if not isinstance(result, dict):
        raise SkillServerError(
            f"the journey server answered {asked} with a reply that holds no result object"
        )
    return result
