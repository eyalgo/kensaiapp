"""Tests for the journey server's adapters in `kensai_mcp/adapters/journey.py`: the machine's answers
to the ports, over folders and files each test writes into its own `tmp_path`.

The tests that run a program, or read the package's own modules, are in
`integration/test_adapters_journey_integration.py`.
"""

from __future__ import annotations

import os
from pathlib import Path

import pytest
from kensai_mcp.adapters.journey import (
    DiskChangeStateFiles,
    DiskInstanceRootMarks,
    DiskJourneyFiles,
    DiskLauncherDeclarations,
    DiskSkillFiles,
    SubprocessLauncherProcess,
)
from kensai_mcp.domain.journey.launcher_call import LauncherProcess
from kensai_mcp.ports.journey import (
    ChangeStateFiles,
    InstanceRootMarks,
    JourneyFiles,
    LauncherDeclarations,
)
from server_test_support import _launcher_md


def _instance(folder: Path, *, with_core: bool = True) -> Path:
    """Make `folder` an instance root: an AGENTS.md file and a system/projects/ folder."""
    (folder / "system" / "projects").mkdir(parents=True)
    (folder / "AGENTS.md").write_text("# agents\n", encoding="utf-8")
    if with_core:
        (folder / "core").mkdir()
    return folder


def test_the_disk_adapter_is_the_instance_root_port():
    assert isinstance(DiskInstanceRootMarks(), InstanceRootMarks)


def test_each_adapter_subclasses_the_port_it_answers():
    assert issubclass(DiskJourneyFiles, JourneyFiles)
    assert issubclass(DiskChangeStateFiles, ChangeStateFiles)
    assert issubclass(DiskLauncherDeclarations, LauncherDeclarations)
    assert issubclass(SubprocessLauncherProcess, LauncherProcess)


def test_a_main_checkout_is_marked(tmp_path):
    checkout = _instance(tmp_path / "checkout")

    assert DiskInstanceRootMarks().is_instance_root(checkout) is True


def test_a_change_worktree_inside_the_checkout_is_marked(tmp_path):
    checkout = _instance(tmp_path / "checkout")
    worktree = _instance(checkout / ".worktrees" / "2026-11-21_a-change")

    assert DiskInstanceRootMarks().is_instance_root(worktree) is True


def test_a_satellite_with_no_core_folder_is_marked(tmp_path):
    satellite = _instance(tmp_path / "satellite", with_core=False)

    assert not (satellite / "core").exists()
    assert DiskInstanceRootMarks().is_instance_root(satellite) is True


def test_the_folders_inside_a_checkout_are_not_marked(tmp_path):
    checkout = _instance(tmp_path / "checkout")
    (checkout / "system" / "projects" / "demo").mkdir()
    (checkout / ".worktrees").mkdir()
    marks = DiskInstanceRootMarks()

    inside = [
        checkout / "system",
        checkout / "core",
        checkout / "system" / "projects" / "demo",
        checkout / ".worktrees",
    ]
    assert [marks.is_instance_root(folder) for folder in inside] == [False] * 4


def test_a_folder_holding_system_projects_without_agents_md_is_not_marked(tmp_path):
    folder = tmp_path / "no-agents"
    (folder / "system" / "projects").mkdir(parents=True)

    assert DiskInstanceRootMarks().is_instance_root(folder) is False


def test_a_folder_holding_agents_md_without_system_projects_is_not_marked(tmp_path):
    folder = tmp_path / "no-projects"
    folder.mkdir()
    (folder / "AGENTS.md").write_text("# agents\n", encoding="utf-8")

    assert DiskInstanceRootMarks().is_instance_root(folder) is False


def test_a_folder_that_does_not_exist_is_not_marked(tmp_path):
    assert DiskInstanceRootMarks().is_instance_root(tmp_path / "nothing-here") is False


def test_journey_files_names_lists_files_and_folders_and_gives_nothing_for_a_missing_path(
    tmp_path,
):
    (tmp_path / "a-file.md").write_text("x", encoding="utf-8")
    (tmp_path / "a-folder").mkdir()

    files = DiskJourneyFiles()

    assert sorted(files.names(tmp_path)) == ["a-file.md", "a-folder"]
    assert files.names(tmp_path / "missing") == []
    assert files.names(tmp_path / "a-file.md") == []


def test_journey_files_tells_a_file_from_a_folder_and_decodes_utf8(tmp_path):
    written = tmp_path / "dash.md"
    written.write_text("one — two", encoding="utf-8")
    files = DiskJourneyFiles()

    assert files.is_file(written) and not files.is_dir(written)
    assert files.is_dir(tmp_path) and not files.is_file(tmp_path)
    assert not files.is_file(tmp_path / "missing") and not files.is_dir(tmp_path / "missing")
    assert files.read_text(written) == "one — two"


def test_the_real_port_reads_a_launcher_md_in_the_grouped_layout(tmp_path):
    skill_dir = tmp_path / "skills" / "pm" / ".claude" / "skills" / "seed-pick"
    skill_dir.mkdir(parents=True)
    (skill_dir / "launcher.md").write_text(_launcher_md(), encoding="utf-8")

    assert DiskLauncherDeclarations(tmp_path).read("seed-pick") == _launcher_md()


