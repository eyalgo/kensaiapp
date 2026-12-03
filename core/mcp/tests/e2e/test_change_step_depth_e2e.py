"""The depth case through the running server: read_change_step answers a state file nested past the
JSON parser's depth as a tool result, not as a protocol error.

The server is started from its start file as its own process and spoken to over stdio. The file's
fixture, and the reader's own answer to it, are checked in `unit/test_change_step_depth.py`.
"""

from __future__ import annotations

from server_test_support import PROJECT, TOOL, too_deep_instance, _open_session, _running_server


def test_read_change_step_answers_a_too_deeply_nested_file_with_a_result_not_an_error(
    too_deep_instance,
):
    with _running_server() as child:
        _open_session(child)
        reply = child.ask(
            3,
            "tools/call",
            {
                "name": TOOL,
                "arguments": {"instance_root": str(too_deep_instance), "project": PROJECT},
            },
        )

    assert "error" not in reply, reply.get("error")
    assert reply["result"]["isError"] is False
    assert reply["result"]["structuredContent"]["status"] == "unreadable"
    assert reply["result"]["structuredContent"]["steps"] == []
