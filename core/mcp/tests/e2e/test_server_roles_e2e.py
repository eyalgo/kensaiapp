"""Checks of which tools a start of the journey server lists, through the real server started as its
own process: its --role option and the seat stamp.

Every start goes through `_server`, which gives each start its own role and its own stamp.
"""

from __future__ import annotations

import sys

import pytest
from server_test_support import (
    ALL_TOOLS,
    BASE_TOOLS,
    INITIALIZE,
    LAUNCHER_TOOLS,
    LISTED_READING_TOOLS,
    PM_MOVES,
    PRINCIPAL_PM_MOVES,
    PROJECT,
    SCRUM_MASTER_MOVES,
    STAMP,
    START_FILE,
    instance,
    stand_in,
    _ChildServer,
    _OwnerStandIns,
    _server,
    _suite_environment_without_the_stamp,
)

UNKNOWN_TOOL = (
    "There is no tool named '{name}'. Call tools/list to see the tools this server holds."
)
INVALID_PARAMS = -32602


def _names(session) -> list[str]:
    return [tool["name"] for tool in session.listed()]


def _unknown_tool_error(session, name: str) -> dict:
    reply = session.child.ask("tools/call", {"name": name, "arguments": {"project": PROJECT}})
    return reply["error"]


# Layer 5 — the real server, started as a process.


def test_role_pm_lists_the_reading_tools_and_the_seven_pm_moves_in_order(stand_in, instance):
    with _server(stand_in, instance, role="pm") as session:
        assert _names(session) == [*LISTED_READING_TOOLS, *PM_MOVES]


def test_role_scrum_master_lists_the_reading_tools_and_its_two_moves(stand_in, instance):
    with _server(stand_in, instance, role="scrum-master") as session:
        assert _names(session) == [*LISTED_READING_TOOLS, *SCRUM_MASTER_MOVES]


def test_role_principal_pm_lists_the_reading_tools_and_its_three_moves(stand_in, instance):
    with _server(stand_in, instance, role="principal-pm") as session:
        assert _names(session) == [*LISTED_READING_TOOLS, *PRINCIPAL_PM_MOVES]


def test_a_stamp_naming_a_seat_outside_the_move_set_lists_no_tool_and_still_initializes(stand_in):
    environment = {**_suite_environment_without_the_stamp(), STAMP: "developer"}
    command = [sys.executable, "-B", str(START_FILE), "--launcher", str(stand_in.path)]
    child = _ChildServer(command, env=environment)
    try:
        initialized = child.ask("initialize", INITIALIZE)
        child.send({"jsonrpc": "2.0", "method": "notifications/initialized"})
        listed = child.ask("tools/list")
    finally:
        child.close()

    assert initialized["result"]["serverInfo"]["name"] == "kensaiapp"
    assert listed["result"] == {"tools": []}


def test_a_stamp_naming_a_move_seat_lists_no_tool(stand_in, instance):
    with _server(stand_in, instance, stamp="pm") as session:
        assert session.listed() == []


def test_a_stamp_and_a_role_together_list_no_tool(stand_in, instance):
    with _server(stand_in, instance, role="pm", stamp="pm") as session:
        assert session.listed() == []


def test_a_call_to_a_move_of_another_seat_is_refused_as_unknown(stand_in, instance):
    with _server(stand_in, instance, role="scrum-master") as session:
        error = _unknown_tool_error(session, "ask_tobiishi_open")

        assert error["code"] == INVALID_PARAMS
        assert error["message"] == UNKNOWN_TOOL.format(name="ask_tobiishi_open")
    assert stand_in.calls() == []


def test_a_principal_pm_stamp_lists_no_tool_and_refuses_ask_product_fdr_as_unknown(
    stand_in, instance
):
    with _server(stand_in, instance, stamp="principal-pm") as session:
        listed = session.listed()
        error = _unknown_tool_error(session, "ask_product_fdr")

    assert listed == []
    assert error["code"] == INVALID_PARAMS
    assert error["message"] == UNKNOWN_TOOL.format(name="ask_product_fdr")
    assert stand_in.calls() == []


def test_a_call_under_a_stamp_is_refused_as_unknown(stand_in, instance):
    with _server(stand_in, instance, stamp="developer") as session:
        error = _unknown_tool_error(session, "ask_shukuba_retire")

        assert error["code"] == INVALID_PARAMS
        assert error["message"] == UNKNOWN_TOOL.format(name="ask_shukuba_retire")
    assert stand_in.calls() == []


def test_one_start_answers_the_same_listing_twice(stand_in, instance):
    with _server(stand_in, instance, role="pm") as session:
        first, second = session.listed(), session.listed()

    assert [tool["name"] for tool in first] == [*LISTED_READING_TOOLS, *PM_MOVES]
    assert second == first


