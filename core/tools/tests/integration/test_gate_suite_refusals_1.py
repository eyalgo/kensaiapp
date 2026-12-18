"""Gate characterization cases: test_gate_suite_refusals_1."""

from __future__ import annotations

import os
from pathlib import Path
import pytest
import gate_suite
from gate_suite import RefusalCase
import errno

from testing.test_gate_suite_checks_support import (
    AMD64_FILE,
    AMD64_QUOTE,
    CLOSING_LINE,
    MISSING_QUOTE,
    failed_amd64_text,
    failed_override_text,
    mac_decision,
)

from testing.test_gate_suite_execution_support import (
    CARD_COMMAND,
    DASH,
    Harness,
    WORKTREE,
    container_raw,
    guest_raw,
    mac_raw,
    with_guest,
)

from testing.test_gate_suite_findings_support import (
    CI_FILE,
    CI_NONE,
    CI_UNREADABLE,
    CORE,
    PACKET_DIR,
    PRODUCTS_SHARE,
    candidate,
    ci_readable,
    container_override,
    raw_input,
    resolve,
    source,
)

from testing.test_gate_suite_resources_support import (
    run_cli,
)


def test_environment_declaration_precedes_all_output():
    harness = Harness()
    harness.run(raw=guest_raw())
    log = harness.events.log
    assert log[0] == ("stdout", "write", f"Environment: macos-guest {DASH} swift-guest\n")
    assert log[1] == ("stdout", "flush")
    assert all(entry[0] != "process" for entry in log[:2])
    assert harness.out.getvalue() == f"Environment: macos-guest {DASH} swift-guest\nsuite out\n"
    declarations = [line for line in harness.out.getvalue().splitlines()
                    if line.startswith("Environment:")]
    assert len(declarations) == 1

@pytest.mark.parametrize("raw,expected", [
    (lambda: guest_raw(), f"Environment: macos-guest {DASH} swift-guest"),
    (lambda: container_raw(), f"Environment: container {DASH} python:3.12, arm64"),
    (lambda: container_raw(amd64={"source": source(anchor="runs-on: ubuntu-latest")}),
     f"Environment: container {DASH} python:3.12, amd64"),
    (lambda: mac_raw(), f"Environment: owners-mac {DASH} no CI"),
])
def test_every_resolved_form_is_exact(raw, expected):
    harness = Harness()
    harness.run(raw=raw())
    assert harness.first_line == expected

def test_the_owners_ask_prints_its_own_cause_and_needs_no_sources():
    harness = Harness()
    result = harness.run(raw=None, owners_ask=True)
    assert harness.first_line == f"Environment: owners-mac {DASH} owner's ask"
    assert harness.processes.issued == [(["sh", "-c", CARD_COMMAND], WORKTREE)]
    assert result.status == 0

def test_suite_stdout_and_stderr_stay_separate_and_preserved():
    harness = Harness()
    harness.processes.suite = gate_suite.Completed(0, "line one\nline two\n", "warn\n")
    harness.run(raw=mac_raw())
    assert harness.out.getvalue() == f"Environment: owners-mac {DASH} no CI\nline one\nline two\n"
    assert harness.err.getvalue() == "warn\n"

EXEC_REFUSALS = [
    (lambda: raw_input(ci=ci_readable("windows")), "a platform other than macOS or Linux", "a"),
    (lambda: raw_input(languages=("swift",), candidates=[]),
     "no container default exists for swift", "c"),
    (lambda: raw_input(languages=("python", "shell")), "more than one container image", "d"),
    (lambda: raw_input(candidates=[candidate("python", tag="latest")]),
     "the version to tag python with cannot be determined", "e"),
    (lambda: raw_input(override={"environment": "neither", "source": source(anchor="jobs:")}),
     "can use neither the macOS guest nor a container, and name no environment", "f"),
    (lambda: raw_input(ci=CI_UNREADABLE),
     "the runner cannot be read from the product's CI configuration", "g"),
]

