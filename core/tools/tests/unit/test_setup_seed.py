"""The setup seed's re-check, tested from the pure text functions outward.

WHY THIS FILE LOOKS LIKE THIS
    `recheck_text` and `only_boxes_differ` are pure, so their tests hand in text and read text
    back, with no fake. The orchestrator that follows them is tested through the fakes it is
    handed. What touches the disk or git, the two ports' contract suites among it, is in
    `tests/integration/test_setup_seed_on_disk.py`.
"""

from __future__ import annotations

import os
from dataclasses import dataclass

import pytest

import setup_seed
from kensai.domain.seed_items import Tick
from setup_seed_test_support import FakeSeedFiles, FakeSeedRepository
from testing.seed_item_lines import SHARED_ITEMS

ALL_SKILLS = ("product-prd", "project-finish-line", "product-srs", "product-uxd",
              "product-design", "product-content", "product-sdd", "product-fdr",
              "product-architecture")


def settled_only(*skills: str) -> dict[str, bool]:
    return {skill: skill in skills for skill in ALL_SKILLS}


def line(box: str, name: str, *, indent: str = "", tail: str = " — text") -> str:
    return f"{indent}- [{box}] 1. **{name}**{tail}"


def route(text: str) -> str:
    """`text` as the body of a seed's route section, the one place an item stands."""
    return "## Stations\n\n" + text


def first_item(text: str) -> str:
    """The first line under the heading of a seed built by `route`."""
    return text.split("\n")[2]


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
        text = route(line(" ", "product-prd") + "\n")

        assert recheck(text, "product-prd") == route(line("x", "product-prd") + "\n")

    def test_an_unsettled_document_line_unticks(self):
        text = route(line("x", "product-prd") + "\n")

        assert recheck(text) == route(line(" ", "product-prd") + "\n")

    def test_one_pass_both_ticks_and_unticks(self):
        text = route(line("x", "product-prd") + "\n" + line(" ", "product-srs") + "\n")

        result = recheck(text, "product-srs")

        assert result == route(line(" ", "product-prd") + "\n" + line("x", "product-srs") + "\n")

    def test_a_skill_that_produces_two_documents_ticks_only_when_the_caller_says_settled(self):
        text = route(line(" ", "product-architecture") + "\n")

        assert recheck(text) == text
        assert recheck(text, "product-architecture") == route(line("x", "product-architecture") + "\n")

    def test_every_design_run_line_is_written_ticked(self):
        text = route(line(" ", "design run", indent="  ") + "\n" + line("x", "design run") + "\n")

        result = recheck(text)

        assert result == route(line("x", "design run", indent="  ") + "\n"
                               + line("x", "design run") + "\n")

    def test_no_unticked_box_remains_once_every_document_line_is_settled(self):
        result = recheck(FULL_SEED, *ALL_SKILLS)

        unticked = [row for row in result.split("\n") if row.lstrip(" \t").startswith("- [ ]")]
        assert unticked == []

    def test_an_edited_line_that_keeps_its_box_and_bold_name_is_still_set(self):
        text = route("- [ ] 3. **product-srs** — rewritten by the owner entirely\n")

        assert recheck(text, "product-srs") == route(
            "- [x] 3. **product-srs** — rewritten by the owner entirely\n")

    def test_a_bold_word_later_on_a_line_is_not_read_as_its_skill(self):
        text = route("- [ ] 4. **EXPERIENCE** — runs **product-prd** beside it\n")

        assert recheck(text, "product-prd") == text

    def test_a_line_with_fewer_than_two_bold_markers_has_no_bold_name(self):
        text = route("- [ ] 1. **product-prd — never closed\n")

        assert recheck(text, "product-prd") == text

    def test_a_tab_indented_checklist_line_is_recognized(self):
        text = route("\t- [ ] 1. **product-prd** — text\n")

        assert recheck(text, "product-prd") == route("\t- [x] 1. **product-prd** — text\n")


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
                text = route("\n".join([line(box, "EXPERIENCE"), *children, ""]))

                result = recheck(text, "product-uxd", "product-design", "product-content")

                assert first_item(result) == line(box, "EXPERIENCE")

    def test_experience_children_end_at_the_first_non_blank_line_indented_no_further(self):
        text = route("\n".join([
            line(" ", "EXPERIENCE"),
            line(" ", "product-uxd", indent="  "),
            line(" ", "product-sdd"),
            "",
        ]))

        result = recheck(text, "product-uxd")

        assert first_item(result) == line("x", "EXPERIENCE")

    def test_a_following_top_level_item_is_not_read_as_a_child(self):
        text = route("\n".join([
            line(" ", "EXPERIENCE"),
            line(" ", "product-uxd", indent="  "),
            line("x", "product-sdd"),
            "",
        ]))

        result = recheck(text, "product-sdd")

        assert first_item(result) == line(" ", "EXPERIENCE")

    def test_a_withdrawn_child_does_not_count_toward_its_experience_parent(self):
        text = route("\n".join([
            line(" ", "EXPERIENCE"),
            line(" ", "product-uxd", indent="  "),
            line("~", "product-design", indent="  "),
            "",
        ]))

        result = recheck(text, "product-uxd")

        assert first_item(result) == line("x", "EXPERIENCE")
        assert line("~", "product-design", indent="  ") in result

    def test_blank_lines_inside_the_experience_block_do_not_end_it(self):
        text = route("\n".join([
            line(" ", "EXPERIENCE"),
            "",
            line(" ", "product-uxd", indent="  "),
            "",
            line(" ", "product-design", indent="  "),
            "",
        ]))

        result = recheck(text, "product-uxd", "product-design")

        assert first_item(result) == line("x", "EXPERIENCE")


