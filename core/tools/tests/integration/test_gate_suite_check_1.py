"""Gate characterization cases: test_gate_suite_check_1."""

from __future__ import annotations

import dataclasses
from pathlib import Path
import pytest
import gate_suite
import io
import json

from testing.test_gate_suite_checks_support import (
    AMD64_FILE,
    AMD64_QUOTE,
    CHECK_DIR,
    CHECK_INPUTS,
    CHECK_PATHS,
    CHECK_TRACKED,
    CheckHarness,
    DOES_NOT,
    MISSING_QUOTE,
    NO_OVERRIDE_TAIL,
    OWES,
    RESOLVES,
    ReadOnlyFiles,
    answer_line,
    check_card,
    check_paths,
    forbidden_host,
    mac_decision,
    no_language_input,
)

from testing.test_gate_suite_execution_support import (
    DASH,
    Harness,
    WORKTREE,
)

from testing.test_gate_suite_findings_support import (
    CI_FILE,
    CI_NONE,
    CI_TEXT,
    CI_UNREADABLE,
    CORE,
    FakeGuestJob,
    HOST_GUEST,
    PACKET_DIR,
    PACKET_TEXT,
    PROJECT,
    REGISTRY_TEXT,
    candidate,
    ci_readable,
    container_override,
    guest_override,
    raw_input,
    runner,
    source,
)

from testing.test_gate_suite_checks_support import no_processes


PATHS_FIELDS = ["project", "key", "instance_worktree", "product_path", "product_worktree",
                "product_repo"]

def untagged(language: str) -> dict:
    return candidate(language, tag=None, tag_source=None)

def test_check_reports_multilanguage_default_resolution(no_processes):
    mac = CheckHarness()
    status = mac.call(raw_input(ci=ci_readable("macos"), languages=("rust", "swift", "shell"),
                                candidates=[], guest=None))
    assert status == 0
    assert mac.out.getvalue() == answer_line(
        RESOLVES, "macos-guest: the product's gates run in the macOS guest")
    assert mac.err.getvalue() == ""

    linux = CheckHarness()
    status = linux.call(raw_input(languages=("python", "javascript", "shell"), guest=None))
    assert status == 1
    assert linux.out.getvalue() == answer_line(
        OWES, "the product's CI runs on Linux, the languages python, javascript, shell call for "
        f"more than one container image, {NO_OVERRIDE_TAIL}")
    assert "Environment:" not in mac.out.getvalue() + linux.out.getvalue()
    assert linux.err.getvalue() == ""

