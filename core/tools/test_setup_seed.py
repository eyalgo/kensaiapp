"""The setup seed's re-check, tested from the pure text functions outward.

WHY THIS FILE LOOKS LIKE THIS
    `recheck_text` and `only_boxes_differ` are pure, so their tests hand in text and read text
    back, with no fake. The file port, the repository port and the orchestrator that follow are
    tested below them, each through the collaborators the orchestrator is handed.
"""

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

TEMPLATES = Path(__file__).resolve().parents[1] / "templates" / "project-templates"

ALL_SKILLS = ("product-prd", "project-finish-line", "product-srs", "product-uxd",
              "product-design", "product-content", "product-sdd", "product-fdr",
              "product-architecture")


def settled_only(*skills: str) -> dict[str, bool]:
    return {skill: skill in skills for skill in ALL_SKILLS}


def line(box: str, name: str, *, indent: str = "", tail: str = " — text") -> str:
    return f"{indent}- [{box}] 1. **{name}**{tail}"


FULL_SEED = "\n".join([
    "# Seed",
    "",
    "## Stations",
    "",
    line(" ", "product-prd"),
    "  continuation of the PRD item",
    "",
    line(" ", "project-finish-line"),
    line(" ", "product-srs"),
    line(" ", "EXPERIENCE", tail=" — beside **beside** it"),
    "",
    line(" ", "product-uxd", indent="  "),
    line(" ", "product-design", indent="  "),
    line(" ", "product-content", indent="  "),
    line(" ", "design run", indent="  "),
    "",
    line(" ", "product-sdd"),
    "",
])


def recheck(text: str, *settled: str) -> str:
    return setup_seed.recheck_text(text, settled_only(*settled))


class TestDocumentLines:
    def test_a_settled_document_line_ticks(self):
        text = line(" ", "product-prd") + "\n"

        assert recheck(text, "product-prd") == line("x", "product-prd") + "\n"

    def test_an_unsettled_document_line_unticks(self):
        text = line("x", "product-prd") + "\n"

        assert recheck(text) == line(" ", "product-prd") + "\n"

    def test_one_pass_both_ticks_and_unticks(self):
        text = line("x", "product-prd") + "\n" + line(" ", "product-srs") + "\n"

        result = recheck(text, "product-srs")

        assert result == line(" ", "product-prd") + "\n" + line("x", "product-srs") + "\n"

    def test_a_skill_that_produces_two_documents_ticks_only_when_the_caller_says_settled(self):
        text = line(" ", "product-architecture") + "\n"

        assert recheck(text) == text
        assert recheck(text, "product-architecture") == line("x", "product-architecture") + "\n"

    def test_every_design_run_line_is_written_ticked(self):
        text = line(" ", "design run", indent="  ") + "\n" + line("x", "design run") + "\n"

        result = recheck(text)

        assert result == (line("x", "design run", indent="  ") + "\n"
                          + line("x", "design run") + "\n")

    def test_no_unticked_box_remains_once_every_document_line_is_settled(self):
        result = recheck(FULL_SEED, *ALL_SKILLS)

        unticked = [row for row in result.split("\n") if row.lstrip(" \t").startswith("- [ ]")]
        assert unticked == []

    def test_an_edited_line_that_keeps_its_box_and_bold_name_is_still_set(self):
        text = "- [ ] 3. **product-srs** — rewritten by the owner entirely\n"

        assert recheck(text, "product-srs") == (
            "- [x] 3. **product-srs** — rewritten by the owner entirely\n")

    def test_a_bold_word_later_on_a_line_is_not_read_as_its_skill(self):
        text = "- [ ] 4. **EXPERIENCE** — runs **product-prd** beside it\n"

        assert recheck(text, "product-prd") == text

    def test_a_line_with_fewer_than_two_bold_markers_has_no_bold_name(self):
        text = "- [ ] 1. **product-prd — never closed\n"

        assert recheck(text, "product-prd") == text

    def test_a_tab_indented_checklist_line_is_recognized(self):
        text = "\t- [ ] 1. **product-prd** — text\n"

        assert recheck(text, "product-prd") == "\t- [x] 1. **product-prd** — text\n"


