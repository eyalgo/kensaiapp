"""The four checks of the read_change_step tool, made against the running server process."""

from __future__ import annotations

import json
import sys
from pathlib import Path

from chain_development import CHANGE_STEPS
from server_test_support import (
    INITIALIZE,
    PROJECT,
    START_FILE,
    TOOL,
    _NumberedChildServer,
    _open_session,
    _running_server,
)

STEP_NAMES = [step.id for step in CHANGE_STEPS]
# The step the first call finds the walk on, and the step that follows it in the chain's table.
FIRST_STEP, NEXT_STEP = STEP_NAMES[4], STEP_NAMES[5]


def _read_change_step(
    child: _NumberedChildServer, request_id: int, root: Path, project: str
) -> dict:
    reply = child.ask(
        request_id,
        "tools/call",
        {"name": TOOL, "arguments": {"instance_root": str(root), "project": project}},
    )
    assert "error" not in reply, reply["error"]
    assert reply["result"]["isError"] is False
    return reply["result"]["structuredContent"]


def _change_walk(step: str) -> dict:
    """A change walk with no end, waiting on one step, as test_chain_board builds a walk."""
    return {
        "audits": {},
        "chain_name": "change",
        "project": PROJECT,
        "key": "",
        "ended": None,
        "ended_reason": "",
        "pending": {step: {"step": step, "audited": None, "identity": ""}},
        "started_at": "2026-03-01T10:00:00+00:00",
    }


def _write_walk(root: Path, step: str) -> Path:
    state_file = root / "system" / "logs" / f"chain-change-{PROJECT}-state.json"
    state_file.parent.mkdir(parents=True, exist_ok=True)
    state_file.write_text(json.dumps(_change_walk(step)), encoding="utf-8")
    return state_file


def _build_instance(root: Path, step: str) -> Path:
    journey = root / "system" / "projects" / PROJECT / "journey" / "shukuba"
    journey.mkdir(parents=True)
    (journey / "README.md").write_text("# Shukuba\n", encoding="utf-8")
    station = "# A station\n\n## Reached when\nit is\n"
    (journey / "a-station.md").write_text(station, encoding="utf-8")
    return _write_walk(root, step)


def _tree_snapshot(tree: Path) -> dict[str, bytes | None]:
    return {
        str(path.relative_to(tree)): path.read_bytes() if path.is_file() else None
        for path in sorted(tree.rglob("*"))
    }


def test_check_1_the_server_lists_read_change_step_beside_read_journey():
    with _running_server() as child:
        child.ask(1, "initialize", INITIALIZE)
        child.send({"jsonrpc": "2.0", "method": "notifications/initialized"})
        listed = child.ask(2, "tools/list")

    assert {"read_journey", TOOL} < {tool["name"] for tool in listed["result"]["tools"]}


def test_check_2_the_step_returned_equals_the_step_the_test_wrote(tmp_path):
    _build_instance(tmp_path, FIRST_STEP)

    with _running_server() as child:
        _open_session(child)
        reading = _read_change_step(child, 3, tmp_path, PROJECT)

    assert reading["status"] == "running"
    assert [step["step"] for step in reading["steps"]] == [FIRST_STEP]


def test_check_3_the_same_process_returns_the_next_step_after_a_rewrite(tmp_path):
    _build_instance(tmp_path, FIRST_STEP)

    with _running_server() as child:
        _open_session(child)
        first = _read_change_step(child, 3, tmp_path, PROJECT)
        _write_walk(tmp_path, NEXT_STEP)
        second = _read_change_step(child, 4, tmp_path, PROJECT)

    assert NEXT_STEP == STEP_NAMES[STEP_NAMES.index(FIRST_STEP) + 1]
    assert [step["step"] for step in first["steps"]] == [FIRST_STEP]
    assert [step["step"] for step in second["steps"]] == [NEXT_STEP]


def test_check_4_each_call_leaves_the_temporary_tree_byte_identical(tmp_path):
    _build_instance(tmp_path, FIRST_STEP)

    with _running_server() as child:
        _open_session(child)
        before_first = _tree_snapshot(tmp_path)
        _read_change_step(child, 3, tmp_path, PROJECT)
        after_first = _tree_snapshot(tmp_path)
        _write_walk(tmp_path, NEXT_STEP)
        before_second = _tree_snapshot(tmp_path)
        _read_change_step(child, 4, tmp_path, PROJECT)
        after_second = _tree_snapshot(tmp_path)

    assert before_first and after_first == before_first
    assert after_second == before_second
    assert any(path.startswith("system/projects/widgets/journey") for path in before_first)


def test_a_project_with_no_state_file_is_no_state_file_and_the_next_call_is_answered(tmp_path):
    _build_instance(tmp_path, FIRST_STEP)

    with _running_server() as child:
        _open_session(child)
        absent = _read_change_step(child, 3, tmp_path, "ghost")
        answered = _read_change_step(child, 4, tmp_path, PROJECT)

    assert absent["status"] == "no-state-file"
    assert absent["steps"] == []
    assert answered["status"] == "running"


def test_read_change_step_with_no_root_answers_no_state_file_for_the_instance_it_started_in(
    tmp_path,
):
    root = tmp_path / "instance"
    (root / "system" / "projects").mkdir(parents=True)
    (root / "AGENTS.md").write_text("# agents\n", encoding="utf-8")

    # Started with --launcher pointing at a stand-in, as the server's other process tests are.
    stand_in = tmp_path / "stand-in"
    stand_in.write_text("#!/bin/sh\nexit 1\n", encoding="utf-8")
    stand_in.chmod(0o755)
    command = [sys.executable, "-B", str(START_FILE), "--launcher", str(stand_in)]

    with _running_server(cwd=root, command=command) as child:
        _open_session(child)
        reply = child.ask(
            3, "tools/call", {"name": TOOL, "arguments": {"project": PROJECT}}
        )

    result = reply["result"]
    assert result["isError"] is False
    assert result["structuredContent"]["status"] == "no-state-file"
    assert result["structuredContent"]["instance_root"] == str(root.resolve())
