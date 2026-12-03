"""Tests for the move tools in the server, and the server's tool list.

Every test here is in process. The move asker is a checked mock handed through `move_tools`, so
no launcher runs. A test that reads the disk reads a `tmp_path` tree of its own. The tests that
read the repository's `launcher.md` files or the server's module files are in
`integration/test_move_tools_integration.py`.
"""

from __future__ import annotations

from pathlib import Path
from unittest.mock import call, create_autospec

import pytest
from kensai_mcp.domain.journey.change_step_reading import ChangeStepReader
from kensai_mcp.domain.journey.journey_moves import (
    MOVES,
    Argument,
    MoveAsker,
    MoveDeclaration,
    MoveRefused,
    RefusalReason,
)
from kensai_mcp.domain.journey.journey_reading import JourneyReader
from kensai_mcp.domain.journey.launcher_call import LauncherEnding
from kensai_mcp.domain.journey.owner_launchers import LauncherRunner
from kensai_mcp.domain.journey.refine_reports_reading import RefineReportReader
from kensai_mcp.domain.journey.walk_states_reading import WalkStatesReader
from kensai_mcp.entrypoints.kensaiapp import server as server_module
from kensai_mcp.entrypoints.kensaiapp.server import (
    READ_CHANGE_STEP,
    READ_JOURNEY,
    READ_WALK_STATES,
    default_launcher,
    main,
    move_tool_name,
    move_tools,
    server_tools,
)
from server_test_support import LAUNCHER_TOOLS, SERVER_PLACE, _list_tools

ROOT = "/some/instance"
MOVE_ASKING_HINTS = {
    "readOnlyHint": False,
    "destructiveHint": True,
    "idempotentHint": False,
    "openWorldHint": True,
}
# The text read_journey answers with when no instance_root is given and none is found.
READ_JOURNEY_NO_ROOT_FOUND = (
    "instance_root is missing. "
    "No instance root was found at or above the server's working directory, "
    "so none could be used in its place. "
    "Give the absolute path of the instance root whose project's journey you want to read."
)
STARTED = LauncherEnding(
    exit_status=0, signal=None, stdout="Provider:  claude\n", stderr="", launch_error=None
)


def _asker():
    """A checked mock of the asker: it refuses a call the real class would refuse."""
    return create_autospec(MoveAsker, spec_set=True, instance=True)


def _drop() -> MoveDeclaration:
    return MoveDeclaration(
        "tobiishi-drop",
        "pm",
        (Argument("project", True), Argument("key", True), Argument("reason", True)),
    )


def _retire() -> MoveDeclaration:
    return MoveDeclaration(
        "shukuba-retire", "scrum-master", (Argument("project", True), Argument("station", False))
    )


def _tool(declaration: MoveDeclaration, asker, default_root: Path | None = None):
    (tool,) = move_tools((declaration,), asker, default_root=default_root)
    return tool


def _drop_arguments(**overrides) -> dict:
    return {"instance_root": ROOT, "project": "widgets", "key": "2026-11-20_x", "reason": "r"} | (
        overrides
    )


def test_a_tool_is_named_ask_then_the_skill_with_dashes_turned_to_underscores():
    assert move_tool_name("shukuba-retire") == "ask_shukuba_retire"
    assert move_tool_name("seeds-from-product-docs") == "ask_seeds_from_product_docs"
    assert move_tool_name("tobiishi-open") == "ask_tobiishi_open"


def test_move_tools_lists_one_tool_per_declaration_in_the_order_given():
    tools = move_tools((_retire(), _drop()), _asker(), default_root=None)

    assert [tool.name for tool in tools] == ["ask_shukuba_retire", "ask_tobiishi_drop"]


def test_the_input_schema_holds_the_root_and_declared_names_with_the_required_marked():
    schema = _tool(_retire(), _asker()).input_schema

    assert schema["type"] == "object"
    assert list(schema["properties"]) == ["instance_root", "project", "station"]
    assert all(prop["type"] == "string" for prop in schema["properties"].values())
    assert schema["required"] == ["project"]
    assert "Leave it out" in schema["properties"]["instance_root"]["description"]
    assert schema["additionalProperties"] is False