def test_a_start_with_no_role_and_no_stamp_lists_the_base_fifteen_then_the_seven(
    stand_in, instance
):
    with _server(stand_in, instance) as session:
        names = _names(session)

    assert names == ALL_TOOLS
    assert len(BASE_TOOLS) == 15
    assert BASE_TOOLS[-1] == "ask_product_fdr"
    assert names[:15] == BASE_TOOLS
    assert names[15:] == [
        "start_walk",
        "start_change",
        "start_build_idea",
        "start_product_docs",
        "start_prd_and_finish_line",
        "stop_launcher",
        "preview_launcher",
    ]


@pytest.mark.parametrize(
    ("role", "listing"),
    [
        ("pm", [*LISTED_READING_TOOLS, *PM_MOVES]),
        ("principal-pm", [*LISTED_READING_TOOLS, *PRINCIPAL_PM_MOVES]),
        ("scrum-master", [*LISTED_READING_TOOLS, *SCRUM_MASTER_MOVES]),
        ("developer", LISTED_READING_TOOLS),
    ],
)
def test_a_start_given_a_role_lists_what_it_listed_at_the_base_and_no_launcher_tool(
    stand_in, instance, role, listing
):
    with _server(stand_in, instance, role=role) as session:
        names = _names(session)

    assert names == listing
    assert not set(names) & set(LAUNCHER_TOOLS)


@pytest.mark.parametrize("role", [None, "pm", "principal-pm", "scrum-master", "developer"])
def test_a_stamp_lists_no_tool_and_each_of_the_seven_is_unknown_and_runs_nothing(
    stand_in, instance, role
):
    owners = _OwnerStandIns.beside(stand_in)
    with _server(
        stand_in, instance, role=role, stamp="developer", owner_launchers=owners
    ) as session:
        listed = session.listed()
        errors = {name: _unknown_tool_error(session, name) for name in LAUNCHER_TOOLS}

    assert listed == []
    for name, error in errors.items():
        assert error["code"] == INVALID_PARAMS, name
        assert error["message"] == UNKNOWN_TOOL.format(name=name), name
    assert owners.calls() == []
    assert stand_in.calls() == []


@pytest.mark.parametrize("role", ["pm", "principal-pm", "scrum-master", "developer"])
def test_a_call_to_start_walk_where_the_start_does_not_list_it_is_answered_as_an_unknown_tool(
    stand_in, instance, role
):
    owners = _OwnerStandIns.beside(stand_in)
    with _server(stand_in, instance, role=role, owner_launchers=owners) as session:
        error = _unknown_tool_error(session, "start_walk")

    assert error["code"] == INVALID_PARAMS
    assert error["message"] == UNKNOWN_TOOL.format(name="start_walk")
    assert owners.calls() == []


def test_a_role_changes_no_listed_tool_and_no_answer(stand_in, instance):
    with _server(stand_in, instance) as everything:
        every_tool = {tool["name"]: tool for tool in everything.listed()}
        every_answer = everything.call(
            "read_journey", {"project": PROJECT, "instance_root": str(instance)}
        )["result"]["structuredContent"]
    with _server(stand_in, instance, role="pm") as pm:
        for tool in pm.listed():
            assert tool == every_tool[tool["name"]]
        pm_answer = pm.call("read_journey", {"project": PROJECT, "instance_root": str(instance)})[
            "result"
        ]["structuredContent"]

    assert pm_answer == every_answer


def test_the_suites_own_stamp_is_not_inherited_by_a_started_server(stand_in, instance, monkeypatch):
    monkeypatch.setenv(STAMP, "product-owner")

    with _server(stand_in, instance) as session:
        assert _names(session) == ALL_TOOLS


def test_the_instructions_name_each_kind_and_every_listed_tool_falls_under_one(
    stand_in, instance
):
    with _server(stand_in, instance) as session:
        names = _names(session)
        instructions = session.child.ask("initialize", INITIALIZE)["result"]["instructions"]

    for kind in ("ask_", "start_", "stop_launcher", "preview_launcher"):
        assert kind in instructions
    for name in names:
        assert (
            name in LISTED_READING_TOOLS
            or name.startswith(("ask_", "start_"))
            or name in ("stop_launcher", "preview_launcher")
        ), name
        # A reading tool is named in the instructions; every other kind is named by its mark.
        if name in LISTED_READING_TOOLS:
            assert name in instructions, name


@pytest.mark.parametrize("role", ["developer", ""])
def test_a_role_outside_the_three_lists_only_the_reading_tools_at_process_level(
    stand_in, instance, role
):
    with _server(stand_in, instance, role=role) as session:
        assert _names(session) == LISTED_READING_TOOLS
