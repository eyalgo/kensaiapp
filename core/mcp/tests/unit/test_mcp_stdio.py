"""Tests for mcp_stdio: the stdio protocol over any set of tools."""

from __future__ import annotations

import io
import json
from unittest.mock import call, create_autospec

import pytest
from kensai_mcp.domain.journey.mcp_stdio import (
    CACHE_TTL_MS,
    SKILLS_EXTENSION,
    SUPPORTED_PROTOCOL_VERSIONS,
    StdioServer,
    Tool,
    ToolResult,
)
from kensai_mcp.domain.journey.skill_serving import SkillCatalogue, UnknownSkillUri

NEWEST = SUPPORTED_PROTOCOL_VERSIONS[-1]


def _handler_signature(arguments: dict) -> ToolResult:
    raise NotImplementedError


def _handler(result: ToolResult):
    """A checked mock of a handler: it refuses a call the real signature would refuse."""
    return create_autospec(_handler_signature, return_value=result)


def _tool(handler, name: str = "echo", output_schema=None, annotations=None) -> Tool:
    return Tool(
        name=name,
        description=f"the {name} tool",
        input_schema={"type": "object"},
        output_schema=output_schema,
        annotations=annotations,
        handler=handler,
    )


def _request(method: str, request_id=1, params=None) -> dict:
    message: dict = {"jsonrpc": "2.0", "id": request_id, "method": method}
    if params is not None:
        message["params"] = params
    return message


INSTRUCTIONS = "Use the test server for the test questions."


def _serve(
    *messages, tools=None, diagnostics=None, instructions=INSTRUCTIONS, skills=None
) -> list[dict]:
    """Serve the messages, each a dict (sent as JSON) or a str (sent as it is); return replies."""
    lines = [m if isinstance(m, str) else json.dumps(m) for m in messages]
    incoming = io.StringIO("\n".join(lines) + "\n")
    outgoing = io.StringIO()
    server = StdioServer(
        incoming=incoming,
        outgoing=outgoing,
        diagnostics=diagnostics if diagnostics is not None else io.StringIO(),
        tools=tools if tools is not None else [],
        server_name="test-server",
        server_version="9.9.9",
        instructions=instructions,
        skills=skills,
    )
    server.serve()
    return [json.loads(line) for line in outgoing.getvalue().splitlines()]


def _error_code(reply: dict) -> int:
    return reply["error"]["code"]


def test_initialize_with_a_supported_version_echoes_it():
    for version in SUPPORTED_PROTOCOL_VERSIONS:
        (reply,) = _serve(_request("initialize", params={"protocolVersion": version}))

        assert reply["result"]["protocolVersion"] == version
        assert reply["result"]["capabilities"] == {"tools": {"listChanged": False}}
        assert reply["result"]["serverInfo"] == {"name": "test-server", "version": "9.9.9"}


def test_initialize_with_an_unknown_version_answers_the_newest():
    (reply,) = _serve(_request("initialize", params={"protocolVersion": "1999-01-01"}))
    (no_version,) = _serve(_request("initialize", params={}))

    assert reply["result"]["protocolVersion"] == NEWEST
    assert no_version["result"]["protocolVersion"] == NEWEST


def test_the_newest_version_is_the_last_of_the_supported_ones():
    assert SUPPORTED_PROTOCOL_VERSIONS == (
        "2024-11-05",
        "2025-03-26",
        "2025-06-18",
        "2025-11-25",
        "2026-07-28",
    )


def test_the_initialized_notification_gets_no_line():
    replies = _serve(
        {"jsonrpc": "2.0", "method": "notifications/initialized"},
        _request("ping", request_id=5),
    )

    assert [reply["id"] for reply in replies] == [5]


def test_ping_answers_an_empty_object():
    (reply,) = _serve(_request("ping"))

    assert reply == {"jsonrpc": "2.0", "id": 1, "result": {}}


def test_tools_list_gives_each_tools_name_description_and_schemas():
    full = _tool(
        _handler(ToolResult.data({})),
        name="full",
        output_schema={"type": "object", "properties": {}},
        annotations={"readOnlyHint": True},
    )
    bare = _tool(_handler(ToolResult.data({})), name="bare")

    (reply,) = _serve(_request("tools/list"), tools=[full, bare])

    listed_full, listed_bare = reply["result"]["tools"]
    assert listed_full == {
        "name": "full",
        "description": "the full tool",
        "inputSchema": {"type": "object"},
        "outputSchema": {"type": "object", "properties": {}},
        "annotations": {"readOnlyHint": True},
    }
    assert listed_bare == {
        "name": "bare",
        "description": "the bare tool",
        "inputSchema": {"type": "object"},
    }


