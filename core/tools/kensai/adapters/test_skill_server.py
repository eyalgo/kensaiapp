"""Tests of the real skill server, `LineSkillServer` and `start_skill_server`, over real pipes.

A peer here is a pair of real pipes this module writes into, or a program it writes into the test's
temporary folder. The first test starts the journey server's own start file. A request the peer is
meant to answer runs under the default limit, so a loaded machine cannot miss it. A short limit is
handed only to a request nothing answers.
"""

from __future__ import annotations

import hashlib
import json
import os
import sys
import threading
from collections.abc import Iterator
from contextlib import contextmanager, suppress
from pathlib import Path
from textwrap import dedent
from typing import IO

import pytest

import seat
from kensai.adapters.served_copy import TemporaryCopyWriter
from kensai.adapters.skill_server import (
    REQUEST_LIMIT_SECONDS,
    LineSkillServer,
    start_skill_server,
)
from kensai.domain.served_skill_fetch import PLAN_STEP_SKILLS, fetch_served_skills
from kensai.ports.skill_server import SkillServer, SkillServerError

REPO_ROOT = Path(__file__).resolve().parents[4]
START_FILE = REPO_ROOT / "core" / "mcp" / "kensaiapp_server.py"
TECH_LEAD_SKILLS = REPO_ROOT / "skills" / "tech-lead" / ".claude" / "skills"
SHORT_LIMIT_SECONDS = 0.2


def reply(request_id: int, result: object) -> str:
    return json.dumps({"jsonrpc": "2.0", "id": request_id, "result": result})


class Peer:
    """The far end of a `LineSkillServer`'s two pipes: it reads what the client sent and writes
    what the client will read.
    """

    def __init__(self, requests: IO[str], replies: IO[str]) -> None:
        self.requests = requests
        self.replies = replies

    def says(self, *lines: str) -> None:
        self.replies.write("".join(line + "\n" for line in lines))
        self.replies.flush()


@contextmanager
def piped(limit_seconds: float = REQUEST_LIMIT_SECONDS) -> Iterator[tuple[LineSkillServer, Peer]]:
    request_read, request_write = os.pipe()
    reply_read, reply_write = os.pipe()
    from_server = os.fdopen(reply_read, "r", encoding="utf-8")
    to_server = os.fdopen(request_write, "w", encoding="utf-8")
    peer = Peer(
        os.fdopen(request_read, "r", encoding="utf-8"),
        os.fdopen(reply_write, "w", encoding="utf-8"),
    )
    client = LineSkillServer(from_server, to_server, limit_seconds)
    try:
        yield client, peer
    finally:
        client.close()
        # The end of the reply stream ends the client's reader thread.
        for stream in (peer.replies, peer.requests):
            with suppress(OSError):
                stream.close()


def program(tmp_path: Path, body: str) -> list[str]:
    """The command that runs `body` as a program written into `tmp_path`."""
    path = tmp_path / "peer.py"
    path.write_text(dedent(body), encoding="utf-8")
    return [sys.executable, str(path)]


def started(command: list[str], cwd: Path, limit_seconds: float = REQUEST_LIMIT_SECONDS):
    return start_skill_server(command, cwd, dict(os.environ), limit_seconds)


def test_the_real_server_under_a_seat_stamp_serves_both_skills_byte_for_byte(tmp_path: Path):
    stamped = {**os.environ, seat.SEAT_VARIABLE: "tech-lead", "PYTHONDONTWRITEBYTECODE": "1"}
    server = start_skill_server(
        [sys.executable, str(START_FILE), "--role", "tech-lead"], REPO_ROOT, stamped
    )
    try:
        root = fetch_served_skills(server, TemporaryCopyWriter(tmp_path))
    finally:
        server.close()

    assert isinstance(server, SkillServer)
    assert stamped[seat.SEAT_VARIABLE] == "tech-lead"
    assert sorted(folder.name for folder in root.iterdir()) == sorted(PLAN_STEP_SKILLS)
    for name in PLAN_STEP_SKILLS:
        served, held = _fingerprints(root / name), _fingerprints(TECH_LEAD_SKILLS / name)
        assert "SKILL.md" in held
        assert served == held


def _fingerprints(folder: Path) -> dict[str, tuple[str, int]]:
    """Each file below `folder`, outside a bytecode cache, as its SHA-256 and size."""
    return {
        path.relative_to(folder).as_posix(): (
            hashlib.sha256(path.read_bytes()).hexdigest(),
            path.stat().st_size,
        )
        for path in folder.rglob("*")
        if path.is_file() and "__pycache__" not in path.parts
    }


def test_a_start_file_that_is_not_there_is_refused_naming_it(tmp_path: Path):
    missing = tmp_path / "mcp" / "kensaiapp_server.py"

    with pytest.raises(SkillServerError) as refused:
        started([sys.executable, str(missing)], tmp_path)

    assert str(refused.value) == f"the journey server's start file is not at {missing}"


