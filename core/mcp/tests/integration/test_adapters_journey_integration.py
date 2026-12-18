"""Tests for the journey server's adapters that reach past a test's own `tmp_path`: the process
adapter running real programs, and the scan of the package's modules.

The tests over a test's own `tmp_path` alone are in `unit/test_adapters_journey.py`.
"""

from __future__ import annotations

import ast
import os
import signal
import subprocess
import sys
import textwrap
import threading
from pathlib import Path

import pytest
from kensai_mcp.adapters.journey import ProgramSeedItems, SubprocessLauncherProcess
from kensai_mcp.domain.journey.launcher_call import LauncherEnding
from kensai_mcp.domain.journey.seed_item_reading import (
    ItemTick,
    SeedItemReading,
    SeedItemsUnreadable,
)
from server_test_support import PACKAGE_ROOT, TOOLS_DIR
from testing.seed_item_lines import SHARED_ITEMS

JOIN_BOUND_SECONDS = 60
REFUSAL_LINE = "skill: no system/projects/widgets/ at /tmp/x (is 'widgets' a real project?)"
ADAPTERS_MODULE = "kensai_mcp.adapters.journey"
SEED_ITEMS_PROGRAM = TOOLS_DIR / "kensai" / "entrypoints" / "read_seed_items.py"


def _imports_the_adapters(path: Path) -> bool:
    """Whether the file imports the adapters module, by any of the three spellings."""
    for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
        if isinstance(node, ast.ImportFrom) and node.module == ADAPTERS_MODULE:
            return True
        if isinstance(node, ast.ImportFrom) and node.module == "kensai_mcp.adapters":
            if any(alias.name == "journey" for alias in node.names):
                return True
        if isinstance(node, ast.Import):
            if any(alias.name == ADAPTERS_MODULE for alias in node.names):
                return True
    return False


def test_no_module_of_the_package_but_the_server_imports_the_adapters():
    modules = [
        path
        for folder in ("domain/journey", "entrypoints/kensaiapp")
        for path in sorted((PACKAGE_ROOT / folder).glob("*.py"))
        if not path.name.startswith("test_")
    ]

    assert {path.name for path in modules if _imports_the_adapters(path)} == {"server.py"}


def _program(directory: Path, body: str, name: str = "program", mode: int = 0o755) -> Path:
    """A script the test runs with the suite's own interpreter; `body` is its Python."""
    path = directory / name
    path.write_text(f"#!{sys.executable}\n" + textwrap.dedent(body), encoding="utf-8")
    path.chmod(mode)
    return path


def _run(program: Path, cwd: Path) -> LauncherEnding:
    return SubprocessLauncherProcess().run((str(program),), cwd)


def test_a_program_that_prints_a_line_and_exits_zero_started(tmp_path):
    program = _program(tmp_path, 'print("Provider:  claude")\n')

    ending = _run(program, tmp_path)

    assert ending.exit_status == 0
    assert ending.started is True
    assert ending.stdout == "Provider:  claude\n"
    assert ending.stderr == ""


def test_a_program_that_refuses_on_standard_error_and_exits_one_did_not_start(tmp_path):
    program = _program(
        tmp_path,
        f"""\
        import sys
        sys.stderr.write({REFUSAL_LINE!r} + "\\n")
        sys.exit(1)
        """,
    )

    ending = _run(program, tmp_path)

    assert ending.exit_status == 1
    assert ending.started is False
    assert ending.stderr == REFUSAL_LINE + "\n"
    assert ending.stdout == ""


def test_a_program_ended_by_a_signal_reports_the_signal_not_a_status(tmp_path):
    program = _program(
        tmp_path,
        """\
        import os, signal
        os.kill(os.getpid(), signal.SIGTERM)
        """,
    )

    ending = _run(program, tmp_path)

    assert ending.signal == signal.SIGTERM == 15
    assert ending.exit_status is None
    assert ending.started is False