def test_tools_call_with_a_data_result_answers_json_text_and_structured_content():
    structured = {"answer": 42, "items": ["a", "b"]}
    handler = _handler(ToolResult.data(structured))

    (reply,) = _serve(
        _request("tools/call", params={"name": "echo", "arguments": {"q": "v"}}),
        tools=[_tool(handler)],
    )

    result = reply["result"]
    assert result["isError"] is False
    assert result["structuredContent"] == structured
    (block,) = result["content"]
    assert block["type"] == "text"
    assert json.loads(block["text"]) == structured
    assert handler.mock_calls == [call({"q": "v"})]


def test_tools_call_with_a_refusal_answers_the_message_as_an_error_result():
    handler = _handler(ToolResult.refusal("project is empty."))

    (reply,) = _serve(
        _request("tools/call", params={"name": "echo", "arguments": {}}), tools=[_tool(handler)]
    )

    result = reply["result"]
    assert result["isError"] is True
    assert result["content"] == [{"type": "text", "text": "project is empty."}]
    assert "structuredContent" not in result


def test_tools_call_with_no_arguments_hands_the_handler_an_empty_dict():
    handler = _handler(ToolResult.data({}))

    _serve(_request("tools/call", params={"name": "echo"}), tools=[_tool(handler)])

    assert handler.mock_calls == [call({})]


def test_tools_call_with_arguments_that_are_not_an_object_answers_invalid_params():
    handler = _handler(ToolResult.data({}))

    replies = _serve(
        _request("tools/call", request_id=1, params={"name": "echo", "arguments": [1, 2]}),
        _request("tools/call", request_id=2, params={"name": "echo", "arguments": "text"}),
        tools=[_tool(handler)],
    )

    assert [_error_code(reply) for reply in replies] == [-32602, -32602]
    assert handler.mock_calls == []


def test_tools_call_with_no_name_or_a_non_string_name_answers_invalid_params():
    replies = _serve(
        _request("tools/call", request_id=1, params={"arguments": {}}),
        _request("tools/call", request_id=2, params={"name": 7}),
        _request("tools/call", request_id=3, params={"name": None}),
        tools=[_tool(_handler(ToolResult.data({})))],
    )

    assert [_error_code(reply) for reply in replies] == [-32602, -32602, -32602]


def test_an_unknown_tool_answers_invalid_params():
    handler = _handler(ToolResult.data({}))

    (reply,) = _serve(
        _request("tools/call", params={"name": "no-such-tool"}), tools=[_tool(handler)]
    )

    assert _error_code(reply) == -32602
    assert "no-such-tool" in reply["error"]["message"]
    assert handler.mock_calls == []


def test_an_unknown_method_answers_method_not_found():
    (reply,) = _serve(_request("resources/list"))
    silent = _serve({"jsonrpc": "2.0", "method": "resources/list"})

    assert _error_code(reply) == -32601
    assert "resources/list" in reply["error"]["message"]
    assert silent == []


def test_a_line_that_is_not_json_answers_a_parse_error_with_a_null_id():
    (reply,) = _serve("this is not json {")

    assert _error_code(reply) == -32700
    assert reply["id"] is None


def test_a_json_array_or_a_non_object_answers_invalid_request():
    replies = _serve(
        json.dumps([_request("ping")]),
        "5",
        '"text"',
        "null",
        json.dumps({"jsonrpc": "2.0", "id": 8}),
        json.dumps({"jsonrpc": "2.0", "id": 9, "method": 3}),
    )

    assert [_error_code(reply) for reply in replies] == [-32600] * 6


def test_params_that_are_not_an_object_answer_invalid_params():
    replies = _serve(
        _request("ping", request_id=1, params=[1]),
        _request("tools/list", request_id=2, params="x"),
    )

    assert [_error_code(reply) for reply in replies] == [-32602, -32602]


def test_a_handler_that_raises_answers_an_internal_error_and_the_server_goes_on():
    handler = _handler(ToolResult.data({}))
    handler.side_effect = RuntimeError("boom")

    replies = _serve(
        _request("tools/call", request_id=1, params={"name": "echo"}),
        _request("ping", request_id=2),
        tools=[_tool(handler)],
    )

    assert _error_code(replies[0]) == -32603
    assert "echo" in replies[0]["error"]["message"]
    assert replies[1]["result"] == {}


def test_a_handler_failure_goes_to_the_diagnostics_stream_it_is_handed_and_not_the_output():
    handler = _handler(ToolResult.data({}))
    handler.side_effect = RuntimeError("boom")
    diagnostics = io.StringIO()

    replies = _serve(
        _request("tools/call", request_id=1, params={"name": "echo"}),
        tools=[_tool(handler)],
        diagnostics=diagnostics,
    )

    assert "echo" in diagnostics.getvalue()
    assert "boom" in diagnostics.getvalue()
    (reply,) = replies
    assert "boom" not in json.dumps(reply)


