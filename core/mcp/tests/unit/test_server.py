"""Tests for the server: the read_journey tool, and the server built in process over a `tmp_path`
tree.

The tests that build the real server over this instance's skills are in
`integration/test_server_integration.py`, and the tests that start the server as its own process
are in `e2e/test_server_e2e.py`.
"""

from __future__ import annotations

import io
import json
from pathlib import Path
from unittest.mock import call, create_autospec

import pytest
from kensai_mcp.domain.journey.change_step_reading import ChangeStepReader
from kensai_mcp.domain.journey.journey_moves import Argument, MoveAsker, MoveDeclaration
from kensai_mcp.domain.journey.journey_reading import (
    JourneyReader,
    JourneyReading,
    OpenStation,
    Station,
    TrailEntry,
    UnknownProjectError,
)
from kensai_mcp.domain.journey.owner_launchers import LAUNCHERS, LauncherRunner
from kensai_mcp.domain.journey.refine_reports_reading import RefineReportReader
from kensai_mcp.domain.journey.walk_states_reading import WalkStatesReader
from kensai_mcp.entrypoints.kensaiapp import server as server_module
from kensai_mcp.entrypoints.kensaiapp.server import (
    READ_CHANGE_STEP,
    READ_JOURNEY,
    build_server,
    journey_tools,
    server_tools,
)
from server_test_support import INITIALIZE, SEED_ITEMS_COMMAND, SERVER_PLACE

ROOT = "/some/instance"
PROJECT = "demo"
GOOD_ARGUMENTS = {"instance_root": ROOT, "project": PROJECT}


def _reader():
    """A checked mock of the reader: it refuses a call the real class would refuse."""
    return create_autospec(JourneyReader, spec_set=True, instance=True)


def _tool(reader, default_root: Path | None = None):
    (tool,) = journey_tools(reader, default_root=default_root)
    return tool


def _reading(seed_path: Path | None = Path(ROOT) / "seed.md") -> JourneyReading:
    journey = Path(ROOT) / "system" / "projects" / PROJECT / "journey"
    stations = () if seed_path is None else (Station("one", True, seed_path),)
    return JourneyReading(
        project=PROJECT,
        instance_root=Path(ROOT),
        journey=journey,
        seed_path=seed_path,
        stations=stations,
        trail=(TrailEntry("a.md", journey / "shukuba" / "trail" / "a.md"),),
        open_stations=(
            OpenStation("s.md", journey / "shukuba" / "s.md", "reached text"),
            OpenStation("t.md", journey / "shukuba" / "t.md", None),
        ),
    )


def test_the_server_lists_read_journey_then_read_change_step_and_read_journey_only_reads():
    tools = server_tools(
        journey_reader=_reader(),
        change_step_reader=create_autospec(ChangeStepReader, spec_set=True, instance=True),
        walk_states_reader=create_autospec(WalkStatesReader, spec_set=True, instance=True),
        refine_report_reader=create_autospec(RefineReportReader, spec_set=True, instance=True),
        moves=(MoveDeclaration("shukuba-retire", "scrum-master", (Argument("project", True),)),),
        move_asker=create_autospec(MoveAsker, spec_set=True, instance=True),
        launchers=(),
        launcher_runner=create_autospec(LauncherRunner, spec_set=True, instance=True),
        default_root=None,
    )

    names = [tool.name for tool in tools]
    assert names[:2] == [READ_JOURNEY, READ_CHANGE_STEP]
    assert len(names) > 2
    assert tools[0].annotations == {
        "readOnlyHint": True,
        "destructiveHint": False,
        "idempotentHint": True,
        "openWorldHint": False,
    }


def _tools_for(launchers: tuple[str, ...], runner) -> list:
    return server_tools(
        journey_reader=_reader(),
        change_step_reader=create_autospec(ChangeStepReader, spec_set=True, instance=True),
        walk_states_reader=create_autospec(WalkStatesReader, spec_set=True, instance=True),
        refine_report_reader=create_autospec(RefineReportReader, spec_set=True, instance=True),
        moves=(MoveDeclaration("shukuba-retire", "scrum-master", (Argument("project", True),)),),
        move_asker=create_autospec(MoveAsker, spec_set=True, instance=True),
        launchers=launchers,
        launcher_runner=runner,
        default_root=None,
    )


BASE_LISTING = ["read_journey", "read_change_step", "read_walk_states", "ask_shukuba_retire"]
LAUNCHER_LISTING = [
    "start_walk",
    "start_change",
    "start_build_idea",
    "start_product_docs",
    "start_prd_and_finish_line",
    "stop_launcher",
    "preview_launcher",
]


def test_server_tools_with_no_launchers_lists_the_base_tools_alone():
    runner = create_autospec(LauncherRunner, spec_set=True, instance=True)

    names = [tool.name for tool in _tools_for((), runner)]

    assert names == BASE_LISTING
    assert runner.mock_calls == []