def test_check_has_no_process_or_write_effects(no_processes, tmp_path):
    raws = {
        "resolves": raw_input(ci=ci_readable("macos"), languages=("swift",), candidates=[]),
        "owes": raw_input(languages=("python", "shell")),
        "does not resolve": raw_input(ci=CI_UNREADABLE),
    }
    for name, raw in raws.items():
        harness = CheckHarness()
        harness.stage(raw)
        before = dict(harness.files.files)
        harness.invoke()
        assert harness.files.files == before, name
        assert harness.out.getvalue().splitlines()[0].startswith(
            {"resolves": RESOLVES, "owes": OWES, "does not resolve": DOES_NOT}[name]), name
        assert all(isinstance(path, Path) for path in harness.read_only.reads), name

    # Its collaborators can read and cannot do anything else.
    assert [field.name for field in dataclasses.fields(gate_suite.CheckHost)] == [
        "files", "core_root", "guest_job"]
    for name in ("write_text", "remove", "tracked_files", "linked_git_dirs"):
        assert not hasattr(gate_suite.ReadOnlyFiles, name), name

    # A real prepared tree, read through the real CLI: nothing is created, changed or removed.
    core, instance = tmp_path / "core", tmp_path / "instance" / ".worktrees" / "key1"
    context = tmp_path / "context"
    for relative, text in {
        f"{PACKET_DIR}/README.md": REGISTRY_TEXT,
        **{f"{PACKET_DIR}/{language}/environment.md": text
           for language, text in PACKET_TEXT.items()}}.items():
        (core / relative).parent.mkdir(parents=True, exist_ok=True)
        (core / relative).write_text(text, encoding="utf-8")
    (instance / "system/projects/demo").mkdir(parents=True)
    (instance / "system/projects/demo/project.md").write_text(check_card("prod"), encoding="utf-8")
    (instance / CI_FILE).parent.mkdir(parents=True)
    (instance / CI_FILE).write_text(CI_TEXT, encoding="utf-8")
    context.mkdir()
    paths = {**check_paths(), "instance_worktree": str(instance), "product_path": "prod",
             "product_worktree": str(instance), "product_repo": str(instance)}
    (context / "paths.json").write_text(json.dumps(paths), encoding="utf-8")
    (context / "tracked.txt").write_text("prod/app.py\n", encoding="utf-8")
    (context / "inputs.json").write_text(json.dumps(raw_input(guest=None)), encoding="utf-8")

    def listing() -> dict:
        return {str(path): (path.stat().st_mtime_ns, path.stat().st_size if path.is_file() else 0)
                for path in sorted(tmp_path.rglob("*"))}

    before, out, err = listing(), io.StringIO(), io.StringIO()
    status = gate_suite.main(
        ["check", "--worktree", str(instance), "--project", PROJECT, "--key", "key1",
         "--inputs", str(context / "inputs.json"), "--paths", str(context / "paths.json"),
         "--tracked-files", str(context / "tracked.txt")],
        check_host=gate_suite.CheckHost(files=gate_suite.ReadOnlyFiles(), core_root=core,
                                        guest_job=FakeGuestJob(HOST_GUEST)),
        host_factory=forbidden_host, stdout=out, stderr=err)
    assert (status, err.getvalue()) == (0, "")
    assert out.getvalue() == answer_line(
        RESOLVES, "container: the product's gates run in python:3.12, arm64")
    assert listing() == before

def owed_cases() -> list:
    return [
        ("other-platform", raw_input(ci={"finding": "readable", "runners": [runner("windows")]}),
         None, None, "the product's CI runs on a platform other than macOS or Linux, its "
         f"platforms are windows, {NO_OVERRIDE_TAIL}"),
        ("other-platforms-deduplicated", raw_input(ci={"finding": "readable", "runners": [
            runner("windows"), runner("freebsd"), runner("windows")]}), None, None,
         "the product's CI runs on a platform other than macOS or Linux, its platforms are "
         f"windows, freebsd, {NO_OVERRIDE_TAIL}"),
        ("no-container-default", raw_input(languages=("swift",), candidates=[]), None, None,
         f"the product's CI runs on Linux, no container default exists for swift, "
         f"{NO_OVERRIDE_TAIL}"),
        ("no-default-keeps-priority-over-conflicts",
         raw_input(languages=("python", "swift"), candidates=[candidate("python")]), None, None,
         f"the product's CI runs on Linux, no container default exists for swift, "
         f"{NO_OVERRIDE_TAIL}"),
        ("no-default-follows-resolved-order",
         raw_input(languages=("swift", "kotlin"), candidates=[]), None, None,
         f"the product's CI runs on Linux, no container default exists for swift, kotlin, "
         f"{NO_OVERRIDE_TAIL}"),
        ("no-language", no_language_input(), ("notes.txt",), None,
         "the product's CI runs on Linux, no container default can be chosen because no language "
         f"was resolved for the product, {NO_OVERRIDE_TAIL}"),
        ("conflicting-images", raw_input(languages=("python", "javascript", "shell")), None, None,
         "the product's CI runs on Linux, the languages python, javascript, shell call for more "
         f"than one container image, {NO_OVERRIDE_TAIL}"),
        ("conflicting-images-reversed-and-duplicated",
         raw_input(languages=("python", "javascript", "shell"),
                   candidates=[candidate("shell"), candidate("javascript"), candidate("python"),
                               candidate("python")]), None, None,
         "the product's CI runs on Linux, the languages python, javascript, shell call for more "
         f"than one container image, {NO_OVERRIDE_TAIL}"),
        ("conflicting-images-language-named-twice",
         raw_input(languages=("python", "shell", "python")), None, None,
         "the product's CI runs on Linux, the languages python, shell call for more than one "
         f"container image, {NO_OVERRIDE_TAIL}"),
        ("untagged-shell", raw_input(
            languages=("python", "javascript", "shell"),
            candidates=[candidate("python"), candidate("javascript"), untagged("shell")]),
         None, None, "the product's CI runs on Linux, the container version cannot be determined "
         f"for shell, {NO_OVERRIDE_TAIL}"),
        ("several-unversioned-languages-in-resolved-order",
         raw_input(languages=("python", "shell"), candidates=[untagged("shell"),
                                                              untagged("python")]),
         None, None, "the product's CI runs on Linux, the container version cannot be determined "
         f"for python, shell, {NO_OVERRIDE_TAIL}"),
        ("no-guest-default", raw_input(ci=ci_readable("macos"), languages=("swift", "kotlin"),
                                       candidates=[]), None, None,
         "the product's CI runs on macOS, no macOS guest toolchain is named for kotlin, "
         f"{NO_OVERRIDE_TAIL}"),
    ]

