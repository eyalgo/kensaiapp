"""Layer 6 — KensaiApp's own code in every language but Python holds no import cycle.

WHY THIS EXISTS: `arch_defaults.md` § *The modules inside one unit form no import cycle* binds
KensaiApp's own code in every registered language, and `test_python_import_cycles.py` holds only
Python to it. `check_other_units` is the same rule for the rest. It reads the tracked files under
`core/`, `.claude/` and `skills/` from `git ls-files`, groups them into the units each language
guide's `## The cycle rule (layer 6)` defines, and checks every unit of two or more modules: JavaScript
and TypeScript with madge, Rust with cargo-modules, Shell with the check written below, because no
shell tool reads a `source` cycle. Swift needs none, since a Swift unit is one module. The tests run it
on the real tree and on copies of its files with one defect planted each.

A test file, a Workflow script and a declaration file are not modules, and `core/templates/` and the
eval inputs under `skills/**/evals/` are not read. The helpers for reading the tree are
`test_python_import_cycles.py`'s, because both checks read the same tree.
"""

from __future__ import annotations

import posixpath
import re
import shutil
import subprocess
import tomllib
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from graphlib import CycleError, TopologicalSorter
from pathlib import Path

import pytest
from testing.test_python_import_cycles import REPO_ROOT, RULE_LINE, Completed, tracked_own_code

Runner = Callable[[Sequence[str], Path], Completed]

SOURCE_LINE = re.compile(r"^\s*(?:source|\.)\s+(?P<rest>[^;&|#]*)")
DIRNAME_FORMS = ("$(dirname $0)", "$(dirname ${BASH_SOURCE[0]})", "${BASH_SOURCE[0]%/*}")
ASSIGNMENT = re.compile(
    r"^\s*(?:(?:local|readonly|export)\s+)?(?P<name>[A-Za-z_]\w*)=(?P<value>\S.*?)(?:\s+#.*)?$")
CD_PWD = re.compile(r"^\$\(cd (?P<inner>.+) && pwd\)(?P<tail>.*)$")
DEFAULTED = re.compile(r"^\$\{\w+:-(?P<inner>.*)\}(?P<tail>.*)$")
SUFFIX_CUT = re.compile(r"^\$\{(?P<name>\w+)%(?P<cut>/[^}*$]+/)\*\}(?P<tail>.*)$")
VARIABLE = re.compile(r"^\$(?:\{(?P<braced>\w+)\}|(?P<bare>\w+))(?P<tail>.*)$")
WORKFLOW_FOLDER = ".claude/workflows/"
MADGE = ("madge", "--circular", "--extensions")


@dataclass(frozen=True)
class Language:
    """One registered language whose units are checked by a command, or by the shell check."""

    name: str
    extensions: tuple[str, ...]
    madge_extensions: str = ""


JAVASCRIPT = Language("JavaScript", (".js", ".mjs", ".cjs"), "js,mjs,cjs")
TYPESCRIPT = Language("TypeScript", (".ts", ".tsx", ".mts", ".cts"), "ts,tsx,mts,cts")
RUST = Language("Rust", (".rs",))
SHELL = Language("Shell", (".sh",))


@dataclass(frozen=True)
class Unit:
    """The modules one unit holds, as repository-relative paths."""

    language: Language
    root: str
    modules: tuple[str, ...]


def _in_tests_folder(path: str, folder: str = "tests") -> bool:
    return folder in path.split("/")[:-1]


def _is_module(language: Language, path: str) -> bool:
    """A module of the language by its guide: a registry extension, and not a test file, a Workflow
    script or a declaration file."""
    name = path.rsplit("/", 1)[-1]
    if not path.endswith(language.extensions) or _in_tests_folder(path):
        return False
    if language is JAVASCRIPT:
        return not path.startswith(WORKFLOW_FOLDER) and not re.search(r"\.test\.[mc]?js$", name)
    if language is TYPESCRIPT:
        return not re.search(r"\.d\.[mc]?ts$|\.(test|spec)\.tsx?$", name)
    return not (language is RUST and name == "tests.rs")


