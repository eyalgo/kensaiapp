"""Checks that the journey server lists read_walk_states third and that the tool only reads."""

from __future__ import annotations

import pytest
from kensai_mcp.entrypoints.kensaiapp import server as server_module
from kensai_mcp.entrypoints.kensaiapp.server import main


def test_the_headers_new_entry_names_the_inputs_and_the_five_outputs():
    header = server_module.__doc__

    entry = (
        "    read_walk_states\n"
        "        inputs: [instance_root], project\n"
        "        outputs: project, instance_root, walks, latest_report, next_moves\n"
    )
    assert entry in header
    assert (
        header.index("    read_change_step\n")
        < header.index(entry)
        < header.index("    every move tool\n")
    )


def test_the_headers_passage_names_what_the_result_holds():
    header = " ".join(server_module.__doc__.split())

    passage = header[header.index("read_walk_states returns walks") :]
    passage = passage[: passage.index("Every move tool returns")]
    for fact in (
        "the walk, the change walk, the build-idea queue and the product-docs walk, in that order",
        "the walk's kind, the path of its state file, a case, the steps the walk is on, "
        "its end and its reason",
        "latest_report, the project's latest shukuba-refine or nemawashi-refine report, "
        "with its path and its kind",
        'next_moves, the rows of that report\'s "## Next moves" table',
        "The tool only reads. It writes no file and starts no run",
    ):
        assert fact in passage


def test_the_headers_first_line_and_listing_say_three_reading_tools():
    header = " ".join(server_module.__doc__.split())

    assert header.startswith(
        "An MCP server that reads journeys, asks for moves, and starts, stops and previews"
    )
    assert header.count("the three reading tools") == 3
    assert "read_walk_states reads the state files the launchers keep" in header


def test_the_role_help_names_three_reading_tools(capsys):
    with pytest.raises(SystemExit):
        main(["--help"])
    help_text = " ".join(capsys.readouterr().out.split())

    assert "the server lists the three reading tools and that seat's move tools" in help_text
    assert "it lists the three reading tools only" in help_text