def test_a_path_that_does_not_exist_and_a_file_without_the_executable_bit_could_not_be_started(
    tmp_path,
):
    missing = tmp_path / "no-such-program"
    not_executable = _program(tmp_path, 'print("never runs")\n', name="plain", mode=0o644)

    for program in (missing, not_executable):
        ending = _run(program, tmp_path)

        assert ending.launch_error
        assert ending.exit_status is None
        assert ending.signal is None
        assert ending.stdout == ""
        assert ending.stderr == ""
        assert ending.started is False


def test_a_leftover_process_holding_the_streams_open_does_not_hold_the_call(tmp_path):
    pid_file = tmp_path / "child.pid"
    program = _program(
        tmp_path,
        f"""\
        import subprocess, sys
        child_source = (
            "import signal, sys\\n"
            "signal.signal(signal.SIGUSR1, lambda *_: sys.exit(0))\\n"
            "while True:\\n"
            "    signal.pause()\\n"
        )
        child = subprocess.Popen([sys.executable, "-c", child_source])
        with open({str(pid_file)!r}, "w") as handle:
            handle.write(str(child.pid))
        """,
    )
    endings: list[LauncherEnding] = []
    runner = threading.Thread(target=lambda: endings.append(_run(program, tmp_path)))

    try:
        runner.start()
        runner.join(JOIN_BOUND_SECONDS)
        returned = not runner.is_alive()
        assert returned, "run did not return while a leftover held the streams"
        assert endings[0].exit_status == 0
        assert endings[0].started is True
        child_pid = int(pid_file.read_text(encoding="utf-8"))
        os.kill(child_pid, signal.SIGUSR1)
    finally:
        if pid_file.exists():
            try:
                os.kill(int(pid_file.read_text(encoding="utf-8")), signal.SIGKILL)
            except (ProcessLookupError, ValueError):
                pass
        runner.join(JOIN_BOUND_SECONDS)


def test_a_megabyte_on_each_stream_arrives_whole(tmp_path):
    program = _program(
        tmp_path,
        """\
        import sys
        sys.stdout.write("a" * 1048576)
        sys.stderr.write("b" * 1048576)
        """,
    )

    ending = _run(program, tmp_path)

    assert ending.stdout == "a" * 1048576
    assert ending.stderr == "b" * 1048576


def test_a_program_reading_standard_input_reads_end_of_file_at_once(tmp_path):
    program = _program(
        tmp_path,
        """\
        import sys
        print(len(sys.stdin.buffer.read()))
        """,
    )

    ending = _run(program, tmp_path)

    assert ending.stdout == "0\n"


def test_the_program_runs_in_the_working_directory_given(tmp_path):
    working = tmp_path / "elsewhere"
    working.mkdir()
    program = _program(
        tmp_path,
        """\
        import os
        print(os.getcwd())
        """,
    )

    ending = _run(program, working)

    assert Path(ending.stdout.strip()).resolve() == working.resolve()


def test_a_byte_that_is_not_utf8_comes_back_as_the_replacement_character(tmp_path):
    program = _program(
        tmp_path,
        """\
        import sys
        sys.stdout.buffer.write(b"\\xff")
        """,
    )

    ending = _run(program, tmp_path)

    assert ending.stdout == "�"


def _in_a_route_section(item_text: str) -> str:
    return f"## Stations\n{item_text}\n"


def _real_program() -> ProgramSeedItems:
    return ProgramSeedItems((sys.executable, str(SEED_ITEMS_PROGRAM)))


def _stand_in(tmp_path: Path, body: str) -> ProgramSeedItems:
    """The adapter over a script written in `tmp_path` that stands in for the program."""
    script = tmp_path / "stand_in.py"
    script.write_text(textwrap.dedent(body), encoding="utf-8")
    return ProgramSeedItems((sys.executable, str(script)))


@pytest.mark.parametrize("entry", SHARED_ITEMS, ids=[entry.name for entry in SHARED_ITEMS])
def test_each_shared_item_is_read_back_as_the_reading_of_its_own_fields(entry):
    tick = None if entry.tick is None else ItemTick(entry.tick.name.lower())

    readings = _real_program().read(_in_a_route_section(entry.text))

    assert readings == (SeedItemReading(tick=tick, name=entry.name, slug=entry.slug),)


