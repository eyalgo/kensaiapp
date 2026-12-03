"""Checks of the seven launcher tools against the real server, started as its own process.

Each test starts the server's start file as a child in its own body, one test through a link to it
in a host tree of its own, and talks to it over standard input and output. Five recording stand-ins
take the place of the owner's launchers: the tests point the server at them with --launchers-folder,
except the one that starts the server with no option and puts them where the server then looks for
the launchers. No test runs a real launcher.

The launcher names and the start tools' names are written out here, and the helpers that start the
server and stand in for the launchers come from server_test_support. That module imports
`kensai_mcp` and `build_server`, so importing this file imports the server too.
"""

from __future__ import annotations

import os
import signal
import sys
import time
from contextlib import suppress
from pathlib import Path

import pytest
from server_test_support import (
    EXIT_TIMEOUT_SECONDS,
    PACKAGE_ROOT,
    PROJECT,
    START_FILE,
    TOOLS_DIR,
    instance,
    stand_in,
    _ChildServer,
    _OwnerStandIns,
    _Session,
    _StandIn,
    _alive,
    _server,
    _structured,
)

STARTS = [
    ("start_walk", "walk"),
    ("start_change", "change"),
    ("start_build_idea", "build-idea"),
    ("start_product_docs", "product-docs"),
    ("start_prd_and_finish_line", "prd-and-finish-line"),
]
LAUNCHERS = [launcher for _, launcher in STARTS]
SEVEN = [name for name, _ in STARTS] + ["stop_launcher", "preview_launcher"]
RESULT_FIELDS = {
    "launcher",
    "instance_root",
    "exit_status",
    "signal",
    "launch_error",
    "stdout",
    "stderr",
}


def _text(reply: dict) -> str:
    return reply["result"]["content"][0]["text"]


def _arguments(tool: str, instance: Path, launcher: str | None = None, **more) -> dict:
    arguments = {"instance_root": str(instance), "project": PROJECT, **more}
    if tool in ("stop_launcher", "preview_launcher"):
        arguments["launcher"] = "walk" if launcher is None else launcher
    return arguments


@pytest.mark.parametrize(("tool", "launcher"), STARTS)
def test_each_start_tool_runs_its_launcher_once_with_the_project_alone_in_the_instance_root(
    stand_in, instance, tool, launcher
):
    owners = _OwnerStandIns.beside(stand_in)
    owners.answer(0, stdout=b"started the work\n")
    with _server(stand_in, instance, owner_launchers=owners) as session:
        started = _structured(session.call(tool, _arguments(tool, instance)))
        (made,) = owners.calls()
        owners.answer(1, stderr=b"refused: nothing to start\n")
        refused = _structured(session.call(tool, _arguments(tool, instance)))

    assert (made["launcher"], made["argv"]) == (launcher, [PROJECT])
    assert Path(made["cwd"]).resolve() == instance.resolve()
    assert set(started) == {*RESULT_FIELDS, "outcome"}
    assert (started["launcher"], started["outcome"]) == (launcher, "started")
    assert (started["exit_status"], started["stdout"]) == (0, "started the work\n")
    assert started["instance_root"] == str(instance)
    assert (refused["outcome"], refused["exit_status"]) == ("refused", 1)
    assert refused["stderr"] == "refused: nothing to start\n"
    assert refused["stdout"] == ""
    assert [call["launcher"] for call in owners.calls()] == [launcher, launcher]
    assert stand_in.calls() == []


@pytest.mark.parametrize("launcher", LAUNCHERS)
def test_the_stop_tool_runs_stop_for_each_launcher(stand_in, instance, launcher):
    owners = _OwnerStandIns.beside(stand_in)
    with _server(stand_in, instance, owner_launchers=owners) as session:
        stopped = _structured(
            session.call("stop_launcher", _arguments("stop_launcher", instance, launcher))
        )
        (made,) = owners.calls()
        owners.answer(1, stderr=b"nothing to stop\n")
        refused = _structured(
            session.call("stop_launcher", _arguments("stop_launcher", instance, launcher))
        )

    assert (made["launcher"], made["argv"]) == (launcher, [PROJECT, "--stop"])
    assert Path(made["cwd"]).resolve() == instance.resolve()
    assert (stopped["launcher"], stopped["outcome"], stopped["exit_status"]) == (
        launcher,
        "stopped",
        0,
    )
    assert (refused["outcome"], refused["exit_status"]) == ("refused", 1)
    assert refused["stderr"] == "nothing to stop\n"


@pytest.mark.parametrize("launcher", LAUNCHERS)
def test_the_preview_tool_runs_dry_run_for_each_launcher_and_returns_its_output_byte_for_byte(
    stand_in, instance, launcher
):
    out = b"first line\n    \n\tindented after a tab\nlast line, no newline"
    err = b"warning  with  two spaces\n"
    owners = _OwnerStandIns.beside(stand_in)
    owners.answer(0, stdout=out, stderr=err)
    with _server(stand_in, instance, owner_launchers=owners) as session:
        result = _structured(
            session.call("preview_launcher", _arguments("preview_launcher", instance, launcher))
        )

    (made,) = owners.calls()
    assert (made["launcher"], made["argv"]) == (launcher, [PROJECT, "--dry-run"])
    assert Path(made["cwd"]).resolve() == instance.resolve()
    assert set(result) == RESULT_FIELDS
    assert "outcome" not in result
    assert result["stdout"].encode("utf-8") == out
    assert result["stderr"].encode("utf-8") == err


