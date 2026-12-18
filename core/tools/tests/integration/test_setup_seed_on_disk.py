"""setup_seed over the disk: the two tracked templates, and the contract suites of its file port
and its repository port, each run over the real adapter and over the fake."""

from __future__ import annotations

import os
import subprocess
import sys
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

import pytest

import setup_seed
from setup_seed_test_support import FakeSeedFiles, FakeSeedRepository
from tests.unit.test_setup_seed import SEED_NAME, SEED_RELATIVE, recheck

TEMPLATES = Path(__file__).resolve().parents[3] / "templates" / "project-templates"


class TestTheStampedTemplates:
    """Layer 2 — reads the two tracked templates, stamped with a project name."""

    def stamped(self, name: str) -> str:
        return (TEMPLATES / name).read_text(encoding="utf-8").replace("<project>", "demo")

    def test_both_stamped_templates_are_recognized_with_every_skill_unsettled(self):
        for name in ("setup_seed_template.md", "setup_seed_prd_and_finish_line_template.md"):
            stamped = self.stamped(name)

            result = recheck(stamped)

            before = stamped.split("\n")
            after = result.split("\n")
            assert len(before) == len(after)
            changed = [(b, a) for b, a in zip(before, after) if b != a]
            # Only the design-run line (full seed only) is rewritten, and only by recognition.
            for old, new in changed:
                assert "**design run**" in old
                assert new.lstrip().startswith("- [x] ")
            stations = [row for row in after if row.startswith("- [ ] ")]
            assert stations, name

    def test_the_full_template_recognizes_its_design_run_and_experience_lines(self):
        stamped = self.stamped("setup_seed_template.md")

        result = recheck(stamped, "product-uxd", "product-design", "product-content")

        rows = result.split("\n")
        design_run = [row for row in rows if "**design run**" in row]
        experience = [row for row in rows if row.startswith("- [") and "**EXPERIENCE**" in row]
        assert design_run and design_run[0].lstrip().startswith("- [x] ")
        assert experience and experience[0].startswith("- [x] ")

    def test_the_full_template_carries_the_foundation_lines_and_ticks_them_when_settled(self):
        stamped = self.stamped("setup_seed_template.md")

        unsettled = recheck(stamped).split("\n")
        settled = recheck(stamped, "product-fdr", "product-architecture").split("\n")

        for skill in ("product-fdr", "product-architecture"):
            assert any(row.startswith("- [ ] ") and f"**{skill}**" in row for row in unsettled)
            assert any(row.startswith("- [x] ") and f"**{skill}**" in row for row in settled)


# --- the file port ---------------------------------------------------------------------------


class SeedFilesContract:
    """What every `SeedFiles` must do — run over the real adapter and over the fake."""

    def make(self, tmp_path) -> tuple[object, str]:
        raise NotImplementedError

    def make_folder(self, path: str) -> None:
        """A folder holds nothing until a file is in it, on the fake; the real disk needs it
        made before a file can be written into it."""
        raise NotImplementedError

    def test_a_crlf_text_reads_back_byte_for_byte_after_write(self, tmp_path):
        files, root = self.make(tmp_path)

        files.write(f"{root}/seed.md", "- [ ] one\r\n- [x] two\r\n")

        assert files.read(f"{root}/seed.md") == "- [ ] one\r\n- [x] two\r\n"

    def test_a_text_with_no_final_newline_reads_back_byte_for_byte_after_write(self, tmp_path):
        files, root = self.make(tmp_path)

        files.write(f"{root}/seed.md", "- [ ] one\n- [x] two")

        assert files.read(f"{root}/seed.md") == "- [ ] one\n- [x] two"

    def test_a_write_replaces_what_was_there(self, tmp_path):
        files, root = self.make(tmp_path)
        files.write(f"{root}/seed.md", "first text that is long")

        files.write(f"{root}/seed.md", "second")

        assert files.read(f"{root}/seed.md") == "second"

    def test_read_of_a_missing_file_is_none(self, tmp_path):
        files, root = self.make(tmp_path)

        assert files.read(f"{root}/missing.md") is None

    def test_list_dir_of_a_missing_folder_is_an_empty_list_and_is_sorted(self, tmp_path):
        files, root = self.make(tmp_path)
        files.write(f"{root}/b.md", "b")
        files.write(f"{root}/a.md", "a")

        assert files.list_dir(f"{root}/missing") == []
        assert files.list_dir(root) == ["a.md", "b.md"]

    def test_is_file_and_is_dir_tell_a_file_from_a_folder(self, tmp_path):
        files, root = self.make(tmp_path)
        self.make_folder(f"{root}/folder")
        files.write(f"{root}/folder/seed.md", "s")

        assert files.is_file(f"{root}/folder/seed.md") is True
        assert files.is_dir(f"{root}/folder") is True
        assert files.is_file(f"{root}/folder") is False
        assert files.is_dir(f"{root}/folder/seed.md") is False
        assert files.is_file(f"{root}/nothing") is False
        assert files.is_dir(f"{root}/nothing") is False


