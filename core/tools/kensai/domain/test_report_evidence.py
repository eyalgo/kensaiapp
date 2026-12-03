"""Tests of the evidence rule over one security report's text."""

from __future__ import annotations

from typing import NamedTuple

import pytest

from kensai.domain.report_evidence import Check, evidenced_checks

SUMMARY = "Found no known vulnerabilities and no adverse project statuses in 10 packages"


def scanners(*lines: str) -> str:
    return "\n".join(["# Security report", "", "## Scanners", "", *lines, ""])


def audit(*lines: str) -> str:
    return "\n".join(["# Security report", "", "## Dependency audit", "", *lines, ""])


def section(heading: str, *lines: str) -> str:
    return "\n".join([f"## {heading}", "", *lines, ""])


GITLEAKS_CLEAN = "- gitleaks: 8.30.1 — found nothing"
SEMGREP_CLEAN = "- Semgrep CE: 1.182.0 — found nothing"
OSV_CLEAN = "- osv-scanner: 2.7.0 — found nothing"


def test_check_has_exactly_the_four_named_values():
    assert [check.value for check in Check] == [
        "dependency audit",
        "osv-scanner",
        "Semgrep CE",
        "gitleaks",
    ]


def test_found_nothing_on_a_scanner_line_is_evidence():
    assert evidenced_checks(scanners(GITLEAKS_CLEAN)) == {Check.GITLEAKS}


def test_findings_and_counted_is_evidence():
    report = scanners("- Semgrep CE: 1.182.0 — 17 findings, 0 counted")

    assert evidenced_checks(report) == {Check.SEMGREP}


def test_a_version_with_a_parenthesised_library_is_evidence():
    report = scanners("- osv-scanner: 2.7.0 (osv-scalibr 0.4.1) — found nothing")

    assert evidenced_checks(report) == {Check.OSV_SCANNER}


def test_text_after_the_result_is_allowed():
    report = scanners("- gitleaks: 8.30.1 — 2 findings, 1 counted — see below")

    assert evidenced_checks(report) == {Check.GITLEAKS}


@pytest.mark.parametrize(
    "line",
    [
        "- gitleaks:  — found nothing",
        "- gitleaks: 8.30.1 — a note — found nothing",
        "- gitleaks: 8.30.1 — Found nothing",
        "- Gitleaks: 8.30.1 — found nothing",
        "- gitleaks: 8.30.1 found nothing",
    ],
    ids=["no-version", "dash-in-version", "result-case", "name-case", "no-dash"],
)
def test_a_line_outside_the_scanner_form_is_not_evidence(line):
    assert evidenced_checks(scanners(line)) == set()


def test_no_dependency_set_to_scan_is_not_evidence():
    report = scanners("- osv-scanner: 2.7.0 — found no dependency set to scan")

    assert evidenced_checks(report) == set()


def test_the_singular_finding_is_not_evidence():
    assert evidenced_checks(scanners("- gitleaks: 8.30.1 — 1 finding, 1 counted")) == set()


def test_audit_summary_wrapped_across_lines_is_evidence():
    report = audit(
        "`uv audit --locked` printed: Found no known",
        "vulnerabilities and no adverse project statuses in 10 packages",
    )

    assert evidenced_checks(report) == {Check.DEPENDENCY_AUDIT}


@pytest.mark.parametrize(
    "summary", ["Found 3 known vulnerabilities", "Found 1 known vulnerability"]
)
def test_audit_numbered_summary_is_evidence(summary):
    assert evidenced_checks(audit("`uv audit`:", summary)) == {Check.DEPENDENCY_AUDIT}


@pytest.mark.parametrize(
    "line",
    [
        "0 vulnerabilities found",
        "found no known vulnerabilities",
        "Found no known vulnerabilitiesX",
        "NotFound no known vulnerabilities",
    ],
    ids=["another-command", "lower-case", "longer-word-after", "longer-word-before"],
)
def test_another_commands_result_is_not_audit_evidence(line):
    assert evidenced_checks(audit("`npm audit`:", line)) == set()


def test_the_audit_summary_outside_its_section_is_not_evidence():
    assert evidenced_checks(section("Advisories", SUMMARY)) == set()


@pytest.mark.parametrize(
    "line",
    [
        "- Semgrep CE: did not run — semgrep printed no version",
        "- semgrep ce: Did  Not\tRun",
    ],
)
def test_scanner_own_line_did_not_run_is_not_evidence(line):
    assert evidenced_checks(scanners(SEMGREP_CLEAN, line)) == set()


@pytest.mark.parametrize(
    "first",
    ["Skipped — the NFDR names no dependency audit.", "DID NOT RUN — offline", "skipped"],
)
def test_audit_first_line_skipped_or_did_not_run_withholds(first):
    assert evidenced_checks(audit(first, "", SUMMARY)) == set()


def test_left_for_the_pm_did_not_run_withholds():
    report = scanners(GITLEAKS_CLEAN, SEMGREP_CLEAN) + section(
        "Left for the PM", "gitleaks did not run: no binary"
    )

    assert evidenced_checks(report) == {Check.SEMGREP}


@pytest.mark.parametrize(
    "line",
    [
        "- osv-scanner did not run on the lock file",
        "OSV-Scanner Was Not Run",
        "osv-scanner skipped",
    ],
)
def test_not_checked_did_not_run_withholds(line):
    report = scanners(OSV_CLEAN) + section("Not checked", line)

    assert evidenced_checks(report) == set()


def test_any_other_section_saying_not_run_withholds():
    report = scanners(SEMGREP_CLEAN) + section(
        "Holes in the code", "Semgrep was not run over the generated files"
    )

    assert evidenced_checks(report) == set()


def test_a_line_under_no_heading_saying_not_run_withholds():
    report = "gitleaks could not run\n" + scanners(GITLEAKS_CLEAN)

    assert evidenced_checks(report) == set()


@pytest.mark.parametrize(
    "line",
    [
        "- osv-scanner is not a substitute for the audit",
        "- osv-scanner is not running twice",
        "- osv-scanner left nothing unskippedly",
        "- the lock file was not run through anything",
    ],
)
def test_a_line_naming_the_check_without_saying_not_run_keeps_it(line):
    report = scanners(OSV_CLEAN) + section("Not checked", line)

    assert evidenced_checks(report) == {Check.OSV_SCANNER}


def test_a_scanner_line_naming_another_check_as_skipped_withholds_that_check():
    report = scanners(OSV_CLEAN, "- gitleaks: 8.30.1 — found nothing; osv-scanner skipped")

    assert evidenced_checks(report) == {Check.GITLEAKS}


def test_a_line_saying_the_audit_did_not_run_that_names_osv_scanner_keeps_osv_scanner():
    report = scanners(OSV_CLEAN) + section(
        "Not checked",
        "- The dependency audit did not run: no NFDR; osv-scanner read the lock file instead",
    )

    assert evidenced_checks(report) == {Check.OSV_SCANNER}


def test_the_audits_own_skipped_line_naming_osv_scanner_keeps_osv_scanner():
    report = scanners(OSV_CLEAN) + section(
        "Dependency audit", "Skipped — no NFDR, so osv-scanner alone read the lock file."
    )

    assert evidenced_checks(report) == {Check.OSV_SCANNER}


@pytest.mark.parametrize(
    "line", ["# Security report — gitleaks did not run", "Security: stopped — gitleaks skipped"]
)
def test_a_title_or_verdict_line_saying_a_check_did_not_run_withholds_it(line):
    report = f"{line}\n\n" + section("Scanners", GITLEAKS_CLEAN)

    assert evidenced_checks(report) == set()


def test_a_dependency_audit_line_elsewhere_saying_skipped_withholds_the_audit():
    report = audit("`uv audit`:", SUMMARY) + section(
        "Not checked", "The dependency audit skipped the dev group"
    )

    assert evidenced_checks(report) == set()


def test_no_scanners_section_gives_the_audit_only():
    assert evidenced_checks(audit("`uv audit`:", SUMMARY)) == {Check.DEPENDENCY_AUDIT}


def test_no_scanners_section_gives_no_scanner_even_when_prose_says_it_ran():
    report = section("Holes in the code", "Semgrep CE ran and found nothing", GITLEAKS_CLEAN)

    assert evidenced_checks(report) == set()


def test_a_bare_title_gives_the_empty_set():
    assert evidenced_checks("# Security report\n") == set()
    assert evidenced_checks("") == set()


def test_a_sub_heading_inside_scanners_keeps_the_section_open():
    assert evidenced_checks(scanners("### Notes", GITLEAKS_CLEAN)) == {Check.GITLEAKS}


@pytest.mark.parametrize("heading", ["## Holes in the code", "# Another title"])
def test_a_scanner_line_outside_the_scanners_section_is_not_evidence(heading):
    assert evidenced_checks(scanners(heading, GITLEAKS_CLEAN)) == set()


@pytest.mark.parametrize("heading", ["## scanners", "## Scanners run", "##  Scanners"])
def test_a_heading_not_written_exactly_opens_no_section(heading):
    assert evidenced_checks(f"{heading}\n{GITLEAKS_CLEAN}\n") == set()


def test_trailing_whitespace_after_a_heading_is_ignored():
    assert evidenced_checks(f"## Scanners  \n{GITLEAKS_CLEAN}\n") == {Check.GITLEAKS}


def test_two_scanners_sections_are_read_as_one():
    report = scanners(GITLEAKS_CLEAN) + section("Other") + section("Scanners", OSV_CLEAN)

    assert evidenced_checks(report) == {Check.GITLEAKS, Check.OSV_SCANNER}


def test_crlf_line_endings_read_alike():
    report = scanners(GITLEAKS_CLEAN) + audit("`uv audit`:", SUMMARY)

    assert evidenced_checks(report.replace("\n", "\r\n")) == evidenced_checks(report)
    assert evidenced_checks(report) == {Check.GITLEAKS, Check.DEPENDENCY_AUDIT}


@pytest.mark.parametrize("verdict", ["clean", "stopped", "reported"])
def test_the_verdict_line_decides_nothing(verdict):
    report = f"# Security report\n\nSecurity: {verdict}\n\n" + section("Scanners", GITLEAKS_CLEAN)

    assert evidenced_checks(report) == {Check.GITLEAKS}


# Lines copied byte for byte from tracked reports, each named by project, change and line number.
# The report is system/projects/<project>/journey/tobiishi/trail/<change>/security-report.md.
# dev-skills, 2026-11-21_companion-answer-reads-the-mark:12
DEV_SKILLS_AUDIT = (
    "Skipped — the NFDR names no dependency audit. `skills/docs/` does not exist in the "
    "`code_worktree`, so there is no NFDR, no audit command, no exception window and no threat "
    "classes to read. No advisory was answered from an audit. `osv-scanner` ran all the same "
    "(below)."
)
# dev-skills, 2026-11-21_companion-answer-reads-the-mark:15
DEV_SKILLS_OSV = "- osv-scanner: 2.7.0 — found nothing"
# dev-skills, 2026-11-21_companion-answer-reads-the-mark:16
DEV_SKILLS_SEMGREP = "- Semgrep CE: 1.182.0 — found nothing"
# dev-skills, 2026-11-21_companion-answer-reads-the-mark:17
DEV_SKILLS_GITLEAKS = "- gitleaks: 8.30.1 — found nothing"
# tools, 2026-11-19_the-hang-limit-is-one-for-the-suite:15
AUDIT_SUMMARY_LINE = (
    "\"Resolved 10 packages\" and \"Found no known vulnerabilities and no adverse project statuses "
    "in 9"
)
# product-development, 2026-11-30_a-structural-grade-reads-an-answer-only-run:12
SEMGREP_DID_NOT_RUN = (
    "Semgrep CE did not run: version and scan commands failed with `ca-certs: empty trust "
    "anchors`; see Scanners and Not checked."
)