@pytest.mark.parametrize("name,raw,tracked,files,detail", owed_cases(),
                         ids=[case[0] for case in owed_cases()])
def test_check_names_the_reached_owed_case(name, raw, tracked, files, detail, no_processes):
    harness = CheckHarness(product_files=files)
    raw = {**raw, "guest": None}
    status = harness.call(raw, **({"tracked": tracked} if tracked else {}))
    assert harness.out.getvalue() == answer_line(OWES, detail)
    assert (status, harness.err.getvalue()) == (1, "")

def run_case_text(raw: dict) -> str:
    harness = Harness()
    harness.run(raw=raw)
    prefix = f"Environment: unresolved {DASH} "
    assert harness.first_line.startswith(prefix)
    return harness.first_line[len(prefix):]

def test_check_distinguishes_other_refusals_from_owed_decisions(no_processes):
    resolving = {
        "single-image": (raw_input(), answer_line(
            RESOLVES, "container: the product's gates run in python:3.12, arm64")),
        "no-ci": (raw_input(ci=CI_NONE), answer_line(
            RESOLVES, "owners-mac: the product has no CI, so its gates run on the owner's Mac")),
        "recorded-mac": (raw_input(override=mac_decision()), answer_line(
            RESOLVES, "owners-mac: the product's decision files choose the owner's Mac for its "
            "gates")),
        "amd64-container": (raw_input(amd64={"source": source(anchor="runs-on: ubuntu-latest")}),
                            answer_line(RESOLVES, "container: the product's gates run in "
                                        "python:3.12, amd64")),
    }
    for name, (raw, expected) in resolving.items():
        harness = CheckHarness()
        status = harness.call({**raw, "guest": None})
        assert (harness.out.getvalue(), status) == (expected, 0), name

    other = {
        "unreadable-ci": raw_input(ci=CI_UNREADABLE),
        "no-runner": raw_input(ci={"finding": "readable", "runners": []}),
        "failed-runner-source": raw_input(ci={"finding": "readable", "runners": [
            {"platform": "linux", "source": source(anchor=MISSING_QUOTE)}]}),
        "valid-neither": raw_input(
            override={"environment": "neither", "source": source(anchor="jobs:")}),
        "failed-override": raw_input(override=container_override(
            source=source(anchor=MISSING_QUOTE))),
        "failed-amd64": raw_input(amd64={"source": source(AMD64_FILE, AMD64_QUOTE)}),
        "guest-override-without-guest-default": raw_input(
            languages=("kotlin",), candidates=[], override=guest_override()),
        "override-container-without-version": raw_input(
            override=container_override(tag=None)),
    }
    for name, raw in other.items():
        harness = CheckHarness()
        status = harness.call({**raw, "guest": None})
        assert harness.out.getvalue() == answer_line(DOES_NOT, run_case_text(raw)), name
        assert (status, harness.err.getvalue()) == (1, ""), name

