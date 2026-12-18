"""`SkillPathFolders` against real skill folders made under `tmp_path`."""

from __future__ import annotations

from pathlib import Path

from kensai.adapters.skill_folders import SkillPathFolders


def _flat(root: Path, name: str) -> Path:
    folder = root / ".claude" / "skills" / name
    folder.mkdir(parents=True)
    return folder


def _grouped(root: Path, group: str, name: str) -> Path:
    folder = root / "skills" / group / ".claude" / "skills" / name
    folder.mkdir(parents=True)
    return folder


def test_a_flat_skill_is_answered_relative_to_the_root(tmp_path):
    _flat(tmp_path, "design")

    assert SkillPathFolders().folder(tmp_path, "design") == Path(".claude/skills/design")


def test_a_grouped_skill_is_answered_relative_to_the_root(tmp_path):
    _grouped(tmp_path, "g", "design")

    assert SkillPathFolders().folder(tmp_path, "design") == Path("skills/g/.claude/skills/design")


def test_a_flat_link_into_a_group_answers_as_the_group(tmp_path):
    group = _grouped(tmp_path, "g", "design")
    flat = tmp_path / ".claude" / "skills" / "design"
    flat.parent.mkdir(parents=True)
    flat.symlink_to(group)

    assert SkillPathFolders().folder(tmp_path, "design") == Path("skills/g/.claude/skills/design")


def test_a_name_no_skill_has_answers_none(tmp_path):
    _flat(tmp_path, "design")

    assert SkillPathFolders().folder(tmp_path, "absent") is None


def test_a_name_two_groups_hold_answers_none(tmp_path):
    _grouped(tmp_path, "g1", "design")
    _grouped(tmp_path, "g2", "design")

    assert SkillPathFolders().folder(tmp_path, "design") is None


def test_a_path_in_place_of_a_name_answers_none(tmp_path):
    _flat(tmp_path, "design")

    assert SkillPathFolders().folder(tmp_path, ".claude/skills/design") is None