def test_server_tools_with_the_launchers_lists_the_seven_after_the_moves():
    runner = create_autospec(LauncherRunner, spec_set=True, instance=True)

    names = [tool.name for tool in _tools_for(LAUNCHERS, runner)]

    assert names == [*BASE_LISTING, *LAUNCHER_LISTING]
    assert names[: len(BASE_LISTING)] == [tool.name for tool in _tools_for((), runner)]


def test_default_launchers_folder_is_beside_the_servers_core_and_not_canonicalized(
    tmp_path, monkeypatch
):
    real_core = tmp_path / "elsewhere" / "core"
    real_core.mkdir(parents=True)
    host = tmp_path / "host"
    host.mkdir()
    (host / "core").symlink_to(real_core)

    through_a_link = server_module.default_launchers_folder(
        host / SERVER_PLACE
    )

    assert through_a_link == host / "core" / "launchers"
    monkeypatch.chdir(tmp_path)
    relative = server_module.default_launchers_folder(
        SERVER_PLACE
    )
    assert relative.is_absolute()
    assert relative == tmp_path / "core" / "launchers"


def test_default_seed_items_program_is_the_program_four_folders_up_under_tools(tmp_path):
    server_file = tmp_path / SERVER_PLACE

    program = server_module.default_seed_items_program(server_file)

    assert program == server_file.parents[4] / "tools" / "kensai" / "entrypoints" / (
        "read_seed_items.py"
    )


def test_read_journeys_listed_description_names_the_stations_section_and_not_the_checklist_line():
    description = _tool(_reader()).description

    assert "checklist line" not in description
    assert "## Stations" in description


def test_the_input_schema_requires_the_project_holds_the_root_and_forbids_others():
    schema = _tool(_reader()).input_schema

    assert schema["type"] == "object"
    assert set(schema["properties"]) == {"instance_root", "project"}
    assert all(spec["type"] == "string" for spec in schema["properties"].values())
    assert all(spec["description"] for spec in schema["properties"].values())
    assert schema["required"] == ["project"]
    assert "Leave it out" in schema["properties"]["instance_root"]["description"]
    assert schema["additionalProperties"] is False


def test_the_declared_output_schema_names_every_key_the_result_carries():
    reader = _reader()
    reader.read.return_value = _reading()
    tool = _tool(reader)

    structured = tool.handler(dict(GOOD_ARGUMENTS)).structured

    declared = tool.output_schema["properties"]
    assert set(structured) == set(declared)
    item_kinds = (("stations", Station), ("trail", TrailEntry), ("open_stations", OpenStation))
    for key, item_kind in item_kinds:
        item_properties = declared[key]["items"]["properties"]
        assert structured[key], key
        for item in structured[key]:
            assert set(item) == set(item_properties), key
        assert set(item_properties) == set(item_kind.__dataclass_fields__)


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


def test_a_call_with_no_instance_root_and_a_default_reads_once_from_the_default_and_returns_its_path():
    reader = _reader()
    reader.read.return_value = _reading()

    result = _tool(reader, default_root=Path(ROOT)).handler({"project": PROJECT})

    assert not result.is_error
    assert reader.mock_calls == [call.read(Path(ROOT), PROJECT)]
    assert result.structured["instance_root"] == ROOT
    assert Path(result.structured["instance_root"]).is_absolute()


def test_a_call_with_the_instance_root_key_null_is_refused_with_the_base_text_while_a_default_exists():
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
    named = "/another/instance"

    _tool(reader, default_root=Path(ROOT)).handler({"instance_root": named, "project": PROJECT})

    assert reader.mock_calls == [call.read(Path(named), PROJECT)]


def test_a_relative_instance_root_is_refused_with_the_base_text_while_a_default_exists():
    # CP-1790: a call that gives instance_root is judged as given, whatever the default.
    reader = _reader()

    result = _tool(reader, default_root=Path(ROOT)).handler(
        {"instance_root": "relative/path", "project": PROJECT}
    )

    assert result.is_error
    assert result.message == (
        "instance_root 'relative/path' is not an absolute path. "
        "Give the instance root as an absolute path. "
        "A relative one is not resolved against the server's working directory."
    )
    assert reader.mock_calls == []


def test_a_missing_empty_dot_dotdot_or_slashed_project_is_refused_naming_it():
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


def test_a_valid_call_reads_once_with_the_given_root_and_project():
    reader = _reader()
    reader.read.return_value = _reading()

    result = _tool(reader).handler(dict(GOOD_ARGUMENTS))

    assert not result.is_error
    assert reader.mock_calls == [call.read(Path(ROOT), PROJECT)]
    assert type(reader.read.call_args.args[0]) is type(Path(ROOT))


def test_an_unknown_project_is_refused_naming_the_project():
    reader = _reader()
    reader.read.side_effect = UnknownProjectError("ghost")

    result = _tool(reader).handler({"instance_root": ROOT, "project": "ghost"})

    assert result.is_error
    assert "ghost" in result.message
    assert ROOT in result.message


