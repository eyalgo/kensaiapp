"""Tests for the server started as its own process: the start file run as a child and spoken to over
standard input and output, the reply that carries the server's version among them.
"""

from __future__ import annotations

import ast
import json
import os
import queue
import re
import subprocess
import sys
import threading
from contextlib import contextmanager
from pathlib import Path

import pytest
import seat
from kensai.domain.seed_items import Tick, parse_items
from kensai_mcp.entrypoints.kensaiapp.server import READ_CHANGE_STEP, READ_JOURNEY
from server_test_support import INITIALIZE, PACKAGE_DIR, START_FILE, _build_tree

# --- The real process ---

BUILT_PROJECT = "demo"
BUILT_SEED = "# A seed\n\n## Stations\n- [x] first station \u2014 done\n- [ ] second station\n"
RESPONSE_TIMEOUT_SECONDS = 30
EXIT_TIMEOUT_SECONDS = 10


def _suite_environment_without_the_stamp() -> dict[str, str]:
    """A copy of the suite's environment, taken when a child is built and less the seat stamp, so
    a suite run under a stamp starts children that hold none."""
    environment = dict(os.environ)
    environment.pop(seat.SEAT_VARIABLE, None)
    return environment


class _ChildServer:
    """A child process spoken to line by line, every wait on it bounded.

    A thread reads its stdout into a queue and another reads its stderr into a list, so a child
    that writes much to either cannot block on a full pipe, and a child that stays silent costs
    the test its timeout and not the run its hour.
    """

    def __init__(
        self,
        command: list[str],
        response_timeout: float = RESPONSE_TIMEOUT_SECONDS,
        cwd: Path | None = None,
        env: dict[str, str] | None = None,
    ):
        self._response_timeout = response_timeout
        self.process = subprocess.Popen(
            command,
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            encoding="utf-8",
            cwd=cwd,
            env=_suite_environment_without_the_stamp() if env is None else env,
        )
        self._lines: queue.Queue[str | None] = queue.Queue()
        self.stderr_lines: list[str] = []
        self._threads = [
            threading.Thread(target=self._pump_stdout, daemon=True),
            threading.Thread(target=self._pump_stderr, daemon=True),
        ]
        for thread in self._threads:
            thread.start()

    def _pump_stdout(self) -> None:
        for line in self.process.stdout:
            self._lines.put(line)
        self._lines.put(None)

    def _pump_stderr(self) -> None:
        self.stderr_lines.extend(self.process.stderr)

    def send(self, message: dict) -> None:
        self.process.stdin.write(json.dumps(message) + "\n")
        self.process.stdin.flush()

    def receive(self) -> dict:
        try:
            line = self._lines.get(timeout=self._response_timeout)
        except queue.Empty:
            pytest.fail(f"the server gave no answer within {self._response_timeout} seconds")
        if line is None:
            pytest.fail(f"the server ended without answering: {''.join(self.stderr_lines)}")
        return json.loads(line)

    def ask(self, request_id: int, method: str, params: dict | None = None) -> dict:
        message: dict = {"jsonrpc": "2.0", "id": request_id, "method": method}
        if params is not None:
            message["params"] = params
        self.send(message)
        reply = self.receive()
        assert reply["id"] == request_id
        return reply

    def close(self) -> None:
        try:
            self.process.stdin.close()
        except OSError:
            pass
        try:
            self.process.wait(timeout=EXIT_TIMEOUT_SECONDS)
        except subprocess.TimeoutExpired:
            self.process.kill()
            self.process.wait()
        for thread in self._threads:
            thread.join(timeout=EXIT_TIMEOUT_SECONDS)
        self.process.stdout.close()
        self.process.stderr.close()


@contextmanager
def _running_server(
    command: list[str] | None = None, response_timeout=RESPONSE_TIMEOUT_SECONDS, cwd=None
):
    child = _ChildServer(
        command or [sys.executable, "-B", str(START_FILE)], response_timeout, cwd=cwd
    )
    try:
        yield child
    finally:
        child.close()


def _open_session(child: _ChildServer) -> None:
    child.ask(1, "initialize", INITIALIZE)
    child.send({"jsonrpc": "2.0", "method": "notifications/initialized"})