def test_a_program_that_exits_3_with_text_on_standard_error_raises_unreadable_naming_both(
    tmp_path,
):
    program = _stand_in(
        tmp_path,
        """
        import sys
        sys.stderr.write("the grammar fell over")
        sys.exit(3)
        """,
    )

    with pytest.raises(SeedItemsUnreadable) as raised:
        program.read("")

    assert "3" in str(raised.value)
    assert "the grammar fell over" in str(raised.value)


def test_a_program_that_cannot_be_started_raises_unreadable_chained_from_the_os_error(tmp_path):
    program = ProgramSeedItems((str(tmp_path / "no-such-program"),))

    with pytest.raises(SeedItemsUnreadable) as raised:
        program.read("")

    assert isinstance(raised.value.__cause__, OSError)


def test_a_script_that_does_not_exist_raises_unreadable_naming_how_the_interpreter_ended(
    tmp_path,
):
    missing = tmp_path / "missing.py"
    program = ProgramSeedItems((sys.executable, str(missing)))

    with pytest.raises(SeedItemsUnreadable) as raised:
        program.read("")

    message = str(raised.value)
    assert "missing.py" in message
    # What the interpreter writes names the path and an errno, either of which may hold the digit
    # of its exit status, so the status is looked for in the message without them.
    ended = subprocess.run((sys.executable, str(missing)), capture_output=True, check=False)
    written = ended.stderr.decode("utf-8", errors="replace").strip()
    assert written in message
    assert str(ended.returncode) in message.replace(written, "")


def test_a_program_ended_by_a_signal_raises_unreadable_naming_the_signal(tmp_path):
    program = _stand_in(
        tmp_path,
        """
        import os
        import signal
        os.kill(os.getpid(), signal.SIGTERM)
        """,
    )

    with pytest.raises(SeedItemsUnreadable) as raised:
        program.read("")

    message = str(raised.value).replace(str(tmp_path), "")
    assert "signal" in message
    assert str(int(signal.SIGTERM)) in message


_WRONG_OUTPUT = {
    "an empty object": "{}",
    "an object missing slug": '[{"tick": "open", "name": "a"}]',
    "output that is not json": "this is not json",
    "an unknown tick": '[{"tick": "done", "name": "a", "slug": null}]',
    "an extra key": '[{"tick": "open", "name": "a", "slug": null, "extra": 1}]',
    "a name that is not a string": '[{"tick": "open", "name": 7, "slug": null}]',
    "a slug that is not a string": '[{"tick": "open", "name": "a", "slug": 7}]',
    "a tick that is not a string": '[{"tick": ["open"], "name": "a", "slug": null}]',
    "a right object then a wrong one": (
        '[{"tick": "open", "name": "a", "slug": "a"}, {"tick": "open", "name": "b"}]'
    ),
}


@pytest.mark.parametrize("printed", _WRONG_OUTPUT.values(), ids=_WRONG_OUTPUT.keys())
def test_output_that_is_not_an_array_of_the_wire_objects_raises_unreadable(tmp_path, printed):
    program = _stand_in(tmp_path, f"print({printed!r})\n")

    with pytest.raises(SeedItemsUnreadable):
        program.read("")


def test_output_that_is_not_utf_8_raises_unreadable(tmp_path):
    program = _stand_in(
        tmp_path,
        """
        import sys
        sys.stdout.buffer.write(b"[\\xff]")
        """,
    )

    with pytest.raises(SeedItemsUnreadable):
        program.read("")


def test_non_ascii_text_reaches_the_program_as_utf_8():
    readings = _real_program().read(_in_a_route_section("- [ ] caf\u00e9 \u2014 a clause"))

    assert readings == (SeedItemReading(tick=ItemTick.OPEN, name="caf\u00e9", slug=None),)
