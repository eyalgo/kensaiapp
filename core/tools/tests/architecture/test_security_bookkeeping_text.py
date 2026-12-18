"""Layer 6: the words of committed files, the bookkeeping tool's own source and the text of the
prompts and skills that call it.
"""

from __future__ import annotations

import ast
import re
from pathlib import Path

import pytest

import security_bookkeeping as sb

TOOLS_ROOT = Path(__file__).resolve().parents[2]


def _kensai_modules_reached_from(script: Path) -> list[Path]:
    """The script and every `kensai` module it imports, found by following `kensai.*` imports
    through each module's syntax tree, so a module the tool gains later is read with no edit."""
    tools_root = script.parent
    reached: list[Path] = []
    pending = [script]
    while pending:
        path = pending.pop()
        if path in reached:
            continue
        reached.append(path)
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            if isinstance(node, ast.Import):
                names = [alias.name for alias in node.names]
            elif isinstance(node, ast.ImportFrom) and node.module and node.level == 0:
                names = [node.module] + [f"{node.module}.{alias.name}" for alias in node.names]
            else:
                continue
            for name in names:
                candidate = tools_root.joinpath(*name.split(".")).with_suffix(".py")
                if name.split(".")[0] == "kensai" and candidate.is_file():
                    pending.append(candidate)
    return reached


def test_the_tool_source_names_no_provider_model_or_agent():
    script = TOOLS_ROOT / "security_bookkeeping.py"
    source = "\n".join(
        path.read_text(encoding="utf-8") for path in _kensai_modules_reached_from(script)
    )
    assert re.search(r"claude|codex|anthropic|openai", source, re.IGNORECASE) is None


# --- the text that calls the tool (tasks 11 to 13) --------------------------------------------

CORE_ROOT = TOOLS_ROOT.parent
REPAIR_PROMPT = CORE_ROOT / "prompts" / "senior_engineer_repair_dependencies.md"
LOCKED_CALL = '"<CORE>/tools/locked_python.sh" "<CORE>/tools/security_bookkeeping.py"'


def committed_text(path):
    """A committed file's text with each run of whitespace made one space, so a sentence the
    file wraps is still found whole."""
    return " ".join(path.read_text(encoding="utf-8").split())


def test_the_prompt_names_the_tool_and_every_subcommand_the_parser_lists():
    text = committed_text(REPAIR_PROMPT)
    assert "security_bookkeeping" in text
    for subcommand in sb.SUBCOMMANDS:
        assert f"`{subcommand.name}`" in text or f"`{subcommand.name} " in text, subcommand.name


def test_the_prompt_calls_the_tool_only_through_the_locked_runner():
    calls = re.findall(r"^.*security_bookkeeping\.py.*$", REPAIR_PROMPT.read_text(), re.MULTILINE)
    assert calls
    assert all(call.startswith(LOCKED_CALL) for call in calls)
    assert "```sh invocation" not in REPAIR_PROMPT.read_text()


def test_the_prompt_no_longer_tells_the_model_to_compute_a_window_date():
    text = committed_text(REPAIR_PROMPT)
    assert "The window is a date you compute" not in text
    assert "The tool computes the lapse date" in text


def test_the_prompt_keeps_the_default_window_as_the_owners_ruling():
    text = committed_text(REPAIR_PROMPT)
    assert "**7 days for a Critical or unscored advisory**" in text
    assert "**30 days for a High one**" in text
    assert '"30 days for Medium and Low is fine"' in text


def test_the_prompt_sends_a_refusal_to_the_report_not_to_hand_work():
    text = committed_text(REPAIR_PROMPT)
    assert "**When the tool refuses, write nothing by hand for that job.**" in text
    assert "the report raises the refusal for the PM, quoting the tool's standard error" in text
    assert "A refusal from `normalise` is reported the way a command that cannot run is" in text


SKILLS_ROOT = CORE_ROOT.parent / "skills" / "senior-engineer" / ".claude" / "skills"
SECURITY_SKILL_TEXT = SKILLS_ROOT / "development-security" / "SKILL.md"


