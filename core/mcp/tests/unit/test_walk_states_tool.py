"""Tests for the read_walk_states tool: its inputs, its refusals, its schemas and its layout.

The tool is built here with `walk_states_tools` alone. Listing it among the server's tools is
`e2e/test_walk_states_server_e2e.py`'s concern.
"""

from __future__ import annotations

import json
from pathlib import Path
from unittest.mock import create_autospec

import pytest
from kensai_mcp.adapters.journey import DiskChangeStateFiles, DiskJourneyFiles
from kensai_mcp.domain.journey.change_step_reading import ChangeStepReader, PendingStep
from kensai_mcp.domain.journey.journey_moves import MoveAsker
from kensai_mcp.domain.journey.journey_reading import JourneyReader
from kensai_mcp.domain.journey.launcher_call import LauncherEnding
from kensai_mcp.domain.journey.owner_launchers import LauncherRunner
from kensai_mcp.domain.journey.launcher_call import LauncherProcess
from kensai_mcp.domain.journey.refine_reports_reading import (
    NextMove,
    RefineReport,
    RefineReportReader,
    ReportKind,
)
from kensai_mcp.entrypoints.kensaiapp.server import (
    READ_CHANGE_STEP,
    READ_WALK_STATES,
    server_tools,
    walk_states_tools,
)
from kensai_mcp.domain.journey.walk_states_reading import (
    DocumentStep,
    QueueRowStep,
    WalkCase,
    WalkKind,
    WalkState,
    WalkStatesReader,
    WalkStatesReading,
)

ROOT = "/some/instance"
PROJECT = "widgets"
LOGS = Path(ROOT) / "system" / "logs"
GOOD_ARGUMENTS = {"instance_root": ROOT, "project": PROJECT}
READ_ONLY_HINTS = {
    "readOnlyHint": True,
    "destructiveHint": False,
    "idempotentHint": True,
    "openWorldHint": False,
}
NO_ROOT_FOUND = (
    "instance_root is missing. "
    "No instance root was found at or above the server's working directory, "
    "so none could be used in its place. "
    "Give the absolute path of the instance root whose project's walks and refine reports "
    "you want to read."
)
LAST_SENTENCE = "The tool only reads, and it writes no file."
NO_HISTORY = LauncherEnding(
    exit_status=128, signal=None, stdout="", stderr="not a repository", launch_error=None
)


def _readers():
    """Checked mocks of both readers: each refuses a call the real class would refuse."""
    return (
        create_autospec(WalkStatesReader, spec_set=True, instance=True),
        create_autospec(RefineReportReader, spec_set=True, instance=True),
    )


def _tool(walk_states_reader, refine_report_reader, default_root: Path | None = None):
    (tool,) = walk_states_tools(walk_states_reader, refine_report_reader, default_root=default_root)
    return tool


def _entry(kind: WalkKind, case=WalkCase.NO_STATE_FILE, end=None, reason=None, steps=()):
    path = LOGS / f"{kind.value}-state.json"
    return WalkState(kind, path, case, end, reason, steps)


def _reading(*walks: WalkState) -> WalkStatesReading:
    return WalkStatesReading(PROJECT, Path(ROOT), walks or tuple(_entry(kind) for kind in WalkKind))


def _row(number="1", move="close the station", source="Considered row 1") -> NextMove:
    return NextMove(number, move, "Scrum Master", "`launcher.sh shukuba-retire x`", "—", source)


def _report(written_at=0, readable=True, next_moves=()) -> RefineReport:
    folder = Path(ROOT) / "system" / "projects" / PROJECT / "docs" / "nemawashi-refine"
    path = folder / "s_report.md"
    return RefineReport(path, ReportKind.NEMAWASHI_REFINE, written_at, readable, tuple(next_moves))


def test_a_call_with_no_instance_root_reads_the_default_root():
    walk_reader, report_reader = _readers()
    walk_reader.read.return_value = _reading()
    report_reader.latest.return_value = None
    default_root = Path("/the/default/root")

    result = _tool(walk_reader, report_reader, default_root).handler({"project": PROJECT})

    assert not result.is_error
    assert walk_reader.read.call_args.args == (default_root, PROJECT)
    assert report_reader.latest.call_args.args == (default_root, PROJECT)


def test_a_relative_instance_root_is_refused_and_no_reader_is_called():
    walk_reader, report_reader = _readers()

    result = _tool(walk_reader, report_reader).handler(
        {"instance_root": "rel/path", "project": PROJECT}
    )

    assert result.is_error
    assert "instance_root" in result.message
    assert "rel/path" in result.message
    assert walk_reader.mock_calls == []
    assert report_reader.mock_calls == []


