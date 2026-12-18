"""Gate characterization cases: test_gate_suite_decisions_1."""

from __future__ import annotations

import copy
import dataclasses
from unittest.mock import call
import pytest
import gate_suite
from gate_suite import Architecture, EnvironmentKind, OwnersMacCause, RefusalCase
import io
import json

from testing.test_gate_suite_checks_support import (
    AMD64_FILE,
    AMD64_QUOTE,
    CHECK_INPUTS,
    CONTAINER_ENTRY,
    CheckHarness,
    DOES_NOT,
    FakeRecordReader,
    MISSING_QUOTE,
    OWES,
    OWNERS_MAC_ENTRY,
    RESOLVES,
    _parse,
    answer_line,
    check_paths,
    failed_override_text,
    mac_decision,
    nfdr,
    record_of,
    CHECK_RECORD,
    RECORD_FILE,
    stage_record,
)

from testing.test_gate_suite_execution_support import (
    CARD_COMMAND,
    DASH,
    Harness,
    WORKTREE,
    card_text,
)

from testing.test_gate_suite_findings_support import (
    CI_NONE,
    CI_UNREADABLE,
    CORE,
    FakeGuestJob,
    HOST_GUEST,
    PRODUCT,
    PROJECT,
    container,
    container_override,
    guest_override,
    raw_input,
    source,
    standard_files,
)

from testing.test_gate_suite_checks_support import no_processes


def _frozen_container() -> dict:
    return container_override()

def test_current_record_replaces_only_the_frozen_override():
    record = record_of(nfdr(OWNERS_MAC_ENTRY))
    frozen = raw_input(override=_frozen_container(), amd64={"source": source()},
                       languages=("python", "javascript"))
    snapshot = copy.deepcopy(frozen)
    without, with_record = _parse(frozen, None), _parse(frozen, record)
    assert frozen == snapshot
    assert without.override.kind is gate_suite.OverrideKind.CONTAINER
    assert with_record.override.kind is gate_suite.OverrideKind.OWNERS_MAC
    assert with_record.override.failed == ()
    assert dataclasses.replace(with_record, override=without.override) == without
    resolved = gate_suite.resolve_environment(with_record, owners_ask=False)
    assert (resolved.kind, resolved.owners_mac_cause) == (
        EnvironmentKind.OWNERS_MAC, OwnersMacCause.PRODUCT_DECISION)

    # A superseded override is never validated: malformed, or sourced to a line no file holds.
    for stale in ({"environment": "bogus"}, {"environment": "container"},
                  container_override(source=source(anchor=MISSING_QUOTE))):
        request = _parse(raw_input(override=stale), record)
        assert request.override.kind is gate_suite.OverrideKind.OWNERS_MAC, stale
        assert request.override.failed == ()
    # And without a current declaration the same malformed override is still an input error.
    with pytest.raises(gate_suite.InputError):
        _parse(raw_input(override={"environment": "bogus"}), None)
    with pytest.raises(gate_suite.InputError):
        _parse(raw_input(override={"environment": "bogus"}), record_of(nfdr("- nothing")))

def test_current_source_validation_uses_the_prepared_record():
    record = record_of(nfdr(OWNERS_MAC_ENTRY))
    # The branch holds the quoted text; the prepared record does not. The record is the source.
    only_here = "## 8. Operational constraints\n- QC-7: only here\n"
    branch = standard_files(**{"docs/nfdr.md": only_here})
    request = _parse(raw_input(), record, branch)
    quoted = gate_suite.RecordDecision(gate_suite.OverrideKind.OWNERS_MAC, None, None, None,
                                       "- QC-7: only here")
    checker = gate_suite._Checker(branch, PRODUCT, CORE, record)
    override = gate_suite._record_override(quoted, record, checker)
    assert override.failed == (gate_suite.Source("record", "docs/nfdr.md", "- QC-7: only here"),)
    refused = gate_suite.resolve_environment(
        dataclasses.replace(request, override=override), owners_ask=False)
    assert refused.case is RefusalCase.DECISIONS_RULE_OUT_BOTH
    assert gate_suite.refusal_case_text(refused, failed_override_source=override.failed[0]) == (
        failed_override_text("docs/nfdr.md"))
    # The same quote held by the record is accepted, wherever the branch stands.
    assert gate_suite._record_override(
        dataclasses.replace(quoted, quote="- **QC-0:** nothing to run"), record, checker
    ).failed == ()

    # A record that matches does not rescue another source that fails.
    unreadable = _parse(raw_input(ci={"finding": "readable", "runners": [
        {"platform": "linux", "source": source(anchor=MISSING_QUOTE)}]}), record)
    assert gate_suite.resolve_environment(unreadable, owners_ask=False).case is (
        RefusalCase.UNREADABLE_CI)
    arch_less = record_of(nfdr("- `environment: container` `image: i` `tag: 1`"))
    failing_amd64 = _parse(raw_input(amd64={"source": source(AMD64_FILE, AMD64_QUOTE)}), arch_less)
    assert gate_suite.resolve_environment(failing_amd64, owners_ask=False).case is (
        RefusalCase.FAILED_AMD64_SOURCE)

