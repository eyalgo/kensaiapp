"""Tests for the seven launcher tools, in process.

The runner is a checked mock handed through `launcher_tools`, so no launcher runs and no file is
read: each test calls a tool's handler and reads what it answers.
"""

from __future__ import annotations

from pathlib import Path
from unittest.mock import call, create_autospec

import pytest
from kensai_mcp.domain.journey.launcher_call import LauncherEnding
from kensai_mcp.domain.journey.mcp_stdio import Tool
from kensai_mcp.domain.journey.owner_launchers import (
    LAUNCHERS,
    LauncherOperation,
    LauncherRefusalReason,
    LauncherRefused,
    LauncherRunner,
)
from kensai_mcp.entrypoints.kensaiapp.server import (
    PREVIEW_LAUNCHER,
    STOP_LAUNCHER,
    launcher_tools,
    start_tool_name,
)

ROOT = "/some/instance"
DEFAULT_ROOT = Path("/found/instance")
START_NAMES = [
    "start_walk",
    "start_change",
    "start_build_idea",
    "start_product_docs",
    "start_prd_and_finish_line",
]
SEVEN = [*START_NAMES, "stop_launcher", "preview_launcher"]
MOVE_ASKING_HINTS = {
    "readOnlyHint": False,
    "destructiveHint": True,
    "idempotentHint": False,
    "openWorldHint": True,
}
PREVIEW_HINTS = {
    "readOnlyHint": True,
    "destructiveHint": False,
    "idempotentHint": True,
    "openWorldHint": True,
}
OUTPUT_PROPERTIES = [
    "launcher",
    "instance_root",
    "outcome",
    "exit_status",
    "signal",
    "launch_error",
    "stdout",
    "stderr",
]
REASON = LauncherRefusalReason
NO_ROOT_FOUND = (
    "instance_root is missing. No instance root was found at or above the server's working "
    "directory, so none could be used in its place. Give the absolute path of the instance root "
    "the launcher is to run in: the folder that holds system/projects/. No launcher was run."
)


def _runner():
    return create_autospec(LauncherRunner, spec_set=True, instance=True)


def _tools(runner=None, *, launchers=LAUNCHERS, default_root=DEFAULT_ROOT) -> dict[str, Tool]:
    tools = launcher_tools(launchers, runner or _runner(), default_root=default_root)
    return {tool.name: tool for tool in tools}


def _ending(exit_status=0, signal=None, stdout="out\n", stderr="err\n", launch_error=None):
    return LauncherEnding(
        exit_status=exit_status,
        signal=signal,
        stdout=stdout,
        stderr=stderr,
        launch_error=launch_error,
    )


def _arguments(tool_name: str, **overrides) -> dict:
    arguments = {"instance_root": ROOT, "project": "widgets"}
    if tool_name in (STOP_LAUNCHER, PREVIEW_LAUNCHER):
        arguments["launcher"] = "walk"
    return arguments | overrides


def test_launcher_tools_gives_the_seven_names_in_order_and_none_for_an_empty_tuple():
    assert [tool.name for tool in launcher_tools(LAUNCHERS, _runner(), default_root=None)] == SEVEN
    assert launcher_tools((), _runner(), default_root=None) == []
    assert [start_tool_name(name) for name in LAUNCHERS] == START_NAMES
    assert (STOP_LAUNCHER, PREVIEW_LAUNCHER) == ("stop_launcher", "preview_launcher")


def test_the_start_tools_declare_instance_root_and_project_and_require_project():
    tools = _tools()

    for name in START_NAMES:
        schema = tools[name].input_schema
        assert list(schema["properties"]) == ["instance_root", "project"], name
        assert schema["required"] == ["project"], name
        assert schema["additionalProperties"] is False, name
        for declared in schema["properties"].values():
            assert declared["type"] == "string"
            assert declared["description"]


def test_stop_and_preview_add_launcher_whose_enum_is_the_five_and_require_project_and_launcher():
    tools = _tools()

    for name in (STOP_LAUNCHER, PREVIEW_LAUNCHER):
        schema = tools[name].input_schema
        assert list(schema["properties"]) == ["instance_root", "project", "launcher"], name
        assert schema["required"] == ["project", "launcher"], name
        assert schema["additionalProperties"] is False, name
        assert schema["properties"]["launcher"]["enum"] == list(LAUNCHERS), name
        assert schema["properties"]["launcher"]["description"], name


