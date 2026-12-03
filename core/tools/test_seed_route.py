"""seed_route — the route's marks, the digest they carry, and the move they leave owed."""

from __future__ import annotations

import datetime
import re

import pytest

import seed_route
from seed_route import RouteMove

DAY = datetime.date(2026, 11, 19)
PROPOSED = "# seed\n\n## Stations — dynamic checklist\n\n- [ ] first — a bar\n\n## Out\n\n- x\n"
CUT = seed_route.mark(PROPOSED, DAY)
ROUTE = seed_route.route_digest(PROPOSED)
DIGEST = f"**Route digest:** {ROUTE}\n"
# The review the fold answered, and the route folded against it.
FOLD_REVIEW = DIGEST + "**Findings:** 1\n"
FOLDED = seed_route.mark(PROPOSED, DAY, folded=seed_route.review_hash(FOLD_REVIEW))
RE_CUT = CUT.replace("- [ ] first — a bar", "- [ ] first — a re-cut bar")


def test_the_mark_sits_under_the_heading_and_carries_the_routes_digest():
    assert CUT == ("# seed\n\n## Stations — dynamic checklist\n\n"
                   f"**Route:** cut 2026-11-19 — {seed_route.route_digest(PROPOSED)}\n\n"
                   "- [ ] first — a bar\n\n## Out\n\n- x\n")
    assert seed_route.route_line(FOLDED) == (
        f"cut 2026-11-19 — review folded {seed_route.review_hash(FOLD_REVIEW)} — {ROUTE}")


def test_marking_again_replaces_the_mark_and_leaves_the_rest():
    again = seed_route.mark(CUT, datetime.date(2026, 11, 20),
                            folded=seed_route.review_hash(FOLD_REVIEW))
    assert again.count("**Route:**") == 1
    assert seed_route.is_folded(again, FOLD_REVIEW)
    assert again.replace(seed_route.route_line(again), "") == CUT.replace(
        seed_route.route_line(CUT), "")


def test_a_seed_with_no_route_section_cannot_be_marked():
    with pytest.raises(seed_route.NoRoute):
        seed_route.mark("# seed\n\n- [ ] loose\n", DAY)


@pytest.mark.parametrize("seed, review, move", [
    (PROPOSED, None, RouteMove.CUT),
    (PROPOSED, DIGEST + "**Findings:** 3\n", RouteMove.CUT),
    (CUT, None, RouteMove.REVIEW),
    (CUT, DIGEST + "**Findings:** 2\n", RouteMove.FOLD),
    (CUT, DIGEST + "**Findings:** none\n", None),
    (CUT, DIGEST + "**Findings:** 0\n", None),
    (CUT, DIGEST + "**Findings:** **none**\n", None),
    (CUT, DIGEST + "# a review with no count\n", RouteMove.FOLD),
    (CUT, DIGEST + "**Findings:** several\n", RouteMove.FOLD),
    (CUT, "**Findings:** none\n", RouteMove.REVIEW),
    (CUT, "**Route digest:** 0123456789abcdef\n**Findings:** none\n", RouteMove.REVIEW),
    (RE_CUT, DIGEST + "**Findings:** none\n", RouteMove.CUT),
    (seed_route.mark(RE_CUT, DAY), DIGEST + "**Findings:** none\n",
     RouteMove.REVIEW),
    (FOLDED, FOLD_REVIEW, None),
    (FOLDED, None, RouteMove.REVIEW),
    (FOLDED, "**Route digest:** 0123456789abcdef\n**Findings:** 1\n", RouteMove.REVIEW),
    (FOLDED, DIGEST + "**Findings:** 5\n", RouteMove.FOLD),
    (FOLDED, DIGEST + "**Findings:** none found.\n", None),
    (CUT, f"- {DIGEST}- **Findings:** None.\n", None),
    (FOLDED.replace("- [ ] first — a bar", "- [ ] first — edited after the fold"), None,
     RouteMove.CUT),
    (CUT.replace("- [ ] first", "- [x] first"), None, None),
    (PROPOSED.replace("- [ ] first", "- [x] zeroth — done\n- [ ] first"), None, None),
], ids=["proposed", "proposed-with-review", "cut", "cut-findings", "cut-none", "cut-zero",
        "cut-bold-none", "cut-no-count", "cut-unreadable-count", "review-with-no-digest",
        "review-of-another-route", "stations-edited-after-the-cut",
        "re-cut-after-its-review", "folded", "folded-with-no-review", "folded-review-replaced",
        "same-route-reviewed-again-with-findings", "folded-none-found", "review-lines-as-a-list", "stations-edited-after-the-fold",
        "cut-then-ticked", "walked-before-the-marks"])
