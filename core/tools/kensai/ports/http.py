"""The HTTP port — send one request and learn the one response.

`Http` is a plain class, never a structural interface: the real adapter subclasses it, and a fake
would satisfy it by subclassing it. `Request` and `Response` are the values it trades in, defined
here so that nothing in this module names `http` or `urllib`, and a unit that is handed an `Http`
imports neither.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass

__all__ = ["Http", "NoResponse", "Request", "Response"]


@dataclass(frozen=True)
class Request:
    """What `Http.send` is asked to send. Every field is required; `timeout` is in seconds."""

    method: str
    url: str
    headers: Mapping[str, str]
    body: bytes | None
    timeout: float


@dataclass(frozen=True)
class Response:
    """What `Http.send` answers: the status code the server gave and the whole body."""

    status: int
    body: bytes


class NoResponse(Exception):
    """Raised by an implementer of `Http.send` when no reply arrives."""


class Http:
    def send(self, request: Request) -> Response:
        """Send `request`; answer the reply the server gave.

        Every reply is a `Response`, whatever its status code, `4xx` and `5xx` included. When no
        reply arrives, an implementer raises `NoResponse`, and it never returns `None` or any value
        that is not a `Response`.
        """
        raise NotImplementedError