def test_ask_tobiishi_drop_still_requires_project_key_and_reason():
    tools = {tool.name: tool for tool in _server_tools((_retire(), _drop()))}

    assert tools["ask_tobiishi_drop"].input_schema["required"] == ["project", "key", "reason"]


def test_an_argument_named_unit_key_is_listed_under_that_exact_name():
    refine = MoveDeclaration(
        "shukuba-refine", "pm", (Argument("project", True), Argument("unit-key", False))
    )

    schema = _tool(refine, _asker()).input_schema

    assert "unit-key" in schema["properties"]
    assert "unit-key" not in schema["required"]


def test_every_input_has_a_description_and_one_without_its_own_names_the_argument_and_file():
    odd = MoveDeclaration("tobiishi-drop", "pm", (Argument("frobnicate", True),))

    properties = _tool(odd, _asker()).input_schema["properties"]

    assert all(prop["description"] for prop in properties.values())
    assert "frobnicate" in properties["frobnicate"]["description"]
    assert "launcher.md" in properties["frobnicate"]["description"]
    assert "tobiishi-drop" in properties["frobnicate"]["description"]


def test_no_move_tool_is_read_only_and_each_carries_the_four_hints():
    tools = move_tools((_drop(), _retire()), _asker(), default_root=None)

    for tool in tools:
        assert tool.annotations == MOVE_ASKING_HINTS


@pytest.mark.parametrize("move", MOVES, ids=lambda move: move.skill)
def test_a_description_says_the_tool_asks_the_launcher_and_does_not_wait(move):
    tool = _tool(MoveDeclaration(move.skill, move.seat, ()), _asker())

    assert f"the {move.seat} agent" in tool.description
    assert "asks the skill launcher" in tool.description
    assert "to start the " + move.skill + " skill" in tool.description
    assert "without waiting for the run" in tool.description
    assert "started" in tool.description
    assert "refused" in tool.description


def test_the_output_schema_names_every_key_of_the_result_and_its_outcome_enum():
    asker = _asker()
    asker.ask.return_value = STARTED
    tool = _tool(_drop(), asker)

    result = tool.handler(_drop_arguments())

    properties = tool.output_schema["properties"]
    assert set(result.structured) == set(properties)
    assert properties["outcome"]["enum"] == ["started", "refused"]


def test_an_undeclared_argument_is_refused_naming_it_and_the_asker_is_not_called():
    asker = _asker()

    result = _tool(_drop(), asker).handler(_drop_arguments(bogus="x"))

    assert result.is_error
    assert "'bogus'" in result.message
    assert "instance_root, project, key, reason" in result.message
    assert asker.mock_calls == []


def test_a_non_string_or_relative_instance_root_is_refused_naming_it_and_a_missing_one_with_no_default_is_refused():
    tool_asker = _asker()
    tool = _tool(_drop(), tool_asker)
    missing = {key: value for key, value in _drop_arguments().items() if key != "instance_root"}

    cases = (missing, _drop_arguments(instance_root=7), _drop_arguments(instance_root="x"))
    for arguments in cases:
        result = tool.handler(arguments)

        assert result.is_error, arguments
        assert "instance_root" in result.message, arguments
    assert tool_asker.mock_calls == []


def test_the_missing_root_message_of_a_move_tool_does_not_name_a_journey_to_read():
    missing = {key: value for key, value in _drop_arguments().items() if key != "instance_root"}

    result = _tool(_drop(), _asker(), default_root=None).handler(missing)

    assert result.message != READ_JOURNEY_NO_ROOT_FOUND
    assert "journey" not in result.message
    assert "instance_root" in result.message


def test_a_move_call_with_no_root_and_a_default_asks_once_with_the_default_root_and_returns_it_as_instance_root():
    asker = _asker()
    asker.ask.return_value = STARTED
    declaration = _drop()
    arguments = {key: value for key, value in _drop_arguments().items() if key != "instance_root"}

    result = _tool(declaration, asker, default_root=Path(ROOT)).handler(arguments)

    assert asker.mock_calls == [
        call.ask(
            declaration,
            Path(ROOT),
            {"project": "widgets", "key": "2026-11-20_x", "reason": "r"},
        )
    ]
    assert result.structured["instance_root"] == ROOT