@pytest.mark.parametrize("record", [
    None, record_of(None), record_of(""), record_of("# Product\n\n## 7. Quality\n"),
    record_of(nfdr("- **QC-1:** nothing recorded")),
], ids=["no-record", "no-file", "empty-file", "no-section", "no-declaration"])
def test_absent_current_declaration_preserves_legacy_resolution(record):
    valid = raw_input(override=mac_decision())
    assert _parse(valid, record) == _parse(valid, None)
    resolved = gate_suite.resolve_environment(_parse(valid, record), owners_ask=False)
    assert resolved.owners_mac_cause is OwnersMacCause.PRODUCT_DECISION

    failed = raw_input(override=container_override(source=source(anchor=MISSING_QUOTE)))
    refused = gate_suite.resolve_environment(_parse(failed, record), owners_ask=False)
    assert refused.case is RefusalCase.DECISIONS_RULE_OUT_BOTH and refused.failed_sources
    owed = _parse(raw_input(languages=("python", "javascript", "shell")), record)
    assert gate_suite.resolve_environment(owed, owners_ask=False).case is (
        RefusalCase.CONFLICTING_IMAGES)
    assert owed.override is None and not owed.conflicting_decisions

def test_current_decision_preserves_resolution_precedence_and_details():
    def resolve_record(entries, raw=None, owners_ask=False):
        request = _parse(raw or raw_input(), record_of(nfdr(*entries)))
        return request, gate_suite.resolve_environment(request, owners_ask=owners_ask)

    conflicting = [OWNERS_MAC_ENTRY, CONTAINER_ENTRY]
    # The owner's ask, no CI and an unreadable CI each outrank the record, a conflict included.
    for entries in ([OWNERS_MAC_ENTRY], conflicting):
        _request, asked = resolve_record(entries, owners_ask=True)
        assert asked.owners_mac_cause is OwnersMacCause.OWNERS_ASK
        _request, no_ci = resolve_record(entries, raw_input(ci=CI_NONE))
        assert no_ci.owners_mac_cause is OwnersMacCause.NO_CI
        _request, unreadable = resolve_record(entries, raw_input(ci=CI_UNREADABLE))
        assert unreadable.case is RefusalCase.UNREADABLE_CI

    # A conflict is refused at the override position and is never an owed decision.
    request, refused = resolve_record(conflicting)
    assert request.conflicting_decisions and request.override is None
    assert refused.case is RefusalCase.CONFLICTING_DECISIONS
    answer, detail = gate_suite._classify(request, refused)
    assert answer is gate_suite.CheckAnswer.DOES_NOT_RESOLVE
    assert detail == ("the product's decision files name more than one environment for its "
                      "gates, and none of them is used")
    assert RefusalCase.CONFLICTING_DECISIONS not in gate_suite.OWED_CASES

    # Full containers keep the exact image, tag and architecture; an absent architecture is chosen
    # as an override that gives none is.
    _request, full = resolve_record([CONTAINER_ENTRY])
    assert full == container("docker.io/library/python", "3.13", Architecture.ARM64)
    _request, implicit = resolve_record(["- `environment: container` `image: i` `tag: 1`"])
    assert implicit == container("i", "1", Architecture.ARM64)
    _request, with_amd64 = resolve_record(
        ["- `environment: container` `image: i` `tag: 1`"],
        raw_input(amd64={"source": source()}))
    assert with_amd64 == container("i", "1", Architecture.AMD64)
    for missing in ("- `environment: container` `image: i`", "- `environment: container` `tag: 1`",
                    "- `environment: container`"):
        _request, undetermined = resolve_record([missing])
        assert undetermined.case is RefusalCase.UNDETERMINED_VERSION, missing
    _request, neither = resolve_record(["- `environment: neither`"])
    assert neither.case is RefusalCase.DECISIONS_RULE_OUT_BOTH and not neither.failed_sources

    # The guest follows the languages' guest tools, as an override to it does today.
    _request, guest = resolve_record(["- `environment: macos-guest`"])
    assert guest.kind is EnvironmentKind.MACOS_GUEST
    _request, no_tool = resolve_record(["- `environment: macos-guest`"],
                                       raw_input(languages=("kotlin",), candidates=[]))
    assert no_tool.case is RefusalCase.NO_GUEST_DEFAULT