def test_the_launcher_enum_is_the_tuple_handed_in_not_the_closed_list():
    tools = _tools(launchers=("change", "walk"))

    assert list(tools) == ["start_change", "start_walk", STOP_LAUNCHER, PREVIEW_LAUNCHER]
    assert tools[STOP_LAUNCHER].input_schema["properties"]["launcher"]["enum"] == ["change", "walk"]


def test_every_output_property_is_declared_and_required_per_tool():
    tools = _tools()

    for name in SEVEN:
        schema = tools[name].output_schema
        drop = "outcome" if name == PREVIEW_LAUNCHER else None
        expected = [p for p in OUTPUT_PROPERTIES if p != drop]
        assert list(schema["properties"]) == expected, name
        assert schema["required"] == expected, name
        properties = schema["properties"]
        assert properties["exit_status"] == {"type": ["integer", "null"]}
        assert properties["signal"] == {"type": ["integer", "null"]}
        assert properties["launch_error"] == {"type": ["string", "null"]}
        for text in ("launcher", "instance_root", "stdout", "stderr"):
            assert properties[text] == {"type": "string"}, (name, text)
    assert "outcome" not in tools[PREVIEW_LAUNCHER].output_schema["properties"]
    for name in START_NAMES:
        assert tools[name].output_schema["properties"]["outcome"]["enum"] == ["started", "refused"]
    assert tools[STOP_LAUNCHER].output_schema["properties"]["outcome"]["enum"] == [
        "stopped",
        "refused",
    ]


def test_the_hints_are_the_move_hints_for_start_and_stop_and_read_only_for_preview():
    tools = _tools()

    for name in [*START_NAMES, STOP_LAUNCHER]:
        assert tools[name].annotations == MOVE_ASKING_HINTS, name
    assert tools[PREVIEW_LAUNCHER].annotations == PREVIEW_HINTS


def test_each_tool_describes_the_launcher_it_runs_and_how():
    tools = _tools()

    for launcher, name in zip(LAUNCHERS, START_NAMES):
        description = tools[name].description
        assert f"launchers/{launcher}/launcher.sh <project>" in description
        assert "Started means the launcher started its work, not that the work was done" in (
            description
        )
    assert "--stop" in tools[STOP_LAUNCHER].description
    assert "--dry-run" in tools[PREVIEW_LAUNCHER].description
    assert "The result has no outcome." in tools[PREVIEW_LAUNCHER].description


@pytest.mark.parametrize(
    ("ending", "outcome"),
    [
        (_ending(0), "started"),
        (_ending(1, stdout="", stderr="no such project\n"), "refused"),
        (_ending(None, signal=15, stdout="", stderr=""), "refused"),
        (_ending(None, stdout="", stderr="", launch_error="No such file or directory"), "refused"),
    ],
)
def test_a_start_exiting_zero_is_started_and_any_other_ending_is_refused(ending, outcome):
    runner = _runner()
    runner.run.return_value = ending

    result = _tools(runner)["start_walk"].handler(_arguments("start_walk"))

    assert not result.is_error
    assert result.structured == {
        "launcher": "walk",
        "instance_root": ROOT,
        "outcome": outcome,
        "exit_status": ending.exit_status,
        "signal": ending.signal,
        "launch_error": ending.launch_error,
        "stdout": ending.stdout,
        "stderr": ending.stderr,
    }


@pytest.mark.parametrize(
    ("ending", "outcome"),
    [(_ending(0), "stopped"), (_ending(2, stdout="", stderr="held\n"), "refused")],
)
def test_a_stop_gives_stopped_or_refused(ending, outcome):
    runner = _runner()
    runner.run.return_value = ending

    result = _tools(runner)[STOP_LAUNCHER].handler(_arguments(STOP_LAUNCHER, launcher="build-idea"))

    assert result.structured["outcome"] == outcome
    assert result.structured["launcher"] == "build-idea"
    assert result.structured["exit_status"] == ending.exit_status
    assert result.structured["stderr"] == ending.stderr