def test_with_no_default_the_asker_is_not_called():
    asker = _asker()
    arguments = {key: value for key, value in _drop_arguments().items() if key != "instance_root"}

    result = _tool(_drop(), asker, default_root=None).handler(arguments)

    assert result.is_error
    assert asker.mock_calls == []


def test_an_undeclared_argument_with_no_root_is_refused_before_the_default_is_taken():
    asker = _asker()
    arguments = {key: value for key, value in _drop_arguments().items() if key != "instance_root"}

    result = _tool(_drop(), asker, default_root=Path(ROOT)).handler({**arguments, "bogus": "x"})

    assert result.is_error
    assert "'bogus'" in result.message
    assert asker.mock_calls == []


def test_the_instance_root_key_null_is_refused_while_a_default_exists_and_nothing_is_asked():
    asker = _asker()

    result = _tool(_drop(), asker, default_root=Path(ROOT)).handler(
        _drop_arguments(instance_root=None)
    )

    assert result.is_error
    assert asker.mock_calls == []


def test_each_refusal_reason_becomes_a_refusal_naming_the_input_with_no_exit_status():
    messages = []
    for reason in RefusalReason:
        asker = _asker()
        asker.ask.return_value = MoveRefused(reason, "key")

        result = _tool(_drop(), asker).handler(_drop_arguments(key="--dry-run"))

        assert result.is_error, reason
        assert "key" in result.message, reason
        assert "exit status" not in result.message, reason
        messages.append(result.message)
    assert len(set(messages)) == len(RefusalReason)


def test_a_valid_call_asks_once_with_the_root_as_given_and_the_declared_inputs_given():
    asker = _asker()
    asker.ask.return_value = STARTED
    declaration = _drop()
    unresolved_root = "/some/instance/../instance"

    _tool(declaration, asker).handler(_drop_arguments(instance_root=unresolved_root))

    assert asker.mock_calls == [
        call.ask(
            declaration,
            Path(unresolved_root),
            {"project": "widgets", "key": "2026-11-20_x", "reason": "r"},
        )
    ]


def test_an_ending_with_status_zero_is_started_and_carries_its_status_and_both_streams():
    asker = _asker()
    asker.ask.return_value = LauncherEnding(0, None, "Provider:  claude\n", "a warning\n", None)

    result = _tool(_drop(), asker).handler(_drop_arguments())

    assert not result.is_error
    assert result.structured == {
        "move": "tobiishi-drop",
        "seat": "pm",
        "instance_root": ROOT,
        "outcome": "started",
        "exit_status": 0,
        "signal": None,
        "launch_error": None,
        "stdout": "Provider:  claude\n",
        "stderr": "a warning\n",
    }


def test_an_ending_with_status_one_is_refused_and_carries_its_status_and_stderr():
    line = "skill: no system/projects/widgets/ at /x (is 'widgets' a real project?)\n"
    asker = _asker()
    asker.ask.return_value = LauncherEnding(1, None, "", line, None)

    result = _tool(_drop(), asker).handler(_drop_arguments())

    assert not result.is_error
    assert result.structured["outcome"] == "refused"
    assert result.structured["exit_status"] == 1
    assert result.structured["stderr"] == line


def test_an_ending_by_a_signal_is_refused_with_the_signal_and_no_status():
    asker = _asker()
    asker.ask.return_value = LauncherEnding(None, 15, "", "", None)

    result = _tool(_drop(), asker).handler(_drop_arguments())

    assert result.structured["outcome"] == "refused"
    assert result.structured["signal"] == 15
    assert result.structured["exit_status"] is None


def test_an_ending_that_could_not_be_started_is_refused_with_no_status():
    asker = _asker()
    asker.ask.return_value = LauncherEnding(None, None, "", "", "No such file or directory")

    result = _tool(_drop(), asker).handler(_drop_arguments())

    assert result.structured["outcome"] == "refused"
    assert result.structured["launch_error"] == "No such file or directory"
    assert result.structured["exit_status"] is None
    assert result.structured["signal"] is None


