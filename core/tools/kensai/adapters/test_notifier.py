"""Tests of the `Notifier` port and of its real adapter, `CommandLineNotifier`.

The port is read off its class: its shape is inspected, and its one method is called to show it
raises. The adapter is built over the checked mock of `ProcessRunner`, so no test here starts a
process, opens a file or reaches the network.
"""

from __future__ import annotations

import abc
import ast
import inspect
import typing
from collections.abc import Mapping
from pathlib import Path
from types import ModuleType
from unittest.mock import call, create_autospec

import pytest

from kensai.adapters import notifier as notifier_adapter
from kensai.adapters.notifier import CommandLineNotifier
from kensai.ports import notifier as notifier_port
from kensai.ports.notifier import Notifier
from kensai.ports.process_runner import Completed, ProcessRunner

POSITIONAL = inspect.Parameter.POSITIONAL_OR_KEYWORD
KEYWORD_ONLY = inspect.Parameter.KEYWORD_ONLY
PROGRAM = Path("/opt/n/notify")
WORKING_DIRECTORY = Path("/w")


def _public_classes_defined_in(module: ModuleType) -> set[str]:
    return {
        name
        for name, member in inspect.getmembers(module, inspect.isclass)
        if not name.startswith("_") and member.__module__ == module.__name__
    }


def _delivered() -> Completed:
    return Completed(exit_code=0, stdout="", stderr="")


def _adapter(runner: ProcessRunner, env: Mapping[str, str] | None = None) -> CommandLineNotifier:
    return CommandLineNotifier(
        runner=runner,
        program=PROGRAM,
        cwd=WORKING_DIRECTORY,
        env={"HOME": "/h"} if env is None else env,
    )


def _runner_double() -> typing.Any:
    return create_autospec(ProcessRunner, spec_set=True, instance=True)


def _run_call(argv: list[str], env: dict[str, str] | None = None) -> typing.Any:
    return call.run(
        argv,
        cwd=WORKING_DIRECTORY,
        env={"HOME": "/h"} if env is None else env,
        input="",
    )


def test_notifier_is_a_plain_class() -> None:
    assert type(Notifier) is type
    assert not issubclass(Notifier, typing.Protocol)
    assert not issubclass(Notifier, abc.ABC)


def test_notifier_defines_exactly_one_public_method_send() -> None:
    public_functions = {
        name
        for name, _ in inspect.getmembers(Notifier, inspect.isfunction)
        if not name.startswith("_")
    }

    assert public_functions == {"send"}


def test_notifier_is_the_port_modules_only_public_class() -> None:
    assert _public_classes_defined_in(notifier_port) == {"Notifier"}


def test_the_port_send_raises_not_implemented() -> None:
    with pytest.raises(NotImplementedError):
        Notifier().send("m")


@pytest.mark.parametrize("subject", [Notifier, CommandLineNotifier])
def test_send_has_the_same_parameters_on_the_port_and_the_adapter(subject: type) -> None:
    parameters = [(p.name, p.kind) for p in inspect.signature(subject.send).parameters.values()]

    assert parameters == [("self", POSITIONAL), ("message", POSITIONAL)]
    assert inspect.get_annotations(subject.send, eval_str=True) == {"message": str, "return": bool}


def test_the_adapter_is_the_modules_only_public_class_and_a_notifier() -> None:
    assert _public_classes_defined_in(notifier_adapter) == {"CommandLineNotifier"}
    assert issubclass(CommandLineNotifier, Notifier)


def test_the_adapter_takes_four_keyword_only_arguments_with_no_default() -> None:
    constructor = inspect.signature(CommandLineNotifier.__init__)
    parameters = list(constructor.parameters.values())[1:]

    assert [p.name for p in parameters] == ["runner", "program", "cwd", "env"]
    assert all(p.kind is KEYWORD_ONLY for p in parameters)
    assert all(p.default is inspect.Parameter.empty for p in parameters)
    assert inspect.get_annotations(CommandLineNotifier.__init__, eval_str=True) == {
        "runner": ProcessRunner,
        "program": Path,
        "cwd": Path,
        "env": Mapping[str, str],
        "return": None,
    }


_ALL_FOUR: dict[str, typing.Any] = {
    "runner": _runner_double(),
    "program": PROGRAM,
    "cwd": WORKING_DIRECTORY,
    "env": {},
}


