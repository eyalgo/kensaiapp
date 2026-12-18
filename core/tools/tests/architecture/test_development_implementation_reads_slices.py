"""Layer 6 — a developer run takes the plan, design and spec only through the slice command.

A run that reads `tl_instruction.md`, `change_design.md` or `change_spec.md` itself is given more
than its task, and on a large change lands about one task before its context cap. The developer
skill's text is what keeps a run from that read, so these cases hold the text. Every case reads the
committed files.
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest

SKILL_DIR = (
    Path(__file__).resolve().parents[4]
    / "skills" / "developer" / ".claude" / "skills" / "development-implementation"
)
REVIEW = SKILL_DIR / "prompts" / "review.md"
CLOSE = SKILL_DIR / "prompts" / "close.md"
SKILL = SKILL_DIR / "SKILL.md"
CLOSING_COMMIT = SKILL_DIR / "prompts" / "closing_commit.md"

DOCUMENT_NAMES = re.compile(r"tl_instruction|change_design|change_spec")


def flat(text: str) -> str:
    return " ".join(text.split())


def read(path: Path) -> str:
    return path.read_text(encoding="utf-8")


def document_lines(path: Path) -> list[str]:
    """The lines the change's own grep finds: those naming one of the three documents."""
    return [line for line in read(path).splitlines() if DOCUMENT_NAMES.search(line)]


def sub_step(number: int) -> str:
    """The text of one numbered sub-step of the review's Step 1, whitespace collapsed."""
    step = read(REVIEW).split("\n### Step 1 — ", 1)[1].split("\n### Step 1b", 1)[0]
    after = step.split(f"\n{number}. ", 1)[1]
    return flat(re.split(rf"\n{number + 1}\. ", after)[0])


def test_review_md_tells_no_run_to_read_the_three_in_full() -> None:
    assert "Read the instruction, design and specification together" not in read(REVIEW)
    assert [
        line for line in document_lines(REVIEW)
        if "in full" in line or "Read `tl_instruction.md`" in line
    ] == []


def test_a_reusing_run_is_told_to_open_no_packet_file() -> None:
    step = sub_step(3)

    assert "It opens no packet file" in step
    assert "and open no packet file" in sub_step(2)
    assert "open the `README.md` of every packet the block names" not in step
    assert "this sub-step is done" not in step


def test_the_reviewing_run_takes_its_languages_from_the_program() -> None:
    step = sub_step(3)

    for stated in (
        "**On a card with a `Languages:` line** it takes the languages from what "
        "`phase_prompt.py review` printed above this prompt",
        "opens each `README.md` named there",
        "reads whole every concern it routes, before it saves its result",
        "records `declared in project.md`, chain step 1",
        "the run looks up each declared language's packet itself, and the languages stay "
        "the card's",
    ):
        assert stated in step


def test_the_reviewing_run_on_a_card_with_no_languages_line_walks_the_later_steps() -> None:
    step = sub_step(3)

    assert "**On a card with no such line** it walks the chain's later steps" in step
    assert "extension inference, then the floor" in step
    assert "read **every** concern entry" in step


def test_a_refused_task_is_deferred_with_the_plan_as_its_record() -> None:
    review = flat(read(REVIEW))

    assert "Every other refusal defers the task" in review
    assert "`prompts/deferral.md` § *Deferring a task*" in review
    assert (
        "with `system/projects/<project>/journey/tobiishi/<key>/tl_instruction.md` as its record"
    ) in review
    assert "No document is read to get round a refusal." in review


def test_the_task_list_comes_from_the_tasks_verb_and_no_refusal_ends_it() -> None:
    review = read(REVIEW)
    paragraph = flat(review.split("\n**The list of tasks.**", 1)[1].split("\n\n", 1)[0])

    assert "\n| `tasks` |" in review
    assert "`tasks`" in paragraph
    assert "ascending order" in paragraph
    assert "in ascending order from 1" not in paragraph
    assert "ends the list and defers nothing" not in paragraph


