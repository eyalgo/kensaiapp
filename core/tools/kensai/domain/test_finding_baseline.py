"""Layer 1 — the finding baseline's judgement: identity, the counted match, split and refusals.

Every test hands the judgement a `FakeFileSystem` seeded with the baseline text, both reports and
the scanned files, through `files=`. Fixture JSON and TOML are built here as strings, fixture paths
hold no machine name, and a fixture "secret" is plainly not a credential.
"""

from __future__ import annotations

import json
import re
from pathlib import Path
from unittest.mock import create_autospec

import pytest

from kensai.domain.finding_baseline import (
    SCANNERS,
    Baseline,
    Entry,
    Finding,
    InputRefused,
    Outcome,
    check_findings,
    finding_order,
    identity_of,
    is_full_commit_id,
    read_baseline,
    read_scan,
    split_findings,
)
from kensai.ports.filesystem import FileSystem
from testing.fakes.filesystem import FakeFileSystem

BASELINE = Path("/repo/baseline.toml")
SEMGREP = Path("/scan/semgrep.json")
GITLEAKS = Path("/scan/gitleaks.json")
TREE = Path("/scan/tree")
COMMIT = "a" * 40
SOURCE = "core/tools/a.py"
IDENTITY = identity_of(b"covered")


def entry_text(**changes: object) -> str:
    values: dict[str, object] = {
        "scanner": "semgrep",
        "rule": "some.rule",
        "path": SOURCE,
        "identity": IDENTITY,
        "outcome": "accepted",
        "reason": "a reason of its own",
    }
    values.update(changes)
    lines = [f"{key} = {json.dumps(value)}" for key, value in values.items() if value is not None]
    return "[[finding]]\n" + "\n".join(lines) + "\n"


def baseline_text(*entries: str, top: str | None = None) -> str:
    head = top
    if head is None:
        head = f'commit = "{COMMIT}"\nsemgrep_version = "1.182.0"\ngitleaks_version = "8.30.1"\n'
    return head + "\n" + "\n".join(entries)


def semgrep_result(path: str = SOURCE, line: int = 1, start: int = 0, end: int = 3) -> dict:
    return {
        "check_id": "some.rule",
        "path": path,
        "start": {"line": line, "offset": start},
        "end": {"offset": end},
    }


def semgrep_report(*results: dict, errors: tuple[dict, ...] = ()) -> str:
    return json.dumps({"results": list(results), "errors": list(errors)})


def gitleaks_finding(
    rule: str = "generic-api-key",
    file: str = SOURCE,
    line: int = 1,
    match: str = 'key="REDACTED"',
    secret: str = "REDACTED",
) -> dict:
    return {"RuleID": rule, "File": file, "StartLine": line, "Match": match, "Secret": secret}


def without(item: dict, key: str) -> dict:
    return {name: value for name, value in item.items() if name != key}


def disk(**named: str) -> dict[Path, str]:
    """The seeded files: the baseline, the two reports, and the scanned file `a.py`."""
    files = {
        BASELINE: named.get("baseline", baseline_text()),
        SEMGREP: named.get("semgrep", semgrep_report()),
        GITLEAKS: named.get("gitleaks", "[]"),
        TREE / SOURCE: named.get("source", "abcdef"),
    }
    return files


def scan(**named: str) -> tuple[Finding, ...]:
    return read_scan(
        semgrep_report=SEMGREP,
        gitleaks_report=GITLEAKS,
        tree=TREE,
        files=FakeFileSystem(disk(**named)),
    )


def baseline_from(**named: str) -> Baseline:
    return read_baseline(BASELINE, files=FakeFileSystem(disk(**named)))


def finding(
    rule: str = "r",
    path: str = SOURCE,
    line: int = 1,
    text: str = "x",
    scanner: str = "gitleaks",
) -> Finding:
    return Finding(scanner, rule, path, line, identity_of(text.encode()))


