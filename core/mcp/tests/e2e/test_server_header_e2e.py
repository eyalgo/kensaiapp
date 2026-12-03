"""The journey server's header is held to the tools the running server lists, and each add line it
gives starts a server that answers.

One comparison function takes the parsed header, the server's own listing and the skills the move
set leaves out, and returns one message for each place the header and the server disagree. For
that comparison the server runs as a child process, pointed with `--launcher` at a recording
stand-in, so no call starts a real launcher or a real run. Each of the header's four add lines is
also run as written, with `<instance-root>` replaced and no option added. Each such start answers
`initialize` and lists the tools of a start with no role, and neither request starts a launcher.

"""

from __future__ import annotations

import re
import subprocess
import shlex
import sys
from dataclasses import dataclass
from pathlib import Path

import pytest
from kensai_mcp.domain.journey.journey_moves import MOVES
from server_test_support import (
    INITIALIZE,
    LAUNCHER_TOOLS,
    PLACEHOLDER,
    PROJECT,
    PROVIDERS,
    READING_TOOLS,
    REPO_ROOT,
    START_FILE,
    ParsedHeader,
    ToolEntry,
    header,
    instance,
    parse_header,
    provider_of,
    read_header,
    stand_in,
    _ChildServer,
    _Session,
    _StandIn,
    _field,
    _server,
)

SEAT_AGENTS = ("pm", "principal-pm", "scrum-master")
LISTED_TOOL_COUNT = 22
KEY_VALUE = "2026-11-21_a-change"
PLAIN_VALUE = "plain-value"
PICKED_SEED = "# A seed\n\n## Stations\n- [ ] first station\n- [x] second station\n"

_ASK_TOKEN = re.compile(r"\bask_[a-z_]+\b")


def seat_owned_skills_without_a_tool(listed_names: set[str]) -> set[str]:
    """Every skill whose launcher.md names a seat's agent, less the skills of the listed tools."""
    launchers = [
        *REPO_ROOT.glob("skills/*/.claude/skills/*/launcher.md"),
        *REPO_ROOT.glob(".claude/skills/*/launcher.md"),
    ]
    skills = {
        path.parent.name
        for path in launchers
        if _field(path.read_text(encoding="utf-8"), "Agent") in SEAT_AGENTS
    }
    return {skill for skill in skills if "ask_" + skill.replace("-", "_") not in listed_names}


def header_mismatches(header: ParsedHeader, listed: list[dict], left_out: set[str]) -> list[str]:
    """One message for each place the header and the server's listing disagree."""
    listed_by_name = {tool["name"]: tool for tool in listed}
    problems = []
    for name in sorted(set(listed_by_name) - set(header.tools)):
        problems.append(f"{name}: listed by the server and not named in the header")
    named = set(header.tools) | set(_ASK_TOKEN.findall(header.text))
    for name in sorted(named - set(listed_by_name)):
        problems.append(f"{name}: named in the header and not listed by the server")
    for name, entry in header.tools.items():
        if name in listed_by_name:
            problems.extend(_tool_mismatches(name, entry, listed_by_name[name], header))
    for provider, display in PROVIDERS.items():
        if provider not in {provider_of(command) for command in header.add_commands}:
            problems.append(f"the header holds no {display} add command")
    for skill in sorted(left_out - set(header.skills)):
        problems.append(f"{skill}: a seat-owned skill with no tool, not named in the header")
    return problems


def _tool_mismatches(name: str, entry: ToolEntry, tool: dict, header: ParsedHeader) -> list[str]:
    schema = tool["inputSchema"]
    declared, required = set(schema["properties"]), set(schema.get("required", []))
    problems = []
    for input_name, bracketed in entry.inputs:
        if input_name not in declared:
            problems.append(f"{name}: the header states input {input_name}, which is not declared")
        elif bracketed != (input_name not in required):
            state = "required" if input_name in required else "optional"
            problems.append(f"{name}: input {input_name} is {state} and bracketed the wrong way")
    for input_name in sorted(declared - {stated for stated, _ in entry.inputs}):
        problems.append(f"{name}: the header does not state input {input_name}")
    stated_outputs = entry.outputs if entry.outputs is not None else header.shared_outputs
    declared_outputs = set(tool["outputSchema"]["properties"])
    if stated_outputs is None:
        problems.append(f"{name}: the header states no outputs, and no shared outputs either")
    else:
        for output in sorted(declared_outputs - set(stated_outputs)):
            problems.append(f"{name}: the header does not state output {output}")
        for output in sorted(set(stated_outputs) - declared_outputs):
            problems.append(f"{name}: the header states output {output}, which is not declared")
    return problems


