"""Layer 6 — the Python packages of KensaiApp's own code hold no import cycle.

WHY THIS EXISTS: `arch_defaults.md` § *The modules inside one unit form no import cycle* binds
KensaiApp's own code, and a rule a reviewer remembers is not a build. `check_python_units` is that
rule written down as a function. It reads every top-level Python package of the tracked files under
`core/`, `.claude/` and `skills/` from `git ls-files`, builds one import-linter `acyclic_siblings`
contract for each package that holds two or more modules, and runs `lint-imports` on it. The tests
below run it on the real tree and on copies with one defect planted each.

A unit is a top-level package: a folder holding `__init__.py` whose parent holds none. A module is a
`.py` file of the package that is not a test file, with an `__init__.py` in every folder between it
and the package root. A test file is a file `python/conventions.md` § *File and function budget*
calls one, and its imports are no edges. Starter trees (`core/templates/`) and the eval inputs
under `skills/**/evals/` are not KensaiApp's own running code and are not read.

The contract decides whether a cycle exists. grimp, the graph library import-linter is built on,
names each import that closes it, because import-linter's own report names sibling dependencies
and counts, not import lines. The check lives in this test file because it is a test's helper and
no other unit imports it.
"""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
from collections.abc import Callable, Mapping, Sequence
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path

import grimp
import pytest

REPO_ROOT = Path(__file__).resolve().parents[3]
ROOTS = ("core", ".claude", "skills")
SET_ASIDE_PREFIX = "core/templates/"
SET_ASIDE_FOLDER = "evals"
RULE_LINE = ("The modules inside one unit form no import cycle: "
             "core/doctrine/engineering/arch_defaults.md § "
             "The modules inside one unit form no import cycle")


@dataclass(frozen=True)
class Unit:
    """One top-level Python package: its folder, its modules and its test files, all as
    repository-relative paths."""

    root: str
    modules: tuple[str, ...]
    tests: tuple[str, ...]

    @property
    def name(self) -> str:
        return os.path.basename(self.root)

    @property
    def parent(self) -> str:
        return os.path.dirname(self.root)

    def dotted(self, path: str) -> str:
        name = path[len(self.parent) + 1:-len(".py")].replace("/", ".") if self.parent else (
            path[:-len(".py")].replace("/", "."))
        return name[:-len(".__init__")] if name.endswith(".__init__") else name


@dataclass(frozen=True)
class Completed:
    status: int
    stdout: str
    stderr: str


Runner = Callable[[Sequence[str], Path, Mapping[str, str]], Completed]


def run_lint_imports(argv: Sequence[str], cwd: Path, env: Mapping[str, str]) -> Completed:
    done = subprocess.run(argv, cwd=cwd, env={**os.environ, **env}, capture_output=True,
                          text=True, check=False)
    return Completed(done.returncode, done.stdout, done.stderr)


def tracked_own_code(root: Path) -> list[str]:
    """Every tracked file under the three roots, less the starter trees and the eval inputs."""
    out = subprocess.run(["git", "-C", str(root), "ls-files", "-z", "--", *ROOTS],
                         capture_output=True, text=True, check=True).stdout
    return [path for path in out.split("\0") if path and not is_set_aside(path)]


def is_set_aside(path: str) -> bool:
    return path.startswith(SET_ASIDE_PREFIX) or (
        path.startswith("skills/") and SET_ASIDE_FOLDER in path.split("/")[:-1])


def is_test_file(path: str) -> bool:
    parts = path.split("/")
    name = parts[-1]
    return "tests" in parts[:-1] or name.startswith("test_") or name == "conftest.py"


def python_units(files: Sequence[str]) -> list[Unit]:
    """The top-level packages the file list holds, each with the files that belong to it."""
    python = [path for path in files if path.endswith(".py")]
    init_folders = {os.path.dirname(path) for path in python if path.endswith("/__init__.py")}
    tops = sorted(folder for folder in init_folders if os.path.dirname(folder) not in init_folders)
    units = []
    for top in tops:
        members = [path for path in python if path.startswith(top + "/")
                   and _inside_package(os.path.dirname(path), top, init_folders)]
        units.append(Unit(top, tuple(sorted(p for p in members if not is_test_file(p))),
                          tuple(sorted(p for p in members if is_test_file(p)))))
    return units


def _inside_package(folder: str, top: str, init_folders: set[str]) -> bool:
    while folder != top:
        if folder not in init_folders:
            return False
        folder = os.path.dirname(folder)
    return True


