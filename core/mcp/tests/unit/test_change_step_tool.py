"""Tests for the read_change_step tool in the server, and the server's tool list."""

from __future__ import annotations

from pathlib import Path
from unittest.mock import call, create_autospec

import pytest
from kensai_mcp.domain.journey.change_step_reading import (
    ChangeStatus,
    ChangeStepReader,
    ChangeStepReading,
    PendingStep,
)
from kensai_mcp.domain.journey.journey_moves import Argument, MoveAsker, MoveDeclaration
from kensai_mcp.domain.journey.journey_reading import JourneyReader
from kensai_mcp.domain.journey.owner_launchers import LauncherRunner
from kensai_mcp.domain.journey.refine_reports_reading import RefineReportReader
from kensai_mcp.entrypoints.kensaiapp.server import (
    READ_CHANGE_STEP,
    change_step_tools,
    journey_tools,
    server_tools,
)
from kensai_mcp.domain.journey.walk_states_reading import WalkStatesReader

ROOT = "/some/instance"
PROJECT = "widgets"
STATE_FILE = Path(ROOT) / "system" / "logs" / "chain-change-widgets-state.json"
GOOD_ARGUMENTS = {"instance_root": ROOT, "project": PROJECT}
READ_ONLY_HINTS = {
    "readOnlyHint": True,
    "destructiveHint": False,
    "idempotentHint": True,
    "openWorldHint": False,
}
# The text read_journey answers with when no instance_root is given and none is found.
READ_JOURNEY_NO_ROOT_FOUND = (
    "instance_root is missing. "
    "No instance root was found at or above the server's working directory, "
    "so none could be used in its place. "
    "Give the absolute path of the instance root whose project's journey you want to read."
)


def _reader():
    """A checked mock of the reader: it refuses a call the real class would refuse."""
    return create_autospec(ChangeStepReader, spec_set=True, instance=True)


def _tool(reader, default_root: Path | None = None):
    (tool,) = change_step_tools(reader, default_root=default_root)
    return tool


def _reading(status=ChangeStatus.RUNNING, steps=(PendingStep("plan", "plan"),)):
    return ChangeStepReading(
        project=PROJECT,
        instance_root=Path(ROOT),
        state_file=STATE_FILE,
        status=status,
        steps=steps if status is ChangeStatus.RUNNING else (),
    )


def test_the_new_tool_carries_the_four_read_only_annotations():
    tool = _tool(_reader())

    assert tool.name == READ_CHANGE_STEP == "read_change_step"
    assert tool.annotations == READ_ONLY_HINTS


def test_the_input_schema_requires_the_project_holds_the_root_and_forbids_others():
    schema = _tool(_reader()).input_schema

    assert schema["type"] == "object"
    assert set(schema["properties"]) == {"instance_root", "project"}
    assert all(spec["type"] == "string" for spec in schema["properties"].values())
    assert all(spec["description"] for spec in schema["properties"].values())
    assert schema["required"] == ["project"]
    assert "Leave it out" in schema["properties"]["instance_root"]["description"]
    assert schema["additionalProperties"] is False


def test_the_output_schema_names_every_result_key_and_its_status_enum_is_the_six_values():
    reader = _reader()
    reader.read.return_value = _reading(steps=(PendingStep("audit", "audit-x"),))
    tool = _tool(reader)

    structured = tool.handler(dict(GOOD_ARGUMENTS)).structured

    declared = tool.output_schema["properties"]
    assert set(structured) == set(declared)
    assert set(tool.output_schema["required"]) == set(declared)
    assert declared["status"]["enum"] == [status.value for status in ChangeStatus]
    step_properties = declared["steps"]["items"]["properties"]
    assert structured["steps"]
    assert all(set(item) == set(step_properties) for item in structured["steps"])


def test_a_non_string_or_relative_instance_root_is_refused_naming_it_and_a_missing_one_with_no_default_is_refused():
    reader = _reader()
    handler = _tool(reader).handler

    for arguments in (
        {"project": PROJECT},
        {"instance_root": 5, "project": PROJECT},
        {"instance_root": "relative/path", "project": PROJECT},
        {"instance_root": "", "project": PROJECT},
    ):
        result = handler(arguments)

        assert result.is_error, arguments
        assert "instance_root" in result.message, arguments
    assert reader.mock_calls == []


def test_a_missing_empty_dot_dotdot_slashed_or_backslashed_project_is_refused_naming_it():
    reader = _reader()
    handler = _tool(reader).handler

    for project in (None, 5, "", ".", "..", "a/b", "a\\b"):
        arguments = {"instance_root": ROOT}
        if project is not None:
            arguments["project"] = project

        result = handler(arguments)

        assert result.is_error, project
        assert "project" in result.message, project
    assert reader.mock_calls == []


def test_an_argument_the_schema_does_not_declare_is_refused_naming_it():
    reader = _reader()

    result = _tool(reader).handler({**GOOD_ARGUMENTS, "surprise": 1})

    assert result.is_error
    assert "surprise" in result.message
    assert reader.mock_calls == []