def entry(rule: str = "r", path: str = SOURCE, text: str = "x", scanner: str = "gitleaks") -> Entry:
    return Entry(scanner, rule, path, identity_of(text.encode()), Outcome.ACCEPTED, "a reason")


def baseline_of(*entries: Entry) -> Baseline:
    return Baseline(COMMIT, "1.182.0", "8.30.1", entries)


def keys(findings: tuple[Finding, ...]) -> list[tuple[str, str, int]]:
    return [(item.rule, item.path, item.line) for item in findings]


def refusal(read) -> tuple[str, ...]:
    with pytest.raises(InputRefused) as raised:
        read()
    return raised.value.causes


def test_the_outcomes_and_scanners_are_exactly_the_closed_sets() -> None:
    assert [outcome.value for outcome in Outcome] == ["not-a-weakness", "accepted", "to-fix"]
    assert SCANNERS == ("semgrep", "gitleaks")


# --- the split --------------------------------------------------------------------------------


def test_one_held_and_one_new_finding_land_in_their_groups() -> None:
    result = split_findings(
        baseline_of(entry(rule="held")), [finding(rule="held"), finding(rule="fresh")]
    )

    assert [item.rule for item in result.held] == ["held"]
    assert [item.rule for item in result.new] == ["fresh"]


def test_a_finding_that_moved_lines_is_held_with_its_new_line() -> None:
    result = split_findings(baseline_of(entry()), [finding(line=431)])

    assert [item.line for item in result.held] == [431]
    assert result.new == ()


def test_a_scanned_finding_that_moved_lines_keeps_its_identity_and_is_held() -> None:
    # CP-2468 through the reading of the scan: the same covered text, pushed down two lines, gives
    # the same identity, so the entry written from the first scan holds it at its new line.
    earlier = scan(source="covered\n", semgrep=semgrep_report(semgrep_result(line=1, end=7)))
    later = scan(
        source="one\ntwo\ncovered\n",
        semgrep=semgrep_report(semgrep_result(line=3, start=8, end=15)),
    )

    result = split_findings(baseline_of(entry_from(earlier[0])), later)

    assert later[0].identity == earlier[0].identity == IDENTITY
    assert [item.line for item in result.held] == [3]
    assert result.new == ()


def test_a_renamed_file_is_new() -> None:
    result = split_findings(baseline_of(entry()), [finding(path="core/tools/renamed.py")])

    assert result.held == ()
    assert len(result.new) == 1


def entry_from(source: Finding) -> Entry:
    return Entry(
        source.scanner, source.rule, source.path, source.identity, Outcome.ACCEPTED, "a reason"
    )


def test_matched_text_plus_one_character_is_new() -> None:
    first = scan(semgrep=semgrep_report(semgrep_result(start=0, end=3)))
    longer = scan(semgrep=semgrep_report(semgrep_result(start=0, end=4)))

    result = split_findings(baseline_of(entry_from(first[0])), longer)

    assert result.held == ()
    assert len(result.new) == 1


def test_counted_identical_findings_hold_the_baseline_count_and_the_surplus_is_new() -> None:
    path = "core/tools/test_chain_board.py"
    same = [
        finding(rule="generic-api-key", path=path, line=line, text='key="REDACTED"')
        for line in (2057, 1326, 2056, 2100)
    ]
    held_entry = entry(rule="generic-api-key", path=path, text='key="REDACTED"')

    result = split_findings(baseline_of(held_entry, held_entry, held_entry), same)

    assert [item.line for item in result.held] == [1326, 2056, 2057]
    assert [item.line for item in result.new] == [2100]


def test_surplus_baseline_entries_are_unmatched_and_not_untriaged() -> None:
    path = "core/tools/test_chain_board.py"
    held_entry = entry(rule="generic-api-key", path=path, text="m")
    same = [finding(rule="generic-api-key", path=path, line=line, text="m") for line in (1, 2, 3)]

    result = check_findings(baseline_of(*[held_entry] * 4), same)

    assert result.untriaged == ()
    assert result.unmatched == (held_entry,)
    assert not result.complete