def test_the_owed_move_follows_the_marks_in_order(seed, review, move):
    assert seed_route.owed(seed, review) is move


def test_divergence_lines_and_notes_beside_the_items_change_no_digest():
    """A cut writes its divergence lines in the seed's prose, and some seeds keep them inside the
    route section; the mark is the route's items, so a line beside them leaves the mark standing."""
    noted = CUT.replace("- [ ] first — a bar\n", "- [ ] first — a bar\n\nRe-cut 2026-11-19: merged.\n")
    assert seed_route.route_digest(noted) == ROUTE
    assert seed_route.is_cut(noted)


def test_a_change_on_an_items_continuation_line_changes_the_digest():
    """Real items wrap, and the reached-when often sits on the indented line after the first."""
    wrapped = PROPOSED.replace("- [ ] first — a bar\n",
                               "- [ ] first — a bar\n  reached when the suite is green\n")
    reworded = wrapped.replace("the suite is green", "nothing at all")
    assert seed_route.route_digest(wrapped) != seed_route.route_digest(PROPOSED)
    assert seed_route.route_digest(reworded) != seed_route.route_digest(wrapped)
    assert seed_route.owed(seed_route.mark(wrapped, DAY).replace("the suite is green",
                                                                 "nothing at all"),
                           None) is RouteMove.CUT


@pytest.mark.parametrize("between", ["  **Route:** cut 2026-11-01 — 0123456789abcdef\n",
                                     "**Route:** cut 2026-11-01 — 0123456789abcdef\n"],
                         ids=["indented-inside-the-item", "at-column-0"])
def test_a_mark_wherever_it_sat_is_moved_out_and_the_route_reads_cut(between):
    seed = PROPOSED.replace("- [ ] first — a bar\n",
                            f"- [ ] first — a bar\n{between}  reached when x\n")
    assert seed_route.is_cut(seed_route.mark(seed, DAY))


@pytest.mark.parametrize("after, counts", [
    ("\n  indented after a blank line\n", False),
    ("a column-0 note with no blank line\n", False),
    ("  an indented continuation\n", True),
], ids=["blank-line-ends-the-item", "column-0-ends-the-item", "indent-continues-it"])
def test_an_item_ends_at_a_blank_line_or_a_line_at_column_0(after, counts):
    seed = PROPOSED.replace("- [ ] first — a bar\n", f"- [ ] first — a bar\n{after}")
    assert (seed_route.route_digest(seed) != ROUTE) is counts


def test_a_tick_changes_neither_the_digest_nor_the_marks():
    """`shukuba-retire` ticks the item a closed station was opened from; the route the review
    read and the cut marked is the same route."""
    ticked = CUT.replace("- [ ] first", "- [x] first")
    assert seed_route.route_digest(ticked) == seed_route.route_digest(CUT)
    assert seed_route.is_cut(ticked)
    assert seed_route.describes(ticked, DIGEST)


@pytest.mark.parametrize("line", [
    "**Route:** cut 2026-11-19",
    "**Route:** proposed — 0123456789abcdef",
    "**Route:** cut 2026-11-19 — not-a-digest",
], ids=["no-digest", "not-a-cut", "malformed-digest"])
def test_a_route_line_not_in_the_marks_form_is_no_mark(line):
    seed = PROPOSED.replace("checklist\n\n", f"checklist\n\n{line}\n\n")
    assert seed_route.owed(seed, None) is RouteMove.CUT