@pytest.mark.parametrize(("launcher", "step"), [("walk", "specs"), ("change", "design")])
def test_a_walk_and_a_change_preview_carry_the_entry_step_the_stand_in_printed(
    stand_in, instance, launcher, step
):
    owners = _OwnerStandIns.beside(stand_in)
    owners.answer(0, stdout=f"{launcher}: entry step={step}\n".encode())
    with _server(stand_in, instance, owner_launchers=owners) as session:
        result = _structured(
            session.call("preview_launcher", _arguments("preview_launcher", instance, launcher))
        )

    assert result["stdout"] == f"{launcher}: entry step={step}\n"
    assert result["exit_status"] == 0


def test_a_start_result_arrives_while_a_process_the_stand_in_left_running_holds_its_streams(
    stand_in, instance
):
    owners = _OwnerStandIns.beside(stand_in)
    owners.answer(0, stdout=b"started\n", mode="leftover")
    try:
        with _server(stand_in, instance, owner_launchers=owners) as session:
            result = _structured(
                session.call("start_walk", _arguments("start_walk", instance))
            )

            assert (result["outcome"], result["exit_status"]) == ("started", 0)
            assert result["stdout"] == "started\n"
            child_pid = owners.child_pid
            os.kill(child_pid, signal.SIGUSR1)
            deadline = time.monotonic() + EXIT_TIMEOUT_SECONDS
            while time.monotonic() < deadline and _alive(child_pid):
                time.sleep(0.05)
            assert not _alive(child_pid)
    finally:
        with suppress(FileNotFoundError, ProcessLookupError, ValueError):
            os.kill(owners.child_pid, signal.SIGKILL)


def test_a_byte_that_is_not_utf_8_is_returned_as_u_fffd_and_every_other_byte_as_written(
    stand_in, instance
):
    owners = _OwnerStandIns.beside(stand_in)
    owners.answer(0, stdout=b"one\n\xff\ntwo\n", stderr=b"e\xc3\xa9\xfe\n")
    with _server(stand_in, instance, owner_launchers=owners) as session:
        result = _structured(
            session.call("preview_launcher", _arguments("preview_launcher", instance))
        )

    assert result["stdout"] == "one\n�\ntwo\n"
    assert result["stderr"] == "eé�\n"


def test_a_build_idea_preview_exiting_one_returns_the_exit_the_refusal_and_no_outcome(
    stand_in, instance
):
    refusal = b"build-idea: no refine report for widgets\n"
    owners = _OwnerStandIns.beside(stand_in)
    owners.answer(1, stderr=refusal)
    with _server(stand_in, instance, owner_launchers=owners) as session:
        reply = session.call(
            "preview_launcher", _arguments("preview_launcher", instance, "build-idea")
        )

    result = _structured(reply)
    assert result["exit_status"] == 1
    assert result["stderr"] == refusal.decode()
    assert result["stdout"] == ""
    assert "outcome" not in result


@pytest.mark.parametrize("tool", SEVEN)
def test_each_of_the_seven_refuses_bad_inputs_and_an_undeclared_input_and_runs_nothing(
    stand_in, instance, tool
):
    owners = _OwnerStandIns.beside(stand_in)
    has_launcher = tool in ("stop_launcher", "preview_launcher")
    base = _arguments(tool, instance)
    without_project = {key: value for key, value in base.items() if key != "project"}
    refused: dict[str, list[tuple[dict, str]]] = {
        "project": [
            (without_project, "project"),
            ({**base, "project": "--stop"}, "project"),
            ({**base, "project": "-x"}, "project"),
            ({**base, "project": "a/b"}, "project"),
            ({**base, "project": "a\\b"}, "project"),
            ({**base, "project": "."}, "project"),
            ({**base, "project": ""}, "project"),
        ],
        "undeclared": [({**base, "extra": "x"}, "'extra'")],
    }
    if has_launcher:
        without_launcher = {key: value for key, value in base.items() if key != "launcher"}
        refused["launcher"] = [
            (without_launcher, "launcher"),
            ({**base, "launcher": "skill"}, "launcher"),
            ({**base, "launcher": "product-card"}, "launcher"),
        ]
    else:
        refused["undeclared"].append(({**base, "launcher": "walk"}, "'launcher'"))

    with _server(stand_in, instance, owner_launchers=owners) as session:
        replies = [
            (session.call(tool, arguments), named)
            for cases in refused.values()
            for arguments, named in cases
        ]

    # Every refusal ends "No launcher was run.", so a message holding the word launcher anywhere
    # proves nothing: the input a refusal names is the one its message opens with.
    for reply, named in replies:
        assert reply["result"]["isError"] is True, named
        assert "structuredContent" not in reply["result"], named
        assert _text(reply).startswith(named), (named, _text(reply))
    assert owners.calls() == []
    assert stand_in.calls() == []