class TrackedLine(NamedTuple):
    """One line of a tracked security report, and the checks its not-run words are said of."""

    project: str
    change: str
    number: int
    said_not_run: set[Check]
    text: str


def line_id(line: TrackedLine) -> str:
    return f"{line.project}-{line.change}-{line.number}"


def outside_every_own_place(line: str) -> str:
    """A report of tracked lines alone, evidence through all four checks until `line` says not."""
    return "\n".join(
        [
            "## Dependency audit",
            "",
            AUDIT_SUMMARY_LINE,
            "",
            "## Scanners",
            "",
            DEV_SKILLS_OSV,
            DEV_SKILLS_SEMGREP,
            DEV_SKILLS_GITLEAKS,
            "",
            "## Not checked",
            "",
            line,
            "",
        ]
    )


# The lines the change's examples decide.
EXAMPLE_LINES = (
    TrackedLine(
        "dev-skills",
        "2026-11-21_companion-answer-reads-the-mark",
        19,
        set(),
        (
            "What each one read. The product path `skills` holds no lockfile or manifest of its "
            "own; its Python files (checks and tests under the skills' folders) import `pytest`, "
            "which the instance's root `pyproject.toml` / `uv.lock` resolve, so `osv-scanner` ran "
            "over that `uv.lock` in the `code_worktree` (9 packages, exit 0) and `normalise` "
            "returned an empty list. The lockfiles under `products/tracker17/` and "
            "`core/templates/` belong to other products and were not scanned. Semgrep CE ran with "
            "`p/default` over `skills` and the two touched files outside it, "
            "`core/launchers/companion-self-answer/test_companion_self_answer.py` and "
            "`core/launchers/skill/test_skill.py`: 673 paths scanned, 0 skipped, 0 results, 0 "
            "errors. `gitleaks dir --redact` ran once over `skills` and once over each of those "
            "two files: 0 findings on each, exit 0 on each."
        ),
    ),
    TrackedLine(
        "product-development",
        "2026-11-19_the-fold-proving-run",
        9,
        {Check.DEPENDENCY_AUDIT},
        (
            "- The dependency audit did not run: the card's `Product path:` (`.claude`) holds no "
            "`docs/nfdr.md`, so the NFDR names no dependency audit, no exception window and no "
            "threat classes. Detailed under `## Dependency audit`."
        ),
    ),
    TrackedLine(
        "product-foundation",
        "2026-11-26_the-card-fills-what-it-can",
        40,
        set(),
        (
            "| none | — | — | — | neither the audit (did not run) nor osv-scanner reported one | — "
            "|"
        ),
    ),
    TrackedLine(
        "product-foundation",
        "2026-11-20_fdr-templates-state-the-fdrs-inputs",
        22,
        set(),
        (
            "none — neither the audit (which did not run) nor osv-scanner reported one."
        ),
    ),
    TrackedLine(
        "onboarding",
        "2026-12-02_the-setup-scripts-stops-are-pinned",
        20,
        {Check.OSV_SCANNER},
        (
            "osv-scanner read `uv.lock` at the instance root (`kensaiapp-test-tools`: pytest, "
            "pytest-xdist, pytest-timeout, pyyaml and their 10 resolved packages), which is the "
            "set `uv run --locked` resolves for the card's test command, and reported no advisory. "
            "It was not run over `products/tracker17/uv.lock`, another product's. "
            "`onboarding/Brewfile` was offered and refused (`could not determine extractor "
            "suitable to this file`) — see `## Not checked`. Semgrep ran with `p/default` over "
            "`onboarding/` and the one touched file outside it, "
            "`docs/findings/2026-12-02_two-onboarding-tests-hit-the-300-second-limit-under-load"
            ".md`: 18 paths scanned, 0 results, two partial-parse notices (below). gitleaks ran "
            "once over `onboarding/` and once over that finding file, with redaction on: no leaks "
            "in either."
        ),
    ),
    TrackedLine(
        "tools",
        "2026-11-10_the-security-skill-runs-the-clis",
        30,
        {Check.OSV_SCANNER, Check.SEMGREP, Check.GITLEAKS},
        (
            "- This run used the installed `development-security` (the one on `main`), which names "
            "no scanner; the branch's revised skill (osv-scanner, Semgrep CE, gitleaks) was not "
            "run by this review. Their results on this branch are the proof run's, in this "
            "folder's `security-proof-report.md`."
        ),
    ),
    TrackedLine(
        "product-development",
        "2026-11-13_the-close-verdict-is-recorded-in-the-folder",
        23,
        {Check.SEMGREP},
        (
            "- Semgrep CE ran `p/default` (445 rules on 54 files, 11 skipped by `.semgrepignore`) "
            "over the product path `.claude` and the 16 files the change's diff touches outside "
            "it. Exit 0, 2 findings, both `python.lang.security.audit.exec-detected` (WARNING): "
            "`core/tools/test_gate_suite_consumers.py:605` and "
            "`core/tools/tests/e2e/test_tobiishi_seal_delivery.py:50`. Sceptical pass: both are "
            "test harnesses that `exec` the seal skill's own fenced `caller-seal-action` / "
            "`caller-delivery` block from the tracked `SKILL.md` to test it as the module it is; "
            "the source is a file in the repository, not input, both lines are already on `main` "
            "(line 605 and line 35 of the `main` copies), and a file that only tests is excluded "
            "from the lens. Confidence 1 of 10, not counted."
        ),
    ),
    TrackedLine(
        "onboarding",
        "2026-12-02_the-script-runs-unattended",
        50,
        {Check.SEMGREP},
        (
            "- Semgrep partially parsed two files and skipped the ranges it could not parse: "
            "`onboarding/setup.sh:316-324` (the bash 3.2 parameter-expansion forms in "
            "`_setup_note_tool`) and `onboarding/doctor.sh:145-163` (the version-comparison loop). "
            "Both ranges were read by hand in the trace above; `setup.sh:316-324` is unchanged by "
            "the diff."
        ),
    ),
    TrackedLine(
        "product-development",
        "2026-12-02_the-seal-refusal-promises-only-the-record",
        48,
        {Check.SEMGREP},
        (
            "- Files under the product path that Semgrep skipped as untracked by git: Semgrep "
            "reported \"Scan was limited to files tracked by git\". Every file the change touches "
            "is tracked, so none of the change's code was skipped."
        ),
    ),
    TrackedLine(
        "tools",
        "2026-11-23_the-move-set-is-a-closed-list",
        39,
        set(),
        (
            "Semgrep CE reported 7 errors: a rule timeout "
            "(`python.boto3.security.hardcoded-token`) on three test files it otherwise scanned, "
            "and partial parses of four shell scripts (`detach_process_watcher.sh`, `doctor.sh`, "
            "`launch-apply-packet.sh`, `run_telemetry.sh`). None of those seven files is in the "
            "change's diff or on its trace, so the review did not depend on them. The suite was "
            "not run by this step: no bump and no fix was made, so there was nothing a green run "
            "had to keep."
        ),
    ),
    TrackedLine(
        "tools",
        "2026-11-21_the-server-states-its-interface-and-licence",
        41,
        set(),
        (
            "- Semgrep timed out on its `hardcoded-token` rule for "
            "`core/tools/test_chain_development.py` and `core/tools/test_commit_builder.py`, and "
            "partially parsed four shell scripts (`detach_process_watcher.sh`, `doctor.sh`, "
            "`launch-apply-packet.sh`, `run_telemetry.sh`); none of the six is touched by the "
            "change or on its trace, so they are reported here and not as a scanner that did not "
            "run."
        ),
    ),
    TrackedLine(
        "tools",
        "2026-11-21_the-journey-package-carries-its-marker-once",
        21,
        set(),
        (
            "Semgrep ran with `p/default` over `core/tools` and the two files the diff touches "
            "outside it (the change's `changelog-report.md` and `code-integrity-report.md`), 458 "
            "rules on 232 files, exit 0. Every one of the 14 findings sits in a file the change "
            "does not touch and that none of the change's traces pass through (`chain.py`, "
            "`check_vendor_neutrality.py`, `create_change_worktree.py`, "
            "`install_behave_starter.py`, `security_bookkeeping.py`, and eight hits in `test_*.py` "
            "files). Each is therefore outside Half 2's scope — not the change's code and not on "
            "its trace — and the test-file hits are also a listed exclusion. None is counted. "
            "Semgrep also reported 7 non-fatal errors: three rule timeouts (`hardcoded-token` on "
            "three large test files) and four partial-parse notices on `.sh` files under "
            "`core/tools`; the scan finished and exited 0, so these are noted under *Not checked* "
            "rather than as a scanner that did not run."
        ),
    ),
    TrackedLine(
        "onboarding",
        "2026-12-03_the-codex-choice-keeps-the-claude-only-launchers",
        41,
        set(),
        (
            "3. *Assessment.* Data enters from `.providers.toml.example` and leaves as "
            "`.providers.toml`. The only consumer with authority is each launcher's own refusal of "
            "a provider it does not run on, which this change does not touch: a wrong list in the "
            "example yields a launcher that refuses by name, not one that runs under a provider it "
            "should not. The list in the example and the refusing launchers were cross-checked "
            "(`cold-read`, `launch-eval-fix`, `launch-skill-evals`, `product-card`, "
            "`launch-apply-packet`, `launch-audit`, `launch-fix-author`, matching the comment the "
            "change removed above `[launchers]`). No candidate reached the floor of 8; Semgrep and "
            "gitleaks supplied none."
        ),
    ),
    TrackedLine(
        "product-development",
        "2026-11-18_apply-refuses-a-missing-station",
        35,
        set(),
        (
            "The product's own dependency audit, because the NFDR names none (above). The suite "
            "was not run by this step: no bump was taken and no hole was fixed, so nothing was "
            "owed a green run; the code-integrity step's run (10637 passed, 224 skipped) stands as "
            "the branch's last."
        ),
    ),
)