def test_a_notification_is_never_answered_and_runs_no_handler():
    handler = _handler(ToolResult.data({}))

    replies = _serve(
        {"jsonrpc": "2.0", "method": "tools/call", "params": {"name": "echo"}},
        {"jsonrpc": "2.0", "method": "ping", "params": [1]},
        tools=[_tool(handler)],
    )

    assert replies == []
    assert handler.mock_calls == []


def test_after_every_error_the_next_request_is_still_answered():
    error_cases = [
        "not json",
        json.dumps([1]),
        _request("unknown/method"),
        _request("ping", params=[1]),
        _request("tools/call", params={"name": "missing"}),
        _request("tools/call", params={"name": "echo"}),
    ]
    handler = _handler(ToolResult.data({}))
    handler.side_effect = ValueError("bad")
    messages = []
    for index, case in enumerate(error_cases):
        messages += [case, _request("ping", request_id=100 + index)]

    replies = _serve(*messages, tools=[_tool(handler)])

    pings = [reply for reply in replies if reply.get("result") == {}]
    assert [reply["id"] for reply in pings] == [100 + index for index in range(len(error_cases))]
    assert len(replies) == 2 * len(error_cases)


def test_the_id_is_echoed_exactly():
    ids = [0, "abc", 12345678901234567890, -3]

    replies = _serve(*[_request("ping", request_id=request_id) for request_id in ids])

    assert [reply["id"] for reply in replies] == ids


def test_a_blank_input_line_is_skipped_and_end_of_input_returns():
    incoming = io.StringIO(
        json.dumps(_request("ping", request_id=1)) + "\n\n   \n" + json.dumps(_request("ping", 2))
    )
    outgoing = io.StringIO()

    StdioServer(
        incoming=incoming,
        outgoing=outgoing,
        diagnostics=io.StringIO(),
        tools=[],
        server_name="s",
        server_version="1",
        instructions=INSTRUCTIONS,
    ).serve()

    assert [json.loads(line)["id"] for line in outgoing.getvalue().splitlines()] == [1, 2]


def test_every_output_line_is_one_json_object_and_nothing_else_is_written():
    handler = _handler(ToolResult.data({"text": "first line\nsecond line"}))
    messages = [
        _request("initialize", request_id=1, params={"protocolVersion": NEWEST}),
        _request("tools/list", request_id=2),
        _request("tools/call", request_id=3, params={"name": "echo"}),
        "not json",
    ]
    incoming = io.StringIO("\n".join(json.dumps(m) if isinstance(m, dict) else m for m in messages))
    outgoing = io.StringIO()

    StdioServer(
        incoming=incoming,
        outgoing=outgoing,
        diagnostics=io.StringIO(),
        tools=[_tool(handler)],
        server_name="s",
        server_version="1",
        instructions=INSTRUCTIONS,
    ).serve()

    written = outgoing.getvalue()
    lines = written.splitlines()
    assert written.endswith("\n")
    assert len(lines) == len(messages)
    for line in lines:
        assert isinstance(json.loads(line), dict)


def test_the_initialize_result_holds_the_instructions_handed_in_beside_the_three_base_members():
    (reply,) = _serve(_request("initialize", params={"protocolVersion": NEWEST}))

    assert set(reply["result"]) == {"protocolVersion", "capabilities", "serverInfo", "instructions"}
    assert reply["result"]["instructions"] == INSTRUCTIONS
    assert reply["result"]["protocolVersion"] == NEWEST
    assert reply["result"]["capabilities"] == {"tools": {"listChanged": False}}
    assert reply["result"]["serverInfo"] == {"name": "test-server", "version": "9.9.9"}


def test_the_instructions_are_not_required_to_name_a_tool_or_the_server():
    unrelated = "Nothing here names a tool, the server, or what either does."

    (reply,) = _serve(_request("initialize"), instructions=unrelated)

    assert reply["result"]["instructions"] == unrelated


def test_a_server_built_without_instructions_is_refused():
    with pytest.raises(TypeError):
        StdioServer(  # type: ignore[call-arg]
            incoming=io.StringIO(),
            outgoing=io.StringIO(),
            diagnostics=io.StringIO(),
            tools=[],
            server_name="s",
            server_version="1",
        )


# ---- server/discover and the skills extension ---------------------------------------------------