def fenced_blocks(path):
    """Each fenced block of the file as `(tag, body)`, the tag being the words after the fence."""
    lines = path.read_text(encoding="utf-8").splitlines()
    blocks, opened = [], None
    for line in lines:
        if opened is None and line.startswith("```"):
            opened = (line[3:].strip(), [])
        elif opened is not None and line.startswith("```"):
            blocks.append((opened[0], "\n".join(opened[1])))
            opened = None
        elif opened is not None:
            opened[1].append(line)
    return blocks


def tool_blocks(path):
    return [(tag, body) for tag, body in fenced_blocks(path) if "security_bookkeeping.py" in body]


def test_development_security_names_the_tool_and_check_verdict():
    text = committed_text(SECURITY_SKILL_TEXT)
    assert "security_bookkeeping" in text
    assert "check-verdict" in text
    for subcommand in ("normalise", "find-lapsed", "lapse-date", "write-record", "write-upkeep"):
        assert f"`{subcommand}`" in text or f"`{subcommand} " in text, subcommand


def test_development_security_names_all_three_scanners():
    # Replaces `..._names_no_other_scanner`, whose assertion (SKILL.md names none of the three)
    # the owner's ruling of 2026-11-06 ended; this states its opposite.
    text = SECURITY_SKILL_TEXT.read_text(encoding="utf-8").lower()
    for scanner in ("osv-scanner", "semgrep", "gitleaks"):
        assert scanner in text, scanner


def test_development_security_holds_no_invocation_block_tag():
    tags = [tag for tag, _body in fenced_blocks(SECURITY_SKILL_TEXT)]
    assert tags.count("sh invocation") == 0
    assert tool_blocks(SECURITY_SKILL_TEXT)
    assert all(tag == "sh" for tag, _body in tool_blocks(SECURITY_SKILL_TEXT))


def test_development_security_calls_the_tool_only_through_the_locked_runner():
    calls = re.findall(r"^.*security_bookkeeping\.py.*$", SECURITY_SKILL_TEXT.read_text(), re.M)
    assert calls
    assert all(call.startswith(LOCKED_CALL) for call in calls)


def test_development_security_checks_the_verdict_before_the_report_commit():
    text = SECURITY_SKILL_TEXT.read_text(encoding="utf-8")
    step_four = text[text.index("### 4."):text.index("## The report")]
    assert step_four.index("check-verdict") < step_four.index("the `report` row")
    assert "is never committed with a verdict line the tool refuses" in " ".join(step_four.split())


def test_development_security_removes_its_scratch_folder_in_a_command_of_its_own():
    text = committed_text(SECURITY_SKILL_TEXT)
    assert "`mktemp -d`" in text
    assert '`rm -rf "<scratch>"`' in text or '(`rm -rf "<scratch>"`' in text


REPORT_SHAPE_TAG = "markdown"


def report_block():
    """The report shape `SKILL.md` gives: the one fenced block tagged `markdown`."""
    bodies = [body for tag, body in fenced_blocks(SECURITY_SKILL_TEXT) if tag == REPORT_SHAPE_TAG]
    assert len(bodies) == 1
    return bodies[0]


def test_the_report_block_holds_the_scanners_section_right_after_the_dependency_audit():
    block = report_block()
    headings = [line for line in block.splitlines() if line.startswith("## ")]
    assert headings.index("## Scanners") == headings.index("## Dependency audit") + 1
    heads = [block.index(head) for head in ("- osv-scanner: ", "- Semgrep CE: ", "- gitleaks: ")]
    assert heads == sorted(heads)
    collapsed = " ".join(block.split())
    for form in ("found nothing", "found no dependency set to scan", "did not run — "):
        assert form in collapsed, form


def test_the_advisories_header_carries_the_reporter_column():
    header = "| Advisory | Dependency | Reported by | Answer | What was done | Commit |"
    assert header in report_block()


def sh_blocks_naming(command):
    return [body for tag, body in fenced_blocks(SECURITY_SKILL_TEXT)
            if tag == "sh" and command in body]


def test_the_gitleaks_command_redacts():
    blocks = sh_blocks_naming("gitleaks dir ")
    assert blocks
    assert all("--redact" in block for block in blocks)