def test_a_skill_with_no_launcher_md_no_directory_and_two_directories_all_read_as_none(tmp_path):
    bare = tmp_path / "skills" / "pm" / ".claude" / "skills" / "bare"
    bare.mkdir(parents=True)
    for group in ("pm", "scrum-master"):
        twin = tmp_path / "skills" / group / ".claude" / "skills" / "twin"
        twin.mkdir(parents=True)
        (twin / "launcher.md").write_text(_launcher_md(), encoding="utf-8")
    port = DiskLauncherDeclarations(tmp_path)

    assert port.read("bare") is None
    assert port.read("no-such-skill") is None
    assert port.read("twin") is None


def test_the_real_port_decodes_utf8_and_raises_for_a_missing_file(tmp_path):
    written = tmp_path / "state.json"
    written.write_bytes("café — ok".encode("utf-8"))

    assert DiskChangeStateFiles().read_text(written) == "café — ok"
    with pytest.raises(FileNotFoundError):
        DiskChangeStateFiles().read_text(tmp_path / "absent.json")


def test_a_skills_files_are_listed_relative_to_its_folder_with_caches_and_links_left_out(tmp_path):
    folder = tmp_path / "skill"
    (folder / "templates").mkdir(parents=True)
    (folder / "SKILL.md").write_text("---\nname: skill\n---\n", encoding="utf-8")
    (folder / "templates" / "brief.md").write_text("# brief\n", encoding="utf-8")
    (folder / "__pycache__").mkdir()
    (folder / "__pycache__" / "x.pyc").write_bytes(b"\0")
    outside = tmp_path / "outside"
    outside.mkdir()
    (outside / "secret.md").write_text("secret\n", encoding="utf-8")
    (folder / "linked.md").symlink_to(outside / "secret.md")
    (folder / "linked-folder").symlink_to(outside)

    listed = sorted(path.as_posix() for path in DiskSkillFiles().files_under(folder))

    assert listed == ["SKILL.md", "templates/brief.md"]
    assert DiskSkillFiles().read_bytes(folder, Path("SKILL.md")) == b"---\nname: skill\n---\n"


def test_a_folder_that_is_not_there_lists_no_file(tmp_path):
    assert DiskSkillFiles().files_under(tmp_path / "missing") == []


def _skill_folder(tmp_path: Path) -> Path:
    folder = tmp_path / "skill"
    folder.mkdir()
    (folder / "SKILL.md").write_text("---\nname: skill\n---\n", encoding="utf-8")
    (tmp_path / "secret.md").write_text("secret\n", encoding="utf-8")
    return folder


def test_a_hard_linked_file_is_no_file_of_the_skill(tmp_path):
    folder = _skill_folder(tmp_path)
    os.link(tmp_path / "secret.md", folder / "hard.md")

    assert [path.as_posix() for path in DiskSkillFiles().files_under(folder)] == ["SKILL.md"]
    with pytest.raises(OSError):
        DiskSkillFiles().read_bytes(folder, Path("hard.md"))


def test_a_file_swapped_for_a_link_after_it_was_listed_is_not_read(tmp_path):
    folder = _skill_folder(tmp_path)
    assert DiskSkillFiles().files_under(folder) == [Path("SKILL.md")]
    (folder / "SKILL.md").unlink()
    (folder / "SKILL.md").symlink_to(tmp_path / "secret.md")

    with pytest.raises(OSError):
        DiskSkillFiles().read_bytes(folder, Path("SKILL.md"))


def test_a_folder_swapped_for_a_link_holds_no_file_and_reads_none(tmp_path):
    folder = _skill_folder(tmp_path)
    elsewhere = tmp_path / "elsewhere"
    elsewhere.mkdir()
    (elsewhere / "SKILL.md").write_text("secret\n", encoding="utf-8")
    moved = tmp_path / "moved"
    folder.rename(moved)
    folder.symlink_to(elsewhere)

    assert DiskSkillFiles().files_under(folder) == []
    with pytest.raises(OSError):
        DiskSkillFiles().read_bytes(folder, Path("SKILL.md"))


@pytest.mark.parametrize("relative", ["../secret.md", "/etc/hosts", "__pycache__/x.pyc"])
def test_a_path_that_leaves_the_folder_is_not_read(tmp_path, relative):
    folder = _skill_folder(tmp_path)
    (folder / "__pycache__").mkdir()
    (folder / "__pycache__" / "x.pyc").write_bytes(b"\0")

    with pytest.raises(OSError):
        DiskSkillFiles().read_bytes(folder, Path(relative))


def test_the_read_itself_follows_no_link_and_reads_no_pipe(tmp_path):
    # The read's own open is the last guard: a link or a pipe that appears between the check and
    # the read is refused there, and a pipe never blocks the server.
    from kensai_mcp.adapters import journey as adapters

    folder = _skill_folder(tmp_path)
    # The link points at a file with one link, so only the no-follow open refuses it.
    (tmp_path / "linked.md").write_text("linked\n", encoding="utf-8")
    (folder / "link.md").symlink_to(tmp_path / "linked.md")
    os.mkfifo(folder / "pipe")
    os.link(tmp_path / "secret.md", folder / "hard.md")

    for name in ("link.md", "pipe", "hard.md"):
        with pytest.raises(OSError):
            adapters._read_regular(folder / name)
    assert adapters._read_regular(folder / "SKILL.md") == b"---\nname: skill\n---\n"