def test_a_read_or_decode_failure_is_a_refusal_not_a_raise():
    reader = _reader()
    handler = _tool(reader).handler

    reader.read.side_effect = OSError("Permission denied: '/some/instance/seed.md'")
    os_result = handler(dict(GOOD_ARGUMENTS))
    reader.read.side_effect = UnicodeDecodeError("utf-8", b"\xff", 0, 1, "invalid start byte")
    decode_result = handler(dict(GOOD_ARGUMENTS))

    assert os_result.is_error
    assert "Permission denied: '/some/instance/seed.md'" in os_result.message
    assert decode_result.is_error
    assert "invalid start byte" in decode_result.message
    assert PROJECT in decode_result.message


def test_any_other_exception_from_the_reader_is_not_caught_by_the_handler():
    reader = _reader()
    reader.read.side_effect = RuntimeError("a defect, not an input problem")

    with pytest.raises(RuntimeError, match="a defect"):
        _tool(reader).handler(dict(GOOD_ARGUMENTS))


def test_a_reading_becomes_the_structured_result_with_absolute_string_paths():
    reader = _reader()
    reader.read.return_value = _reading()

    structured = _tool(reader).handler(dict(GOOD_ARGUMENTS)).structured

    journey = f"{ROOT}/system/projects/{PROJECT}/journey"
    assert structured == {
        "project": PROJECT,
        "instance_root": ROOT,
        "journey": journey,
        "seed_picked": True,
        "seed_path": f"{ROOT}/seed.md",
        "stations": [{"name": "one", "ticked": True, "path": f"{ROOT}/seed.md"}],
        "trail": [{"name": "a.md", "path": f"{journey}/shukuba/trail/a.md"}],
        "open_stations": [
            {"name": "s.md", "path": f"{journey}/shukuba/s.md", "reached_when": "reached text"},
            {"name": "t.md", "path": f"{journey}/shukuba/t.md", "reached_when": None},
        ],
    }


def test_a_reading_with_no_seed_gives_seed_picked_false_and_a_null_seed_path():
    reader = _reader()
    reader.read.return_value = _reading(seed_path=None)

    structured = _tool(reader).handler(dict(GOOD_ARGUMENTS)).structured

    assert structured["seed_picked"] is False
    assert structured["seed_path"] is None
    assert structured["stations"] == []
    assert structured["open_stations"][1]["reached_when"] is None


def test_build_server_with_no_readable_working_directory_gives_no_default(tmp_path):
    requests = [
        {"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": INITIALIZE},
        {
            "jsonrpc": "2.0",
            "id": 2,
            "method": "tools/call",
            "params": {"name": READ_JOURNEY, "arguments": {"project": "demo"}},
        },
    ]
    incoming = io.StringIO("".join(json.dumps(request) + "\n" for request in requests))
    outgoing = io.StringIO()

    # An empty skills root: the reading tool is all the call needs, so nothing outside tmp_path
    # is read.
    build_server(
        incoming=incoming,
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

    refusal = json.loads(outgoing.getvalue().splitlines()[1])["result"]
    assert refusal["isError"] is True
    assert "instance_root" in refusal["content"][0]["text"]


def _instruction_sentences() -> list[str]:
    """The sentences of what a session reads once the server has answered initialize, split as the
    four-statements test splits them."""
    return [sentence for sentence in server_module._INSTRUCTIONS.split(". ") if sentence]


def test_the_instructions_do_not_contain_journey_move():
    assert "journey move" not in " ".join(server_module._INSTRUCTIONS.split())


def test_one_instructions_sentence_holds_owner_start_stop_and_ask_together():
    owner_asks = [
        sentence
        for sentence in _instruction_sentences()
        if "owner" in sentence
        and "start_" in sentence
        and "stop_launcher" in sentence
        and "ask_" in sentence
    ]

    assert len(owner_asks) == 1


def test_one_instructions_sentence_holds_started_and_says_the_work_was_not_done():
    started = [
        sentence
        for sentence in _instruction_sentences()
        if "started" in sentence and "not that the work was done" in sentence
    ]

    assert len(started) == 1
    assert "launcher" in started[0] and "move" in started[0]


def test_the_instructions_name_every_kind_of_tool_and_say_what_a_preview_does():
    text = " ".join(server_module._INSTRUCTIONS.split())

    assert "A tool whose name begins ask_ asks for a move on the server's list" in text
    assert "A tool whose name begins start_ starts one of the owner's launchers" in text
    assert "stop_launcher runs one launcher's stop for a project." in text
    assert "preview_launcher returns what a launcher's dry run prints, and starts nothing." in text
    assert "read_walk_states returns where each of its walks stands" in text


def test_the_instructions_keep_what_the_base_says_of_instance_root_and_the_project_name():
    text = " ".join(server_module._INSTRUCTIONS.split())

    assert (
        "Every tool needs the project's name. instance_root may be left out. The server then "
        "answers for the instance root at or above its working directory, and refuses the call, "
        "naming instance_root, when there is none."
    ) in text
