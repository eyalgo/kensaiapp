"""The journey server's header, read from source: its shape, its add lines, and what it says of how
the server starts and which files it is.

The header is the module docstring of `kensai_mcp/entrypoints/kensaiapp/server.py`. It is read
from the file's syntax tree, never by importing the module, and parsed into the entries its shape
fixes: four labelled sections, and in each one lines anchored on their indentation. The checks
that hold the header to the tools a started server lists are in `e2e/test_server_header_e2e.py`.
"""

from __future__ import annotations

import re
import shlex
from pathlib import PurePosixPath

from server_test_support import (
    PLACEHOLDER,
    PROVIDERS,
    SKILLS_LABEL,
    TOOLS_LABEL,
    header,
    header_sections,
    parse_header,
    provider_of,
    read_header,
    _SKILL_ENTRY,
)

SERVER_NAME = "kensaiapp"
RUNNER = "core/tools/locked_python.sh"
START_PATH = "core/mcp/kensaiapp_server.py"
START_TOOLS = (
    "start_walk",
    "start_change",
    "start_build_idea",
    "start_product_docs",
    "start_prd_and_finish_line",
)
STOP_AND_PREVIEW = ("stop_launcher", "preview_launcher")
LAUNCHER_OUTPUTS = (
    "launcher",
    "instance_root",
    "outcome",
    "exit_status",
    "signal",
    "launch_error",
    "stdout",
    "stderr",
)
PREVIEW_OUTPUTS = tuple(name for name in LAUNCHER_OUTPUTS if name != "outcome")
SEAT_OWNED_WITH_NO_TOOL = ("tobiishi-seal", "nemawashi-unpick", "nemawashi-drop", "product-card")


def test_the_header_holds_a_claude_code_and_a_codex_add_command_in_a_relative_and_a_user_scope_form(
    header,
):
    assert [provider_of(command) for command in header.add_commands] == [
        "claude",
        "claude",
        "codex",
        "codex",
    ]
    assert set(provider_of(command) for command in header.add_commands) == set(PROVIDERS)
    for provider in PROVIDERS:
        relative, user = [c for c in header.add_commands if provider_of(c) == provider]
        for command in (relative, user):
            tokens = shlex.split(command)
            assert tokens[:3] == [provider, "mcp", "add"], command
            assert tokens[tokens.index("--") - 1] == SERVER_NAME, command
            assert len(tokens) > tokens.index("--") + 1, command
        assert not [t for t in shlex.split(relative) if PurePosixPath(t).is_absolute()], relative
        assert PLACEHOLDER not in relative
        user_tokens = shlex.split(user)
        launch = user_tokens[user_tokens.index("--") + 1 :]
        assert launch and all(token.startswith(PLACEHOLDER + "/") for token in launch), user
        assert ("--scope" in user_tokens and user_tokens[user_tokens.index("--scope") + 1] == "user") == (
            provider == "claude"
        ), user
    stating = [line for line in header.text.split("\n") if PLACEHOLDER in line and "stands for" in line]
    assert stating or "stands for the absolute path of the instance root" in " ".join(
        header.text.split()
    )


def test_each_add_line_starts_the_locked_python_runner_and_none_a_bare_python3(header):
    assert len(header.add_commands) == 4
    for command in header.add_commands:
        tokens = shlex.split(command)
        launch = tokens[tokens.index("--") + 1 :]
        assert launch[0] in (RUNNER, f"{PLACEHOLDER}/{RUNNER}"), command
        assert launch[1] in (START_PATH, f"{PLACEHOLDER}/{START_PATH}"), command
        assert not [token for token in launch if token.rsplit("/", 1)[-1].startswith("python")]


def test_the_header_no_longer_says_every_tool_takes_instance_root_and_one_passage_names_it_with_the_working_directory(
    header,
):
    assert "Every tool takes instance_root" not in " ".join(header.text.split())
    tools_section = "\n".join(header_sections(header.text)[TOOLS_LABEL])
    paragraphs = [" ".join(paragraph.split()) for paragraph in tools_section.split("\n\n")]
    assert any("instance_root" in p and "working directory" in p for p in paragraphs)