@pytest.mark.parametrize("raw,fragment,_case", EXEC_REFUSALS)
def test_refusal_prints_unresolved_and_issues_nothing(raw, fragment, _case):
    harness = Harness()
    result = harness.run(raw=raw())
    assert harness.first_line.startswith(f"Environment: unresolved {DASH} ")
    assert fragment in harness.first_line
    case_text = harness.first_line.split(f"unresolved {DASH} ", 1)[1]
    stderr = harness.err.getvalue().splitlines()
    assert stderr[0] == f"gate_suite: no environment resolves for project demo: {case_text}."
    assert stderr[-1] == "The test command was not run, on the owner's Mac or anywhere else."
    assert result.status != 0 and not result.suite_issued
    assert harness.processes.probes == [] and harness.processes.issued == []

def test_refusal_stderr_lists_the_platforms_the_images_and_the_failed_source():
    other = Harness()
    other.run(raw=raw_input(ci=ci_readable("windows")))
    lines = other.err.getvalue().splitlines()
    assert lines[1] == "The product's CI runs on: windows."
    assert lines[2] == OVERRIDE_WAY_LINE

    images = Harness()
    images.run(raw=raw_input(languages=("python", "shell")))
    assert ("The container images the product's languages call for: python:3.12 for python, "
            "ubuntu:24.04 for shell.") in images.err.getvalue().splitlines()

    unreadable = Harness()
    unreadable.run(raw=raw_input(ci=CI_UNREADABLE))
    lines = unreadable.err.getvalue().splitlines()
    assert lines[1] == ("To run it, read the runner from the product's CI configuration and "
                        "supply it with its source, or have the owner ask for the owner's Mac.")

    failed = Harness()
    failed.run(raw=raw_input(ci={"finding": "readable", "runners": [
        {"platform": "linux", "source": source(anchor="runs-on: nothing-like-this")}]}))
    assert (f'{CI_FILE} does not contain the text the input quotes from it: '
            f'"runs-on: nothing-like-this".') in failed.err.getvalue().splitlines()

def test_a_refusal_with_no_inputs_at_all_is_the_unreadable_runner_case():
    harness = Harness()
    harness.run(raw=None)
    assert "the runner cannot be read" in harness.first_line
    assert harness.processes.issued == []

OVERRIDE_WAY_LINE = (
    "To run it, record one environment for the product: a container image on its project card's "
    "`Gate image:` line, or an override in its decision files, never both. Or have the owner ask "
    "for the owner's Mac.")

NEITHER_TEXT = ("the product's decision files say it can use neither the macOS guest nor a "
                "container, and name no environment")

NO_LANGUAGE_TEXT = ("the product's CI runs on Linux, no container default can be chosen because "
                    "no language was resolved for the product, and the product's decision files "
                    "record no override")

FAILED_DETAIL = f'{CI_FILE} does not contain the text the input quotes from it: "{MISSING_QUOTE}".'

def assert_refused_without_running(harness: Harness, result) -> None:
    assert result.status == 1 and not result.suite_issued
    assert harness.processes.probes == [] and harness.processes.issued == []
    assert harness.processes.pipes == []

def test_empty_language_linux_refusal_names_no_language():
    harness = Harness()
    harness.files.tracked = ["notes.txt"]
    raw = raw_input(languages=(), candidates=[])
    raw["languages"] = {"declared": None, "invoked": None}
    result = harness.run(raw=raw)
    stdout = harness.out.getvalue()
    assert "for ," not in stdout and ", ," not in stdout
    assert stdout == f"Environment: unresolved {DASH} {NO_LANGUAGE_TEXT}\n"
    assert harness.err.getvalue().splitlines() == [
        f"gate_suite: no environment resolves for project demo: {NO_LANGUAGE_TEXT}.",
        OVERRIDE_WAY_LINE, CLOSING_LINE]
    assert_refused_without_running(harness, result)

def test_nonempty_no_default_refusal_retains_language_order():
    harness = Harness()
    result = harness.run(raw=raw_input(languages=("swift", "zig", "mystery"), candidates=[]))
    text = ("the product's CI runs on Linux, no container default exists for swift, zig, "
            "mystery, and the product's decision files record no override")
    assert harness.out.getvalue() == f"Environment: unresolved {DASH} {text}\n"
    assert harness.err.getvalue().splitlines() == [
        f"gate_suite: no environment resolves for project demo: {text}.",
        OVERRIDE_WAY_LINE, CLOSING_LINE]
    assert "no language was resolved" not in harness.out.getvalue()
    assert_refused_without_running(harness, result)

