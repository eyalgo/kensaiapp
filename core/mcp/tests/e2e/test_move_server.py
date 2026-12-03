"""Checks of the move tools, and of the listing they sit in, against the real server, started as its
own process.

Each test starts the server's start file as a child, one test through a link to it in a host tree
of its own, and talks to it over standard input and output. The skill launcher the child runs is a
recording stand-in: a script under `tmp_path`, outside the instance tree, which records its argument
vector and its working directory, then answers as a control file says. The tests point the server at
it with --launcher, except the one that starts the server with no option and puts the stand-in where
the server then looks for the skill launcher.

The file imports one name from the server itself, `MOVES` from journey_moves, the list the listing
is held to, and no test calls the server's code in the test's own process. The helpers that start
the server and stand in for the skill launcher come from server_test_support. That module imports
`kensai_mcp` and `build_server`, so importing this file imports the server too.
"""

from __future__ import annotations

import os
import re
import signal
import sys
import time
from contextlib import suppress
from pathlib import Path

import pytest
from kensai_mcp.domain.journey.journey_moves import MOVES
from server_test_support import (
    EXIT_TIMEOUT_SECONDS,
    LAUNCHER_TOOLS,
    PACKAGE_ROOT,
    PROJECT,
    READING_TOOLS,
    REPO_ROOT,
    START_FILE,
    TOOLS_DIR,
    instance,
    stand_in,
    _ChildServer,
    _Session,
    _StandIn,
    _alive,
    _field,
    _server,
    _structured,
    _tree_snapshot,
)

LAUNCHER_SH = REPO_ROOT / "core" / "launchers" / "skill" / "launcher.sh"
MICHI_AGARI = REPO_ROOT / "core" / "docs" / "michi_agari.md"
ROLE_AGENTS = {"PM": "pm", "Principal PM": "principal-pm", "Scrum Master": "scrum-master"}
REFUSAL_LINE = (
    "skill: no system/projects/widgets/ at /somewhere (is 'widgets' a real project?)\n"
)


def _launcher_md(skill: str) -> str:
    found = list((REPO_ROOT / "skills").glob(f"*/.claude/skills/{skill}/launcher.md"))
    assert len(found) == 1, (skill, found)
    return found[0].read_text(encoding="utf-8")


def _argument_names(text: str) -> list[tuple[str, bool]]:
    """The names the Arguments field declares, in order, each with whether it is required."""
    return [
        (token.strip("<>[]"), not token.startswith("["))
        for token in _field(text, "Arguments").split()
    ]


def _skill_of(tool_name: str) -> str:
    """The skill a move tool is for: the one launcher.md folder the tool's name spells."""
    skills = {
        path.parent.name
        for path in (REPO_ROOT / "skills").glob("*/.claude/skills/*/launcher.md")
        if "ask_" + path.parent.name.replace("-", "_") == tool_name
    }
    assert len(skills) == 1, (tool_name, skills)
    return skills.pop()


def _seat_the_table_gives(skill: str) -> str:
    for line in MICHI_AGARI.read_text(encoding="utf-8").splitlines():
        cells = line.split("|")
        if len(cells) > 3 and re.search(rf"(?:\(|/ )`{re.escape(skill)}`", cells[2]):
            role = re.match(r"\*\*([^*]+)\*\*", cells[2].strip()).group(1)
            return ROLE_AGENTS[role]
    pytest.fail(f"no row of the ownership table gives {skill} to a seat")


def _seat_of(skill: str) -> str:
    """The seat the closed list gives a move, or the table's where the list is not the owner:
    product-fdr is on the list and in the table's third column, so only the list gives its seat."""
    if skill == "product-fdr":
        return next(move.seat for move in MOVES if move.skill == skill)
    return _seat_the_table_gives(skill)


def _values_for(names: list[tuple[str, bool]]) -> dict[str, str]:
    return {name: f"value-of-{name}" for name, _ in names}


def _first_move_tool(session: _Session) -> dict:
    return session.move_tools()[0]


def _required_arguments(instance: Path, tool: dict) -> dict[str, str]:
    """A call's arguments: the instance root and a value for each input the schema requires."""
    return {
        "instance_root": str(instance),
        **{name: f"value-of-{name}" for name in tool["inputSchema"]["required"]},
    }


def test_check_1_the_server_lists_at_least_one_move_tool_beside_the_three_reading_tools(
    stand_in, instance
):
    with _server(stand_in, instance) as session:
        names = [tool["name"] for tool in session.listed()]

    assert names[:3] == list(READING_TOOLS)
    assert len(names) > 3