def test_a_scan_of_only_held_findings_has_no_new() -> None:
    result = split_findings(baseline_of(entry(rule="a"), entry(rule="b")), [finding(rule="b")])

    assert result.new == ()


def test_a_rule_the_baseline_never_held_is_new_and_the_rest_held() -> None:
    result = split_findings(
        baseline_of(entry(rule="a"), entry(rule="b")),
        [finding(rule="a"), finding(rule="b"), finding(rule="unseen")],
    )

    assert [item.rule for item in result.new] == ["unseen"]
    assert [item.rule for item in result.held] == ["a", "b"]


def test_empty_reports_give_no_findings_and_a_baseline_with_no_entry_is_complete() -> None:
    findings = scan(gitleaks="[]", semgrep=json.dumps({"results": []}))

    assert findings == ()
    assert check_findings(baseline_from(baseline=baseline_text()), findings).complete


def test_semgrep_scan_errors_are_not_findings() -> None:
    errors = ({"type": "Timeout", "path": SOURCE}, {"type": "PartialParsing", "path": SOURCE})

    assert scan(semgrep=semgrep_report(errors=errors)) == ()


# --- the order --------------------------------------------------------------------------------


def test_findings_order_by_path_then_numeric_line_then_scanner_then_rule() -> None:
    shuffled = [
        finding(path="core/tools/b.py", line=1),
        finding(path="core/tools/a.py", line=10),
        finding(path="core/tools/a.py", line=9),
    ]

    assert [(item.path, item.line) for item in sorted(shuffled, key=finding_order)] == [
        ("core/tools/a.py", 9),
        ("core/tools/a.py", 10),
        ("core/tools/b.py", 1),
    ]


def test_two_findings_of_the_same_file_and_line_sort_by_scanner_then_rule() -> None:
    shuffled = [
        finding(scanner="semgrep", rule="b"),
        finding(scanner="gitleaks", rule="z"),
        finding(scanner="semgrep", rule="a"),
    ]

    ordered = sorted(shuffled, key=finding_order)

    assert [(item.scanner, item.rule) for item in ordered] == [
        ("gitleaks", "z"),
        ("semgrep", "a"),
        ("semgrep", "b"),
    ]


# --- identity ---------------------------------------------------------------------------------


def test_semgrep_identity_reads_the_bytes_the_offsets_name() -> None:
    # "é" is two bytes, so the second line starts at byte 3 and "secret_value" ends at byte 15,
    # where a character count would put them at 2 and 14.
    findings = scan(
        source="é\nsecret_value\n",
        semgrep=semgrep_report(semgrep_result(line=2, start=3, end=15)),
    )

    assert [(item.line, item.identity) for item in findings] == [(2, identity_of(b"secret_value"))]


def test_an_empty_semgrep_span_is_a_finding_with_the_identity_of_no_bytes() -> None:
    findings = scan(semgrep=semgrep_report(semgrep_result(start=2, end=2)))

    assert [item.identity for item in findings] == [identity_of(b"")]


def test_identity_is_sha256_hex_and_holds_none_of_the_matched_text() -> None:
    matched = b"os.chmod(path, 0o755)"

    identity = identity_of(matched)

    assert re.fullmatch(r"sha256:[0-9a-f]{64}", identity)
    assert matched.decode() not in identity


def test_gitleaks_identity_digests_the_redacted_match() -> None:
    report = json.dumps([gitleaks_finding(line=3), gitleaks_finding(line=9)])

    findings = scan(gitleaks=report)

    assert [item.identity for item in findings] == [identity_of(b'key="REDACTED"')] * 2
    assert [item.line for item in findings] == [3, 9]


# --- check ------------------------------------------------------------------------------------


def test_check_findings_is_complete_when_every_finding_has_an_entry_and_every_entry_a_finding() -> (
    None
):
    assert check_findings(baseline_of(entry()), [finding()]).complete


