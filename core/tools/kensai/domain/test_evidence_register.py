"""Tests of gathering one commit's security reports and rendering the register."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from datetime import date
from pathlib import Path
from unittest.mock import call, create_autospec

import pytest

from kensai.domain.acceptance_record import ACCEPTANCE_HOME
from kensai.domain.evidence_register import (
    REPORT_NAME,
    GatheredReport,
    Unreadable,
    gather_acceptance_records,
    gather_reports,
    judged_date,
    render_register,
)
from kensai.domain.left_for_the_pm import (
    GatheredRecord,
    LeftLine,
    UnreadableRecord,
)
from kensai.domain.report_evidence import Check
from kensai.domain.ssdf_catalogue import Catalogue, Control, Evidence
from kensai.ports.git import Git, GitError, TreeEntry

TOP = Path("/r")
JUDGED = date(2026, 12, 3)
NEW_PART = (
    "## Left for the PM\n"
    "\n"
    "Judged on: 2026-12-03 — the committer date of the commit read, in UTC\n"
    "Lines: 0 left, 0 accepted, 0 lapsed, 0 not accepted\n"
    "Acceptance records: 0 read, 0 not taken\n"
    "\n"
    "none\n"
    "\n"
    "## Acceptance records not taken\n"
    "\n"
    "none\n"
)
COMMIT = "0123456789abcdef0123456789abcdef01234567"

GITLEAKS_REPORT = "# Security report\n\n## Scanners\n\n- gitleaks: 8.30.1 — found nothing\n"
NOTHING_REPORT = "# Security report\n"


def git_holding(files: Mapping[str, tuple[str, bytes]]):
    """A checked `Git` mock whose commit holds `files`: path to mode and content."""
    git = create_autospec(Git, spec_set=True, instance=True)
    git.tree_listing.return_value = {
        path: TreeEntry(mode, f"id of {path}") for path, (mode, _) in files.items()
    }
    contents = {f"id of {path}": content for path, (_, content) in files.items()}
    git.blob_bytes.side_effect = lambda repo, object_id: contents[object_id]
    return git


def report_file(text: str = GITLEAKS_REPORT, mode: str = "100644") -> tuple[str, bytes]:
    return mode, text.encode()


def evidence(check: Check) -> Evidence:
    return Evidence(check, f"what {check.value} writes", "words", "task statement")


def catalogue(*controls: tuple[str, str, tuple[Check, ...]]) -> Catalogue:
    return Catalogue(
        "NIST SP 800-218",
        "Version 1.1",
        tuple(
            Control(identifier, title, tuple(evidence(check) for check in checks))
            for identifier, title, checks in controls
        ),
    )


AUDITS = catalogue(("PW.4.4", "Verify parts", (Check.DEPENDENCY_AUDIT, Check.OSV_SCANNER)))
TWO_CONTROLS = catalogue(
    ("PW.4.4", "Verify parts", (Check.DEPENDENCY_AUDIT, Check.OSV_SCANNER)),
    ("PW.7.2", "Review code", (Check.GITLEAKS,)),
)


def gathered(path: str, *checks: Check, unreadable: Unreadable | None = None) -> GatheredReport:
    return GatheredReport(path, frozenset(checks), unreadable)


def rendered(
    chosen: Catalogue,
    reports: Sequence[GatheredReport],
    records: Sequence[GatheredRecord] = (),
) -> str:
    return render_register(COMMIT, chosen, reports, records=list(records), judged_on=JUDGED)


def block(register: str, heading: str) -> list[str]:
    """The `- ` and `none` lines of the block headed `## <heading>`."""
    body = register.split(f"## {heading}\n", 1)[1].split("\n## ", 1)[0]
    return [line for line in body.split("\n") if line == "none" or line.startswith("- ")]


# --- gathering ---------------------------------------------------------------------------------


def test_only_an_entry_named_exactly_security_report_is_read():
    git = git_holding(
        {
            "a/b/c/security-report.md": report_file(),
            "security-report.md": report_file(NOTHING_REPORT, "100755"),
            "x/Security-Report.md": report_file(),
            "x/xsecurity-report.md": report_file(),
            "security-report.md/notes.md": report_file(),
        }
    )

    reports = gather_reports(TOP, COMMIT, git=git)

    assert REPORT_NAME == "security-report.md"
    assert reports == [
        gathered("a/b/c/security-report.md", Check.GITLEAKS),
        gathered("security-report.md"),
    ]
    assert git.mock_calls == [
        call.tree_listing(TOP, COMMIT),
        call.blob_bytes(TOP, "id of a/b/c/security-report.md"),
        call.blob_bytes(TOP, "id of security-report.md"),
    ]


def test_a_symbolic_link_and_a_submodule_are_named_and_never_read():
    git = git_holding(
        {
            "a/security-report.md": ("120000", b""),
            "b/security-report.md": ("160000", b""),
        }
    )

    reports = gather_reports(TOP, COMMIT, git=git)

    assert reports == [
        gathered("a/security-report.md", unreadable=Unreadable.SYMBOLIC_LINK),
        gathered("b/security-report.md", unreadable=Unreadable.SUBMODULE),
    ]
    git.blob_bytes.assert_not_called()


def test_a_non_utf8_report_is_unreadable_and_listed_under_no_control():
    content = b"\xff\xfe\n## Scanners\n\n- gitleaks: 8.30.1 \xe2\x80\x94 found nothing\n"
    git = git_holding({"a/security-report.md": ("100644", content)})

    reports = gather_reports(TOP, COMMIT, git=git)

    assert reports == [gathered("a/security-report.md", unreadable=Unreadable.NOT_UTF8)]
    register = rendered(TWO_CONTROLS, reports)
    assert block(register, "PW.4.4 — Verify parts") == ["none"]
    assert block(register, "PW.7.2 — Review code") == ["none"]


def test_an_unknown_mode_raises_value_error():
    git = git_holding({"a/security-report.md": ("040000", b"")})

    with pytest.raises(ValueError, match="040000"):
        gather_reports(TOP, COMMIT, git=git)


def test_reports_are_ordered_by_path_bytes():
    # As code points the surrogate (U+DCF0) sorts before U+FFFD; as bytes 0xf0 sorts after 0xef.
    surrogate = b"c\xf0/security-report.md".decode("utf-8", "surrogateescape")
    replacement = "c�/security-report.md"
    paths = ["b/security-report.md", surrogate, replacement, "a/security-report.md"]
    git = git_holding({path: report_file() for path in paths})

    reports = gather_reports(TOP, COMMIT, git=git)

    assert [report.path for report in reports] == [
        "a/security-report.md",
        "b/security-report.md",
        replacement,
        surrogate,
    ]


# --- rendering ---------------------------------------------------------------------------------


def test_the_unreadable_reasons_are_the_three_the_register_words():
    assert [reason.value for reason in Unreadable] == [
        "not UTF-8 text",
        "a symbolic link",
        "a submodule",
    ]


def test_a_register_with_one_listed_report_is_exactly_the_shape():
    register = rendered(TWO_CONTROLS, [gathered("a/security-report.md", Check.GITLEAKS)])

    assert register == (
        "# Security evidence register — NIST SSDF\n"
        "\n"
        f"Commit read: `{COMMIT}`\n"
        "Catalogue: NIST SP 800-218, Version 1.1\n"
        "Reports: 1 tracked, 0 could not be read\n"
        "\n"
        "## PW.4.4 — Verify parts\n"
        "\n"
        "Evidence: dependency audit — what dependency audit writes\n"
        "Evidence: osv-scanner — what osv-scanner writes\n"
        "\n"
        "none\n"
        "\n"
        "## PW.7.2 — Review code\n"
        "\n"
        "Evidence: gitleaks — what gitleaks writes\n"
        "\n"
        "- `a/security-report.md` — gitleaks\n"
        "\n"
        "## Reports that could not be read\n"
        "\n"
        "none\n"
        "\n" + NEW_PART
    )


def test_a_report_holding_the_evidence_is_listed_and_one_without_is_not():
    git = git_holding(
        {
            "a/security-report.md": report_file(),
            "b/security-report.md": report_file(NOTHING_REPORT),
        }
    )

    register = rendered(TWO_CONTROLS, gather_reports(TOP, COMMIT, git=git))

    assert block(register, "PW.7.2 — Review code") == ["- `a/security-report.md` — gitleaks"]
    assert "b/security-report.md" not in register
    assert "Reports: 2 tracked, 0 could not be read\n" in register


def test_a_control_with_no_report_says_none():
    register = rendered(TWO_CONTROLS, [gathered("a/security-report.md", Check.OSV_SCANNER)])

    assert "Evidence: gitleaks — what gitleaks writes\n\nnone\n" in register


@pytest.mark.parametrize(
    "order",
    [
        (Check.DEPENDENCY_AUDIT, Check.OSV_SCANNER),
        (Check.OSV_SCANNER, Check.DEPENDENCY_AUDIT),
    ],
)
def test_two_checks_of_one_control_give_one_line_in_catalogue_order(order):
    report = gathered("a/security-report.md", Check.DEPENDENCY_AUDIT, Check.OSV_SCANNER)

    register = rendered(catalogue(("PW.4.4", "Verify parts", order)), [report])

    checks = ", ".join(check.value for check in order)
    assert block(register, "PW.4.4 — Verify parts") == [f"- `a/security-report.md` — {checks}"]


def test_a_check_a_control_does_not_name_is_not_written_beside_the_report():
    report = gathered("a/security-report.md", Check.OSV_SCANNER, Check.GITLEAKS)

    register = rendered(TWO_CONTROLS, [report])

    assert block(register, "PW.4.4 — Verify parts") == ["- `a/security-report.md` — osv-scanner"]
    assert block(register, "PW.7.2 — Review code") == ["- `a/security-report.md` — gitleaks"]


def test_reports_differing_only_in_verdict_are_listed_alike():
    text = "# Security report\n\nSecurity: {}\n\n## Scanners\n\n- gitleaks: 8 — found nothing\n"
    git = git_holding(
        {
            "a/security-report.md": report_file(text.format("clean")),
            "b/security-report.md": report_file(text.format("stopped")),
        }
    )

    register = rendered(TWO_CONTROLS, gather_reports(TOP, COMMIT, git=git))

    assert block(register, "PW.7.2 — Review code") == [
        "- `a/security-report.md` — gitleaks",
        "- `b/security-report.md` — gitleaks",
    ]


def test_no_report_gives_zero_counts_and_none_everywhere():
    register = rendered(TWO_CONTROLS, [])

    assert "Reports: 0 tracked, 0 could not be read\n" in register
    assert block(register, "PW.4.4 — Verify parts") == ["none"]
    assert block(register, "PW.7.2 — Review code") == ["none"]
    assert block(register, "Reports that could not be read") == ["none"]


def test_an_unreadable_report_is_counted_and_listed_with_its_reason():
    report = gathered("a/security-report.md", unreadable=Unreadable.SUBMODULE)

    register = rendered(AUDITS, [report])

    assert "Reports: 1 tracked, 1 could not be read\n" in register
    assert register.endswith(
        "## Reports that could not be read\n\n- `a/security-report.md` — a submodule\n\n"
        + NEW_PART
    )


@pytest.mark.parametrize(
    "reports",
    [
        [],
        [gathered("a/security-report.md", Check.OSV_SCANNER)],
        [gathered("a/security-report.md", unreadable=Unreadable.NOT_UTF8)],
    ],
    ids=["none", "listed", "unreadable"],
)
def test_the_register_ends_in_exactly_one_newline(reports):
    register = rendered(AUDITS, reports)

    assert register.endswith("\n")
    assert not register.endswith("\n\n")
    assert "\n\n\n" not in register


def test_non_utf8_bytes_and_line_breaks_in_a_path_print_as_replacement_characters():
    listed = b"a\xff\xfe\n- b\r/security-report.md".decode("utf-8", "surrogateescape")
    unread = b"z\xff\n/security-report.md".decode("utf-8", "surrogateescape")
    reports = [
        gathered(listed, Check.OSV_SCANNER),
        gathered(unread, unreadable=Unreadable.SYMBOLIC_LINK),
    ]

    register = rendered(AUDITS, reports)

    register.encode("utf-8")
    assert block(register, "PW.4.4 — Verify parts") == [
        "- `a���- b�/security-report.md` — osv-scanner"
    ]
    assert block(register, "Reports that could not be read") == [
        "- `z��/security-report.md` — a symbolic link"
    ]
    assert "\r" not in register


# --- left lines, records and the judged date -----------------------------------------------------

LEAVING = b"# Security report\n\n## Left for the PM\n\n- an audit did not run\n"
RECORD = (
    b"who: A Person\nwhen: 2026-12-01\nuntil: 2027-01-01\n"
    b"report: p/security-report.md\nline: 5\n"
)


def test_a_readable_report_carries_its_left_lines_and_an_unreadable_one_none():
    git = git_holding(
        {
            "a/security-report.md": ("100644", LEAVING),
            "b/security-report.md": ("100644", b"\xff" + LEAVING),
            "c/security-report.md": ("120000", LEAVING),
        }
    )

    reports = gather_reports(TOP, COMMIT, git=git)

    assert [report.left_lines for report in reports] == [
        (LeftLine(5, "- an audit did not run"),),
        (),
        (),
    ]


def test_only_entries_under_the_records_home_are_records_ordered_by_path_bytes():
    surrogate = b"c\xf0".decode("utf-8", "surrogateescape")
    inside = [f"{ACCEPTANCE_HOME}/{name}" for name in ("b", surrogate, "c\uffee", "a/deep")]
    outside = [ACCEPTANCE_HOME, f"{ACCEPTANCE_HOME}x/a", f"x/{ACCEPTANCE_HOME}/a", "system/a"]
    git = git_holding({path: ("100755", RECORD) for path in inside + outside})

    records = gather_acceptance_records(TOP, COMMIT, git=git)

    assert [record.path for record in records] == [
        f"{ACCEPTANCE_HOME}/{name}" for name in ("a/deep", "b", "c\uffee", surrogate)
    ]
    assert all(record.judgement.record.line == 5 for record in records)
    assert git.blob_bytes.call_count == len(inside)
    assert git.mock_calls[0] == call.tree_listing(TOP, COMMIT)


def test_a_linked_and_a_submodule_record_read_no_blob():
    git = git_holding(
        {f"{ACCEPTANCE_HOME}/a": ("120000", b""), f"{ACCEPTANCE_HOME}/b": ("160000", b"")}
    )

    records = gather_acceptance_records(TOP, COMMIT, git=git)

    assert records == [
        GatheredRecord(f"{ACCEPTANCE_HOME}/a", None, UnreadableRecord.SYMBOLIC_LINK),
        GatheredRecord(f"{ACCEPTANCE_HOME}/b", None, UnreadableRecord.SUBMODULE),
    ]
    git.blob_bytes.assert_not_called()
    assert UnreadableRecord.SYMBOLIC_LINK.value == Unreadable.SYMBOLIC_LINK.value
    assert UnreadableRecord.SUBMODULE.value == Unreadable.SUBMODULE.value


def test_a_record_entry_of_an_unknown_mode_raises_value_error():
    git = git_holding({f"{ACCEPTANCE_HOME}/a": ("040000", b"")})

    with pytest.raises(ValueError, match="040000"):
        gather_acceptance_records(TOP, COMMIT, git=git)


def test_the_judged_date_is_the_committer_date_in_utc():
    git = create_autospec(Git, spec_set=True, instance=True)
    git.log.return_value = ["1798767000"]

    assert judged_date(TOP, COMMIT, git=git) == date(2027, 1, 1)
    assert git.mock_calls == [call.log(TOP, f"{COMMIT}^!", format="%ct")]


def test_git_failing_on_the_date_is_not_swallowed():
    git = create_autospec(Git, spec_set=True, instance=True)
    git.log.side_effect = GitError(128, "fatal")

    with pytest.raises(GitError):
        judged_date(TOP, COMMIT, git=git)


def test_the_new_part_follows_the_base_register_after_one_blank_line():
    report = GatheredReport(
        "p/security-report.md", frozenset(), None, (LeftLine(5, "- left"),)
    )
    record = GatheredRecord(f"{ACCEPTANCE_HOME}/r", None, UnreadableRecord.SUBMODULE)

    register = rendered(AUDITS, [report], [record])

    base, new_part = register.split("\n\n## Left for the PM\n\n")
    assert base.endswith("## Reports that could not be read\n\nnone")
    assert new_part == (
        "Judged on: 2026-12-03 — the committer date of the commit read, in UTC\n"
        "Lines: 1 left, 0 accepted, 0 lapsed, 1 not accepted\n"
        "Acceptance records: 1 read, 1 not taken\n\n"
        "- `p/security-report.md` line 5 — not accepted\n"
        "  > - left\n\n"
        "## Acceptance records not taken\n\n"
        f"- `{ACCEPTANCE_HOME}/r` — a submodule\n"
    )