class TestTheExperienceParent:
    def test_the_experience_parent_ticks_when_its_document_children_are_all_ticked(self):
        for design_run_box in (" ", "x"):
            text = FULL_SEED.replace(line(" ", "design run", indent="  "),
                                     line(design_run_box, "design run", indent="  "))

            result = recheck(text, "product-uxd", "product-design", "product-content")

            assert line("x", "EXPERIENCE", tail=" — beside **beside** it") in result

    def test_the_experience_parent_unticks_while_a_document_child_is_unticked(self):
        text = FULL_SEED.replace(line(" ", "EXPERIENCE", tail=" — beside **beside** it"),
                                 line("x", "EXPERIENCE", tail=" — beside **beside** it"))

        for missing in ("product-uxd", "product-design", "product-content"):
            settled = {"product-uxd", "product-design", "product-content"} - {missing}

            result = recheck(text, *settled)

            assert line(" ", "EXPERIENCE", tail=" — beside **beside** it") in result

    def test_the_design_run_line_counts_toward_neither_result_of_the_experience_parent(self):
        ticked = recheck(FULL_SEED, "product-uxd", "product-design", "product-content")
        unticked = recheck(FULL_SEED, "product-uxd", "product-design")

        assert line("x", "EXPERIENCE", tail=" — beside **beside** it") in ticked
        assert line(" ", "EXPERIENCE", tail=" — beside **beside** it") in unticked

    def test_an_experience_parent_with_no_document_bearing_child_is_left_as_it_is(self):
        for children in ([], [line(" ", "design run", indent="  ")],
                         [line(" ", "something else", indent="  ")]):
            for box in (" ", "x"):
                text = "\n".join([line(box, "EXPERIENCE"), *children, ""])

                result = recheck(text, "product-uxd", "product-design", "product-content")

                assert result.split("\n")[0] == line(box, "EXPERIENCE")

    def test_experience_children_end_at_the_first_non_blank_line_indented_no_further(self):
        text = "\n".join([
            line(" ", "EXPERIENCE"),
            line(" ", "product-uxd", indent="  "),
            line(" ", "product-sdd"),
            "",
        ])

        result = recheck(text, "product-uxd")

        assert result.split("\n")[0] == line("x", "EXPERIENCE")

    def test_a_following_top_level_item_is_not_read_as_a_child(self):
        text = "\n".join([
            line(" ", "EXPERIENCE"),
            line(" ", "product-uxd", indent="  "),
            line("x", "product-sdd"),
            "",
        ])

        result = recheck(text, "product-sdd")

        assert result.split("\n")[0] == line(" ", "EXPERIENCE")

    def test_blank_lines_inside_the_experience_block_do_not_end_it(self):
        text = "\n".join([
            line(" ", "EXPERIENCE"),
            "",
            line(" ", "product-uxd", indent="  "),
            "",
            line(" ", "product-design", indent="  "),
            "",
        ])

        result = recheck(text, "product-uxd", "product-design")

        assert result.split("\n")[0] == line("x", "EXPERIENCE")