# Every other tracked line that withholds a check, before this rule, on a report-and-check pair
# the rule frees. Each line's checks were decided by reading it.
CARRIED_LINES = (
    TrackedLine(
        "dev-skills",
        "2026-11-21_companion-answer-reads-the-mark",
        12,
        set(),
        (
            "Skipped — the NFDR names no dependency audit. `skills/docs/` does not exist in the "
            "`code_worktree`, so there is no NFDR, no audit command, no exception window and no "
            "threat classes to read. No advisory was answered from an audit. `osv-scanner` ran all "
            "the same (below)."
        ),
    ),
    TrackedLine(
        "dev-skills",
        "2026-11-23_self-answer-leaves-only-owner-decisions",
        12,
        {Check.DEPENDENCY_AUDIT},
        (
            "- The dependency audit did not run: the product has no `docs/nfdr.md` (its `Product "
            "path:` is `skills`, and `skills/docs/` does not exist), so the NFDR names no "
            "dependency audit and none ran. `osv-scanner` ran in its place over the one lockfile "
            "the product's Python runs under and found nothing (`## Dependency audit`, `## "
            "Scanners`)."
        ),
    ),
    TrackedLine(
        "dev-skills",
        "2026-11-24_declare-and-lock-pyyaml",
        13,
        set(),
        (
            "skipped — the NFDR names no dependency audit. `skills/` has no `docs/` folder and so "
            "no `docs/nfdr.md`; read as a product that names no audit, no window and no threat "
            "classes. `osv-scanner` ran in its place on every run's own terms (below) and found "
            "nothing."
        ),
    ),
    TrackedLine(
        "dev-skills",
        "2026-12-01_every-phase-entry-has-its-routing-row",
        9,
        {Check.DEPENDENCY_AUDIT},
        (
            "- The dependency audit did not run: the product has no `docs/nfdr.md` (no "
            "`skills/docs/` exists), so the NFDR names no dependency audit, no exception window "
            "and no threat classes. `osv-scanner` ran in its place and found no advisory (`## "
            "Dependency audit`, `## Scanners`)."
        ),
    ),
    TrackedLine(
        "dev-skills",
        "2026-12-01_every-phase-entry-has-its-routing-row",
        12,
        set(),
        (
            "Skipped — the NFDR names no dependency audit. The product path `skills` holds no "
            "`docs/nfdr.md`. No command was invented in its place. `osv-scanner` ran on every "
            "run's terms over the instance's `uv.lock` at the worktree root — the one lockfile the "
            "product's `Test command:` (`uv run --locked pytest …`) resolves against; `skills/` "
            "itself holds no lockfile or manifest — and `normalise` returned an empty list (10 "
            "packages scanned, 0 advisories). Nothing to repair, so no re-run and no "
            "`dependencies` commit."
        ),
    ),
    TrackedLine(
        "dev-skills",
        "2026-12-02_launched-runs-read-only-their-phase-prompts",
        12,
        set(),
        (
            "skipped — the NFDR names no dependency audit. The product path `skills/` holds no "
            "`docs/` folder and no `nfdr.md` (`ls skills/docs` in the `code_worktree`: no such "
            "file or directory), so the product is read as one that names no audit, no window and "
            "no threat classes. No audit command was invented in its place; `osv-scanner` ran as "
            "this skill's own scanner (below)."
        ),
    ),
    TrackedLine(
        "launchers",
        "2026-11-26_the-skeleton-builds-from-the-card",
        9,
        {Check.DEPENDENCY_AUDIT},
        (
            "- The dependency audit did not run: the product has no `docs/nfdr.md` (nothing at "
            "`core/launchers/docs/`), so the NFDR names no dependency audit. `osv-scanner` ran in "
            "its place over the instance's `uv.lock` and reported nothing (`## Dependency audit`, "
            "`## Scanners`)."
        ),
    ),
    TrackedLine(
        "launchers",
        "2026-11-26_the-skeleton-builds-from-the-card",
        13,
        set(),
        (
            "skipped — the NFDR names no dependency audit. The product path is `core/launchers` "
            "and no `docs/nfdr.md` exists under it, so no audit command is named, no window is "
            "named and no threat class is named. `osv-scanner` still ran (below) as this skill's "
            "own departure, over the one dependency set that resolves the product's dependencies: "
            "the instance root's `uv.lock`, which the card's `Test command:` (`uv run --locked "
            "pytest core/launchers/ core/tools/ …`) runs on. No other lockfile or manifest sits "
            "under `core/launchers/`."
        ),
    ),
    TrackedLine(
        "launchers",
        "2026-11-27_the-skeleton-citation-and-slash-spelling-hold",
        9,
        {Check.DEPENDENCY_AUDIT},
        (
            "- The dependency audit did not run: the product `core/launchers` has no "
            "`docs/nfdr.md`, so the NFDR names no dependency audit and none ran (`## Dependency "
            "audit`). `osv-scanner` ran in its place over the product's lockfile and reported no "
            "advisory."
        ),
    ),
    TrackedLine(
        "launchers",
        "2026-11-27_the-skeleton-refusals-say-what-stands-there",
        9,
        {Check.DEPENDENCY_AUDIT},
        (
            "- The dependency audit did not run: the product has no `docs/nfdr.md` "
            "(`core/launchers/docs/` does not exist), so the NFDR names no dependency audit and "
            "none was invented. `osv-scanner` ran in its place on every dependency set it found "
            "and reported nothing (`## Dependency audit`, `## Scanners`)."
        ),
    ),
    TrackedLine(
        "mcp",
        "2026-11-27_the-server-moves-into-core-mcp-tests-by-layer",
        9,
        {Check.DEPENDENCY_AUDIT},
        (
            "- The dependency audit did not run: the NFDR names no dependency audit — "
            "`core/mcp/docs/` holds no `nfdr.md` (the card's `Definition:` is "
            "`prd-and-finish-line`), so no audit command exists to run. Detailed in `## Dependency "
            "audit`. `osv-scanner` ran in its place over the product's lockfile and reported "
            "nothing."
        ),
    ),
    TrackedLine(
        "mcp",
        "2026-11-27_the-server-moves-into-core-mcp-tests-by-layer",
        12,
        set(),
        (
            "skipped — the NFDR names no dependency audit. The product has no `docs/nfdr.md` under "
            "`core/mcp/` (only `docs/PRD.md` and its trail), so it is read as one that names no "
            "audit, no window and no threat classes. Nothing ran as the audit; `osv-scanner` ran "
            "on its own account (below)."
        ),
    ),
    TrackedLine(
        "mcp",
        "2026-11-28_a-check-refuses-the-server-returning-to-tools",
        9,
        {Check.DEPENDENCY_AUDIT},
        (
            "- The dependency audit did not run: the product has no `docs/nfdr.md` "
            "(`core/mcp/docs/` holds `PRD.md` and `trail/` only), so no audit is named and none "
            "ran. `osv-scanner` ran in its place over the one dependency set the product resolves "
            "with, and found nothing — see `## Dependency audit` and `## Scanners`."
        ),
    ),
    TrackedLine(
        "mcp",
        "2026-11-28_the-plan-step-runs-on-skills-the-runner-fetched",
        12,
        set(),
        (
            "skipped — the NFDR names no dependency audit. The product has no `docs/nfdr.md` under "
            "its `Product path:` (`core/mcp`), so it is read as one that names no audit, no window "
            "and no threat classes. No command was invented in its place; `osv-scanner` ran as "
            "this skill's own scanner (below)."
        ),
    ),
    TrackedLine(
        "mcp",
        "2026-11-28_the-server-tests-are-guarded-scanned-and-truly-described",
        9,
        {Check.DEPENDENCY_AUDIT},
        (
            "- The dependency audit did not run: the product has no `docs/nfdr.md` "
            "(`core/mcp/docs/` holds `PRD.md` and `trail/` only), so it names no dependency audit, "
            "and none ran. `osv-scanner` ran in its place over the one lockfile that resolves the "
            "server's dependencies and reported no advisory (`## Dependency audit`, `## Scanners`)."
        ),
    ),
    TrackedLine(
        "mcp",
        "2026-11-28_the-server-tests-are-guarded-scanned-and-truly-described",
        12,
        set(),
        (
            "Skipped — the NFDR names no dependency audit. The product has no `docs/nfdr.md` under "
            "its `Product path:` (`core/mcp`), so there is no obligation whose `verified by:` "
            "names an audit, and no command was invented in its place. The product's dependency "
            "set is the instance root's `pyproject.toml` and `uv.lock` (the card's `Test command:` "
            "is `uv run --locked pytest core/mcp/`, run from the instance root), and that lockfile "
            "was scanned by `osv-scanner` below: 10 packages, no advisory, before any repair; "
            "nothing was repaired, so the result after is the same."
        ),
    ),
    TrackedLine(
        "mcp",
        "2026-12-01_the-plan-prompt-moves-into-development-plan",
        12,
        {Check.DEPENDENCY_AUDIT},
        (
            "- The dependency audit did not run: the product has no `core/mcp/docs/nfdr.md`, so no "
            "dependency audit is named. `osv-scanner` ran in its place on every run's terms "
            "(below) and found nothing; the NFDR still owes the product an audit of its own, and a "
            "window for an exception record, when one is written."
        ),
    ),
    TrackedLine(
        "onboarding",
        "2026-12-01_the-commit-check-lets-the-doctor-move-to-onboarding",
        9,
        {Check.DEPENDENCY_AUDIT},
        (
            "The dependency audit did not run: the product has no `docs/nfdr.md` "
            "(`onboarding/docs/` holds `PRD.md` and `trail/` only), so no audit is named and none "
            "ran — detailed in `## Dependency audit`. Nothing else is left: `osv-scanner` ran in "
            "its place over the instance's lockfile and reported no advisory, both code scanners "
            "ran and found nothing, and the code review found no hole."
        ),
    ),
    TrackedLine(
        "onboarding",
        "2026-12-01_the-commit-check-lets-the-doctor-move-to-onboarding",
        12,
        set(),
        (
            "skipped — the NFDR names no dependency audit. The product's card "
            "(`system/projects/onboarding/project.md`, "  # test-isolation: allowed — text
            "`Definition: prd-and-finish-line`) binds a product with no NFDR, and "
            "`onboarding/docs/nfdr.md` does not exist on the branch, so the product is read as one "
            "that names no audit, no window and no threat classes. No command was invented in its "
            "place; `osv-scanner` ran as this skill's own scanner (below)."
        ),
    ),
    TrackedLine(
        "onboarding",
        "2026-12-01_the-doctor-and-its-install-list-move-to-onboarding",
        12,
        set(),
        (
            "skipped — the NFDR names no dependency audit. `onboarding/docs/` holds `PRD.md` and "
            "`trail/` only; a product with no NFDR is read as one that names no audit, no window "
            "and no threat classes. No advisory was answered from an audit. `osv-scanner` ran in "
            "its place on every dependency set the product resolves on (`## Scanners`)."
        ),
    ),
    TrackedLine(
        "onboarding",
        "2026-12-01_the-doctor-splits-its-tools",
        9,
        {Check.DEPENDENCY_AUDIT},
        (
            "- The dependency audit did not run: the product has no `docs/nfdr.md` (its card's "
            "`Definition:` is `prd-and-finish-line`, so no NFDR is authored), and so nothing names "
            "a dependency audit. `osv-scanner` ran in its place on every dependency set it can "
            "read (§ Dependency audit, § Scanners) and found nothing; whether the product should "
            "carry an NFDR that names an audit is the PM's to decide."
        ),
    ),
    TrackedLine(
        "onboarding",
        "2026-12-02_the-script-runs-unattended",
        13,
        set(),
        (
            "skipped — the NFDR names no dependency audit. The product has no `docs/nfdr.md` under "
            "its `Product path:` (`onboarding`), so there is no obligation whose `verified by:` "
            "names an audit, and no command was invented in its place. `osv-scanner` ran beside it "
            "on every run (`## Scanners`)."
        ),
    ),
    TrackedLine(
        "onboarding",
        "2026-12-03_the-codex-choice-keeps-the-claude-only-launchers",
        13,
        set(),
        (
            "Skipped — the NFDR names no dependency audit. The product (`onboarding/`, per "
            "`project.md` `Product path:`) has no `docs/nfdr.md` at the branch's head, so there is "
            "no obligation whose `verified by:` names a dependency or advisory audit, and no "
            "command was invented in its place. `osv-scanner` ran all the same, below, as this "
            "skill does on every run."
        ),
    ),
    TrackedLine(
        "product-development",
        "2026-11-12_the-starter-runs-on-uv",
        9,
        {Check.DEPENDENCY_AUDIT},
        (
            "- The dependency audit did not run: the product has no NFDR — the card's `Product "
            "path:` is `.claude`, which holds no `docs/nfdr.md` — so no audit is named. "
            "`osv-scanner` ran in its place over the product's two lockfiles and found nothing "
            "(`## Dependency audit`, `## Scanners`)."
        ),
    ),
    TrackedLine(
        "product-development",
        "2026-11-13_qa-commits-the-red",
        9,
        {Check.DEPENDENCY_AUDIT},
        (
            "- The dependency audit did not run: the product has no `docs/nfdr.md` (the card's "
            "product path `.claude` holds no `docs/`), so the NFDR names no dependency audit and "
            "none ran. `osv-scanner` ran in its place on the instance's own lockfile and found "
            "nothing — detailed under `## Dependency audit` and `## Scanners`."
        ),
    ),
    TrackedLine(
        "product-development",
        "2026-11-13_qa-commits-the-red",
        12,
        set(),
        (
            "skipped — the NFDR names no dependency audit. The product under `project.md` `Product "
            "path: .claude` has no `docs/nfdr.md` on the branch or on `main`, so no audit command, "
            "no window and no threat classes are named. No command was invented in its place; "
            "`osv-scanner` ran as this skill's own scanner (below), not as the audit."
        ),
    ),
    TrackedLine(
        "product-development",
        "2026-11-13_qa-is-a-chain-seat",
        9,
        {Check.DEPENDENCY_AUDIT},
        (
            "- The dependency audit did not run: the product (`project.md` `Product path: "
            ".claude`) has no `docs/nfdr.md`, so the NFDR names no dependency audit, no exception "
            "window and no threat classes. `osv-scanner` ran in its place over the instance's own "
            "dependency set and found nothing (`## Dependency audit`, `## Scanners`)."
        ),
    ),
    TrackedLine(
        "product-development",
        "2026-11-13_qa-is-a-chain-seat",
        12,
        set(),
        (
            "Skipped — the NFDR names no dependency audit. There is no NFDR at all: "
            "`.claude/docs/nfdr.md` and `docs/nfdr.md` do not exist in the `code_worktree`, and "
            "the project card's own comment reads \"No product docs/{fdr,adr,nfdr}\". No audit "
            "command was invented in its place; `osv-scanner` ran as this skill's own standing "
            "scanner."
        ),
    ),
    TrackedLine(
        "product-development",
        "2026-11-13_qa-takes-one-ask-from-each",
        9,
        {Check.DEPENDENCY_AUDIT},
        (
            "- The dependency audit did not run: the product (`project.md` `Product path: "
            ".claude`) has no `docs/nfdr.md`, so the NFDR names no dependency audit, no exception "
            "window and no threat classes. `osv-scanner` ran as this skill's own standing scanner "
            "over the instance's own dependency set and found nothing (`## Dependency audit`, `## "
            "Scanners`)."
        ),
    ),
    TrackedLine(
        "product-development",
        "2026-11-13_qa-takes-one-ask-from-each",
        12,
        set(),
        (
            "Skipped — the NFDR names no dependency audit. There is no NFDR at all: "
            "`.claude/docs/` does not exist in the `code_worktree`, and the project card's own "
            "comment reads \"No product docs/{fdr,adr,nfdr}\". No audit command was invented in "
            "its place; `osv-scanner` ran on this run as it does on every run."
        ),
    ),
    TrackedLine(
        "product-development",
        "2026-11-13_the-close-runs-every-scenario",
        13,
        set(),
        (
            "skipped — the NFDR names no dependency audit. The product path is `.claude` "
            "(`system/projects/product-development/project.md`, "  # test-isolation: allowed — text
            "`**Product path:**`), and no `docs/nfdr.md` exists under it or anywhere in the "
            "worktree. No audit command was invented. `osv-scanner` ran in its place on the "
            "dependency set the change's code resolves (below)."
        ),
    ),
    TrackedLine(
        "product-development",
        "2026-11-13_the-close-verdict-is-recorded-in-the-folder",
        13,
        set(),
        (
            "skipped — the NFDR names no dependency audit. The product path is `.claude` "
            "(`system/projects/product-development/project.md`, "  # test-isolation: allowed — text
            "`**Product path:**`), and no `docs/nfdr.md` exists under it or at the worktree root. "
            "No audit command was invented. `osv-scanner` ran beside it on the dependency set the "
            "change's code resolves (below)."
        ),
    ),
    TrackedLine(
        "product-development",
        "2026-11-14_a-default-session-carries-the-seats",
        9,
        {Check.DEPENDENCY_AUDIT},
        (
            "- The dependency audit did not run: the product has no `docs/nfdr.md` under its "
            "`Product path:` (`.claude`), so no audit is named. `osv-scanner` ran in its place "
            "over the instance's own dependency set and found nothing (`## Dependency audit`, `## "
            "Scanners`)."
        ),
    ),
    TrackedLine(
        "product-development",
        "2026-11-14_open-py-takes-its-ports",
        12,
        set(),
        (
            "skipped — the NFDR names no dependency audit. There is no `docs/nfdr.md` under the "
            "card's `Product path:` (`.claude`), so the product is read as naming no audit, no "
            "window and no threat classes. `osv-scanner` ran in its place on every dependency set "
            "the product resolves (below); its list held no advisory, so nothing was answered and "
            "no re-run was owed."
        ),
    ),
    TrackedLine(
        "product-development",
        "2026-11-14_qa-no-reach-record-passes-the-step",
        9,
        {Check.DEPENDENCY_AUDIT},
        (
            "- The dependency audit did not run: the product (`Product path:` `.claude`) has no "
            "`docs/nfdr.md`, so no audit, no window and no threat classes are named. `osv-scanner` "
            "ran in its place on the one dependency set the product resolves and found nothing "
            "(`## Dependency audit`, `## Scanners`)."
        ),
    ),
    TrackedLine(
        "product-development",
        "2026-11-14_raised-item-carried-onto-a-main-with-no-companion",
        9,
        {Check.DEPENDENCY_AUDIT},
        (
            "- The dependency audit did not run: the project card's `Product path:` (`.claude`) "
            "holds no `docs/nfdr.md`, so no dependency audit is named, and none was invented. "
            "`osv-scanner` ran in its place over the instance's own lockfile and found nothing "
            "(`## Dependency audit`, `## Scanners`)."
        ),
    ),
    TrackedLine(
        "product-development",
        "2026-11-14_raised-item-carried-onto-a-main-with-no-companion",
        13,
        set(),
        (
            "skipped — the NFDR names no dependency audit. The product has no `docs/nfdr.md` under "
            "`.claude/` (resolve call: `product_path` `.claude`; `ls .claude/docs` — no such "
            "directory), so it is read as one that names no audit, no window and no threat "
            "classes. `osv-scanner` ran beside it on every run (below) and reported nothing, so "
            "nothing was repaired and nothing was re-run."
        ),
    ),
    TrackedLine(
        "product-development",
        "2026-11-14_the-session-runs-the-move-and-reports",
        9,
        {Check.DEPENDENCY_AUDIT},
        (
            "- The dependency audit did not run: the product has no `docs/nfdr.md` under its "
            "product path (`.claude/`), so no dependency audit is named. `osv-scanner` ran in its "
            "place on the instance's own lockfile and reported no advisory (`## Dependency "
            "audit`). Whether this fdr-less machinery project should carry an NFDR naming an audit "
            "is the PM's to decide; the project card states the absence of product docs as "
            "deliberate."
        ),
    ),
    TrackedLine(
        "product-development",
        "2026-11-14_the-session-runs-the-move-and-reports",
        14,
        set(),
        (
            "skipped — the NFDR names no dependency audit. The product has no NFDR: "
            "`.claude/docs/nfdr.md` does not exist in the `code_worktree`, and "
            "`system/projects/product-development/project.md` "  # test-isolation: allowed — text
            "reads \"No product docs/{fdr,adr,nfdr}\". No audit command was run in its place; "
            "`osv-scanner` ran as this skill's own scanner (`## Scanners`)."
        ),
    ),
    TrackedLine(
        "product-development",
        "2026-11-16_remove-left-audit-sets",
        9,
        {Check.DEPENDENCY_AUDIT},
        (
            "- The dependency audit did not run: the product has no `docs/nfdr.md` (`.claude/docs` "
            "is absent in the change worktree), so the NFDR names no dependency audit and none "
            "ran. `osv-scanner` ran in its place over the instance's own dependency set and found "
            "nothing (`## Dependency audit`, `## Scanners`)."
        ),
    ),
    TrackedLine(
        "product-development",
        "2026-11-16_remove-left-audit-sets",
        12,
        set(),
        (
            "Skipped — the NFDR names no dependency audit. The product path is `.claude` and the "
            "product has no `docs/nfdr.md`, so there is no `verified by:` line naming an audit "
            "command, no window and no *Advisory exception record* line. No command was invented "
            "in its place. `osv-scanner` ran on every-run terms (below), not as the NFDR's audit."
        ),
    ),
    TrackedLine(
        "product-development",
        "2026-11-16_seal-audit-join-and-removal-tool",
        12,
        set(),
        (
            "Skipped — the NFDR names no dependency audit. "
            "`system/projects/product-development/project.md` "  # test-isolation: allowed — text
            "binds `Product path: .claude`, and that path holds no `docs/nfdr.md` (its entries are "
            "`agents`, `CHANGELOG.md`, `conftest.py`, `hooks`, `scripts`, `settings.json`, "
            "`skills`, `tests`, `workflows`). A product with no NFDR is read as one that names no "
            "audit, no window and no threat classes. `osv-scanner` ran all the same (below)."
        ),
    ),
    TrackedLine(
        "product-development",
        "2026-11-18_apply-refuses-a-missing-station",
        12,
        set(),
        (
            "skipped — the NFDR names no dependency audit. The project card's `Product path:` is "
            "`.claude`, and there is no `.claude/docs/nfdr.md` on the branch, so the product is "
            "read as one that names no audit, no window and no threat classes. No command was "
            "invented in its place; `osv-scanner` ran as the skill's own scanner (next section)."
        ),
    ),
    TrackedLine(
        "product-development",
        "2026-11-19_development-specs-folds-its-review",
        11,
        {Check.DEPENDENCY_AUDIT},
        (
            "- The dependency audit did not run: the product has no `docs/nfdr.md` under its "
            "`Product path:`, so no audit is named, and none ran. `osv-scanner` ran in its place "
            "on the instance lockfile and reported no advisory (`## Dependency audit`, `## "
            "Scanners`)."
        ),
    ),
    TrackedLine(
        "product-development",
        "2026-11-19_development-specs-folds-its-review",
        14,
        set(),
        (
            "skipped — the NFDR names no dependency audit. The product path `.claude` holds no "
            "`docs/` folder and no `docs/nfdr.md`, so there is no *Advisory exception record* "
            "line, no window and no threat classes to read. `osv-scanner` ran on every lockfile "
            "that resolves this product's own dependencies: `uv.lock` at the repository root, the "
            "one the card's `Test command:` (`uv run --locked pytest …`) resolves — 9 packages, 0 "
            "advisories. The other tracked lockfiles (`core/templates/behave-starter/uv.lock`, "
            "`products/tracker17/uv.lock`, `products/tracker17/.behave/uv.lock`) are a template's "
            "and another product's and were not scanned. No exception record was read or written, "
            "and no upkeep row was written."
        ),
    ),
    TrackedLine(
        "product-development",
        "2026-11-19_size-record-computed-before-delivery",
        9,
        {Check.DEPENDENCY_AUDIT},
        (
            "- The dependency audit did not run: the product (`project.md` `Product path: "
            ".claude`) has no `docs/nfdr.md`, so the NFDR names no dependency audit. `osv-scanner` "
            "ran in its place over the instance's `uv.lock` and found nothing (`## Dependency "
            "audit`)."
        ),
    ),
    TrackedLine(
        "product-development",
        "2026-11-19_size-record-computed-before-delivery",
        12,
        set(),
        (
            "skipped — the NFDR names no dependency audit. The product path `.claude` holds no "
            "`docs/nfdr.md`, so no audit command, exception window or threat class is named. No "
            "advisory was answered from an audit. `osv-scanner` ran all the same (`## Scanners`); "
            "its result stands as the only dependency evidence of this run."
        ),
    ),
    TrackedLine(
        "product-development",
        "2026-11-19_the-fold-proving-run",
        12,
        set(),
        (
            "Skipped — the NFDR names no dependency audit. The product has no NFDR: no "
            "`docs/nfdr.md` exists under the card's `Product path:` (`.claude`), and the "
            "worktree's `git ls-files` lists no NFDR for this product (the "
            "`core/tools/docs/nfdr.md` it lists belongs to the `tools` project, whose card names "
            "`core/tools`). No command was invented in its place. `osv-scanner` ran on its own, "
            "below, and reported no advisory."
        ),
    ),
    TrackedLine(
        "product-development",
        "2026-11-19_the-spec-review-proving-run",
        9,
        {Check.DEPENDENCY_AUDIT},
        (
            "- The dependency audit did not run: the product has no `docs/nfdr.md` (the card's "
            "`Product path:` is `.claude`, which holds no `docs/`), so the NFDR names no "
            "dependency audit. `osv-scanner` ran in its place on every run's terms and found "
            "nothing, but the product still has no audit of its own to name. Detailed in `## "
            "Dependency audit`."
        ),
    ),
    TrackedLine(
        "product-development",
        "2026-11-19_the-spec-review",
        9,
        {Check.DEPENDENCY_AUDIT},
        (
            "- The dependency audit did not run: the product path `.claude` holds no "
            "`docs/nfdr.md`, so the NFDR names no dependency audit (detailed under `## Dependency "
            "audit`). `osv-scanner` ran in its place on every dependency set the product resolves "
            "and found nothing, but running it is not the audit the NFDR owes."
        ),
    ),
    TrackedLine(
        "product-development",
        "2026-11-20_the-chain-spec-review-proving-run",
        9,
        {Check.DEPENDENCY_AUDIT},
        (
            "- The dependency audit did not run: the card's `Product path:` (`.claude`) holds no "
            "`docs/nfdr.md`, so the NFDR names no dependency audit. `osv-scanner` ran in its place "
            "over the one lockfile the card's `Test command:` resolves against and found nothing "
            "(`## Dependency audit`, `## Scanners`)."
        ),
    ),
    TrackedLine(
        "product-development",
        "2026-11-20_the-chain-spec-review-proving-run",
        12,
        set(),
        (
            "Skipped — the NFDR names no dependency audit. The product has no `docs/nfdr.md` under "
            "its `Product path:`, so it is read as naming no audit, no window and no threat "
            "classes. No command was invented for it. `osv-scanner` ran on this run as it does on "
            "every run (below), and reported no advisory before or after; no repair was made, so "
            "the dependency set is as the branch found it."
        ),
    ),
    TrackedLine(
        "product-development",
        "2026-11-20_the-chain-wires-the-spec-review-and-fold",
        9,
        {Check.DEPENDENCY_AUDIT},
        (
            "- The dependency audit did not run: the product has no `docs/nfdr.md` under its "
            "`Product path:` (`.claude`), so no NFDR names a dependency audit, and none was "
            "invented. `osv-scanner` ran in its place on every dependency set the product resolves "
            "(`## Dependency audit`, `## Scanners`)."
        ),
    ),
    TrackedLine(
        "product-development",
        "2026-11-20_the-chain-wires-the-spec-review-and-fold",
        13,
        set(),
        (
            "Skipped — the NFDR names no dependency audit. The product has no `docs/nfdr.md` "
            "(nothing at `.claude/docs/`), so it is read as one that names no audit, no window and "
            "no threat classes. `osv-scanner` ran on every run's own terms: over `uv.lock` at the "
            "repository root, the one lockfile that resolves this product's dependencies (the "
            "card's `Test command:`, `uv run --locked pytest core/tools/ core/launchers/`, runs "
            "against it). It reported no advisory before the review, and nothing was repaired, so "
            "there was no second run to compare against."
        ),
    ),
    TrackedLine(
        "product-development",
        "2026-11-20_the-fold-run-is-told-where-the-review-is",
        9,
        {Check.DEPENDENCY_AUDIT},
        (
            "- The dependency audit did not run: the product has no `docs/nfdr.md` (its `Product "
            "path:` is the nominal `.claude`, which carries no `docs/`), so the NFDR names no "
            "dependency audit and none ran. `osv-scanner` ran in its place over the one dependency "
            "set the change's code resolves against and found nothing (`## Dependency audit`, `## "
            "Scanners`)."
        ),
    ),
    TrackedLine(
        "product-development",
        "2026-11-21_a-no-plan-change-is-read-from-its-design",
        11,
        {Check.DEPENDENCY_AUDIT},
        (
            "- The dependency audit did not run: the NFDR names no dependency audit. The project "
            "card's `Product path:` is `.claude`, which holds no `docs/`, so the product has no "
            "`docs/nfdr.md` and names no audit, no window and no threat classes. `osv-scanner` ran "
            "beside it over the root `uv.lock` (§ Scanners) and reported no advisory, but it is "
            "not the NFDR's audit, and the NFDR still names none."
        ),
    ),
    TrackedLine(
        "product-development",
        "2026-11-21_the-plan-runs-when-the-design-says-so",
        9,
        {Check.DEPENDENCY_AUDIT},
        (
            "- The dependency audit did not run: the product (`Product path: .claude`) has no "
            "`docs/nfdr.md`, so the NFDR names no dependency audit (see `## Dependency audit`). "
            "`osv-scanner` ran in its place over the instance's `uv.lock` and reported nothing."
        ),
    ),
    TrackedLine(
        "product-development",
        "2026-11-21_the-small-lane-clauses-carry-the-rulings",
        9,
        {Check.DEPENDENCY_AUDIT},
        (
            "- The dependency audit did not run: the product has no `docs/nfdr.md` under its "
            "product path (`.claude`), and the project card says it carries no product docs, so "
            "the NFDR names no dependency audit and none ran. `osv-scanner` ran in its place over "
            "the one dependency set the product resolves (below) and found nothing."
        ),
    ),
    TrackedLine(
        "product-development",
        "2026-11-27_a-task-gate-runs-the-cards-unit-tier-command",
        9,
        {Check.DEPENDENCY_AUDIT},
        (
            "- The dependency audit did not run: the product has no `docs/nfdr.md` (the card's "
            "`Product path:` is `.claude`, and no `.claude/docs/` exists), so the NFDR names no "
            "dependency audit. `osv-scanner` ran in its place and reported no advisory (`## "
            "Dependency audit`, `## Scanners`)."
        ),
    ),
    TrackedLine(
        "product-development",
        "2026-11-27_the-unit-tier-work-is-repaired-before-its-proof",
        9,
        {Check.DEPENDENCY_AUDIT},
        (
            "- The dependency audit did not run: the product has no NFDR. `project.md` reads "
            "`Product path: .claude`, and there is no `.claude/docs/nfdr.md` on the branch, so no "
            "dependency audit is named (`## Dependency audit`). `osv-scanner` ran in its place on "
            "every dependency set the product resolves, and found nothing."
        ),
    ),
    TrackedLine(
        "product-development",
        "2026-11-28_the-close-is-repaired-before-its-proof",
        9,
        {Check.DEPENDENCY_AUDIT},
        (
            "- The dependency audit did not run: the product (`Product path: .claude`) has no "
            "`docs/nfdr.md`, so no audit is named. `osv-scanner` ran in its place over the "
            "product's one lockfile (see `## Dependency audit`, `## Scanners`) and reported "
            "nothing."
        ),
    ),
    TrackedLine(
        "product-development",
        "2026-11-28_the-close-runs-the-whole-suite-once",
        9,
        {Check.DEPENDENCY_AUDIT},
        (
            "- The dependency audit did not run: the product has no `docs/nfdr.md` under its "
            "`Product path:` (`.claude`), so the NFDR names no dependency audit and none ran. "
            "`osv-scanner` ran in its place over the product's one lockfile and found nothing (`## "
            "Dependency audit`, `## Scanners`)."
        ),
    ),
    TrackedLine(
        "product-development",
        "2026-12-01_an-answer-only-run-keeps-its-answer-as-an-output",
        9,
        {Check.DEPENDENCY_AUDIT},
        (
            "- The dependency audit did not run: the product path `.claude` holds no "
            "`docs/nfdr.md`, so the NFDR names no dependency audit and none ran. `osv-scanner` ran "
            "in its place over the instance lockfile and found nothing (`## Dependency audit`, `## "
            "Scanners`)."
        ),
    ),
    TrackedLine(
        "product-development",
        "2026-12-01_an-answer-only-run-keeps-its-answer-as-an-output",
        12,
        set(),
        (
            "skipped — the NFDR names no dependency audit. The product is bound to `.claude` by "
            "`system/projects/product-development/project.md` "  # test-isolation: allowed — text
            "(`Product path: .claude`), and no `docs/nfdr.md` exists under it. No command was "
            "invented and no advisory was answered from an audit. `osv-scanner` ran on every run "
            "as this skill's own rule, below."
        ),
    ),
    TrackedLine(
        "product-development",
        "2026-12-02_the-seal-refusal-promises-only-the-record",
        13,
        {Check.DEPENDENCY_AUDIT},
        (
            "- The dependency audit did not run: the product has no `docs/nfdr.md` under its "
            "`Product path:` (`.claude`), so the NFDR names no dependency audit, no window and no "
            "threat classes, and none was invented. The project card itself says the product "
            "carries no `docs/{fdr,adr,nfdr}`. `osv-scanner` ran in its place over the product's "
            "one lockfile and reported nothing (`## Dependency audit`, `## Scanners`)."
        ),
    ),
    TrackedLine(
        "product-development",
        "2026-12-02_the-seal-refusal-promises-only-the-record",
        16,
        set(),
        (
            "skipped — the NFDR names no dependency audit. There is no `docs/nfdr.md` at the "
            "product path `.claude` "
            "(`system/projects/product-development/project.md`, "  # test-isolation: allowed — text
            "`Product path:` line, which states \"No product docs/{fdr,adr,nfdr}\"). No command "
            "was run in its place beyond `osv-scanner`, which this skill runs on every run."
        ),
    ),
    TrackedLine(
        "product-development",
        "2026-12-02_the-seal-refusal-promises-only-the-record",
        32,
        set(),
        (
            "| none | — | — | — | neither the audit (not run) nor osv-scanner reported one | — |"
        ),
    ),
    TrackedLine(
        "product-foundation",
        "2026-11-19_product-fdr-reads-what-exists-no-wait-for-sdd",
        9,
        {Check.DEPENDENCY_AUDIT},
        (
            "- The dependency audit did not run: the card's `Product path:` (`.claude`) holds no "
            "`docs/nfdr.md`, so no NFDR names a dependency audit, a window or threat classes. "
            "`osv-scanner` ran in its place over the instance's own lockfile and found nothing "
            "(`## Dependency audit`, `## Scanners`)."
        ),
    ),
    TrackedLine(
        "product-foundation",
        "2026-11-19_product-fdr-reads-what-exists-no-wait-for-sdd",
        12,
        set(),
        (
            "Skipped — the product has no NFDR, so none names a dependency audit. The product is a "
            "nominal anchor (`project.md`: `.claude`, \"fdr-less machinery project\"); the change "
            "edits instance files whose only resolved dependency set is the instance root's "
            "`uv.lock`, the one the card's `Test command:` (`uv run --locked pytest …`) resolves. "
            "`osv-scanner` read that lockfile (9 packages) and reported no advisory, before and "
            "after — nothing was repaired, so the two readings are one. The lockfiles under "
            "`core/templates/` (stamping shapes) and `products/tracker17/` (another product) were "
            "not scanned: neither resolves this product's dependencies."
        ),
    ),
    TrackedLine(
        "product-foundation",
        "2026-11-20_architecture-templates-state-what-they-were-written-from",
        9,
        {Check.DEPENDENCY_AUDIT},
        (
            "- The dependency audit did not run: the product has no `docs/nfdr.md` under its "
            "`Product path:` (`.claude`), so the NFDR names no dependency audit. `osv-scanner` ran "
            "in its place over the instance lockfile and reported no advisory (`## Dependency "
            "audit`)."
        ),
    ),
    TrackedLine(
        "product-foundation",
        "2026-11-20_architecture-templates-state-what-they-were-written-from",
        12,
        set(),
        (
            "skipped — the NFDR names no dependency audit. The card's `Product path:` is "
            "`.claude`, which holds no `docs/` and so no `docs/nfdr.md`; the project's "
            "`project.md` says the project owns no `docs/{fdr,adr,nfdr}` of its own. No audit "
            "command was invented in its place. `osv-scanner` ran as the skill's own standing scan "
            "(below)."
        ),
    ),
    TrackedLine(
        "product-foundation",
        "2026-11-20_architecture-templates-state-what-they-were-written-from",
        22,
        set(),
        (
            "none — neither the audit (not run) nor osv-scanner reported one."
        ),
    ),
    TrackedLine(
        "product-foundation",
        "2026-11-20_fdr-templates-state-the-fdrs-inputs",
        9,
        {Check.DEPENDENCY_AUDIT},
        (
            "- The dependency audit did not run: the product has no NFDR. The card's `Product "
            "path:` is `.claude`, which holds no `docs/`, so no `docs/nfdr.md` names an audit "
            "command. `osv-scanner` ran in its place and reported nothing (`## Dependency audit`)."
        ),
    ),
    TrackedLine(
        "product-foundation",
        "2026-11-20_fdr-templates-state-the-fdrs-inputs",
        12,
        set(),
        (
            "skipped — the NFDR names no dependency audit. The product under `.claude` carries no "
            "`docs/nfdr.md` at all, so no `verified by:` line names an audit command, no window "
            "and no exception record. Nothing was invented in its place. `osv-scanner` ran on "
            "every run's terms (`## Scanners`) and is the only dependency check this run has."
        ),
    ),
    TrackedLine(
        "product-foundation",
        "2026-11-20_product-architecture-reads-what-exists",
        12,
        set(),
        (
            "skipped — the NFDR names no dependency audit. The card's `Product path:` is "
            "`.claude`, and `.claude/docs/` holds no `nfdr.md`, so the product is read as one that "
            "names no audit, no window and no threat classes. `osv-scanner` ran in its place on "
            "every dependency set the product resolves (`## Scanners`), and no advisory was "
            "reported, so nothing was fixed, excepted or left on the dependency side."
        ),
    ),
    TrackedLine(
        "product-foundation",
        "2026-11-25_architect-asks-the-owner-only-their-own-technical-choices",
        9,
        {Check.DEPENDENCY_AUDIT},
        (
            "- The dependency audit did not run: the product has no `docs/nfdr.md` (its `Product "
            "path:` is the nominal `.claude`, which carries no `docs/`), so the NFDR names no "
            "dependency audit and none ran. `osv-scanner` ran over the one dependency set the "
            "change's code resolves against and found nothing (`## Dependency audit`, `## "
            "Scanners`)."
        ),
    ),
    TrackedLine(
        "product-foundation",
        "2026-11-28_the-card-names-the-unit-tier-command",
        13,
        set(),
        (
            "Skipped — the NFDR names no dependency audit. `product-foundation`'s card reads "
            "`**Product path:** .claude`, and neither `.claude/docs/nfdr.md` nor `docs/nfdr.md` "
            "exists in the change's worktree, so the product is read as one that names no audit, "
            "no window and no threat classes. No audit command was invented in its place. "
            "`osv-scanner` ran as this skill's own scanner (below), and no exception record or "
            "upkeep row was needed, because it reported no advisory."
        ),
    ),
    TrackedLine(
        "product-foundation",
        "2026-11-28_the-card-skill-agrees-with-its-unit-tier-rule",
        12,
        set(),
        (
            "Skipped — the NFDR names no dependency audit. The product's card "
            "(`system/projects/product-foundation/project.md`) "  # test-isolation: allowed — text
            "binds `Product path: .claude`, which holds no `docs/` and so no `docs/nfdr.md` on the "
            "change's branch at `3e74a9d5d`. No audit command was invented in its place "
            "(`<CORE>/prompts/senior_engineer_repair_dependencies.md` § *The audit command is the "
            "product's, not yours*). `osv-scanner` ran on its own, as on every run; see `## "
            "Scanners`."
        ),
    ),
    TrackedLine(
        "product-foundation",
        "2026-12-01_the-card-skill-says-what-the-skeleton-and-step-3-really-do",
        12,
        set(),
        (
            "Skipped — the NFDR names no dependency audit. The product's `Product path:` is the "
            "nominal `.claude`, under which no `docs/nfdr.md` exists (the card's own comment says "
            "the project carries no `docs/{fdr,adr,nfdr}` of its own). No command was invented in "
            "its place. `osv-scanner` ran as it does on every run (below) and reported no advisory."
        ),
    ),
    TrackedLine(
        "product-foundation",
        "2026-12-02_a-root-binary-crate-unit-is-placed-whole-or-refused",
        9,
        {Check.DEPENDENCY_AUDIT},
        (
            "- The dependency audit did not run: the product has no `docs/nfdr.md` under its "
            "`Product path:` (`.claude`), so the NFDR names no dependency audit, no exception "
            "window and no threat classes. `osv-scanner` ran in its place over the one dependency "
            "set the change's code runs on (below) and found nothing. Detailed in `## Dependency "
            "audit`."
        ),
    ),
    TrackedLine(
        "product-foundation",
        "2026-12-02_a-root-crate-unit-is-placed-whole-or-refused",
        9,
        {Check.DEPENDENCY_AUDIT},
        (
            "- The dependency audit did not run: the product has no `docs/nfdr.md` — the card's "
            "`Product path:` is the nominal `.claude`, which holds no `docs/` folder — so the NFDR "
            "names no dependency audit, and none ran. `osv-scanner` ran in its place over the "
            "instance root's `uv.lock` and reported no advisory (`## Dependency audit`, `## "
            "Scanners`)."
        ),
    ),
    TrackedLine(
        "product-foundation",
        "2026-12-02_a-units-table-rust-product-gets-its-binary-crate",
        9,
        {Check.DEPENDENCY_AUDIT},
        (
            "- The dependency audit did not run: the product has no NFDR. The card's `Product "
            "path:` is `.claude`, and no `docs/nfdr.md` exists under it, so no audit command is "
            "named and none ran (`## Dependency audit`). `osv-scanner` ran in its place over the "
            "one dependency set the change's code runs on and found nothing (`## Scanners`)."
        ),
    ),
    TrackedLine(
        "product-foundation",
        "2026-12-02_javascript-files-its-unit-tier-apart",
        9,
        {Check.DEPENDENCY_AUDIT},
        (
            "- The dependency audit did not run: the card's product path, `.claude`, holds no "
            "`docs/nfdr.md`, so no audit, no window and no threat classes are named. `osv-scanner` "
            "ran in its place over the instance lockfile and found nothing (`## Dependency audit`, "
            "`## Scanners`)."
        ),
    ),
    TrackedLine(
        "product-foundation",
        "2026-12-02_rust-and-typescript-run-their-unit-tier-alone",
        12,
        set(),
        (
            "skipped — the NFDR names no dependency audit. The card's `Product path:` is "
            "`.claude`, which holds no `docs/nfdr.md`, so the product is read as one that names no "
            "audit, no window and no threat classes. `osv-scanner` ran in its place on every "
            "dependency set the product's own checks resolve (below), as this skill does on every "
            "run; that is not the NFDR's audit, and the PM decides whether this project should "
            "carry one."
        ),
    ),
    TrackedLine(
        "product-foundation",
        "2026-12-02_shell-gets-a-unit-tier-and-a-frame",
        9,
        {Check.DEPENDENCY_AUDIT},
        (
            "- The dependency audit did not run: the product has no `docs/nfdr.md` under its "
            "`Product path:` (`.claude`), so the NFDR names no dependency audit. `osv-scanner` ran "
            "in its place over the one dependency set this change's code runs under (see `## "
            "Dependency audit`) and found nothing, but that is this skill's own scan, not the "
            "audit the NFDR would name. A product without an NFDR has no audit to wire or to "
            "except against; whether this fdr-less machinery project should carry one is the PM's "
            "call."
        ),
    ),
    TrackedLine(
        "product-foundation",
        "2026-12-02_the-card-writes-language-roots",
        9,
        {Check.DEPENDENCY_AUDIT},
        (
            "- The dependency audit did not run: the product has no `docs/nfdr.md`, so no audit is "
            "named. The product card's `Product path:` is `.claude`, and neither it nor "
            "`system/projects/product-foundation/` "  # test-isolation: allowed — text
            "holds an NFDR. `osv-scanner` ran in its place over the one dependency set the "
            "product's suite resolves, and reported nothing (see `## Dependency audit` and `## "
            "Scanners`)."
        ),
    ),
    TrackedLine(
        "product-foundation",
        "2026-12-02_the-launchers-header-says-only-what-its-refusals-do",
        9,
        {Check.DEPENDENCY_AUDIT},
        (
            "- The dependency audit did not run: the product has no `docs/nfdr.md` under its "
            "`Product path:` (`.claude`), so the NFDR names no dependency audit. `osv-scanner` ran "
            "in its stead and reported no advisory (`## Dependency audit`)."
        ),
    ),
    TrackedLine(
        "product-foundation",
        "2026-12-02_the-launchers-header-says-only-what-its-refusals-do",
        13,
        set(),
        (
            "skipped — the NFDR names no dependency audit. The project card's `Product path:` is "
            "`.claude`, and no `docs/nfdr.md` exists under it, so the product is read as one that "
            "names no audit, no window and no threat classes (SKILL.md § 1). No audit command was "
            "invented. `osv-scanner` ran as the skill's own scanner (below) and found nothing, "
            "before and after — no repair was made, so the set it scanned is the set the branch "
            "seals."
        ),
    ),
    TrackedLine(
        "product-planning",
        "2026-11-20_the-cut-slices-without-an-sdd",
        12,
        set(),
        (
            "skipped — the NFDR names no dependency audit. The project card's `Product path:` is "
            "`.claude`, and no `docs/nfdr.md` exists under it, so the product is read as one that "
            "names no audit, no window and no threat classes. No command was invented in its "
            "place. `osv-scanner` ran beside it (`## Scanners`)."
        ),
    ),
    TrackedLine(
        "tracker17",
        "2026-11-12_failed-action-path-non-text-byte",
        14,
        set(),
        (
            "skipped — the NFDR names no dependency audit. QC-40 is a review gate (`## 10. "
            "Verification map`: \"QC-12, QC-25, QC-26, QC-27, QC-40, QC-41 and QC-60 are review "
            "gates and have no row\"), and its text says no audit command exists for this product. "
            "No command was invented in its place; `osv-scanner` ran on this skill's own rule, "
            "beside the absent audit and not as it (below)."
        ),
    ),
    TrackedLine(
        "tracker17",
        "2026-11-12_failed-action-path-non-text-byte",
        30,
        set(),
        (
            "| none | — | — | — | neither the audit (which did not run) nor osv-scanner reported "
            "one | — |"
        ),
    ),
    TrackedLine(
        "tracker17",
        "2026-11-13_behave-import-walk",
        12,
        set(),
        (
            "skipped — the NFDR names no dependency audit. QC-40's *verified by* places the "
            "advisory check at the `development-design` review and says in its own words that no "
            "audit command exists for this product. No command was invented in its place; "
            "`osv-scanner` ran beside it as this skill requires (below), and reported no advisory "
            "against either lock file."
        ),
    ),
    TrackedLine(
        "tracker17",
        "2026-11-13_ignored-sigint-timing",
        9,
        {Check.DEPENDENCY_AUDIT},
        (
            "- The dependency audit did not run: the product's NFDR names no dependency audit — "
            "`docs/nfdr.md` QC-40 says \"no audit command exists for this product: the Python "
            "packet names none and tracker17 installs none\" (RN-10). Detailed under `## "
            "Dependency audit`. `osv-scanner` ran in its place on every lockfile and reported "
            "nothing, but it is not the audit the NFDR names."
        ),
    ),
    TrackedLine(
        "tracker17",
        "2026-11-13_pins-test-reads-behave-lock",
        9,
        {Check.DEPENDENCY_AUDIT},
        (
            "- The dependency audit did not run: the NFDR names no dependency audit. "
            "`docs/nfdr.md` QC-40's tail says \"no audit command exists for this product: the "
            "Python packet names none and tracker17 installs none\", and § 10 carries no audit "
            "row. Detailed under `## Dependency audit`. `osv-scanner` ran in its place for this "
            "review only and reported nothing; it is not the audit the NFDR owes."
        ),
    ),
    TrackedLine(
        "tracker17",
        "2026-11-13_pins-test-reads-behave-lock",
        12,
        set(),
        (
            "Skipped — the NFDR names no dependency audit. Read in the change's worktree at "
            "`43b4a6135`: `docs/nfdr.md` § 2 QC-40, *verified by*, ends \"No command can measure a "
            "window, and no audit command exists for this product: the Python packet names none "
            "and tracker17 installs none\", RN-10 says the same, and § 10's verification map lists "
            "QC-40 among the review gates with no row. No command was invented in its place. The "
            "product's dependency sets were still scanned by `osv-scanner` (next section)."
        ),
    ),
    TrackedLine(
        "tracker17",
        "2026-11-13_summary-shows-due-today",
        13,
        set(),
        (
            "Skipped — the NFDR names no dependency audit. `products/tracker17/docs/nfdr.md` § 2 "
            "*Security*, QC-40 (B-4, setup), is the product's one supply-chain obligation, and its "
            "*verified by* is a review at `development-design`, not a command. No command was "
            "invented in its place. `osv-scanner` ran over the product's dependency sets as this "
            "skill's own run (below) and found nothing to answer."
        ),
    ),
    TrackedLine(
        "tracker17",
        "2026-11-13_walk-skips-by-name",
        13,
        set(),
        (
            "Skipped — the NFDR names no dependency audit. `products/tracker17/docs/nfdr.md` § 2 "
            "*Security*, QC-40 (B-4, setup), holds the product's one supply-chain obligation, and "
            "its *verified by* is a review at `development-design`, not a command: \"No command "
            "can measure a window, and no audit command exists for this product: the Python packet "
            "names none and tracker17 installs none\". § 10 *Verification map* lists QC-40 among "
            "the entries that \"are review gates and have no row\". No command was invented in its "
            "place. `osv-scanner` ran over the product's dependency sets as this skill's own run "
            "(below), and found nothing to answer."
        ),
    ),
)