def test_check_findings_lists_one_untriaged_finding() -> None:
    result = check_findings(baseline_of(entry(rule="a")), [finding(rule="a"), finding(rule="b")])

    assert [item.rule for item in result.untriaged] == ["b"]
    assert result.unmatched == ()
    assert not result.complete


def test_check_findings_lists_one_unmatched_entry() -> None:
    ours = [entry(path="core/tools/z.py"), entry(rule="b"), entry(rule="a")]

    result = check_findings(baseline_of(*ours), [])

    assert result.untriaged == ()
    assert [(item.path, item.rule) for item in result.unmatched] == [
        (SOURCE, "a"),
        (SOURCE, "b"),
        ("core/tools/z.py", "r"),
    ]


def test_check_findings_lists_both_kinds_in_one_result() -> None:
    result = check_findings(baseline_of(entry(rule="a")), [finding(rule="b")])

    assert [item.rule for item in result.untriaged] == ["b"]
    assert [item.rule for item in result.unmatched] == ["a"]


def test_is_full_commit_id_accepts_exactly_forty_lowercase_hex_characters() -> None:
    assert is_full_commit_id("0123456789abcdef" * 2 + "01234567")
    assert not is_full_commit_id("a" * 39)
    assert not is_full_commit_id("a" * 41)
    assert not is_full_commit_id("A" + "a" * 39)
    assert not is_full_commit_id("g" + "a" * 39)
    assert not is_full_commit_id("")


# --- reading the baseline ---------------------------------------------------------------------


def test_a_baseline_is_read_into_its_commit_versions_and_entries() -> None:
    read = baseline_from(baseline=baseline_text(entry_text(), entry_text(outcome="to-fix")))

    assert (read.commit, read.semgrep_version, read.gitleaks_version) == (
        COMMIT,
        "1.182.0",
        "8.30.1",
    )
    assert [item.outcome for item in read.entries] == [Outcome.ACCEPTED, Outcome.TO_FIX]
    assert read.entries[0].identity == IDENTITY


NAMED = f"{BASELINE}: "
COMMIT_REFUSED = "commit is missing, or is not a full commit id of 40 characters from 0-9 and a-f"
ENTRY_KEYS = "scanner, rule, path, identity, outcome and reason"


