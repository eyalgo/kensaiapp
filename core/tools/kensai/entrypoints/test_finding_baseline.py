"""Layer 1 — the finding-baseline command: what it writes on each stream, and its status.

`run` is handed a `FakeFileSystem`, in-memory streams and a fixed `cwd`. Each published line is
written out here in full, so a reworded one fails.
"""

from __future__ import annotations

import io
import json
import re
from pathlib import Path

import pytest

from kensai.domain.finding_baseline import identity_of
from kensai.entrypoints.finding_baseline import run
from testing.fakes.filesystem import FakeFileSystem

CWD = Path("/work")
BASELINE = Path("/repo/baseline.toml")
SEMGREP = Path("/scan/semgrep.json")
GITLEAKS = Path("/scan/gitleaks.json")
TREE = Path("/scan/tree")
COMMIT = "a" * 40
OTHER = "b" * 40
A = "core/tools/a.py"
B = "core/tools/b.py"
SPAN = identity_of(b"abc")


def entry_text(scanner: str, rule: str, path: str, identity: str, outcome: str = "accepted") -> str:
    return (
        "[[finding]]\n"
        f'scanner = "{scanner}"\nrule = "{rule}"\npath = "{path}"\nidentity = "{identity}"\n'
        f'outcome = "{outcome}"\nreason = "a reason of its own"\n'
    )


def baseline_text(*entries: str) -> str:
    head = f'commit = "{COMMIT}"\nsemgrep_version = "1.182.0"\ngitleaks_version = "8.30.1"\n\n'
    return head + "\n".join(entries)


def semgrep_json(*lines: int) -> str:
    results = [
        {
            "check_id": "s.rule",
            "path": A,
            "start": {"line": line, "offset": 0},
            "end": {"offset": 3},
        }
        for line in lines
    ]
    return json.dumps({"results": results, "errors": []})


def gitleaks_item(rule: str, file: str, line: int, match: str, secret: str = "REDACTED") -> dict:
    return {"RuleID": rule, "File": file, "StartLine": line, "Match": match, "Secret": secret}


def gitleaks_json(*items: dict) -> str:
    return json.dumps(list(items))


def seeded(baseline: str, semgrep: str = semgrep_json(), gitleaks: str = "[]") -> dict[Path, str]:
    return {BASELINE: baseline, SEMGREP: semgrep, GITLEAKS: gitleaks, TREE / A: "abcdef"}


def invoke(argv: list[str], files: dict[Path, str]) -> tuple[int, str, str]:
    out, err = io.StringIO(), io.StringIO()
    status = run(argv, files=FakeFileSystem(files), cwd=CWD, stdout=out, stderr=err)
    return status, out.getvalue(), err.getvalue()


def inputs(command: str, *extra: str) -> list[str]:
    return [
        command,
        "--baseline", str(BASELINE),
        "--semgrep", str(SEMGREP),
        "--gitleaks", str(GITLEAKS),
        "--tree", str(TREE),
        *extra,
    ]  # fmt: skip


HELD_AND_NEW = seeded(
    baseline_text(
        entry_text("semgrep", "s.rule", A, SPAN),
        entry_text("gitleaks", "r", B, identity_of(b"held")),
    ),
    semgrep=semgrep_json(3),
    gitleaks=gitleaks_json(
        gitleaks_item("r", B, 7, "held"),
        gitleaks_item("other", B, 2, "fresh"),
    ),
)


def test_split_prints_held_then_new_with_exit_one_when_something_is_new() -> None:
    status, out, err = invoke(inputs("split"), HELD_AND_NEW)

    assert out == (
        "held: 2\n"
        f"semgrep s.rule {A}:3\n"
        f"gitleaks r {B}:7\n"
        "new: 1\n"
        f"gitleaks other {B}:2\n"
    )
    assert (status, err) == (1, "")


def test_split_ends_at_new_zero_with_status_zero_when_nothing_is_new() -> None:
    files = seeded(baseline_text(entry_text("semgrep", "s.rule", A, SPAN)), semgrep_json(4))

    status, out, err = invoke(inputs("split"), files)

    assert out == f"held: 1\nsemgrep s.rule {A}:4\nnew: 0\n"
    assert (status, err) == (0, "")


