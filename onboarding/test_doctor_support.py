"""What the doctor's tests and the Brewfile's read of onboarding/doctor.sh, by sourcing it: its
inventory and the code-quality analyzers' pins and install commands. Sourcing runs no program, so
each read runs under a PATH that names no folder."""
from __future__ import annotations

import subprocess
from pathlib import Path

BASH = "/bin/bash"
DOCTOR = Path(__file__).resolve().parent / "doctor.sh"


def read_inventory() -> tuple[list[str], list[str]]:
    """The doctor's own `DOCTOR_INVENTORY` entries and `DOCTOR_AGENT_COMMANDS`, by sourcing it.

    Sourcing defines the arrays and runs nothing, so this reads no tool and no clone. It is the one
    source of every label, group, floor and the order they come in.
    """
    script = (
        'source "$1"; printf "%s\\n" "${DOCTOR_INVENTORY[@]}"; echo "--";'
        ' printf "%s\\n" "${DOCTOR_AGENT_COMMANDS[@]}"'
    )
    result = subprocess.run(
        [BASH, "-c", script, "caller", str(DOCTOR)],
        env={"PATH": "/nonexistent"}, capture_output=True, text=True, check=False,
    )
    assert (result.returncode, result.stderr) == (0, ""), result.stderr
    inventory, _, agents = result.stdout.partition("--\n")
    return (
        [line for line in inventory.splitlines() if line],
        [line for line in agents.splitlines() if line],
    )


def inventory() -> list[tuple[str, str, str]]:
    """Every inventory entry as `(group, label, floor)`; a malformed entry fails the caller."""
    entries = []
    for entry in read_inventory()[0]:
        fields = entry.split(" ")
        assert len(fields) == 3 and all(fields), f"not '<group> <label> <floor>': {entry!r}"
        entries.append((fields[0], fields[1], fields[2]))
    return entries


def quality_pins() -> dict[str, str]:
    """`{label: pin}` for every code-quality analyzer, in the doctor's order."""
    return {label: pin for group, label, pin in inventory() if group == "quality"}


def quality_installs() -> dict[str, str]:
    """The doctor's own `DOCTOR_QUALITY_INSTALL`, `{label: command}`, by sourcing it."""
    result = subprocess.run(
        [BASH, "-c", 'source "$1"; printf "%s\\n" "${DOCTOR_QUALITY_INSTALL[@]}"', "caller",
         str(DOCTOR)],
        env={"PATH": "/nonexistent"}, capture_output=True, text=True, check=False,
    )
    assert (result.returncode, result.stderr) == (0, ""), result.stderr
    return dict(line.split(" ", 1) for line in result.stdout.splitlines() if line)
