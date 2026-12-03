"""Tests of the `Environment` port and of its real adapter, `MappingEnvironment`.

The port is read off its class: its shape is inspected, and its one method is called to show it
raises. The adapter is built over a `dict` each test builds, and once the port's checked mock is
handed in as the double. No test here reads, sets or removes a variable of the process's own
environment.
"""

from __future__ import annotations

import abc
import ast
import inspect
import typing
from collections.abc import Mapping
from types import MappingProxyType, ModuleType
from unittest.mock import call, create_autospec

import pytest

from kensai.adapters import environment as environment_adapter
from kensai.adapters.environment import MappingEnvironment
from kensai.ports import environment as environment_port
from kensai.ports.environment import Environment

POSITIONAL = inspect.Parameter.POSITIONAL_OR_KEYWORD
KEYWORD_ONLY = inspect.Parameter.KEYWORD_ONLY


def _public_classes_defined_in(module: ModuleType) -> set[str]:
    return {
        name
        for name, member in inspect.getmembers(module, inspect.isclass)
        if not name.startswith("_") and member.__module__ == module.__name__
    }


def _parameters(function: object) -> list[tuple[str, object]]:
    return [(p.name, p.kind) for p in inspect.signature(function).parameters.values()]


def test_environment_is_a_plain_class() -> None:
    assert type(Environment) is type
    assert typing.Protocol not in Environment.__mro__
    assert abc.ABC not in Environment.__mro__


def test_environment_defines_only_get() -> None:
    # A classmethod and a property are not callable in a class body, yet each is a way to set,
    # delete or clear a variable, so both are counted beside the plain callables.
    defined_methods = {
        name
        for name, value in vars(Environment).items()
        if callable(value) or isinstance(value, (classmethod, property))
    }

    assert defined_methods == {"get"}


def test_environment_public_methods_are_exactly_get() -> None:
    public_methods = {
        name
        for name, _ in inspect.getmembers(Environment, inspect.isroutine)
        if not name.startswith("_")
    }

    assert public_methods == {"get"}


@pytest.mark.parametrize("name", ["__setitem__", "__delitem__", "clear"])
def test_environment_has_no_setter_deleter_or_clear(name: str) -> None:
    assert not hasattr(Environment, name)


def test_environment_is_the_port_modules_only_public_class() -> None:
    assert _public_classes_defined_in(environment_port) == {"Environment"}


def test_environment_get_raises_not_implemented() -> None:
    with pytest.raises(NotImplementedError):
        Environment().get("X")


def test_environment_get_takes_one_name_argument() -> None:
    assert _parameters(Environment.get) == [("self", POSITIONAL), ("name", POSITIONAL)]


def test_mapping_environment_is_the_adapter_modules_only_public_class() -> None:
    assert _public_classes_defined_in(environment_adapter) == {"MappingEnvironment"}
    assert issubclass(MappingEnvironment, Environment)


def test_mapping_environment_get_takes_one_name_argument() -> None:
    assert _parameters(MappingEnvironment.get) == [("self", POSITIONAL), ("name", POSITIONAL)]


@pytest.mark.parametrize("implementer", [Environment, MappingEnvironment])
def test_get_takes_a_str_and_returns_a_str_or_none(implementer: type[Environment]) -> None:
    annotations = inspect.get_annotations(implementer.get, eval_str=True)

    assert annotations == {"name": str, "return": str | None}


def test_mapping_environment_is_built_over_a_mapping_of_str_to_str() -> None:
    annotations = inspect.get_annotations(MappingEnvironment.__init__, eval_str=True)

    assert annotations == {"variables": Mapping[str, str], "return": None}


def test_mapping_environment_is_built_with_one_keyword_only_argument() -> None:
    constructor_parameters = list(inspect.signature(MappingEnvironment).parameters.values())

    assert [(p.name, p.kind) for p in constructor_parameters] == [("variables", KEYWORD_ONLY)]
    assert constructor_parameters[0].default is inspect.Parameter.empty


@pytest.mark.parametrize(
    "arguments, keyword_arguments",
    [
        pytest.param((), {}, id="no-mapping"),
        pytest.param(({"HOME": "/h"},), {}, id="mapping-by-position"),
    ],
)
def test_mapping_environment_refuses_a_missing_or_positional_mapping(
    arguments: tuple[dict[str, str], ...], keyword_arguments: dict[str, dict[str, str]]
) -> None:
    with pytest.raises(TypeError):
        MappingEnvironment(*arguments, **keyword_arguments)


def test_adapter_module_imports_nothing_from_os() -> None:
    tree = ast.parse(inspect.getsource(environment_adapter))
    imported_modules: list[str] = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            imported_modules.extend(alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom) and node.module is not None:
            imported_modules.append(node.module)

    assert [m for m in imported_modules if m.split(".")[0] == "os"] == []


def test_get_returns_a_held_value() -> None:
    environment = MappingEnvironment(variables={"HOME": "/h"})

    assert environment.get("HOME") == "/h"


def test_get_returns_none_for_a_name_the_mapping_lacks() -> None:
    environment = MappingEnvironment(variables={"HOME": "/h"})

    assert environment.get("PATH") is None


def test_get_returns_the_empty_string_as_held() -> None:
    environment = MappingEnvironment(variables={"EMPTY": ""})

    assert environment.get("EMPTY") == ""
    assert environment.get("EMPTY") is not None


def test_get_matches_names_exactly() -> None:
    environment = MappingEnvironment(variables={"HOME": "/h"})

    assert environment.get("home") is None


def test_later_changes_to_the_given_mapping_change_no_answer() -> None:
    given = {"A": "1"}
    environment = MappingEnvironment(variables=given)

    given["A"] = "2"
    given["B"] = "3"

    assert environment.get("A") == "1"
    assert environment.get("B") is None


def test_a_name_removed_from_the_given_mapping_is_still_answered() -> None:
    given = {"A": "1"}
    environment = MappingEnvironment(variables=given)

    del given["A"]

    assert environment.get("A") == "1"


def test_the_adapter_never_changes_the_given_mapping() -> None:
    given = {"A": "1"}
    environment = MappingEnvironment(variables=given)

    environment.get("A")
    environment.get("Z")

    assert given == {"A": "1"}


def test_a_read_only_mapping_is_accepted_and_read() -> None:
    environment = MappingEnvironment(variables=MappingProxyType({"A": "1"}))

    assert environment.get("A") == "1"


def test_checked_mock_of_environment_records_the_call_it_received() -> None:
    double = create_autospec(Environment, spec_set=True, instance=True)

    double.get("HOME")

    assert double.mock_calls == [call.get("HOME")]
