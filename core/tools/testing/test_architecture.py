"""Layer 6 — the build refuses a module that steps back from the layer rule.

WHY THIS EXISTS: the layer rule of the ports-and-adapters research (§ 3.1) was held, for the sealed
process-port unit, by a command run at review and at seal, and a command a reviewer remembers is
not a build. A new module in a `domain/` or `ports/` layer that imports `subprocess` or calls
`open(...)` would have passed every test and been caught, if at all, by whoever read the diff.
`check_architecture` is that command written down as a function, and the tests below run it on the
real tree and on copies with one defect planted each.

It checks two layered packages with the same rules: `kensai`, under `core/tools/`, and
`kensai_mcp`, the journey server's package under `core/mcp/`. Each is handed to the check as one
value naming the package, the folder it sits in, its layer packages and its own import roots, and
every case runs once for each. For `kensai_mcp` the check reads the package alone, and none of
`core/mcp/tests/`.

The layer is read from the directory, so no module needs an annotation, and the check adds no
dependency: `ast` reads the imports and calls, and `importlib` proves each layer package imports.
It lives in this test file because it is a test's helper. It is not a module of either package, and
no other unit imports it.

Not covered, by the request that wrote it: an import built at run time (`__import__("os")`,
`importlib.import_module(...)`) and a forbidden name reached through an alias
(`import datetime as clock`).
"""

from __future__ import annotations

import ast
import importlib
import shutil
import sys
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path

import pytest

TOOLS_ROOT = Path(__file__).resolve().parents[1]
MCP_ROOT = TOOLS_ROOT.parent / "mcp"

PURE_LAYERS = ("domain", "ports")

FORBIDDEN_IMPORT_ROOTS = frozenset(
    {"subprocess", "os", "socket", "time", "shutil", "urllib", "http"}
)
ALLOWED_OS_MODULE = "os.path"
FORBIDDEN_CALLS = frozenset({"open", "datetime.now", "datetime.datetime.now"})


@dataclass(frozen=True)
class LayeredPackage:
    """One layered package the check holds, with every name the check reads for it.

    `home` is the folder the package sits in. `layer_packages` are the packages that must import,
    and those under `name` also name the package's layers. `own_roots` are the import roots that
    are this package's own.
    """

    name: str
    home: Path
    layer_packages: tuple[str, ...]
    own_roots: tuple[str, ...]

    @property
    def layers(self) -> tuple[str, ...]:
        """The layer folders the package may hold, as its own layer packages name them."""
        prefix = f"{self.name}."
        return tuple(
            package.removeprefix(prefix)
            for package in self.layer_packages
            if package.startswith(prefix)
        )


KENSAI = LayeredPackage(
    name="kensai",
    home=TOOLS_ROOT,
    layer_packages=(
        "kensai.domain",
        "kensai.ports",
        "kensai.adapters",
        "kensai.entrypoints",
        "testing.fakes",
        "testing.contracts",
    ),
    own_roots=("kensai", "testing"),
)
KENSAI_MCP = LayeredPackage(
    name="kensai_mcp",
    home=MCP_ROOT,
    layer_packages=(
        "kensai_mcp.domain",
        "kensai_mcp.ports",
        "kensai_mcp.adapters",
        "kensai_mcp.entrypoints",
    ),
    own_roots=("kensai_mcp",),
)


def _is_own_module(name: str, own_roots: tuple[str, ...]) -> bool:
    return name.split(".")[0] in own_roots


def _is_os_path(dotted_name: str) -> bool:
    return dotted_name == ALLOWED_OS_MODULE or dotted_name.startswith(ALLOWED_OS_MODULE + ".")


def _forbidden_imports(node: ast.AST) -> list[str]:
    """The modules this statement imports that a pure layer may not, as the statement names them.

    `from os import path` imports `os.path`, so each name a `from` statement brings in is judged as
    the dotted module it makes reachable. A relative import names a sibling, never the standard
    library, so it is never forbidden.
    """
    if isinstance(node, ast.Import):
        pairs = [(alias.name, alias.name) for alias in node.names]
    elif isinstance(node, ast.ImportFrom) and node.level == 0 and node.module is not None:
        pairs = [(f"{node.module}.{alias.name}", node.module) for alias in node.names]
    else:
        return []
    return [
        shown
        for full, shown in pairs
        if full.split(".")[0] in FORBIDDEN_IMPORT_ROOTS and not _is_os_path(full)
    ]


