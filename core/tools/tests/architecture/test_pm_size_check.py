"""The PM sizes a change by the delivery-size measure at two steps, and no other reader does.

`core/prompts/pm_right_size.md` has three readers. Two are the PM's, `stations-from-seed` and
`tobiishi-open`, and they apply its § *The PM's size check*. The third, `development-specs`, halts a
change on a multiple-changes finding, so a size answer must never reach it as one. These tests hold
the words that keep the three apart, and run the note's shape, as the prompt gives it, through the
programs that read a seed. Everything is read from committed files.
"""

from __future__ import annotations

import re
import shlex
from pathlib import Path

import seed_route
from kensai.domain.seed_items import parse_items
from kensai.entrypoints import sealed_sizes

REPO = Path(__file__).resolve().parents[4]
PM_SKILLS = REPO / "skills" / "pm" / ".claude" / "skills"
SIZING = REPO / "core" / "prompts" / "pm_right_size.md"
MEASURE = REPO / "core" / "doctrine" / "flow" / "delivery_size.md"
TEMPLATE = REPO / "core" / "templates" / "change_request_template.md"
CUT_SKILL = PM_SKILLS / "stations-from-seed" / "SKILL.md"
CUT_PROMPT = PM_SKILLS / "stations-from-seed" / "prompts" / "rich.md"
OPEN_SKILL = PM_SKILLS / "tobiishi-open" / "SKILL.md"
SPECS = (REPO / "skills" / "product-owner" / ".claude" / "skills" / "development-specs"
         / "SKILL.md")

TEST_HEADING = "Right-size to one honest merge"
CHECK_HEADING = "The PM's size check"
NAMED_HEADING = "Every station's changes are named and sized"
ANSWERS = ("fits", "does not fit", "not shown")


def _text(path: Path) -> str:
    return path.read_text(encoding="utf-8")


def _flat(text: str) -> str:
    return " ".join(text.split())


def _section(path: Path, heading: str) -> str:
    _, body = _text(path).split(f"\n## {heading}\n")
    return body.split("\n## ")[0]


def _step(number: int) -> str:
    text = _text(OPEN_SKILL)
    return text[text.index(f"### Step {number} "):text.index(f"### Step {number + 1} ")]


def test_both_pm_steps_are_sent_to_the_check_and_to_a_heading_that_exists():
    assert _section(SIZING, CHECK_HEADING)
    for step in (_section(CUT_PROMPT, NAMED_HEADING), _step(3)):
        assert f"§ *{CHECK_HEADING}*" in _flat(step)


def test_each_step_names_its_moment_as_the_measures_table_does():
    table = _text(MEASURE)
    for moment, step in (("The station cut", _section(CUT_PROMPT, NAMED_HEADING)),
                         ("Before the change request is written", _step(3))):
        assert f"\n| {moment} |" in table
        assert f"*{moment}*" in _flat(step)


def test_the_check_points_at_the_measure_and_covers_its_three_answers():
    check = _section(SIZING, CHECK_HEADING)

    assert "`<CORE>/doctrine/flow/delivery_size.md`" in check
    for answer in ANSWERS:
        assert f"- **{answer.capitalize()}** —" in check
        assert f"- **{answer.capitalize()}:**" in _text(MEASURE)


def test_what_an_answer_is_written_with_is_said_in_the_check_and_copied_in_neither_skill():
    reminder = re.compile(r"not shown\W+(?:is )?never (?:written )?as|as \W?fits\W?\.", re.I)
    assert len(reminder.findall(_flat(_section(SIZING, CHECK_HEADING)))) == 1
    for skill in (OPEN_SKILL, CUT_SKILL, CUT_PROMPT):
        assert not reminder.search(_flat(_text(skill))), skill
        assert "cannot land apart" not in _flat(_text(skill)), skill


def test_an_answer_not_shown_is_settled_by_comparing_with_sealed_changes():
    check = _flat(_section(SIZING, CHECK_HEADING))

    for words in ("Compare like with like.",
                  "**Clearly bigger than every like change that sealed** — the change is cut.",
                  "Where the product has no sealed change like this one, set it beside the changes "
                  "sealed in the instance that walks it, which `--whole-instance` lists.",
                  "**No like change has sealed in the instance either, or the command gave no "
                  "list** — the change stays whole.",
                  "**Not clearly bigger than a like change that sealed** — the change stays whole.",
                  "A cut makes the fewest complete increments that are each not clearly bigger than "
                  "a like change that sealed, and stops there.",
                  "A change that removed about as many lines as it added, or a large part of as "
                  "many, mostly moved or reworked code, however many of its files are new."):
        assert words in check, words


def test_the_check_gives_one_command_that_exists_and_takes_the_call_it_shows():
    (command,) = re.findall(r"```bash\n(.*?)\n```", _section(SIZING, CHECK_HEADING), re.S)
    runner, program, *arguments = shlex.split(command)

    for path in (runner, program):
        assert (REPO / path.replace("<CORE>", "core")).is_file()
    assert Path(program).name == Path(sealed_sizes.__file__).name
    assert sealed_sizes.parse_call(arguments).project == "<project>"
    assert sealed_sizes.parse_call([*arguments, "--whole-instance"]).whole_instance
    for skill in (OPEN_SKILL, CUT_SKILL, CUT_PROMPT):
        assert Path(program).name not in _text(skill)


def test_the_spec_step_reads_the_shared_test_alone_and_that_test_keeps_the_answer_out():
    specs = _text(SPECS)
    assert f"§ *{TEST_HEADING}*" in specs
    assert CHECK_HEADING not in specs
    assert "delivery_size" not in specs

    shared = _flat(_section(SIZING, TEST_HEADING))
    assert "A run that reads a request already written applies neither" in shared
    assert "never supports a multiple-change finding" in shared


def test_the_request_carries_one_size_line_that_the_open_step_fills():
    (line,) = [line for line in _text(TEMPLATE).splitlines() if line.startswith("**Size:**")]
    assert line.startswith(f"**Size:** <{' | '.join(ANSWERS)}> — ")

    step = _step(5)
    assert "**Size — yours to write, every time.**" in step
    for answer in ANSWERS:
        assert f"`{answer}`" in step


def test_the_note_of_a_stations_changes_is_read_as_a_note_and_leaves_the_route_as_it_was():
    (shape,) = re.findall(r"```\n(.*?)\n +```", _section(CUT_PROMPT, NAMED_HEADING), re.S)
    shape = re.sub(r"^   ", "", shape, flags=re.M)
    item = shape.replace("<station slug>", "export-opens")
    bare = item.splitlines()[0]
    seed = "# seed\n\n## Stations — dynamic checklist\n\n{}\n- [ ] export-closes — it closes\n"

    noted, following = parse_items(seed.format(item))

    assert (noted.slug, noted.malformations) == ("export-opens", ())
    assert noted.clause == "<what it reaches, in a clause>"
    assert "Changes:" in noted.note and "Size: <fits | does not fit | not shown>" in noted.note
    assert following.slug == "export-closes"
    assert seed_route.route_digest(seed.format(item)) == seed_route.route_digest(seed.format(bare))