class TestWhatIsLeftAlone:
    def test_a_line_the_owner_rewrote_out_of_recognition_is_left_byte_for_byte(self):
        text = route("- [ ] PRD — done by hand\n")

        assert recheck(text, "product-prd") == text

    def test_prose_and_continuation_lines_are_untouched(self):
        text = route("\n".join([
            "Some prose with [ ] in it",
            line(" ", "product-prd"),
            "  [ ] a continuation line with no dash",
            "  - not a checklist line [x]",
            "",
        ]))

        result = recheck(text, "product-prd").split("\n")
        expected = text.split("\n")
        expected[3] = line("x", "product-prd")
        assert result == expected

    @pytest.mark.parametrize("settled", [("product-prd",), ()], ids=["settled", "unsettled"])
    def test_a_routes_capital_x_document_box_comes_back_byte_for_byte(self, settled):
        text = "## Stations\n\n- [X] 1. **product-prd** — text\n"

        assert recheck(text, *settled) == text

    @pytest.mark.parametrize("settled", [("product-prd",), ()], ids=["settled", "unsettled"])
    def test_a_withdrawn_document_box_comes_back_byte_for_byte(self, settled):
        text = "## Stations\n\n- [~] 1. **product-prd** — text\n"

        assert recheck(text, *settled) == text

    def test_a_document_line_above_the_route_section_is_left_alone(self):
        text = line(" ", "product-prd") + "\n\n" + route(line(" ", "product-srs") + "\n")
        ticked_above = line("x", "product-prd") + "\n\n" + route(line(" ", "product-srs") + "\n")

        assert recheck(text, "product-prd") == text
        assert setup_seed.only_boxes_differ(text, ticked_above, ALL_SKILLS) is False

    def test_a_seed_with_no_route_section_holds_no_box(self):
        text = "# s\n\n- [x] a — c\n- [ ] b — c\n"

        assert recheck(text) == text
        assert setup_seed.every_line_ticked(text) is False

    def test_a_box_after_the_route_section_is_neither_rewritten_nor_counted(self):
        """CP-2634: an open document line under a later heading is no route item, so the
        re-check leaves it as written and a route whose own items are all ticked reads finished."""
        text = (route(line("x", "product-prd") + "\n") + "\n## Out\n\n"
                + line(" ", "product-srs") + "\n")

        assert recheck(text, "product-prd", "product-srs") == text
        assert setup_seed.every_line_ticked(text) is True

    def test_a_crlf_seed_comes_back_with_every_other_byte_unchanged(self):
        text = FULL_SEED.replace("\n", "\r\n")

        result = recheck(text, "product-prd")

        assert result == text.replace(line(" ", "product-prd") + "\r\n",
                                      line("x", "product-prd") + "\r\n").replace(
            line(" ", "design run", indent="  ") + "\r\n",
            line("x", "design run", indent="  ") + "\r\n")

    def test_a_seed_with_no_final_newline_comes_back_without_one(self):
        text = route(line(" ", "product-prd"))

        assert recheck(text, "product-prd") == route(line("x", "product-prd"))

    def test_a_text_whose_boxes_already_match_is_returned_equal(self):
        text = route(line("x", "product-prd") + "\n" + line("x", "design run") + "\n")

        assert recheck(text, "product-prd") == text


