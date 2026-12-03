"""Layer 2 tests of the real process adapter — real children, run inside `tmp_path`."""

from __future__ import annotations

import dataclasses
import os
import sys
from pathlib import Path

import pytest

from kensai.adapters.process_runner import SubprocessRunner
from kensai.ports import process_runner as process_port
from kensai.ports.process_runner import Completed, CompletedBytes, Handle, ProcessRunner

PRINT_CWD_AND_X = "import os,sys; print(os.getcwd(), os.environ.get('X')); sys.exit(0)"
PRINT_SESSION_ID = "import os; print(os.getsid(0))"


def spawn_and_wait(tmp_path: Path, code: str, *, env: dict[str, str], new_session: bool) -> str:
    """Start `code` as a child logging into `tmp_path`, wait for it, and return the log text."""
    log = tmp_path / "out.log"
    handle = SubprocessRunner().spawn(
        [sys.executable, "-c", code],
        cwd=tmp_path,
        env=env,
        log=log,
        new_session=new_session,
    )
    assert handle.wait() == 0
    return log.read_text()


def test_spawn_starts_argv_in_cwd_with_the_given_env_and_appends_output_to_log(tmp_path):
    log = tmp_path / "out.log"
    handle = SubprocessRunner().spawn(
        [sys.executable, "-c", PRINT_CWD_AND_X],
        cwd=tmp_path,
        env={"X": "1"},
        log=log,
        new_session=True,
    )
    assert isinstance(handle, Handle)
    assert handle.wait() == 0
    assert log.read_text() == f"{tmp_path.resolve()} 1\n"


def test_spawn_with_new_session_makes_the_child_a_session_leader(tmp_path):
    log = tmp_path / "out.log"
    handle = SubprocessRunner().spawn(
        [sys.executable, "-c", PRINT_SESSION_ID],
        cwd=tmp_path,
        env={},
        log=log,
        new_session=True,
    )
    assert handle.wait() == 0
    assert log.read_text() == f"{handle.pid}\n"


def test_spawn_without_new_session_keeps_the_callers_session(tmp_path):
    output = spawn_and_wait(tmp_path, PRINT_SESSION_ID, env={}, new_session=False)
    assert output == f"{os.getsid(0)}\n"


def test_spawn_appends_to_an_existing_log(tmp_path):
    (tmp_path / "out.log").write_text("earlier line\n")
    output = spawn_and_wait(tmp_path, "print('later line')", env={}, new_session=False)
    assert output == "earlier line\nlater line\n"


def test_spawn_log_receives_standard_output_and_standard_error(tmp_path):
    code = "import sys; print('to out'); sys.stdout.flush(); print('to err', file=sys.stderr)"
    output = spawn_and_wait(tmp_path, code, env={}, new_session=False)
    assert output.splitlines() == ["to out", "to err"]


def test_spawn_gives_the_child_end_of_file_on_standard_input(tmp_path):
    output = spawn_and_wait(
        tmp_path, "import sys; print(repr(sys.stdin.read()))", env={}, new_session=False
    )
    assert output == "''\n"


def test_spawn_gives_the_child_exactly_the_env_it_is_handed(tmp_path, monkeypatch):
    monkeypatch.setenv("KENSAI_ADAPTER_TEST_ONLY", "present")
    code = "import os; print(os.environ.get('KENSAI_ADAPTER_TEST_ONLY'))"
    output = spawn_and_wait(tmp_path, code, env={}, new_session=False)
    assert output == "None\n"


def test_spawn_runs_argv_with_no_shell_between(tmp_path):
    log = tmp_path / "out.log"
    handle = SubprocessRunner().spawn(
        [sys.executable, "-c", "import sys; print(sys.argv[1])", "$X; echo shell-ran"],
        cwd=tmp_path,
        env={"X": "expanded"},
        log=log,
        new_session=False,
    )
    assert handle.wait() == 0
    assert log.read_text() == "$X; echo shell-ran\n"


def test_spawn_of_a_missing_program_raises_oserror(tmp_path):
    with pytest.raises(OSError):
        SubprocessRunner().spawn(
            [str(tmp_path / "no-such-program")],
            cwd=tmp_path,
            env={},
            log=tmp_path / "out.log",
            new_session=False,
        )


def test_run_returns_the_exit_code_and_both_outputs(tmp_path):
    code = (
        "import sys; s=sys.stdin.read(); print(s.upper()); "
        "print('e', file=sys.stderr); sys.exit(3)"
    )
    completed = SubprocessRunner().run(
        [sys.executable, "-c", code], cwd=tmp_path, env={}, input="hi"
    )
    assert completed == Completed(3, "HI\n", "e\n")


def test_run_starts_argv_in_cwd_with_exactly_the_given_env(tmp_path, monkeypatch):
    monkeypatch.setenv("KENSAI_ADAPTER_TEST_ONLY", "present")
    code = (
        "import os; "
        "print(os.getcwd(), os.environ.get('X'), os.environ.get('KENSAI_ADAPTER_TEST_ONLY'))"
    )
    completed = SubprocessRunner().run(
        [sys.executable, "-c", code], cwd=tmp_path, env={"X": "1"}, input=""
    )
    assert completed == Completed(0, f"{tmp_path.resolve()} 1 None\n", "")


def test_process_port_run_bytes_raises_not_implemented():
    with pytest.raises(NotImplementedError):
        ProcessRunner().run_bytes(["x"], cwd=Path("/r"), env={}, input="")


def test_completed_bytes_is_frozen_and_exported():
    completed = CompletedBytes(0, b"out", "err")

    with pytest.raises(dataclasses.FrozenInstanceError):
        completed.stdout = b"changed"
    assert "CompletedBytes" in process_port.__all__


def test_run_bytes_returns_non_utf8_output_byte_for_byte(tmp_path):
    code = (
        "import sys; sys.stdout.buffer.write(bytes([0xff, 0xfe])); "
        "sys.stderr.write('e\\n'); sys.exit(3)"
    )

    completed = SubprocessRunner().run_bytes(
        [sys.executable, "-c", code], cwd=tmp_path, env={}, input=""
    )

    assert completed == CompletedBytes(3, b"\xff\xfe", "e\n")


def test_run_bytes_sends_input_and_starts_argv_in_cwd_with_exactly_the_given_env(
    tmp_path, monkeypatch
):
    monkeypatch.setenv("ONLY_IN_THE_TEST_PROCESS", "1")
    code = (
        "import os,sys; print(sys.stdin.read(), os.getcwd(), os.environ.get('X'), "
        "os.environ.get('ONLY_IN_THE_TEST_PROCESS'))"
    )

    completed = SubprocessRunner().run_bytes(
        [sys.executable, "-c", code], cwd=tmp_path, env={"X": "1"}, input="hi"
    )

    assert completed == CompletedBytes(0, f"hi {tmp_path.resolve()} 1 None\n".encode(), "")
