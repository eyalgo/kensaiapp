"""Layer 5 — the judging command run as a child process against real files.

Each test builds its files under its own `tmp_path`, outside any repository, so nothing is written
inside the checkout the tests run in.
"""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

from kensai.domain.acceptance_record import ACCEPTANCE_HOME

SCRIPT = Path(__file__).resolve().parent / "judge_acceptance.py"
PACKAGE = SCRIPT.parents[1]

RECORD = b"""\
who: A Person
when: 2026-12-01
until: 2027-03-01
report: p/security-report.md
line: 8
"""


@pytest.fixture
def environment(tmp_path):
    return {
        "PATH": os.environ["PATH"],
        "HOME": str(tmp_path),
        "GIT_CEILING_DIRECTORIES": str(tmp_path.resolve()),
    }


def command(
    *arguments: str, cwd: Path, environment: dict[str, str], script: Path = SCRIPT
) -> subprocess.CompletedProcess[bytes]:
    return subprocess.run(
        [sys.executable, str(script), *arguments], cwd=cwd, env=environment, capture_output=True
    )


def one_error_line(completed: subprocess.CompletedProcess[bytes], status: int = 1) -> str:
    assert (completed.returncode, completed.stdout) == (status, b"")
    lines = completed.stderr.decode("utf-8").splitlines()
    assert len(lines) == 1
    return lines[0]


def test_the_same_bytes_judged_from_two_places_give_the_same_answer(tmp_path, environment):
    answers = []
    for name in ("one", "two"):
        record = tmp_path / name / ACCEPTANCE_HOME / f"{name}.txt"
        record.parent.mkdir(parents=True)
        record.write_bytes(RECORD)
        cwd = tmp_path / f"cwd-{name}"
        cwd.mkdir()
        (cwd / f"other-{name}").write_bytes(name.encode())
        completed = command(str(record), cwd=cwd, environment=environment)
        assert (completed.returncode, completed.stderr) == (0, b"")
        answers.append(completed.stdout.replace(str(record).encode(), b"<record>"))

    assert answers[0] == answers[1]
    assert answers[0].startswith("<record>: taken — line 8 of ".encode())


def test_a_run_changes_no_file_and_writes_no_bytecode(tmp_path, environment):
    copy = tmp_path / "copy"
    shutil.copytree(PACKAGE, copy / "kensai", ignore=shutil.ignore_patterns("__pycache__"))
    folder = tmp_path / "folder"
    folder.mkdir()
    (folder / "r").write_bytes(RECORD)
    assert "PYTHONDONTWRITEBYTECODE" not in environment

    completed = command(
        "r", cwd=folder, environment=environment, script=copy / "kensai/entrypoints" / SCRIPT.name
    )

    assert (completed.returncode, completed.stderr) == (0, b"")
    assert [path.name for path in folder.iterdir()] == ["r"]
    assert (folder / "r").read_bytes() == RECORD
    assert list(copy.rglob("__pycache__")) == []


def test_a_missing_path_and_a_non_utf8_file_exit_1_with_one_line(tmp_path, environment):
    (tmp_path / "bytes").write_bytes(b"\xff\xfe")
    (tmp_path / "link").symlink_to("bytes")

    def line(name: str) -> str:
        return one_error_line(command(name, cwd=tmp_path, environment=environment))

    assert line("absent") == "absent: not a record — no file is at this path"
    assert line("bytes") == "bytes: not a record — not UTF-8 text"
    assert line(".") == ".: not a record — this path is a folder, not a file"
    assert line("link").startswith("link: not judged — this path could not be read: ")


def test_an_unknown_option_exits_2_with_nothing_on_stdout(tmp_path, environment):
    completed = command("--since", "r", cwd=tmp_path, environment=environment)

    assert "--since" in one_error_line(completed, status=2)


def test_the_lines_are_utf8_whatever_encoding_the_streams_are_given(tmp_path, environment):
    (tmp_path / "r").write_bytes(RECORD.replace(b"A Person", "É".encode()))
    (tmp_path / "empty").write_bytes(b"")
    ascii_streams = {**environment, "PYTHONIOENCODING": "ascii"}

    taken = command("r", cwd=tmp_path, environment=ascii_streams)
    refused = command("empty", cwd=tmp_path, environment=ascii_streams)

    assert "accepted by É on".encode() in taken.stdout
    assert refused.stderr.startswith("empty: refused — who is missing\n".encode())


def test_a_reader_that_closed_the_pipe_ends_the_run_without_a_traceback(tmp_path, environment):
    (tmp_path / "r").write_bytes(RECORD)
    read_end, write_end = os.pipe()
    os.close(read_end)
    try:
        completed = subprocess.run(
            [sys.executable, str(SCRIPT), "r"],
            cwd=tmp_path,
            env=environment,
            stdout=write_end,
            stderr=subprocess.PIPE,
        )
    finally:
        os.close(write_end)

    assert (completed.returncode, completed.stderr) == (1, b"")