class TestTheRealSeedFiles(SeedFilesContract):
    def make(self, tmp_path):
        return setup_seed.SeedFiles(), str(tmp_path)

    def make_folder(self, path):
        os.makedirs(path)

    def test_write_leaves_no_staging_file_behind(self, tmp_path):
        files, root = self.make(tmp_path)

        files.write(f"{root}/seed.md", "text")
        files.write(f"{root}/seed.md", "text again")

        assert files.list_dir(root) == ["seed.md"]

    def test_write_keeps_the_mode_of_the_file_it_replaces(self, tmp_path):
        files, root = self.make(tmp_path)
        path = tmp_path / "seed.md"
        path.write_text("old", encoding="utf-8")
        path.chmod(0o640)

        files.write(str(path), "new")

        assert path.stat().st_mode & 0o777 == 0o640

    def test_write_lets_an_oserror_out_when_the_folder_is_missing(self, tmp_path):
        files, root = self.make(tmp_path)

        with pytest.raises(OSError):
            files.write(f"{root}/no-such-folder/seed.md", "text")

    def test_read_of_bytes_that_are_not_utf8_is_none(self, tmp_path):
        files, root = self.make(tmp_path)
        (tmp_path / "seed.md").write_bytes(b"\xff\xfe\x00bad")

        assert files.read(str(tmp_path / "seed.md")) is None


class TestTheFakeSeedFiles(SeedFilesContract):
    def make(self, tmp_path):
        return FakeSeedFiles(), "/fake"

    def make_folder(self, path):
        pass


# --- the repository port ---------------------------------------------------------------------

TOOLS = Path(__file__).resolve().parents[2]
DIRECTIONAL = "Finish-line: demo — progress: keeps the setup seed's checklist true"
HEADLINE_SUBJECT = "definition-chain: re-check demo's setup seed checklist against the disk"


def git(repo: str, *arguments: str) -> str:
    return subprocess.run(["git", "-C", repo, *arguments], check=True, capture_output=True,
                          text=True).stdout


@pytest.fixture(scope="module")
def scratch_core(tmp_path_factory) -> str:
    """A core folder the real commit builder runs from: every non-test module of this folder
    linked in, the `kensai` package the builder now lives in among them, and a `locked_python.sh`
    that runs this suite's own interpreter."""
    core = tmp_path_factory.mktemp("core")
    tools = core / "tools"
    tools.mkdir()
    for module in TOOLS.glob("*.py"):
        if not module.name.startswith("test_") and module.name != "conftest.py":
            (tools / module.name).symlink_to(module)
    (tools / "kensai").symlink_to(TOOLS / "kensai")
    runner = tools / "locked_python.sh"
    runner.write_text(f'#!/bin/sh\nexec "{sys.executable}" "$@"\n', encoding="utf-8")
    runner.chmod(0o755)
    return str(core)


@dataclass
class World:
    """One repository and what a contract test does to it, whichever implementation is under it."""
    repository: object
    repo: str
    core_dir: str
    commit_file: Callable[[str, str], None]
    write_working: Callable[[str, str], None]
    stage: Callable[[str], None]

    def commit(self, text_subject: str = HEADLINE_SUBJECT) -> str | None:
        return self.repository.commit(repo=self.repo, core_dir=self.core_dir,
                                      relative=SEED_RELATIVE, subject=text_subject,
                                      body="Written by the definition chain.",
                                      directional=DIRECTIONAL)