# ---- the running server -------------------------------------------------------------------------


@dataclass(frozen=True)
class Served:
    session: _Session
    stand_in: _StandIn
    instance: Path
    listed: list[dict]


def _instance_with_a_picked_seed(root: Path) -> Path:
    journey = root / "system" / "projects" / PROJECT / "journey"
    for folder in ("nemawashi", "shukuba", "tobiishi"):
        (journey / folder).mkdir(parents=True)
    (journey / "nemawashi" / "a-seed.md").write_text(PICKED_SEED, encoding="utf-8")
    return root


@pytest.fixture(scope="module")
def served(tmp_path_factory):
    base = tmp_path_factory.mktemp("header")
    stand_in = _StandIn(base / "stand-in")
    instance = _instance_with_a_picked_seed(base / "instance")
    with _server(stand_in, instance) as session:
        yield Served(session, stand_in, instance, session.listed())


def _value_for(input_name: str, instance: Path) -> str:
    return {
        "instance_root": str(instance),
        "project": PROJECT,
        "key": KEY_VALUE,
        "launcher": "walk",
    }.get(input_name, PLAIN_VALUE)


def _call_with_the_stated_inputs(served: Served, header: ParsedHeader, name: str) -> dict:
    input_names = [input_name for input_name, _ in header.tools[name].inputs]
    arguments = {input_name: _value_for(input_name, served.instance) for input_name in input_names}
    reply = served.session.call(name, arguments)
    assert "error" not in reply, (name, reply.get("error"))
    assert reply["result"]["isError"] is False, (name, reply["result"])
    return reply["result"]["structuredContent"]


def _stated_outputs(header: ParsedHeader, name: str) -> set[str]:
    entry = header.tools[name]
    return set(entry.outputs if entry.outputs is not None else header.shared_outputs)


def _git_status() -> str:
    return subprocess.run(
        ["git", "-C", str(REPO_ROOT)]
        + ["status", "--porcelain", "--untracked-files=all", "--", "core", "system"],
        capture_output=True,
        text=True,
        check=True,
    ).stdout


def _listed_through(launch_part: list[str], stand_in: _StandIn, cwd: Path = REPO_ROOT) -> list[str]:
    child = _ChildServer([*launch_part, "--launcher", str(stand_in.path)], cwd=cwd)
    try:
        child.ask("initialize", INITIALIZE)
        child.send({"jsonrpc": "2.0", "method": "notifications/initialized"})
        return [tool["name"] for tool in child.ask("tools/list")["result"]["tools"]]
    finally:
        child.close()


# ---- the header holds on the finished server ----------------------------------------------------


def test_every_listed_tool_is_named_in_the_header_and_every_header_tool_is_listed(served, header):
    listed_names = {tool["name"] for tool in served.listed}

    assert len(listed_names) == LISTED_TOOL_COUNT
    assert set(header.tools) == listed_names
    assert header_mismatches(header, served.listed, set()) == []


def test_a_header_tool_states_the_inputs_and_outputs_its_listed_schemas_declare(served, header):
    for tool in served.listed:
        entry = header.tools[tool["name"]]
        schema = tool["inputSchema"]
        stated_inputs = {name: bracketed for name, bracketed in entry.inputs}

        assert set(stated_inputs) == set(schema["properties"]), tool["name"]
        for name, bracketed in stated_inputs.items():
            assert bracketed == (name not in schema.get("required", [])), (tool["name"], name)
        assert _stated_outputs(header, tool["name"]) == set(tool["outputSchema"]["properties"])
    assert header.shared_outputs is not None


