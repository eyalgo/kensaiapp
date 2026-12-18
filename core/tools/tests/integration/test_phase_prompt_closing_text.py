"""Layer 2 — the phase command over the skill's own committed files.

Every case prints a phase's text from the real `prompts/` and `SKILL.md`, or from a copy of them in
a temporary instance with a real git history and a real ledger. Nothing is faked: the closing
commit's section is handed to each phase as the CP-2808 table says, word for word as the base had
it, and a piece the command cannot read is refused rather than left out.
"""

from __future__ import annotations

import io
import json
import re
from datetime import datetime, timezone
from pathlib import Path

import pytest
from kensai.domain.phase_ledger import cap_fired_line
from kensai.entrypoints.prompt_read_guard import run as guard_run
from testing.test_closing_commit_support import (
    ALL_PHASES, BASE_SECTION, CP_2817, PIECES, RECORD_KEYS, SKILL_DIR, file_text, flat, holds,
    printed, section_by_phases)
from testing.test_phase_prompt_support import Instance

SLOT = "<!-- closing commit text -->"
MARKERS = ("<!-- hand to:", "<!-- closing text:", "<!-- end closing text:", SLOT)
REFUSED_CLOSE = "phase_prompt: refused close — a task is still to build or defer\n"


@pytest.fixture
def real(tmp_path: Path) -> Instance:
    return Instance(tmp_path, real_skill=True)


def _copy(tmp_path: Path, name: str) -> Instance:
    (tmp_path / name).mkdir()
    return Instance(tmp_path / name, real_skill=True)


def _cap(instance: Instance) -> None:
    instance.ledger.write_text(cap_fired_line(datetime.now(timezone.utc)))


def _closed(instance: Instance) -> Instance:
    instance.land(1)
    instance.land(2)
    return instance


def test_each_phases_output_carries_the_pieces_the_table_gives_it_and_no_other():
    for phase in ALL_PHASES:
        out = printed(phase)
        for number, key, phases, _ in PIECES:
            assert holds(out, key) == (phase in phases), (phase, number)


def test_each_phases_output_carries_every_line_of_its_pieces_and_no_line_of_another():
    """A line of another piece is not counted where the phase also holds it apart from that piece:
    the plain `git log` command stands in the halt's read-back and in some prompts of their own."""
    section = [(phases, flat(unit)) for phases, unit in section_by_phases()]
    for phase in ALL_PHASES:
        out = flat(printed(phase))
        given = [unit for phases, unit in section if phase in phases]
        own = flat(file_text(f"prompts/{phase.replace('-', '_')}.md"))

        assert [unit for unit in given if unit not in out] == [], phase
        assert [unit for phases, unit in section
                if phase not in phases and unit in out
                and unit not in own and not any(unit in held for held in given)] == [], phase


def _record_block(out: str) -> list[str]:
    lines = out.splitlines()
    first = next(i for i, line in enumerate(lines) if line.startswith(RECORD_KEYS[0]))
    start = max(i for i in range(first) if lines[i].startswith("```"))
    end = next(i for i in range(first, len(lines)) if lines[i].startswith("```"))
    return lines[start + 1:end]


def test_the_close_output_holds_the_subject_the_record_the_check_command_and_the_read_back():
    out = printed("close")
    block = _record_block(out)

    assert holds(out, "- **Subject:** `developer: <key> — implementation complete`")
    in_base_order = RECORD_KEYS[:4] + [RECORD_KEYS[5], RECORD_KEYS[4], RECORD_KEYS[6]]
    positions = [next(i for i, line in enumerate(block) if line.startswith(key))
                 for key in in_base_order]
    assert positions == sorted(positions)
    assert block[0].startswith("Deferred: task <N>")
    assert "--check-commit-shape" in out
    assert "The output **must** contain" in out


def test_the_build_output_holds_rule_discrimination_and_the_check_and_none_of_the_closes_text():
    out = printed("build")

    assert holds(out, "- Rule discrimination (task N)")
    assert "--check-commit-shape" in out
    assert not holds(out, "- **Subject:**")
    assert not holds(out, "Skills run this session:")
    assert "**The seal refuses a branch that does not carry it.**" not in out


def test_landing_and_resume_outputs_hold_no_piece():
    for phase in ("landing", "resume"):
        out = printed(phase)
        for number, key, _, _ in PIECES:
            assert not holds(out, key), (phase, number)


def test_no_output_but_the_closes_holds_the_whole_record():
    for phase in ALL_PHASES:
        whole = all(holds(printed(phase), key) for key in RECORD_KEYS)
        assert whole == (phase == "close"), phase


def test_no_output_holds_a_marker_line_or_the_slot_line():
    for phase in ALL_PHASES:
        for line in printed(phase).splitlines():
            assert not line.strip().startswith(MARKERS), (phase, line)


def _units(text: str) -> list[str]:
    """Fenced lines exactly, and the text between fences with its whitespace collapsed."""
    units, loose, fenced = [], [], False
    for line in text.splitlines():
        if line.startswith("```"):
            units.append(" ".join(" ".join(loose).split()))
            loose = []
            fenced = not fenced
            units.append(line)
        elif fenced:
            units.append(line)
        else:
            loose.append(line)
    units.append(" ".join(" ".join(loose).split()))
    return [unit for unit in units if unit]