def test_the_osv_scanner_command_names_each_lockfile_and_normalise_passes_from():
    scans = sh_blocks_naming("osv-scanner scan source")
    assert scans
    assert all("--format json" in block and '--lockfile "<file>"' in block for block in scans)
    assert all("--recursive" not in block and " -r " not in block for block in scans)
    reads = sh_blocks_naming("security_bookkeeping.py")
    assert any("normalise --from osv-scanner" in block for block in reads)


def test_the_semgrep_command_is_the_one_that_needs_no_account():
    scans = sh_blocks_naming("semgrep scan")
    assert scans
    assert all("--config p/default" in block and "--metrics=off" in block for block in scans)
    for tag, body in fenced_blocks(SECURITY_SKILL_TEXT):
        assert "semgrep ci" not in body and "semgrep login" not in body


def test_the_verdict_table_names_a_scanner_that_did_not_run_and_clears_osv_scanner():
    rows = [line for line in SECURITY_SKILL_TEXT.read_text(encoding="utf-8").splitlines()
            if line.startswith("| `reported` |")]
    assert len(rows) == 1
    row = " ".join(rows[0].split())
    assert "a scanner that did not run" in row
    assert "`osv-scanner` is not an audit the NFDR does not name" in row


def test_the_skill_text_carries_the_scanner_rules_beyond_the_report_shape():
    text = committed_text(SECURITY_SKILL_TEXT)
    for anchor in (
        "**Run the three scanners on every run**",
        "**Answer `osv-scanner`'s advisories as the audit's**",
        "**A Semgrep or `gitleaks` finding is a candidate**",
        "**Never show a secret**",
        "**None named** → note it for the report. `osv-scanner` still runs (item 3).",
        "First run Semgrep CE and `gitleaks`",
        "`osv-scanner` running on every run is this skill's own departure",
        "a scanner that cannot run, a hole",
        "<tool> did not run: <why>.",
        "an audit that was skipped or could not run, a scanner that did not run",
    ):
        assert anchor in text, anchor


def scanners_bullets():
    """The lines of the report block's `## Scanners` section that open a bullet."""
    lines = report_block().splitlines()
    start = lines.index("## Scanners") + 1
    end = next(at for at in range(start, len(lines)) if lines[at].startswith("## "))
    return [line for line in lines[start:end] if line.startswith("- ")]


def test_the_scanners_section_holds_exactly_the_three_bullets():
    assert [line.split(":")[0] for line in scanners_bullets()] == [
        "- osv-scanner", "- Semgrep CE", "- gitleaks",
    ]


def test_the_scanners_section_gives_the_counted_form_and_names_where_the_counted_ones_are():
    collapsed = " ".join(report_block().split())
    for form in (
        '"<n> findings, <k> counted"',
        "listed in `## Advisories`",
        "listed in `## Holes in the code`",
        "A gitleaks finding is named by file, line and rule id, never by what it matched",
    ):
        assert form in collapsed, form


def test_the_skill_runs_osv_scanner_beside_the_audit_and_answers_one_id_once():
    text = committed_text(SECURITY_SKILL_TEXT)
    for anchor in (
        "beside the NFDR's audit and never in place of it",
        "One advisory id against one package takes one answer, even when both lists hold it",
    ):
        assert anchor in text, anchor


def test_semgrep_and_gitleaks_read_the_product_path_and_every_touched_file():
    assert all('"<product path>" "<touched file>"' in block
               for block in sh_blocks_naming("semgrep scan"))
    once_for_each = (
        "Run `gitleaks` once for each path: the product path, and each touched file outside it"
    )
    assert once_for_each in committed_text(SECURITY_SKILL_TEXT)


def test_no_line_of_the_skill_naming_a_scanner_names_a_provider():
    lines = [line for line in SECURITY_SKILL_TEXT.read_text(encoding="utf-8").splitlines()
             if any(scanner in line.lower() for scanner in THE_THREE_SCANNERS)]
    assert lines
    assert [line for line in lines if re.search(r"claude|codex", line, re.IGNORECASE)] == []


def test_the_skill_description_names_the_scanners_and_holds_no_colon_before_a_space():
    text = SECURITY_SKILL_TEXT.read_text(encoding="utf-8")
    frontmatter = text.split("---")[1]
    description = frontmatter[frontmatter.index("description:"):frontmatter.index("when_to_use:")]
    assert ": " not in description[len("description:"):]
    for scanner in ("osv-scanner", "Semgrep CE", "gitleaks"):
        assert scanner in description, scanner