CONFLICT_TEXT = ("the product's decision files name more than one environment for its gates, and "
                 "none of them is used")

MAC_DECISION_LINE = f"Environment: owners-mac {DASH} product's decision"

def check_with_record(text: str | None, raw: dict | None = None, **staging) -> tuple:
    harness = CheckHarness()
    stage_record(harness, text)
    harness.stage(raw if raw is not None else raw_input(guest=None), **staging)
    status = harness.invoke("--decision-record", str(CHECK_RECORD))
    return status, harness

def test_check_accepts_current_record_without_process_or_write_capabilities(no_processes):
    status, harness = check_with_record(nfdr(OWNERS_MAC_ENTRY))
    assert (status, harness.err.getvalue()) == (0, "")
    assert harness.out.getvalue() == answer_line(
        RESOLVES, "owners-mac: the product's decision files choose the owner's Mac for its gates")
    assert "Environment:" not in harness.out.getvalue()

    # A record that says `main` holds no file is a prepared answer: the sourced inputs stand.
    for text in (None, nfdr("- **QC-1:** nothing")):
        status, absent = check_with_record(
            text, raw_input(override=mac_decision(), guest=None))
        assert (status, absent.err.getvalue()) == (0, "")
        assert absent.out.getvalue() == harness.out.getvalue()
    status, owed = check_with_record(None, raw_input(languages=("python", "shell"), guest=None))
    assert status == 1 and owed.out.getvalue().startswith(f"{OWES} {DASH} ")

    # Direct callers prepare the same value in the context; nothing starts, nothing is written.
    harness = CheckHarness()
    before = dict(harness.files.files)
    out = io.StringIO()
    result = gate_suite.check_gate(
        worktree=WORKTREE, project=PROJECT, key="key1", inputs=raw_input(guest=None),
        context=gate_suite.CheckContext(
            paths=check_paths(), tracked_files=("src/app.py",),
            decision_record=record_of(nfdr(CONTAINER_ENTRY), RECORD_FILE)),
        files=harness.read_only, core_root=CORE, out=out, guest_job=FakeGuestJob(HOST_GUEST))
    assert (result.answer, result.status) == (gate_suite.CheckAnswer.RESOLVES, 0)
    assert result.detail == ("container: the product's gates run in "
                             "docker.io/library/python:3.13, arm64")
    assert harness.files.files == before
    assert [field.name for field in dataclasses.fields(gate_suite.CheckHost)] == [
        "files", "core_root", "guest_job"]
    for name in ("write_text", "remove", "tracked_files", "linked_git_dirs", "main_revision"):
        assert not hasattr(gate_suite.ReadOnlyFiles, name), name

