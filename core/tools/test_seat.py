"""seat.py reads the seat a launcher stamped; it never judges one."""

from __future__ import annotations

import re
import subprocess
import sys
from pathlib import Path

import pytest

import seat

_SCRIPT = Path(__file__).with_name("seat.py")


def test_the_stamped_seat_passes_the_gate(capsys):
    assert seat.main(["scrum-master"], {"KENSAIAPP_SEAT": "scrum-master"}) == seat.PASSES
    assert capsys.readouterr().out == (
        "seat: scrum-master — stamped by the launcher; the posture gate passes\n"
    )


def test_another_stamped_seat_halts_the_gate(capsys):
    assert seat.main(["scrum-master"], {"KENSAIAPP_SEAT": "pm"}) == seat.WRONG_SEAT
    assert capsys.readouterr().out == (
        "seat: launched as pm, not scrum-master — halt: the posture is wrong\n"
    )


@pytest.mark.parametrize("environ", [{}, {"KENSAIAPP_SEAT": ""}, {"KENSAIAPP_SEAT": "  "}])
def test_no_stamp_leaves_the_gate_to_the_session(environ, capsys):
    assert seat.main(["pm"], environ) == seat.NOT_STAMPED
    assert capsys.readouterr().out == (
        "seat: none stamped — not a launched run; judge the posture by the session\n"
    )


@pytest.mark.parametrize("argv", [[], [""], ["pm", " "]])
def test_a_gate_names_at_least_one_seat(argv, capsys):
    assert seat.main(argv, {"KENSAIAPP_SEAT": "pm"}) == seat.USAGE
    assert "usage: seat.py <seat> [<seat> ...]" in capsys.readouterr().err


def test_a_gate_naming_two_seats_passes_either(capsys):
    assert seat.main(["scrum-master", "pm"], {"KENSAIAPP_SEAT": "pm"}) == seat.PASSES
    assert capsys.readouterr().out == "seat: pm — stamped by the launcher; the posture gate passes\n"
    assert seat.main(["scrum-master", "pm"], {"KENSAIAPP_SEAT": "qa"}) == seat.WRONG_SEAT
    assert capsys.readouterr().out == (
        "seat: launched as qa, not scrum-master or pm — halt: the posture is wrong\n"
    )


def test_the_script_reads_its_own_process_environment():
    result = subprocess.run(
        [sys.executable, str(_SCRIPT), "pm"],
        capture_output=True,
        text=True,
        check=False,
        env={"KENSAIAPP_SEAT": "pm", "PATH": "/usr/bin:/bin"},
    )
    assert result.returncode == seat.PASSES
    assert result.stdout.startswith("seat: pm — stamped by the launcher")


# --- every seat gate reads the stamp first -------------------------------------------------------

_HOST = Path(__file__).resolve().parents[2]
_OPENER = "**The seat is read first, not judged.**"
# Skills with a `## Posture` section that limits them to no seat.
_SEATLESS = {"kensaiapp-michi", "project-stamp", "development-audit"}
# The words a seat gate opens with, wherever in the file it stands.
_GATE_MARKERS = re.compile(r"\n## Posture\n|\*\*[A-Za-z ]+ (role|posture) only\.\*\*")


def _skills() -> list[Path]:
    return sorted((_HOST / "skills").glob("*/.claude/skills/*/SKILL.md"))


def _gated_skills() -> list[Path]:
    return [
        path for path in _skills()
        if _GATE_MARKERS.search(path.read_text(encoding="utf-8"))
        and path.parent.name not in _SEATLESS
    ]


def _gate_paragraph(text: str) -> str:
    start = text.index(_OPENER)
    end = text.find("\n\n", start)
    paragraph = text[start:] if end < 0 else text[start:end]
    return " ".join(paragraph.replace("\n  ", " ").split())


def test_the_host_has_seat_gated_skills():
    assert len(_gated_skills()) >= 40


@pytest.mark.parametrize("skill", _gated_skills(), ids=lambda path: path.parent.name)
def test_a_seat_gate_opens_by_reading_the_stamp_of_its_own_seat(skill):
    text = skill.read_text(encoding="utf-8")
    assert text.count(_OPENER) == 1, skill
    gate = _gate_paragraph(text)
    found = re.findall(r'"<CORE>/tools/seat\.py" ([a-z -]+)`', gate)
    assert len(found) == 1, (skill, gate)
    seats = found[0].split()
    after = text.split(_OPENER, 1)[1]
    role = re.search(
        r"\*\*[A-Za-z ]+ (role|posture)? ?only\.\*\*|\*\*[A-Za-z ]+ role required\.\*\*", after
    )
    assert role is not None, f"{skill}: no role line after the seat gate"
    # The words the gate overrides: the role line, or the paragraph straight after the gate where
    # the gate opens a step rather than a role line.
    role_paragraph = " ".join(after[role.start():].split("\n\n", 1)[0].split())
    next_paragraph = " ".join(after.split("\n\n", 2)[1].split()) if "\n\n" in after else ""
    names_seat = re.compile(rf"`{re.escape(seats[0])}:?`|{re.escape(seats[0])} session")
    assert names_seat.search(role_paragraph) or names_seat.search(next_paragraph), (
        skill, seats[0], role_paragraph[:200]
    )
