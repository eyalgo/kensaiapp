"""The card's `Gate image:` line at every entry of the gate: check, run and the close's run."""

from __future__ import annotations

import dataclasses
import io
import json
from pathlib import Path
from unittest.mock import create_autospec

import pytest

import gate_suite
from kensai.adapters.quality_support import LocalQualitySource
from kensai.domain.gate_environment_decision import read_card_image

from testing.test_gate_suite_checks_support import (
    AMD64_FILE,
    AMD64_QUOTE,
    CHECK_INPUTS,
    CHECK_PATHS,
    CHECK_RECORD,
    CONTAINER_ENTRY,
    CheckHarness,
    DOES_NOT,
    OWES,
    OWNERS_MAC_ENTRY,
    RECORD_FILE,
    RESOLVES,
    ReadOnlyFiles,
    answer_line,
    check_card,
    nfdr,
    record_of,
    stage_record,
)
from testing.test_gate_suite_execution_support import CARD_COMMAND, DASH, Harness, WORKTREE
from testing.test_gate_suite_findings_support import (
    CI_NONE,
    CI_UNREADABLE,
    CORE,
    HOST_GUEST,
    PACKET_DIR,
    PROJECT,
    ci_readable,
    container_override,
    raw_input,
    source,
    standard_files,
)
from testing.test_gate_suite_installs_support import composed, with_installs

REPOSITORY = Path(__file__).resolve().parents[4]

IMAGE = "localhost/kensai-tools-gate:1"
CONTAINER_DETAIL = f"container: the product's gates run in {IMAGE}, arm64"
POLYGLOT = ("python", "shell")

CARD_AND_RECORD = (
    f"the project card names the gate image {IMAGE} and § 8 of the product's docs/nfdr.md on its "
    "main branch also names an environment for its gates, so none of them is used")
CARD_AND_WORKTREE = (
    f"the project card names the gate image {IMAGE} and the product's decision files also name "
    f"an environment for its gates, in {AMD64_FILE}, so none of them is used")
CARD_WAY = ("To run it, name the environment in one place only: remove the `Gate image:` line "
            "from the project card, or remove the environment the product's decision files "
            "record. Or have the owner ask for the owner's Mac.")
ONE_PLACE_WAY = ("To run it, record one environment for the product: a container image on its "
                 "project card's `Gate image:` line, or an override in its decision files, never "
                 "both. Or have the owner ask for the owner's Mac.")

RECORDS = {
    "container": nfdr(CONTAINER_ENTRY),
    "macos-guest": nfdr("- **QC-1:** guest — `environment: macos-guest`."),
    "owners-mac": nfdr(OWNERS_MAC_ENTRY),
    "neither": nfdr("- **QC-1:** neither — `environment: neither`."),
    "conflicted": nfdr(CONTAINER_ENTRY, OWNERS_MAC_ENTRY),
    "equal": nfdr("- **QC-1:** same — `environment: container`, "
                  "`image: localhost/kensai-tools-gate`, `tag: 1`."),
}

INVALID_CARDS = [
    [f"**Gate image:** {value}"] for value in ("gate", "gate:latest", "gate :1")
] + [[f"**Gate image:** {IMAGE}", "**Gate image:** none"]]


def card(*lines: str, command: str = CARD_COMMAND) -> str:
    return check_card(command=command) + "".join(f"{line}\n" for line in lines)


def image_card(image: str = IMAGE, command: str = CARD_COMMAND) -> str:
    return card(f"**Gate image:** {image}", command=command)


def supplied_override() -> dict:
    return container_override(source=source(AMD64_FILE, AMD64_QUOTE))


def decision_files() -> dict[str, str]:
    return {AMD64_FILE: f"{AMD64_QUOTE}\n"}