# --- The server's tool list, its launcher and its option ---


def _server_tools(moves: tuple[MoveDeclaration, ...]):
    return server_tools(
        journey_reader=create_autospec(JourneyReader, spec_set=True, instance=True),
        change_step_reader=create_autospec(ChangeStepReader, spec_set=True, instance=True),
        walk_states_reader=create_autospec(WalkStatesReader, spec_set=True, instance=True),
        refine_report_reader=create_autospec(RefineReportReader, spec_set=True, instance=True),
        moves=moves,
        move_asker=_asker(),
        launchers=(),
        launcher_runner=create_autospec(LauncherRunner, spec_set=True, instance=True),
        default_root=None,
    )


def test_server_tools_lists_the_reading_tools_then_one_move_tool_per_declaration_handed_in():
    tools = _server_tools((_retire(), _drop()))

    assert [tool.name for tool in tools] == [
        READ_JOURNEY,
        READ_CHANGE_STEP,
        READ_WALK_STATES,
        "ask_shukuba_retire",
        "ask_tobiishi_drop",
    ]


def test_the_reading_tools_keep_their_four_hints_and_no_listed_tool_but_them_is_read_only():
    read_only = {
        "readOnlyHint": True,
        "destructiveHint": False,
        "idempotentHint": True,
        "openWorldHint": False,
    }

    tools = _server_tools((_retire(), _drop()))

    assert [tool.annotations for tool in tools[:3]] == [read_only, read_only, read_only]
    assert all(tool.annotations["readOnlyHint"] is False for tool in tools[3:])


def test_default_launcher_is_the_skill_launcher_beside_the_servers_core(tmp_path, monkeypatch):
    real_core = tmp_path / "elsewhere" / "core"
    real_core.mkdir(parents=True)
    host = tmp_path / "host"
    host.mkdir()
    (host / "core").symlink_to(real_core)

    through_a_link = default_launcher(host / SERVER_PLACE)

    assert through_a_link == host / "core" / "launchers" / "skill" / "launcher.sh"
    monkeypatch.chdir(tmp_path)
    relative = default_launcher(SERVER_PLACE)
    assert relative.is_absolute()
    assert relative == tmp_path / "core" / "launchers" / "skill" / "launcher.sh"


def test_the_module_docstring_says_what_the_server_does_now_and_the_reading_tools_end_as_before():
    doc = server_module.__doc__
    tools = _server_tools((_retire(),))

    for stale in ("lists two tools", "The server only reads", "takes no options"):
        assert stale not in doc
    assert "read_journey" in doc and "read_change_step" in doc
    assert "move tool" in doc and "ask_shukuba_retire" in doc
    assert "--launcher" in doc
    for tool in tools[:2]:
        assert tool.description.endswith("The tool only reads, and it writes no file.")


def test_build_server_writes_one_diagnostic_line_for_each_move_left_out_and_lists_the_rest(
    tmp_path,
):
    names, diagnostics = _list_tools(tmp_path, tmp_path)

    lines = diagnostics.splitlines()
    # No move is declared under this root, so a start with no role lists the reading tools and
    # the seven launcher tools, which no move's absence takes away.
    assert names == [READ_JOURNEY, READ_CHANGE_STEP, READ_WALK_STATES, *LAUNCHER_TOOLS]
    assert len(lines) == len(MOVES)
    for line, move in zip(lines, MOVES, strict=True):
        assert line.startswith(f"kensaiapp: left out the {move.skill} move: ")
        assert f"no single skill folder holding a launcher.md was found for {move.skill}" in line
        assert line.endswith(f"{move_tool_name(move.skill)} is not listed.")


def test_main_takes_one_option_and_its_help_names_the_default(capsys):
    # Each call ends in argparse's SystemExit, before main could build or serve anything.
    with pytest.raises(SystemExit) as helped:
        main(["--help"])
    help_text = " ".join(capsys.readouterr().out.split())
    with pytest.raises(SystemExit) as refused:
        main(["--unknown"])

    assert helped.value.code == 0
    assert "--launcher" in help_text
    assert "launchers/skill/launcher.sh in the core/ folder that holds the server" in help_text
    assert refused.value.code == 2