def _dotted_name(node: ast.expr) -> str | None:
    parts: list[str] = []
    while isinstance(node, ast.Attribute):
        parts.append(node.attr)
        node = node.value
    if not isinstance(node, ast.Name):
        return None
    parts.append(node.id)
    return ".".join(reversed(parts))


def _pure_layer_findings(root: Path, layered: LayeredPackage) -> list[str]:
    findings: list[str] = []
    for layer in PURE_LAYERS:
        for path in sorted((root / layered.name / layer).rglob("*.py")):
            shown = path.relative_to(root).as_posix()
            try:
                tree = ast.parse(path.read_text(encoding="utf-8"), filename=shown)
            except (SyntaxError, ValueError) as error:
                findings.append(
                    f"{shown}: cannot be parsed, so the {layer} rule is unchecked ({error})"
                )
                continue
            for node in ast.walk(tree):
                for name in _forbidden_imports(node):
                    findings.append(
                        f"{shown}:{node.lineno}: imports {name}, which the {layer} layer may not"
                    )
                if isinstance(node, ast.Call) and _dotted_name(node.func) in FORBIDDEN_CALLS:
                    call = _dotted_name(node.func)
                    findings.append(
                        f"{shown}:{node.lineno}: calls {call}(), which the {layer} layer may not"
                    )
    return findings


def _layerless_findings(root: Path, layered: LayeredPackage) -> list[str]:
    findings: list[str] = []
    package = root / layered.name
    for path in sorted(package.rglob("*.py")):
        parts = path.relative_to(package).parts
        in_no_layer = (len(parts) == 1 and parts[0] != "__init__.py") or (
            len(parts) > 1 and parts[0] not in layered.layers
        )
        if in_no_layer:
            findings.append(
                f"{path.relative_to(root).as_posix()}: sits in no layer; "
                f"{layered.name} holds only {', '.join(layered.layers)}"
            )
    return findings


@contextmanager
def _imports_from(root: Path, own_roots: tuple[str, ...]) -> Iterator[None]:
    """Make the packages named by `own_roots` resolve from `root`, then put every module back.

    The modules the process already holds under those names are set aside while the block runs
    and restored after it, and whatever the block imported is dropped, so a copy's packages never
    reach `sys.modules` for a later test or for the real tree's imports.
    """
    saved_path = list(sys.path)
    saved_modules = {
        name: module for name, module in sys.modules.items() if _is_own_module(name, own_roots)
    }
    for name in saved_modules:
        del sys.modules[name]
    sys.path.insert(0, str(root))
    importlib.invalidate_caches()
    try:
        yield
    finally:
        for name in [name for name in sys.modules if _is_own_module(name, own_roots)]:
            del sys.modules[name]
        sys.modules.update(saved_modules)
        sys.path[:] = saved_path
        sys.path_importer_cache.pop(str(root), None)
        importlib.invalidate_caches()


def _import_findings(root: Path, layered: LayeredPackage) -> list[str]:
    """One finding per layer package that has no `__init__.py` or raises when imported.

    Best-effort by contract: the `except Exception` below reports whatever an import raised and
    goes on to the next package, so one broken package does not hide another.
    """
    findings: list[str] = []
    with _imports_from(root, layered.own_roots):
        for package in layered.layer_packages:
            if not (root.joinpath(*package.split(".")) / "__init__.py").is_file():
                findings.append(f"{package}: has no __init__.py")
                continue
            try:
                importlib.import_module(package)
            except Exception as error:  # the check reports whatever an import raises
                findings.append(f"{package}: does not import ({type(error).__name__}: {error})")
    return findings


def check_architecture(root: Path, layered: LayeredPackage) -> list[str]:
    """What the tree under `root` (the folder holding `layered`'s own packages) gets wrong.

    Four kinds of finding, each naming the module or package: a forbidden import or call in the
    package's `domain/` or `ports/`, a module under the package in no layer, and a layer package
    that has no `__init__.py` or does not import. An empty list means the tree holds the rule. The
    import check is best-effort by design: it catches `Exception` so one broken package does not
    hide the others, and reports it.
    """
    return [
        *_pure_layer_findings(root, layered),
        *_layerless_findings(root, layered),
        *_import_findings(root, layered),
    ]