class Run:
    """A run whose process runner and record reader are checked mocks."""

    def __init__(self, card_text: str, *, record: str | None = None) -> None:
        self.harness = Harness(card=card_text)
        self.harness.files.files[
            Path(self.harness.contract["product_worktree"]) / AMD64_FILE] = f"{AMD64_QUOTE}\n"
        self.processes = create_autospec(gate_suite._RealProcesses, spec_set=True, instance=True)
        self.processes.probe.return_value = gate_suite.Completed(0, "", "")
        self.processes.issue.return_value = gate_suite.Completed(0, "ok\n", "")
        self.reader = create_autospec(gate_suite.GitRecordReader, spec_set=True, instance=True)
        self.reader.main_revision.return_value = "rev1"
        self.reader.file_at.return_value = record
        self.host = dataclasses.replace(
            self.harness.host, processes=self.processes, record_reader=self.reader)
        self.out, self.err = io.StringIO(), io.StringIO()

    def main(self, raw: dict, *extra: str) -> int:
        inputs = Path("/tmp/gate-inputs.json")
        self.harness.files.files[inputs] = json.dumps(raw)
        return gate_suite.main(
            ["run", "--gate", "close", "--step", "close", "--worktree", WORKTREE, "--project",
             PROJECT, "--key", "key1", "--inputs", str(inputs), *extra],
            host=self.host, stdout=self.out, stderr=self.err)

    def on_card(self, handed: str, raw: dict) -> gate_suite.GateResult:
        return gate_suite.run_gate_on_card(
            gate="close", step="close", card=handed, worktree=WORKTREE, project=PROJECT,
            key="key1", inputs=raw, owners_ask=False, host=self.host, out=self.out, err=self.err)

    @property
    def issued(self) -> list[list[str]]:
        return [call.args[0] for call in self.processes.issue.call_args_list]


def checked(card_text: str, raw: dict, *, record: str | None = None) -> tuple[int, str, str]:
    harness = CheckHarness(card=card_text, product_files=decision_files())
    extra = []
    if record is not None:
        stage_record(harness, record)
        extra = ["--decision-record", str(CHECK_RECORD)]
    harness.stage(raw)
    status = harness.invoke(*extra)
    return status, harness.out.getvalue(), harness.err.getvalue()


@pytest.mark.parametrize("project, languages", [
    ("tools", ("python", "shell")),
    ("product-development", ("javascript", "python")),
])
@pytest.mark.parametrize("named", [True, False])
def test_card_only_polyglot_check_resolves_one_container(project, languages, named):
    ci_file = ".github/workflows/code-quality.yml"
    anchors = {
        "python": ("python", "3.14.5", "`docker.io/library/python`", "cpython-3.14.5"),
        "shell": ("ubuntu", "24.04", "`docker.io/library/ubuntu`", "runs-on: ubuntu-24.04"),
    }
    candidates = []
    for language in languages:
        if language not in anchors:
            candidates.append({"language": language})
            continue
        image, tag, image_anchor, tag_anchor = anchors[language]
        candidates.append({
            "language": language, "image": f"docker.io/library/{image}", "tag": tag,
            "image_source": source(f"{PACKET_DIR}/{language}/environment.md", image_anchor,
                                   root="core"),
            "tag_source": source(ci_file, tag_anchor)})
    raw = raw_input(languages=languages, candidates=candidates, ci={
        "finding": "readable", "runners": [
            {"platform": "linux", "source": source(ci_file, "runs-on: ubuntu-24.04")}]})
    lines = [f"**Gate image:** {IMAGE}"] if named else []
    harness = CheckHarness(card=card(f"<!-- {project} -->", *lines))
    # The CI job a product receives from core, so the case reads no file of this instance's own.
    harness.files.files[Path(WORKTREE) / ci_file] = dict(LocalQualitySource(
        core=REPOSITORY / "core").render((("Python", (".",)),)))[ci_file].decode("utf-8")
    packets = REPOSITORY / "core" / PACKET_DIR
    for relative in ["README.md", *(f"{language}/environment.md" for language in languages)]:
        harness.files.files[CORE / PACKET_DIR / relative] = (packets / relative).read_text("utf-8")

    status = harness.call(raw)

    if named:
        assert (status, harness.out.getvalue()) == (0, answer_line(RESOLVES, CONTAINER_DETAIL))
    else:
        assert status == 1
        assert harness.out.getvalue().startswith(f"{OWES} {DASH} ")