def _deepest_folder(path: str, anchors: set[str]) -> str | None:
    folder = posixpath.dirname(path)
    while True:
        if folder in anchors:
            return folder
        if not folder:
            return None
        folder = posixpath.dirname(folder)


def units_of(files: Sequence[str]) -> list[Unit]:
    """Every unit of every language checked here that the file list holds."""
    names = lambda leaf: {posixpath.dirname(p) for p in files if p.rsplit("/", 1)[-1] == leaf}  # noqa: E731
    packages, crates = names("package.json"), names("Cargo.toml")
    shell = tuple(sorted(p for p in files if _is_module(SHELL, p)))
    units = [Unit(SHELL, ".", shell)] if shell else []
    grouped: dict[tuple[str, str], list[str]] = {}
    for language in (JAVASCRIPT, TYPESCRIPT, RUST):
        for path in files:
            if not _is_module(language, path):
                continue
            if language is RUST:
                root = _deepest_folder(path, crates)
                if root is None or not path.startswith(f"{root}/src/".lstrip("/")):
                    continue
            else:
                root = _deepest_folder(path, packages)
                root = posixpath.dirname(path) if root is None else root
            grouped.setdefault((language.name, root), []).append(path)
    by_name = {language.name: language for language in (JAVASCRIPT, TYPESCRIPT, RUST)}
    units += [Unit(by_name[name], root, tuple(sorted(paths)))
              for (name, root), paths in sorted(grouped.items())]
    return units


def run_command(argv: Sequence[str], cwd: Path) -> Completed:
    done = subprocess.run(argv, cwd=cwd, capture_output=True, text=True, check=False)
    return Completed(done.returncode, done.stdout, done.stderr)


def _rust_argv(root: Path, unit: Unit) -> list[str]:
    name = tomllib.loads((root / unit.root / "Cargo.toml").read_text(encoding="utf-8"))[
        "package"]["name"]
    target = ["--lib"] if f"{unit.root}/src/lib.rs" in unit.modules else ["--bin", name]
    return ["cargo", "modules", "dependencies", *target, "--acyclic", "-p", name]


def command_for(root: Path, unit: Unit) -> list[str]:
    """The cycle command the unit's language guide names, run from the unit's own folder."""
    if unit.language is RUST:
        return _rust_argv(root, unit)
    argv = [*MADGE, unit.language.madge_extensions]
    if unit.language is TYPESCRIPT:
        argv += ["--ts-config", "tsconfig.json"]
    return [*argv, "."]


def check_command_unit(root: Path, unit: Unit, runner: Runner) -> list[str]:
    argv = command_for(root, unit)
    try:
        done = runner(argv, root / unit.root)
    except FileNotFoundError:
        return [f"The {unit.language.name} unit {unit.root} holds {len(unit.modules)} modules, and "
                f"its cycle check needs {argv[0]}, which was not found. Install {argv[0]} and run "
                f"the suite again."]
    if done.status == 0:
        return []
    output = (done.stdout + done.stderr).strip()
    return [f"The {unit.language.name} unit {unit.root} has an import cycle. {argv[0]} reported: "
            f"{output}"]


def _joined(folder: str | None, tail: str) -> str | None:
    """`folder` with a literal `tail` after it, or `None` when either cannot be resolved."""
    if folder is None or (tail and not tail.startswith("/")) or "$" in tail or "`" in tail:
        return None
    return posixpath.normpath(posixpath.join(folder, tail.lstrip("/")))


