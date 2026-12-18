"""Gate fixtures: test_gate_suite_checks_support."""

from __future__ import annotations

import copy
import os
from pathlib import Path
from unittest.mock import call
import pytest
import gate_suite
import io
import json
import subprocess

from testing.test_gate_suite_execution_support import (
    CARD_COMMAND,
    DASH,
    WORKTREE,
    contract,
)

from testing.test_gate_suite_findings_support import (
    CORE,
    FakeFiles,
    FakeGuestJob,
    HOST_GUEST,
    PRODUCT,
    PROJECT,
    raw_input,
    source,
    standard_files,
)


CLOSING_LINE = "The test command was not run, on the owner's Mac or anywhere else."

MISSING_QUOTE = "not in the file"

def failed_override_text(file: str) -> str:
    return (f"the override in the product's decision files cannot be used, because its source, "
            f"{file}, does not contain the text the input quotes from it")

AMD64_FILE = "docs/decisions/arch.md"

AMD64_QUOTE = "amd64 please"

def failed_amd64_text(file: str) -> str:
    return (f"the amd64 requirement in the product's decision files cannot be used, because its "
            f"source, {file}, does not contain the text the input quotes from it")

def mac_decision(**fields) -> dict:
    return {"environment": "owners-mac", "source": source(anchor="jobs:"), **fields}

CHECK_DIR = Path("/tmp/check")

CHECK_INPUTS = CHECK_DIR / "inputs.json"

CHECK_PATHS = CHECK_DIR / "paths.json"

CHECK_TRACKED = CHECK_DIR / "tracked.txt"

NO_OVERRIDE_TAIL = "and the product's decision files record no override"

RESOLVES = "resolves"

OWES = "owes a decision"

DOES_NOT = "does not resolve"

def answer_line(answer: str, detail: str) -> str:
    return f"{answer} {DASH} {detail}\n"

def check_paths(kind: str = "relative", **changes) -> dict:
    """The path tool's contract for the change: the harness contract with the two fields the tool
    adds to it."""
    return {**contract(kind), "project": PROJECT, "key": "key1", **changes}

def check_card(product_path: str = ".claude", command: str = CARD_COMMAND) -> str:
    return (f"# Project Context\n\n**Product path:** {product_path}   <!-- the anchor -->\n"
            f"**Test command:** {command}\n")

def forbidden_host():
    raise AssertionError("the check built the run host")

class ReadOnlyFiles:
    """The check's file collaborator: it can read a file and nothing else."""

    def __init__(self, files: FakeFiles) -> None:
        self._files = files
        self.reads: list[Path] = []

    def read_text(self, path: Path) -> str | None:
        self.reads.append(path)
        return self._files.read_text(path)

class CheckHarness:
    """The check through its real CLI, over a fake tree it can read and no collaborator that
    could start a process, take the lock or write."""

    def __init__(self, *, card: str | None = None, kind: str = "relative",
                 product_files: dict[str, str] | None = None) -> None:
        self.paths = check_paths(kind)
        root = Path(self.paths["product_worktree"])
        base = standard_files(**(product_files or {})).files
        self.files = FakeFiles({(root / path.relative_to(PRODUCT) if PRODUCT in path.parents
                                 else path): text for path, text in base.items()})
        self.card_path = Path(WORKTREE) / "system/projects/demo/project.md"
        self.files.files[self.card_path] = (
            card if card is not None else check_card(self.paths["product_path"]))
        self.read_only = ReadOnlyFiles(self.files)
        self.host = gate_suite.CheckHost(files=self.read_only, core_root=CORE,
                                         guest_job=FakeGuestJob(HOST_GUEST))
        self.out, self.err = io.StringIO(), io.StringIO()

    def stage(self, raw: dict | None = None, *, tracked: tuple[str, ...] = ("src/app.py",),
              inputs_text: str | None = None, paths: dict | None = None,
              paths_text: str | None = None, tracked_text: str | None = None,
              omit: tuple[str, ...] = ()) -> None:
        staged = {
            "inputs": (CHECK_INPUTS, inputs_text if inputs_text is not None else json.dumps(raw)),
            "paths": (CHECK_PATHS, paths_text if paths_text is not None
                      else json.dumps(paths if paths is not None else self.paths)),
            "tracked": (CHECK_TRACKED, tracked_text if tracked_text is not None
                        else "".join(f"{name}\n" for name in tracked)),
        }
        for name, (path, text) in staged.items():
            if name not in omit:
                self.files.files[path] = text

    def invoke(self, *extra: str) -> int:
        return gate_suite.main(
            ["check", "--worktree", WORKTREE, "--project", PROJECT, "--key", "key1",
             "--inputs", str(CHECK_INPUTS), "--paths", str(CHECK_PATHS),
             "--tracked-files", str(CHECK_TRACKED), *extra],
            check_host=self.host, host_factory=forbidden_host, stdout=self.out, stderr=self.err)

    def call(self, raw: dict | None = None, **staging) -> int:
        self.stage(raw, **staging)
        return self.invoke()