def _read_journey(child: _ChildServer, request_id: int, **arguments) -> dict:
    reply = child.ask(request_id, "tools/call", {"name": READ_JOURNEY, "arguments": arguments})
    return reply["result"]


@pytest.fixture
def built_root(tmp_path) -> Path:
    """An instance root the test builds for itself, so the reading does not depend on which
    projects a clone ships: one project with a picked seed, an open station and two closed ones."""
    root = tmp_path.resolve()
    _build_tree(root)
    journey = _built_journey(root)
    (journey / "nemawashi").mkdir()
    (journey / "nemawashi" / "a-seed.md").write_text(BUILT_SEED, encoding="utf-8")
    trail = journey / "shukuba" / "trail"
    trail.mkdir()
    for name in ("2026-01-02_second.md", "2026-01-01_first.md"):
        (trail / name).write_text("# A closed station\n", encoding="utf-8")
    return root


def _read_built_project(child: _ChildServer, root: Path, request_id: int = 3) -> dict:
    result = _read_journey(child, request_id, instance_root=str(root), project=BUILT_PROJECT)
    assert result["isError"] is False
    return result["structuredContent"]


def _built_journey(root: Path) -> Path:
    return root / "system" / "projects" / BUILT_PROJECT / "journey"


def _picked_seed_text_file(journey: Path) -> Path | None:
    seeds = []
    seedbed = journey / "nemawashi"
    for entry in sorted(seedbed.iterdir()) if seedbed.is_dir() else []:
        if entry.is_file() and entry.suffix == ".md" and entry.name != "README.md":
            seeds.append(entry)
        elif entry.is_dir() and (entry / "seed.md").is_file():
            seeds.append(entry / "seed.md")
    return seeds[0] if len(seeds) == 1 else None


def _stations_by_the_parser(seed_file: Path) -> list[tuple[str, bool]]:
    """The stations the item grammar reads from the seed: each open or ticked item, by its slug
    else its name, with whether it is ticked."""
    text = seed_file.read_text(encoding="utf-8")
    return [
        (item.slug or item.name, item.tick is Tick.TICKED)
        for item in parse_items(text)
        if item.tick in (Tick.OPEN, Tick.TICKED)
    ]


def _tree_snapshot(tree: Path) -> dict[str, bytes | None]:
    return {
        str(path.relative_to(tree)): path.read_bytes() if path.is_file() else None
        for path in sorted(tree.rglob("*"))
    }


def test_check_1_the_server_starts_as_its_own_process_lists_its_reading_tools_and_reads_it(
    built_root,
):
    with _running_server() as child:
        initialized = child.ask(1, "initialize", INITIALIZE)
        child.send({"jsonrpc": "2.0", "method": "notifications/initialized"})
        listed = child.ask(2, "tools/list")
        reading = _read_built_project(child, built_root)

    assert initialized["result"]["serverInfo"]["name"]
    names = {tool["name"] for tool in listed["result"]["tools"]}
    assert {READ_JOURNEY, READ_CHANGE_STEP} < names
    assert reading["project"] == BUILT_PROJECT
    assert reading["instance_root"] == str(built_root)


def test_check_2_the_returned_stations_equal_the_picked_seeds_checklist_lines(built_root):
    seed_file = _picked_seed_text_file(_built_journey(built_root))
    assert seed_file is not None
    expected = _stations_by_the_parser(seed_file)

    with _running_server() as child:
        _open_session(child)
        reading = _read_built_project(child, built_root)

    assert expected == [("first station", True), ("second station", False)]
    assert [(s["name"], s["ticked"]) for s in reading["stations"]] == expected
    assert reading["seed_picked"] is True
    assert reading["seed_path"] == str(seed_file)
    assert all(s["path"] == reading["seed_path"] for s in reading["stations"])


def test_check_3_the_returned_trail_names_equal_the_md_files_in_the_trail_folder(built_root):
    trail_folder = _built_journey(built_root) / "shukuba" / "trail"
    expected = {
        entry.name
        for entry in (trail_folder.iterdir() if trail_folder.is_dir() else [])
        if entry.is_file() and entry.name.endswith(".md")
    }

    with _running_server() as child:
        _open_session(child)
        returned = [entry["name"] for entry in _read_built_project(child, built_root)["trail"]]

    assert len(expected) == 2
    assert set(returned) == expected
    assert len(returned) == len(expected)
    assert returned == sorted(returned)