def test_card_image_run_issues_the_selected_container():
    run = Run(image_card())

    assert run.main(raw_input(languages=POLYGLOT)) == 0

    assert run.out.getvalue().split("\n")[0] == f"Environment: container {DASH} {IMAGE}, arm64"
    [argv] = run.issued
    assert argv[0] == "podman"
    assert IMAGE in argv
    assert not any(call.args[0][0] == "tart" for call in run.processes.probe.call_args_list)


def test_card_container_still_runs_each_languages_install_and_the_dependencies():
    run = Run(image_card() + "**Dependencies command:** dep\n")
    with_installs(run.harness, "python", container="`i-py`")
    with_installs(run.harness, "shell", container="`i-sh`")

    assert run.main(raw_input(languages=POLYGLOT)) == 0

    [argv] = run.issued
    assert IMAGE in argv
    assert argv[-1] == composed(("install python", "i-py"), ("install shell", "i-sh"),
                                ("dependencies", "dep"))


@pytest.mark.parametrize("platforms", [("macos",), ("linux", "macos"), ("windows",)])
def test_card_image_runs_one_container_whatever_the_ci_platforms(platforms):
    run = Run(image_card())

    assert run.main(raw_input(languages=POLYGLOT, ci=ci_readable(*platforms))) == 0

    assert len(run.issued) == 1
    assert IMAGE in run.issued[0]


def test_an_amd64_decision_sets_the_card_containers_architecture():
    raw = raw_input(amd64={"source": source(AMD64_FILE, AMD64_QUOTE)})

    status, out, _err = checked(image_card(), raw)

    assert (status, out) == (
        0, answer_line(RESOLVES, f"container: the product's gates run in {IMAGE}, amd64"))


def test_a_failed_amd64_source_still_refuses_the_card_image():
    raw = raw_input(amd64={"source": source(AMD64_FILE, "not there")})

    status, out, _err = checked(image_card(), raw)

    assert status == 1
    assert out.startswith(f"{DOES_NOT} {DASH} the amd64 requirement")


@pytest.mark.parametrize("record, override, case", [
    *((name, False, CARD_AND_RECORD) for name in RECORDS),
    (None, True, CARD_AND_WORKTREE),
    ("container", True, CARD_AND_RECORD),
    ("conflicted", True, CARD_AND_RECORD),
])
def test_card_and_each_decision_source_refuse(record, override, case):
    text = RECORDS[record] if record else None
    raw = raw_input(override=supplied_override() if override else None)

    status, out, _err = checked(image_card(), raw, record=text)
    run = Run(image_card(), record=text)
    run_status = run.main(raw)

    assert (status, out) == (1, answer_line(DOES_NOT, case))
    assert run_status == 1
    assert run.issued == []
    assert run.out.getvalue() == f"Environment: unresolved {DASH} {case}\n"
    assert run.err.getvalue().split("\n")[:3] == [
        f"gate_suite: no environment resolves for project {PROJECT}: {case}.",
        CARD_WAY,
        "The test command was not run, on the owner's Mac or anywhere else."]


def test_a_neither_override_in_the_worktree_also_conflicts():
    raw = raw_input(override={"environment": "neither",
                              "source": source(AMD64_FILE, AMD64_QUOTE)})

    status, out, _err = checked(image_card(), raw)

    assert (status, out) == (1, answer_line(DOES_NOT, CARD_AND_WORKTREE))


def test_other_refusals_offer_the_card_or_the_decision_files():
    run = Run(card())

    assert run.main(raw_input(languages=POLYGLOT)) == 1

    assert run.err.getvalue().split("\n")[-3] == ONE_PLACE_WAY


