"""Gate characterization cases: test_gate_suite_install_metadata_1."""

from __future__ import annotations

import pytest
import gate_suite

from testing.test_gate_suite_findings_support import (
    CORE,
    PACKET_DIR,
    PACKET_TEXT,
    raw_input,
    request_from,
    standard_files,
)


def install_packet(container: str | None = None, guest: str | None = None, *,
                   container_section: str = "## Provisioning",
                   guest_section: str = "## In the macOS guest") -> str:
    """A packet with a `**Container install:**` line under one heading and a `**Guest install:**`
    line under another; a `None` leaves its line out."""
    lines = ["Packet prose.", "", container_section, ""]
    if container is not None:
        lines += [f"**Container install:** {container}", ""]
    lines += [guest_section, ""]
    if guest is not None:
        lines += [f"**Guest install:** {guest}", ""]
    return "\n".join(lines) + "\n## Next\n"

def test_container_install_command_is_read_from_provisioning():
    installs = gate_suite.language_install("python", install_packet("`pip install pytest`"))
    assert installs.container == "pip install pytest"
    assert installs.guest is None

def test_guest_install_command_is_read_from_the_guest_section():
    installs = gate_suite.language_install(
        "python", install_packet(guest="`export A=1 && pip install pytest`"))
    assert installs.guest == "export A=1 && pip install pytest"
    assert installs.container is None

def test_install_none_is_read_as_none_not_as_absent():
    installs = gate_suite.language_install("rust", install_packet("none", "none"))
    assert installs.container is gate_suite.NO_INSTALL
    assert installs.guest is gate_suite.NO_INSTALL
    assert installs.container is not None and installs.guest is not None

def test_install_line_in_another_section_states_no_install():
    swapped = install_packet(container_section="## In the macOS guest",
                             guest_section="## Provisioning")
    # Each line sits under the other's heading: the container line under the guest heading, and
    # the guest line (added by hand) under the provisioning heading.
    text = swapped.replace("## Provisioning\n", "## Provisioning\n\n**Guest install:** `a`\n")
    text = text.replace("## In the macOS guest\n", "## In the macOS guest\n\n"
                        "**Container install:** `b`\n")
    installs = gate_suite.language_install("python", text)
    assert installs == gate_suite.LanguageInstall("python", None, None)

@pytest.mark.parametrize("value", ["pip install pytest", "`a` `b`", "", "`a` and `b`", "``",
                                   "none now", "`a` trailing"])
def test_malformed_install_value_states_no_install(value):
    installs = gate_suite.language_install("python", install_packet(value, value))
    assert installs.container is None and installs.guest is None

def test_packet_without_install_lines_states_none_on_both_sides():
    unstated = (PACKET_TEXT["rust"].replace("**Container install:** none", "")
                .replace("**Guest install:** none", ""))
    assert gate_suite.language_install("rust", unstated) == (
        gate_suite.LanguageInstall("rust", None, None))
    assert gate_suite.language_install("rust", None) == (
        gate_suite.LanguageInstall("rust", None, None))

def test_card_dependencies_command_is_read():
    card = "**Test command:** pytest\n**Dependencies command:** pip install -e .\n"
    assert gate_suite.read_card_dependencies(card) == "pip install -e ."

def test_card_dependencies_strips_comment_and_backticks():
    card = "**Dependencies command:** `pnpm install --frozen-lockfile`   <!-- the product's -->\n"
    assert gate_suite.read_card_dependencies(card) == "pnpm install --frozen-lockfile"

@pytest.mark.parametrize("card", [
    "**Dependencies command:** none\n",
    "**Dependencies command:** None   <!-- c -->\n",
    "**Dependencies command:**\n",
    "**Dependencies command:**   <!-- only a comment -->\n",
    "**Test command:** pytest\n",
])
def test_card_dependencies_none_or_absent_reads_as_no_command(card):
    assert gate_suite.read_card_dependencies(card) is None

def test_parse_request_carries_one_install_per_resolved_language():
    files = standard_files()
    files.files[CORE / PACKET_DIR / "python" / "environment.md"] = install_packet(
        "`py-container`", "`py-guest`")
    files.files[CORE / PACKET_DIR / "shell" / "environment.md"] = install_packet(
        "`sh-container`", "none")
    request = request_from(raw_input(languages=("python", "shell")), files)
    assert request.installs == (
        gate_suite.LanguageInstall("python", "py-container", "py-guest"),
        gate_suite.LanguageInstall("shell", "sh-container", gate_suite.NO_INSTALL))