def test_a_route_line_outside_the_route_section_is_no_mark():
    seed = CUT.replace("## Out\n\n- x\n", f"## Out\n\n**Route:** {seed_route.route_line(CUT)}\n")
    seed = seed.replace(f"**Route:** {seed_route.route_line(CUT)}\n\n- [ ] first", "- [ ] first", 1)
    assert seed_route.route_line(seed) is None


@pytest.mark.parametrize("wrap", ["    {}", "`{}`"], ids=["indented", "backticked"])
def test_a_mark_copied_as_code_still_reads(wrap):
    line = f"**Route:** {seed_route.route_line(CUT)}"
    seed = CUT.replace(line, wrap.format(line))
    assert seed_route.is_cut(seed)


def test_a_parked_station_is_the_seeds_when_its_item_paragraph_names_the_seed_whole():
    station = "# 宿場\n\n*Item 2 on `p · nemawashi · 2026-11-19_a`.*\n\nSee 2026-11-19_b.\n"
    assert seed_route.parked_of_seed(station, "2026-11-19_a")
    assert not seed_route.parked_of_seed(station, "2026-11-19_b")
    assert not seed_route.parked_of_seed(station, "2026-11-19")
    assert not seed_route.parked_of_seed("# no item line\n", "2026-11-19_a")


def test_the_command_line_marks_prints_the_digest_and_answers_current_and_owed(tmp_path, capsys):
    seed, review = tmp_path / "seed.md", tmp_path / "review.md"
    seed.write_text(PROPOSED)
    assert seed_route.main(["owed", str(seed)]) == 0
    assert capsys.readouterr().out.strip() == "cut"

    assert seed_route.main(["mark", str(seed)], today=DAY) == 0
    assert seed.read_text() == CUT
    assert capsys.readouterr().out.strip() == seed_route.route_line(CUT)

    assert seed_route.main(["digest", str(seed)]) == 0
    printed = capsys.readouterr().out.strip()
    review.write_text(f"**Route digest:** {printed}\n**Findings:** 1\n")
    assert seed_route.main(["current", str(seed), str(review)]) == 0
    assert seed_route.main(["owed", str(seed), str(review)]) == 0
    assert capsys.readouterr().out.strip() == "fold"

    assert seed_route.main(["mark", str(seed), "--folded", str(review)], today=DAY) == 0
    assert seed.read_text() == FOLDED
    capsys.readouterr()
    assert seed_route.main(["owed", str(seed), str(review)]) == 0
    assert capsys.readouterr().out.strip() == "none"


@pytest.mark.parametrize("argv, code", [
    ([], 64), (["mark"], 64), (["mark", "s", "--fold", "r"], 64), (["mark", "s", "--folded"], 64),
    (["current", "s"], 64),
    (["digest", "s", "r"], 64), (["other", "s"], 64),
])
def test_the_command_line_refuses_a_bad_call(argv, code):
    assert seed_route.main(argv) == code


@pytest.mark.parametrize("review", [None, "# a review with no digest\n**Findings:** 1\n"],
                         ids=["no-review-file", "no-digest-line"])
def test_a_fold_with_no_review_behind_it_is_refused_and_marks_nothing(tmp_path, review):
    seed = tmp_path / "seed.md"
    seed.write_text(PROPOSED)
    path = tmp_path / "review.md"
    if review is not None:
        path.write_text(review)
    assert seed_route.main(["mark", str(seed), "--folded", str(path)], today=DAY) == 1
    assert seed.read_text() == PROPOSED


def test_the_prompts_templates_write_the_labels_the_parser_reads():
    root = seed_route.__file__.rsplit("/core/tools/", 1)[0]
    review = open(f"{root}/skills/pm/.claude/skills/stations-blind-review/prompts/rich.md").read()
    for label in (seed_route.DIGEST_LABEL, seed_route.FINDINGS_LABEL):
        assert f"\n{label} " in review, label
    cut = open(f"{root}/skills/pm/.claude/skills/stations-from-seed/SKILL.md").read()
    assert '"<CORE>/tools/seed_route.py" mark <the seed file>' in cut
    assert "--folded <the review file>" in cut