@pytest.mark.parametrize("lines", INVALID_CARDS)
def test_invalid_card_is_an_input_error_after_priority(lines):
    text = card(*lines)
    message = read_card_image(text).message(PROJECT)
    run = Run(text, record=RECORDS["container"])

    status, out, err = checked(text, raw_input())

    assert (status, out, err) == (2, "", f"gate_suite: {message}\n")
    assert run.main(raw_input()) == 2
    assert (run.out.getvalue(), run.err.getvalue()) == ("", f"gate_suite: {message}\n")
    assert run.processes.mock_calls == []


@pytest.mark.parametrize("image", ["gate:latest", IMAGE])
@pytest.mark.parametrize("ci, expected", [
    (CI_NONE, f"Environment: owners-mac {DASH} no CI"),
    (CI_UNREADABLE, f"Environment: unresolved {DASH} the runner cannot be read from the "
                    "product's CI configuration"),
])
def test_earlier_priority_does_not_consult_the_card_choice(image, ci, expected):
    run = Run(image_card(image), record=RECORDS["container"])

    run.main(raw_input(ci=ci))

    assert run.out.getvalue().split("\n")[0] == expected


@pytest.mark.parametrize("image", ["gate:latest", IMAGE])
def test_no_suite_and_the_owners_ask_do_not_read_the_card_choice(image):
    raw = raw_input(override=supplied_override())
    no_suite = Run(image_card(image, command="none"), record=RECORDS["container"])
    asked = Run(image_card(image), record=RECORDS["container"])

    assert no_suite.main(raw) == 0
    assert asked.main(raw, "--owners-mac") == 0

    assert no_suite.out.getvalue() == f"Environment: none {DASH} no suite\n"
    assert asked.out.getvalue().split("\n")[0] == f"Environment: owners-mac {DASH} owner's ask"


@pytest.mark.parametrize("lines", [(), ("**Gate image:**",), ("**Gate image:** None",)])
@pytest.mark.parametrize("record, raw, expected", [
    (None, raw_input(), (0, "container: the product's gates run in python:3.12, arm64")),
    (RECORDS["owners-mac"], raw_input(),
     (0, "owners-mac: the product's decision files choose the owner's Mac for its gates")),
    (RECORDS["conflicted"], raw_input(),
     (1, "the product's decision files name more than one environment for its gates, and none "
         "of them is used")),
    (None, raw_input(amd64={"source": source(AMD64_FILE, AMD64_QUOTE)}),
     (0, "container: the product's gates run in python:3.12, amd64")),
])
def test_no_card_retains_existing_environment_outcomes(lines, record, raw, expected):
    status, out, _err = checked(card(*lines), raw, record=record)

    assert status == expected[0]
    assert out == answer_line(RESOLVES if status == 0 else DOES_NOT, expected[1])


@pytest.mark.parametrize("handed, worktree, environment", [
    (image_card(), image_card("gate:latest"), f"{IMAGE}, arm64"),
    (image_card(), image_card("localhost/other:2"), f"{IMAGE}, arm64"),
    (card(), image_card(), "python:3.12, arm64"),
])
def test_handed_card_controls_image_even_when_worktree_disagrees(handed, worktree, environment):
    run = Run(worktree)

    run.on_card(handed, raw_input())

    assert run.out.getvalue().split("\n")[0] == f"Environment: container {DASH} {environment}"
    assert len(run.issued) == 1