def test_the_tracked_lines_alone_are_evidence_through_all_four_checks():
    assert evidenced_checks(outside_every_own_place("## Not checked")) == set(Check)


def test_the_tracked_skipped_audit_line_that_says_osv_scanner_ran_keeps_osv_scanner():
    report = "\n".join(
        ["## Dependency audit", "", DEV_SKILLS_AUDIT, "", "## Scanners", "", DEV_SKILLS_OSV, ""]
    )

    assert evidenced_checks(report) == {Check.OSV_SCANNER}


def test_the_tracked_line_saying_semgrep_did_not_run_withholds_it():
    report = "\n".join(["## Scanners", "", DEV_SKILLS_SEMGREP, "", SEMGREP_DID_NOT_RUN, ""])

    assert evidenced_checks(report) == set()


@pytest.mark.parametrize("line", EXAMPLE_LINES, ids=line_id)
def test_tracked_example_line_withholds_only_what_it_is_about(line):
    report = outside_every_own_place(line.text)

    assert evidenced_checks(report) == set(Check) - line.said_not_run


@pytest.mark.parametrize("line", CARRIED_LINES, ids=line_id)
def test_carried_tracked_line_counts_against_no_check_it_is_not_said_of(line):
    report = outside_every_own_place(line.text)

    assert evidenced_checks(report) == set(Check) - line.said_not_run