def test_a_preview_gives_no_outcome_and_returns_a_non_zero_exit_as_it_came():
    runner = _runner()
    runner.run.side_effect = [_ending(0, stdout="walk: entry step=specs\n"), _ending(3, stdout="")]
    tool = _tools(runner)[PREVIEW_LAUNCHER]

    zero = tool.handler(_arguments(PREVIEW_LAUNCHER))
    non_zero = tool.handler(_arguments(PREVIEW_LAUNCHER))

    assert list(zero.structured) == [p for p in OUTPUT_PROPERTIES if p != "outcome"]
    assert zero.structured["stdout"] == "walk: entry step=specs\n"
    assert not non_zero.is_error
    assert "outcome" not in non_zero.structured
    assert non_zero.structured["exit_status"] == 3


def test_each_start_tool_hands_its_own_launcher_and_stop_and_preview_hand_the_value_through():
    runner = _runner()
    runner.run.return_value = _ending(0)
    tools = _tools(runner)

    for launcher, name in zip(LAUNCHERS, START_NAMES):
        tools[name].handler(_arguments(name))
    tools[STOP_LAUNCHER].handler(_arguments(STOP_LAUNCHER, launcher="product-docs"))
    tools[PREVIEW_LAUNCHER].handler(_arguments(PREVIEW_LAUNCHER, launcher="change"))

    root = Path(ROOT)
    assert runner.mock_calls == [
        *[
            call.run(LauncherOperation.START, root, {"project": "widgets", "launcher": launcher})
            for launcher in LAUNCHERS
        ],
        call.run(LauncherOperation.STOP, root, {"project": "widgets", "launcher": "product-docs"}),
        call.run(LauncherOperation.PREVIEW, root, {"project": "widgets", "launcher": "change"}),
    ]


def test_a_value_left_out_is_left_out_of_the_values_handed_to_the_runner():
    runner = _runner()
    runner.run.return_value = _ending(0)
    tools = _tools(runner)

    tools[STOP_LAUNCHER].handler({"instance_root": ROOT})
    tools["start_walk"].handler({"instance_root": ROOT})

    assert runner.mock_calls == [
        call.run(LauncherOperation.STOP, Path(ROOT), {}),
        call.run(LauncherOperation.START, Path(ROOT), {"launcher": "walk"}),
    ]


@pytest.mark.parametrize("tool_name", SEVEN)
def test_an_undeclared_input_is_refused_naming_it_with_the_tools_inputs(tool_name):
    runner = _runner()
    tool = _tools(runner)[tool_name]
    inputs = (
        "instance_root, project and launcher"
        if tool_name in (STOP_LAUNCHER, PREVIEW_LAUNCHER)
        else "instance_root and project"
    )

    result = tool.handler(_arguments(tool_name, provider="codex", another="x"))

    assert result.is_error
    assert result.message == (
        f"'another' is not an input of this tool. Its inputs are {inputs}. No launcher was run."
    )
    assert runner.mock_calls == []


def test_launcher_is_an_undeclared_input_of_a_start_tool():
    runner = _runner()

    result = _tools(runner)["start_walk"].handler(_arguments("start_walk", launcher="walk"))

    assert result.message == (
        "'launcher' is not an input of this tool. Its inputs are instance_root and project. "
        "No launcher was run."
    )
    assert runner.mock_calls == []


@pytest.mark.parametrize(
    ("arguments", "message_part"),
    [
        ({"instance_root": "relative/root", "project": "p"}, "instance_root 'relative/root'"),
        ({"instance_root": 5, "project": "p"}, "instance_root must be a string"),
        ({"project": "p"}, NO_ROOT_FOUND),
    ],
)
def test_a_bad_or_missing_root_with_no_default_is_refused_naming_instance_root(
    arguments, message_part
):
    runner = _runner()
    tool = launcher_tools(LAUNCHERS, runner, default_root=None)[0]

    result = tool.handler(arguments)

    assert result.is_error
    assert message_part in result.message
    assert runner.mock_calls == []