def test_an_empty_task_list_is_no_task_and_a_refused_one_is_a_missing_plan() -> None:
    review = read(REVIEW)
    paragraph = flat(review.split("\n**The list of tasks.**", 1)[1].split("\n\n", 1)[0])

    assert "An empty list means the plan holds no task" in paragraph
    assert "a refused `tasks` call is a missing plan" in paragraph
    assert "halts as for a missing plan" in paragraph


def test_a_resumed_run_reads_its_range_against_the_task_list() -> None:
    resume = flat(read(SKILL_DIR / "prompts" / "resume.md"))

    assert "`1–<N>` are the listed tasks at or below `<N>`" in resume
    assert "`<N>`+1 is the first task listed above `<N>`" in resume


def test_the_saved_result_holds_the_coverage_line_from_the_command() -> None:
    step = sub_step(2)

    assert 'task_slice.py" coverage' in step
    assert "a `Step 1b review:` block holding that one line" in step
    assert "`made-from`" in step
    assert "before `landing`, `deferral` or `build`" in step


def test_no_grep_line_in_the_skill_tells_a_run_to_read_a_document_whole() -> None:
    skill_files = [SKILL, *sorted((SKILL_DIR / "prompts").glob("*.md"))]
    text = flat(" ".join(read(path) for path in skill_files))

    for phrase in (
        "Read the instruction, design and specification together",
        "read every input from `$WORKTREE/` (`tl_instruction.md`",
        "`prompts/review.md` Step 1 reads `change_design.md` and `change_spec.md`",
        "load + read",
        "Reading the change's instruction, design and spec",
        "Review `tl_instruction.md` critically",
        "Step 1 reviews the whole instruction",
    ):
        assert phrase not in text
    assert [
        line
        for path in skill_files
        for line in document_lines(path)
        if "in full" in line or "load + read" in line
    ] == []


@pytest.mark.parametrize("prompt", ["build.md", "resume.md", "close.md"])
def test_the_skill_names_the_slice_command_for_each_task(prompt: str) -> None:
    text = flat(read(SKILL_DIR / "prompts" / prompt))

    assert "`task_slice.py task <N>`" in text
    assert "`unit`" in text


def test_the_review_names_the_coverage_and_change_level_verbs() -> None:
    review = read(REVIEW)

    assert "`coverage`" in review
    assert "`change-level`" in review
    assert "`tasks`" in review


def test_a_change_with_no_plan_file_asks_for_the_unit() -> None:
    skill = flat(read(SKILL))

    assert (
        "`ls` on `system/projects/<project>/journey/tobiishi/<key>/tl_instruction.md` decides"
    ) in skill
    assert "the run asks `unit`" in skill
    assert (
        "Where `unit` refuses because the change has a plan, the plan is missing, "
        "and the run halts as for a missing plan"
    ) in skill


def test_the_docker_gate_takes_the_project_layout_from_the_change_level_part() -> None:
    gates = read(SKILL).split("**Docker startup gates**", 1)[1].split("\n## Commit forms", 1)[0]

    assert "`change-level`" in gates


ORDER_NAME = "**Which `Language resolution:` line stands**"


def language_order() -> str:
    """The one place stating the order, with its six points, whitespace collapsed."""
    after = read(CLOSING_COMMIT).split(f"\n{ORDER_NAME}", 1)[1]
    return flat(after.split("\n**The seal refuses a branch", 1)[0])


def every_passage_of_the_skill() -> str:
    files = [SKILL, *sorted((SKILL_DIR / "prompts").glob("*.md"))]
    return flat(" ".join(read(path) for path in files))