def test_a_group_with_no_finding_prints_its_header_with_zero() -> None:
    files = seeded(baseline_text(), semgrep_json(5))

    status, out, _ = invoke(inputs("split"), files)

    assert out == f"held: 0\nnew: 1\nsemgrep s.rule {A}:5\n"
    assert status == 1


def test_check_prints_the_complete_line_with_the_full_commit_id() -> None:
    items = [gitleaks_item("r", B, line, f"match {line}") for line in range(1, 31)]
    entries = [
        entry_text("gitleaks", "r", B, identity_of(f"match {line}".encode()))
        for line in range(1, 31)
    ]
    files = seeded(baseline_text(*entries), gitleaks=gitleaks_json(*items))

    status, out, err = invoke(inputs("check", "--commit", COMMIT), files | {TREE / A: "abcdef"})

    assert out == f"complete: 30 findings at {COMMIT}, each with an outcome\n"
    assert (status, err) == (0, "")


def test_check_refuses_a_baseline_that_leaves_a_finding_without_an_entry() -> None:
    files = seeded(baseline_text(), gitleaks=gitleaks_json(gitleaks_item("r", B, 2, "fresh")))

    status, out, err = invoke(inputs("check", "--commit", COMMIT), files)

    assert err == f"untriaged: gitleaks r {B}:2\n"
    assert (status, out) == (1, "")


def test_check_lists_an_entry_no_finding_matches() -> None:
    files = seeded(baseline_text(entry_text("gitleaks", "r", B, identity_of(b"gone"))))

    status, out, err = invoke(inputs("check", "--commit", COMMIT), files)

    assert err == f"no finding: gitleaks r {B}\n"
    assert (status, out) == (1, "")


def test_check_lists_both_kinds_in_one_run_untriaged_first_each_sorted() -> None:
    files = seeded(
        baseline_text(
            entry_text("gitleaks", "r", "core/tools/z.py", identity_of(b"gone")),
            entry_text("gitleaks", "r", B, identity_of(b"gone")),
        ),
        gitleaks=gitleaks_json(
            gitleaks_item("r", B, 9, "fresh"), gitleaks_item("r", A, 4, "fresh")
        ),
    )

    status, out, err = invoke(inputs("check", "--commit", COMMIT), files)

    assert err == (
        f"untriaged: gitleaks r {A}:4\n"
        f"untriaged: gitleaks r {B}:9\n"
        f"no finding: gitleaks r {B}\n"
        "no finding: gitleaks r core/tools/z.py\n"
    )
    assert (status, out) == (1, "")


@pytest.mark.parametrize("argv", [inputs("split"), inputs("check", "--commit", COMMIT)])
def test_an_outcome_of_ignored_is_refused_by_split_and_by_check(argv: list[str]) -> None:
    files = seeded(baseline_text(entry_text("semgrep", "s.rule", A, SPAN, outcome="ignored")))

    status, out, err = invoke(argv, files)

    assert err == (
        f'refused: {BASELINE}: entry 1: outcome "ignored" is not one of '
        "not-a-weakness, accepted or to-fix\n"
    )
    assert (status, out) == (2, "")


def test_check_refuses_a_commit_other_than_the_baselines() -> None:
    status, out, err = invoke(inputs("check", "--commit", OTHER), seeded(baseline_text()))

    assert err == (
        f"refused: the commit given, {OTHER}, is not the commit {BASELINE} names, {COMMIT}. "
        "Check the baseline against a scan of the commit it names.\n"
    )
    assert (status, out) == (2, "")


def test_check_refuses_a_commit_that_is_not_forty_characters_with_that_cause_alone() -> None:
    status, out, err = invoke(inputs("check", "--commit", "abc"), seeded(baseline_text()))

    assert err == (
        'refused: the commit given, "abc", is not a full commit id of 40 characters from 0-9 '
        "and a-f\n"
    )
    assert (status, out) == (2, "")