# ---------------------------------------------------------------------------------------------
# The tests. Every plant lives in a copy under `tmp_path`; the real tree is only read.
# ---------------------------------------------------------------------------------------------


# The tests name the layers and packages themselves rather than reading the checker's values,
# so a layer dropped from the checker is a failing test and not a smaller one.
TESTED_PURE_LAYERS = ("domain", "ports")
TESTED_LAYERS = ("domain", "ports", "adapters", "entrypoints")


@dataclass(frozen=True)
class Tested:
    """What the tests expect of one layered package, beside the checker's value they hand in."""

    # The name starts with `Test`, so without this pytest tries to collect it and warns.
    __test__ = False

    name: str
    layered: LayeredPackage
    packages: tuple[str, ...]
    real_module: str


TESTED_KENSAI = Tested(
    name="kensai",
    layered=KENSAI,
    packages=(
        "kensai.domain",
        "kensai.ports",
        "kensai.adapters",
        "kensai.entrypoints",
        "testing.fakes",
        "testing.contracts",
    ),
    real_module="kensai.ports.process_runner",
)
TESTED_KENSAI_MCP = Tested(
    name="kensai_mcp",
    layered=KENSAI_MCP,
    packages=(
        "kensai_mcp.domain",
        "kensai_mcp.ports",
        "kensai_mcp.adapters",
        "kensai_mcp.entrypoints",
    ),
    real_module="kensai_mcp.ports.journey",
)
TESTED = (TESTED_KENSAI, TESTED_KENSAI_MCP)

PACKAGE_CASES = [
    pytest.param(tested, package, id=f"{tested.name}-{package}")
    for tested in TESTED
    for package in tested.packages
]
LAYERLESS_CASES = [
    pytest.param(tested, f"{tested.name}/{leaf}", id=f"{tested.name}-{tested.name}/{leaf}")
    for tested in TESTED
    for leaf in ("stray.py", "utils/helper.py")
]


@pytest.fixture(params=TESTED, ids=[tested.name for tested in TESTED])
def expected(request):
    """The layered package this case runs for."""
    return request.param


@pytest.fixture
def tree(tmp_path, expected):
    """A copy of this case's own packages, test files and bytecode left out."""
    root = tmp_path / "tree"
    ignore = shutil.ignore_patterns("__pycache__", "test_*.py")
    for package in expected.layered.own_roots:
        shutil.copytree(expected.layered.home / package, root / package, ignore=ignore)
    return root


def plant(root: Path, relative: str, source: str) -> Path:
    path = root / relative
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(source, encoding="utf-8")
    return path


def own_modules(expected: Tested) -> dict:
    roots = {package.split(".")[0] for package in expected.packages}
    return {name: module for name, module in sys.modules.items() if name.split(".")[0] in roots}


@contextmanager
def real_importable(expected: Tested) -> Iterator[None]:
    """Within the block, this case's real packages import from the folder they sit in. The path is
    put back after it, and every module of theirs the block imported is dropped."""
    before = own_modules(expected)
    with pytest.MonkeyPatch.context() as patch:
        patch.syspath_prepend(str(expected.layered.home))
        try:
            yield
        finally:
            for name in own_modules(expected).keys() - before.keys():
                del sys.modules[name]


def names(findings: list[str], shown: str) -> bool:
    return bool(findings) and all(shown in finding for finding in findings)


def test_the_real_tree_passes(expected):
    assert check_architecture(expected.layered.home, expected.layered) == []


def test_an_untouched_copy_passes(tree, expected):
    assert check_architecture(tree, expected.layered) == []


FORBIDDEN_NAMES = ("subprocess", "os", "socket", "time", "shutil", "urllib", "http")
IMPORT_FORMS = {
    "import": "import {name}\n",
    "import-submodule": "import {name}.planted\n",
    "import-as": "import {name} as planted_alias\n",
    "from": "from {name} import planted\n",
    "from-submodule": "from {name}.planted import thing\n",
}