@pytest.mark.parametrize(
    ("text", "cause"),
    [
        pytest.param(
            baseline_text(entry_text(outcome="ignored")),
            NAMED + 'entry 1: outcome "ignored" is not one of not-a-weakness, accepted or to-fix',
            id="outcome-ignored",
        ),
        pytest.param(
            baseline_text(entry_text(reason="")),
            NAMED + "entry 1: reason is empty. Write one line saying why the outcome was chosen.",
            id="empty-reason",
        ),
        pytest.param(
            baseline_text(entry_text(reason="  \t ")),
            NAMED + "entry 1: reason is empty. Write one line saying why the outcome was chosen.",
            id="whitespace-reason",
        ),
        pytest.param(
            baseline_text(entry_text(reason="one\ntwo")),
            NAMED + "entry 1: reason runs over more than one line. Write it as one line.",
            id="two-line-reason",
        ),
        pytest.param(
            baseline_text(top='semgrep_version = "1"\ngitleaks_version = "2"\n'),
            NAMED + COMMIT_REFUSED,
            id="missing-commit",
        ),
        pytest.param(
            baseline_text(top=f'commit = "{COMMIT}"\ngitleaks_version = "2"\n'),
            NAMED + "semgrep_version is missing, empty or not a string in quotes. "
            "It names the version of the scanner the scan ran with.",
            id="missing-semgrep-version",
        ),
        pytest.param(
            baseline_text(
                top=f'commit = "{COMMIT}"\nsemgrep_version = "1"\ngitleaks_version = ""\n'
            ),
            NAMED + "gitleaks_version is missing, empty or not a string in quotes. "
            "It names the version of the scanner the scan ran with.",
            id="empty-gitleaks-version",
        ),
        pytest.param(
            baseline_text(top=f'commit = "{COMMIT}"\nsemgrep_version = "1"\n'),
            NAMED + "gitleaks_version is missing, empty or not a string in quotes. "
            "It names the version of the scanner the scan ran with.",
            id="missing-gitleaks-version",
        ),
        pytest.param(
            baseline_text(
                top='commit = "abc"\nsemgrep_version = "1"\ngitleaks_version = "2"\n'
            ),
            NAMED + COMMIT_REFUSED,
            id="short-commit",
        ),
        pytest.param(
            baseline_text(entry_text(matched="text")),
            NAMED + "entry 1 has a key the baseline does not use: matched. "
            f"An entry holds {ENTRY_KEYS}, and nothing else.",
            id="unknown-key",
        ),
        pytest.param(
            baseline_text(entry_text(scanner="trivy")),
            NAMED + 'entry 1: scanner is "trivy", and it must be semgrep or gitleaks',
            id="unknown-scanner",
        ),
        pytest.param(
            baseline_text(entry_text(path="src/a.py")),
            NAMED + 'entry 1: path "src/a.py" is not inside core/tools/. '
            "A path starts core/tools/ and has no .. part.",
            id="path-outside-core-tools",
        ),
        pytest.param(
            baseline_text(entry_text(path="core/tools/../x.py")),
            NAMED + 'entry 1: path "core/tools/../x.py" is not inside core/tools/. '
            "A path starts core/tools/ and has no .. part.",
            id="path-with-dotdot",
        ),
        pytest.param(
            baseline_text(entry_text(identity="sha256:XYZ")),
            NAMED + "entry 1: identity is not sha256: followed by 64 characters from 0-9 and a-f. "
            "The identify operation prints each finding's identity.",
            id="malformed-identity",
        ),
        pytest.param(
            baseline_text(entry_text(reason=5)),
            NAMED + "entry 1: reason is not a string in quotes",
            id="value-not-a-string",
        ),
        pytest.param(
            baseline_text(entry_text(identity=None)),
            NAMED + "entry 1 has no identity",
            id="missing-key",
        ),
        pytest.param(
            baseline_text(top='commit = "' + COMMIT + '"\nsemgrep_version = "1"\n'
                          'gitleaks_version = "2"\nfinding = 3\n'),
            NAMED + "finding is not a list of [[finding]] entries",
            id="finding-not-a-list",
        ),
    ],
)
def test_each_refusal_cause_of_the_baseline_is_one_named_cause(text: str, cause: str) -> None:
    causes = refusal(lambda: baseline_from(baseline=text))

    assert causes == (cause,)


def test_a_baseline_that_is_not_toml_is_one_cause_naming_the_file() -> None:
    causes = refusal(lambda: baseline_from(baseline="this is = = not toml"))

    assert len(causes) == 1
    assert causes[0].startswith(f"{BASELINE}: the baseline is not TOML: ")


def test_a_missing_baseline_file_is_one_cause_naming_it() -> None:
    causes = refusal(
        lambda: read_baseline(Path("/repo/none.toml"), files=FakeFileSystem(disk()))
    )

    assert len(causes) == 1
    assert causes[0].startswith("/repo/none.toml: the baseline could not be read: ")
    assert "\n" not in causes[0]


def test_an_entry_value_that_is_not_a_string_is_refused() -> None:
    causes = refusal(lambda: baseline_from(baseline=baseline_text(entry_text(reason=7))))

    assert causes == (f"{BASELINE}: entry 1: reason is not a string in quotes",)


def test_an_entry_missing_one_of_the_six_keys_is_refused() -> None:
    causes = refusal(lambda: baseline_from(baseline=baseline_text(entry_text(identity=None))))

    assert causes == (f"{BASELINE}: entry 1 has no identity",)


# --- reading the reports ----------------------------------------------------------------------

SCOPE = "Run the scan from the root of the clone, over core/tools."
CLONE = "The tree is the clone the scan was run from."