def test_the_header_says_a_launch_runs_the_start_file_and_the_licences_name_the_entry():
    text = " ".join(read_header().split())

    assert (
        "by running its start file, core/mcp/kensaiapp_server.py, through"
        " core/tools/locked_python.sh"
    ) in text
    assert "A session starts this file as its own process" not in text
    assert (
        "The server's files are its start file, core/mcp/kensaiapp_server.py, this file, and the"
        " modules they import"
    ) in text
    assert "core/tools/skill_path.py" in text


def test_the_header_test_reads_the_server_name_kensaiapp(header):
    assert SERVER_NAME == "kensaiapp"
    assert header.add_commands
    for command in header.add_commands:
        assert SERVER_NAME in shlex.split(command), command


# ---- the seven launcher tools in the header ------------------------------------------------------


def test_the_header_holds_an_entry_for_each_of_the_seven_with_its_inputs_and_its_own_outputs(
    header,
):
    start_inputs = (("instance_root", True), ("project", False))
    stop_inputs = (*start_inputs, ("launcher", False))

    for name in START_TOOLS:
        assert header.tools[name].inputs == start_inputs, name
        assert header.tools[name].outputs == LAUNCHER_OUTPUTS, name
    assert header.tools["stop_launcher"].inputs == stop_inputs
    assert header.tools["stop_launcher"].outputs == LAUNCHER_OUTPUTS
    assert header.tools["preview_launcher"].inputs == stop_inputs
    assert header.tools["preview_launcher"].outputs == PREVIEW_OUTPUTS
    # They stand last, in the order a start with no role lists them.
    assert list(header.tools)[-7:] == [*START_TOOLS, *STOP_AND_PREVIEW]


def test_the_header_whitespace_joined_does_not_contain_journey_move_and_keeps_the_boundary_bullet():
    text = " ".join(read_header().split())

    assert "journey move" not in text
    assert (
        "- It writes no file in any journey folder. That holds for the server's own process, "
        "whether it is starting or answering a call. What a started run or a started launcher "
        "writes there afterwards is that move's or that launcher's own work."
    ) in text


def test_the_headers_opening_and_jobs_name_reading_asking_starting_stopping_previewing():
    header = read_header()
    text = " ".join(header.split())

    assert header.split("\n", 1)[0] == (
        "An MCP server that reads journeys, asks for moves, and starts, stops and previews "
        "launchers."
    )
    assert "The server does five things, and the last is its boundary." in text
    assert "- It serves skills, through the Model Context Protocol's skills extension," in text
    assert "- It reads. read_journey reads a project's journey files" in text
    assert (
        "- It asks for a move on the list in"
        " core/mcp/kensai_mcp/domain/journey/journey_moves.py."
        in text
    )
    assert (
        "- It starts, stops and previews the owner's five launchers under launchers/: walk, "
        "change, build-idea, product-docs and prd-and-finish-line."
    ) in text
    assert "The file takes three options." in text
    assert "--launchers-folder points it at another folder" in text


def _entry_texts(text: str) -> dict[str, str]:
    """Each seat-owned entry's text: its line and the deeper lines under it."""
    entries: dict[str, str] = {}
    current: str | None = None
    for line in header_sections(text).get(SKILLS_LABEL, []):
        if found := _SKILL_ENTRY.match(line):
            current = found.group(1)
            entries[current] = line
        elif current is not None and line.startswith("        "):
            entries[current] += "\n" + line
        else:
            current = None
    return entries


def test_the_seat_owned_entries_say_not_on_the_list_and_none_names_michi_agari_or_the_table():
    # Layer 2: parses the header from server.py's source file, which is a real file.
    text = read_header()
    entries = _entry_texts(text)

    assert tuple(parse_header(text).skills) == SEAT_OWNED_WITH_NO_TOOL
    assert set(entries) == set(SEAT_OWNED_WITH_NO_TOOL)
    for skill, entry in entries.items():
        assert "journey_moves.py" in entry, skill
        assert "michi_agari" not in entry, skill
        assert not re.search(r"(?i)\btable\b", entry), skill
    assert "michi_agari" not in text


def test_the_header_keeps_what_the_existing_docstring_test_asserts():
    text = read_header()

    kept = ("read_journey", "read_change_step", "move tool", "ask_shukuba_retire", "--launcher")
    for term in kept:
        assert term in text
    for stale in ("lists two tools", "The server only reads", "takes no options"):
        assert stale not in text