class TestWhatIsLeftAlone:
    def test_a_line_the_owner_rewrote_out_of_recognition_is_left_byte_for_byte(self):
        text = "- [ ] PRD — done by hand\n"

        assert recheck(text, "product-prd") == text

    def test_prose_and_continuation_lines_are_untouched(self):
        text = "\n".join([
            "Some prose with [ ] in it",
            line(" ", "product-prd"),
            "  [ ] a continuation line with no dash",
            "  - not a checklist line [x]",
            "",
        ])

        result = recheck(text, "product-prd").split("\n")
        expected = text.split("\n")
        expected[1] = line("x", "product-prd")
        assert result == expected

    def test_an_upper_case_box_is_written_lower_case_from_the_disk(self):
        ticked = recheck(line("X", "product-prd") + "\n", "product-prd")
        unticked = recheck(line("X", "product-prd") + "\n")

        assert ticked == line("x", "product-prd") + "\n"
        assert unticked == line(" ", "product-prd") + "\n"

    def test_a_crlf_seed_comes_back_with_every_other_byte_unchanged(self):
        text = FULL_SEED.replace("\n", "\r\n")

        result = recheck(text, "product-prd")

        assert result == text.replace(line(" ", "product-prd") + "\r\n",
                                      line("x", "product-prd") + "\r\n").replace(
            line(" ", "design run", indent="  ") + "\r\n",
            line("x", "design run", indent="  ") + "\r\n")

    def test_a_seed_with_no_final_newline_comes_back_without_one(self):
        text = line(" ", "product-prd")

        assert recheck(text, "product-prd") == line("x", "product-prd")

    def test_a_text_whose_boxes_already_match_is_returned_equal(self):
        text = line("x", "product-prd") + "\n" + line("x", "design run") + "\n"

        assert recheck(text, "product-prd") == text


class TestOnlyBoxesDiffer:
    SKILLS = ALL_SKILLS

    def test_only_boxes_differ_is_true_for_box_only_differences(self):
        before = line(" ", "product-prd") + "\n" + line("X", "product-srs") + "\n"
        after = line("x", "product-prd") + "\n" + line("x", "product-srs") + "\n"

        assert setup_seed.only_boxes_differ(before, after, self.SKILLS) is True

    def test_only_boxes_differ_is_true_for_the_experience_and_design_run_lines(self):
        before = line(" ", "EXPERIENCE") + "\n" + line(" ", "design run", indent="  ") + "\n"
        after = line("x", "EXPERIENCE") + "\n" + line("x", "design run", indent="  ") + "\n"

        assert setup_seed.only_boxes_differ(before, after, self.SKILLS) is True

    def test_only_boxes_differ_is_false_for_a_text_edit_an_added_line_or_a_removed_line(self):
        before = line(" ", "product-prd") + "\n"

        assert setup_seed.only_boxes_differ(
            before, line("x", "product-prd", tail=" — edited") + "\n", self.SKILLS) is False
        assert setup_seed.only_boxes_differ(
            before, before + "added\n", self.SKILLS) is False
        assert setup_seed.only_boxes_differ(
            before + "removed\n", before, self.SKILLS) is False

    def test_only_boxes_differ_is_false_for_a_box_change_on_an_unrecognized_line(self):
        assert setup_seed.only_boxes_differ(
            "- [ ] PRD — by hand\n", "- [x] PRD — by hand\n", self.SKILLS) is False
        assert setup_seed.only_boxes_differ(
            line(" ", "some-other-skill") + "\n",
            line("x", "some-other-skill") + "\n", self.SKILLS) is False

    def test_only_boxes_differ_is_true_for_identical_texts(self):
        text = line(" ", "product-prd") + "\n"

        assert setup_seed.only_boxes_differ(text, text, self.SKILLS) is True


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


# --- finding the seed, and the file port -----------------------------------------------------

INSTANCE = "/instance"
SEEDBED = f"{INSTANCE}/system/projects/demo/journey/nemawashi"
SEED_NAME = "2026-11-17_define-the-product"


def find(files: FakeSeedFiles) -> str | None:
    return setup_seed.find_seed(files, INSTANCE, "demo")


