"""Layer 2 — the review-result command on real files in a temporary instance.

Every case lays out a main checkout that holds a `.worktrees/<key>` folder with the change folder in
it. `main` is handed the real file reader and the real bytes reader; nothing is faked, and the
streams are in-memory.
"""

from __future__ import annotations

import hashlib
from io import StringIO
from pathlib import Path

import pytest
from chain import Files

from kensai.entrypoints.review_result import main, read_file_bytes

KEY = "2026-12-16_a-change"
PROJECT = "demo"
USAGE = (
    "usage: review_result.py <made-from | check> --instance-root <main checkout> "
    "--project <project> --key <key>"
)
RESULT = (
    "Run: claude-20261216.phases.jsonl\n\nLanguage resolution:\n- Python — step 1\n\n"
    "Step 1b review:\n- Design coverage: the instruction covers the design\n\n"
)
DOCUMENT_TEXT = {
    "tl_instruction.md": "plan\n",
    "change_design.md": "design\n",
    "change_spec.md": "spec\n",
}
VERDICTS = {
    "counts": (
        0,
        "review_result: the saved review result counts — no document it was made from has changed "
        "since it was saved\n",
    ),
    "unsaved": (
        1,
        "review_result: no whole review result is saved — review_result.md is missing, has no "
        "Run: line, or has no entry under its Language resolution: line\n",
    ),
    "no-record": (
        1,
        "review_result: the saved review result does not count — it carries no readable record of "
        "what it was made from\n",
    ),
    "stale": (
        1,
        "review_result: the saved review result no longer counts — a document it was made from has "
        "changed since it was saved\n",
    ),
}


class Instance:
    """One temporary instance: a main checkout with the change folder in the change's worktree."""

    def __init__(self, tmp_path: Path) -> None:
        self.root = tmp_path / "inst"
        self.change = (self.root / ".worktrees" / KEY / "system" / "projects" / PROJECT
                       / "journey" / "tobiishi" / KEY)
        self.change.mkdir(parents=True)
        for name, text in DOCUMENT_TEXT.items():
            (self.change / name).write_text(text)
        self.result = self.change / "review_result.md"

    def argv(self, verb: str) -> list[str]:
        return [verb, "--instance-root", str(self.root), "--project", PROJECT, "--key", KEY]

    def run(self, argv: list[str]) -> tuple[int, str, str]:
        stdout, stderr = StringIO(), StringIO()
        code = main(argv, files=Files(), read_bytes=read_file_bytes, stdout=stdout, stderr=stderr)
        return code, stdout.getvalue(), stderr.getvalue()

    def made_from(self) -> str:
        code, stdout, stderr = self.run(self.argv("made-from"))
        assert (code, stderr) == (0, "")
        return stdout

    def save(self, *, record: bool = True) -> None:
        self.result.write_text(RESULT + (self.made_from() if record else ""))

    def tree(self) -> dict[str, bytes]:
        return {str(p.relative_to(self.root)): p.read_bytes()
                for p in sorted(self.root.rglob("*")) if p.is_file()}


def _entry(name: str) -> str:
    return f"- {name}: sha256 {hashlib.sha256(DOCUMENT_TEXT[name].encode()).hexdigest()}\n"


@pytest.fixture
def instance(tmp_path: Path) -> Instance:
    return Instance(tmp_path)


def test_made_from_prints_each_documents_hash(instance: Instance) -> None:
    assert instance.made_from() == "Made from:\n" + "".join(map(_entry, DOCUMENT_TEXT))


def test_made_from_reads_a_missing_plan_as_absent(instance: Instance) -> None:
    (instance.change / "tl_instruction.md").unlink()

    assert instance.made_from() == (
        "Made from:\n- tl_instruction.md: absent\n"
        + _entry("change_design.md") + _entry("change_spec.md")
    )


def _make_unsaved(instance: Instance) -> None:
    pass


def _make_no_record(instance: Instance) -> None:
    instance.save(record=False)


def _make_stale(instance: Instance) -> None:
    instance.save()
    (instance.change / "change_design.md").write_text("edited\n")


def _make_counts(instance: Instance) -> None:
    instance.save()


@pytest.mark.parametrize(
    ("state", "prepare"),
    [("unsaved", _make_unsaved), ("no-record", _make_no_record), ("stale", _make_stale),
     ("counts", _make_counts)],
)
def test_check_prints_the_line_for_each_standing(instance: Instance, state, prepare) -> None:
    prepare(instance)
    expected_code, line = VERDICTS[state]

    assert instance.run(instance.argv("check")) == (expected_code, line, "")


def test_a_result_saved_with_made_from_output_counts(instance: Instance) -> None:
    instance.result.write_text(RESULT)
    with instance.result.open("a") as result:
        result.write(instance.made_from())

    assert instance.run(instance.argv("check")) == (*VERDICTS["counts"], "")


def test_check_reads_an_unreadable_result_as_not_saved(instance: Instance) -> None:
    instance.result.write_bytes(b"\xff\xfe\n")

    assert instance.run(instance.argv("check")) == (*VERDICTS["unsaved"], "")


def test_usage_errors_exit_2(instance: Instance) -> None:
    root = str(instance.root)
    elsewhere = str(instance.root.parent)
    flags = ("--instance-root", root, "--project", PROJECT, "--key", KEY)
    cases = {
        (): f"review_result: made-from or check is required — {USAGE}",
        ("--project", PROJECT): f"review_result: made-from or check is required — {USAGE}",
        ("bogus", *flags): (
            "review_result: unknown verb 'bogus' — the verbs are made-from and check"),
        ("check", "--instance-root", root, "--project", PROJECT): (
            f"review_result: --key is required — {USAGE}"),
        ("check",): f"review_result: --instance-root is required — {USAGE}",
        ("check", "--instance-root", root, "--project", PROJECT, "--key"): (
            f"review_result: --key needs a value — {USAGE}"),
        ("check", "extra", *flags): f"review_result: unexpected argument 'extra' — {USAGE}",
        ("made-from", "--instance-root", elsewhere, "--project", PROJECT, "--key", KEY): (
            f"review_result: no worktree for {KEY} under {elsewhere} — --instance-root is the "
            f"main checkout that holds .worktrees/{KEY}"),
    }

    for argv, line in cases.items():
        assert instance.run(list(argv)) == (2, "", line + "\n"), argv


@pytest.mark.parametrize("ledger_text", [None, "already there\n"])
def test_the_ledger_is_never_created_or_changed(
    instance: Instance, tmp_path: Path, monkeypatch, ledger_text
) -> None:
    ledger = tmp_path / "run.phases.jsonl"
    if ledger_text is not None:
        ledger.write_text(ledger_text)
    monkeypatch.setenv("KENSAIAPP_PHASE_LEDGER", str(ledger))

    instance.run(instance.argv("made-from"))
    instance.run(instance.argv("check"))

    assert (ledger.read_text() if ledger.exists() else None) == ledger_text


def test_neither_verb_writes_a_file(instance: Instance) -> None:
    instance.save()
    before = instance.tree()

    instance.run(instance.argv("made-from"))
    instance.run(instance.argv("check"))

    assert instance.tree() == before