def test_every_listed_tool_holds_instance_root_among_its_properties_and_requires_it_nowhere(
    stand_in, instance
):
    # CP-1786, through the real server: every tool it lists may be called with no instance_root.
    with _server(stand_in, instance) as session:
        listed = session.listed()

    assert len(listed) == 22
    for tool in listed:
        schema = tool["inputSchema"]
        assert "instance_root" in schema["properties"], tool["name"]
        assert "instance_root" not in schema.get("required", []), tool["name"]
        assert "project" in schema["required"], tool["name"]


def test_check_2_each_move_tool_makes_one_call_to_the_launcher_for_its_skill_with_its_arguments(
    stand_in, instance
):
    usage = next(
        line for line in LAUNCHER_SH.read_text(encoding="utf-8").splitlines()
        if line.startswith("usage=")
    )
    assert "<skill> [<argument>...]" in usage
    assert "it takes $arguments" in LAUNCHER_SH.read_text(encoding="utf-8")
    recorded_skills = []

    with _server(stand_in, instance) as session:
        tools = session.move_tools()
        assert tools, "the server lists no move tool to check"
        for tool in tools:
            skill = _skill_of(tool["name"])
            text = _launcher_md(skill)
            names = _argument_names(text)
            assert _field(text, "Agent") == _seat_of(skill), skill
            assert list(tool["inputSchema"]["properties"]) == ["instance_root"] + [
                name for name, _ in names
            ]
            full = _values_for(names)
            required = {name: full[name] for name, is_required in names if is_required}
            variants = [full] + ([required] if required != full else [])
            for values in variants:
                calls_before = len(stand_in.calls())
                # The call names its inputs in the reverse of the Arguments order, so the order
                # recorded can only have come from the skill's launcher.md.
                given = dict(reversed(list(values.items())))

                result = _structured(
                    session.call(tool["name"], {**given, "instance_root": str(instance)})
                )

                made = stand_in.calls()[calls_before:]
                assert len(made) == 1, (skill, made)
                expected = ["--instance-root", str(instance), skill, *values.values()]
                assert made[0]["argv"] == expected
                assert Path(made[0]["cwd"]).resolve() == instance.resolve()
                assert "--dry-run" not in made[0]["argv"]
                assert (result["move"], result["outcome"]) == (skill, "started")
            recorded_skills.append(skill)

    assert len(recorded_skills) == len(set(recorded_skills)) == len(tools)


def test_check_3_the_result_says_started_for_exit_zero_and_refused_for_a_refusal_unchanged(
    stand_in, instance
):
    with _server(stand_in, instance) as session:
        tool = _first_move_tool(session)
        arguments = _required_arguments(instance, tool)

        started = _structured(session.call(tool["name"], arguments))
        stand_in.answer("refuse", REFUSAL_LINE)
        refused = _structured(session.call(tool["name"], arguments))

    assert (started["outcome"], started["exit_status"]) == ("started", 0)
    assert started["stdout"] == "Provider:  claude\n"
    assert (refused["outcome"], refused["exit_status"]) == ("refused", 1)
    assert refused["stderr"] == REFUSAL_LINE
    assert refused["stdout"] == ""


def test_check_4_the_result_arrives_before_a_leftover_process_holding_the_streams_is_released(
    stand_in, instance
):
    stand_in.answer("leftover")
    try:
        with _server(stand_in, instance) as session:
            tool = _first_move_tool(session)
            arguments = _required_arguments(instance, tool)

            result = _structured(session.call(tool["name"], arguments))

            assert (result["outcome"], result["exit_status"]) == ("started", 0)
            child_pid = stand_in.child_pid
            os.kill(child_pid, signal.SIGUSR1)
            deadline = time.monotonic() + EXIT_TIMEOUT_SECONDS
            while time.monotonic() < deadline and _alive(child_pid):
                time.sleep(0.05)
            assert not _alive(child_pid)
    finally:
        with suppress(FileNotFoundError, ProcessLookupError, ValueError):
            os.kill(stand_in.child_pid, signal.SIGKILL)


def test_check_5_every_call_leaves_the_journey_folders_and_the_whole_tree_byte_identical(
    stand_in, instance
):
    refused_before_launching = {"instance_root": str(instance), "bogus": "x"}

    with _server(stand_in, instance) as session:
        tool = _first_move_tool(session)
        arguments = _required_arguments(instance, tool)
        tree = _tree_snapshot(instance)

        # `Session.call` asserts the tree unchanged around each of these.
        session.call(tool["name"], arguments)
        stand_in.answer("refuse", REFUSAL_LINE)
        session.call(tool["name"], arguments)
        session.call(tool["name"], refused_before_launching)
        session.call(tool["name"], {})

        assert _tree_snapshot(instance) == tree


