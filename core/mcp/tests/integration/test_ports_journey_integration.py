"""Tests for ports, read from source: each port is a plain class that names its methods and holds no
logic.

Read from the source of `kensai_mcp/ports/journey.py` and of the journey server's other modules, so
a new port, or a port defined again outside that file, is held to the rule the day it lands.
"""

from __future__ import annotations

import ast
from pathlib import Path

from kensai_mcp.ports import journey as ports
from server_test_support import PORT_METHODS

PORTS_FILE = Path(ports.__file__)
PACKAGE_ROOT = PORTS_FILE.parents[1]
DOMAIN_DIR = PACKAGE_ROOT / "domain" / "journey"
# The journey server's modules other than its ports, in the layers they sit in.
SERVER_MODULES = sorted(
    [
        *DOMAIN_DIR.glob("*.py"),
        *(PACKAGE_ROOT / "entrypoints" / "kensaiapp").glob("*.py"),
        PACKAGE_ROOT / "adapters" / "journey.py",
    ]
)
# The modules `kensai_mcp/ports/journey.py` may import when it runs: none of them reaches the
# machine.
RUNTIME_IMPORTS = {"__future__", "pathlib", "typing"}
# What `kensai_mcp/ports/journey.py` may import for its annotations alone, under
# `if TYPE_CHECKING:`.
TYPE_CHECKING_IMPORTS = {"kensai_mcp.domain.journey.launcher_call"}
# Each module handed a port, and the ports it takes from `kensai_mcp/ports/journey.py`.
MODULE_PORTS = {
    "instance_root.py": {"InstanceRootMarks"},
    "journey_reading.py": {"JourneyFiles"},
    "change_step_reading.py": {"ChangeStateFiles"},
    "journey_moves.py": {"LauncherDeclarations", "LauncherProcess"},
    "owner_launchers.py": {"LauncherProcess"},
    "skill_serving.py": {"SkillFiles"},
}


def _tree(path: Path) -> ast.Module:
    return ast.parse(path.read_text(encoding="utf-8"))


def _classes(tree: ast.Module) -> list[ast.ClassDef]:
    return [node for node in tree.body if isinstance(node, ast.ClassDef)]


def _is_docstring(node: ast.stmt) -> bool:
    return (
        isinstance(node, ast.Expr)
        and isinstance(node.value, ast.Constant)
        and isinstance(node.value.value, str)
    )


def _raises_not_implemented(node: ast.stmt) -> bool:
    return (
        isinstance(node, ast.Raise)
        and isinstance(node.exc, ast.Name)
        and node.exc.id == "NotImplementedError"
    )


def _is_type_checking_block(node: ast.stmt) -> bool:
    return isinstance(node, ast.If) and isinstance(node.test, ast.Name) and (
        node.test.id == "TYPE_CHECKING"
    )


def _imported_modules(nodes: list[ast.stmt]) -> set[str]:
    found: set[str] = set()
    for node in nodes:
        if isinstance(node, ast.Import):
            found.update(alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom) and node.module:
            found.add(node.module)
    return found


def test_the_ports_are_the_six_the_server_hands_its_modules_each_with_its_methods():
    found = {
        port.name: {node.name for node in port.body if isinstance(node, ast.FunctionDef)}
        for port in _classes(_tree(PORTS_FILE))
    }

    assert found == PORT_METHODS


def test_each_port_is_a_plain_class_whose_every_method_only_raises_not_implemented():
    for port in _classes(_tree(PORTS_FILE)):
        assert port.bases == [] and port.keywords == [], port.name
        body = port.body[1:] if _is_docstring(port.body[0]) else port.body
        assert body and all(isinstance(node, ast.FunctionDef) for node in body), port.name
        for method in body:
            statements = method.body[1:] if _is_docstring(method.body[0]) else method.body
            assert len(statements) == 1, f"{port.name}.{method.name}"
            assert _raises_not_implemented(statements[0]), f"{port.name}.{method.name}"
            assert method.decorator_list == [], f"{port.name}.{method.name}"


def test_the_ports_module_imports_nothing_that_reaches_the_machine():
    tree = _tree(PORTS_FILE)
    guarded = [node for node in tree.body if _is_type_checking_block(node)]
    unguarded = [node for node in tree.body if not _is_type_checking_block(node)]

    assert _imported_modules(unguarded) == RUNTIME_IMPORTS
    assert _imported_modules([child for block in guarded for child in block.body]) == (
        TYPE_CHECKING_IMPORTS
    )
    assert "Protocol" not in PORTS_FILE.read_text(encoding="utf-8")


def test_no_module_of_the_package_but_ports_defines_a_port():
    defining = {
        (path.name, port.name)
        for path in SERVER_MODULES
        for port in _classes(_tree(path))
        if port.name in PORT_METHODS
    }

    assert defining == set()


def test_each_module_handed_a_port_takes_it_from_the_ports_module():
    for module, expected in MODULE_PORTS.items():
        taken = {
            alias.name
            for node in ast.walk(_tree(DOMAIN_DIR / module))
            if isinstance(node, ast.ImportFrom) and node.module == "kensai_mcp.ports.journey"
            for alias in node.names
        }

        assert taken == expected, module
