"""seed_route over the disk — its command line on real files, and the two repository files whose
text it depends on."""

from __future__ import annotations

import pytest

import seed_route
from tests.unit.test_seed_route import CUT, DAY, FOLDED, PROPOSED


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


def test_the_spec_digest_label_is_what_the_reviews_script_writes():
    root = seed_route.__file__.rsplit("/core/tools/", 1)[0]
    script = open(f"{root}/skills/product-owner/.claude/skills/change-blind-review/scripts/"
                  "review.py").read()
    assert f'f"{seed_route.SPEC_DIGEST_LABEL} {{seed_route.document_digest(spec_text)}}"' in script