def test_a_move_no_seat_owns_is_refused_by_the_protocol_and_runs_nothing(stand_in, instance):
    with _server(stand_in, instance) as session:
        listed = [tool["name"] for tool in session.listed()]
        replies = [
            session.call(name, {"instance_root": str(instance), "project": PROJECT})
            for name in ("ask_development_design", "ask_tobiishi_seal")
        ]

    assert "ask_development_design" not in listed and "ask_tobiishi_seal" not in listed
    for reply in replies:
        assert "error" in reply and "result" not in reply
        assert "no tool named" in reply["error"]["message"]
    assert stand_in.calls() == []


def _tool_named(session: _Session, name: str) -> dict:
    (tool,) = [tool for tool in session.listed() if tool["name"] == name]
    return tool


def test_ask_product_fdr_runs_the_launcher_once_for_product_fdr_under_principal_pm(
    stand_in, instance
):
    with _server(stand_in, instance) as session:
        tool = _tool_named(session, "ask_product_fdr")
        result = _structured(
            session.call(
                "ask_product_fdr", {"instance_root": str(instance), "project": "widgets"}
            )
        )

    assert set(tool["inputSchema"]["properties"]) == {"instance_root", "project"}
    assert tool["inputSchema"]["required"] == ["project"]
    (made,) = stand_in.calls()
    assert made["argv"] == ["--instance-root", str(instance), "product-fdr", "widgets"]
    assert Path(made["cwd"]).resolve() == instance.resolve()
    assert "--dry-run" not in made["argv"]
    assert (result["move"], result["seat"], result["outcome"]) == (
        "product-fdr",
        "principal-pm",
        "started",
    )


def test_ask_product_fdr_refused_by_the_launcher_answers_refused_with_its_status_and_stderr(
    stand_in, instance
):
    stand_in.answer("refuse", REFUSAL_LINE)
    with _server(stand_in, instance) as session:
        result = _structured(
            session.call(
                "ask_product_fdr", {"instance_root": str(instance), "project": "widgets"}
            )
        )

    assert (result["outcome"], result["exit_status"]) == ("refused", 1)
    assert result["stderr"] == REFUSAL_LINE


def test_ask_product_fdr_with_no_project_is_refused_naming_project_and_runs_nothing(
    stand_in, instance
):
    with _server(stand_in, instance) as session:
        reply = session.call("ask_product_fdr", {"instance_root": str(instance)})

    assert reply["result"]["isError"] is True
    assert "structuredContent" not in reply["result"]
    assert "project" in reply["result"]["content"][0]["text"]
    assert stand_in.calls() == []


def _tool_name_of(skill: str) -> str:
    return "ask_" + skill.replace("-", "_")


def _skill_folder_names_off_the_list() -> set[str]:
    """Every skill folder the repository holds whose name is not a skill on the list, and
    product-skeleton, which is a launcher and no skill folder, named explicitly. `.claude/skills/`
    holds links to the grouped folders, so the names are collected as a set."""
    folders = [
        *(REPO_ROOT / "skills").glob("*/.claude/skills/*"),
        *(REPO_ROOT / ".claude" / "skills").glob("*"),
    ]
    on_the_list = {move.skill for move in MOVES}
    names = {folder.name for folder in folders if folder.is_dir()}
    return (names - on_the_list) | {"product-skeleton"}


def test_the_listed_move_tools_are_exactly_the_tools_of_the_list(stand_in, instance):
    with _server(stand_in, instance) as session:
        listed = {tool["name"] for tool in session.listed() if tool["name"].startswith("ask_")}

    assert listed == {_tool_name_of(move.skill) for move in MOVES}


def test_a_call_for_every_skill_folder_off_the_list_is_no_tool_named_and_runs_nothing(
    stand_in, instance
):
    domain = _skill_folder_names_off_the_list()
    assert {
        "tobiishi-seal",
        "nemawashi-unpick",
        "nemawashi-drop",
        "development-design",
        "product-card",
        "product-skeleton",
    } <= domain

    with _server(stand_in, instance) as session:
        replies = {
            name: session.call(
                _tool_name_of(name), {"instance_root": str(instance), "project": PROJECT}
            )
            for name in sorted(domain)
        }

    for name, reply in replies.items():
        assert "error" in reply and "result" not in reply, name
        assert "no tool named" in reply["error"]["message"], name
    assert stand_in.calls() == []


def test_a_call_that_leaves_out_a_required_argument_is_refused_naming_it_and_runs_nothing(
    stand_in, instance
):
    with _server(stand_in, instance) as session:
        reply = session.call(
            "ask_tobiishi_drop", {"instance_root": str(instance), "project": PROJECT}
        )

    assert reply["result"]["isError"] is True
    assert "structuredContent" not in reply["result"]
    message = reply["result"]["content"][0]["text"]
    assert "key" in message
    assert "exit status" not in message
    assert stand_in.calls() == []