def units_to_check(files: Sequence[str]) -> list[Unit]:
    """A package of one module has no cycle to find and gets no contract."""
    return [unit for unit in python_units(files) if len(unit.modules) >= 2]


def contract_config(unit: Unit) -> str:
    """The import-linter configuration for one unit: an `acyclic_siblings` contract with
    `ancestors` the package, `exclude_type_checking_imports` left false, and the unit's own test
    files ignored as importers."""
    ignored = "".join(f"    {unit.dotted(path)} -> {unit.name}.**\n" for path in unit.tests)
    return (f"[importlinter]\nroot_package = {unit.name}\ninclude_external_packages = False\n"
            f"exclude_type_checking_imports = False\n\n"
            f"[importlinter:contract:acyclic]\nname = {unit.name} has no import cycle\n"
            f"type = acyclic_siblings\nancestors = {unit.name}\n"
            f"unmatched_ignore_imports_alerting = none\nignore_imports =\n{ignored}")


@contextmanager
def _importable(unit: Unit, root: Path):
    """The package's parent folder first on the path, and no earlier package of the same name
    cached, because three packages of KensaiApp's code are named `scripts`. The modules the
    process held under that name are put back after the block, so a later test's module and the
    classes its own imports reach stay the same objects."""
    parent = str(root / unit.parent)
    sys.path.insert(0, parent)
    saved = {n: m for n, m in sys.modules.items()
             if n == unit.name or n.startswith(unit.name + ".")}
    for name in saved:
        del sys.modules[name]
    try:
        yield
    finally:
        sys.path.remove(parent)
        for name in [n for n in sys.modules if n == unit.name or n.startswith(unit.name + ".")]:
            del sys.modules[name]
        sys.modules.update(saved)


def _sibling_cycle(graph: grimp.ImportGraph, ancestor: str) -> list[str] | None:
    """One cycle among the children of `ancestor`, as its children in order, or `None`."""
    children = sorted(graph.find_children(ancestor))
    edges = {a: [b for b in children if b != a
                 and graph.direct_import_exists(importer=a, imported=b, as_packages=True)]
             for a in children}
    visiting: list[str] = []
    done: set[str] = set()

    def walk(node: str) -> list[str] | None:
        if node in visiting:
            return visiting[visiting.index(node):]
        if node in done:
            return None
        visiting.append(node)
        for nxt in edges[node]:
            found = walk(nxt)
            if found:
                return found
        visiting.pop()
        done.add(node)
        return None

    for child in children:
        found = walk(child)
        if found:
            return found
    return None


def cycle_report(unit: Unit, root: Path) -> list[str]:
    """The lines that name a unit's import cycle: the cycle, then each import that closes it,
    then the rule."""
    with _importable(unit, root):
        graph = grimp.build_graph(unit.name, include_external_packages=False, cache_dir=None)
        # A test file is not a module and its imports are no edges, as the contract ignores them.
        for path in unit.tests:
            if unit.dotted(path) in graph.modules:
                graph.remove_module(unit.dotted(path))
        by_module = {unit.dotted(path): path for path in unit.modules}
        for ancestor in sorted(m for m in graph.modules if graph.find_children(m)):
            cycle = _sibling_cycle(graph, ancestor)
            if cycle is None:
                continue
            lines = [f"The Python package {unit.name} has an import cycle: "
                     + " → ".join([*cycle, cycle[0]])]
            for a, b in zip(cycle, [*cycle[1:], cycle[0]]):
                chain = graph.find_shortest_chain(importer=a, imported=b, as_packages=True)
                for importer, imported in zip(chain, chain[1:]):
                    for detail in graph.get_import_details(importer=importer, imported=imported):
                        lines.append(f"{by_module.get(importer, importer)}, "
                                     f"line {detail['line_number']}: imports {imported}")
            return [*lines, RULE_LINE]
    return [f"The Python package {unit.name} has an import cycle: {RULE_LINE}"]


def check_unit(unit: Unit, root: Path, work: Path, runner: Runner) -> list[str]:
    """No line when the unit's contract is kept; otherwise the lines that name what is wrong."""
    config = work / f"{unit.name}-{abs(hash(unit.root))}.ini"
    config.write_text(contract_config(unit), encoding="utf-8")
    done = runner(["lint-imports", "--no-cache", str(config)], work,
                  {"PYTHONPATH": str(root / unit.parent)})
    if done.status == 0:
        return []
    if "BROKEN" in done.stdout:
        return cycle_report(unit, root)
    first = next((line for line in done.stderr.splitlines() if line.strip()), None)
    output = first or f"it exited {done.status} and wrote nothing"
    return [f"lint-imports could not check the package {unit.name}: {output}"]