@pytest.mark.parametrize(
    ("reason", "refused_input", "arguments", "message"),
    [
        (
            REASON.HOLDS_A_NUL,
            "instance_root",
            {"instance_root": "/a\0b", "project": "p", "launcher": "walk"},
            "instance_root holds a NUL character, which no working directory can hold. "
            "No launcher was run.",
        ),
        (
            REASON.MISSING,
            "project",
            {"launcher": "walk"},
            "project is missing. Give the name of one folder directly under system/projects/ in "
            "the instance root. No launcher was run.",
        ),
        (
            REASON.NOT_A_STRING,
            "project",
            {"project": 4, "launcher": "walk"},
            "project must be a string holding one folder name under system/projects/. "
            "No launcher was run.",
        ),
        (
            REASON.EMPTY,
            "project",
            {"project": "", "launcher": "walk"},
            "project is empty. Give the name of one folder directly under system/projects/ in "
            "the instance root. No launcher was run.",
        ),
        (
            REASON.IS_DOT,
            "project",
            {"project": "..", "launcher": "walk"},
            "project '..' is not a project name. Give the name of one folder directly under "
            "system/projects/, not '.' or '..'. No launcher was run.",
        ),
        (
            REASON.HOLDS_A_SEPARATOR,
            "project",
            {"project": "a/b", "launcher": "walk"},
            "project 'a/b' holds a '/' or a '\\'. Give one folder name directly under "
            "system/projects/, not a path. No launcher was run.",
        ),
        (
            REASON.HOLDS_A_NUL,
            "project",
            {"project": "a\0b", "launcher": "walk"},
            "project holds a NUL character, which a launcher cannot be given. "
            "No launcher was run.",
        ),
        (
            REASON.LOOKS_LIKE_A_FLAG,
            "project",
            {"project": "--stop", "launcher": "walk"},
            "project '--stop' begins with \"-\". A name given to a launcher may not, because the "
            "launcher could take it for one of its own options. Give the name of one folder "
            "directly under system/projects/. No launcher was run.",
        ),
        (
            REASON.MISSING,
            "launcher",
            {"project": "p"},
            "launcher is missing. Give the name of one of the five launchers: walk, change, "
            "build-idea, product-docs or prd-and-finish-line. No launcher was run.",
        ),
        (
            REASON.NOT_A_STRING,
            "launcher",
            {"project": "p", "launcher": 1},
            "launcher must be a string naming one of the five launchers: walk, change, "
            "build-idea, product-docs or prd-and-finish-line. No launcher was run.",
        ),
        (
            REASON.NOT_A_LAUNCHER,
            "launcher",
            {"project": "p", "launcher": "skill"},
            "launcher 'skill' is not one of the five launchers this tool runs: walk, change, "
            "build-idea, product-docs or prd-and-finish-line. No launcher was run.",
        ),
    ],
)
def test_a_refusal_names_its_input(reason, refused_input, arguments, message):
    runner = _runner()
    runner.run.return_value = LauncherRefused(reason, refused_input)
    tool = _tools(runner)[STOP_LAUNCHER]

    result = tool.handler({"instance_root": ROOT, **arguments})

    assert result.is_error
    assert result.message == message
    assert result.message.split()[0] in {"instance_root", "project", "launcher"}
    assert result.message.split()[0] == refused_input


def test_a_refused_call_makes_no_runner_call():
    runner = _runner()
    tools = _tools(runner)

    for name in SEVEN:
        assert tools[name].handler(_arguments(name, provider="x")).is_error
        assert tools[name].handler({"instance_root": "relative", "project": "p"}).is_error
    assert runner.mock_calls == []


def test_a_call_with_no_instance_root_hands_the_runner_the_default_root_and_the_result_names_it():
    runner = _runner()
    runner.run.return_value = _ending(0)

    result = _tools(runner)["start_change"].handler({"project": "widgets"})

    assert runner.mock_calls == [
        call.run(
            LauncherOperation.START, DEFAULT_ROOT, {"project": "widgets", "launcher": "change"}
        )
    ]
    assert result.structured["instance_root"] == str(DEFAULT_ROOT)