@pytest.mark.parametrize("name,staging,message", [
    ("unreadable", {"omit": True}, f"the decision-record file {CHECK_RECORD} cannot be read"),
    ("not json", {"as_text": "not json"}, None),
    ("a list", {"as_text": "[1]"},
     f"the decision-record file {CHECK_RECORD} is not the record command's output"),
    *[(f"no {field}", {"as_text": json.dumps(
        {key: value for key, value in record_of("x", RECORD_FILE).as_json().items()
         if key != field})}, f"the decision-record file {CHECK_RECORD} has no {field}")
      for field in ("repository", "file", "revision", "text")],
    ("a repository that is not text", {"as_text": json.dumps(
        {**record_of("x", RECORD_FILE).as_json(), "repository": 7})},
     f"the decision-record file {CHECK_RECORD} is not the record command's output"),
    ("text without a revision", {"as_text": json.dumps(
        {**record_of("x", RECORD_FILE).as_json(), "revision": None})},
     f"the decision-record file {CHECK_RECORD} is not the record command's output"),
    ("another repository", {"file": RECORD_FILE, "repository": "/elsewhere"},
     f"the decision-record file {CHECK_RECORD} is for product repository /elsewhere, not "
     "/work/product-repo"),
    ("another decision file", {"file": "docs/nfdr.md"},
     f"the decision-record file {CHECK_RECORD} is for decision file docs/nfdr.md, not "
     f"{RECORD_FILE}"),
])
def test_check_rejects_unreadable_malformed_or_mismatched_record_context(
        name, staging, message, no_processes):
    harness = CheckHarness()
    if not staging.get("omit"):
        if "as_text" in staging:
            harness.files.files[CHECK_RECORD] = staging["as_text"]
        else:
            prepared = record_of("x", staging["file"])
            harness.files.files[CHECK_RECORD] = json.dumps(
                {**prepared.as_json(),
                 "repository": staging.get("repository", "/work/product-repo")})
    harness.stage(raw_input(guest=None))
    status = harness.invoke("--decision-record", str(CHECK_RECORD))
    assert (status, harness.out.getvalue()) == (2, "")
    error = harness.err.getvalue()
    assert error.startswith("gate_suite: ") and error.count("\n") == 1
    if message is not None:
        assert error == f"gate_suite: {message}\n"
    else:
        assert error.startswith(
            f"gate_suite: the decision-record file {CHECK_RECORD} is not JSON: ")
    assert not [path for path in harness.read_only.reads if path.name == "ci.yml"]

    # The option stays optional: every existing way to call the check still works.
    plain = CheckHarness()
    plain.stage(raw_input(guest=None))
    assert plain.invoke() == 0

class MovingMain:
    """A `main` whose file changes between asks, as a decision committed after the plan does."""

    def __init__(self, *texts: str | None) -> None:
        self.texts = list(texts)
        self.asks = 0
        self.calls: list[tuple] = []

    def main_revision(self, repository: str) -> str | None:
        self.calls.append(("main", repository))
        self.asks += 1
        return f"rev{self.asks}"

    def file_at(self, repository: str, revision: str, path: str) -> str | None:
        self.calls.append(("file", revision, path))
        return self.texts[min(self.asks, len(self.texts)) - 1]

def gate_with(reader, *, kind: str = "relative", card: str | None = None) -> Harness:
    harness = Harness(kind=kind, card=card)
    harness.host = dataclasses.replace(harness.host, record_reader=reader)
    return harness

def test_gate_acquires_current_record_for_every_issuing_ask():
    main = MovingMain(nfdr(OWNERS_MAC_ENTRY), nfdr(CONTAINER_ENTRY), None)
    harness = gate_with(main)
    raw = raw_input(guest=None)

    harness.run(raw=raw)
    assert harness.first_line == MAC_DECISION_LINE
    assert harness.processes.issued == [(["sh", "-c", CARD_COMMAND], WORKTREE)]

    # The next run reads `main` again and sees the entry that replaced the first.
    second = gate_with(main)
    second.run(raw=raw)
    assert second.first_line == (
        f"Environment: container {DASH} docker.io/library/python:3.13, arm64")
    assert second.processes.issued[0][0][:4] == ["podman", "run", "--rm", "-v"]

    third = gate_with(main)
    third.run(raw=raw)
    assert third.first_line == f"Environment: container {DASH} python:3.12, arm64"
    assert main.asks == 3 and [call[0] for call in main.calls].count("main") == 3
    assert {call[2] for call in main.calls if call[0] == "file"} == {RECORD_FILE}