def not_checked(line: str) -> str:
    return scanners(OSV_CLEAN, GITLEAKS_CLEAN, SEMGREP_CLEAN) + section("Not checked", line)


ALL_SCANNERS = {Check.OSV_SCANNER, Check.GITLEAKS, Check.SEMGREP}


@pytest.mark.parametrize(
    "line",
    [
        "osv-scanner: skipped",
        "osv-scanner — skipped",
        "- osv-scanner: did not run",
        "- osv-scanner — did not run",
        "- osv-scanner: was not run",
        "- **osv-scanner:** skipped",
        "osv-scanner — which was skipped",
    ],
)
def test_not_run_words_after_a_colon_or_dash_withhold_the_label(line):
    assert evidenced_checks(not_checked(line)) == ALL_SCANNERS - {Check.OSV_SCANNER}


def test_skipped_before_the_name_withholds_it():
    report = not_checked("skipped osv-scanner")

    assert evidenced_checks(report) == ALL_SCANNERS - {Check.OSV_SCANNER}


@pytest.mark.parametrize(
    "line", ["- Not run: osv-scanner, gitleaks", "Skipped: osv-scanner, gitleaks"]
)
def test_a_not_run_label_withholds_the_checks_it_lists(line):
    assert evidenced_checks(not_checked(line)) == {Check.SEMGREP}