SECURITY_PROMPT_TEXT = SKILLS_ROOT / "development-security" / "prompts" / "rich.md"
SCANNERS_HEADING = "## The three scanners"
THE_THREE_SCANNERS = ("osv-scanner", "semgrep", "gitleaks")


def scanners_section():
    """The `## The three scanners` section of `rich.md`, whitespace collapsed, up to the next
    second-level heading."""
    text = SECURITY_PROMPT_TEXT.read_text(encoding="utf-8")
    assert SCANNERS_HEADING in text
    start = text.index(SCANNERS_HEADING)
    end = text.find("\n## ", start + len(SCANNERS_HEADING))
    return " ".join(text[start:end if end != -1 else len(text)].split())


def test_rich_md_names_the_three_scanners():
    text = SECURITY_PROMPT_TEXT.read_text(encoding="utf-8").lower()
    for scanner in THE_THREE_SCANNERS:
        assert scanner in text, scanner


def test_rich_md_holds_the_scanners_section_and_it_names_no_provider():
    section = scanners_section()
    assert re.search(r"claude|codex", section, re.IGNORECASE) is None


def test_rich_md_names_the_2026_11_06_ruling_as_the_departure():
    assert "2026-11-06" in scanners_section()


SCANNER_RULE_ANCHORS = (
    "All three run whether or not the NFDR names a dependency audit",
    "they run the same way on every provider",
    "Each is a program the run starts from the shell",
    "the same four answers, in the same order",
    "excepted through `lapse-date`, `write-record entry` and `write-upkeep`",
    "it takes one answer",
    "Where the NFDR names no audit, `osv-scanner`'s advisories are the ones answered",
    "the report still says that the NFDR names no dependency audit",
    "proved by the search the shared file's answer 2 asks for",
    "only at the floor of 8 or above",
    "No finding is counted, fixed, excepted or dropped only because a scanner reported it",
    "None of them needs an account, a login, a token or a paid tier",
    "Semgrep runs as its community edition",
    "none that belongs to another product in the same repository",
    "every file the change's diff touches",
    "No line of the report quotes the matched text",
    "A scanner that cannot run is not a stop",
    "A run where all three found nothing, and nothing else is left, is `clean`",
    "that is a result, not a failed run",
)


@pytest.mark.parametrize("anchor", SCANNER_RULE_ANCHORS)
def test_rich_md_carries_the_anchors_the_scanner_rules_need(anchor):
    assert anchor in scanners_section()


REPAIR_SKILL_TEXT = SKILLS_ROOT / "dependency-repair" / "SKILL.md"


def test_dependency_repair_names_the_tool_and_check_verdict():
    text = committed_text(REPAIR_SKILL_TEXT)
    assert "security_bookkeeping" in text
    assert "check-verdict" in text
    for subcommand in ("normalise", "find-lapsed", "lapse-date", "write-record", "write-upkeep"):
        assert f"`{subcommand}`" in text or f"`{subcommand} " in text, subcommand


def test_dependency_repair_keeps_its_verdict_words():
    text = committed_text(REPAIR_SKILL_TEXT)
    for word in ("unmerged", "stopped", "merged", "nothing-to-repair"):
        assert word in text, word


def test_dependency_repair_calls_the_tool_only_through_the_locked_runner():
    calls = re.findall(r"^.*security_bookkeeping\.py.*$", REPAIR_SKILL_TEXT.read_text(), re.M)
    assert calls
    assert all(call.startswith(LOCKED_CALL) for call in calls)
    assert all(tag == "sh" for tag, _body in tool_blocks(REPAIR_SKILL_TEXT))


def test_dependency_repair_checks_the_verdict_before_the_report_commit():
    text = REPAIR_SKILL_TEXT.read_text(encoding="utf-8")
    step_five = text[text.index("### 5."):text.index("### 6.")]
    assert step_five.index("check-verdict") < step_five.index("the `report` row")
    assert "is never committed with a verdict line the tool refuses" in " ".join(step_five.split())