def test_the_command_line_refuses_an_unreadable_or_routeless_seed(tmp_path):
    assert seed_route.main(["digest", str(tmp_path / "absent.md")]) == 1
    loose = tmp_path / "loose.md"
    loose.write_text("# seed\n\n- [ ] loose\n")
    assert seed_route.main(["mark", str(loose)], today=DAY) == 1
    assert loose.read_text() == "# seed\n\n- [ ] loose\n"


def test_the_moves_are_ordered_cut_review_fold():
    assert [move.order for move in (RouteMove.CUT, RouteMove.REVIEW, RouteMove.FOLD)] == [0, 1, 2]


def test_the_review_path_and_the_seed_name_follow_the_review_skill():
    assert seed_route.seed_name("/i/system/projects/p/journey/nemawashi/2026-11-19_a.md") == (
        "2026-11-19_a")
    assert seed_route.seed_name("/i/system/projects/p/journey/nemawashi/2026-11-19_a/") == (
        "2026-11-19_a")
    assert seed_route.review_path("/i/system/projects/p", "2026-11-19_a") == (
        "/i/system/projects/p/docs/stations-blind-review/2026-11-19_a_review.md")


SEED_TEXT = (
    "# seed\n\n## Stations — dynamic checklist\n\n"
    "**Route:** cut 2026-11-19 — 0123456789abcdef\n\n"
    "- [ ] first — a bar\n- [x] second — é bar\n\n## Out\n\n- x\n"
)


def test_a_documents_digest_is_sixteen_lowercase_hex_and_the_same_every_time():
    digest = seed_route.document_digest(SEED_TEXT)
    assert digest == seed_route.document_digest(SEED_TEXT)
    assert re.fullmatch(r"[0-9a-f]{16}", digest)


def test_the_empty_text_has_a_digest():
    assert re.fullmatch(r"[0-9a-f]{16}", seed_route.document_digest(""))


def test_a_ticked_item_changes_the_documents_digest_where_the_route_digest_ignores_it():
    open_item = "# s\n\n## Stations\n\n- [ ] a\n"
    ticked = open_item.replace("- [ ] a", "- [x] a")
    assert seed_route.document_digest(open_item) != seed_route.document_digest(ticked)
    assert seed_route.route_digest(open_item) == seed_route.route_digest(ticked)


def test_a_route_line_changes_the_documents_digest_where_the_route_digest_ignores_it():
    first = "# s\n\n## Stations\n\n**Route:** cut 2026-11-19 — 0123456789abcdef\n\n- [ ] a\n"
    second = first.replace("2026-11-19", "2026-11-20")
    assert seed_route.document_digest(first) != seed_route.document_digest(second)
    assert seed_route.route_digest(first) == seed_route.route_digest(second)


@pytest.mark.parametrize("label", ["**Findings:** ", "**Route digest:** "])
def test_a_findings_line_changes_the_documents_digest(label):
    first = f"# Review\n\n{label}1\n"
    second = f"# Review\n\n{label}2\n"
    assert seed_route.document_digest(first) != seed_route.document_digest(second)


def test_a_final_newline_changes_the_documents_digest():
    assert seed_route.document_digest("a\nb\n") != seed_route.document_digest("a\nb")


def test_a_blank_line_changes_the_documents_digest():
    assert seed_route.document_digest("a\n\nb\n") != seed_route.document_digest("a\nb\n")


def test_a_carriage_return_changes_the_documents_digest():
    assert seed_route.document_digest("a\r\nb\n") != seed_route.document_digest("a\nb\n")


def test_any_one_character_changed_added_or_removed_changes_the_documents_digest():
    text = "# T\n\n**Findings:** 1\n\nbody é\n"
    original = seed_route.document_digest(text)
    positions = [0, 5, text.index("1"), text.index("é"), len(text) - 1]
    edits = []
    for at in positions:
        edits.append(text[:at] + "Z" + text[at + 1:])  # substitution
        edits.append(text[:at] + "Z" + text[at:])  # insertion
        edits.append(text[:at] + text[at + 1:])  # deletion
    edits.append(text + "Z")
    assert all(seed_route.document_digest(edit) != original for edit in edits)