def test_a_table_row_ending_skipped_withholds_the_check_it_names():
    report = not_checked("| osv-scanner | 2.7.0 | skipped |")

    assert evidenced_checks(report) == ALL_SCANNERS - {Check.OSV_SCANNER}


@pytest.mark.parametrize(
    "line",
    [
        "- osv-scanner ran once. It has been skipped since.",
        "- osv-scanner ran once; they were not run again.",
    ],
    ids=["several-auxiliaries", "they"],
)
def test_a_pronoun_keeps_its_referent(line):
    assert evidenced_checks(not_checked(line)) == ALL_SCANNERS - {Check.OSV_SCANNER}


@pytest.mark.parametrize(
    "line",
    [
        "the sweep (osv-scanner skipped) ran",
        "the sweep (skipped for osv-scanner) ran",
        "a (b (c) skipped osv-scanner) d",
    ],
    ids=["name-before", "name-after", "nested"],
)
def test_words_inside_brackets_are_said_of_what_the_brackets_hold(line):
    assert evidenced_checks(not_checked(line)) == ALL_SCANNERS - {Check.OSV_SCANNER}


def test_words_inside_brackets_are_not_said_of_what_follows_them():
    report = not_checked("the sweep (skipped) came before osv-scanner")

    assert evidenced_checks(report) == ALL_SCANNERS