def check_python_units(root: Path, files: Sequence[str], work: Path, runner: Runner) -> list[str]:
    problems: list[str] = []
    for unit in units_to_check(files):
        problems.extend(check_unit(unit, root, work, runner))
    return problems


def _lint_imports_runner(argv: Sequence[str], cwd: Path, env: Mapping[str, str]) -> Completed:
    """Run the `lint-imports` that sits beside the interpreter running the suite."""
    program = Path(sys.executable).with_name("lint-imports")
    return run_lint_imports([str(program), *argv[1:]], cwd, env)


def _copy_of(files: Sequence[str], destination: Path) -> None:
    for path in files:
        target = destination / path
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(REPO_ROOT / path, target)


@pytest.fixture(scope="module")
def own_files() -> list[str]:
    return tracked_own_code(REPO_ROOT)


def test_every_multi_module_package_keeps_its_contract(own_files, tmp_path):
    problems = check_python_units(REPO_ROOT, own_files, tmp_path, _lint_imports_runner)
    names = {unit.name for unit in units_to_check(own_files)}

    assert problems == []
    assert {"kensai", "kensai_mcp", "scripts"} <= names
    assert {unit.root for unit in units_to_check(own_files)} >= {
        ".claude/scripts", "core/tools/kensai", "core/mcp/kensai_mcp"}


def test_a_cycle_through_ports_and_domain_is_named(own_files, tmp_path):
    copy = tmp_path / "copy"
    kensai = [p for p in own_files if p.startswith("core/tools/kensai/")]
    _copy_of(kensai, copy)
    git_port = copy / "core/tools/kensai/ports/git.py"
    original = git_port.read_text(encoding="utf-8")
    git_port.write_text(original + "\nfrom kensai.domain import queue_check\n", encoding="utf-8")
    line = len(original.splitlines()) + 2

    problems = check_python_units(copy, kensai, tmp_path, _lint_imports_runner)

    text = "\n".join(problems)
    assert problems[0].startswith("The Python package kensai has an import cycle: ")
    assert "kensai.domain" in problems[0] and "kensai.ports" in problems[0]
    assert problems[0].split(": ", 1)[1].split(" → ")[0] == problems[0].rsplit(" → ", 1)[1]
    assert f"core/tools/kensai/ports/git.py, line {line}: imports kensai.domain" in text
    # CP-2470: each import that closes the cycle is named, the way back from domain to ports too.
    assert any(problem.startswith("core/tools/kensai/domain/")
               and ": imports kensai.ports" in problem for problem in problems), text
    assert problems[-1] == RULE_LINE


def test_a_new_two_module_package_is_covered(own_files, tmp_path):
    files = [*own_files, "core/tools/foo/__init__.py", "core/tools/foo/a.py"]

    contracts = {unit.name: contract_config(unit) for unit in units_to_check(files)}

    assert "root_package = foo" in contracts["foo"]
    assert "ancestors = foo" in contracts["foo"]


def test_packages_are_read_from_git_ls_files_never_listed(own_files):
    initial = {os.path.dirname(p) for p in own_files if p.endswith("/__init__.py")}
    expected_roots = {folder for folder in initial if os.path.dirname(folder) not in initial}

    assert {unit.root for unit in python_units(own_files)} == expected_roots


def test_a_package_of_one_module_is_not_covered():
    files = ["core/tools/solo/__init__.py", "core/tools/pair/__init__.py", "core/tools/pair/a.py"]

    assert [unit.root for unit in units_to_check(files)] == ["core/tools/pair"]


def test_starter_trees_and_eval_inputs_are_not_read(own_files):
    read = [unit.root for unit in python_units(own_files)]

    assert own_files
    assert not [p for p in own_files if p.startswith("core/templates/")]
    assert not [p for p in own_files if p.startswith("skills/") and "evals" in p.split("/")]
    assert not [root for root in read if root.startswith("core/templates/") or "/evals/" in root]


def test_a_contract_that_cannot_run_is_named_with_its_output(tmp_path):
    files = ["core/tools/pair/__init__.py", "core/tools/pair/a.py"]

    def failing(argv, cwd, env):
        return Completed(2, "", "no such option\nmore")

    def silent(argv, cwd, env):
        return Completed(3, "", "")

    unit = units_to_check(files)[0]
    assert check_unit(unit, tmp_path, tmp_path, failing) == [
        "lint-imports could not check the package pair: no such option"]
    assert check_unit(unit, tmp_path, tmp_path, silent) == [
        "lint-imports could not check the package pair: it exited 3 and wrote nothing"]