@pytest.mark.parametrize("form", IMPORT_FORMS)
@pytest.mark.parametrize("name", FORBIDDEN_NAMES)
@pytest.mark.parametrize("layer", TESTED_PURE_LAYERS)
def test_planted_forbidden_import_fails_and_names_the_module(tree, expected, layer, name, form):
    shown = f"{expected.name}/{layer}/planted.py"
    plant(tree, shown, IMPORT_FORMS[form].format(name=name))

    findings = check_architecture(tree, expected.layered)

    assert names(findings, shown)
    assert any(name in finding for finding in findings)


@pytest.mark.parametrize(
    "source",
    [
        "import os.path\n",
        "from os import path\n",
        "import os.path as ospath\n",
        "from os.path import join\n",
        "from . import time\n",
        "from .os import thing\n",
    ],
)
@pytest.mark.parametrize("layer", TESTED_PURE_LAYERS)
def test_os_path_and_relative_imports_pass(tree, expected, layer, source):
    plant(tree, f"{expected.name}/{layer}/planted.py", source)

    assert check_architecture(tree, expected.layered) == []


@pytest.mark.parametrize(
    "source",
    [
        "from os import path, getcwd\n",
        "import os, os.path\n",
        "from os import *\n",
        "from os import pathsep\n",
    ],
)
@pytest.mark.parametrize("layer", TESTED_PURE_LAYERS)
def test_os_path_is_the_only_os_exception(tree, expected, layer, source):
    shown = f"{expected.name}/{layer}/planted.py"
    plant(tree, shown, source)

    assert names(check_architecture(tree, expected.layered), shown)


CALL_SOURCES = {
    "open": "def read():\n    return open('data.txt')\n",
    "datetime.now": "from datetime import datetime\n\n\ndef stamp():\n    return datetime.now()\n",
    "datetime.datetime.now": (
        "import datetime\n\n\ndef stamp():\n    return datetime.datetime.now()\n"
    ),
}


@pytest.mark.parametrize("call", CALL_SOURCES)
@pytest.mark.parametrize("layer", TESTED_PURE_LAYERS)
def test_planted_forbidden_call_fails_and_names_the_module(tree, expected, layer, call):
    shown = f"{expected.name}/{layer}/planted.py"
    plant(tree, shown, CALL_SOURCES[call])

    findings = check_architecture(tree, expected.layered)

    assert names(findings, shown)
    assert any(f"calls {call}()" in finding for finding in findings)


@pytest.mark.parametrize("layer", TESTED_PURE_LAYERS)
def test_calls_that_only_look_like_the_forbidden_ones_pass(tree, expected, layer):
    source = (
        "from datetime import datetime, timedelta\n\n\n"
        "def parse(text, other):\n"
        "    return datetime.fromisoformat(text) + timedelta(days=1), other.open(), reopen()\n"
    )
    plant(tree, f"{expected.name}/{layer}/planted.py", source)

    assert check_architecture(tree, expected.layered) == []


@pytest.mark.parametrize("layer", TESTED_PURE_LAYERS)
def test_a_forbidden_import_in_a_nested_package_is_found(tree, expected, layer):
    shown = f"{expected.name}/{layer}/inner/deep.py"
    plant(tree, shown, "import subprocess\n")

    assert names(check_architecture(tree, expected.layered), shown)


# The request forbids an import anywhere in the module, so one written below the top level, where a
# lazy import usually sits, is held to the rule as well.
NESTED_IMPORT_SOURCES = {
    "in-a-function": "def run():\n    import subprocess\n    return subprocess\n",
    "from-in-a-method": (
        "class Waiter:\n    def wait(self):\n        from time import sleep\n        sleep(1)\n"
    ),
    "in-a-try": "try:\n    import socket\nexcept ImportError:\n    socket = None\n",
}


@pytest.mark.parametrize("where", NESTED_IMPORT_SOURCES)
@pytest.mark.parametrize("layer", TESTED_PURE_LAYERS)
def test_a_forbidden_import_below_the_module_top_level_is_found(tree, expected, layer, where):
    shown = f"{expected.name}/{layer}/planted.py"
    plant(tree, shown, NESTED_IMPORT_SOURCES[where])

    assert names(check_architecture(tree, expected.layered), shown)