def test_check_gives_the_commit_mismatch_beside_another_refusal_of_the_baseline() -> None:
    # The baseline names a full id and is refused for an entry; the commit given is another full id.
    # Every cause of the run is gathered, so the mismatch is its own line after the entry's.
    files = seeded(baseline_text(entry_text("semgrep", "s.rule", A, SPAN, outcome="ignored")))

    status, out, err = invoke(inputs("check", "--commit", OTHER), files)

    assert err == (
        f'refused: {BASELINE}: entry 1: outcome "ignored" is not one of '
        "not-a-weakness, accepted or to-fix\n"
        f"refused: the commit given, {OTHER}, is not the commit {BASELINE} names, {COMMIT}. "
        "Check the baseline against a scan of the commit it names.\n"
    )
    assert (status, out) == (2, "")


def test_check_gives_no_mismatch_line_when_the_baseline_names_no_full_commit() -> None:
    files = seeded(
        'commit = "abc"\nsemgrep_version = "1.182.0"\ngitleaks_version = "8.30.1"\n'
    )

    status, out, err = invoke(inputs("check", "--commit", OTHER), files)

    assert err == (
        f"refused: {BASELINE}: commit is missing, or is not a full commit id of 40 characters "
        "from 0-9 and a-f\n"
    )
    assert (status, out) == (2, "")


def test_an_unredacted_gitleaks_report_is_refused_naming_the_report() -> None:
    files = seeded(
        baseline_text(),
        gitleaks=gitleaks_json(gitleaks_item("r", B, 1, "m", secret="not-redacted")),
    )

    status, out, err = invoke(inputs("split"), files)

    assert err == (
        f"refused: {GITLEAKS}: a finding's Secret is not REDACTED, and the tool reads only a "
        "report made with gitleaks --redact. Make the report again with --redact.\n"
    )
    assert (status, out) == (2, "")


@pytest.mark.parametrize("file", ["/etc/x.py", "src/x.py"])
def test_a_finding_path_outside_core_tools_is_refused(file: str) -> None:
    files = seeded(baseline_text(), gitleaks=gitleaks_json(gitleaks_item("r", file, 1, "m")))

    status, out, err = invoke(inputs("split"), files)

    assert err == (
        f'refused: {GITLEAKS}: gitleaks finding 1: path "{file}" is not inside core/tools/. '
        "Run the scan from the root of the clone, over core/tools.\n"
    )
    assert (status, out) == (2, "")


def test_several_causes_at_once_give_one_refused_line_each() -> None:
    files = seeded(
        baseline_text(entry_text("semgrep", "s.rule", A, SPAN, outcome="ignored")),
        gitleaks=gitleaks_json(gitleaks_item("r", B, 1, "m", secret="not-redacted")),
    )

    status, out, err = invoke(inputs("check", "--commit", "abc"), files)

    lines = err.splitlines()
    assert [line.split(": ")[0] for line in lines] == ["refused"] * 3
    assert lines[0].startswith(f"refused: {BASELINE}: entry 1: outcome")
    assert lines[1].startswith(f"refused: {GITLEAKS}: a finding's Secret")
    assert lines[2].startswith('refused: the commit given, "abc"')
    assert (status, out) == (2, "")


def test_identify_prints_each_finding_with_its_identity_in_order() -> None:
    argv = ["identify", "--semgrep", str(SEMGREP), "--gitleaks", str(GITLEAKS)]

    status, out, err = invoke([*argv, "--tree", str(TREE)], HELD_AND_NEW)

    assert out == (
        f"semgrep s.rule {A}:3 {SPAN}\n"
        f"gitleaks other {B}:2 {identity_of(b'fresh')}\n"
        f"gitleaks r {B}:7 {identity_of(b'held')}\n"
    )
    assert (status, err) == (0, "")


def test_relative_paths_are_read_from_cwd() -> None:
    relative = {
        CWD / "base.toml": HELD_AND_NEW[BASELINE],
        CWD / "s.json": HELD_AND_NEW[SEMGREP],
        CWD / "g.json": HELD_AND_NEW[GITLEAKS],
        CWD / "clone" / A: "abcdef",
    }
    argv = ["split", "--baseline", "base.toml", "--semgrep", "s.json", "--gitleaks", "g.json"]

    given_relative = invoke([*argv, "--tree", "clone"], relative)
    given_absolute = invoke(inputs("split"), HELD_AND_NEW)

    assert given_relative == given_absolute