def test_a_bracket_left_open_ends_at_its_clause():
    report = not_checked("the sweep (skipped for gitleaks; osv-scanner ran")

    assert evidenced_checks(report) == ALL_SCANNERS - {Check.GITLEAKS}


@pytest.mark.parametrize(
    "line",
    [
        "Semgrep CE scanned 40 files, 0 skipped",
        "Semgrep CE ran; none of the files was skipped",
        "Semgrep CE found that none of the files were skipped",
    ],
    ids=["zero-count", "none-after-a-semicolon", "none-in-the-clause"],
)
def test_nothing_skipped_keeps_the_check(line):
    assert evidenced_checks(not_checked(line)) == ALL_SCANNERS


@pytest.mark.parametrize(
    "line",
    [
        "Semgrep CE scanned 40 files, 10 skipped",
        "Semgrep CE scanned them all but 1,000 skipped",
    ],
)
def test_a_count_ending_in_zero_is_not_nothing_skipped(line):
    assert evidenced_checks(not_checked(line)) == ALL_SCANNERS - {Check.SEMGREP}


@pytest.mark.parametrize(
    "line",
    ["Semgrep CE found 0 files and was not run", "Semgrep CE ran on none of them and was not run"],
    ids=["zero", "none"],
)
def test_nothing_skipped_never_clears_not_run(line):
    assert evidenced_checks(not_checked(line)) == ALL_SCANNERS - {Check.SEMGREP}


@pytest.mark.parametrize(
    ("line", "skipped"),
    [
        ("none of the change's files are Python, so Semgrep was skipped", Check.SEMGREP),
        ("- None of the lock files changed and osv-scanner was skipped.", Check.OSV_SCANNER),
        ("none of the findings were new, so gitleaks and Semgrep were skipped", Check.GITLEAKS),
    ],
    ids=["comma-so", "and", "a-list"],
)
def test_a_none_said_of_something_else_does_not_clear_the_check_said_skipped(line, skipped):
    # CP-2365.3: only a line that says the part skipped is nothing clears its `skipped`. These say
    # the named check was skipped; `none` is said of files, lock files or findings.
    assert skipped not in evidenced_checks(not_checked(line))


def test_two_clauses_withhold_only_the_one_said_not_to_run():
    report = not_checked("- osv-scanner ran. gitleaks did not run")

    assert evidenced_checks(report) == ALL_SCANNERS - {Check.GITLEAKS}


