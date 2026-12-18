"""Gate characterization cases: test_gate_suite_record_1."""

from __future__ import annotations

from pathlib import Path
import pytest
import gate_suite
import io
import json
import subprocess

from testing.test_gate_suite_checks_support import (
    CHECK_DIR,
    CHECK_PATHS,
    FakeRecordReader,
    NFDR_MAIN,
    ReadOnlyFiles,
    check_card,
    check_paths,
    forbidden_host,
)

from testing.test_gate_suite_copies_support import (
    _git,
)

from testing.test_gate_suite_execution_support import (
    WORKTREE,
)

from testing.test_gate_suite_findings_support import (
    FakeFiles,
    PROJECT,
)


def _commit_all(repo: Path, message: str) -> None:
    _git("add", "-A", cwd=repo)
    _git("-c", "user.name=t", "-c", "user.email=t@t", "commit", "-qm", message, cwd=repo)

def _repository(tmp_path: Path, files: dict[str, str], *, branch: str = "main",
                name: str = "repo") -> Path:
    repo = tmp_path / name
    repo.mkdir()
    _git("init", "-q", "-b", branch, cwd=repo)
    for relative, text in files.items():
        (repo / relative).parent.mkdir(parents=True, exist_ok=True)
        (repo / relative).write_text(text, encoding="utf-8")
    _commit_all(repo, "first")
    return repo

def _contract_for(repo: Path, product_path: str) -> dict:
    return {"product_repo": str(repo), "product_path": product_path}

def _main_revision(repo: Path) -> str:
    return _git("rev-parse", "main", cwd=repo).strip()

RECORD_LAYOUTS = {
    # name: (files main holds, product path as the contract gives it, the decision file's path)
    "relative-root": ({"docs/nfdr.md": NFDR_MAIN}, ".", "docs/nfdr.md"),
    "relative-nested": ({"docs/nfdr.md": "# another product's\n", "app/docs/nfdr.md": NFDR_MAIN},
                        "app", "app/docs/nfdr.md"),
    "external-root": ({"docs/nfdr.md": NFDR_MAIN}, "REPO", "docs/nfdr.md"),
    "external-subdirectory": ({"docs/nfdr.md": "# another product's\n",
                               "app/docs/nfdr.md": NFDR_MAIN}, "REPO/app", "app/docs/nfdr.md"),
}

@pytest.mark.parametrize("layout", RECORD_LAYOUTS)
def test_record_reads_the_product_nfdr_from_committed_local_main(layout, tmp_path):
    files, declared, expected_file = RECORD_LAYOUTS[layout]
    repo = _repository(tmp_path, files)
    # A branch holds a conflicting entry and is the checked-out one: its file is on disk, and it
    # is not the record.
    _git("checkout", "-q", "-b", "key1", cwd=repo)
    (repo / expected_file).write_text("## 8. Operational constraints\n\n- **QC-9:** branch\n")
    _commit_all(repo, "branch edit")
    product_path = declared.replace("REPO", str(repo))

    record = gate_suite.read_decision_record(
        _contract_for(repo, product_path), gate_suite.GitRecordReader(subprocess.run))

    assert record == gate_suite.DecisionRecord(
        repository=str(repo), file=expected_file, revision=_main_revision(repo), text=NFDR_MAIN)

def test_record_ignores_uncommitted_edits_and_refreshes_after_commit(tmp_path):
    repo = _repository(tmp_path, {"docs/nfdr.md": NFDR_MAIN})
    contract = _contract_for(repo, ".")
    reader = gate_suite.GitRecordReader(subprocess.run)
    first = gate_suite.read_decision_record(contract, reader)

    (repo / "docs/nfdr.md").write_text("an uncommitted edit\n")
    assert gate_suite.read_decision_record(contract, reader) == first

    _commit_all(repo, "commit the edit")
    second = gate_suite.read_decision_record(contract, reader)
    assert second.text == "an uncommitted edit\n"
    assert second.revision == _main_revision(repo) != first.revision

def test_record_absence_is_distinct_from_read_failure(tmp_path):
    reader = gate_suite.GitRecordReader(subprocess.run)

    no_main = _repository(tmp_path, {"docs/nfdr.md": NFDR_MAIN}, branch="trunk", name="a")
    record = gate_suite.read_decision_record(_contract_for(no_main, "."), reader)
    assert (record.revision, record.text) == (None, None)

    no_file = _repository(tmp_path, {"README.md": "x\n"}, name="b")
    record = gate_suite.read_decision_record(_contract_for(no_file, "."), reader)
    assert record.revision == _main_revision(no_file) and record.text is None

    empty = _repository(tmp_path, {"docs/nfdr.md": ""}, name="c")
    assert gate_suite.read_decision_record(_contract_for(empty, "."), reader).text == ""

    # Failures are errors, in the command's own words, and never an absent record.
    not_a_repository = tmp_path / "d"
    not_a_repository.mkdir()
    with pytest.raises(gate_suite.RecordReadError) as error:
        gate_suite.read_decision_record(_contract_for(not_a_repository, "."), reader)
    assert str(error.value).startswith(
        f"the product's docs/nfdr.md cannot be read from the main branch of {not_a_repository}: ")
    assert not str(error.value).endswith("\n")

    undecodable = _repository(tmp_path, {"README.md": "x\n"}, name="e")
    (undecodable / "docs").mkdir()
    (undecodable / "docs/nfdr.md").write_bytes(b"\xff\xfe not utf-8")
    _commit_all(undecodable, "binary")
    with pytest.raises(gate_suite.RecordReadError, match="docs/nfdr.md is not UTF-8 text"):
        gate_suite.read_decision_record(_contract_for(undecodable, "."), reader)

    a_folder = _repository(tmp_path, {"docs/nfdr.md/part.md": "x\n"}, name="f")
    with pytest.raises(gate_suite.RecordReadError, match="docs/nfdr.md is not a file"):
        gate_suite.read_decision_record(_contract_for(a_folder, "."), reader)