class TestFindingTheSeed:
    def test_a_file_seed_beside_the_readme_is_the_setup_seed(self):
        files = FakeSeedFiles({f"{SEEDBED}/README.md": "r", f"{SEEDBED}/{SEED_NAME}.md": "s"})

        assert find(files) == f"{SEEDBED}/{SEED_NAME}.md"

    def test_a_folder_seed_gives_its_seed_md(self):
        files = FakeSeedFiles({f"{SEEDBED}/{SEED_NAME}/seed.md": "s"})

        assert find(files) == f"{SEEDBED}/{SEED_NAME}/seed.md"

    def test_a_second_seed_at_the_root_means_no_setup_seed(self):
        files = FakeSeedFiles({f"{SEEDBED}/{SEED_NAME}.md": "s",
                               f"{SEEDBED}/2026-11-18_another-idea.md": "s"})

        assert find(files) is None

    def test_a_seed_only_in_unpicked_trail_or_drop_is_not_the_setup_seed(self):
        for folder in ("unpicked", "trail", "drop"):
            files = FakeSeedFiles({f"{SEEDBED}/README.md": "r",
                                   f"{SEEDBED}/{folder}/{SEED_NAME}.md": "s"})

            assert find(files) is None, folder

    def test_a_folder_seed_inside_unpicked_trail_or_drop_is_not_counted_either(self):
        for folder in ("unpicked", "trail", "drop"):
            files = FakeSeedFiles({f"{SEEDBED}/{SEED_NAME}.md": "s",
                                   f"{SEEDBED}/{folder}/seed.md": "s"})

            assert find(files) == f"{SEEDBED}/{SEED_NAME}.md", folder

    def test_one_seed_of_another_name_is_not_the_setup_seed(self):
        files = FakeSeedFiles({f"{SEEDBED}/2026-11-17_define-the-product-better.md": "s"})

        assert find(files) is None

    def test_a_folder_without_a_seed_md_is_not_counted(self):
        files = FakeSeedFiles({f"{SEEDBED}/{SEED_NAME}.md": "s",
                               f"{SEEDBED}/2026-11-18_idea/notes.md": "n"})

        assert find(files) == f"{SEEDBED}/{SEED_NAME}.md"

    def test_an_empty_or_missing_root_gives_none(self):
        assert find(FakeSeedFiles()) is None
        assert find(FakeSeedFiles({f"{SEEDBED}/README.md": "r"})) is None

    def test_find_seed_reads_the_disk_each_call_so_a_retired_seed_is_gone(self):
        files = FakeSeedFiles({f"{SEEDBED}/{SEED_NAME}.md": "s"})
        assert find(files) == f"{SEEDBED}/{SEED_NAME}.md"

        files.files[f"{SEEDBED}/trail/{SEED_NAME}.md"] = files.files.pop(
            f"{SEEDBED}/{SEED_NAME}.md")

        assert find(files) is None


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

TOOLS = Path(__file__).resolve().parent
SEEDBED_RELATIVE = "system/projects/demo/journey/nemawashi"
SEED_RELATIVE = f"{SEEDBED_RELATIVE}/{SEED_NAME}.md"
DIRECTIONAL = "Finish-line: demo — progress: keeps the setup seed's checklist true"
HEADLINE_SUBJECT = "definition-chain: re-check demo's setup seed checklist against the disk"


def git(repo: str, *arguments: str) -> str:
    return subprocess.run(["git", "-C", repo, *arguments], check=True, capture_output=True,
                          text=True).stdout


@pytest.fixture(scope="module")
def scratch_core(tmp_path_factory) -> str:
    """A core folder the real commit builder runs from: every non-test module of this folder
    linked in, and a `locked_python.sh` that runs this suite's own interpreter."""
    core = tmp_path_factory.mktemp("core")
    tools = core / "tools"
    tools.mkdir()
    for module in TOOLS.glob("*.py"):
        if not module.name.startswith("test_") and module.name != "conftest.py":
            (tools / module.name).symlink_to(module)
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


# --- the orchestrator ------------------------------------------------------------------------

CORE_DIR = "/core"
HEADLINE = "chain product-docs · demo"
SEED_PATH = f"{INSTANCE}/{SEED_RELATIVE}"
SHUKUBA = f"{INSTANCE}/system/projects/demo/journey/shukuba"
UNSETTLED_SEED = line(" ", "product-prd") + "\n"
SETTLED_SEED = line("x", "product-prd") + "\n"
PRD_SETTLED = {"product-prd": True}