@pytest.mark.parametrize("layer", TESTED_PURE_LAYERS)
def test_a_module_that_cannot_be_parsed_fails_rather_than_passes_unchecked(tree, expected, layer):
    shown = f"{expected.name}/{layer}/planted.py"
    plant(tree, shown, "def broken(:\n")

    findings = check_architecture(tree, expected.layered)

    assert names(findings, shown)
    assert any("cannot be parsed" in finding for finding in findings)


@pytest.mark.parametrize(("expected", "relative"), LAYERLESS_CASES)
def test_module_in_no_layer_fails_and_names_the_module(tree, expected, relative):
    plant(tree, relative, "VALUE = 1\n")

    findings = check_architecture(tree, expected.layered)

    assert names(findings, relative)
    assert any("sits in no layer" in finding for finding in findings)


@pytest.mark.parametrize("layer", TESTED_LAYERS)
def test_a_clean_module_planted_in_each_layer_passes(tree, expected, layer):
    plant(tree, f"{expected.name}/{layer}/planted.py", "import json\n\nVALUE = json.dumps(1)\n")

    assert check_architecture(tree, expected.layered) == []


@pytest.mark.parametrize("layer", ["adapters", "entrypoints"])
def test_the_forbidden_names_are_the_pure_layers_alone(tree, expected, layer):
    source = (
        "import os\nimport subprocess\nfrom datetime import datetime\n\n\n"
        "def touch():\n    return open('x'), datetime.now(), os, subprocess\n"
    )
    plant(tree, f"{expected.name}/{layer}/planted.py", source)

    assert check_architecture(tree, expected.layered) == []


@pytest.mark.parametrize(("expected", "package"), PACKAGE_CASES)
def test_layer_package_that_raises_on_import_fails_and_names_the_package(tree, expected, package):
    before = own_modules(expected)
    plant(tree, f"{package.replace('.', '/')}/__init__.py", "raise RuntimeError('planted')\n")

    findings = check_architecture(tree, expected.layered)

    assert len(findings) == 1
    assert findings[0].startswith(f"{package}: does not import")
    assert "planted" in findings[0]
    assert own_modules(expected) == before


@pytest.mark.parametrize(("expected", "package"), PACKAGE_CASES)
def test_layer_package_without_an_init_fails_and_names_the_package(tree, expected, package):
    before = own_modules(expected)
    (tree / package.replace(".", "/") / "__init__.py").unlink()

    findings = check_architecture(tree, expected.layered)

    assert len(findings) == 1
    assert findings[0].startswith(f"{package}: has no __init__.py")
    assert own_modules(expected) == before


# Whether a worker already imported the real package depends on test order, so this test imports
# it itself: the copy's package must still be the one judged, and the real one the one left.
@pytest.mark.parametrize(("expected", "package"), PACKAGE_CASES)
def test_a_copy_is_imported_even_when_the_real_package_already_is(tree, expected, package):
    with real_importable(expected):
        real = importlib.import_module(package)
        assert Path(real.__file__).resolve().is_relative_to(expected.layered.home)
        before = own_modules(expected)
        plant(tree, f"{package.replace('.', '/')}/__init__.py", "raise RuntimeError('planted')\n")

        findings = check_architecture(tree, expected.layered)

        assert len(findings) == 1
        assert findings[0].startswith(f"{package}: does not import")
        assert sys.modules[package] is real
        assert own_modules(expected) == before


def test_the_check_leaves_the_real_tree_importing_after_it_ran_on_a_copy(tree, expected):
    before = own_modules(expected)
    path_before = list(sys.path)

    check_architecture(tree, expected.layered)

    assert own_modules(expected) == before
    assert sys.path == path_before
    with real_importable(expected):
        imported = importlib.import_module(expected.real_module)
    assert Path(imported.__file__).resolve().is_relative_to(expected.layered.home)


@pytest.mark.parametrize("expected", [TESTED_KENSAI_MCP], ids=["kensai_mcp"])
def test_a_forbidden_import_planted_under_the_tests_folder_beside_the_package_passes(
    tree, expected
):
    plant(tree, "tests/unit/planted.py", "import subprocess\n")

    assert check_architecture(tree, expected.layered) == []
