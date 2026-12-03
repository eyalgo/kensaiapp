"""Checks of which tools a start of the journey server lists: its --role option and the seat stamp.
"""

from __future__ import annotations

import pytest
from kensai_mcp.entrypoints.kensaiapp import server as server_module
from kensai_mcp.entrypoints.kensaiapp.server import main
from server_test_support import STAMP

# Layer 1 — the header and the help text.


def test_the_header_says_how_a_role_is_given_and_what_each_start_lists():
    header = " ".join(server_module.__doc__.split())

    for fact in ("--role", "pm", "principal-pm", "scrum-master", STAMP):
        assert fact in header
    assert "takes one option" not in header
    assert (
        "The server lists three reading tools, then one move tool for each journey move"
        not in header
    )


def test_the_header_and_the_role_help_state_the_listing_for_each_case():
    header = " ".join(server_module.__doc__.split())
    role_help = " ".join(server_module._ROLE_OPTION_HELP.split())

    # A stamp, each of the three roles, any other role, and no role: the header says each.
    assert (
        "Under a stamp, the server lists no tool, whatever seat the stamp names and whatever "
        "role the start was given."
    ) in header
    assert (
        "With role pm, principal-pm or scrum-master and no stamp, it lists the three reading "
        "tools, then one move tool for each move it can ask for that the seat owns, and no "
        "launcher tool."
    ) in header
    assert (
        "With any other role and no stamp, it lists the three reading tools, no move tool and "
        "no launcher tool."
    ) in header
    assert (
        "With no role and no stamp, it lists the three reading tools, then one move tool for "
        "each move it can ask for, then the seven launcher tools: the five start tools, then "
        "stop_launcher, then preview_launcher."
    ) in header
    assert "one move tool for each journey move" not in header
    # The role help states the same listings.
    assert (
        "With one of them, the server lists the three reading tools and that seat's move "
        "tools, and no launcher tool."
    ) in role_help
    assert (
        "With any other value, it lists the three reading tools only."
    ) in role_help
    assert (
        "Without this option it lists every tool: the three reading tools, every move tool, "
        "and the seven launcher tools that start, stop and preview the owner's launchers."
    ) in role_help
    assert "the server lists no tool, whatever its role" in role_help


def test_the_help_names_the_three_options_including_launchers_folder(capsys):
    with pytest.raises(SystemExit):
        main(["--help"])

    help_text = capsys.readouterr().out
    for option in ("--launcher", "--launchers-folder", "--role"):
        assert option in help_text