def test_the_language_order_is_stated_once() -> None:
    order = language_order()

    for point in (
        "1. The language line and the roll-call line are the saved result's where this run took a "
        "counting result, and this run's own otherwise. An earlier pause's language and roll-call "
        "lines never stand.",
        "2. On a run that made the review, each concern takes the first of these that holds:",
        "this run's own line, where it has one for the code: on a run that landed tasks, for a "
        "concern the code it wrote bears on; on a run that landed no task, for every concern",
        "on a run that landed tasks, an earlier pause's line for that concern, the newest pause's "
        "over an older one's",
        "its review's line",
        "3. On a later run, every clause the result quotes stands, with the result's file, line "
        "and words. The verdict after the arrow is this run's own where its code bears on the "
        "clause. Otherwise, on a run that landed tasks, it is the newest pause's for that same "
        "clause, and otherwise the result's.",
        "4. On a later run, for a concern the result quotes no clause for: the *no saved clause* "
        "line where this run's code, or a command it ran, bears on the concern. Otherwise, on a "
        "run that landed tasks, the newest pause's own *no saved clause* line for it. Otherwise "
        "the result's line.",
        "5. On a later run, a clause that only an earlier pause commit quotes, or on a re-close "
        "the superseded marker, gets the *clause in … not in the saved result* line, in place of "
        "any saved line saying that the concern bore on nothing. It is this run's own line and "
        "not a carry, so a run that landed no task writes it too.",
        "6. A run that landed no task judges every concern against the code the whole change "
        "wrote (`main..<key>`) and carries nothing from a pause. The block stays one block under "
        "one plain heading.",
    ):
        assert point in order
    everything = every_passage_of_the_skill()
    assert everything.count(" — tasks <a>–<b>, from <pause short SHA>") == 1
    assert everything.count("carries nothing from a pause") == 1
    assert "carries nothing from the pause" not in everything


# As for a packet read, an order to quote is allowed by its place, never by its words.
QUOTE_PASSAGES = {
    "closing_commit.md": ("- <concern file>:<line> — ", "- <concern> → the floor"),
    "review.md": (
        "| Language packets, resolved per",
        "**A claim about the packet is a quote",
        "| The instruction or the design requires code a resolved packet's line forbids",
        "- **The run that makes the review resolves the language packet",
        "- **The packet wins over a mistaken instruction or design.**",
    ),
}
ORDERS_A_QUOTE = re.compile(
    r"verbatim between quotes|quoted verbatim|clause, verbatim|clause verbatim|quoted clause|"
    r"quoting the packet line|\bquot(?:e|es|ing) (?:the|each|every|its)\b[^.;]*\bclause",
    re.IGNORECASE,
)


def stray_quote_orders(name: str, text: str) -> list[str]:
    allowed = QUOTE_PASSAGES.get(name, ())
    return [
        passage for passage in passages(text)
        if ORDERS_A_QUOTE.search(passage) and not passage.startswith(allowed)
    ]


def test_no_passage_tells_a_later_run_to_quote_a_clause_the_result_does_not_hold() -> None:
    skill_files = [SKILL, *sorted((SKILL_DIR / "prompts").glob("*.md"))]

    assert [
        (path.name, passage)
        for path in skill_files
        for passage in stray_quote_orders(path.name, read(path))
    ] == []
    [template_line] = [
        line for line in read(CLOSING_COMMIT).splitlines()
        if line.startswith("- <concern file>:<line> — ")
    ]
    assert "a later run writes only the clauses the saved result quotes" in template_line


@pytest.mark.parametrize(
    "put_back",
    [
        pytest.param("Quote the clause verbatim between quotes before the pause.", id="verbatim"),
        pytest.param("Quote each clause your code turned on, with its line.", id="each-clause"),
    ],
)
def test_a_quote_order_put_back_in_pause_md_fails_that_check(put_back: str) -> None:
    pause = read(SKILL_DIR / "prompts" / "pause.md")

    assert stray_quote_orders("pause.md", f"{pause}\n\n{put_back}\n") == [put_back]


def closing_template() -> str:
    closing = read(CLOSING_COMMIT).split("### The closing commit", 1)[1]
    return closing.split("- **Body:**\n\n```\n", 1)[1].split("\n```\n", 1)[0]


def test_the_closing_template_holds_both_record_forms_and_the_run_line() -> None:
    template = closing_template()
    lines = template.splitlines()

    for form in (
        "- <concern> → no saved clause — bears on <what this run wrote, at <file>:<line> | the "
        "command it ran>",
        "- <concern> → clause in <pause commit | superseded marker> <short SHA>, not in the saved "
        "result",
    ):
        [line] = [line for line in lines if line.startswith(form)]
        assert "a later run only" in line
    [run_line] = [line for line in lines if line.startswith("Run: <name>")]
    assert template.index("Deferred: task") < template.index(run_line)
    assert template.index(run_line) < template.index("Language resolution:")
    pause_body = read(SKILL).split("### The pause commit", 1)[1].split("### The directional", 1)[0]
    assert "the `Run:` line" in flat(pause_body)