@pytest.mark.parametrize("name,staging,message", [
    ("inputs unreadable", {"omit": ("inputs",)},
     f"the inputs file {CHECK_INPUTS} cannot be read"),
    ("paths unreadable", {"omit": ("paths",)}, f"the paths file {CHECK_PATHS} cannot be read"),
    ("tracked list unreadable", {"omit": ("tracked",)},
     f"the tracked-files list {CHECK_TRACKED} cannot be read"),
    *[(f"paths lack {field}",
       {"paths": {key: value for key, value in check_paths().items() if key != field}},
       f"the paths file {CHECK_PATHS} has no {field}") for field in PATHS_FIELDS],
    ("another project", {"paths": check_paths(project="other")},
     f"the paths file {CHECK_PATHS} is for project other, not demo"),
    ("another change", {"paths": check_paths(key="other")},
     f"the paths file {CHECK_PATHS} is for change key other, not key1"),
    ("another worktree", {"paths": check_paths(instance_worktree="/elsewhere")},
     f"the paths file {CHECK_PATHS} is for instance worktree /elsewhere, not {WORKTREE}"),
    ("another product path", {"paths": check_paths(product_path=".elsewhere")},
     f"the paths file {CHECK_PATHS} gives the product path .elsewhere, but the project card "
     "names .claude"),
])
def test_check_rejects_unavailable_or_mismatched_context(name, staging, message, no_processes):
    harness = CheckHarness()
    status = harness.call(raw_input(guest=None), **staging)
    assert (status, harness.out.getvalue()) == (2, "")
    assert harness.err.getvalue() == f"gate_suite: {message}\n"
    assert not [path for path in harness.read_only.reads if path.name == "ci.yml"]

@pytest.mark.parametrize("staging,reading", [
    ({"inputs_text": "{not json"}, "the inputs file {path} is not JSON: "),
    ({"paths_text": "not json"}, "the paths file {path} is not JSON: "),
])
def test_check_rejects_malformed_json_with_the_readers_own_message(staging, reading, no_processes):
    harness = CheckHarness()
    path = CHECK_INPUTS if "inputs_text" in staging else CHECK_PATHS
    status = harness.call(**staging)
    assert (status, harness.out.getvalue()) == (2, "")
    assert harness.err.getvalue().startswith("gate_suite: " + reading.format(path=path))
    assert harness.err.getvalue().count("\n") == 1

def test_check_rejects_an_unreadable_card_and_unusable_inputs(no_processes):
    no_card = CheckHarness()
    no_card.files.files.pop(no_card.card_path)
    assert no_card.call(raw_input(guest=None)) == 2
    assert no_card.out.getvalue() == "" and no_card.err.getvalue().startswith("gate_suite: ")

    for text in ("[1, 2]", "null", '"text"'):
        odd = CheckHarness()
        assert odd.call(inputs_text=text) == 2, text
        assert odd.out.getvalue() == "" and odd.err.getvalue().startswith("gate_suite: "), text

def test_check_accepts_an_empty_tracked_snapshot_without_git(no_processes):
    class Unreadable(ReadOnlyFiles):
        def tracked_files(self, root: Path) -> list[str]:
            raise AssertionError("the check asked the files for the tracked list")

    raw = no_language_input()
    files = Unreadable(CheckHarness().files)
    empty = io.StringIO()
    result = gate_suite.check_gate(
        worktree=WORKTREE, project=PROJECT, key="key1", inputs=raw,
        context=gate_suite.CheckContext(paths=check_paths(), tracked_files=()),
        files=files, core_root=CORE, out=empty, guest_job=FakeGuestJob(HOST_GUEST))
    detail = ("the product's CI runs on Linux, no container default can be chosen because no "
              f"language was resolved for the product, {NO_OVERRIDE_TAIL}")
    assert result.answer is gate_suite.CheckAnswer.OWES_DECISION
    assert (result.detail, result.status) == (detail, 1)
    assert empty.getvalue() == answer_line(OWES, detail)

    # The same evidence with one tracked Python file infers the language the empty list lacks.
    filled = CheckHarness()
    raw["candidates"] = [candidate("python")]
    assert filled.call(raw, tracked=("src/app.py",)) == 0
    assert filled.out.getvalue().startswith(answer_line(RESOLVES, "container:")[:-1])

    # And through the CLI a valid empty list is the same empty snapshot, not a missing file.
    cli = CheckHarness()
    assert cli.call(raw, tracked_text="") == 1
    assert cli.out.getvalue() == answer_line(OWES, detail)