def test_the_header_names_every_seat_owned_skill_the_move_set_leaves_out(served, header):
    listed_names = {tool["name"] for tool in served.listed}
    left_out = seat_owned_skills_without_a_tool(listed_names)

    assert left_out, "the domain is empty, so the case would pass on any header"
    assert left_out <= set(header.skills), sorted(left_out - set(header.skills))


def test_every_header_tool_is_called_through_the_protocol_with_its_stated_inputs_and_returns_its_stated_outputs(
    served, header
):
    calls_before = len(served.stand_in.calls())
    move_tools = [name for name in header.tools if name.startswith("ask_")]
    results = {name: _call_with_the_stated_inputs(served, header, name) for name in header.tools}

    for name, structured in results.items():
        assert set(structured) == _stated_outputs(header, name), name
    assert results["read_journey"]["seed_picked"] is True
    assert [results[name]["outcome"] for name in move_tools] == ["started"] * len(move_tools)
    assert len(served.stand_in.calls()) - calls_before == len(move_tools)


def test_each_add_command_launch_part_run_from_the_instance_root_lists_the_same_tools(
    served, header, monkeypatch, tmp_path
):
    monkeypatch.setenv("PYTHONDONTWRITEBYTECODE", "1")
    listed_names = sorted(tool["name"] for tool in served.listed)
    outside = tmp_path / "outside-every-instance"
    outside.mkdir()

    assert len(header.add_commands) == 4
    for command in header.add_commands:
        started_in = outside if PLACEHOLDER in command else REPO_ROOT
        listed = _listed_through(_launch_part(command), served.stand_in, cwd=started_in)
        assert sorted(listed) == listed_names, command


# ---- the header test fails where it should ------------------------------------------------------


def _without_entry(text: str, entry_prefix: str) -> str:
    """The text less the line that begins with the prefix and the deeper lines under it."""
    lines = text.split("\n")
    start = next(index for index, line in enumerate(lines) if line.startswith(entry_prefix))
    end = start + 1
    while end < len(lines) and lines[end].startswith("        "):
        end += 1
    return "\n".join(lines[:start] + lines[end:])


def _replaced(text: str, old: str, new: str) -> str:
    assert old in text, old
    return text.replace(old, new, 1)


def _mismatches_of(text: str, served: Served) -> list[str]:
    listed_names = {tool["name"] for tool in served.listed}
    return header_mismatches(
        parse_header(text), served.listed, seat_owned_skills_without_a_tool(listed_names)
    )


def test_removing_a_move_tool_s_entry_fails_naming_that_tool(served):
    text = _without_entry(read_header(), "    ask_seed_pick")

    assert any(message.startswith("ask_seed_pick:") for message in _mismatches_of(text, served))


def test_a_header_naming_ask_tobiishi_seal_fails_naming_it(served):
    extra_entry = "    ask_tobiishi_seal\n        inputs: [instance_root]\n"
    text = _replaced(read_header(), "    every move tool\n", extra_entry + "    every move tool\n")

    assert any(
        message.startswith("ask_tobiishi_seal:") and "not listed" in message
        for message in _mismatches_of(text, served)
    )


def test_a_header_naming_ask_tobiishi_seal_only_in_its_prose_fails_naming_it(served):
    text = _replaced(read_header(), "such as ask_shukuba_retire,", "such as ask_tobiishi_seal,")

    assert "    ask_tobiishi_seal\n" not in text
    assert any(
        message.startswith("ask_tobiishi_seal:") and "not listed" in message
        for message in _mismatches_of(text, served)
    )


def test_a_shared_output_left_out_of_the_header_fails_naming_the_tool_and_the_output(served):
    text = _replaced(read_header(), "stdout,\n            stderr\n", "stdout\n")

    assert any(
        message.startswith("ask_seed_pick:") and "output stderr" in message
        for message in _mismatches_of(text, served)
    )