@pytest.mark.parametrize("record", [None, "container"])
def test_check_and_run_share_card_resolution(record):
    text = RECORDS[record] if record else None
    raw = raw_input(languages=POLYGLOT)
    given = json.dumps(raw)
    harness = CheckHarness()
    extra = []
    if record:
        stage_record(harness, text)
        extra = ["--decision-record", str(CHECK_RECORD)]
    harness.stage(raw)
    staged = {path: harness.files.files[path]
              for path in (CHECK_INPUTS, CHECK_RECORD) if path in harness.files.files}
    run = Run(card(), record=text)
    run_card = Path(WORKTREE) / "system/projects/demo/project.md"
    for image in (IMAGE, "localhost/other:2"):
        harness.files.files[harness.card_path] = image_card(image)
        run.harness.files.files[run_card] = image_card(image)
        for stream in (harness.out, run.out):
            stream.seek(0)
            stream.truncate()

        status = harness.invoke(*extra)

        assert run.main(raw) == status
        answer = harness.out.getvalue().rstrip("\n").split(f" {DASH} ", 1)[1]
        line = run.out.getvalue().split("\n")[0]
        if record:
            assert image in answer
            assert line == f"Environment: unresolved {DASH} {answer}"
        else:
            assert answer == f"container: the product's gates run in {image}, arm64"
            assert line == f"Environment: container {DASH} {image}, arm64"
        assert {path: harness.files.files[path] for path in staged} == staged
        assert run.harness.files.files[Path("/tmp/gate-inputs.json")] == given

    emitted = io.StringIO()
    assert gate_suite.main(
        ["record", "--worktree", WORKTREE, "--project", PROJECT, "--key", "key1",
         "--paths", str(CHECK_PATHS)],
        record_host=gate_suite.RecordHost(files=ReadOnlyFiles(harness.files), reader=run.reader),
        stdout=emitted, stderr=io.StringIO()) == 0
    assert json.loads(emitted.getvalue()) == record_of(text, RECORD_FILE).as_json()


@pytest.mark.parametrize("lines, record, status, answer", [
    ((f"**Gate image:** {IMAGE}",), None, 0, f"{RESOLVES} {DASH} {CONTAINER_DETAIL}"),
    ((), None, 0, f"{RESOLVES} {DASH} container: the product's gates run in python:3.12, arm64"),
    ((f"**Gate image:** {IMAGE}",), "container", 1, f"{DOES_NOT} {DASH} {CARD_AND_RECORD}"),
])
def test_check_cli_uses_real_fixture_card_without_execution(tmp_path, lines, record, status,
                                                           answer):
    core = tmp_path / "core"
    for path, text in standard_files().files.items():
        target = (core / path.relative_to(CORE) if CORE in path.parents
                  else tmp_path / path.relative_to("/work/product"))
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(text, "utf-8")
    card_path = tmp_path / "system/projects" / PROJECT / "project.md"
    card_path.parent.mkdir(parents=True)
    card_path.write_text(card(*lines).replace(".claude", "product"), "utf-8")
    paths = {"project": PROJECT, "key": "key1", "instance_worktree": str(tmp_path),
             "product_path": "product", "product_worktree": str(tmp_path),
             "product_repo": str(tmp_path)}
    staged = {
        "inputs": json.dumps(raw_input()), "paths": json.dumps(paths), "tracked": "src/app.py\n",
        "record": json.dumps(gate_suite.DecisionRecord(
            str(tmp_path), "product/docs/nfdr.md", "rev1",
            RECORDS[record] if record else None).as_json())}
    for name, text in staged.items():
        (tmp_path / name).write_text(text, "utf-8")
    guest_job = create_autospec(gate_suite.GuestJob, spec_set=True, instance=True)
    guest_job.guest.return_value = HOST_GUEST
    out = io.StringIO()

    found = gate_suite.main(
        ["check", "--worktree", str(tmp_path), "--project", PROJECT, "--key", "key1",
         "--inputs", str(tmp_path / "inputs"), "--paths", str(tmp_path / "paths"),
         "--tracked-files", str(tmp_path / "tracked"),
         "--decision-record", str(tmp_path / "record")],
        check_host=gate_suite.CheckHost(files=gate_suite.ReadOnlyFiles(), core_root=core,
                                        guest_job=guest_job),
        stdout=out, stderr=io.StringIO())

    assert (found, out.getvalue()) == (status, f"{answer}\n")