@pytest.mark.parametrize(
    "argv",
    [["split", "--baseline", str(BASELINE)], ["merge"], []],
    ids=["missing-option", "unknown-operation", "no-operation"],
)
def test_an_unreadable_command_line_returns_two_with_nothing_on_stdout(argv: list[str]) -> None:
    status, out, err = invoke(argv, HELD_AND_NEW)

    assert (status, out) == (2, "")
    assert re.fullmatch(
        r"refused: the command line could not be read: [^\n]+\. "
        r"The help, printed by --help, says how the tool is used\.\n",
        err,
    )


def squashed(text: str) -> str:
    return " ".join(text.split())


def test_help_prints_the_help_on_stdout_and_returns_zero(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("COLUMNS", "10000")
    status, out, err = invoke(["--help"], {})

    assert (status, err) == (0, "")
    help_text = squashed(out)
    assert squashed(
        "Split the findings of a Semgrep CE and gitleaks scan of core/tools into those a baseline "
        "already holds and those it does not, and check that a baseline gives every finding of "
        "its scan an outcome. A scan is three things: the JSON report semgrep scan wrote over "
        "core/tools, the JSON report gitleaks dir wrote over core/tools with --redact, and the "
        "folder both were run from, which is the root of a clone checked out at the scanned "
        "commit. The tool reads its inputs and changes no file. A finding is triaged by editing "
        "the baseline, and the head of the baseline says what an entry holds and what each "
        "outcome means. An input the tool cannot use stops the run with exit 2, nothing on "
        "standard output, and one line on standard error, beginning refused:, for each cause."
    ) in help_text
    for summary in (
        "print which findings of a scan the baseline holds and which are new, and exit 1 when "
        "one is new",
        "check that the baseline has an entry for every finding of a scan of its commit and no "
        "other entry, and exit 1 when it does not",
        "print each finding of a scan with the identity an entry for it carries",
    ):
        assert summary in help_text


@pytest.mark.parametrize(
    ("operation", "description"),
    [
        (
            "split",
            "Print the findings of a scan in two groups. Under held: are the findings the "
            "baseline has an entry for. Under new: are the findings it has none for. A finding "
            "matches an entry when the scanner, the rule id, the file and the text the finding "
            "covers are all the same, whatever line the finding sits on. Where the scan holds "
            "more copies of one finding than the baseline has entries for it, the extra copies "
            "are new. The tool exits 0 when no finding is new, and 1 when one or more are.",
        ),
        (
            "check",
            "Check the baseline against a scan of the commit it names. When every finding of the "
            "scan has an entry and every entry has a finding, the tool prints one line saying so "
            "and exits 0. Otherwise it prints, on standard error, an untriaged: line for each "
            "finding with no entry and a no finding: line for each entry with no finding, and "
            "exits 1. An untriaged finding needs an entry with an outcome and a reason. An entry "
            "with no finding is removed.",
        ),
        (
            "identify",
            "Print one line for each finding of a scan: its scanner, its rule id, its file and "
            "line, and then its identity. The identity is the value an entry for that finding "
            "carries. It is sha256: followed by a digest of the text the finding covers, and it "
            "holds none of that text. The tool exits 0.",
        ),
    ],
)
def test_each_operation_help_prints_its_description_and_option_words(
    operation: str, description: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("COLUMNS", "10000")

    status, out, err = invoke([operation, "--help"], {})

    assert (status, err) == (0, "")
    help_text = squashed(out)
    assert squashed(description) in help_text
    assert (
        "the JSON report semgrep scan wrote for the scan: absolute, or from the folder the tool "
        "is run in"
    ) in help_text
    assert (
        "the JSON report gitleaks dir wrote for the scan, made with --redact: absolute, or from "
        "the folder the tool is run in"
    ) in help_text
    assert (
        "the folder the scan was run from, which is the root of a clone checked out at the "
        "scanned commit: absolute, or from the folder the tool is run in"
    ) in help_text
    assert ("--baseline" in help_text) == (operation != "identify")
    assert ("the commit the scan was made at, as its full 40-character id" in help_text) == (
        operation == "check"
    )
    if operation != "identify":
        assert (
            "the baseline file: absolute, or from the folder the tool is run in" in help_text
        )