def failed_override(kind: str, src: dict) -> dict:
    return {"container": lambda: container_override(source=src),
            "neither": lambda: {"environment": "neither", "source": src},
            "macos-guest": lambda: {"environment": "macos-guest", "source": src},
            "owners-mac": lambda: {"environment": "owners-mac", "source": src}}[kind]()

@pytest.mark.parametrize("kind", ["container", "neither", "macos-guest", "owners-mac"])
def test_failed_override_refusal_names_its_source(kind):
    harness = Harness()
    result = harness.run(raw=raw_input(
        override=failed_override(kind, source(anchor=MISSING_QUOTE))))
    stdout = harness.out.getvalue()
    assert CI_FILE in stdout and NEITHER_TEXT not in stdout
    assert stdout == f"Environment: unresolved {DASH} {failed_override_text(CI_FILE)}\n"
    assert harness.err.getvalue().splitlines() == [
        f"gate_suite: no environment resolves for project demo: {failed_override_text(CI_FILE)}.",
        FAILED_DETAIL, OVERRIDE_WAY_LINE, CLOSING_LINE]
    assert_refused_without_running(harness, result)

def test_failed_override_refusal_names_an_absent_source():
    harness = Harness()
    gone = source("docs/decisions/absent.md", MISSING_QUOTE)
    result = harness.run(raw=raw_input(override=container_override(source=gone)))
    assert harness.out.getvalue() == (
        f"Environment: unresolved {DASH} {failed_override_text('docs/decisions/absent.md')}\n")
    assert harness.err.getvalue().splitlines() == [
        "gate_suite: no environment resolves for project demo: "
        f"{failed_override_text('docs/decisions/absent.md')}.",
        f'docs/decisions/absent.md does not contain the text the input quotes from it: '
        f'"{MISSING_QUOTE}".', OVERRIDE_WAY_LINE, CLOSING_LINE]
    assert_refused_without_running(harness, result)

def test_failed_override_refusal_preserves_an_alternate_source_name():
    harness = Harness()
    harness.files.files[Path(harness.contract["product_worktree"]) / "docs/decisions/env.md"] = (
        "an environment note\n")
    elsewhere = source("docs/decisions/env.md", MISSING_QUOTE)
    result = harness.run(raw=raw_input(override=container_override(source=elsewhere)))
    text = failed_override_text("docs/decisions/env.md")
    assert harness.out.getvalue() == f"Environment: unresolved {DASH} {text}\n"
    assert harness.err.getvalue().splitlines()[1] == (
        f'docs/decisions/env.md does not contain the text the input quotes from it: '
        f'"{MISSING_QUOTE}".')
    assert_refused_without_running(harness, result)

    rooted = Harness()
    in_core = source("doctrine/engineering/languages/README.md", MISSING_QUOTE, root="core")
    result = rooted.run(raw=raw_input(override=container_override(source=in_core)))
    text = failed_override_text("doctrine/engineering/languages/README.md")
    assert rooted.out.getvalue() == f"Environment: unresolved {DASH} {text}\n"
    assert "/work/core" not in rooted.out.getvalue() + rooted.err.getvalue()
    assert rooted.err.getvalue().splitlines()[1] == (
        f'doctrine/engineering/languages/README.md does not contain the text the input quotes '
        f'from it: "{MISSING_QUOTE}".')
    assert_refused_without_running(rooted, result)

@pytest.mark.parametrize("override", [None, "container"])
def test_failed_amd64_source_names_its_file(override):
    harness = Harness()
    raw = raw_input(amd64={"source": source(AMD64_FILE, AMD64_QUOTE)},
                    override=container_override() if override else None)
    result = harness.run(raw=raw)
    text = failed_amd64_text(AMD64_FILE)
    assert harness.out.getvalue() == f"Environment: unresolved {DASH} {text}\n"
    assert NEITHER_TEXT not in harness.out.getvalue() + harness.err.getvalue()
    assert harness.err.getvalue().splitlines() == [
        f"gate_suite: no environment resolves for project demo: {text}.",
        f'{AMD64_FILE} does not contain the text the input quotes from it: "{AMD64_QUOTE}".',
        OVERRIDE_WAY_LINE, CLOSING_LINE]
    assert_refused_without_running(harness, result)