def _resolved(text: str, script: str, names: dict[str, str | None]) -> str | None:
    """The repository-relative path an operand names without running the script, or `None`. A
    variable resolves through `names`, the script's own assignments, so `<CORE>` is read from the
    line that sets it: `${SCRIPT_DIR%/launchers/*}` or `$(cd "$SCRIPT_DIR/.." && pwd)`."""
    for form in DIRNAME_FORMS:
        if text == form or text.startswith(form + "/"):
            return _joined(posixpath.dirname(script), text[len(form):])
    if found := CD_PWD.match(text):
        return _joined(_resolved(found["inner"], script, names), found["tail"])
    if found := DEFAULTED.match(text):
        return _joined(_resolved(found["inner"], script, names), found["tail"])
    if found := SUFFIX_CUT.match(text):
        value = names.get(found["name"])
        if value is None:
            return None
        cut = ("/" + value).rfind(found["cut"])
        folder = value if cut < 0 else ("/" + value)[:cut].lstrip("/") or "."
        return _joined(folder, found["tail"])
    if found := VARIABLE.match(text):
        return _joined(names.get(found["braced"] or found["bare"]), found["tail"])
    if "$" in text or "`" in text or not text:
        return None
    return posixpath.normpath(posixpath.join(posixpath.dirname(script), text))


def _unquoted(text: str) -> str:
    return text.strip().replace('"', "").replace("'", "")


def script_names(lines: Sequence[str], script: str) -> dict[str, str | None]:
    """Each variable the script assigns, with the path it holds, or `None` where an assignment
    cannot be resolved or two assignments disagree."""
    names: dict[str, str | None] = {}
    for line in lines:
        found = ASSIGNMENT.match(line)
        if not found:
            continue
        value = _resolved(_unquoted(found["value"]), script, names)
        name = found["name"]
        names[name] = value if name not in names or names[name] == value else None
    return names


def sourced_path(rest: str, script: str, names: dict[str, str | None] | None = None) -> str | None:
    """The file a `source` line names, repository-relative, or `None` where the operand cannot be
    resolved without running the script."""
    return _resolved(_unquoted(rest), script, names or {})


def shell_edges(root: Path, unit: Unit) -> tuple[list[tuple[str, int, str]], list[str]]:
    """The `source` edges between the unit's modules as (file, line, sourced), and a problem line
    for each `source` the check cannot resolve."""
    edges: list[tuple[str, int, str]] = []
    problems: list[str] = []
    for script in unit.modules:
        lines = (root / script).read_text(encoding="utf-8", errors="replace").splitlines()
        names = script_names(lines, script)
        for number, line in enumerate(lines, 1):
            found = SOURCE_LINE.match(line)
            if not found or line.lstrip().startswith("#"):
                continue
            sourced = sourced_path(found["rest"], script, names)
            if sourced is None:
                problems.append(
                    f"{script}, line {number}: the cycle check cannot resolve the file this line "
                    f"sources, {line.strip()}, so it cannot rule out a cycle through it. Write the "
                    f'path as a literal, read against the script\'s own folder, or as a literal '
                    f'after $(dirname "$0"), $(dirname "${{BASH_SOURCE[0]}}"), '
                    f"${{BASH_SOURCE[0]%/*}} or a variable the script sets once to such a path.")
            elif sourced in unit.modules:
                edges.append((script, number, sourced))
    return edges, problems


def _source_cycle(edges: Sequence[tuple[str, int, str]]) -> list[str] | None:
    """The files of one cycle in order, a file that sources itself being a cycle of one."""
    for script, _, sourced in edges:
        if script == sourced:
            return [script]
    graph: dict[str, set[str]] = {}
    for script, _, sourced in edges:
        graph.setdefault(sourced, set()).add(script)
    try:
        TopologicalSorter(graph).prepare()
    except CycleError as error:
        return list(error.args[1][:-1])
    return None


def check_shell_unit(root: Path, unit: Unit) -> list[str]:
    edges, problems = shell_edges(root, unit)
    cycle = _source_cycle(edges)
    if cycle is None:
        return problems
    ring = [*cycle, cycle[0]]
    lines = [f"The shell unit {unit.root} has a source cycle: {' → '.join(ring)}"]
    for script, sourced in zip(ring, ring[1:]):
        lines += [f"{file}, line {number}: sources {target}" for file, number, target in edges
                  if (file, target) == (script, sourced)]
    return [*lines, RULE_LINE, *problems]