def test_check_and_gate_share_current_record_refusals(no_processes):
    conflicting = nfdr(OWNERS_MAC_ENTRY, CONTAINER_ENTRY)
    status, checked = check_with_record(conflicting)
    assert (status, checked.err.getvalue()) == (1, "")
    assert checked.out.getvalue() == answer_line(DOES_NOT, CONFLICT_TEXT)

    gate = gate_with(MovingMain(conflicting))
    result = gate.run(raw=raw_input(guest=None))
    assert gate.first_line == f"Environment: unresolved {DASH} {CONFLICT_TEXT}"
    assert (result.status, result.suite_issued) == (1, False)
    assert gate.processes.issued == [] and gate.processes.probes == []
    assert gate.err.getvalue().splitlines() == [
        f"gate_suite: no environment resolves for project demo: {CONFLICT_TEXT}.",
        "To run it, change the environment entries in § 8 of the product's docs/nfdr.md on its "
        "main branch until they name one environment, with the same image, tag and architecture, "
        "or have the owner ask for the owner's Mac.",
        "The test command was not run, on the owner's Mac or anywhere else."]

    # A current quote the snapshot does not hold is the existing failed-source refusal. No input
    # reaches it end to end (the quote is cut from the snapshot it is checked against), so it is
    # proved where the check and the gate both take their words: the shared classification.
    record = record_of(nfdr(OWNERS_MAC_ENTRY), RECORD_FILE)
    lost = gate_suite.RecordDecision(gate_suite.OverrideKind.OWNERS_MAC, None, None, None,
                                     "- QC-7: no longer in the record")
    request = _parse(raw_input(guest=None), record)
    request = dataclasses.replace(request, override=gate_suite._record_override(
        lost, record, gate_suite._Checker(standard_files(), PRODUCT, CORE, record)))
    refused = gate_suite.resolve_environment(request, owners_ask=False)
    text = failed_override_text("docs/nfdr.md").replace("docs/nfdr.md", RECORD_FILE)
    assert gate_suite._classify(request, refused) == (gate_suite.CheckAnswer.DOES_NOT_RESOLVE, text)
    failed = gate_suite._failed_override_source(request, refused)
    assert gate_suite.refusal_case_text(refused, failed_override_source=failed) == text

    # An unreadable CI is refused before the record's conflict is looked at.
    status, checked = check_with_record(conflicting, raw_input(ci=CI_UNREADABLE, guest=None))
    assert checked.out.getvalue() == answer_line(
        DOES_NOT, "the runner cannot be read from the product's CI configuration")
    gate = gate_with(MovingMain(conflicting))
    assert gate.run(raw=raw_input(ci=CI_UNREADABLE, guest=None)).status == 1
    assert gate.first_line == (
        f"Environment: unresolved {DASH} the runner cannot be read from the product's CI "
        "configuration")
    assert gate.processes.issued == [] and gate.processes.probes == []

    # No CI sends the gates to the owner's Mac before the record's conflict is looked at.
    status, checked = check_with_record(conflicting, raw_input(ci=CI_NONE, guest=None))
    assert (status, checked.out.getvalue()) == (0, answer_line(
        RESOLVES, "owners-mac: the product has no CI, so its gates run on the owner's Mac"))
    gate = gate_with(MovingMain(conflicting))
    assert gate.run(raw=raw_input(ci=CI_NONE, guest=None)).status == 0
    assert gate.first_line == f"Environment: owners-mac {DASH} no CI"

def test_no_suite_and_owners_ask_do_not_acquire_a_record():
    class Forbidden:
        def main_revision(self, repository):
            raise AssertionError("a record was acquired")

        file_at = main_revision

    asked = gate_with(Forbidden())
    result = asked.run(raw=raw_input(override=None, guest=None), owners_ask=True)
    assert asked.first_line == f"Environment: owners-mac {DASH} owner's ask"
    assert result.suite_issued
    assert asked.processes.issued == [(["sh", "-c", CARD_COMMAND], WORKTREE)]
    # Even a conflicting or unreadable record is not looked at: the ask outranks it.
    assert gate_with(Forbidden()).run(owners_ask=True).suite_issued

    none = gate_with(Forbidden(), card=card_text("none"))
    assert none.run(raw=None).suite_issued is False
    assert none.first_line == f"Environment: none {DASH} no suite"
    assert none.processes.probes == [] and none.processes.issued == []