def test_failed_amd64_source_gets_its_own_refusal_case():
    refused = resolve(raw_input(amd64={"source": source(AMD64_FILE, AMD64_QUOTE)}))
    assert refused.case is RefusalCase.FAILED_AMD64_SOURCE
    assert [found.file for found in refused.failed_sources] == [AMD64_FILE]
    neither = resolve(raw_input(override={"environment": "neither",
                                          "source": source(anchor="jobs:")}))
    assert neither.case is RefusalCase.DECISIONS_RULE_OUT_BOTH

def test_an_explicit_container_architecture_never_reaches_a_failing_amd64_source():
    harness = Harness()
    raw = raw_input(amd64={"source": source(AMD64_FILE, AMD64_QUOTE)},
                    override=container_override(architecture="arm64"))
    result = harness.run(raw=raw)
    assert harness.first_line == f"Environment: container {DASH} ghcr.io/acme/builder:7.1, arm64"
    assert result.status == 0 and harness.err.getvalue() == ""

def test_failed_override_does_not_override_earlier_environment_selection():
    bad = container_override(source=source(anchor=MISSING_QUOTE))
    unreadable = Harness()
    result = unreadable.run(raw=raw_input(ci=CI_UNREADABLE, override=bad))
    text = "the runner cannot be read from the product's CI configuration"
    assert unreadable.out.getvalue() == f"Environment: unresolved {DASH} {text}\n"
    assert unreadable.err.getvalue().splitlines() == [
        f"gate_suite: no environment resolves for project demo: {text}.",
        "To run it, read the runner from the product's CI configuration and supply it with its "
        "source, or have the owner ask for the owner's Mac.", CLOSING_LINE]
    assert_refused_without_running(unreadable, result)

    for raw, owners_ask in [(raw_input(ci=CI_NONE, override=bad), False),
                            (raw_input(override=bad), True)]:
        asked = Harness()
        result = asked.run(raw=raw, owners_ask=owners_ask)
        assert asked.first_line.startswith(f"Environment: owners-mac {DASH} ")
        assert asked.processes.issued == [(["sh", "-c", CARD_COMMAND], WORKTREE)]
        assert result.status == 0 and result.suite_issued

def test_failed_override_refusal_names_its_source_whatever_platform_ci_reads():
    # CP-695 holds on any readable CI: the override is read before the CI's platform is.
    harness = Harness()
    result = harness.run(raw=raw_input(
        ci=ci_readable("macos"), languages=("swift",),
        override=container_override(source=source(anchor=MISSING_QUOTE))))
    assert harness.out.getvalue() == (
        f"Environment: unresolved {DASH} {failed_override_text(CI_FILE)}\n")
    assert harness.err.getvalue().splitlines() == [
        f"gate_suite: no environment resolves for project demo: {failed_override_text(CI_FILE)}.",
        FAILED_DETAIL, OVERRIDE_WAY_LINE, CLOSING_LINE]
    assert_refused_without_running(harness, result)

def test_failed_override_outranks_failed_amd64_source():
    # Both decision sources fail: the override's is the cause, so its text and only its
    # source line are printed (CP-695, CP-696).
    harness = Harness()
    result = harness.run(raw=raw_input(
        override=container_override(source=source(anchor=MISSING_QUOTE)),
        amd64={"source": source("docs/decisions/arch.md", "amd64 please")}))
    assert harness.out.getvalue() == (
        f"Environment: unresolved {DASH} {failed_override_text(CI_FILE)}\n")
    assert harness.err.getvalue().splitlines() == [
        f"gate_suite: no environment resolves for project demo: {failed_override_text(CI_FILE)}.",
        FAILED_DETAIL, OVERRIDE_WAY_LINE, CLOSING_LINE]
    assert_refused_without_running(harness, result)

