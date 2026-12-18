"""Touched packages retain their public items and import-linter cycle contract.

No NFDR forbidden edges were supplied for these machinery packages. The two remaining required
clauses are checked here; the existing shared checker supplies import-line cycle diagnostics.
"""
from __future__ import annotations

import ast
from pathlib import Path

import pytest

from testing.test_python_import_cycles import (
    _lint_imports_runner, check_python_units, is_test_file,
)


ROOT = Path(__file__).resolve().parents[4]
PACKAGES = ("core/tools/kensai", "core/tools/testing")
PUBLIC_ITEMS = {"kensai": set(), "testing": set()}


def test_touched_packages_have_no_import_cycle(tmp_path):
    modules = sorted(path.relative_to(ROOT).as_posix() for package in PACKAGES
                     for path in (ROOT / package).rglob("*.py")
                     if not is_test_file(path.relative_to(ROOT).as_posix()))
    assert modules
    assert check_python_units(ROOT, modules, tmp_path, _lint_imports_runner) == []


def public_items(source):
    tree = ast.parse(source)
    names = set()
    for node in tree.body:
        if isinstance(node, ast.Assign):
            for target in node.targets:
                if isinstance(target, ast.Name) and target.id == "__all__":
                    return set(ast.literal_eval(node.value))
                names.update(part.id for part in ast.walk(target) if isinstance(part, ast.Name))
        elif isinstance(node, ast.AnnAssign) and isinstance(node.target, ast.Name):
            names.add(node.target.id)
        elif isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            names.add(node.name)
        elif isinstance(node, (ast.Import, ast.ImportFrom)):
            names.update(alias.asname or alias.name.split(".")[0] for alias in node.names)
    return {name for name in names if not name.startswith("_")}


@pytest.mark.parametrize("package", PACKAGES)
def test_touched_packages_keep_their_public_items(package):
    assert public_items((ROOT / package / "__init__.py").read_text()) == PUBLIC_ITEMS[
        Path(package).name]