def check_other_units(root: Path, files: Sequence[str], runner: Runner) -> list[str]:
    """No line when every unit of two or more modules keeps the rule; otherwise what is wrong."""
    problems: list[str] = []
    for unit in units_of(files):
        if len(unit.modules) < 2:
            continue
        problems += (check_shell_unit(root, unit) if unit.language is SHELL
                     else check_command_unit(root, unit, runner))
    return problems


def _copy_of(files: Sequence[str], destination: Path) -> None:
    for path in files:
        target = destination / path
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(REPO_ROOT / path, target)


def _two_scripts(destination: Path) -> list[str]:
    scripts = ["core/tools/locked_python.sh", "core/tools/pin_run.sh"]
    _copy_of(scripts, destination)
    return scripts


def _append(path: Path, text: str) -> int:
    original = path.read_text(encoding="utf-8")
    path.write_text(original + text, encoding="utf-8")
    return len(original.splitlines()) + 1


@pytest.fixture(scope="module")
def own_files() -> list[str]:
    return tracked_own_code(REPO_ROOT)


def test_every_other_language_unit_passes_its_check(own_files):
    units = [unit for unit in units_of(own_files) if len(unit.modules) >= 2]

    assert [unit.language.name for unit in units] == ["Shell"]
    assert check_other_units(REPO_ROOT, own_files, run_command) == []


def test_a_source_cycle_between_two_scripts_is_named(tmp_path):
    scripts = _two_scripts(tmp_path)
    first = _append(tmp_path / scripts[0], "\nsource ./pin_run.sh\n") + 1
    second = _append(tmp_path / scripts[1], "\n. ./locked_python.sh\n") + 1

    problems = check_other_units(tmp_path, scripts, run_command)

    assert problems[0].startswith("The shell unit . has a source cycle: ")
    assert {"core/tools/locked_python.sh", "core/tools/pin_run.sh"} <= set(problems[0].split(" "))
    assert f"core/tools/locked_python.sh, line {first}: sources core/tools/pin_run.sh" in problems
    assert f"core/tools/pin_run.sh, line {second}: sources core/tools/locked_python.sh" in problems
    assert RULE_LINE in problems


def test_a_file_that_sources_itself_is_a_cycle_of_one(tmp_path):
    scripts = _two_scripts(tmp_path)
    line = _append(tmp_path / scripts[0], "\nsource ./locked_python.sh\n") + 1

    problems = check_other_units(tmp_path, scripts, run_command)

    assert problems[0] == ("The shell unit . has a source cycle: "
                           "core/tools/locked_python.sh → core/tools/locked_python.sh")
    assert f"core/tools/locked_python.sh, line {line}: sources core/tools/locked_python.sh" in problems


def test_an_unresolvable_source_fails_naming_file_and_line(tmp_path):
    scripts = _two_scripts(tmp_path)
    line = _append(tmp_path / scripts[1], '\nsource "$ELSEWHERE/lib.sh"\n') + 1

    problems = check_other_units(tmp_path, scripts, run_command)

    assert len(problems) == 1
    assert problems[0].startswith(
        f'core/tools/pin_run.sh, line {line}: the cycle check cannot resolve the file this line '
        f'sources, source "$ELSEWHERE/lib.sh", so it cannot rule out a cycle through it.')