def test_a_read_failure_on_main_stops_the_run_before_any_environment():
    harness = gate_with(FakeRecordReader(failure="fatal: bad object"))
    harness.files.files[CHECK_INPUTS] = json.dumps(raw_input(guest=None))
    status = gate_suite.main(
        ["run", "--worktree", WORKTREE, "--project", PROJECT, "--key", "key1",
         "--gate", "close", "--step", "close", "--inputs", str(CHECK_INPUTS)],
        host=harness.host,
        stdout=harness.out, stderr=harness.err)
    assert status == 2
    assert harness.out.getvalue() == "" and harness.processes.issued == []
    assert harness.err.getvalue() == (
        "gate_suite: the product's .claude/docs/nfdr.md cannot be read from the main branch of "
        "/work/product-repo: fatal: bad object\n")

def test_gate_keeps_other_source_roots_and_does_not_mutate_inputs(no_processes):
    failing_ci = raw_input(ci={"finding": "readable", "runners": [
        {"platform": "linux", "source": source(anchor=MISSING_QUOTE)}]}, guest=None)
    snapshot = copy.deepcopy(failing_ci)
    status, checked = check_with_record(nfdr(OWNERS_MAC_ENTRY), failing_ci)
    assert checked.out.getvalue() == answer_line(
        DOES_NOT, "the runner cannot be read from the product's CI configuration")
    assert failing_ci == snapshot

    gate = gate_with(MovingMain(nfdr(OWNERS_MAC_ENTRY)))
    result = gate.run(raw=failing_ci)
    assert gate.first_line == (f"Environment: unresolved {DASH} the runner cannot be read from "
                               "the product's CI configuration")
    assert result.suite_issued is False and failing_ci == snapshot

SAME_AS_OVERRIDE = {
    # name: (the entry as § 8 records it, the same decision as a frozen override)
    "owners-mac": ("- `environment: owners-mac`", mac_decision()),
    "full container": (
        "- `environment: container` `image: ghcr.io/acme/builder` `tag: 7.1` "
        "`architecture: amd64`", container_override(architecture="amd64")),
    "container, no architecture": (
        "- `environment: container` `image: ghcr.io/acme/builder` `tag: 7.1`",
        container_override()),
    "container, no tag": ("- `environment: container` `image: ghcr.io/acme/builder`",
                          container_override(tag=None)),
    "container, no image": ("- `environment: container` `tag: 7.1`",
                            container_override(image=None)),
    "macos-guest": ("- `environment: macos-guest`", guest_override()),
    "neither": ("- `environment: neither`",
                {"environment": "neither", "source": source(anchor="jobs:")}),
}

@pytest.mark.parametrize("name", SAME_AS_OVERRIDE)
def test_an_entry_on_main_answers_as_the_same_override_does_at_check_and_gate(name, no_processes):
    entry, override = SAME_AS_OVERRIDE[name]

    status, from_main = check_with_record(nfdr(entry), raw_input(guest=None))
    frozen_status, frozen = check_with_record(None, raw_input(override=override, guest=None))
    assert (status, from_main.out.getvalue(), from_main.err.getvalue()) == (
        frozen_status, frozen.out.getvalue(), frozen.err.getvalue()), name

    gate = gate_with(MovingMain(nfdr(entry)))
    result = gate.run(raw=raw_input(guest=None))
    frozen_gate = gate_with(MovingMain(None))
    frozen_result = frozen_gate.run(raw=raw_input(override=override, guest=None))
    assert (gate.first_line, result.status, result.suite_issued, gate.processes.issued) == (
        frozen_gate.first_line, frozen_result.status, frozen_result.suite_issued,
        frozen_gate.processes.issued), name

def test_an_entry_on_main_naming_no_usable_environment_is_refused_in_todays_words(no_processes):
    expected = {
        "- `environment: neither`": (
            "the product's decision files say it can use neither the macOS guest nor a "
            "container, and name no environment"),
        "- `environment: container` `image: docker.io/library/python`": (
            "the version to tag docker.io/library/python with cannot be determined"),
    }
    for entry, text in expected.items():
        status, checked = check_with_record(nfdr(entry))
        assert (status, checked.out.getvalue()) == (1, answer_line(DOES_NOT, text)), entry
        gate = gate_with(MovingMain(nfdr(entry)))
        result = gate.run(raw=raw_input(guest=None))
        assert gate.first_line == f"Environment: unresolved {DASH} {text}", entry
        assert (result.status, result.suite_issued, gate.processes.issued) == (1, False, []), entry