def test_review_hash_is_the_documents_digest():
    texts = [FOLD_REVIEW, DIGEST, DIGEST + "**Findings:** none\n", SEED_TEXT, ""]
    assert all(seed_route.review_hash(text) == seed_route.document_digest(text) for text in texts)


def test_the_route_digest_of_a_fixed_seed_is_what_it_was_at_the_base():
    assert seed_route.route_digest(PROPOSED) == "348156a157a3df69"


# The whole-document folded mark: `mark_folded`, `document_folded`, `check_review`.
SPEC = "# Change Spec\n\n**Date:** 2026-11-19\n\n## Rules\n\n- **CP-1:** a rule\n"
SPEC_WITH_RULE = "# Change Spec\n\n**Date:** 2026-11-19\n\n---\n\n## Rules\n\n- **CP-1:** a rule\n"


def _review_of(spec: str, findings: str = "1") -> str:
    return (f"# Spec review: x\n\n**Spec digest:** {seed_route.document_digest(spec)}\n"
            f"**Findings:** {findings}\n")


def _mark_lines(text: str) -> list[str]:
    """The lines that carry the folded label, read past indent, a dash and backticks."""
    return [line for line in text.splitlines()
            if line.strip().removeprefix("- ").strip().strip("`").strip().startswith(
                seed_route.FOLDED_LABEL)]


def _without_mark(text: str) -> str:
    """`text` with the mark line and the one blank line that follows it taken out."""
    return re.sub(rf"{re.escape(seed_route.FOLDED_LABEL)} [0-9a-f]{{16}}\n\n", "", text)


def test_mark_folded_writes_one_mark_line_above_the_first_section():
    review = _review_of(SPEC)
    folded = seed_route.mark_folded(SPEC, review, found=SPEC)
    mark = f"**Review folded:** {seed_route.review_hash(review)}"
    assert _mark_lines(folded) == [mark]
    assert folded == SPEC.replace("## Rules", f"{mark}\n\n## Rules")
    assert _without_mark(folded) == SPEC


def test_mark_folded_puts_the_mark_above_the_rule_that_closes_the_head():
    review = _review_of(SPEC_WITH_RULE)
    folded = seed_route.mark_folded(SPEC_WITH_RULE, review, found=SPEC_WITH_RULE)
    mark = f"**Review folded:** {seed_route.review_hash(review)}"
    assert folded == SPEC_WITH_RULE.replace("---\n", f"{mark}\n\n---\n")
    assert _without_mark(folded) == SPEC_WITH_RULE


def test_mark_folded_replaces_an_earlier_mark():
    first = _review_of(SPEC, "1")
    second = _review_of(SPEC, "2")
    marked = seed_route.mark_folded(SPEC, first, found=SPEC)
    again = seed_route.mark_folded(marked, second, found=SPEC)
    assert _mark_lines(again) == [f"**Review folded:** {seed_route.review_hash(second)}"]
    assert _without_mark(again) == SPEC
    old = f"**Review folded:** {seed_route.review_hash(first)}"
    for wrap in ("    {}", "- {}", "`{}`"):
        carried = SPEC.replace("## Rules", f"{wrap.format(old)}\n\n## Rules")
        replaced = seed_route.mark_folded(carried, second, found=SPEC)
        assert _mark_lines(replaced) == [f"**Review folded:** {seed_route.review_hash(second)}"]
        assert _without_mark(replaced) == SPEC


def test_mark_folded_keeps_a_line_that_names_the_label_mid_sentence():
    spec = SPEC + "\nThe line **Review folded:** is written by the fold.\n"
    folded = seed_route.mark_folded(spec, _review_of(spec), found=spec)
    assert "The line **Review folded:** is written by the fold.\n" in folded
    assert len(_mark_lines(folded)) == 1