def test_a_run_with_no_ledger_is_named_by_its_start_time() -> None:
    saved = read(SKILL).split("**The review saves its result.**", 1)[1].split("\n\n", 1)[0]

    assert (
        "a `Run:` line (the run's name: the base name of `$KENSAIAPP_PHASE_LEDGER`, or `none "
        "<YYYYMMDD-HHMMSS>` when the run has none, the UTC time taken once at the start of its "
        "review)"
    ) in flat(saved)
    assert "in `review_result.md` and in its pause and closing commits alike" in flat(saved)


def test_every_other_passage_on_the_language_order_points_at_it() -> None:
    skill = read(SKILL)
    reuse = skill.split("**A result that counts is reused.**", 1)[1].split("\n\n", 1)[0]
    pause_body = skill.split("### The pause commit", 1)[1].split("### The directional", 1)[0]
    close_block = read(SKILL_DIR / "prompts" / "close.md").split("**One language block**", 1)[1]
    close_block = close_block.split("**A re-close makes a new marker.**", 1)[0]

    for passage in (reuse, pause_body, close_block, sub_step(3)):
        assert ORDER_NAME in flat(passage)
    assert "quoted clause line stands in place of" not in flat(reuse)
    assert "A pause's roll-call lines are dropped" not in flat(close_block)


def test_the_re_close_rule_points_at_the_order_for_the_superseded_markers_clauses() -> None:
    [bullet] = [
        line for line in read(CLOSE).splitlines()
        if line.startswith("- `Language resolution:` and `Step 1b review:` are this run's record")
    ]

    assert "a clause only the superseded marker quotes" in bullet
    assert ORDER_NAME in bullet


def test_close_md_names_the_packet_image_command() -> None:
    opening = "**On a change with no plan, record the gate environment inputs.**"
    [paragraph] = [line for line in read(CLOSE).splitlines() if line.startswith(opening)]

    assert (
        '`"<CORE>/tools/locked_python.sh" "<CORE>/tools/kensai/entrypoints/packet_image.py" '
        "<language>…`"
    ) in paragraph
    assert "on every developer run" in paragraph
    assert "open no packet's `environment.md`" in paragraph


# A read is allowed by its place, the file and the passage that opens there, never by its words:
# each of these passages addresses the reviewing run, or says that a later run opens nothing.
PACKET_PASSAGES = {
    "SKILL.md": ("**A result that counts is reused.**",),
    "closing_commit.md": ("- <the packet opened",),
    "review.md": (
        "| Language packets, resolved per",
        "- **Exit `0`, the result counts.**",
        "3. **The language resolution",
        "**A claim about the packet is a quote",
        "- **The run that makes the review resolves the language packet",
    ),
    "close.md": ("**On a change with no plan, record the gate environment inputs.**",),
}
# A dot inside a file name does not end the sentence, so a line that names the file before the
# packet is seen too.
WITHIN_A_SENTENCE = r"(?:[^.;]|\.(?=\w))*?"
SENDS_TO_A_PACKET = re.compile(
    rf"\b(?:open|opens|opened|read|reads)\b{WITHIN_A_SENTENCE}(?:packet|concern file|"
    r"language guide|\b(?:toolchain|layout|quality_gates|conventions|errors_logging|testing|"
    r"environment)\.md)|language guide names",
    re.IGNORECASE,
)
UNIT_OPENING = re.compile(r"^\s*(?:- |\| |\d+\. |#)")


def passages(text: str) -> list[str]:
    """A file's paragraphs, list items, table rows and headings, each with its lines joined."""
    units: list[list[str]] = [[]]
    for line in text.splitlines():
        if not line.strip() or UNIT_OPENING.match(line):
            units.append([])
        if line.strip():
            units[-1].append(line)
    return [flat(" ".join(unit)) for unit in units if unit]