def test_no_file_under_development_security_contains_mcp():
    folder = SECURITY_SKILL_TEXT.parent
    files = [path for path in folder.rglob("*") if path.is_file()]
    assert files
    assert [path.name for path in files if "mcp" in path.read_text(encoding="utf-8").lower()] == []


def test_the_repair_side_names_none_of_the_scanners():
    repair_files = [path for path in REPAIR_SKILL_TEXT.parent.rglob("*") if path.is_file()]
    repair_files.append(REPAIR_PROMPT)
    for path in repair_files:
        text = path.read_text(encoding="utf-8").lower()
        assert [name for name in THE_THREE_SCANNERS if name in text] == [], path.name
    prompt = committed_text(REPAIR_PROMPT)
    assert "Run a dependency audit the NFDR does not name." in prompt
    assert "do not reach for a tool you happen to know" in prompt


def test_dependency_repair_answers_an_advisory_whose_exception_holds():
    text = committed_text(REPAIR_SKILL_TEXT)
    assert "An advisory whose entry comes back **holding** is answered." in text
    assert "Output that `normalise` refuses counts as an audit that cannot run" in text


def test_dependency_repair_removes_its_scratch_folder_in_a_command_of_its_own():
    text = committed_text(REPAIR_SKILL_TEXT)
    assert "`mktemp -d`" in text
    assert '(`rm -rf "<scratch>"`, in a command of its own)' in text


def test_dependency_repair_removes_its_scratch_folder_when_there_is_nothing_to_repair():
    # change_design.md Sub-job D captures the streams "the way C does", in a folder the run
    # "removes afterwards" — on the nothing-to-repair exit too, which ends the run at Step 2.
    text = REPAIR_SKILL_TEXT.read_text(encoding="utf-8")
    step_two = text[text.index("### 2."):text.index("### 3.")]
    exit_path = step_two[step_two.index("Then there is nothing this skill repairs"):]
    exit_path = " ".join(exit_path.split())
    assert '(`rm -rf "<scratch>"`, in a command of its own)' in exit_path


def test_dependency_repair_keeps_its_report_layout():
    text = committed_text(REPAIR_SKILL_TEXT)
    assert "Repair: <stopped | merged>" in text
    assert "**The verdict line is bare**" in text


# Each file that makes the audit call: its path, then the heading that opens the section holding
# the call and the one that ends it. A case reads that section alone, because the same strings
# elsewhere in a file (a scanner's `--json`, the runnable call list) do not instruct the run.
AUDIT_CALL_SECTIONS = {
    "the shared prompt": (
        REPAIR_PROMPT, "## The audit command is the product's, not yours", "\n## "),
    "development-security": (SECURITY_SKILL_TEXT, "### 2. The dependencies", "\n### 3."),
    "dependency-repair": (REPAIR_SKILL_TEXT, "### 2. Check that `main` is red", "\n### 3."),
}
# Each statement's words must be ones no other sentence of a section holds, or the case stays green
# with its statement deleted: the shared prompt names `cargo audit` and `--json` in both paragraphs.
RUST_AUDIT_STATEMENTS = {
    "cargo audit is run with --json added": (
        "Where the NFDR's audit is `cargo audit`, the audit of a Rust product's dependencies, "
        "add `--json` to the command unless it already asks for JSON output"
    ),
    "normalise is given --from cargo-audit": (
        "A `cargo audit`'s two files go to `normalise` with `--from cargo-audit`"
    ),
}


@pytest.mark.parametrize("statement", RUST_AUDIT_STATEMENTS)
@pytest.mark.parametrize("file_name", AUDIT_CALL_SECTIONS)
def test_each_file_that_makes_the_audit_call_states_the_rust_case(file_name, statement):
    path, heading, next_heading = AUDIT_CALL_SECTIONS[file_name]
    text = path.read_text(encoding="utf-8")
    start = text.index(heading)
    end = text.index(next_heading, start + len(heading))
    # Bold is set aside because only some of the files put a statement's opening words in it.
    section = " ".join(text[start:end].replace("**", "").split())
    words = RUST_AUDIT_STATEMENTS[statement]
    assert words in section, f"{file_name} is missing the statement: {statement}"