def test_check_4_every_returned_path_exists(built_root):
    with _running_server() as child:
        _open_session(child)
        reading = _read_built_project(child, built_root)

    paths = [reading["journey"]]
    paths += [] if reading["seed_path"] is None else [reading["seed_path"]]
    for key in ("stations", "trail", "open_stations"):
        paths += [item["path"] for item in reading[key]]
    for path in paths:
        assert Path(path).is_absolute(), path
        assert Path(path).exists(), path


def test_check_5_an_open_stations_reached_when_equals_its_section_in_a_tree_the_test_builds(
    tmp_path,
):
    station = _build_tree(tmp_path)
    section = station.read_text(encoding="utf-8").split("## Reached when\n", 1)[1]
    expected = section.split("## Guardrail", 1)[0].rstrip("\n")

    with _running_server() as child:
        _open_session(child)
        result = _read_journey(child, 3, instance_root=str(tmp_path), project="demo")

    reading = result["structuredContent"]
    assert [station["reached_when"] for station in reading["open_stations"]] == [expected]
    assert expected == "first line\nsecond line"
    assert reading["seed_picked"] is False
    assert reading["stations"] == []


def test_a_call_leaves_the_temporary_tree_byte_identical(tmp_path):
    _build_tree(tmp_path)
    before = _tree_snapshot(tmp_path)

    with _running_server() as child:
        _open_session(child)
        _read_journey(child, 3, instance_root=str(tmp_path), project="demo")
        during = _tree_snapshot(tmp_path)

    assert before and during == before
    assert _tree_snapshot(tmp_path) == before


def test_an_unknown_project_is_an_error_result_and_the_next_call_is_answered(built_root):
    with _running_server() as child:
        _open_session(child)
        refused = _read_journey(
            child, 3, instance_root=str(built_root), project="no-such-project"
        )
        answered = _read_built_project(child, built_root, request_id=4)

    assert refused["isError"] is True
    assert "no-such-project" in refused["content"][0]["text"]
    assert answered["project"] == BUILT_PROJECT


def test_a_server_that_never_answers_fails_the_test_instead_of_hanging_it():
    silent = [sys.executable, "-c", "import time; time.sleep(120)"]
    started = None

    with pytest.raises(pytest.fail.Exception, match="no answer"):
        with _running_server(silent, response_timeout=1) as child:
            started = child.process
            child.ask(1, "initialize", INITIALIZE)

    assert started is not None
    assert started.poll() is not None


def test_initialize_names_the_server_kensaiapp():
    with _running_server() as child:
        initialized = child.ask(1, "initialize", INITIALIZE)

    assert initialized["result"]["serverInfo"]["name"] == "kensaiapp"


def _package_marker() -> str:
    """The version the package's `__init__.py` states, read from its text rather than imported."""
    tree = ast.parse((PACKAGE_DIR / "__init__.py").read_text(encoding="utf-8"))
    [value] = [
        node.value.value
        for node in tree.body
        if isinstance(node, ast.Assign)
        and [target.id for target in node.targets if isinstance(target, ast.Name)] == ["__version__"]
    ]
    return value


def test_initialize_reports_the_package_version_the_init_file_states():
    with _running_server() as child:
        reply = child.ask(1, "initialize", INITIALIZE)

    assert reply["result"]["serverInfo"]["version"] == _package_marker()


def test_every_initialize_answers_the_one_name_whatever_the_protocol_version_and_client():
    asks = [
        {"protocolVersion": "2025-11-25", "clientInfo": {"name": "one", "version": "1"}},
        {"protocolVersion": "2024-11-05", "clientInfo": {"name": "two", "version": "2"}},
    ]
    with _running_server() as child:
        replies = [child.ask(number, "initialize", params) for number, params in enumerate(asks, 1)]

    assert [reply["result"]["serverInfo"]["name"] for reply in replies] == ["kensaiapp"] * 2