@pytest.mark.parametrize("project", ["../x", "", ".", "..", "a/b", "a\\b"])
def test_a_project_that_could_name_another_folder_is_refused(project):
    walk_reader, report_reader = _readers()

    result = _tool(walk_reader, report_reader).handler(
        {"instance_root": ROOT, "project": project}
    )

    assert result.is_error
    assert "project" in result.message
    assert walk_reader.mock_calls == []
    assert report_reader.mock_calls == []


def test_an_undeclared_input_is_refused_and_named():
    walk_reader, report_reader = _readers()

    result = _tool(walk_reader, report_reader).handler({**GOOD_ARGUMENTS, "foo": 1})

    assert result.is_error
    assert "foo" in result.message
    assert walk_reader.mock_calls == []
    assert report_reader.mock_calls == []


def test_a_call_with_no_instance_root_and_no_default_is_refused_naming_instance_root():
    walk_reader, report_reader = _readers()

    result = _tool(walk_reader, report_reader, None).handler({"project": PROJECT})

    assert result.is_error
    assert result.message == NO_ROOT_FOUND
    assert "instance_root" in result.message
    assert "absolute path" in result.message
    assert walk_reader.mock_calls == []
    assert report_reader.mock_calls == []


def test_the_tool_carries_the_four_read_only_hints():
    tool = _tool(*_readers())

    assert tool.name == READ_WALK_STATES == "read_walk_states"
    assert tool.annotations == READ_ONLY_HINTS


def test_the_input_schema_declares_instance_root_optional_project_required_and_no_other_input():
    schema = _tool(*_readers()).input_schema

    assert schema["type"] == "object"
    assert set(schema["properties"]) == {"instance_root", "project"}
    assert all(spec["type"] == "string" for spec in schema["properties"].values())
    assert all(spec["description"] for spec in schema["properties"].values())
    assert schema["required"] == ["project"]
    assert schema["additionalProperties"] is False


def test_the_output_schema_requires_the_five_outputs_and_a_result_is_laid_out_by_it():
    walk_reader, report_reader = _readers()
    every_case = (
        _entry(WalkKind.WALK, WalkCase.RUNNING, steps=(PendingStep("specs", "specs-1"),)),
        _entry(WalkKind.CHANGE, WalkCase.ENDED, end="halted", reason="halted at design"),
        _entry(
            WalkKind.BUILD_IDEA,
            WalkCase.RUNNING,
            steps=(QueueRowStep("2", "walk the next change"), QueueRowStep("3", None)),
        ),
        _entry(WalkKind.PRODUCT_DOCS, WalkCase.RUNNING, steps=(DocumentStep("SRS"),)),
    )
    walk_reader.read.return_value = _reading(*every_case)
    report_reader.latest.return_value = _report(next_moves=(_row(),))
    tool = _tool(walk_reader, report_reader)

    structured = tool.handler(dict(GOOD_ARGUMENTS)).structured

    declared = tool.output_schema["properties"]
    assert list(declared) == ["project", "instance_root", "walks", "latest_report", "next_moves"]
    assert set(tool.output_schema["required"]) == set(declared)
    assert set(structured) == set(declared)
    assert structured["project"] == PROJECT
    assert structured["instance_root"] == ROOT
    assert [walk["kind"] for walk in structured["walks"]] == [
        "walk",
        "change",
        "build-idea",
        "product-docs",
    ]
    walk_properties = declared["walks"]["items"]["properties"]
    assert all(set(walk) == set(walk_properties) for walk in structured["walks"])
    walk, change, build_idea, product_docs = structured["walks"]
    assert walk["steps"] == [{"step": "specs", "run": "specs-1"}]
    assert change["case"] == "ended"
    assert change["end"] == "halted"
    assert change["reason"] == "halted at design"
    assert change["steps"] == []
    assert build_idea["steps"] == [
        {"row": "2", "move": "walk the next change"},
        {"row": "3", "move": None},
    ]
    assert product_docs["steps"] == [{"document": "SRS"}]
    assert all(Path(entry["state_file"]).is_absolute() for entry in structured["walks"])
    assert set(structured["latest_report"]) == set(declared["latest_report"]["properties"])
    assert structured["next_moves"] == [
        {
            "number": "1",
            "move": "close the station",
            "whose": "Scrum Master",
            "command": "`launcher.sh shukuba-retire x`",
            "after": "—",
            "from": "Considered row 1",
        }
    ]
    assert set(structured["next_moves"][0]) == set(declared["next_moves"]["items"]["properties"])