def test_the_missing_root_message_of_the_new_tool_does_not_name_a_journey():
    result = _tool(_reader(), default_root=None).handler({"project": PROJECT})

    assert result.message != READ_JOURNEY_NO_ROOT_FOUND
    assert "journey" not in result.message.lower()
    assert "instance_root" in result.message


def test_a_call_with_no_instance_root_and_a_default_reads_once_from_the_default():
    reader = _reader()
    reader.read.return_value = _reading()

    result = _tool(reader, default_root=Path(ROOT)).handler({"project": PROJECT})

    assert not result.is_error
    assert reader.mock_calls == [call.read(Path(ROOT), PROJECT)]
    assert result.structured["instance_root"] == ROOT


def test_the_instance_root_key_null_is_refused_while_a_default_exists_and_nothing_is_read():
    reader = _reader()

    result = _tool(reader, default_root=Path(ROOT)).handler(
        {"instance_root": None, "project": PROJECT}
    )

    assert result.is_error
    assert result.message == "instance_root must be a string holding an absolute path."
    assert reader.mock_calls == []


def test_an_absolute_instance_root_other_than_the_default_reads_the_named_root():
    reader = _reader()
    reader.read.return_value = _reading()

    _tool(reader, default_root=Path(ROOT)).handler(
        {"instance_root": "/another/instance", "project": PROJECT}
    )

    assert reader.mock_calls == [call.read(Path("/another/instance"), PROJECT)]


def test_a_valid_call_reads_once_with_the_given_root_and_project():
    reader = _reader()
    reader.read.return_value = _reading()

    result = _tool(reader).handler(dict(GOOD_ARGUMENTS))

    assert not result.is_error
    assert reader.mock_calls == [call.read(Path(ROOT), PROJECT)]


def test_a_running_reading_becomes_the_structured_result_with_its_steps_in_order():
    reader = _reader()
    reader.read.return_value = _reading(
        steps=(PendingStep("plan", "plan"), PendingStep("audit", "audit-development-design"))
    )

    structured = _tool(reader).handler(dict(GOOD_ARGUMENTS)).structured

    assert structured == {
        "project": PROJECT,
        "instance_root": ROOT,
        "state_file": str(STATE_FILE),
        "status": "running",
        "change": None,
        "steps": [
            {"step": "plan", "run": "plan"},
            {"step": "audit", "run": "audit-development-design"},
        ],
    }
    assert type(structured["status"]) is str
    assert Path(structured["state_file"]).is_absolute()


def test_the_change_the_reading_names_is_in_the_structured_result():
    reader = _reader()
    reader.read.return_value = ChangeStepReading(
        PROJECT, Path(ROOT), STATE_FILE, ChangeStatus.RUNNING, (), "2026-11-26_x"
    )

    assert _tool(reader).handler(dict(GOOD_ARGUMENTS)).structured["change"] == "2026-11-26_x"


def test_a_no_state_file_reading_is_a_result_not_a_refusal():
    reader = _reader()
    handler = _tool(reader).handler

    for status in ChangeStatus:
        if status is ChangeStatus.RUNNING:
            continue
        reader.read.return_value = _reading(status)

        result = handler(dict(GOOD_ARGUMENTS))

        assert not result.is_error, status
        assert result.structured["status"] == status.value
        assert result.structured["steps"] == []


def test_any_exception_from_the_reader_is_not_caught_by_the_handler():
    reader = _reader()
    reader.read.side_effect = RuntimeError("a defect, not an input problem")

    with pytest.raises(RuntimeError, match="a defect"):
        _tool(reader).handler(dict(GOOD_ARGUMENTS))


def test_server_tools_lists_read_journey_then_read_change_step_ahead_of_the_move_tools():
    tools = server_tools(
        journey_reader=create_autospec(JourneyReader, spec_set=True, instance=True),
        change_step_reader=_reader(),
        walk_states_reader=create_autospec(WalkStatesReader, spec_set=True, instance=True),
        refine_report_reader=create_autospec(RefineReportReader, spec_set=True, instance=True),
        moves=(MoveDeclaration("shukuba-retire", "scrum-master", (Argument("project", True),)),),
        move_asker=create_autospec(MoveAsker, spec_set=True, instance=True),
        launchers=(),
        launcher_runner=create_autospec(LauncherRunner, spec_set=True, instance=True),
        default_root=None,
    )

    names = [tool.name for tool in tools]
    assert names[:2] == ["read_journey", "read_change_step"]
    assert len(names) > 2


def test_read_journeys_no_root_found_message_says_none_was_found_and_asks_for_the_path():
    reader = create_autospec(JourneyReader, spec_set=True, instance=True)
    (tool,) = journey_tools(reader, default_root=None)

    result = tool.handler({"project": "demo"})

    assert result.message == READ_JOURNEY_NO_ROOT_FOUND
    assert "instance_root" in result.message
    assert "No instance root was found at or above the server's working directory" in result.message
    assert "absolute path" in result.message
    assert reader.mock_calls == []