class _Catalogue(SkillCatalogue):
    """A stand-in catalogue: one skill, one file, and a URI whose read fails with an OSError."""

    def __init__(self) -> None:
        pass

    def entries(self) -> list[dict]:
        return [{"uri": "skill://s/SKILL.md", "frontmatter": {"name": "s"}, "resources": []}]

    def entry(self, uri: str) -> dict:
        if uri != "skill://s/SKILL.md":
            raise UnknownSkillUri(uri)
        return self.entries()[0]

    def read(self, uri: str) -> dict:
        if uri == "skill://s/broken.md":
            raise OSError("disk gone")
        if uri == "skill://s/changed.md":
            "caf\xe9".encode("latin-1").decode("utf-8")
        if uri != "skill://s/SKILL.md":
            raise UnknownSkillUri(uri)
        return {"uri": uri, "mimeType": "text/markdown", "text": "---\nname: s\n---\n"}


def test_discover_names_every_supported_version_the_server_and_its_instructions():
    (reply,) = _serve(_request("server/discover", params={}))
    result = reply["result"]

    assert result["resultType"] == "complete"
    assert result["supportedVersions"] == list(SUPPORTED_PROTOCOL_VERSIONS)
    assert result["capabilities"] == {"tools": {"listChanged": False}}
    assert result["_meta"]["io.modelcontextprotocol/serverInfo"] == {
        "name": "test-server",
        "version": "9.9.9",
    }
    assert result["instructions"] == INSTRUCTIONS
    assert (result["ttlMs"], result["cacheScope"]) == (CACHE_TTL_MS, "public")


def test_a_server_handed_skills_declares_resources_and_the_skills_extension_both_ways_in():
    discover, initialize = _serve(
        _request("server/discover", params={}),
        _request("initialize", request_id=2, params={"protocolVersion": "2025-11-25"}),
        skills=_Catalogue(),
    )
    expected = {
        "tools": {"listChanged": False},
        "resources": {},
        "extensions": {SKILLS_EXTENSION: {}},
    }

    assert discover["result"]["capabilities"] == expected
    assert initialize["result"]["capabilities"] == expected


def test_the_skill_methods_answer_from_the_catalogue_each_a_complete_cacheable_result():
    listed, got, read, resources = _serve(
        _request("skills/list", params={}),
        _request("skills/get", request_id=2, params={"uri": "skill://s/SKILL.md"}),
        _request("resources/read", request_id=3, params={"uri": "skill://s/SKILL.md"}),
        _request("resources/list", request_id=4, params={}),
        skills=_Catalogue(),
    )

    assert listed["result"]["skills"] == _Catalogue().entries()
    assert got["result"]["skill"] == _Catalogue().entries()[0]
    assert read["result"]["contents"] == [_Catalogue().read("skill://s/SKILL.md")]
    assert resources["result"]["resources"] == []
    for reply in (listed, got, read, resources):
        assert reply["result"]["resultType"] == "complete"
        assert (reply["result"]["ttlMs"], reply["result"]["cacheScope"]) == (CACHE_TTL_MS, "public")


def test_a_server_handed_no_skills_answers_no_skill_method():
    replies = _serve(*(_request(method, params={}) for method in ("skills/list", "resources/read")))

    assert [_error_code(reply) for reply in replies] == [-32601, -32601]


@pytest.mark.parametrize(
    ("method", "params"),
    [
        ("skills/get", {}),
        ("skills/get", {"uri": 7}),
        ("skills/get", {"uri": "skill://s/other.md"}),
        ("resources/read", {"uri": "skill://nope/SKILL.md"}),
    ],
)
def test_a_skill_request_naming_no_served_file_is_invalid_params_and_the_next_is_answered(
    method, params
):
    refused, pong = _serve(
        _request(method, params=params), _request("ping", request_id=2), skills=_Catalogue()
    )

    assert _error_code(refused) == -32602
    assert pong["result"] == {}


@pytest.mark.parametrize(
    ("uri", "logged"), [("skill://s/broken.md", "disk gone"), ("skill://s/changed.md", "utf-8")]
)
def test_a_skill_file_that_cannot_be_read_is_an_internal_error_and_a_diagnostic(uri, logged):
    diagnostics = io.StringIO()
    failed, pong = _serve(
        _request("resources/read", params={"uri": uri}),
        _request("ping", request_id=2),
        skills=_Catalogue(),
        diagnostics=diagnostics,
    )

    assert _error_code(failed) == -32603
    assert pong["result"] == {}
    assert logged in diagnostics.getvalue()


def test_a_line_nested_deeper_than_the_parser_reads_is_a_parse_error_and_the_next_is_answered():
    refused, pong = _serve("[" * 200_000, _request("ping", request_id=2))

    assert _error_code(refused) == -32700
    assert pong["result"] == {}