def test_ask_shukuba_retire_stating_only_instance_root_and_project_fails_naming_the_tool_and_station(
    served,
):
    text = _replaced(
        read_header(),
        "inputs: [instance_root], project, [station]",
        "inputs: [instance_root], project",
    )

    assert any(
        message.startswith("ask_shukuba_retire:") and "station" in message
        for message in _mismatches_of(text, served)
    )


def test_an_optional_input_written_without_brackets_fails_naming_the_tool_and_input(served):
    text = _replaced(read_header(), "[review-path]", "review-path")

    assert any(
        message.startswith("ask_stations_from_seed:") and "review-path" in message
        for message in _mismatches_of(text, served)
    )


def test_a_header_with_no_codex_command_fails_naming_codex(served):
    text = re.sub(r"(?m)^    codex mcp add .*\n", "", read_header())

    assert any("Codex" in message for message in _mismatches_of(text, served))


def test_a_header_with_no_ask_product_fdr_entry_fails_naming_it(served):
    text = _without_entry(read_header(), "    ask_product_fdr")

    assert any(message.startswith("ask_product_fdr:") for message in _mismatches_of(text, served))


def test_a_header_with_no_nemawashi_drop_entry_fails_naming_it(served):
    text = _without_entry(read_header(), "    nemawashi-drop:")

    assert any(message.startswith("nemawashi-drop:") for message in _mismatches_of(text, served))


# ---- the calls leave the repository as it was ----------------------------------------------------


def test_the_calls_leave_the_repository_tree_as_it_was(tmp_path, monkeypatch):
    monkeypatch.setenv("PYTHONDONTWRITEBYTECODE", "1")
    stand_in = _StandIn(tmp_path / "stand-in")
    instance = _instance_with_a_picked_seed(tmp_path / "instance")
    header = parse_header(read_header())
    assert len(header.add_commands) == 4
    status_before = _git_status()

    with _server(stand_in, instance) as session:
        served = Served(session, stand_in, instance, session.listed())
        for name in header.tools:
            _call_with_the_stated_inputs(served, header, name)
    for command in header.add_commands:
        _listed_through(_launch_part(command), stand_in)

    assert _git_status() == status_before


# Each add line of the header, by its place there: its provider, and whether its paths are
# relative to the instance root or written under the placeholder.
ADD_LINES = (
    ("claude", True),
    ("claude", False),
    ("codex", True),
    ("codex", False),
)


def _launch_part(command: str) -> list[str]:
    """The part after `--`, with the placeholder replaced by this instance root's real path."""
    tokens = shlex.split(command)
    launch = tokens[tokens.index("--") + 1 :]
    return [token.replace(PLACEHOLDER, str(REPO_ROOT)) for token in launch]


def _listed_by_a_start(command: list[str], cwd: Path) -> list[str]:
    child = _ChildServer(command, cwd=cwd)
    try:
        initialized = child.ask("initialize", INITIALIZE)
        assert "result" in initialized and "error" not in initialized, initialized
        child.send({"jsonrpc": "2.0", "method": "notifications/initialized"})
        return [tool["name"] for tool in child.ask("tools/list")["result"]["tools"]]
    finally:
        child.close()


@pytest.mark.parametrize(
    "position", range(len(ADD_LINES)),
    ids=["claude-relative", "claude-user", "codex-relative", "codex-absolute"],
)
def test_each_add_line_run_as_written_answers_initialize_and_lists_the_tools_of_a_no_role_start(
    position, tmp_path
):
    commands = parse_header(read_header()).add_commands
    assert len(commands) == len(ADD_LINES), commands
    command = commands[position]
    provider, relative = ADD_LINES[position]
    assert provider_of(command) == provider, command
    assert (PLACEHOLDER not in command) is relative, command
    cwd = REPO_ROOT if relative else tmp_path

    listed = _listed_by_a_start(_launch_part(command), cwd)
    no_role = _listed_by_a_start([sys.executable, "-B", str(START_FILE)], cwd)

    assert listed == no_role
    assert tuple(listed[: len(READING_TOOLS)]) == READING_TOOLS
    move_tools = {"ask_" + move.skill.replace("-", "_") for move in MOVES}
    assert move_tools | set(LAUNCHER_TOOLS) <= set(listed)