@pytest.mark.parametrize(
    "keyword_arguments",
    [
        pytest.param({}, id="none"),
        pytest.param({k: v for k, v in _ALL_FOUR.items() if k != "runner"}, id="no-runner"),
        pytest.param({k: v for k, v in _ALL_FOUR.items() if k != "program"}, id="no-program"),
        pytest.param({k: v for k, v in _ALL_FOUR.items() if k != "cwd"}, id="no-cwd"),
        pytest.param({k: v for k, v in _ALL_FOUR.items() if k != "env"}, id="no-env"),
    ],
)
def test_building_the_adapter_without_all_four_arguments_raises_type_error(
    keyword_arguments: dict[str, typing.Any],
) -> None:
    with pytest.raises(TypeError):
        CommandLineNotifier(**keyword_arguments)


def test_building_the_adapter_with_the_runner_by_position_raises_type_error() -> None:
    with pytest.raises(TypeError):
        CommandLineNotifier(  # type: ignore[misc]
            _runner_double(), program=PROGRAM, cwd=WORKING_DIRECTORY, env={}
        )


def test_send_makes_one_run_call_with_argv_cwd_env_and_empty_input() -> None:
    runner = _runner_double()
    runner.run.return_value = _delivered()

    _adapter(runner).send("done: a b; $X")

    assert runner.mock_calls == [_run_call(["/opt/n/notify", "done: a b; $X"])]


@pytest.mark.parametrize(
    "message",
    ["", "-x", "line one\nline two", "it's \"quoted\" | cat", "  leading and trailing  "],
)
def test_the_message_is_the_one_last_argv_element_whatever_it_holds(message: str) -> None:
    runner = _runner_double()
    runner.run.return_value = _delivered()

    _adapter(runner).send(message)

    assert runner.mock_calls == [_run_call(["/opt/n/notify", message])]


def test_two_sends_make_two_run_calls_in_order() -> None:
    runner = _runner_double()
    runner.run.return_value = _delivered()
    adapter = _adapter(runner)

    adapter.send("")
    adapter.send("-x")

    assert runner.mock_calls == [
        _run_call(["/opt/n/notify", ""]),
        _run_call(["/opt/n/notify", "-x"]),
    ]


def test_a_changed_mapping_after_the_build_does_not_change_the_env_of_a_later_call() -> None:
    runner = _runner_double()
    runner.run.return_value = _delivered()
    given = {"A": "1"}
    adapter = _adapter(runner, env=given)

    given["A"] = "2"
    given["B"] = "3"
    adapter.send("m")

    assert runner.mock_calls == [_run_call(["/opt/n/notify", "m"], env={"A": "1"})]
    assert given == {"A": "2", "B": "3"}


def test_a_key_removed_from_the_callers_mapping_after_the_build_does_not_change_the_env() -> None:
    runner = _runner_double()
    runner.run.return_value = _delivered()
    given = {"A": "1"}
    adapter = _adapter(runner, env=given)

    del given["A"]
    adapter.send("m")

    assert runner.mock_calls == [_run_call(["/opt/n/notify", "m"], env={"A": "1"})]
    assert given == {}


def test_a_runner_changing_the_env_it_was_given_does_not_change_the_next_call() -> None:
    received: list[dict[str, str]] = []

    def run_and_change_env(
        argv: list[str], *, cwd: Path, env: dict[str, str], input: str
    ) -> Completed:
        received.append(dict(env))
        env["ADDED"] = "by the runner"
        return _delivered()

    runner = _runner_double()
    runner.run.side_effect = run_and_change_env
    adapter = _adapter(runner)

    adapter.send("one")
    adapter.send("two")

    assert received == [{"HOME": "/h"}, {"HOME": "/h"}]


def test_send_answers_true_on_exit_zero() -> None:
    runner = _runner_double()
    runner.run.return_value = Completed(exit_code=0, stdout="", stderr="")

    assert _adapter(runner).send("m") is True


def test_send_answers_true_on_exit_zero_whatever_stderr_holds() -> None:
    runner = _runner_double()
    runner.run.return_value = Completed(exit_code=0, stdout="", stderr="warning")

    assert _adapter(runner).send("m") is True


