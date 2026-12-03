"""Tests for which skills the journey server serves: by a start's role, and under which name, with
the skill files a fake handed in and the table of served names handed to `served_skills`.

The test that serves every real skill of every group is in
`integration/test_server_skills_integration.py`, and the real server serving over stdio is in
`e2e/test_server_skills_e2e.py`.
"""

from __future__ import annotations

import io
from pathlib import Path

import pytest
from kensai_mcp.domain.journey.skill_serving import ServedSkill
from kensai_mcp.entrypoints.kensaiapp import server as server_module
from kensai_mcp.entrypoints.kensaiapp.server import (
    SERVED_NAMES,
    SERVED_ROLES,
    served_skills,
)
from kensai_mcp.ports.journey import SkillFiles

ROOT = Path("/instance")


class _Files(SkillFiles):
    """A fake of the port: the relative paths it lists under each folder it knows."""

    def __init__(self, listed: dict[Path, list[str]]) -> None:
        self._listed = listed

    def files_under(self, folder: Path) -> list[Path]:
        return [Path(path) for path in self._listed.get(folder, [])]

    def read_bytes(self, folder: Path, relative: Path) -> bytes:
        raise AssertionError("choosing the served skills reads no file")


def _group(role: str) -> Path:
    return ROOT / "skills" / role / ".claude" / "skills"


GROUPS = {
    _group("tech-lead"): [
        "development-plan/SKILL.md",
        "development-plan/templates/plan.md",
        "ad-hoc-plan/SKILL.md",
        "notes/README.md",
        "deep/nested/SKILL.md",
    ],
    _group("pm"): ["seed-pick/SKILL.md"],
}


def test_the_tech_lead_is_the_one_role_served_today():
    assert SERVED_ROLES == ("tech-lead",)


def test_a_served_role_is_served_each_folder_of_its_group_that_holds_a_skill_md():
    served = served_skills("tech-lead", ROOT, _Files(GROUPS), served_names=SERVED_NAMES)

    assert served == (
        ServedSkill("ad-hoc-plan", _group("tech-lead") / "ad-hoc-plan"),
        ServedSkill("development-plan", _group("tech-lead") / "development-plan"),
    )


def test_a_role_not_yet_served_is_served_nothing_and_no_role_is_served_every_served_group():
    def served(role: str | None) -> tuple[ServedSkill, ...]:
        return served_skills(role, ROOT, _Files(GROUPS), served_names=SERVED_NAMES)

    assert served("pm") == ()
    assert served(None) == served("tech-lead")


def test_a_skill_is_served_under_the_name_the_names_table_gives_it():
    served = served_skills(
        "tech-lead",
        ROOT,
        _Files(GROUPS),
        served_names={"ad-hoc-plan": "plan-a-hand-opened-change"},
    )

    names = [skill.served_name for skill in served]
    assert names == ["plan-a-hand-opened-change", "development-plan"]


def test_served_names_has_no_default():
    with pytest.raises(TypeError, match="served_names"):
        served_skills("tech-lead", ROOT, _Files(GROUPS))


def test_served_names_is_given_by_keyword_only():
    with pytest.raises(TypeError, match="positional"):
        served_skills("tech-lead", ROOT, _Files(GROUPS), {})


def test_a_skill_left_out_at_start_is_named_on_standard_error(tmp_path):
    group = tmp_path / "skills" / "tech-lead" / ".claude" / "skills"
    (group / "good").mkdir(parents=True)
    (group / "good" / "SKILL.md").write_text(
        "---\nname: good\ndescription: d\n---\n", encoding="utf-8"
    )
    (group / "bad").mkdir()
    (group / "bad" / "SKILL.md").write_bytes(b"---\nname: bad\ndescription: caf\xe9\n---\n")
    diagnostics = io.StringIO()

    catalogue = server_module._skill_catalogue("tech-lead", tmp_path, diagnostics)

    assert catalogue is not None
    assert [entry["frontmatter"]["name"] for entry in catalogue.entries()] == ["good"]
    assert diagnostics.getvalue() == (
        "kensaiapp: the skill bad is not served: its SKILL.md is not UTF-8.\n"
    )