@dataclass
class Rig:
    files: FakeSeedFiles
    repository: FakeSeedRepository
    notifier: object
    orchestrator: setup_seed.SetupSeed

    def recheck(self, settled: dict[str, bool] | None = None) -> None:
        self.orchestrator.recheck(instance_root=INSTANCE, project="demo", core_dir=CORE_DIR,
                                  headline=HEADLINE,
                                  settled=PRD_SETTLED if settled is None else settled)

    def messages(self) -> list[str]:
        return [call.args[0] for call in self.notifier.send.call_args_list]


def rig(*, seed: str | None = UNSETTLED_SEED, head: str | None = UNSETTLED_SEED,
        extra: dict[str, str] | None = None) -> Rig:
    import chain
    from unittest.mock import create_autospec

    files = FakeSeedFiles(dict(extra or {}))
    if seed is not None:
        files.files[SEED_PATH] = seed
    repository = FakeSeedRepository(files, {} if head is None else {SEED_RELATIVE: head})
    notifier = create_autospec(chain.Notifier, spec_set=True, instance=True)
    notifier.send.return_value = True
    return Rig(files, repository, notifier,
               setup_seed.SetupSeed(files=files, repository=repository, notifier=notifier))


class TestTheOrchestrator:
    def test_no_seed_means_no_write_no_repository_call_and_no_message(self):
        world = rig(seed=None)

        world.recheck()

        assert world.files.writes == []
        assert world.repository.commits == []
        assert world.messages() == []

    def test_every_box_matching_and_the_seed_matching_head_writes_nothing_and_commits_nothing(self):
        world = rig(seed=SETTLED_SEED, head=SETTLED_SEED)

        world.recheck()

        assert world.files.writes == []
        assert world.repository.commits == []
        assert world.messages() == []

    def test_an_earlier_tick_left_uncommitted_is_committed_with_nothing_new_to_set(self):
        world = rig(seed=SETTLED_SEED, head=UNSETTLED_SEED)

        world.recheck()

        assert world.files.writes == []
        assert [commit["relative"] for commit in world.repository.commits] == [SEED_RELATIVE]
        assert world.messages() == []

    def test_a_tick_over_the_owners_uncommitted_text_edit_writes_the_box_makes_no_commit_and_tells_the_owner_once(self):
        world = rig(seed=line(" ", "product-prd", tail=" — the owner's edit") + "\n",
                    head=line(" ", "product-prd") + "\n")

        world.recheck()

        assert world.files.files[SEED_PATH] == (
            line("x", "product-prd", tail=" — the owner's edit") + "\n")
        assert world.repository.commits == []
        assert len(world.messages()) == 1
        assert SEED_RELATIVE in world.messages()[0]
        assert world.messages()[0].startswith(HEADLINE)

    def test_a_tick_makes_one_commit_of_the_seed_alone_with_scrum_master_and_definition_chain(self):
        world = rig()

        world.recheck()

        (commit,) = world.repository.commits
        assert commit["relative"] == SEED_RELATIVE
        assert commit["repo"] == INSTANCE
        assert commit["core_dir"] == CORE_DIR
        assert commit["subject"] == (
            "definition-chain: re-check demo's setup seed checklist against the disk")
        assert "project demo" in commit["body"] and SEED_RELATIVE in commit["body"]
        assert commit["directional"].startswith("Finish-line: demo — progress: ")
        assert world.messages() == []

    def test_the_directional_names_the_open_station_when_exactly_one_station_stands(self):
        world = rig(extra={f"{SHUKUBA}/README.md": "r",
                           f"{SHUKUBA}/2026-11-20_the-station.md": "s"})

        world.recheck()

        assert world.repository.commits[0]["directional"].startswith(
            "Shukuba: 2026-11-20_the-station — progress: ")

    @pytest.mark.parametrize("stations", [
        {},
        {f"{SHUKUBA}/2026-11-20_one.md": "s", f"{SHUKUBA}/2026-11-21_two.md": "s"},
        {f"{SHUKUBA}/trail/2026-11-20_one.md": "s"},
    ], ids=["none", "several", "only-in-trail"])
    def test_the_directional_is_the_finish_line_when_no_station_or_several_stand(self, stations):
        world = rig(extra=stations)

        world.recheck()

        assert world.repository.commits[0]["directional"].startswith("Finish-line: demo")

    def test_something_else_staged_makes_no_commit_call_and_tells_the_owner_once(self):
        world = rig()
        world.repository.staged = ["docs/other.md"]

        world.recheck()

        assert world.repository.commits == []
        assert world.files.files[SEED_PATH] == SETTLED_SEED
        assert len(world.messages()) == 1
        assert "docs/other.md" in world.messages()[0]

    def test_head_holding_no_such_file_is_not_committed_and_tells_the_owner(self):
        world = rig(head=None)

        world.recheck()

        assert world.repository.commits == []
        assert len(world.messages()) == 1
        assert SEED_RELATIVE in world.messages()[0]

    def test_an_unreadable_seed_tells_the_owner_once_and_does_not_raise(self):
        world = rig()
        world.files.unreadable.add(SEED_PATH)

        world.recheck()

        assert world.files.writes == []
        assert len(world.messages()) == 1
        assert SEED_RELATIVE in world.messages()[0]

    def test_a_write_that_raises_oserror_tells_the_owner_once_and_does_not_raise(self):
        world = rig()
        world.files.write_error = PermissionError("read-only")

        world.recheck()

        assert world.repository.commits == []
        assert len(world.messages()) == 1
        assert "read-only" in world.messages()[0] and SEED_RELATIVE in world.messages()[0]

    @pytest.mark.parametrize("failing", ["committed_error", "staged_error"])
    def test_a_head_read_or_staged_read_that_raises_tells_the_owner_once_and_does_not_raise(
            self, failing):
        world = rig()
        setattr(world.repository, failing, setup_seed.SeedRepositoryError("git said no"))

        world.recheck()

        assert world.repository.commits == []
        assert len(world.messages()) == 1
        assert "git said no" in world.messages()[0]

    def test_a_commit_refusal_tells_the_owner_once_with_the_refusal_text(self):
        world = rig()
        world.repository.refusal = "the builder refused"

        world.recheck()

        assert world.files.files[SEED_PATH] == SETTLED_SEED
        assert len(world.messages()) == 1
        assert "the builder refused" in world.messages()[0]

    def test_one_recheck_sends_at_most_one_message(self):
        world = rig()
        world.repository.staged = ["docs/other.md"]
        world.files.write_error = PermissionError("read-only")

        world.recheck()

        assert len(world.messages()) == 1

    def test_the_only_path_written_is_the_seed(self):
        change_request = f"{INSTANCE}/system/projects/demo/journey/tobiishi/k/change_request.md"
        world = rig(extra={f"{SHUKUBA}/2026-11-20_the-station.md": "s", change_request: "c"})

        world.recheck()

        assert world.files.writes == [SEED_PATH]

    def test_a_seed_retired_between_two_rechecks_is_not_written_by_the_second(self):
        world = rig(head=SETTLED_SEED)
        world.recheck()
        retired = f"{SEEDBED}/trail/{SEED_NAME}.md"
        world.files.files[retired] = world.files.files.pop(SEED_PATH)
        writes_before = list(world.files.writes)

        world.recheck({"product-prd": False})

        assert world.files.writes == writes_before
        assert world.files.files[retired] == SETTLED_SEED

    def test_a_notifier_that_raises_does_not_escape_recheck(self):
        world = rig(head=None)
        world.notifier.send.side_effect = RuntimeError("telegram is down")

        world.recheck()

    def test_a_listing_that_raises_tells_the_owner_once_and_does_not_raise(self):
        world = rig()
        world.files.list_error = PermissionError("no listing")

        world.recheck()

        assert len(world.messages()) == 1
        assert "no listing" in world.messages()[0]

    def test_a_failure_nobody_named_tells_the_owner_once(self):
        world = rig()
        world.repository.committed_error = ValueError("odd")

        world.recheck()

        assert len(world.messages()) == 1
        assert "odd" in world.messages()[0]