def test_a_program_that_cannot_be_started_is_a_server_error(tmp_path: Path):
    start_file = tmp_path / "server.py"
    start_file.write_text("", encoding="utf-8")
    not_a_program = tmp_path / "not-a-program"
    not_a_program.write_text("no execute bit", encoding="utf-8")

    with pytest.raises(SkillServerError) as refused:
        started([str(not_a_program), str(start_file)], tmp_path)

    assert str(not_a_program) in str(refused.value)


def test_a_silent_peer_fails_naming_the_method_and_the_limit():
    with piped(SHORT_LIMIT_SECONDS) as (client, _), pytest.raises(SkillServerError) as failed:
        client.request("skills/list", {})

    assert str(failed.value) == "the journey server did not answer skills/list within 0.2 seconds"


def test_replies_with_other_ids_do_not_extend_the_limit(tmp_path: Path):
    """A peer that never stops answering another request is still held to the limit."""
    command = program(
        tmp_path,
        """
        import os, sys, threading, time
        sys.stdin.readline()
        threading.Thread(target=lambda: (sys.stdin.read(), os._exit(0)), daemon=True).start()
        for _ in range(3000):
            print('{"jsonrpc": "2.0", "id": 0, "result": {}}', flush=True)
            time.sleep(0.01)
        """,
    )
    server = started(command, tmp_path, SHORT_LIMIT_SECONDS)
    try:
        with pytest.raises(SkillServerError) as failed:
            server.request("server/discover", {})
    finally:
        server.close()

    assert str(failed.value) == (
        "the journey server did not answer server/discover within 0.2 seconds"
    )


def test_a_child_that_exits_before_answering_fails_quoting_its_last_error_line(tmp_path: Path):
    command = program(
        tmp_path,
        """
        import sys
        sys.stdin.readline()
        print("starting", file=sys.stderr)
        print("boom:   the   server broke", file=sys.stderr)
        print("", file=sys.stderr)
        sys.exit(3)
        """,
    )
    server = started(command, tmp_path)
    try:
        with pytest.raises(SkillServerError) as failed:
            server.request("server/discover", {})
        # The next request finds the same end, and says so.
        with pytest.raises(SkillServerError) as again:
            server.request("skills/list", {})
    finally:
        server.close()

    ending = ", and its last line on standard error was: boom: the server broke"
    lead = "the journey server closed its output before it answered "
    assert str(failed.value) == lead + "server/discover" + ending
    assert str(again.value) == lead + "skills/list" + ending


def test_a_child_that_writes_much_to_its_error_stream_still_answers(tmp_path: Path):
    command = program(
        tmp_path,
        """
        import sys
        sys.stdin.readline()
        print("noise\\n" * 100000, file=sys.stderr, flush=True)
        print('{"jsonrpc": "2.0", "id": 1, "result": {"heard": "é 計"}}', flush=True)
        sys.stdin.read()
        """,
    )
    server = start_skill_server(command, tmp_path, {**os.environ, "PYTHONIOENCODING": "utf-8"})
    try:
        assert server.request("server/discover", {}) == {"heard": "é 計"}
    finally:
        server.close()


def test_the_child_is_started_in_the_handed_folder_without_the_seat_stamp(tmp_path: Path):
    command = program(
        tmp_path,
        """
        import json, os, sys
        sys.stdin.readline()
        result = {"cwd": os.getcwd(), "seat": os.environ.get("KENSAIAPP_SEAT"),
                  "kept": os.environ.get("KEPT")}
        print(json.dumps({"jsonrpc": "2.0", "id": 1, "result": result}), flush=True)
        sys.stdin.read()
        """,
    )
    folder = tmp_path / "instance"
    folder.mkdir()
    environ = {**os.environ, seat.SEAT_VARIABLE: "developer", "KEPT": "yes"}
    server = start_skill_server(command, folder, environ)
    try:
        heard = server.request("server/discover", {})
    finally:
        server.close()

    assert heard == {"cwd": str(folder.resolve()), "seat": None, "kept": "yes"}
    assert environ[seat.SEAT_VARIABLE] == "developer"


# CP-1880: the fetch's result is the same "whatever KENSAIAPP_SEAT holds in the runner's own
# environment: unset, empty, whitespace or any seat's name", so the child never sees any of them.
@pytest.mark.parametrize(
    "stamp", [None, "", "   ", "pm", "tech-lead"],
    ids=["unset", "empty", "whitespace", "another-seat", "the-plan-seat"],
)
def test_the_seat_stamp_is_withheld_whatever_it_holds(tmp_path: Path, stamp: str | None):
    command = program(
        tmp_path,
        """
        import json, os, sys
        sys.stdin.readline()
        result = {"seat_set": "KENSAIAPP_SEAT" in os.environ}
        print(json.dumps({"jsonrpc": "2.0", "id": 1, "result": result}), flush=True)
        sys.stdin.read()
        """,
    )
    environ = {name: value for name, value in os.environ.items() if name != seat.SEAT_VARIABLE}
    if stamp is not None:
        environ[seat.SEAT_VARIABLE] = stamp
    server = start_skill_server(command, tmp_path, environ)
    try:
        heard = server.request("server/discover", {})
    finally:
        server.close()

    assert heard == {"seat_set": False}


