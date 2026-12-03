"""A Model Context Protocol server over stdio, for any set of tools handed to it.

It reads one JSON-RPC 2.0 message per line from its input and writes each answer as one line to
its output. It answers initialize, server/discover, ping, tools/list and tools/call, and it sends
no reply to a notification. Handed a skill catalogue, it also declares the resources capability
and the skills extension, `io.modelcontextprotocol/skills`, and answers skills/list, skills/get,
resources/read and resources/list from the catalogue. server/discover is the 2026-07-28
revision's opening request, which a client sends in place of initialize, and the skills extension
is declared there. In initialize it answers with the client's protocol version when it supports that
version, and with the newest version it supports otherwise, and it hands back the instructions it
was given, which tell a session when to use the server.

It knows nothing of what its tools do. A tool is a name, a description, an input schema, an
optional output schema, optional annotations and a handler, and a new tool is added by handing it
in. A tool may refuse a call, and the refusal is returned as the call's result, marked as an error.

A request it cannot answer gets a JSON-RPC error, and the server goes on reading. Nothing but
protocol messages is ever written to its output. Any diagnostic goes to standard error.

It uses Python's standard library alone.
"""

from __future__ import annotations

import json
from collections.abc import Callable
from dataclasses import dataclass
from typing import TextIO

from kensai_mcp.domain.journey.skill_serving import SkillCatalogue, UnknownSkillUri

SUPPORTED_PROTOCOL_VERSIONS = (
    "2024-11-05",
    "2025-03-26",
    "2025-06-18",
    "2025-11-25",
    "2026-07-28",
)
SKILLS_EXTENSION = "io.modelcontextprotocol/skills"
# How long a client may keep a listing or a file before asking again, in milliseconds.
CACHE_TTL_MS = 300000

_PARSE_ERROR = -32700
_INVALID_REQUEST = -32600
_METHOD_NOT_FOUND = -32601
_INVALID_PARAMS = -32602
_INTERNAL_ERROR = -32603

_NOT_JSON = (
    "The line received is not JSON, so no request could be read from it. "
    "Send each request as one JSON object on one line."
)
_NOT_A_REQUEST = (
    "The message is not one JSON-RPC request object. Send one request object per line. "
    "A batch array is not accepted."
)
_UNKNOWN_METHOD = (
    "The server does not answer the method '{method}'. "
    "It answers initialize, server/discover, ping, tools/list and tools/call, and skills/list, "
    "skills/get, resources/read and resources/list when it serves skills."
)
_PARAMS_NOT_AN_OBJECT = (
    "The request's params are not a JSON object. Send params as an object, or leave them out."
)
_ARGUMENTS_NOT_AN_OBJECT = "The call's arguments are not a JSON object."
_NO_TOOL_NAME = (
    "The call does not name a tool. Give the tool's name as a string in params.name, "
    "from the list tools/list returns."
)
_UNKNOWN_TOOL = (
    "There is no tool named '{name}'. Call tools/list to see the tools this server holds."
)
_NO_URI = "The request does not name a file. Give its URI as a string in params.uri."
_UNKNOWN_SKILL_URI = (
    "No served skill file has the URI '{uri}'. Call skills/list to see the skills and files this "
    "server serves."
)
_SKILL_READ_FAILED = (
    "A skill file could not be read, so {method} has no result. The server is still answering."
)
_SKILL_METHODS = ("skills/list", "skills/get", "resources/read", "resources/list")
# The fields the 2026-07-28 revision asks of a complete, cacheable result.
_CACHED = {"resultType": "complete", "ttlMs": CACHE_TTL_MS, "cacheScope": "public"}
_TOOL_FAILED = (
    "The tool '{name}' failed with an unexpected error, so the call has no result. "
    "The server is still answering, and the next request can be sent."
)


@dataclass(frozen=True)
class ToolResult:
    """What a tool's handler returns: a data result, or a refusal marked as an error."""

    structured: dict | None = None
    message: str | None = None

    @classmethod
    def data(cls, structured: dict) -> ToolResult:
        return cls(structured=structured)

    @classmethod
    def refusal(cls, message: str) -> ToolResult:
        return cls(message=message)

    @property
    def is_error(self) -> bool:
        return self.message is not None


@dataclass(frozen=True)
class Tool:
    name: str
    description: str
    input_schema: dict
    output_schema: dict | None
    annotations: dict | None
    handler: Callable[[dict], ToolResult]


class _ProtocolError(Exception):
    """A JSON-RPC error to answer a request with."""

    def __init__(self, code: int, message: str) -> None:
        super().__init__(message)
        self.code = code
        self.message = message