def test_the_output_schema_pins_the_kinds_the_cases_and_the_step_shapes():
    declared = _tool(*_readers()).output_schema["properties"]

    walk_item = declared["walks"]["items"]
    assert walk_item["properties"]["kind"]["enum"] == [kind.value for kind in WalkKind]
    assert walk_item["properties"]["case"]["enum"] == [case.value for case in WalkCase]
    assert "type" not in walk_item["properties"]["end"]
    assert walk_item["properties"]["end"]["description"]
    assert set(walk_item["required"]) == set(walk_item["properties"])
    steps_item = walk_item["properties"]["steps"]["items"]
    assert set(steps_item["properties"]) == {"step", "run", "row", "move", "document"}
    assert steps_item.get("required", []) == []
    assert steps_item["additionalProperties"] is False
    assert declared["latest_report"]["type"] == ["object", "null"]
    assert declared["latest_report"]["properties"]["kind"]["enum"] == [
        kind.value for kind in ReportKind
    ]
    assert declared["next_moves"]["items"]["additionalProperties"] is False


def test_written_at_is_formatted_as_iso_8601_utc_with_a_z():
    walk_reader, report_reader = _readers()
    walk_reader.read.return_value = _reading()
    tool = _tool(walk_reader, report_reader)

    report_reader.latest.return_value = _report(written_at=0)
    epoch = tool.handler(dict(GOOD_ARGUMENTS)).structured["latest_report"]["written_at"]
    report_reader.latest.return_value = _report(written_at=1_795_003_725)
    later = tool.handler(dict(GOOD_ARGUMENTS)).structured["latest_report"]["written_at"]
    report_reader.latest.return_value = _report(written_at=None)
    untimed = tool.handler(dict(GOOD_ARGUMENTS)).structured["latest_report"]["written_at"]

    assert epoch == "1970-01-01T00:00:00Z"
    assert later == "2026-11-18T12:08:45Z"
    assert untimed is None


def test_no_report_gives_a_null_latest_report_and_an_empty_next_moves():
    walk_reader, report_reader = _readers()
    walk_reader.read.return_value = _reading()
    report_reader.latest.return_value = None

    structured = _tool(walk_reader, report_reader).handler(dict(GOOD_ARGUMENTS)).structured

    assert structured["latest_report"] is None
    assert structured["next_moves"] == []


def test_an_unreadable_latest_report_is_named_with_readable_false_and_no_rows():
    walk_reader, report_reader = _readers()
    walk_reader.read.return_value = _reading()
    report_reader.latest.return_value = _report(written_at=None, readable=False)

    structured = _tool(walk_reader, report_reader).handler(dict(GOOD_ARGUMENTS)).structured

    assert structured["latest_report"]["readable"] is False
    assert structured["latest_report"]["written_at"] is None
    assert structured["next_moves"] == []


def test_the_description_ends_with_the_tool_only_reads_and_it_writes_no_file():
    description = _tool(*_readers()).description

    assert description.endswith(LAST_SENTENCE)
    assert description.count(LAST_SENTENCE) == 1


def test_any_exception_from_a_reader_is_not_caught_by_the_handler():
    walk_reader, report_reader = _readers()
    walk_reader.read.side_effect = RuntimeError("a defect, not an input problem")

    with pytest.raises(RuntimeError, match="a defect"):
        _tool(walk_reader, report_reader).handler(dict(GOOD_ARGUMENTS))


def _disk_tool():
    process = create_autospec(LauncherProcess, spec_set=True, instance=True)
    process.run.return_value = NO_HISTORY
    tool = _tool(
        WalkStatesReader(DiskChangeStateFiles()),
        RefineReportReader(DiskJourneyFiles(), process),
    )
    return tool, process


def test_a_project_with_no_folder_and_no_files_gives_four_case_1_entries_with_absolute_paths_no_report_and_no_refusal(
    tmp_path,
):
    tool, process = _disk_tool()

    result = tool.handler({"instance_root": str(tmp_path), "project": "nothing-here"})

    assert not result.is_error
    walks = result.structured["walks"]
    assert [walk["case"] for walk in walks] == ["no-state-file"] * 4
    assert [walk["kind"] for walk in walks] == ["walk", "change", "build-idea", "product-docs"]
    assert all(Path(walk["state_file"]).is_absolute() for walk in walks)
    assert all(walk["end"] is None and walk["reason"] is None for walk in walks)
    assert all(walk["steps"] == [] for walk in walks)
    assert result.structured["latest_report"] is None
    assert result.structured["next_moves"] == []
    assert process.mock_calls == []


