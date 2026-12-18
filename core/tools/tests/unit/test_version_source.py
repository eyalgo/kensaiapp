"""`version_source` — the answers the three version resolvers ask of a source file.

Every collaborator is a checked mock handed in through the arguments; nothing reaches a disk or git.
"""

from __future__ import annotations

from pathlib import Path
from unittest.mock import create_autospec

from kensai.domain.commit_builder.version_source import (
    SourceFiles,
    frontmatter_version,
    last_commit,
    pinned_last_commit,
)
from kensai.ports.filesystem import FileSystem
from kensai.ports.git import Git, GitError
from kensai.ports.pinned_source import PinnedSource, PinnedSources
from kensai.ports.skill_folders import SkillFolders

SHA = "a" * 40


def _git() -> Git:
    return create_autospec(Git, spec_set=True, instance=True)


def _disk(text: str | None = None, *, raises: Exception | None = None) -> FileSystem:
    disk = create_autospec(FileSystem, spec_set=True, instance=True)
    if raises is not None:
        disk.read.side_effect = raises
    else:
        disk.read.return_value = text
    return disk


def _files(pin: PinnedSource | None) -> SourceFiles:
    pins = create_autospec(PinnedSources, spec_set=True, instance=True)
    pins.of_core.return_value = pin
    return SourceFiles(
        disk=create_autospec(FileSystem, spec_set=True, instance=True),
        pins=pins,
        skills=create_autospec(SkillFolders, spec_set=True, instance=True),
    )


# --- last_commit ---------------------------------------------------------------------------


def test_last_commit_gives_none_when_git_raises_git_error():
    git = _git()
    git.last_commit_touching.side_effect = GitError(128, "fatal: bad revision")

    assert last_commit(Path("/repo"), "p.md", revision="HEAD", git=git) is None


def test_last_commit_gives_none_when_the_folder_is_gone():
    git = _git()
    git.last_commit_touching.side_effect = FileNotFoundError("no such folder")

    assert last_commit(Path("/gone"), "p.md", revision="HEAD", git=git) is None


def test_last_commit_gives_none_when_the_port_refuses_the_revision():
    git = _git()
    git.last_commit_touching.side_effect = ValueError("a value starting with '-'")

    assert last_commit(Path("/repo"), "p.md", revision="-x", git=git) is None


def test_last_commit_gives_the_id_git_answers():
    git = _git()
    git.last_commit_touching.return_value = SHA

    assert last_commit(Path("/repo"), "p.md", revision="HEAD", git=git) == SHA

    git.last_commit_touching.return_value = None

    assert last_commit(Path("/repo"), "p.md", revision="HEAD", git=git) is None


# --- pinned_last_commit --------------------------------------------------------------------


def test_a_pinned_root_asks_the_recorded_host_at_the_recorded_commit():
    git = _git()
    git.last_commit_touching.return_value = SHA
    files = _files(PinnedSource(host_root=Path("/host"), head="b" * 40))

    result = pinned_last_commit(Path("/pin"), "p.md", git=git, files=files)

    assert result == SHA
    files.pins.of_core.assert_called_once_with(Path("/pin") / "core")
    git.last_commit_touching.assert_called_once_with(Path("/host"), "p.md", revision="b" * 40)


def test_a_root_in_no_pin_is_asked_at_head():
    git = _git()
    git.last_commit_touching.return_value = SHA

    result = pinned_last_commit(Path("/repo"), "p.md", git=git, files=_files(None))

    assert result == SHA
    git.last_commit_touching.assert_called_once_with(Path("/repo"), "p.md", revision="HEAD")


def test_a_pin_with_no_recorded_commit_gives_none_and_git_is_never_asked():
    git = _git()
    files = _files(PinnedSource(host_root=Path("/host"), head=None))

    assert pinned_last_commit(Path("/pin"), "p.md", git=git, files=files) is None
    assert git.mock_calls == []


def test_the_path_reaches_git_as_given_with_its_slash_at_the_end():
    git = _git()
    git.last_commit_touching.return_value = SHA

    pinned_last_commit(Path("/repo"), ".claude/skills/d/", git=git, files=_files(None))

    git.last_commit_touching.assert_called_once_with(
        Path("/repo"), ".claude/skills/d/", revision="HEAD"
    )


# --- frontmatter_version -------------------------------------------------------------------


def test_frontmatter_version_reads_a_block_with_windows_line_endings():
    text = '---\r\nname: d\r\nmetadata:\r\n  version: "1.8.0"\r\n---\r\n\r\n# d\r\n'

    assert frontmatter_version(Path("SKILL.md"), disk=_disk(text)) == "1.8.0"


def test_frontmatter_version_gives_none_for_a_file_that_cannot_be_read():
    disk = _disk(raises=FileNotFoundError("absent"))

    assert frontmatter_version(Path("SKILL.md"), disk=disk) is None


def test_frontmatter_version_gives_none_for_no_closed_block_and_for_no_version_line():
    no_opening = 'name: d\n  version: "1.0.0"\n---\n'
    never_closed = '---\nname: d\n  version: "1.0.0"\n'
    no_version = "---\nname: d\n---\n"
    below_the_block = '---\nname: d\n---\n  version: "1.0.0"\n'

    for text in (no_opening, never_closed, no_version, below_the_block):
        assert frontmatter_version(Path("SKILL.md"), disk=_disk(text)) is None


def test_frontmatter_version_starts_a_new_line_at_a_form_feed():
    """The trailer's reader keeps its own line rule: it shares the pattern with the marker code,
    which ends a line at `\\n` alone, and not the way that code splits a file."""
    text = '---\nname: d\x0cversion: "2.0.0"\nversion: "1.0.0"\n---\n'

    assert frontmatter_version(Path("SKILL.md"), disk=_disk(text)) == "2.0.0"