class StdioServer:
    """Serves a set of tools over one JSON-RPC message per line; it constructs nothing."""

    def __init__(
        self,
        *,
        incoming: TextIO,
        outgoing: TextIO,
        diagnostics: TextIO,
        tools: list[Tool],
        server_name: str,
        server_version: str,
        instructions: str,
        skills: SkillCatalogue | None = None,
    ) -> None:
        self._incoming = incoming
        self._outgoing = outgoing
        self._diagnostics = diagnostics
        self._tools = {tool.name: tool for tool in tools}
        self._server_name = server_name
        self._server_version = server_version
        self._instructions = instructions
        self._skills = skills

    def serve(self) -> None:
        """Answer each line of the input until it ends, then return."""
        for raw_line in self._incoming:
            line = raw_line.strip()
            if not line:
                continue
            reply = self._reply_to(line)
            if reply is not None:
                self._outgoing.write(json.dumps(reply) + "\n")
                self._outgoing.flush()

    def _reply_to(self, line: str) -> dict | None:
        try:
            message = json.loads(line)
        except (json.JSONDecodeError, RecursionError):
            # RecursionError is the parser's answer to a line nested deeper than it can read.
            return _error_reply(None, _PARSE_ERROR, _NOT_JSON)
        if not isinstance(message, dict):
            return _error_reply(None, _INVALID_REQUEST, _NOT_A_REQUEST)
        request_id = message.get("id")
        method = message.get("method")
        if not isinstance(method, str):
            return _error_reply(request_id, _INVALID_REQUEST, _NOT_A_REQUEST)
        if "id" not in message:
            return None
        try:
            return {"jsonrpc": "2.0", "id": request_id, "result": self._answer(method, message)}
        except _ProtocolError as error:
            return _error_reply(request_id, error.code, error.message)

    def _answer(self, method: str, message: dict) -> dict:
        params = message.get("params", {})
        if not isinstance(params, dict):
            raise _ProtocolError(_INVALID_PARAMS, _PARAMS_NOT_AN_OBJECT)
        if method == "initialize":
            return self._initialize(params)
        if method == "server/discover":
            return self._discover()
        if self._skills is not None and method in _SKILL_METHODS:
            return self._skill_answer(self._skills, method, params)
        if method == "ping":
            return {}
        if method == "tools/list":
            return {"tools": [_listing(tool) for tool in self._tools.values()]}
        if method == "tools/call":
            return self._call(params)
        raise _ProtocolError(_METHOD_NOT_FOUND, _UNKNOWN_METHOD.format(method=method))

    def _initialize(self, params: dict) -> dict:
        requested = params.get("protocolVersion")
        supported = requested in SUPPORTED_PROTOCOL_VERSIONS
        return {
            "protocolVersion": requested if supported else SUPPORTED_PROTOCOL_VERSIONS[-1],
            "capabilities": self._capabilities(),
            "serverInfo": {"name": self._server_name, "version": self._server_version},
            "instructions": self._instructions,
        }

    def _capabilities(self) -> dict:
        capabilities: dict = {"tools": {"listChanged": False}}
        if self._skills is not None:
            capabilities["resources"] = {}
            capabilities["extensions"] = {SKILLS_EXTENSION: {}}
        return capabilities

    def _discover(self) -> dict:
        return {
            **_CACHED,
            "supportedVersions": list(SUPPORTED_PROTOCOL_VERSIONS),
            "capabilities": self._capabilities(),
            "_meta": {
                "io.modelcontextprotocol/serverInfo": {
                    "name": self._server_name,
                    "version": self._server_version,
                }
            },
            "instructions": self._instructions,
        }

    def _skill_answer(self, skills: SkillCatalogue, method: str, params: dict) -> dict:
        uri = params.get("uri")
        try:
            if method == "skills/list":
                return {**_CACHED, "skills": skills.entries()}
            if method == "resources/list":
                return {**_CACHED, "resources": []}
            if not isinstance(uri, str):
                raise _ProtocolError(_INVALID_PARAMS, _NO_URI)
            if method == "skills/get":
                return {**_CACHED, "skill": skills.entry(uri)}
            return {**_CACHED, "contents": [skills.read(uri)]}
        except UnknownSkillUri:
            raise _ProtocolError(_INVALID_PARAMS, _UNKNOWN_SKILL_URI.format(uri=uri)) from None
        except (OSError, ValueError) as error:
            # A skill's file that cannot be read, or no longer decodes, fails this one request,
            # not the server.
            print(f"mcp_stdio: {method} {uri!r} failed: {error!r}", file=self._diagnostics)
            raise _ProtocolError(_INTERNAL_ERROR, _SKILL_READ_FAILED.format(method=method)) from None

    def _call(self, params: dict) -> dict:
        name = params.get("name")
        if not isinstance(name, str):
            raise _ProtocolError(_INVALID_PARAMS, _NO_TOOL_NAME)
        tool = self._tools.get(name)
        if tool is None:
            raise _ProtocolError(_INVALID_PARAMS, _UNKNOWN_TOOL.format(name=name))
        arguments = params.get("arguments", {})
        if not isinstance(arguments, dict):
            raise _ProtocolError(_INVALID_PARAMS, _ARGUMENTS_NOT_AN_OBJECT)
        return _call_result(self._run(tool, arguments))

    def _run(self, tool: Tool, arguments: dict) -> ToolResult:
        """Run a handler. `except Exception` is allowed here: this is a best-effort contract.

        A handler that raises must not stop the server answering, so the failure becomes an
        internal error for that one request and a diagnostic on the diagnostics stream it is handed.
        """
        try:
            return tool.handler(arguments)
        except Exception as error:
            print(f"mcp_stdio: tool {tool.name!r} raised {error!r}", file=self._diagnostics)
            raise _ProtocolError(
                _INTERNAL_ERROR, _TOOL_FAILED.format(name=tool.name)
            ) from None


def _error_reply(request_id: object, code: int, message: str) -> dict:
    return {"jsonrpc": "2.0", "id": request_id, "error": {"code": code, "message": message}}


def _listing(tool: Tool) -> dict:
    listing: dict = {
        "name": tool.name,
        "description": tool.description,
        "inputSchema": tool.input_schema,
    }
    if tool.output_schema is not None:
        listing["outputSchema"] = tool.output_schema
    if tool.annotations is not None:
        listing["annotations"] = tool.annotations
    return listing


def _call_result(result: ToolResult) -> dict:
    if result.message is not None:
        return {"content": [{"type": "text", "text": result.message}], "isError": True}
    return {
        "content": [{"type": "text", "text": json.dumps(result.structured)}],
        "structuredContent": result.structured,
        "isError": False,
    }