def test_a_state_file_and_a_report_rewritten_between_two_calls_are_read_afresh(tmp_path):
    tool, _ = _disk_tool()
    logs = tmp_path / "system" / "logs"
    logs.mkdir(parents=True)
    state_file = logs / f"chain-change-{PROJECT}-state.json"
    reports = tmp_path / "system" / "projects" / PROJECT / "docs" / "nemawashi-refine"
    reports.mkdir(parents=True)
    report = reports / "s_report.md"
    header = "| # | Move | Whose | Command | After | From |\n|---|---|---|---|---|---|\n"
    arguments = {"instance_root": str(tmp_path), "project": PROJECT}

    running = {"audits": {}, "pending": {"specs": {"step": "specs"}}}
    state_file.write_text(json.dumps(running), encoding="utf-8")
    report.write_text(f"# one\n\n## Next moves\n\n{header}| 1 | first | PM | c | — | x |\n")
    first = tool.handler(arguments).structured
    state_file.write_text(json.dumps({"audits": {}, "ended": "sealed"}), encoding="utf-8")
    report.write_text(f"# two\n\n## Next moves\n\n{header}| 1 | second | PM | c | — | x |\n")
    second = tool.handler(arguments).structured

    assert first["walks"][1]["case"] == "running"
    assert first["walks"][1]["steps"] == [{"step": "specs", "run": "specs"}]
    assert [row["move"] for row in first["next_moves"]] == ["first"]
    assert second["walks"][1]["case"] == "ended"
    assert second["walks"][1]["end"] == "sealed"
    assert [row["move"] for row in second["next_moves"]] == ["second"]


# The change walk's states, as the change file can hold them, each with the case the change entry
# of read_walk_states and the status of read_change_step must give (CP-1858).
CHANGE_FILES = {
    "missing": (None, "no-state-file", "no-state-file"),
    "not json": ("not json", "unreadable", "unreadable"),
    "rows": (json.dumps({"rows": []}), "not-a-walk-of-its-kind", "not-a-change-walk"),
    "no audits": (json.dumps({}), "not-a-walk-of-its-kind", "not-a-change-walk"),
    "ended": (json.dumps({"audits": {}, "ended": "halted"}), "ended", "ended"),
    "nothing pending": (json.dumps({"audits": {}, "pending": {}}), "running", "nothing-pending"),
    "two runs of one step": (
        json.dumps(
            {"audits": {}, "pending": {"a": {"step": "specs"}, "b": {"step": "specs"}}}
        ),
        "running",
        "running",
    ),
}


@pytest.mark.parametrize("fixture", sorted(CHANGE_FILES))
def test_the_change_entry_matches_read_change_steps_answer_over_real_files(fixture, tmp_path):
    text, entry_case, status = CHANGE_FILES[fixture]
    if text is not None:
        logs = tmp_path / "system" / "logs"
        logs.mkdir(parents=True)
        (logs / f"chain-change-{PROJECT}-state.json").write_text(text, encoding="utf-8")
    process = create_autospec(LauncherProcess, spec_set=True, instance=True)
    process.run.return_value = NO_HISTORY
    files = DiskChangeStateFiles()
    tools = {
        tool.name: tool
        for tool in server_tools(
            journey_reader=create_autospec(JourneyReader, spec_set=True, instance=True),
            change_step_reader=ChangeStepReader(files),
            walk_states_reader=WalkStatesReader(files),
            refine_report_reader=RefineReportReader(DiskJourneyFiles(), process),
            moves=(),
            move_asker=create_autospec(MoveAsker, spec_set=True, instance=True),
            launchers=(),
            launcher_runner=create_autospec(LauncherRunner, spec_set=True, instance=True),
            default_root=None,
        )
    }
    arguments = {"instance_root": str(tmp_path), "project": PROJECT}

    states = tools[READ_WALK_STATES].handler(arguments).structured
    step = tools[READ_CHANGE_STEP].handler(arguments).structured

    change = states["walks"][1]
    assert change["kind"] == "change"
    assert change["case"] == entry_case
    assert step["status"] == status
    assert change["steps"] == step["steps"]
    assert change["state_file"] == step["state_file"]