def stray_packet_reads(name: str, text: str) -> list[str]:
    allowed = PACKET_PASSAGES.get(name, ())
    return [
        passage for passage in passages(text)
        if SENDS_TO_A_PACKET.search(passage) and not passage.startswith(allowed)
    ]


def test_only_the_reviewing_runs_passages_send_a_run_to_a_packet_file() -> None:
    skill_files = [SKILL, *sorted((SKILL_DIR / "prompts").glob("*.md"))]

    assert [
        (path.name, passage)
        for path in skill_files
        for passage in stray_packet_reads(path.name, read(path))
    ] == []


@pytest.mark.parametrize(
    "put_back",
    [
        pytest.param(
            "Open the resolved packet's `README.md` when the build begins.", id="packet-first"
        ),
        pytest.param(
            "Open the `README.md` of every packet the saved result names.", id="file-name-first"
        ),
        pytest.param("Read `conventions.md` before the first task.", id="concern-file"),
    ],
)
def test_a_line_put_back_in_build_md_fails_that_check(put_back: str) -> None:
    build = read(SKILL_DIR / "prompts" / "build.md")

    assert stray_packet_reads("build.md", f"{build}\n{put_back}\n") == [put_back]


# The passages that may speak of finding the language: each says where the reviewing run's
# languages come from, says that a later run finds none, or orders nothing.
LANGUAGE_PASSAGES = {
    "SKILL.md": ("- **The build** is entered",),
    "review.md": (
        "- **Exit `0`, the result counts.**",
        "- **Exit `1`, it does not.**",
        "3. **The language resolution",
        "- **The run that makes the review resolves the language packet",
    ),
}
FINDS_THE_LANGUAGE = re.compile(
    r"\b(?:resolv(?:e|es|ing)|infer(?:s|ring)?|pick(?:s|ing)?|walk(?:s|ing)?)\b"
    rf"{WITHIN_A_SENTENCE}\b(?:languages?|chain|extensions?)\b",
    re.IGNORECASE,
)


def stray_language_searches(name: str, text: str) -> list[str]:
    allowed = LANGUAGE_PASSAGES.get(name, ())
    return [
        passage for passage in passages(text)
        if FINDS_THE_LANGUAGE.search(passage) and not passage.startswith(allowed)
    ]


def test_no_other_passage_tells_a_run_to_find_the_language_itself() -> None:
    skill_files = [SKILL, *sorted((SKILL_DIR / "prompts").glob("*.md"))]

    assert [
        (path.name, passage)
        for path in skill_files
        for passage in stray_language_searches(path.name, read(path))
    ] == []
    assert (
        "taking the languages from what `phase_prompt.py review` printed above this prompt, or, "
        "on a card with no `Languages:` line, from the chain's later steps"
    ) in sub_step(2)


def test_a_language_search_put_back_in_build_md_fails_that_check() -> None:
    build = read(SKILL_DIR / "prompts" / "build.md")
    put_back = "Infer the task's language from the extensions of the files it touches."

    assert stray_language_searches("build.md", f"{build}\n{put_back}\n") == [put_back]


def test_the_known_lines_no_longer_hold_their_old_orders() -> None:
    skill_files = [SKILL, *sorted((SKILL_DIR / "prompts").glob("*.md"))]
    text = flat(" ".join(read(path) for path in skill_files))

    for old in (
        "which still reads that result's packet",
        "read the packet the block names",
        "It still reads the packet, before it builds or repairs any task",
        "reading a saved result's",
        "A resolved language packet sits above it",
        "the unit's language guide names",
    ):
        assert old not in text


def test_the_plain_statement_names_a_pointer_met_in_another_file() -> None:
    reuse = flat(read(SKILL).split("**A result that counts is reused.**", 1)[1].split("\n\n", 1)[0])

    assert "opens no packet file, for no purpose and at no point of the run" in reuse
    assert "neither a packet's `README.md` nor any concern file" in reuse
    assert (
        "A pointer to one changes nothing, whether it is met in this skill, another skill, "
        "a slice, a prompt or a doctrine file."
    ) in reuse