def test_a_cycle_through_core_is_named(tmp_path):
    scripts = ["core/launchers/walk/launcher.sh", "core/tools/pin_run.sh"]
    _copy_of(scripts, tmp_path)
    walk_line = next(number for number, line in enumerate(
        (tmp_path / scripts[0]).read_text(encoding="utf-8").splitlines(), 1)
        if line.startswith('source "$CORE_DIR/tools/pin_run.sh"'))
    line = _append(tmp_path / scripts[1], '\nSCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"'
                   '\nCORE_DIR="$(cd "$SCRIPT_DIR/.." && pwd)"'
                   '\nsource "$CORE_DIR/launchers/walk/launcher.sh"\n') + 3

    problems = check_other_units(tmp_path, scripts, run_command)

    assert problems[0].startswith("The shell unit . has a source cycle: ")
    assert f"core/launchers/walk/launcher.sh, line {walk_line}: sources core/tools/pin_run.sh" in problems
    assert f"core/tools/pin_run.sh, line {line}: sources core/launchers/walk/launcher.sh" in problems


def test_a_variable_set_to_two_paths_is_unresolvable(tmp_path):
    scripts = _two_scripts(tmp_path)
    line = _append(tmp_path / scripts[1], '\nLIB="./a.sh"\nLIB="./b.sh"\nsource "$LIB"\n') + 3

    problems = check_other_units(tmp_path, scripts, run_command)

    assert len(problems) == 1
    assert problems[0].startswith(f"core/tools/pin_run.sh, line {line}: the cycle check cannot resolve")


def test_workflow_scripts_and_declaration_files_are_not_modules(own_files):
    modules = {path for unit in units_of(own_files) for path in unit.modules}

    assert [p for p in own_files if p.startswith(".claude/workflows/") and p.endswith(".js")]
    assert "core/tools/kensaiapp-panel/types/index.d.ts" in own_files
    assert not {p for p in modules if p.startswith(".claude/workflows/")}
    assert "core/tools/kensaiapp-panel/types/index.d.ts" not in modules


def test_a_missing_tool_fails_naming_the_tool(tmp_path):
    files = ["core/pair/package.json", "core/pair/a.js", "core/pair/b.js"]

    def missing(argv, cwd):
        raise FileNotFoundError(argv[0])

    assert check_other_units(tmp_path, files, missing) == [
        "The JavaScript unit core/pair holds 2 modules, and its cycle check needs madge, which "
        "was not found. Install madge and run the suite again."]


def test_each_command_unit_runs_the_command_its_guide_names(tmp_path):
    (tmp_path / "core/crate").mkdir(parents=True)
    (tmp_path / "core/crate/Cargo.toml").write_text('[package]\nname = "crate"\n', encoding="utf-8")
    files = ["core/js/package.json", "core/js/a.js", "core/js/b.mjs",
             "core/ts/package.json", "core/ts/a.ts", "core/ts/b.tsx", "core/ts/c.d.ts",
             "core/crate/Cargo.toml", "core/crate/src/lib.rs", "core/crate/src/a.rs"]
    seen: list[tuple[list[str], str]] = []

    def record(argv, cwd):
        seen.append((list(argv), str(cwd.relative_to(tmp_path))))
        return Completed(0, "", "")

    assert check_other_units(tmp_path, files, record) == []
    assert sorted(seen, key=lambda call: call[1]) == [
        (["cargo", "modules", "dependencies", "--lib", "--acyclic", "-p", "crate"], "core/crate"),
        (["madge", "--circular", "--extensions", "js,mjs,cjs", "."], "core/js"),
        (["madge", "--circular", "--extensions", "ts,tsx,mts,cts", "--ts-config", "tsconfig.json",
          "."], "core/ts")]


def test_a_command_that_reports_a_cycle_is_named_with_its_output(tmp_path):
    files = ["core/js/package.json", "core/js/a.js", "core/js/b.js"]

    problems = check_other_units(tmp_path, files, lambda argv, cwd: Completed(1, "a > b > a\n", ""))

    assert problems == ["The JavaScript unit core/js has an import cycle. madge reported: a > b > a"]


def test_a_unit_of_one_module_is_not_checked(tmp_path):
    files = ["core/js/package.json", "core/js/a.js", "core/solo/solo.sh"]

    assert check_other_units(tmp_path, files, lambda argv, cwd: pytest.fail("ran a command")) == []