@pytest.mark.parametrize(
    ("exit_code", "stdout", "stderr"),
    [(1, "ok", ""), (2, "", ""), (127, "", ""), (-9, "", "")],
)
def test_send_answers_false_on_any_non_zero_exit(exit_code: int, stdout: str, stderr: str) -> None:
    runner = _runner_double()
    runner.run.return_value = Completed(exit_code=exit_code, stdout=stdout, stderr=stderr)

    assert _adapter(runner).send("m") is False


@pytest.mark.parametrize("failure", [FileNotFoundError, PermissionError, OSError])
def test_send_answers_false_and_raises_nothing_when_the_command_cannot_start(
    failure: type[OSError],
) -> None:
    runner = _runner_double()
    runner.run.side_effect = failure("cannot start")

    assert _adapter(runner).send("m") is False
    assert runner.mock_calls == [_run_call(["/opt/n/notify", "m"])]


@pytest.mark.parametrize("raised", [ValueError("bad"), RuntimeError("worse")])
def test_any_other_exception_from_the_runner_reaches_the_caller_unchanged(
    raised: Exception,
) -> None:
    runner = _runner_double()
    runner.run.side_effect = raised

    with pytest.raises(type(raised)) as caught:
        _adapter(runner).send("m")

    assert caught.value is raised


FORBIDDEN_TOP_LEVEL_MODULES = {"os", "subprocess", "shutil"}
ADAPTER_MODULE = "kensai.adapters.notifier"


def _forbidden_imports(source: str, module_name: str) -> list[str]:
    """The modules `source` imports that an adapter built over a runner must not reach."""
    package = module_name.rpartition(".")[0]
    found: list[str] = []
    for node in ast.walk(ast.parse(source)):
        if isinstance(node, ast.Import):
            imported = [alias.name for alias in node.names]
        elif isinstance(node, ast.ImportFrom):
            base = node.module or ""
            if node.level:
                anchor = ".".join(package.split(".")[: len(package.split(".")) - node.level + 1])
                base = f"{anchor}.{base}" if base else anchor
            # A name an `ImportFrom` brings in may itself be a module, as `adapters` is in
            # `from kensai import adapters`, so it counts when its module does not.
            imported = (
                [base]
                if _is_forbidden(base)
                else [f"{base}.{alias.name}" for alias in node.names]
            )
        else:
            continue
        found.extend(name for name in imported if _is_forbidden(name))
    return found


def _is_forbidden(name: str) -> bool:
    return (
        name.split(".")[0] in FORBIDDEN_TOP_LEVEL_MODULES
        or name == "kensai.adapters"
        or name.startswith("kensai.adapters.")
    )


def test_the_adapter_module_imports_nothing_that_starts_a_process_or_finds_a_program() -> None:
    assert _forbidden_imports(inspect.getsource(notifier_adapter), ADAPTER_MODULE) == []


@pytest.mark.parametrize(
    ("source", "reported"),
    [
        pytest.param(
            "def send():\n    import subprocess\n", ["subprocess"], id="inside-a-function"
        ),
        pytest.param("from os import environ\n", ["os"], id="from-os-at-module-level"),
        pytest.param("import os.path\n", ["os.path"], id="os-path"),
        pytest.param("if True:\n    import shutil\n", ["shutil"], id="under-an-if"),
        pytest.param(
            "from kensai.adapters.process_runner import SubprocessRunner\n",
            ["kensai.adapters.process_runner"],
            id="the-real-runner",
        ),
        pytest.param(
            "from .process_runner import SubprocessRunner\n",
            ["kensai.adapters.process_runner"],
            id="the-real-runner-relative",
        ),
        pytest.param(
            "from kensai import adapters\n", ["kensai.adapters"], id="the-adapters-package-by-name"
        ),
        pytest.param(
            "from .. import adapters\n", ["kensai.adapters"], id="the-adapters-package-relative"
        ),
    ],
)
def test_the_import_helper_reports_each_forbidden_import(source: str, reported: list[str]) -> None:
    assert _forbidden_imports(source, ADAPTER_MODULE) == reported


def test_the_import_helper_reports_nothing_for_pathlib() -> None:
    assert _forbidden_imports("from pathlib import Path\n", ADAPTER_MODULE) == []


def test_a_checked_mock_of_the_port_records_the_one_send_call() -> None:
    double = create_autospec(Notifier, spec_set=True, instance=True)

    double.send("hi")

    assert double.mock_calls == [call.send("hi")]