def test_mark_folded_puts_the_mark_at_the_end_when_no_section_starts_a_line():
    spec = "# Change Spec\n\nno sections here\n"
    review = _review_of(spec)
    folded = seed_route.mark_folded(spec, review, found=spec)
    assert folded == spec + f"\n**Review folded:** {seed_route.review_hash(review)}\n"


def test_mark_folded_keeps_a_trailing_text_without_a_final_newline():
    spec = "# Change Spec\n\nthe last line"
    review = _review_of(spec)
    folded = seed_route.mark_folded(spec, review, found=spec)
    mark = f"**Review folded:** {seed_route.review_hash(review)}"
    assert folded.splitlines() == ["# Change Spec", "", "the last line", "", mark]


def test_mark_folded_keeps_every_other_line_ending():
    spec = SPEC.replace("\n", "\r\n")
    folded = seed_route.mark_folded(spec, _review_of(spec), found=spec)
    others = [line for line in folded.splitlines(keepends=True)
              if not line.startswith(seed_route.FOLDED_LABEL)]
    assert [line for line in others if line.strip()] == [
        line for line in spec.splitlines(keepends=True) if line.strip()]
    assert all(line.endswith("\r\n") for line in others)


def test_mark_folded_marks_the_edited_text_against_the_found_one():
    review = _review_of(SPEC)
    edited = SPEC.replace("a rule", "a fixed rule")
    folded = seed_route.mark_folded(edited, review, found=SPEC)
    assert "a fixed rule" in folded
    assert seed_route.document_folded(folded, review)


def test_mark_folded_refuses_a_review_of_another_text():
    review = _review_of("another text\n")
    with pytest.raises(seed_route.ReviewMismatch) as refused:
        seed_route.mark_folded(SPEC, review, found=SPEC)
    assert refused.value.review_digest == seed_route.document_digest("another text\n")
    assert refused.value.found_digest == seed_route.document_digest(SPEC)
    assert "does not describe the spec" in str(refused.value)
    assert refused.value.review_digest in str(refused.value)
    assert refused.value.found_digest in str(refused.value)


@pytest.mark.parametrize("review", [
    "# a review with no spec digest\n**Findings:** none\n",
    "**Spec digest:** 0123456789abcde\n",
    "**Spec digest:** 0123456789abcdeg\n",
    "**Spec digest:** 0123456789ABCDEF\n",
], ids=["no-line", "short", "not-hex", "upper-case"])
def test_mark_folded_refuses_a_review_with_no_spec_digest_line_or_a_malformed_one(review):
    with pytest.raises(seed_route.ReviewMismatch) as refused:
        seed_route.mark_folded(SPEC, review, found=SPEC)
    assert refused.value.review_digest is None
    assert "carries no **Spec digest:** line" in str(refused.value)
    assert seed_route.document_digest(SPEC) in str(refused.value)


def test_mark_folded_checks_the_found_text_not_the_edited_one():
    edited = SPEC.replace("a rule", "a fixed rule")
    with pytest.raises(seed_route.ReviewMismatch):
        seed_route.mark_folded(edited, _review_of(edited), found=SPEC)


def test_check_review_returns_for_a_review_that_describes_the_found_text():
    assert seed_route.check_review(_review_of(SPEC), SPEC) is None
    with pytest.raises(seed_route.ReviewMismatch):
        seed_route.check_review(_review_of(SPEC), SPEC + "changed\n")


def test_document_folded_reads_the_folded_spec_against_its_review():
    review = _review_of(SPEC)
    assert seed_route.document_folded(seed_route.mark_folded(SPEC, review, found=SPEC), review)


def test_document_folded_is_false_for_a_review_changed_by_one_character():
    review = _review_of(SPEC)
    folded = seed_route.mark_folded(SPEC, review, found=SPEC)
    for at in (0, 4, review.index("Findings"), len(review) - 2):
        assert not seed_route.document_folded(folded, review[:at] + "Z" + review[at + 1:])
        assert not seed_route.document_folded(folded, review[:at] + "Z" + review[at:])
        assert not seed_route.document_folded(folded, review[:at] + review[at + 1:])
    assert not seed_route.document_folded(folded, review + "Z")