def test_the_close_output_holds_every_line_of_the_base_section_in_order():
    base = BASE_SECTION.read_text()
    out = printed("close")
    tail = base.rstrip().splitlines()[-1][-40:]
    section = out[out.index("### The closing commit"):out.index(tail) + len(tail)]

    old, new = CP_2817
    expected = _units(base.replace(old, new))
    assert _units(section) == expected


def _refused(instance: Instance, phase: str, path: Path) -> None:
    before = instance.ledger.read_bytes() if instance.ledger.exists() else b""

    code, stdout, stderr = instance.ask(phase)

    assert (code, stdout) == (1, b"")
    assert stderr == f"phase_prompt: cannot read the {phase} prompt at {path}\n"
    assert (instance.ledger.read_bytes() if instance.ledger.exists() else b"") == before


def test_a_piece_that_cannot_be_read_is_refused_and_not_logged(tmp_path):
    gone = _copy(tmp_path, "source")
    _cap(gone)
    (gone.prompts / "closing_commit.md").unlink()
    _refused(gone, "pause", gone.prompts / "closing_commit.md")

    no_skill = _closed(_copy(tmp_path, "skill"))
    (no_skill.prompts.parent / "SKILL.md").unlink()
    _refused(no_skill, "close", no_skill.prompts.parent / "SKILL.md")

    cut = _closed(_copy(tmp_path, "cut"))
    skill = cut.prompts.parent / "SKILL.md"
    skill.write_text(skill.read_text().replace("<!-- closing text: halt-read-back -->", ""))
    _refused(cut, "close", skill)

    bad = _closed(_copy(tmp_path, "bad"))
    source = bad.prompts / "closing_commit.md"
    source.write_text(source.read_text() + "\n<!-- hand to: nowhere -->\ntext\n")
    _refused(bad, "close", source)


def test_with_skill_md_gone_the_pause_is_still_handed(real):
    _cap(real)
    (real.prompts.parent / "SKILL.md").unlink()

    code, stdout, stderr = real.ask("pause")

    assert (code, stderr) == (0, "")
    assert holds(stdout.decode(), "Commit it through the shared builder")


def test_a_prompt_with_no_slot_is_handed_with_closing_commit_md_gone(real):
    real.save_review()
    real.land(1)
    (real.prompts / "closing_commit.md").unlink()

    code, stdout, stderr = real.ask("landing")

    assert (code, stderr) == (0, "")
    assert stdout == (real.prompts / "landing.md").read_bytes()


def test_a_close_with_a_task_left_is_refused_and_prints_none_of_the_section(real):
    real.land(1)

    code, stdout, stderr = real.ask("close")

    assert (code, stdout, stderr) == (1, b"", REFUSED_CLOSE)


def test_a_review_with_a_counting_result_prints_its_language_lines_first_then_the_prompts_bytes(
        real):
    real.save_review()

    code, stdout, stderr = real.ask("review")

    text = stdout.decode()
    assert (code, stderr) == (0, "")
    assert text.startswith("==> A saved review result counts")
    heading = "==> Review prompt <==\n"
    prompt = text[text.index(heading) + len(heading):]
    assert prompt == printed("review")


def test_a_hand_over_adds_one_ledger_line(real):
    _closed(real)

    assert real.ask("close")[0] == 0
    assert real.ledger_phases() == ("close",)
    assert len(real.ledger.read_text().splitlines()) == 1


def test_the_read_guard_denies_a_read_and_a_cat_of_closing_commit_md_and_is_silent_on_skill_md():
    environ = {"KENSAIAPP_SEAT": "developer", "KENSAIAPP_PHASE_LEDGER": "/runs/a.phases.jsonl"}
    core = SKILL_DIR.parents[4] / "core"
    source = SKILL_DIR / "prompts" / "closing_commit.md"

    def decide(payload: dict) -> dict | None:
        out = io.StringIO()
        guard_run(json.dumps(payload).encode(), environ, core_root=core, stdout=out)
        return json.loads(out.getvalue()) if out.getvalue() else None

    read = decide({"tool_name": "Read", "tool_input": {"file_path": str(source)}})
    relative = source.relative_to(SKILL_DIR.parents[4])
    cat = decide({"tool_name": "Bash", "tool_input": {"command": f"cat {relative}"}})
    skill = decide({"tool_name": "Read", "tool_input": {"file_path": str(SKILL_DIR / "SKILL.md")}})

    reason = ("prompt_read_guard: the development-implementation prompts are handed out by "
              "phase_prompt.py — ask it for the phase")
    for denied in (read, cat):
        assert denied["hookSpecificOutput"]["permissionDecision"] == "deny"
        assert denied["hookSpecificOutput"]["permissionDecisionReason"] == reason
    assert skill is None


def test_one_close_output_holds_the_re_close_rule_the_whole_record_and_the_re_close_read_back():
    out = printed("close")

    assert "**A re-close makes a new marker.**" in out
    assert all(holds(out, key) for key in RECORD_KEYS)
    assert "**On a re-close, that is not enough,**" in out
    assert re.search(r"^Skills run this session:", out, re.MULTILINE)