def test_a_value_the_launcher_would_read_as_a_flag_and_an_undeclared_input_are_each_refused(
    stand_in, instance
):
    with _server(stand_in, instance) as session:
        flagged = session.call(
            "ask_seed_pick", {"instance_root": str(instance), "project": "--dry-run"}
        )
        undeclared = session.call(
            "ask_seed_pick", {"instance_root": str(instance), "project": PROJECT, "extra": "x"}
        )

    assert flagged["result"]["isError"] is True
    assert "structuredContent" not in flagged["result"]
    assert "project" in flagged["result"]["content"][0]["text"]
    assert undeclared["result"]["isError"] is True
    assert "structuredContent" not in undeclared["result"]
    assert "'extra'" in undeclared["result"]["content"][0]["text"]
    assert stand_in.calls() == []


def test_a_relative_launcher_option_is_made_absolute_against_the_working_directory_at_start(
    stand_in, instance
):
    with _server(stand_in, instance, option="launcher", cwd=stand_in.folder) as session:
        tool = _first_move_tool(session)
        arguments = _required_arguments(instance, tool)

        result = _structured(session.call(tool["name"], arguments))

    assert result["outcome"] == "started"
    assert len(stand_in.calls()) == 1


def test_with_no_launcher_option_the_server_runs_the_skill_launcher_of_the_core_it_sits_in(
    tmp_path, instance
):
    # CP-1742: with nothing pointed, the server runs launchers/skill/launcher.sh in the core/ that
    # holds the server file, and it reads the skills of that core's instance. The server file is
    # reached through a link in a host tree of the test's own, so the launcher found there is a
    # stand-in and no real run can start.
    host = tmp_path / "host"
    (host / "core" / "tools").mkdir(parents=True)
    (host / "core" / "mcp").mkdir()
    (host / "core" / "mcp" / "kensai_mcp").symlink_to(PACKAGE_ROOT)
    linked_start = host / "core" / "mcp" / START_FILE.name
    linked_start.symlink_to(START_FILE)
    (host / "core" / "tools" / "skill_path.py").symlink_to(TOOLS_DIR / "skill_path.py")
    (host / "core" / "tools" / "seat.py").symlink_to(TOOLS_DIR / "seat.py")
    stand_in = _StandIn(host / "core" / "launchers" / "skill", name="launcher.sh")
    skill = host / "skills" / "pm" / ".claude" / "skills" / "seed-pick"
    skill.mkdir(parents=True)
    (skill / "launcher.md").write_text(
        "# seed-pick\n\n**Agent:** pm\n**Arguments:** <project>\n", encoding="utf-8"
    )

    child = _ChildServer([sys.executable, "-B", str(linked_start)])
    try:
        session = _Session(child, instance)
        listed = [tool["name"] for tool in session.move_tools()]
        result = _structured(
            session.call("ask_seed_pick", {"instance_root": str(instance), "project": PROJECT})
        )
    finally:
        child.close()

    assert listed == ["ask_seed_pick"]
    assert result["outcome"] == "started"
    assert [call["argv"] for call in stand_in.calls()] == [
        ["--instance-root", str(instance), "seed-pick", PROJECT]
    ]


def test_ask_tobiishi_drop_with_no_root_runs_the_stand_in_in_the_root_the_server_started_below_and_a_move_with_no_root_found_is_refused(
    stand_in, instance, tmp_path
):
    (instance / "AGENTS.md").write_text("# agents\n", encoding="utf-8")
    below = instance / "system" / "projects" / PROJECT / "journey"
    bare = tmp_path / "bare"
    bare.mkdir()
    arguments = {"project": PROJECT, "key": "2026-11-20_x", "reason": "r"}

    with _server(stand_in, instance, cwd=below) as session:
        started = _structured(session.call("ask_tobiishi_drop", arguments))
    with _server(stand_in, instance, cwd=bare) as session:
        refused = session.call("ask_tobiishi_drop", arguments)["result"]

    assert started["outcome"] == "started"
    assert started["instance_root"] == str(instance.resolve())
    (record,) = stand_in.calls()
    assert Path(record["cwd"]).resolve() == instance.resolve()
    assert refused["isError"] is True
    assert "instance_root" in refused["content"][0]["text"]
    assert "journey" not in refused["content"][0]["text"]
    assert len(stand_in.calls()) == 1


def test_the_move_tools_helper_takes_the_ask_tools_alone_and_the_move_set_test_still_holds(
    stand_in, instance
):
    with _server(stand_in, instance) as session:
        moves = [tool["name"] for tool in session.move_tools()]
        listed = [tool["name"] for tool in session.listed()]

    assert moves == [name for name in listed if name.startswith("ask_")]
    assert len(moves) == len(MOVES)
    assert not set(moves) & {*READING_TOOLS, *LAUNCHER_TOOLS}