@pytest.mark.parametrize("line", ["**Review folded:** 0123456789abcde",
                                  "**Review folded:** 0123456789abcdeg"], ids=["short", "not-hex"])
def test_document_folded_is_false_with_no_mark_no_review_or_a_bad_line(line):
    review = _review_of(SPEC)
    assert not seed_route.document_folded(SPEC, review)
    folded = seed_route.mark_folded(SPEC, review, found=SPEC)
    assert not seed_route.document_folded(folded, None)
    bad = SPEC.replace("## Rules", f"{line}\n\n## Rules")
    assert not seed_route.document_folded(bad, review)


def test_the_reading_ignores_a_mark_line_in_the_wrong_form_before_a_good_one():
    review = _review_of(SPEC)
    good = f"**Review folded:** {seed_route.review_hash(review)}"
    text = SPEC.replace("## Rules", f"**Review folded:** nonsense\n\n{good}\n\n## Rules")
    assert seed_route.document_folded(text, review)


def test_document_folded_still_reads_true_after_a_later_edit_to_another_line():
    review = _review_of(SPEC)
    folded = seed_route.mark_folded(SPEC, review, found=SPEC)
    assert seed_route.document_folded(folded.replace("a rule", "another rule"), review)


def test_a_folded_spec_no_longer_carries_the_reviews_spec_digest_yet_still_names_the_review():
    review = _review_of(SPEC)
    spec_digest = seed_route.document_digest(SPEC)
    assert f"**Spec digest:** {spec_digest}" in review
    edited = SPEC.replace("a rule", "a fixed rule")
    folded = seed_route.mark_folded(edited, review, found=SPEC)
    assert seed_route.document_digest(folded) != spec_digest
    assert _mark_lines(folded) == [f"**Review folded:** {seed_route.review_hash(review)}"]
    assert seed_route.document_folded(folded, review)


def test_the_spec_digest_label_is_what_the_reviews_script_writes():
    root = seed_route.__file__.rsplit("/core/tools/", 1)[0]
    script = open(f"{root}/skills/product-owner/.claude/skills/change-blind-review/scripts/"
                  "review.py").read()
    assert f'f"{seed_route.SPEC_DIGEST_LABEL} {{seed_route.document_digest(spec_text)}}"' in script


def test_the_module_docstring_has_the_whole_document_mark_passage():
    doc = seed_route.__doc__
    assert doc.index("THE WHOLE-DOCUMENT DIGEST") < doc.index("THE WHOLE-DOCUMENT MARK")
    passage = doc[doc.index("THE WHOLE-DOCUMENT MARK"):doc.index("THE COMMAND LINE")]
    for anchor in ("mark_folded", "document_folded", "check_review", "review_hash",
                   "**Spec digest:**"):
        assert anchor in passage, anchor
    assert "whole document's text, and the mark" in " ".join(doc.split("\n\n")[0].split())


def test_mark_folded_moves_an_earlier_mark_below_the_first_section_into_the_head():
    first = _review_of(SPEC, "1")
    second = _review_of(SPEC, "2")
    old = f"**Review folded:** {seed_route.review_hash(first)}"
    carried = SPEC + f"\n{old}\n"
    folded = seed_route.mark_folded(carried, second, found=SPEC)
    mark = f"**Review folded:** {seed_route.review_hash(second)}"
    assert _mark_lines(folded) == [mark]
    lines = folded.splitlines()
    assert lines.index(mark) < lines.index("## Rules")
    assert seed_route.document_folded(folded, second)
    assert not seed_route.document_folded(folded, first)


# The spec's owed move: `spec_owed` and `SpecMove`.
def _folded_spec(review: str, spec: str = SPEC) -> str:
    """`spec` edited by a fold and marked folded against `review`, as the fold run leaves it."""
    return seed_route.mark_folded(spec + "\n- a fix the fold made\n", review, found=spec)


def test_a_spec_with_no_review_owes_the_review():
    assert seed_route.spec_owed(SPEC, None) is seed_route.SpecMove.REVIEW