def test_the_old_name_appears_in_no_reply_no_standard_error_and_no_usage_text():
    old_name = re.compile("journey" + r"_server(?!\.py|_)")
    with _running_server() as child:
        replies = [
            child.ask(1, "initialize", INITIALIZE),
            child.ask(2, "tools/list"),
            child.ask(3, "tools/call", {"name": "read_journey", "arguments": {}}),
        ]
    usage = subprocess.run(
        [sys.executable, "-B", str(START_FILE), "--help"],
        capture_output=True,
        text=True,
        check=True,
    )

    assert not old_name.search(json.dumps(replies))
    assert not old_name.search("".join(child.stderr_lines))
    assert not old_name.search(usage.stdout + usage.stderr)
    assert "usage: " in usage.stdout


def _mark_as_instance_root(folder: Path) -> None:
    (folder / "AGENTS.md").write_text("# agents\n", encoding="utf-8")
    (folder / "system" / "projects").mkdir(parents=True, exist_ok=True)


def test_the_server_started_at_an_instance_root_or_below_it_answers_for_that_root_and_none_found_is_refused(
    tmp_path,
):
    root = tmp_path / "instance"
    _build_tree(root)
    _mark_as_instance_root(root)
    below = root / "system" / "projects" / "demo" / "journey"
    bare = tmp_path / "bare"
    bare.mkdir()

    # CP-1792: each start passes --launcher pointing at a stand-in, which a reading never runs.
    stand_in_record = tmp_path / "stand-in-ran"
    stand_in = tmp_path / "stand-in"
    stand_in.write_text(f"#!/bin/sh\ntouch '{stand_in_record}'\n", encoding="utf-8")
    stand_in.chmod(0o755)
    command = [sys.executable, "-B", str(START_FILE), "--launcher", str(stand_in)]

    answers = []
    for started_in in (root, below):
        with _running_server(command, cwd=started_in) as child:
            _open_session(child)
            answers.append(_read_journey(child, 3, project="demo"))
    with _running_server(command, cwd=bare) as child:
        _open_session(child)
        refused = _read_journey(child, 3, project="demo")

    for answer in answers:
        assert answer["isError"] is False
        reading = answer["structuredContent"]
        assert reading["instance_root"] == str(root.resolve())
        assert reading["journey"].startswith(str(root.resolve()))
    assert refused["isError"] is True
    # CP-1789: the refusal names instance_root, says none was found at or above the working
    # directory, and asks for the absolute path.
    assert refused["content"][0]["text"] == (
        "instance_root is missing. "
        "No instance root was found at or above the server's working directory, "
        "so none could be used in its place. "
        "Give the absolute path of the instance root whose project's journey you want to read."
    )
    assert not stand_in_record.exists()


def _instructions_of(child: _ChildServer, protocol_version: str = "2025-11-25") -> str:
    reply = child.ask(1, "initialize", {**INITIALIZE, "protocolVersion": protocol_version})
    return reply["result"]["instructions"]


def test_initialize_through_the_protocol_carries_non_empty_instructions():
    with _running_server() as child:
        result = child.ask(1, "initialize", INITIALIZE)["result"]

    assert set(result) == {"protocolVersion", "capabilities", "serverInfo", "instructions"}
    assert isinstance(result["instructions"], str)
    assert result["instructions"].strip()


def test_the_instructions_hold_the_mark_of_each_of_the_four_statements():
    with _running_server() as child:
        text = _instructions_of(child)

    # The four statements, each read from the sentences that carry its mark as written.
    sentences = [sentence for sentence in text.split(". ") if sentence]
    assert any("KensaiApp" in sentence for sentence in sentences), "statement 1"
    assert any("journey" in sentence and "log" in sentence for sentence in sentences), "statement 2"
    assert any(
        "read_journey" in sentence and "read_change_step" in sentence for sentence in sentences
    ), "statement 3"
    assert any("ask_" in sentence for sentence in sentences), "statement 4"
    assert len(sentences) >= 4


def test_initialize_answers_the_same_instructions_every_time():
    with _running_server() as child:
        first = _instructions_of(child, "2025-11-25")
        second = child.ask(2, "initialize", {**INITIALIZE, "protocolVersion": "2024-11-05"})
        third = child.ask(3, "initialize", INITIALIZE)

    assert second["result"]["instructions"] == first
    assert third["result"]["instructions"] == first