class TestOnlyBoxesDiffer:
    SKILLS = ALL_SKILLS

    def test_only_boxes_differ_is_true_for_box_only_differences(self):
        before = route(line(" ", "product-prd") + "\n" + line("X", "product-srs") + "\n")
        after = route(line("x", "product-prd") + "\n" + line("x", "product-srs") + "\n")

        assert setup_seed.only_boxes_differ(before, after, self.SKILLS) is True

    def test_only_boxes_differ_is_true_for_the_experience_and_design_run_lines(self):
        before = route(line(" ", "EXPERIENCE") + "\n" + line(" ", "design run", indent="  ") + "\n")
        after = route(line("x", "EXPERIENCE") + "\n" + line("x", "design run", indent="  ") + "\n")

        assert setup_seed.only_boxes_differ(before, after, self.SKILLS) is True

    def test_only_boxes_differ_is_false_for_a_text_edit_an_added_line_or_a_removed_line(self):
        before = route(line(" ", "product-prd") + "\n")

        assert setup_seed.only_boxes_differ(
            before, route(line("x", "product-prd", tail=" — edited") + "\n"), self.SKILLS) is False
        assert setup_seed.only_boxes_differ(
            before, before + "added\n", self.SKILLS) is False
        assert setup_seed.only_boxes_differ(
            before + "removed\n", before, self.SKILLS) is False

    def test_only_boxes_differ_is_false_for_a_box_change_on_an_unrecognized_line(self):
        assert setup_seed.only_boxes_differ(
            route("- [ ] PRD — by hand\n"), route("- [x] PRD — by hand\n"), self.SKILLS) is False
        assert setup_seed.only_boxes_differ(
            route(line(" ", "some-other-skill") + "\n"),
            route(line("x", "some-other-skill") + "\n"), self.SKILLS) is False

    def test_only_boxes_differ_is_true_for_identical_texts(self):
        text = route(line(" ", "product-prd") + "\n")

        assert setup_seed.only_boxes_differ(text, text, self.SKILLS) is True

    def test_only_boxes_differ_is_true_for_a_known_items_box_going_from_open_to_withdrawn(self):
        before = route(line(" ", "product-srs") + "\n")
        after = route(line("~", "product-srs") + "\n")

        assert setup_seed.only_boxes_differ(before, after, self.SKILLS) is True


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


# --- the repository's paths ------------------------------------------------------------------

SEEDBED_RELATIVE = "system/projects/demo/journey/nemawashi"
SEED_RELATIVE = f"{SEEDBED_RELATIVE}/{SEED_NAME}.md"


# --- the orchestrator ------------------------------------------------------------------------

CORE_DIR = "/core"
HEADLINE = "chain product-docs · demo"
SEED_PATH = f"{INSTANCE}/{SEED_RELATIVE}"
SHUKUBA = f"{INSTANCE}/system/projects/demo/journey/shukuba"
UNSETTLED_SEED = route(line(" ", "product-prd") + "\n")
SETTLED_SEED = route(line("x", "product-prd") + "\n")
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
        world = rig(seed=route(line(" ", "product-prd", tail=" — the owner's edit") + "\n"),
                    head=route(line(" ", "product-prd") + "\n"))

        world.recheck()

        assert world.files.files[SEED_PATH] == route(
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
    return "\n".join(["# Seed", "", "## Stations", "", *lines, ""])


EVERY_LINE_TICKED = checklist(
    line("x", "product-prd"), line("x", "project-finish-line"), line("x", "product-srs"),
    line("x", "EXPERIENCE"), "", line("x", "product-uxd", indent="  "),
    line("x", "product-design", indent="  "), line("x", "product-content", indent="  "),
    line("x", "design run", indent="  "), "", line("x", "product-sdd"))


class TestEveryLineTicked:
    def test_every_line_ticked_is_true_when_every_checklist_line_reads_ticked(self):
        assert setup_seed.every_line_ticked(EVERY_LINE_TICKED) is True

    def test_a_capital_x_document_item_leaves_the_seed_unfinished(self):
        text = checklist(line("x", "product-prd"), line("x", "product-srs"), "- [X] extra — c")

        assert setup_seed.every_line_ticked(text) is False

    def test_a_withdrawn_item_and_the_design_run_do_not_count(self):
        text = checklist(line("x", "product-prd"), line("x", "product-srs"), "- [~] dropped — c",
                         line(" ", "design run", indent="  "))

        assert setup_seed.every_line_ticked(text) is True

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


@pytest.mark.parametrize("entry", SHARED_ITEMS, ids=[entry.name for entry in SHARED_ITEMS])
def test_the_recheck_reads_each_shared_item_by_its_tick(entry):
    first, newline, others = entry.text.partition("\n")
    bold = first.split("**")
    name = bold[1] if len(bold) > 2 else None
    text = route(entry.text + "\n")
    expected = text
    if name is not None and entry.tick in (Tick.OPEN, Tick.TICKED):
        ticked = first.replace(f"[{entry.tick.value}]", "[x]", 1)
        expected = route(ticked + newline + others + "\n")

    result = setup_seed.recheck_text(text, {} if name is None else {name: True})

    assert result == expected
    assert setup_seed.every_line_ticked(text) is (entry.tick is Tick.TICKED)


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