# --- whether the seed is finished ----------------------------------------------------------


def checklist(*lines: str) -> str:
    return "\n".join(["# Seed", "", *lines, ""])


EVERY_LINE_TICKED = checklist(
    line("x", "product-prd"), line("x", "project-finish-line"), line("x", "product-srs"),
    line("x", "EXPERIENCE"), "", line("x", "product-uxd", indent="  "),
    line("x", "product-design", indent="  "), line("x", "product-content", indent="  "),
    line("x", "design run", indent="  "), "", line("x", "product-sdd"))


class TestEveryLineTicked:
    def test_every_line_ticked_is_true_when_every_checklist_line_reads_ticked(self):
        assert setup_seed.every_line_ticked(EVERY_LINE_TICKED) is True

    def test_every_line_ticked_counts_a_capital_x_as_ticked(self):
        assert setup_seed.every_line_ticked(checklist(line("X", "product-prd"))) is True

    def test_every_line_ticked_is_false_while_a_document_line_reads_unticked(self):
        text = checklist(line("x", "product-prd"), line(" ", "project-finish-line"))

        assert setup_seed.every_line_ticked(text) is False

    def test_every_line_ticked_is_false_while_a_line_the_chain_does_not_recognize_reads_unticked(
            self):
        text = checklist(line("x", "product-prd"), "- [ ] call the client")

        assert setup_seed.every_line_ticked(text) is False

    def test_every_line_ticked_is_false_while_the_experience_parent_reads_unticked(self):
        text = checklist(line("x", "product-prd"), line(" ", "EXPERIENCE"),
                         line("x", "product-uxd", indent="  "))

        assert setup_seed.every_line_ticked(text) is False

    def test_every_line_ticked_counts_an_indented_checklist_line(self):
        text = checklist(line("x", "product-prd"), line("x", "EXPERIENCE"),
                         line(" ", "product-uxd", indent="  "))

        assert setup_seed.every_line_ticked(text) is False

    def test_every_line_ticked_ignores_the_design_run_line_whichever_box_it_reads(self):
        for box in (" ", "x", "X"):
            text = checklist(line("x", "product-prd"), line(box, "design run", indent="  "))

            assert setup_seed.every_line_ticked(text) is True

    def test_every_line_ticked_is_false_when_only_the_design_run_line_is_ticked(self):
        assert setup_seed.every_line_ticked(checklist(line("x", "design run"))) is False

    def test_every_line_ticked_is_false_when_the_text_has_no_checklist_line(self):
        assert setup_seed.every_line_ticked("# Seed\n\nno boxes here\n") is False
        assert setup_seed.every_line_ticked("") is False

    def test_every_line_ticked_reads_a_crlf_seed_as_it_reads_an_lf_one(self):
        one_unticked = checklist(line("x", "product-prd"), line(" ", "product-srs"))
        for text in (EVERY_LINE_TICKED, one_unticked):
            assert (setup_seed.every_line_ticked(text.replace("\n", "\r\n"))
                    is setup_seed.every_line_ticked(text))