def test_other_refusals_keep_exact_output(tmp_path):
    # Valid neither: the text of the decision files ruling out both environments.
    neither = Harness()
    result = neither.run(raw=raw_input(
        override={"environment": "neither", "source": source(anchor="jobs:")}))
    assert neither.out.getvalue() == f"Environment: unresolved {DASH} {NEITHER_TEXT}\n"
    assert neither.err.getvalue().splitlines() == [
        f"gate_suite: no environment resolves for project demo: {NEITHER_TEXT}.",
        OVERRIDE_WAY_LINE, CLOSING_LINE]
    assert_refused_without_running(neither, result)

    # macOS guest with no toolchain named for the language.
    toolless = Harness()
    toolless.files.files[CORE / PACKET_DIR / "rust" / "environment.md"] = "no table\n"
    result = toolless.run(raw=raw_input(ci=ci_readable("macos"), languages=("rust",)))
    text = ("the product's CI runs on macOS, no macOS guest toolchain is named for rust, and "
            "the product's decision files record no override")
    assert toolless.out.getvalue() == f"Environment: unresolved {DASH} {text}\n"
    assert toolless.err.getvalue().splitlines() == [
        f"gate_suite: no environment resolves for project demo: {text}.",
        OVERRIDE_WAY_LINE, CLOSING_LINE]
    assert_refused_without_running(toolless, result)

    # A checkout under none of the guest's shares, in every share variant.
    checkout = ("gate_suite: this run's checkout, /work/instance/.worktrees/key1, is under none "
                "of the shares the macOS guest swift-guest is started with.")
    variants = {
        "no match": [
            checkout, "The shares the guest is started with: /work/products.",
            "The checkout has to be under one of those folders, or the guest has to be started "
            "with a share that holds it.", CLOSING_LINE],
        "absent": [
            checkout, "The guest is started with no shares. Each share is a --dir=<name>:<host "
            "folder> argument in its login job, <home>/Library/LaunchAgents/"
            "local.kensaiapp.macos-guest.plist.",
            CLOSING_LINE],
    }
    variants["empty"] = variants["absent"]
    guests = {"no match": {"name": "swift-guest", "shares": [PRODUCTS_SHARE]},
              "absent": {"name": "swift-guest"}, "empty": {"name": "swift-guest", "shares": []}}
    for name, guest in guests.items():
        unshared = with_guest(Harness(), guest)
        result = unshared.run(raw=guest_raw())
        assert unshared.out.getvalue() == f"Environment: macos-guest {DASH} swift-guest\n", name
        assert unshared.err.getvalue().splitlines() == variants[name], name
        assert result.status == 1 and not result.suite_issued, name
        assert unshared.processes.probes == [] and unshared.processes.issued == [], name

    # The lock that cannot be taken: a refusal of its own, with status 2.
    missing = tmp_path / "no-such-folder" / "guest.lock"
    locked = Harness(guest_lock=gate_suite.FileGuestLock(missing))
    assert run_cli(locked, "--gate", "close", inputs=guest_raw()) == 2
    assert locked.out.getvalue() == f"Environment: macos-guest {DASH} swift-guest\n"
    assert locked.err.getvalue() == (
        "gate_suite: the lock that lets one gate at a time run in the macOS guest cannot be "
        f"taken, at {missing}: {os.strerror(errno.ENOENT)}\n")
    assert locked.processes.probes == [] and locked.processes.issued == []

def test_original_formatter_calls_keep_their_meaning():
    swift = resolve(raw_input(languages=("swift", "mystery"), candidates=[]))
    text = ("the product's CI runs on Linux, no container default exists for swift, mystery, "
            "and the product's decision files record no override")
    assert gate_suite.refusal_case_text(swift) == text
    assert gate_suite.refusal_lines(swift) == [
        f"gate_suite: no environment resolves for project demo: {text}.",
        OVERRIDE_WAY_LINE, CLOSING_LINE]
    neither = resolve(raw_input(
        override={"environment": "neither", "source": source(anchor="jobs:")}))
    assert gate_suite.refusal_case_text(neither) == NEITHER_TEXT
    assert gate_suite.refusal_lines(neither) == [
        f"gate_suite: no environment resolves for project demo: {NEITHER_TEXT}.",
        OVERRIDE_WAY_LINE, CLOSING_LINE]

def test_formatter_accepts_checked_override_context():
    bad = source(anchor=MISSING_QUOTE)
    refused = resolve(raw_input(override=container_override(source=bad)))
    checked = refused.failed_sources[0]
    assert gate_suite.refusal_case_text(refused, failed_override_source=checked) == (
        failed_override_text(CI_FILE))
    assert gate_suite.refusal_case_text(refused) == NEITHER_TEXT
    # The context applies to its own refusal only.
    other = resolve(raw_input(languages=("swift",), candidates=[]))
    assert gate_suite.refusal_case_text(other, failed_override_source=checked) == (
        gate_suite.refusal_case_text(other))

