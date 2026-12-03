"""Layer 2 tests of the tracked SSDF catalogue file, held against the standard's verified text.

The excerpts below are the words of NIST SP 800-218 Version 1.1 for the controls the catalogue
maps, as the change that added the file verified them against the published document.
"""

from __future__ import annotations

from pathlib import Path

from kensai.domain.report_evidence import Check
from kensai.domain.ssdf_catalogue import Catalogue, parse_catalogue

CATALOGUE = Path(__file__).resolve().parent / "ssdf_catalogue.toml"

# identifier: (title, ((check, place of the words, the words), ...))
VERIFIED = {
    "PW.4.4": (
        "Verify that acquired commercial, open-source, and all other third-party software "
        "components comply with the requirements, as defined by the organization, throughout "
        "their life cycles.",
        tuple(
            (
                check,
                "notional implementation example 2",
                "Build into the toolchain automatic detection of known vulnerabilities in "
                "software components.",
            )
            for check in (Check.DEPENDENCY_AUDIT, Check.OSV_SCANNER)
        ),
    ),
    "PW.7.2": (
        "Perform the code review and/or code analysis based on the organization’s secure "
        "coding standards, and record and triage all discovered issues and recommended "
        "remediations in the development team’s workflow or issue tracking system.",
        tuple(
            (
                check,
                "notional implementation example 4",
                "Use a static analysis tool to automatically check code for vulnerabilities",
            )
            for check in (Check.SEMGREP, Check.GITLEAKS)
        ),
    ),
    "RV.1.1": (
        "Gather information from software acquirers, users, and public sources on potential "
        "vulnerabilities in the software and third-party components that the software uses, "
        "and investigate all credible reports.",
        tuple(
            (
                check,
                "task statement",
                "public sources on potential vulnerabilities in the software and third-party "
                "components that the software uses",
            )
            for check in (Check.DEPENDENCY_AUDIT, Check.OSV_SCANNER)
        ),
    ),
}

# The verified text of each control that its quotes are drawn from.
CONTROL_TEXT = {
    "PW.4.4": VERIFIED["PW.4.4"][0]
    + " Build into the toolchain automatic detection of known vulnerabilities in software "
    "components.",
    "PW.7.2": VERIFIED["PW.7.2"][0]
    + " Use a static analysis tool to automatically check code for vulnerabilities",
    "RV.1.1": VERIFIED["RV.1.1"][0],
}


def tracked_catalogue() -> Catalogue:
    return parse_catalogue(CATALOGUE.read_bytes())


def test_the_tracked_catalogue_parses_as_nist_sp_800_218_version_1_1():
    catalogue = tracked_catalogue()

    assert (catalogue.framework, catalogue.version) == ("NIST SP 800-218", "Version 1.1")


def test_each_of_the_four_checks_is_evidence_of_some_control():
    named = {item.check for control in tracked_catalogue().controls for item in control.evidence}

    assert named == set(Check)


def test_the_controls_are_the_three_verified_tasks_in_order():
    controls = tracked_catalogue().controls

    assert [control.identifier for control in controls] == ["PW.4.4", "PW.7.2", "RV.1.1"]
    for control in controls:
        expected = [check for check, _, _ in VERIFIED[control.identifier][1]]
        assert [item.check for item in control.evidence] == expected


def test_each_title_and_quote_equals_the_verified_text():
    for control in tracked_catalogue().controls:
        title, evidence = VERIFIED[control.identifier]
        assert control.title == title
        assert tuple(
            (item.check, item.ssdf_place, item.ssdf_words) for item in control.evidence
        ) == evidence


def test_each_quote_belongs_to_its_own_control():
    for control in tracked_catalogue().controls:
        for item in control.evidence:
            assert item.ssdf_words in CONTROL_TEXT[control.identifier]
            others = [text for name, text in CONTROL_TEXT.items() if name != control.identifier]
            assert not any(item.ssdf_words in text for text in others)


def test_each_check_has_one_statement_under_every_control_that_names_it():
    statements: dict[Check, set[str]] = {}
    for control in tracked_catalogue().controls:
        for item in control.evidence:
            statements.setdefault(item.check, set()).add(item.statement)

    assert {check: len(found) for check, found in statements.items()} == {
        check: 1 for check in Check
    }