class TestFinished:
    def finished(self, world: Rig) -> str | None:
        return world.orchestrator.finished(instance_root=INSTANCE, project="demo")

    def assert_nothing_else_was_done(self, world: Rig) -> None:
        assert world.messages() == []
        assert world.files.writes == []
        assert world.repository.commits == []

    def test_finished_gives_the_relative_path_when_every_line_is_ticked_and_head_equals_the_disk(
            self):
        world = rig(seed=EVERY_LINE_TICKED, head=EVERY_LINE_TICKED)

        assert self.finished(world) == SEED_RELATIVE
        self.assert_nothing_else_was_done(world)

    def test_finished_names_a_folder_seeds_seed_md(self):
        folder_seed = f"{SEEDBED}/{SEED_NAME}/seed.md"
        relative = os.path.relpath(folder_seed, INSTANCE)
        world = rig(seed=None, head=None, extra={folder_seed: EVERY_LINE_TICKED})
        world.repository.head[relative] = EVERY_LINE_TICKED

        assert self.finished(world) == relative
        assert relative.endswith(f"{SEED_NAME}/seed.md")

    def test_finished_answers_none_when_the_disk_differs_from_head(self):
        world = rig(seed=EVERY_LINE_TICKED, head=EVERY_LINE_TICKED.replace("x", " ", 1))

        assert self.finished(world) is None
        self.assert_nothing_else_was_done(world)

    def test_finished_answers_none_while_a_line_reads_unticked_even_with_head_equal_to_the_disk(
            self):
        one_unticked = checklist(line("x", "product-prd"), line(" ", "project-finish-line"))
        world = rig(seed=one_unticked, head=one_unticked)

        assert self.finished(world) is None
        self.assert_nothing_else_was_done(world)

    def test_finished_answers_none_when_head_holds_no_such_path(self):
        world = rig(seed=EVERY_LINE_TICKED, head=None)

        assert self.finished(world) is None

    def test_finished_answers_none_when_head_differs_from_the_disk_only_by_a_trailing_newline(
            self):
        world = rig(seed=EVERY_LINE_TICKED, head=EVERY_LINE_TICKED.rstrip("\n"))

        assert self.finished(world) is None

    def test_finished_answers_none_with_no_seed_two_seeds_or_a_seed_of_another_name(self):
        no_seed = rig(seed=None, head=None)
        two_seeds = rig(seed=EVERY_LINE_TICKED, head=EVERY_LINE_TICKED,
                        extra={f"{SEEDBED}/2026-11-18_define-the-product.md": EVERY_LINE_TICKED})
        other_name = rig(seed=None, head=None, extra={f"{SEEDBED}/2026-11-17_other-seed.md":
                                                      EVERY_LINE_TICKED})
        other_name.repository.head[f"{SEEDBED_RELATIVE}/2026-11-17_other-seed.md"] = (
            EVERY_LINE_TICKED)

        assert [self.finished(world) for world in (no_seed, two_seeds, other_name)] == [
            None, None, None]

    def test_finished_answers_none_when_the_seed_cannot_be_read(self):
        world = rig(seed=EVERY_LINE_TICKED, head=EVERY_LINE_TICKED)
        world.files.unreadable.add(SEED_PATH)

        assert self.finished(world) is None
        self.assert_nothing_else_was_done(world)

    def test_finished_answers_none_and_raises_nothing_when_git_or_the_listing_fails(self):
        git_fails = rig(seed=EVERY_LINE_TICKED, head=EVERY_LINE_TICKED)
        git_fails.repository.committed_error = setup_seed.SeedRepositoryError("git could not run")
        listing_fails = rig(seed=EVERY_LINE_TICKED, head=EVERY_LINE_TICKED)
        listing_fails.files.list_error = PermissionError("no listing")

        for world in (git_fails, listing_fails):
            assert self.finished(world) is None
            self.assert_nothing_else_was_done(world)

    def test_finished_reads_the_seed_once_and_compares_that_same_text_with_head(self):
        world = rig(seed=EVERY_LINE_TICKED, head=EVERY_LINE_TICKED)
        reads: list[str] = []
        read = world.files.read

        def counting_read(path: str) -> str | None:
            reads.append(path)
            return read(path)

        world.files.read = counting_read

        assert self.finished(world) == SEED_RELATIVE
        assert reads == [SEED_PATH]