def test_refusal_lines_accept_selected_case_text():
    refused = resolve(raw_input(override=container_override(source=source(anchor=MISSING_QUOTE))))
    chosen = failed_override_text(CI_FILE)
    assert gate_suite.refusal_lines(refused, case_text=chosen) == [
        f"gate_suite: no environment resolves for project demo: {chosen}.",
        FAILED_DETAIL, OVERRIDE_WAY_LINE, CLOSING_LINE]
    assert gate_suite.refusal_lines(refused)[1:] == gate_suite.refusal_lines(
        refused, case_text=chosen)[1:]

@pytest.mark.parametrize("ci", [ci_readable("linux"), ci_readable("macos"),
                                ci_readable("macos", "linux"), ci_readable("windows")])
@pytest.mark.parametrize("status", [0, 3])
def test_recorded_mac_decision_runs_the_cards_command(ci, status):
    harness = Harness()
    harness.processes.suite = gate_suite.Completed(status, "o\n", "e\n")
    result = harness.run(raw=raw_input(ci=ci, override=mac_decision()))
    assert harness.first_line == f"Environment: owners-mac {DASH} product's decision"
    assert harness.processes.issued == [(["sh", "-c", CARD_COMMAND], WORKTREE)]
    assert harness.processes.probes == [] and harness.processes.pipes == []
    assert harness.lock.holds == 0
    assert result.status == status and result.suite_issued
    assert harness.out.getvalue() == f"Environment: owners-mac {DASH} product's decision\no\n"
    assert harness.err.getvalue() == "e\n"

def test_recorded_mac_decision_keeps_existing_precedence():
    bad = mac_decision(source=source(anchor=MISSING_QUOTE))
    failed = Harness()
    result = failed.run(raw=raw_input(override=bad))
    assert failed.out.getvalue() == (
        f"Environment: unresolved {DASH} {failed_override_text(CI_FILE)}\n")
    assert_refused_without_running(failed, result)

    for ci in (CI_UNREADABLE, {"finding": "readable", "runners": []},
               {"finding": "readable", "runners": [
                   {"platform": "linux", "source": source(anchor=MISSING_QUOTE)}]}):
        unreadable = Harness()
        result = unreadable.run(raw=raw_input(ci=ci, override=mac_decision()))
        assert unreadable.first_line == (
            f"Environment: unresolved {DASH} the runner cannot be read from the product's CI "
            "configuration")
        assert_refused_without_running(unreadable, result)

    no_ci = Harness()
    no_ci.run(raw=raw_input(ci=CI_NONE, override=mac_decision()))
    assert no_ci.first_line == f"Environment: owners-mac {DASH} no CI"

    asked = Harness()
    asked.run(raw=raw_input(override=mac_decision()), owners_ask=True)
    assert asked.first_line == f"Environment: owners-mac {DASH} owner's ask"

@pytest.mark.parametrize("status", [0, 1, 2, 7, 137])
def test_suite_exit_is_propagated(status):
    harness = Harness()
    harness.processes.suite = gate_suite.Completed(status, "o\n", "e\n")
    result = harness.run(raw=mac_raw())
    assert result.status == status and result.suite_issued
    assert result.environment_line == f"Environment: owners-mac {DASH} no CI"
    assert (result.command, result.cwd) == (CARD_COMMAND, WORKTREE)
    assert (result.stdout, result.stderr) == ("o\n", "e\n")

def test_no_suite_policy_needs_no_sources_or_probes():
    harness = Harness(card="**Test command:** none   <!-- no code -->\n")
    result = harness.run(raw=None)
    assert harness.out.getvalue() == f"Environment: none {DASH} no suite\n"
    assert result.status == 0 and not result.suite_issued
    assert harness.processes.probes == [] and harness.processes.issued == []

def test_only_none_is_no_suite():
    harness = Harness(card="**Test command:** N/A\n")
    harness.run(raw=mac_raw())
    assert harness.processes.issued == [(["sh", "-c", "N/A"], WORKTREE)]