def test_each_request_is_one_json_line_with_its_own_increasing_id():
    with piped() as (client, peer):
        peer.says(reply(1, {"first": True}), reply(2, {"second": True}))

        assert client.request("server/discover", {}) == {"first": True}
        assert client.request("resources/read", {"uri": "skill://a/SKILL.md"}) == {"second": True}
        sent = [json.loads(peer.requests.readline()) for _ in range(2)]

    assert sent == [
        {"jsonrpc": "2.0", "id": 1, "method": "server/discover", "params": {}},
        {
            "jsonrpc": "2.0",
            "id": 2,
            "method": "resources/read",
            "params": {"uri": "skill://a/SKILL.md"},
        },
    ]


@pytest.mark.parametrize(
    ("error", "said"),
    [
        ({"code": -32601, "message": "no such\n  method"}, "no such method"),
        ({"code": -32601}, '{"code": -32601}'),
        ("broken", '"broken"'),
    ],
)
def test_an_error_reply_is_a_server_error_carrying_its_message(error, said):
    with piped() as (client, peer):
        peer.says(json.dumps({"jsonrpc": "2.0", "id": 1, "error": error}))

        with pytest.raises(SkillServerError) as refused:
            client.request("skills/list", {})

    assert str(refused.value) == f"the journey server refused skills/list: {said}"


def test_an_error_reply_to_a_read_names_the_file_asked():
    with piped() as (client, peer):
        peer.says(json.dumps({"jsonrpc": "2.0", "id": 1, "error": {"message": "gone"}}))

        with pytest.raises(SkillServerError) as refused:
            client.request("resources/read", {"uri": "skill://ad-hoc-plan/SKILL.md"})

    assert str(refused.value) == (
        "the journey server refused resources/read skill://ad-hoc-plan/SKILL.md: gone"
    )


@pytest.mark.parametrize("line", ["not JSON", "[1, 2]", '"a string"', "", "[" * 100000])
def test_a_line_that_is_no_json_object_is_a_server_error(line):
    with piped() as (client, peer):
        # Written from a thread, so a line larger than the pipe's buffer cannot hold the test.
        writer = threading.Thread(target=peer.says, args=(line,), daemon=True)
        writer.start()

        with pytest.raises(SkillServerError) as failed:
            client.request("skills/list", {})
        writer.join()

    assert str(failed.value) == (
        "the journey server answered skills/list with a line that is not a JSON object"
    )


@pytest.mark.parametrize("result", [None, [], "text"])
def test_a_reply_with_no_result_object_is_a_server_error(result):
    with piped() as (client, peer):
        peer.says(reply(1, result))

        with pytest.raises(SkillServerError) as failed:
            client.request("skills/list", {})

    assert str(failed.value) == (
        "the journey server answered skills/list with a reply that holds no result object"
    )


CLOSED = (
    "the journey server closed its output before it answered skills/list, and wrote nothing to "
    "standard error"
)


def test_a_closed_stream_is_a_server_error():
    with piped() as (client, peer):
        peer.replies.close()

        with pytest.raises(SkillServerError) as ended:
            client.request("skills/list", {})

    assert str(ended.value) == CLOSED

    with piped() as (client, peer):
        peer.requests.close()

        with pytest.raises(SkillServerError) as broken:
            client.request("skills/list", {})

    assert str(broken.value) == CLOSED


def test_a_reply_with_another_id_is_skipped():
    with piped() as (client, peer):
        peer.says(
            reply(7, {"another": True}),
            json.dumps({"jsonrpc": "2.0", "method": "notifications/message"}),
            reply(1, {"mine": True}),
        )

        assert client.request("skills/list", {}) == {"mine": True}


def test_closing_over_bare_streams_closes_the_stream_to_the_server():
    with piped() as (client, peer):
        client.close()

        assert peer.requests.read() == ""


def test_after_close_the_child_has_exited(tmp_path: Path):
    mark = tmp_path / "exited"
    command = program(
        tmp_path,
        f"""
        import json, os, sys
        sys.stdin.readline()
        answer = {{"jsonrpc": "2.0", "id": 1, "result": {{"pid": os.getpid()}}}}
        print(json.dumps(answer), flush=True)
        sys.stdin.read()
        open({str(mark)!r}, "w").close()
        """,
    )
    server = started(command, tmp_path)
    pid = server.request("server/discover", {})["pid"]

    server.close()

    assert mark.exists()
    # A child that was waited on is gone, so signalling it finds no process.
    with pytest.raises(ProcessLookupError):
        os.kill(pid, 0)
