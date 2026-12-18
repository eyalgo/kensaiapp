"""Tests of the server's `build_server` and `main`, run in the test's own process.

One test hands `build_server` in-memory streams and the skills of the instance that holds this file,
and reads a journey from a tree under `tmp_path`. The others call `run`, the body `main` hands the
process's streams to, with an empty argument list and in-memory streams in their place, and check
what it answers and returns.
"""

from __future__ import annotations

import io
import json

from kensai_mcp.entrypoints.kensaiapp.server import (
    READ_CHANGE_STEP,
    READ_JOURNEY,
    build_server,
    default_seed_items_program,
    run,
)
from server_test_support import (
    INITIALIZE,
    REPO_ROOT,
    SEED_ITEMS_COMMAND,
    SERVER_FILE,
    _build_tree,
)


def test_build_server_answers_a_reading_in_the_same_process(tmp_path):
    station = _build_tree(tmp_path)
    requests = [
        {"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": INITIALIZE},
        {"jsonrpc": "2.0", "id": 2, "method": "tools/list"},
        {
            "jsonrpc": "2.0",
            "id": 3,
            "method": "tools/call",
            "params": {
                "name": READ_JOURNEY,
                "arguments": {"instance_root": str(tmp_path), "project": "demo"},
            },
        },
    ]
    incoming = io.StringIO("".join(json.dumps(request) + "\n" for request in requests))
    outgoing = io.StringIO()

    build_server(
        incoming=incoming,
        outgoing=outgoing,
        diagnostics=io.StringIO(),
        launcher=tmp_path / "launcher.sh",
        launchers_folder=tmp_path / "launchers",
        seed_items_command=SEED_ITEMS_COMMAND,
        skills_root=REPO_ROOT,
        working_directory=None,
        role=None,
        environment={},
    ).serve()

    replies = [json.loads(line) for line in outgoing.getvalue().splitlines()]
    assert [reply["id"] for reply in replies] == [1, 2, 3]
    listed = [tool["name"] for tool in replies[1]["result"]["tools"]]
    assert listed[:2] == [READ_JOURNEY, READ_CHANGE_STEP]
    assert len(listed) > 2
    reading = replies[2]["result"]["structuredContent"]
    assert reading["seed_picked"] is False
    assert reading["stations"] == []
    assert reading["open_stations"] == [
        {
            "name": "a-station.md",
            "path": str(station),
            "reached_when": "first line\nsecond line",
        }
    ]


def _standard_input(data: bytes, encoding: str) -> io.TextIOWrapper:
    """A standard input of the kind a process has: text decoded from bytes by a locale's codec."""
    return io.TextIOWrapper(io.BytesIO(data), encoding=encoding)


def _run(incoming: io.TextIOWrapper, outgoing: io.StringIO) -> int:
    return run([], incoming=incoming, outgoing=outgoing, diagnostics=io.StringIO(), environment={})


def test_main_serves_standard_input_to_standard_output_and_returns_zero():
    request = {"jsonrpc": "2.0", "id": 4, "method": "ping"}
    standard_output = io.StringIO()
    stdin = _standard_input(json.dumps(request).encode() + b"\n", "utf-8")

    assert _run(stdin, standard_output) == 0

    assert json.loads(standard_output.getvalue()) == {"jsonrpc": "2.0", "id": 4, "result": {}}


def test_main_reads_its_input_as_utf8_whatever_the_locale_decodes_with():
    request = {"jsonrpc": "2.0", "id": "caf\u00e9", "method": "ping"}
    standard_output = io.StringIO()
    data = json.dumps(request, ensure_ascii=False).encode("utf-8") + b"\n"

    assert _run(_standard_input(data, "latin-1"), standard_output) == 0

    assert json.loads(standard_output.getvalue())["id"] == "caf\u00e9"


def test_main_answers_a_line_that_is_not_utf8_as_not_json_and_reads_on():
    ping = {"jsonrpc": "2.0", "id": 7, "method": "ping"}
    standard_output = io.StringIO()
    data = b"\xff\xfe\n" + json.dumps(ping).encode() + b"\n"

    assert _run(_standard_input(data, "utf-8"), standard_output) == 0

    replies = [json.loads(line) for line in standard_output.getvalue().splitlines()]
    assert [(reply["id"], reply.get("error", {}).get("code")) for reply in replies] == [
        (None, -32700),
        (7, None),
    ]


def test_default_seed_items_program_is_a_file_in_the_real_tree():
    assert default_seed_items_program(SERVER_FILE).is_file()


def test_a_read_journey_call_returns_the_stations_by_slug_over_the_real_disk_and_program(
    tmp_path,
):
    seed = tmp_path / "system" / "projects" / "demo" / "journey" / "nemawashi" / "a-seed.md"
    seed.parent.mkdir(parents=True)
    seed.write_text("# A seed\n\n## Stations\n- [x] one \u2014 d\n- [ ] two\n", encoding="utf-8")
    requests = [
        {"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": INITIALIZE},
        {
            "jsonrpc": "2.0",
            "id": 2,
            "method": "tools/call",
            "params": {
                "name": READ_JOURNEY,
                "arguments": {"instance_root": str(tmp_path), "project": "demo"},
            },
        },
    ]
    outgoing = io.StringIO()

    build_server(
        incoming=io.StringIO("".join(json.dumps(request) + "\n" for request in requests)),
        outgoing=outgoing,
        diagnostics=io.StringIO(),
        launcher=tmp_path / "launcher.sh",
        launchers_folder=tmp_path / "launchers",
        seed_items_command=SEED_ITEMS_COMMAND,
        skills_root=tmp_path,
        working_directory=None,
        role=None,
        environment={},
    ).serve()

    reading = json.loads(outgoing.getvalue().splitlines()[1])["result"]["structuredContent"]
    assert [(station["name"], station["ticked"]) for station in reading["stations"]] == [
        ("one", True),
        ("two", False),
    ]
    assert all(station["path"] == str(seed) for station in reading["stations"])