@pytest.fixture
def no_processes(monkeypatch):
    def refuse(*args, **kwargs):
        raise AssertionError("the check started a process")

    for name in ("run", "Popen", "call", "check_call", "check_output"):
        monkeypatch.setattr(subprocess, name, refuse)  # test-isolation: allowed — stdlib tripwire
    monkeypatch.setattr(os, "system", refuse)  # test-isolation: allowed — stdlib tripwire

def no_language_input() -> dict:
    raw = raw_input(candidates=[])
    raw["languages"] = {"declared": None, "invoked": None}
    return raw

NFDR_MAIN = "# Product\n\n## 8. Operational constraints\n\n- **QC-1:** on main\n"

class FakeRecordReader:
    """A read-at-revision collaborator that moves `main` after each time it is asked where it is."""

    def __init__(self, text: str | None = NFDR_MAIN, *, revisions=("rev1", "rev2"),
                 failure: str | None = None) -> None:
        self.text, self.failure = text, failure
        self.revisions = iter(revisions)
        self.calls: list[tuple] = []

    def main_revision(self, repository: str) -> str | None:
        self.calls.append(("main", repository))
        if self.failure:
            raise gate_suite.RecordReadFailure(self.failure)
        return next(self.revisions)

    def file_at(self, repository: str, revision: str, path: str) -> str | None:
        self.calls.append(("file", repository, revision, path))
        return self.text

OWNERS_MAC_ENTRY = (
    "- **QC-1:** The product's gates run on the owner's Mac — `environment: owners-mac`, the "
    "owner's call when the packet defaults did not resolve. Traces to: the runner pool. "
    "Verified by: the gate check answers `resolves`.")

CONTAINER_ENTRY = ("- **QC-2:** The gates run in a container — `environment: container`, "
                   "`image: docker.io/library/python`, `tag: 3.13`, `architecture: arm64`.")

def nfdr(*entries: str, heading: str = "## 8. Operational constraints", before: str = "") -> str:
    return ("# Product\n\n## 7. Quality\n\n- **QC-0:** nothing to run\n\n" + before + heading
            + "\n\n" + "\n".join(entries) + "\n")

def record_of(text: str | None, file: str = "docs/nfdr.md") -> gate_suite.DecisionRecord:
    return gate_suite.DecisionRecord("/work/product-repo", file, "rev1", text)

def _parse(raw: dict | None, record: gate_suite.DecisionRecord | None, files=None):
    return gate_suite.parse_request(
        copy.deepcopy(raw), files=files or standard_files(), product_checkout=PRODUCT,
        language_root=PRODUCT, core_root=CORE, project=PROJECT, record=record,
        guest_job=FakeGuestJob(HOST_GUEST))

CHECK_RECORD = CHECK_DIR / "record.json"

RECORD_FILE = ".claude/docs/nfdr.md"

def stage_record(harness: CheckHarness, text: str | None, *, file: str = RECORD_FILE,
                 as_text: str | None = None) -> None:
    prepared = record_of(text, file)
    harness.files.files[CHECK_RECORD] = (
        as_text if as_text is not None else json.dumps(prepared.as_json()))