def test_a_spec_folded_for_the_review_on_disk_owes_nothing():
    review = _review_of(SPEC, "2")
    carried = SPEC + f"\n{seed_route.FOLDED_LABEL} {seed_route.review_hash(review)}\n"
    assert seed_route.spec_owed(carried, review) is None


def test_a_spec_folded_through_mark_folded_owes_nothing_though_its_digest_moved():
    review = _review_of(SPEC, "2")
    folded = _folded_spec(review)
    assert seed_route.document_digest(folded) != seed_route._spec_digest(review)
    assert seed_route.spec_owed(folded, review) is None


def test_a_review_of_another_text_owes_the_review_whatever_it_found():
    review = _review_of("another text\n", "2")
    assert seed_route.spec_owed(SPEC, review) is seed_route.SpecMove.REVIEW


def test_a_review_with_no_spec_digest_line_owes_the_review():
    review = "# Spec review: x\n**Findings:** 2\n"
    assert seed_route.spec_owed(SPEC, review) is seed_route.SpecMove.REVIEW


@pytest.mark.parametrize("digest", ["0123456789abcde", "0123456789abcdeg", "0123456789ABCDEF"],
                         ids=["short", "not-hex", "upper-case"])
def test_a_review_with_a_malformed_spec_digest_owes_the_review(digest):
    review = f"# Spec review: x\n**Spec digest:** {digest}\n**Findings:** none\n"
    assert seed_route.spec_owed(SPEC, review) is seed_route.SpecMove.REVIEW


@pytest.mark.parametrize("findings", ["none", "0"])
def test_a_review_describing_the_spec_that_found_none_owes_nothing(findings):
    assert seed_route.spec_owed(SPEC, _review_of(SPEC, findings)) is None


def test_a_review_describing_the_spec_with_findings_owes_the_fold():
    assert seed_route.spec_owed(SPEC, _review_of(SPEC, "2")) is seed_route.SpecMove.FOLD


@pytest.mark.parametrize("review", [
    f"# Spec review: x\n\n**Spec digest:** {seed_route.document_digest(SPEC)}\n",
    _review_of(SPEC, "many"),
], ids=["no-findings-line", "unreadable"])
def test_a_review_with_no_findings_line_or_an_unreadable_one_owes_the_fold(review):
    assert seed_route.spec_owed(SPEC, review) is seed_route.SpecMove.FOLD


def test_a_fold_mark_naming_another_review_does_not_pass_the_spec():
    other = seed_route.review_hash(_review_of(SPEC, "3"))
    marked = SPEC + f"\n{seed_route.FOLDED_LABEL} {other}\n"
    review = _review_of(marked, "1")
    assert not seed_route.document_folded(marked, review)
    assert seed_route.spec_owed(marked, review) is seed_route.SpecMove.FOLD


def test_the_review_move_is_ordered_before_the_fold_move():
    assert seed_route.SpecMove.REVIEW.order < seed_route.SpecMove.FOLD.order
    assert list(seed_route.SpecMove) == [seed_route.SpecMove.REVIEW, seed_route.SpecMove.FOLD]


def test_spec_owed_leaves_the_seeds_reading_untouched():
    for name in ("owed", "is_cut", "is_folded", "folded_review", "mark", "route_digest",
                 "describes", "findings", "document_digest", "review_hash", "check_review",
                 "mark_folded", "document_folded", "RouteMove", "main"):
        assert hasattr(seed_route, name), name
    assert [move.value for move in RouteMove] == ["cut", "review", "fold"]


def test_the_module_docstring_has_the_spec_owed_move_passage_after_the_whole_document_mark():
    doc = seed_route.__doc__
    assert doc.index("THE WHOLE-DOCUMENT MARK") < doc.index("THE SPEC'S OWED MOVE")
    passage = doc[doc.index("THE SPEC'S OWED MOVE"):doc.index("THE COMMAND LINE")]
    for anchor in ("spec_owed", "SpecMove", "REVIEW", "FOLD", "document_folded", "findings",
                   "chain_development.py"):
        assert anchor in passage, anchor