class SeedRepositoryContract:
    """What every `SeedRepository` must do — run over the real adapter on a git repository in
    `tmp_path` and over the fake."""

    def world(self, tmp_path, scratch_core) -> World:
        raise NotImplementedError

    def test_committed_text_gives_heads_bytes_with_crlf_kept(self, tmp_path, scratch_core):
        world = self.world(tmp_path, scratch_core)
        world.commit_file(SEED_RELATIVE, "- [ ] one\r\n- [x] two\r\n")

        assert world.repository.committed_text(world.repo, SEED_RELATIVE) == (
            "- [ ] one\r\n- [x] two\r\n")

    def test_committed_text_is_none_for_a_path_not_at_head(self, tmp_path, scratch_core):
        world = self.world(tmp_path, scratch_core)

        assert world.repository.committed_text(world.repo, "nothing/here.md") is None

    def test_committed_text_decodes_utf8_with_a_non_ascii_character(self, tmp_path, scratch_core):
        world = self.world(tmp_path, scratch_core)
        world.commit_file(SEED_RELATIVE, "- [ ] 4↳. café — 宿場\n")

        assert world.repository.committed_text(world.repo, SEED_RELATIVE) == (
            "- [ ] 4↳. café — 宿場\n")

    def test_staged_paths_lists_what_was_staged(self, tmp_path, scratch_core):
        world = self.world(tmp_path, scratch_core)
        assert world.repository.staged_paths(world.repo) == []

        world.write_working("b.md", "b")
        world.write_working("a.md", "a")
        world.stage("b.md")
        world.stage("a.md")

        assert world.repository.staged_paths(world.repo) == ["a.md", "b.md"]

    def test_commit_lands_the_one_path_so_committed_text_then_equals_the_file(
            self, tmp_path, scratch_core):
        world = self.world(tmp_path, scratch_core)
        world.commit_file(SEED_RELATIVE, "- [ ] one\n")
        world.write_working(SEED_RELATIVE, "- [x] one\n")

        refusal = world.commit()

        assert refusal is None
        assert world.repository.committed_text(world.repo, SEED_RELATIVE) == "- [x] one\n"

    def test_commit_does_not_stage_a_second_path(self, tmp_path, scratch_core):
        world = self.world(tmp_path, scratch_core)
        world.commit_file(SEED_RELATIVE, "- [ ] one\n")
        world.commit_file("other.md", "first\n")
        world.write_working(SEED_RELATIVE, "- [x] one\n")
        world.write_working("other.md", "second\n")

        refusal = world.commit()

        assert refusal is None
        assert world.repository.committed_text(world.repo, "other.md") == "first\n"

    def test_commit_returns_the_refusal_text_when_the_builder_refuses(
            self, tmp_path, scratch_core):
        world = self.world(tmp_path, scratch_core)
        world.commit_file(SEED_RELATIVE, "- [ ] one\n")
        world.write_working(SEED_RELATIVE, "- [x] one\n")
        world.write_working("other.md", "staged by the owner\n")
        world.stage("other.md")

        refusal = world.commit()

        assert isinstance(refusal, str) and refusal.strip()
        assert world.repository.committed_text(world.repo, SEED_RELATIVE) == "- [ ] one\n"


class TestTheRealSeedRepository(SeedRepositoryContract):
    def world(self, tmp_path, scratch_core) -> World:
        repo = tmp_path / "repo"
        repo.mkdir()
        hooks = tmp_path / "no-hooks"
        hooks.mkdir()
        for arguments in (("init", "-q", "-b", "main"), ("config", "user.email", "t@example.com"),
                          ("config", "user.name", "Test"), ("config", "commit.gpgsign", "false"),
                          ("config", "core.hooksPath", str(hooks))):
            git(str(repo), *arguments)

        def write_working(relative: str, text: str) -> None:
            path = repo / relative
            path.parent.mkdir(parents=True, exist_ok=True)
            with open(path, "w", encoding="utf-8", newline="") as handle:
                handle.write(text)

        def stage(relative: str) -> None:
            git(str(repo), "add", "--", relative)

        def commit_file(relative: str, text: str) -> None:
            write_working(relative, text)
            stage(relative)
            git(str(repo), "commit", "-q", "-m", f"add {relative}")

        commit_file("system/projects/demo/finish_line.md", "# Finish line\n")
        return World(setup_seed.SeedRepository(), str(repo), scratch_core, commit_file,
                     write_working, stage)

    def test_committed_text_raises_when_git_fails(self, tmp_path):
        with pytest.raises(setup_seed.SeedRepositoryError):
            setup_seed.SeedRepository().committed_text(str(tmp_path / "no-repo"), "a.md")

    def test_staged_paths_raises_when_git_fails(self, tmp_path):
        with pytest.raises(setup_seed.SeedRepositoryError):
            setup_seed.SeedRepository().staged_paths(str(tmp_path / "no-repo"))

    def test_the_commit_message_carries_role_scrum_master_and_surface_definition_chain(
            self, tmp_path, scratch_core):
        world = self.world(tmp_path, scratch_core)
        world.commit_file(SEED_RELATIVE, "- [ ] one\n")
        world.write_working(SEED_RELATIVE, "- [x] one\n")

        assert world.commit() is None

        message = git(world.repo, "log", "-1", "--format=%B")
        assert message.startswith(HEADLINE_SUBJECT)
        assert "Role: Scrum Master" in message
        assert "Surface: definition-chain" in message
        assert DIRECTIONAL in message
        assert "Co-Authored-By" not in message

    def test_commit_returns_text_when_the_builder_cannot_be_started(self, tmp_path):
        repo = tmp_path / "repo"
        repo.mkdir()

        refusal = setup_seed.SeedRepository().commit(
            repo=str(repo), core_dir=str(tmp_path / "no-core"), relative="a.md", subject="s",
            body="b", directional=DIRECTIONAL)

        assert isinstance(refusal, str) and refusal.strip()


class TestTheFakeSeedRepository(SeedRepositoryContract):
    def world(self, tmp_path, scratch_core) -> World:
        files = FakeSeedFiles()
        repository = FakeSeedRepository(files)
        repo = "/repo"

        def write_working(relative: str, text: str) -> None:
            files.write(f"{repo}/{relative}", text)

        def stage(relative: str) -> None:
            repository.staged.append(relative)

        def commit_file(relative: str, text: str) -> None:
            write_working(relative, text)
            repository.head[relative] = text

        return World(repository, repo, "/core", commit_file, write_working, stage)