def test_a_call_with_no_instance_root_runs_in_the_found_root_and_is_refused_outside_every_instance(
    stand_in, instance, tmp_path
):
    (instance / "AGENTS.md").write_text("# agents\n", encoding="utf-8")
    below = instance / "system" / "projects" / PROJECT / "journey"
    bare = tmp_path / "bare"
    bare.mkdir()
    owners = _OwnerStandIns.beside(stand_in)
    arguments = {"project": PROJECT}

    with _server(stand_in, instance, cwd=below, owner_launchers=owners) as session:
        started = _structured(session.call("start_walk", arguments))
        previewed = _structured(session.call("preview_launcher", {**arguments, "launcher": "walk"}))
    with _server(stand_in, instance, cwd=bare, owner_launchers=owners) as session:
        refused = session.call("start_walk", arguments)["result"]

    assert started["outcome"] == "started"
    assert started["instance_root"] == str(instance.resolve())
    assert previewed["instance_root"] == str(instance.resolve())
    start, preview = owners.calls()
    assert Path(start["cwd"]).resolve() == instance.resolve()
    assert Path(preview["cwd"]).resolve() == instance.resolve()
    assert refused["isError"] is True
    assert "instance_root" in refused["content"][0]["text"]
    assert len(owners.calls()) == 2


def test_a_server_with_no_launchers_folder_runs_the_hosts_launcher_sh_which_is_itself_a_stand_in(
    tmp_path, instance
):
    # With nothing pointed, the server runs <core>/launchers/<name>/launcher.sh in the core/ that
    # holds the server file. The server file is reached through a link in a host tree of the
    # test's own, so the launcher found there is a stand-in and no real launcher can start.
    host = tmp_path / "host"
    (host / "core" / "tools").mkdir(parents=True)
    (host / "core" / "mcp").mkdir()
    (host / "core" / "mcp" / "kensai_mcp").symlink_to(PACKAGE_ROOT)
    linked_start = host / "core" / "mcp" / START_FILE.name
    linked_start.symlink_to(START_FILE)
    (host / "core" / "tools" / "skill_path.py").symlink_to(TOOLS_DIR / "skill_path.py")
    (host / "core" / "tools" / "seat.py").symlink_to(TOOLS_DIR / "seat.py")
    owners = _OwnerStandIns(host / "core")
    skill = _StandIn(host / "core" / "launchers" / "skill", name="launcher.sh")

    child = _ChildServer([sys.executable, "-B", str(linked_start)])
    try:
        session = _Session(child, instance)
        listed = [tool["name"] for tool in session.listed()]
        result = _structured(
            session.call("start_change", _arguments("start_change", instance))
        )
    finally:
        child.close()

    assert listed[-7:] == SEVEN
    assert (result["launcher"], result["outcome"]) == ("change", "started")
    (made,) = owners.calls()
    assert (made["launcher"], made["argv"]) == ("change", [PROJECT])
    assert skill.calls() == []


def test_a_relative_launchers_folder_is_taken_against_the_working_directory_the_server_starts_in(
    stand_in, instance
):
    # The option's help says a relative path is taken against the working directory the server
    # starts in. The server starts in the stand-ins' own folder, which is no instance root, and
    # is given the folder by its relative name, so only that reading finds the stand-ins.
    owners = _OwnerStandIns.beside(stand_in)
    relative = owners.folder.relative_to(owners.root)
    command = [sys.executable, "-B", str(START_FILE), "--launcher", str(stand_in.path)]
    command += ["--launchers-folder", str(relative)]

    child = _ChildServer(command, cwd=owners.root)
    try:
        session = _Session(child, instance)
        result = _structured(session.call("start_walk", _arguments("start_walk", instance)))
    finally:
        child.close()

    assert (result["launcher"], result["outcome"]) == ("walk", "started")
    (made,) = owners.calls()
    assert (made["launcher"], made["argv"]) == ("walk", [PROJECT])
    assert Path(made["cwd"]).resolve() == instance.resolve()
    assert stand_in.calls() == []


@pytest.mark.parametrize("tool", SEVEN)
def test_the_instance_tree_is_byte_identical_before_and_after_each_call(
    stand_in, instance, tool
):
    owners = _OwnerStandIns.beside(stand_in)
    with _server(stand_in, instance, owner_launchers=owners) as session:
        # `_Session.call` asserts the tree, folders and bytes, equal around each of these.
        session.call(tool, _arguments(tool, instance))
        owners.answer(1, stderr=b"refused\n")
        session.call(tool, _arguments(tool, instance))
        session.call(tool, {**_arguments(tool, instance), "extra": "x"})
        session.call(tool, {})

    assert len(owners.calls()) == 2