def test_each_statement_is_the_published_wording():
    scanner = (
        "a line under `## Scanners` begins `- {name}: <version> — found nothing` or `- {name}: "
        "<version> — <n> findings, <k> counted`, and no line there that begins `- {name}:` holds "
        "`did not run`. Every other line of the report is read for a statement that {name} did not "
        "run, the report's title and its `Security:` verdict line included, and a line names "
        "{name} where it holds `{named}`. Such a line withholds {name} where `{named}` stands "
        "inside the stretch of one of the line's not-run words, unless that word is a `skipped` "
        "that withholds nothing for {name}. The not-run words are `not run`, with any whitespace "
        "between `not` and `run`, and `skipped`, so `did not run`, `was not run` and `have not "
        "run` hold them. The stretch starts as the piece of the line the words sit in. A line is "
        "cut into pieces at `.`, `?` or `!` followed by whitespace, at `;`, at `:` followed by "
        "whitespace, at `—` or `–` with whitespace on each side, and at every `|`, and whitespace "
        "here is any blank, a tab included. Where the words sit inside a `(` that opens in their "
        "piece, the stretch ends where the innermost such bracket closes, before or after the "
        "piece's end. A bracket that never closes changes nothing. Words that open their piece, "
        "with nothing before them in it but characters that are neither letters nor digits, the "
        "helping words and `which`, also take the piece before, or everything before them in the "
        "line where that piece ends at a `|`. Words that open the line's first piece also take the "
        "second piece where the first ends at a `:` followed by whitespace, with nothing between "
        "the words and that `:` but characters that are neither letters nor digits, the helping "
        "words and `which`. Words straight after `it` or `they`, with only whitespace and helping "
        "words between, also take everything before them in the line. The helping words are "
        "exactly `was`, `were`, `is`, `are`, `did`, `does`, `do`, `could`, `has`, `have`, `had` "
        "and `been`, and `which` is not one of them. A `skipped` straight after the count `0`, "
        "with only whitespace between and no letter, digit, `_`, `.` or `,` just before the `0`, "
        "withholds nothing, so `0 skipped` withholds nothing while `10 skipped` and `1,0 skipped` "
        "can withhold. A `skipped` straight after `was` or `were` withholds nothing for {name} "
        "where a `none` stands before it in its own piece and `{named}` does not stand between the "
        "first such `none` and the `skipped`, so `none of the files were skipped` withholds "
        "nothing and `none of {named}'s files were skipped` withholds {name}. No other reading of "
        "such a line withholds {name}, so a line that says {name} did not run withholds nothing "
        "where `{named}` stands outside the stretch, as `{named} — this time — did not run` does. "
        "In the lines read this way, `not run`, `skipped`, `none`, `it`, `they`, `which` and the "
        "helping words count only as whole words, that is, only where no letter, digit or `_` "
        "stands right before or right after them, so `_skipped_`, `_not run_`, `not_run`, "
        "`_none_`, `_was_`, `_It_` and `unskipped` hold none of them. Every other character parts "
        "words, a blank, `-`, `'`, `*`, `` ` `` and an accent written as a mark of its own among "
        "them, so `**skipped**`, `` `skipped` ``, `pre-skipped` and `skipped's` each hold "
        "`skipped`. Wherever this statement names a letter, it means a letter of any script, as "
        "`é` and `ж` are. Wherever this statement names a digit, it means a digit or other number "
        "character of any script, as `2`, `²` and `½` are. `_` and an accent written as a mark of "
        "its own are neither letters nor digits, so `{named} ran; _ was skipped` withholds {name}, "
        "while `{named} ran; _was_ skipped` and `{named} ran; ½ skipped` withhold nothing. "
        "`{named}` counts wherever it stands, inside a longer word too, so `_{named}_` names "
        "{name}. The name, `not run`, `skipped`, `did not run`, `none`, `it`, `they`, `which` and "
        "the helping words are matched in any letter case."
    )
    published = {
        Check.DEPENDENCY_AUDIT: (
            "the `## Dependency audit` section holds the summary uv audit prints, `Found no known "
            "vulnerabilities`, `Found <n> known vulnerabilities` or `Found <n> known "
            "vulnerability`, and the section's first non-blank line does not begin with `skipped` "
            "or `did not run`. Every other line of the report is read for a statement that the "
            "dependency audit did not run, the report's title and its `Security:` verdict line "
            "included, and a line names the dependency audit where it holds `dependency audit`, so "
            "`the audit` alone does not name it. Such a line withholds the dependency audit where "
            "`dependency audit` stands inside the stretch of one of the line's not-run words, "
            "unless that word is a `skipped` that withholds nothing for the dependency audit. The "
            "not-run words are `not run`, with any whitespace between `not` and `run`, and "
            "`skipped`, so `did not run`, `was not run` and `have not run` hold them. The stretch "
            "starts as the piece of the line the words sit in. A line is cut into pieces at `.`, "
            "`?` or `!` followed by whitespace, at `;`, at `:` followed by whitespace, at `—` or "
            "`–` with whitespace on each side, and at every `|`, and whitespace here is any blank, "
            "a tab included. Where the words sit inside a `(` that opens in their piece, the "
            "stretch ends where the innermost such bracket closes, before or after the piece's "
            "end. A bracket that never closes changes nothing. Words that open their piece, with "
            "nothing before them in it but characters that are neither letters nor digits, the "
            "helping words and `which`, also take the piece before, or everything before them in "
            "the line where that piece ends at a `|`. Words that open the line's first piece also "
            "take the second piece where the first ends at a `:` followed by whitespace, with "
            "nothing between the words and that `:` but characters that are neither letters nor "
            "digits, the helping words and `which`. Words straight after `it` or `they`, with only "
            "whitespace and helping words between, also take everything before them in the line. "
            "The helping words are exactly `was`, `were`, `is`, `are`, `did`, `does`, `do`, "
            "`could`, `has`, `have`, `had` and `been`, and `which` is not one of them. A `skipped` "
            "straight after the count `0`, with only whitespace between and no letter, digit, `_`, "
            "`.` or `,` just before the `0`, withholds nothing, so `0 skipped` withholds nothing "
            "while `10 skipped` and `1,0 skipped` can withhold. A `skipped` straight after `was` "
            "or `were` withholds nothing for the dependency audit where a `none` stands before it "
            "in its own piece and `dependency audit` does not stand between the first such `none` "
            "and the `skipped`, so `none of the files were skipped` withholds nothing and `none of "
            "the dependency audit's files were skipped` withholds the dependency audit. No other "
            "reading of such a line withholds the dependency audit, so a line that says the "
            "dependency audit did not run withholds nothing where `dependency audit` stands "
            "outside the stretch, as `the dependency audit — this time — did not run` does. In the "
            "lines read this way, `not run`, `skipped`, `none`, `it`, `they`, `which` and the "
            "helping words count only as whole words, that is, only where no letter, digit or `_` "
            "stands right before or right after them, so `_skipped_`, `_not run_`, `not_run`, "
            "`_none_`, `_was_`, `_It_` and `unskipped` hold none of them. Every other character "
            "parts words, a blank, `-`, `'`, `*`, `` ` `` and an accent written as a mark of its "
            "own among them, so `**skipped**`, `` `skipped` ``, `pre-skipped` and `skipped's` each "
            "hold `skipped`. Wherever this statement names a letter, it means a letter of any "
            "script, as `é` and `ж` are. Wherever this statement names a digit, it means a digit "
            "or other number character of any script, as `2`, `²` and `½` are. `_` and an accent "
            "written as a mark of its own are neither letters nor digits, so `dependency audit "
            "ran; _ was skipped` withholds the dependency audit, while `dependency audit ran; "
            "_was_ skipped` and `dependency audit ran; ½ skipped` withhold nothing. `dependency "
            "audit` counts wherever it stands, inside a longer word too, so `_dependency audit_` "
            "names the dependency audit. The name, `not run`, `skipped`, `did not run`, `none`, "
            "`it`, `they`, `which` and the helping words are matched in any letter case."
        ),
        Check.OSV_SCANNER: scanner.format(name="osv-scanner", named="osv-scanner"),
        Check.SEMGREP: scanner.format(name="Semgrep CE", named="Semgrep"),
        Check.GITLEAKS: scanner.format(name="gitleaks", named="gitleaks"),
    }

    for control in tracked_catalogue().controls:
        for item in control.evidence:
            assert item.statement == published[item.check]