def test_check_without_a_suite_needs_no_environment(no_processes):
    expected = answer_line(
        RESOLVES, "none: the product has no suite, because its project card names no test command")
    for text in ("{}", "[1]", "null"):
        harness = CheckHarness(card=check_card(command="none"))
        assert harness.call(inputs_text=text) == 0, text
        assert harness.out.getvalue() == expected, text
        # Past the three prepared files, the card is the only thing it read.
        assert [path for path in harness.read_only.reads if CHECK_DIR not in path.parents] == [
            harness.card_path], text

    malformed = CheckHarness(card=check_card(command="none"))
    assert malformed.call(inputs_text="{bad") == 2
    assert malformed.out.getvalue() == ""
    assert malformed.err.getvalue().startswith(f"gate_suite: the inputs file {CHECK_INPUTS} is not")

def test_check_never_inherits_an_owners_ask(no_processes, monkeypatch):
    conflicting = raw_input(languages=("python", "javascript", "shell"), guest=None)
    conflicting.update({"owners_mac": True, "owners_ask": True, "ask": "owner asked"})
    conflicting["decisions"]["owners_ask"] = True
    monkeypatch.setenv("KENSAIAPP_GATE_OWNERS_MAC", "1")
    harness = CheckHarness()
    assert harness.call(conflicting) == 1
    assert harness.out.getvalue().startswith(OWES)
    assert "owner's ask" not in harness.out.getvalue()

    with pytest.raises(SystemExit) as refused:
        harness.stage(conflicting)
        harness.invoke("--owners-mac")
    assert refused.value.code == 2

def test_check_answers_are_exactly_three_and_carry_status_and_detail(no_processes):
    assert [answer.value for answer in gate_suite.CheckAnswer] == [RESOLVES, OWES, DOES_NOT]
    assert {answer.name for answer in gate_suite.CheckAnswer} == {
        "RESOLVES", "OWES_DECISION", "DOES_NOT_RESOLVE"}
    harness = CheckHarness()
    out = io.StringIO()
    result = gate_suite.check_gate(
        worktree=WORKTREE, project=PROJECT, key="key1", inputs=raw_input(ci=CI_UNREADABLE),
        context=gate_suite.CheckContext(paths=check_paths(), tracked_files=("src/app.py",)),
        files=harness.read_only, core_root=CORE, out=out, guest_job=FakeGuestJob(HOST_GUEST))
    assert result.answer is gate_suite.CheckAnswer.DOES_NOT_RESOLVE
    assert result.status == 1
    assert result.detail == "the runner cannot be read from the product's CI configuration"

def test_check_command_help_names_what_each_option_holds(capsys):
    with pytest.raises(SystemExit) as shown:
        gate_suite.main(["--help"])
    assert shown.value.code == 0
    assert "answer whether the sourced inputs resolve an environment, starting nothing" in (
        " ".join(capsys.readouterr().out.split()))
    with pytest.raises(SystemExit) as shown:
        gate_suite.main(["check", "--help"])
    assert shown.value.code == 0
    text = " ".join(capsys.readouterr().out.split())
    for help_text in ("the sourced-input JSON",
                      "the path tool's contract for the change, as a JSON file",
                      "the product's tracked files, one product-relative path per line"):
        assert help_text in text
