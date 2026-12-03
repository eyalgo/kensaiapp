"""The real HTTP adapter — `UrllibHttp` sends one request through the opener it is handed.

It builds no opener, reads no environment or proxy setting, and opens no connection except through
`opener`. A reply the server gives is a `Response` whatever its status, so an `HTTPError`, which
`urllib` raises for a `4xx` or `5xx`, is read as the reply it carries. Only a failure that leaves no
reply becomes `NoResponse`; any other exception reaches the caller as the same object.
"""

from __future__ import annotations

import contextlib
import http.client
import urllib.error
import urllib.request

from kensai.ports.http import Http, NoResponse, Request, Response

__all__ = ["UrllibHttp"]

# `HTTPException` is not an `OSError`, so both are named: either one means no reply arrived.
_NO_REPLY = (OSError, http.client.HTTPException)


class UrllibHttp(Http):
    def __init__(self, *, opener: urllib.request.OpenerDirector) -> None:
        self._opener = opener

    def send(self, request: Request) -> Response:
        outgoing = urllib.request.Request(
            request.url,
            data=request.body,
            headers=dict(request.headers),
            method=request.method,
        )
        try:
            reply = self._opener.open(outgoing, timeout=request.timeout)
        # `HTTPError` subclasses `OSError`, so it is caught first: the server did reply.
        except urllib.error.HTTPError as error:
            reply = error
        except _NO_REPLY as error:
            raise NoResponse(request.url) from error
        # An opener with no handler for the request's scheme returns `None` rather than raising.
        if reply is None:
            raise NoResponse(request.url)
        with contextlib.closing(reply):
            try:
                return Response(status=reply.status, body=reply.read())
            except _NO_REPLY as error:
                raise NoResponse(request.url) from error
