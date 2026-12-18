"""Gate fixtures: test_gate_suite_installs_support."""

from __future__ import annotations

import dataclasses
from pathlib import Path
import gate_suite

from testing.test_gate_suite_execution_support import (
    CARD_COMMAND,
    DASH,
    TOKEN,
    card_text,
)

from testing.test_gate_suite_findings_support import (
    CORE,
    PACKET_DIR,
    PACKET_TEXT,
)

from testing.test_gate_suite_matrices_support import (
    installed_all,
    run_python_cells,
    versioned_harness,
)


SUITE_127 = gate_suite.Completed(127, "suite out\n", "sh: 1: pytest: not found\n")

def composed(*stages: tuple[str, str], command: str = CARD_COMMAND, token: str = TOKEN) -> str:
    """The shell a run with installs issues: one outer group, each install and the dependencies
    command a brace group that names its stage on standard error and exits when it fails, then the
    test command last."""
    groups = "\n".join(
        f"{{ {line}\n}} || {{ echo '{token} {words}' >&2; exit 97; }}" for words, line in stages)
    return f"{{ {groups}\n{command}\n}}"

def with_installs(harness: Harness, language: str, container: str = "none",
                  guest: str = "none") -> None:
    """The language's packet stating these install lines (`none`, or a command in backticks)."""
    text = (PACKET_TEXT[language].replace("**Container install:** none",
                                          f"**Container install:** {container}")
            .replace("**Guest install:** none", f"**Guest install:** {guest}"))
    harness.files.files[Path(CORE) / PACKET_DIR / language / "environment.md"] = text

def stating_no_install(harness: Harness, language: str, side: str) -> None:
    path = Path(CORE) / PACKET_DIR / language / "environment.md"
    harness.files.files[path] = harness.files.files[path].replace(
        f"**{side} install:** none\n", "")

def with_dependencies(command: str = "dep") -> str:
    return card_text() + f"**Dependencies command:** {command}\n"

CELL_VERSIONS = ("3.11", "3.12")

def cell_harness(*, container: str = "none", guest: str = "none", dependencies: str | None = None,
                 results=None) -> Harness:
    """Two container cells and two macOS cells of the python packet, whose install lines and card
    dependencies are the arguments; every token the host hands out is the same one."""
    card = card_text() + (f"**Dependencies command:** {dependencies}\n" if dependencies else "")
    harness = versioned_harness(installed=installed_all(), linux_cells=2, card=card)
    path = Path(CORE) / PACKET_DIR / "python" / "environment.md"
    harness.files.files[path] = (harness.files.files[path]
                                 .replace("**Container install:** none",
                                          f"**Container install:** {container}")
                                 .replace("**Guest install:** none", f"**Guest install:** {guest}"))
    harness.processes.results = results or {}
    harness.host = dataclasses.replace(harness.host, new_token=lambda: TOKEN)
    return harness

def run_cells(harness: Harness):
    return run_python_cells(harness, CELL_VERSIONS)

UNIT_TIER = "pytest tests/unit"

def unit_tier_card(unit: str = UNIT_TIER, command: str = CARD_COMMAND) -> str:
    return card_text(command) + f"**Unit-tier command:** {unit}\n"

def whole_suite(step: str = "close", command: str = CARD_COMMAND) -> str:
    return f"Whole-suite run: {step} {DASH} {command}"

def assert_one_whole_suite_line(harness: Harness, step: str = "close") -> None:
    err = harness.err.getvalue()
    assert err.count("Whole-suite run:") == 1
    assert err.splitlines()[-1] == whole_suite(step) and err.endswith("\n")
    assert "Whole-suite run:" not in harness.out.getvalue()

def assert_no_whole_suite_line(harness: Harness) -> None:
    assert "Whole-suite run:" not in harness.out.getvalue() + harness.err.getvalue()