@pytest.mark.parametrize(
    ("named", "cause"),
    [
        pytest.param(
            {"semgrep": "{}"},
            f"{SEMGREP}: the Semgrep CE report has no results list, so it is not a Semgrep CE "
            "JSON report",
            id="semgrep-no-results-list",
        ),
        pytest.param(
            {"semgrep": json.dumps({"results": [without(semgrep_result(), "check_id")]})},
            f"{SEMGREP}: Semgrep CE finding 1 has no check_id",
            id="semgrep-missing-field",
        ),
        pytest.param(
            {"semgrep": semgrep_report({**semgrep_result(), "start": {"line": "1", "offset": 0}})},
            f"{SEMGREP}: Semgrep CE finding 1: start.line is not a whole number",
            id="semgrep-wrong-kind",
        ),
        pytest.param(
            {"semgrep": semgrep_report({**semgrep_result(), "end": {"offset": True}})},
            f"{SEMGREP}: Semgrep CE finding 1: end.offset is not a whole number",
            id="semgrep-offset-a-boolean",
        ),
        pytest.param(
            {"gitleaks": json.dumps([{**gitleaks_finding(), "StartLine": False}])},
            f"{GITLEAKS}: gitleaks finding 1: StartLine is not a whole number",
            id="gitleaks-line-a-boolean",
        ),
        pytest.param(
            {"gitleaks": "{}"},
            f"{GITLEAKS}: the gitleaks report is not a list of findings, so it is not a gitleaks "
            "JSON report",
            id="gitleaks-not-a-list",
        ),
        pytest.param(
            {"gitleaks": json.dumps([without(gitleaks_finding(), "File")])},
            f"{GITLEAKS}: gitleaks finding 1 has no File",
            id="gitleaks-missing-field",
        ),
        pytest.param(
            {"semgrep": semgrep_report(semgrep_result(path="/etc/a.py"))},
            f'{SEMGREP}: Semgrep CE finding 1: path "/etc/a.py" is not inside core/tools/. {SCOPE}',
            id="semgrep-absolute-path",
        ),
        pytest.param(
            {"gitleaks": json.dumps([gitleaks_finding(file="src/a.py")])},
            f'{GITLEAKS}: gitleaks finding 1: path "src/a.py" is not inside core/tools/. {SCOPE}',
            id="gitleaks-outside-core-tools",
        ),
        pytest.param(
            {"gitleaks": json.dumps([gitleaks_finding(file="core/tools/../a.py")])},
            f'{GITLEAKS}: gitleaks finding 1: path "core/tools/../a.py" is not inside '
            f"core/tools/. {SCOPE}",
            id="gitleaks-dotdot-path",
        ),
        pytest.param(
            {"semgrep": semgrep_report(semgrep_result(start=0, end=99))},
            f"{SEMGREP}: Semgrep CE finding 1: bytes 0 to 99 are not a span of {SOURCE} under "
            f"{TREE}, which is 6 bytes long. The tree is the clone the scan was run from, at "
            "the scanned commit.",
            id="offsets-past-the-file",
        ),
        pytest.param(
            {"semgrep": semgrep_report(semgrep_result(start=4, end=2))},
            f"{SEMGREP}: Semgrep CE finding 1: bytes 4 to 2 are not a span of {SOURCE} under "
            f"{TREE}, which is 6 bytes long. The tree is the clone the scan was run from, at "
            "the scanned commit.",
            id="start-past-end",
        ),
    ],
)
def test_each_refusal_cause_of_a_report_is_one_named_cause(named: dict, cause: str) -> None:
    assert refusal(lambda: scan(**named)) == (cause,)


@pytest.mark.parametrize(
    ("report", "kind"),
    [("this is not json", "Semgrep CE"), ("this is not json", "gitleaks")],
)
def test_a_report_that_is_not_json_is_one_cause_naming_it(report: str, kind: str) -> None:
    named = {"semgrep": report} if kind == "Semgrep CE" else {"gitleaks": report}
    path = SEMGREP if kind == "Semgrep CE" else GITLEAKS

    causes = refusal(lambda: scan(**named))

    assert len(causes) == 1
    assert causes[0].startswith(f"{path}: the {kind} report is not JSON: ")