# The written lines of the stated rule's examples, then readings the rule states beyond them. A
# case id names the spec rule or design item it holds the tool to.
WRITTEN_EXAMPLES = (
    ("CP-2385.2-names-the-check", "none of Semgrep's files were skipped", {Check.SEMGREP}),
    (
        "CP-2385.2-comma-so",
        "none of the files are Python, so Semgrep was skipped",
        {Check.SEMGREP},
    ),
    (
        "CP-2385.2-semicolon",
        "none of the files are Python; Semgrep was skipped",
        {Check.SEMGREP},
    ),
    (
        "CP-2385.2-none-of-the-code",
        "Semgrep ran over the tree and none of the change's code was skipped.",
        set(),
    ),
    ("CP-2385.1-zero-after-a-label", "osv-scanner: 0 skipped", set()),
    ("CP-2385.1-zero-first", "0 skipped by osv-scanner", set()),
    ("CP-2385.1-ten", "10 skipped by osv-scanner", {Check.OSV_SCANNER}),
    ("CP-2385.1-one-comma-zero", "1,0 skipped osv-scanner", {Check.OSV_SCANNER}),
    ("CP-2384.3-table-row", "| osv-scanner | 2.7.0 | skipped |", {Check.OSV_SCANNER}),
    (
        "CP-2384.3-table-row-two-checks",
        "| osv-scanner | 2.7.0 | ran | gitleaks | skipped |",
        {Check.OSV_SCANNER, Check.GITLEAKS},
    ),
    (
        "CP-2384.3-words-do-not-open",
        "gitleaks ran | osv-scanner ran | the suite was skipped",
        set(),
    ),
    ("CP-2384.3-which", "osv-scanner ran; which was skipped", {Check.OSV_SCANNER}),
    ("CP-2384.3-helping-word", "osv-scanner ran; has skipped", {Check.OSV_SCANNER}),
    ("CP-2384.3-en-dash", "osv-scanner ran – skipped", {Check.OSV_SCANNER}),
    ("CP-2384.3-exclamation", "osv-scanner ran! Skipped", {Check.OSV_SCANNER}),
    ("CP-2384.3-will-is-no-helping-word", "osv-scanner ran; will be skipped", set()),
    ("CP-2384.3-another-subject", "osv-scanner ran; the suite was skipped", set()),
    (
        "CP-2384.4-label",
        "Skipped: osv-scanner, gitleaks.",
        {Check.OSV_SCANNER, Check.GITLEAKS},
    ),
    (
        "CP-2384.4-list-mark",
        "- Skipped: osv-scanner and gitleaks",
        {Check.OSV_SCANNER, Check.GITLEAKS},
    ),
    ("CP-2384.4-label-with-a-subject", "Skipped: the suite. gitleaks ran.", set()),
    (
        "CP-2384.5-it",
        "osv-scanner read uv.lock. It was not run over products/x/uv.lock.",
        {Check.OSV_SCANNER},
    ),
    ("CP-2384.5-they", "osv-scanner ran. They have not run since", {Check.OSV_SCANNER}),
    (
        "CP-2384.2-words-inside",
        "gitleaks (osv-scanner was skipped) ran",
        {Check.OSV_SCANNER, Check.GITLEAKS},
    ),
    (
        "CP-2384.2-bracket-opens-in-another-piece",
        "(osv-scanner ran; gitleaks skipped)",
        {Check.GITLEAKS},
    ),
    ("CP-2384.1-colon-without-space", "osv-scanner:skipped", {Check.OSV_SCANNER}),
    ("item-6a-which-before-the-label-colon", "Skipped which: osv-scanner", {Check.OSV_SCANNER}),
    (
        "item-7b-first-none",
        "none of osv-scanner's inputs changed and none of its files were skipped",
        {Check.OSV_SCANNER},
    ),
    ("item-3-tab-ends-a-sentence", "gitleaks ran.\tthe suite was skipped", set()),
    ("item-1-tab-between-not-and-run", "osv-scanner was not\trun", {Check.OSV_SCANNER}),
    (
        "item-4-innermost-bracket-ends-the-stretch",
        "gitleaks (the suite (every test was skipped) osv-scanner ran)",
        {Check.GITLEAKS},
    ),
    (
        "item-7b-names-the-audit",
        "none of the dependency audit's files were skipped",
        {Check.DEPENDENCY_AUDIT},
    ),
    ("item-7b-names-gitleaks", "none of gitleaks's files were skipped", {Check.GITLEAKS}),
)


@pytest.mark.parametrize(
    ("line", "withheld"),
    [pytest.param(line, withheld, id=name) for name, line, withheld in WRITTEN_EXAMPLES],
)
def test_written_example_line_withholds_what_the_stated_rule_says(line, withheld):
    assert evidenced_checks(outside_every_own_place(line)) == set(Check) - withheld


# Readings the printed statements state that no written example above holds: every one of the
# twelve helping words, the cuts that need whitespace, what may stand before a clearing `0`, and a
# `none` that clears only as a whole word in the words' own piece. Each case either withholds or
# keeps a check on a line that does not say that check did not run (CP-2389).
HELPING_WORDS = (
    "was", "were", "is", "are", "did", "does", "do", "could", "has", "have", "had", "been"
)
STATED_READINGS = (
    *(
        (f"helping-word-{word}", f"osv-scanner ran; {word} skipped", {Check.OSV_SCANNER})
        for word in HELPING_WORDS
    ),
    ("question-mark-cuts", "gitleaks ran? the suite was skipped", set()),
    (
        "dash-without-whitespace-after-does-not-cut",
        "gitleaks ran —the suite was skipped",
        {Check.GITLEAKS},
    ),
    ("upper-case-none-clears", "Semgrep CE ran; NONE of the files WERE skipped", set()),
    (
        "upper-case-which-and-helping-word",
        "osv-scanner ran; WHICH WAS skipped",
        {Check.OSV_SCANNER},
    ),
    ("zero-after-a-dot", "1.0 skipped by osv-scanner", {Check.OSV_SCANNER}),
    ("zero-after-an-underscore", "x_0 skipped by osv-scanner", {Check.OSV_SCANNER}),
    ("zero-after-a-letter", "v0 skipped by osv-scanner", {Check.OSV_SCANNER}),
    ("zero-then-a-tab", "0\tskipped by osv-scanner", set()),
    ("none-is-a-whole-word", "Semgrep CE ran and nonetheless was skipped", {Check.SEMGREP}),
    (
        "none-in-the-piece-before-clears-nothing",
        "Semgrep CE read none of them; was skipped",
        {Check.SEMGREP},
    ),
    (
        "opening-words-take-one-piece-back",
        "osv-scanner ran. gitleaks ran; skipped",
        {Check.GITLEAKS},
    ),
    ("label-with-a-helping-word", "Was skipped: osv-scanner", {Check.OSV_SCANNER}),
    ("none-names-osv-scanner", "none of osv-scanner's files were skipped", {Check.OSV_SCANNER}),
)


@pytest.mark.parametrize(
    ("line", "withheld"),
    [pytest.param(line, withheld, id=name) for name, line, withheld in STATED_READINGS],
)
def test_a_reading_the_printed_statements_state_is_the_tools(line, withheld):
    assert evidenced_checks(outside_every_own_place(line)) == set(Check) - withheld


# What joins a word and what parts one, as the printed statements state it: every line of the
# change's tested examples (CP-2398, CP-2399), the readings its design states beyond them, and the
# other letter and number character the statements name. No line here keeps a check because a word
# that would withhold it is joined to `_`, a letter or a digit: that reading stays unpinned.
WHOLE_WORD_READINGS = (
    ("CP-2398-bare-skipped", "osv-scanner was skipped", {Check.OSV_SCANNER}),
    ("CP-2398-none-clears", "gitleaks, none of the files was skipped", set()),
    (
        "CP-2398-underscored-none-is-not-none",
        "gitleaks, _none_ of the files was skipped",
        {Check.GITLEAKS},
    ),
    (
        "CP-2398-underscored-was-is-not-was",
        "gitleaks, none of the files _was_ skipped",
        {Check.GITLEAKS},
    ),
    ("CP-2398-words-open-their-piece", "osv-scanner ran; was skipped", {Check.OSV_SCANNER}),
    ("CP-2398-lone-underscore-before", "osv-scanner ran; _ was skipped", {Check.OSV_SCANNER}),
    ("CP-2398-asterisks-part-words", "osv-scanner was **skipped**", {Check.OSV_SCANNER}),
    ("CP-2398-backticks-part-words", "osv-scanner was `skipped`", {Check.OSV_SCANNER}),
    ("CP-2398-hyphen-parts-words", "osv-scanner was pre-skipped", {Check.OSV_SCANNER}),
    ("CP-2398-apostrophe-parts-words", "osv-scanner was skipped's", {Check.OSV_SCANNER}),
    ("CP-2398-name-inside-underscores", "_osv-scanner_ was skipped", {Check.OSV_SCANNER}),
    ("CP-2399-combining-accent-parts", "osv-scanner was skipped\u0301", {Check.OSV_SCANNER}),
    ("CP-2399-letter-before-zero", "osv-scanner é0 skipped", {Check.OSV_SCANNER}),
    ("CP-2399-cyrillic-letter-before-zero", "osv-scanner ж0 skipped", {Check.OSV_SCANNER}),
    ("CP-2399-fraction-before-zero", "osv-scanner ½0 skipped", {Check.OSV_SCANNER}),
    ("CP-2399-superscript-before-zero", "osv-scanner ²0 skipped", {Check.OSV_SCANNER}),
    ("CP-2399-hyphen-before-zero", "osv-scanner -0 skipped", set()),
    ("design-3.3-underscore-before-label-colon", "Skipped _: osv-scanner", {Check.OSV_SCANNER}),
    ("design-3.3-underscore-run-before", "osv-scanner ran; __ was skipped", {Check.OSV_SCANNER}),
    ("design-3.3-lone-accent-before", "osv-scanner ran; \u0301 skipped", {Check.OSV_SCANNER}),
    # Each other check's own statement quotes these two lines with its own name (CP-2400).
    (
        "CP-2400-dependency-audit-lone-underscore-before",
        "dependency audit ran; _ was skipped",
        {Check.DEPENDENCY_AUDIT},
    ),
    (
        "CP-2400-dependency-audit-name-inside-underscores",
        "_dependency audit_ was skipped",
        {Check.DEPENDENCY_AUDIT},
    ),
    ("CP-2400-semgrep-lone-underscore-before", "Semgrep ran; _ was skipped", {Check.SEMGREP}),
    ("CP-2400-semgrep-name-inside-underscores", "_Semgrep_ was skipped", {Check.SEMGREP}),
    ("CP-2400-gitleaks-lone-underscore-before", "gitleaks ran; _ was skipped", {Check.GITLEAKS}),
    ("CP-2400-gitleaks-name-inside-underscores", "_gitleaks_ was skipped", {Check.GITLEAKS}),
)


@pytest.mark.parametrize(
    ("line", "withheld"),
    [pytest.param(line, withheld, id=name) for name, line, withheld in WHOLE_WORD_READINGS],
)
def test_a_word_is_read_only_where_it_is_whole(line, withheld):
    assert evidenced_checks(outside_every_own_place(line)) == set(Check) - withheld