class RecordingRun:
    """The real reader's process runner, handed in: each command it is given is recorded, then
    run for real."""

    def __init__(self) -> None:
        self.sent: list[list[str]] = []

    def __call__(self, argv, **kwargs):
        self.sent.append(list(argv))
        return subprocess.run(argv, **kwargs)

def test_record_reads_one_revision_without_git_mutation(tmp_path):
    reader = FakeRecordReader()
    record = gate_suite.read_decision_record(_contract_for(Path("/p/repo"), "app"), reader)
    # `main` is resolved once and the file read at that commit, though `main` moves straight after.
    assert reader.calls == [("main", "/p/repo"), ("file", "/p/repo", "rev1", "app/docs/nfdr.md")]
    assert record == gate_suite.DecisionRecord("/p/repo", "app/docs/nfdr.md", "rev1", NFDR_MAIN)

    # The real reader sends read-only plumbing only, and no probe or suite is involved.
    repo = _repository(tmp_path, {"docs/nfdr.md": NFDR_MAIN})
    run = RecordingRun()
    record = gate_suite.read_decision_record(
        _contract_for(repo, "."), gate_suite.GitRecordReader(run=run))
    assert record.text == NFDR_MAIN
    assert {argv[3] for argv in run.sent} == {"rev-parse", "ls-tree", "cat-file"}
    assert all(argv[:3] == ["git", "-C", str(repo)] for argv in run.sent)

def test_the_real_record_reader_takes_its_process_runner_with_no_default():
    # A default runner would let a caller omit the seam and get `subprocess.run` without saying so.
    with pytest.raises(TypeError):
        gate_suite.GitRecordReader()

class RecordHarness:
    """The `record` command through its real CLI, over a fake tree and a fake reader."""

    def __init__(self, reader=None, *, paths: dict | None = None) -> None:
        self.paths = paths if paths is not None else check_paths()
        self.files = FakeFiles({Path(WORKTREE) / "system/projects/demo/project.md": check_card(),
                                CHECK_PATHS: json.dumps(self.paths)})
        self.reader = reader if reader is not None else FakeRecordReader()
        self.out, self.err = io.StringIO(), io.StringIO()

    def invoke(self, *, worktree: str = WORKTREE) -> int:
        return gate_suite.main(
            ["record", "--worktree", worktree, "--project", PROJECT, "--key", "key1",
             "--paths", str(CHECK_PATHS)],
            record_host=gate_suite.RecordHost(files=ReadOnlyFiles(self.files), reader=self.reader),
            host_factory=forbidden_host, stdout=self.out, stderr=self.err)

def test_record_cli_emits_validated_present_and_absent_snapshots():
    present = RecordHarness(FakeRecordReader("line one\n\n  `x` — é\n"))
    assert present.invoke() == 0
    assert present.err.getvalue() == ""
    assert json.loads(present.out.getvalue()) == {
        "repository": "/work/product-repo", "file": ".claude/docs/nfdr.md", "revision": "rev1",
        "text": "line one\n\n  `x` — é\n"}
    present.files.files[CHECK_DIR / "record.json"] = present.out.getvalue()
    assert gate_suite.load_decision_record(
        ReadOnlyFiles(present.files), str(CHECK_DIR / "record.json")) == (
            gate_suite.DecisionRecord("/work/product-repo", ".claude/docs/nfdr.md", "rev1",
                                      "line one\n\n  `x` — é\n"))

    absent = RecordHarness(FakeRecordReader(None))
    assert absent.invoke() == 0
    assert json.loads(absent.out.getvalue())["text"] is None
    assert json.loads(absent.out.getvalue())["revision"] == "rev1"

    # Nothing prepared is trusted unread: bad context stops the command before any read.
    for name, change in {
        "unreadable": lambda h: h.files.files.pop(CHECK_PATHS),
        "malformed": lambda h: h.files.files.update({CHECK_PATHS: "not json"}),
        "another project": lambda h: h.files.files.update(
            {CHECK_PATHS: json.dumps(check_paths(project="other"))}),
        "a field missing": lambda h: h.files.files.update({CHECK_PATHS: json.dumps(
            {k: v for k, v in check_paths().items() if k != "product_repo"})}),
    }.items():
        broken = RecordHarness()
        change(broken)
        assert broken.invoke() == 2, name
        assert broken.out.getvalue() == "" and broken.err.getvalue().startswith("gate_suite: ")
        assert broken.reader.calls == [], name

    unreadable_main = RecordHarness(FakeRecordReader(failure="fatal: bad object"))
    assert unreadable_main.invoke() == 2
    assert unreadable_main.out.getvalue() == ""
    assert unreadable_main.err.getvalue() == (
        "gate_suite: the product's .claude/docs/nfdr.md cannot be read from the main branch of "
        "/work/product-repo: fatal: bad object\n")