def test_a_semgrep_finding_whose_file_is_missing_under_the_tree_is_one_cause() -> None:
    report = semgrep_report(semgrep_result(path="core/tools/missing.py"))

    causes = refusal(lambda: scan(semgrep=report))

    assert len(causes) == 1
    assert causes[0].startswith(
        f"{SEMGREP}: Semgrep CE finding 1: core/tools/missing.py could not be read under {TREE}: "
    )
    assert causes[0].endswith(f". {CLONE}")


def test_a_semgrep_result_whose_start_offset_is_past_its_end_offset_is_refused() -> None:
    causes = refusal(lambda: scan(semgrep=semgrep_report(semgrep_result(start=5, end=1))))

    assert len(causes) == 1
    assert "bytes 5 to 1 are not a span" in causes[0]


def test_a_gitleaks_secret_other_than_redacted_is_one_cause_naming_the_report() -> None:
    report = json.dumps(
        [gitleaks_finding(line=n, secret="not-redacted") for n in (1, 2, 3)]
    )

    causes = refusal(lambda: scan(gitleaks=report))

    assert causes == (
        f"{GITLEAKS}: a finding's Secret is not REDACTED, and the tool reads only a report made "
        "with gitleaks --redact. Make the report again with --redact.",
    )


def test_every_cause_across_the_inputs_is_gathered_in_one_raise() -> None:
    bad_baseline = baseline_text(entry_text(outcome="ignored", reason=""))

    baseline_causes = refusal(lambda: baseline_from(baseline=bad_baseline))
    report_causes = refusal(lambda: scan(semgrep="not json", gitleaks="{}"))

    assert len(baseline_causes) == 2
    assert [cause.split(": ")[0] for cause in report_causes] == [str(SEMGREP), str(GITLEAKS)]


def test_every_cause_within_the_two_reports_is_gathered_in_one_raise() -> None:
    # One line for each field a finding lacks, and every finding of both reports read before the
    # raise: the report's causes in its own order, the unredacted line once, after its findings.
    semgrep = semgrep_report(
        without(without(semgrep_result(), "check_id"), "path"),
        semgrep_result(path="src/a.py"),
    )
    gitleaks = json.dumps(
        [gitleaks_finding(secret="not-redacted"), without(gitleaks_finding(), "Match")]
    )

    causes = refusal(lambda: scan(semgrep=semgrep, gitleaks=gitleaks))

    assert causes == (
        f"{SEMGREP}: Semgrep CE finding 1 has no check_id",
        f"{SEMGREP}: Semgrep CE finding 1 has no path",
        f'{SEMGREP}: Semgrep CE finding 2: path "src/a.py" is not inside core/tools/. {SCOPE}',
        f"{GITLEAKS}: gitleaks finding 2 has no Match",
        f"{GITLEAKS}: a finding's Secret is not REDACTED, and the tool reads only a report made "
        "with gitleaks --redact. Make the report again with --redact.",
    )


# --- writing nothing --------------------------------------------------------------------------


def test_reading_and_judging_write_nothing() -> None:
    files = disk(
        baseline=baseline_text(entry_text()),
        semgrep=semgrep_report(semgrep_result()),
        gitleaks=json.dumps([gitleaks_finding()]),
    )
    port = create_autospec(FileSystem, spec_set=True, instance=True)
    port.read.side_effect = lambda path: files[path]

    baseline = read_baseline(BASELINE, files=port)
    findings = read_scan(semgrep_report=SEMGREP, gitleaks_report=GITLEAKS, tree=TREE, files=port)
    split_findings(baseline, findings)
    check_findings(baseline, findings)

    assert port.mock_calls
    assert {call[0] for call in port.mock_calls} == {"read"}
