"""Layer 6 — no module of the journey server's package reaches `kensai`.

WHY THIS EXISTS: the marks check refuses a piece of the server under `core/tools/kensai/`, but it
reads that folder alone. It cannot see the opposite direction: the server's package importing a
module under `core/tools/kensai/`. `kensai` holds the client that talks to the server, so this walk
holds the two apart.

The walk starts at every module of `kensai_mcp`, under `core/mcp/`, and follows each import that
resolves to a file under `core/mcp/` or `core/tools/`, the two folders a start of the server
imports from. A name that is `kensai`, or inside it, is a finding wherever the walk meets it. The
set of modules is read off the disk, never off a list.

Not covered: an import built at run time, such as `importlib.import_module(...)`.
"""

from __future__ import annotations

import ast
import shutil
from collections.abc import Iterator, Sequence
from pathlib import Path

import pytest

TOOLS_ROOT = Path(__file__).resolve().parents[1]
MCP_ROOT = TOOLS_ROOT.parent / "mcp"
SERVER_PACKAGE = "kensai_mcp"
CLIENT_PACKAGE = "kensai"


def find_client_reaches(mcp_root: Path, tools_root: Path) -> list[str]:
    """One line for each module the server's package reaches that imports the client's package.

    A line is the chain of imports from a server module to the forbidden name, such as
    `kensai_mcp.x -> seat -> kensai.y`. Empty when nothing reaches it. Raises `AssertionError`
    when `mcp_root` holds no module of the server's package, since an empty walk proves nothing.
    """
    modules = sorted((mcp_root / SERVER_PACKAGE).rglob("*.py"))
    assert modules, f"no module of {SERVER_PACKAGE} under {mcp_root}"
    pending = [(_module_name(file, mcp_root), file) for file in modules]
    chains = {file: [name] for name, file in pending}
    findings = []
    for module, file in pending:  # grows while it is walked
        imported = list(_imported_names(module, file))
        forbidden = next((name for name in imported if _is_the_client(name)), None)
        if forbidden is not None:
            findings.append(" -> ".join([*chains[file], forbidden]))
        for name in (parent for each in imported for parent in _with_parents(each)):
            target = _module_file(name, (mcp_root, tools_root))
            if target is not None and target not in chains and not _is_the_client(name):
                chains[target] = [*chains[file], name]
                pending.append((name, target))
    return findings


def _is_the_client(module: str) -> bool:
    return module == CLIENT_PACKAGE or module.startswith(f"{CLIENT_PACKAGE}.")


def _module_name(file: Path, root: Path) -> str:
    parts = file.relative_to(root).with_suffix("").parts
    return ".".join(parts[:-1] if parts[-1] == "__init__" else parts)


def _module_file(module: str, roots: Sequence[Path]) -> Path | None:
    """The file `import <module>` would run from `roots`; `None` for any other module."""
    for root in roots:
        base = root.joinpath(*module.split("."))
        for candidate in (base / "__init__.py", base.with_name(f"{base.name}.py")):
            if candidate.is_file():
                return candidate
    return None


def _with_parents(module: str) -> Iterator[str]:
    """Each package an import of `module` runs on the way, then `module` itself."""
    parts = module.split(".")
    for length in range(1, len(parts) + 1):
        yield ".".join(parts[:length])


def _imported_names(module: str, file: Path) -> Iterator[str]:
    """Every absolute name an import statement of `file` may load, in the order walked.

    A name imported `from` a module may be a module itself, so it is yielded too.
    """
    for node in ast.walk(ast.parse(file.read_text(encoding="utf-8"), filename=str(file))):
        if isinstance(node, ast.Import):
            yield from (alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom):
            base = node.module or ""
            if node.level:
                package = module.split(".")
                if file.name != "__init__.py":
                    package = package[:-1]
                anchor = package[: len(package) - node.level + 1]
                base = ".".join([*anchor, base] if base else anchor)
            yield base
            yield from (f"{base}.{alias.name}" for alias in node.names if alias.name != "*")


@pytest.fixture
def copy(tmp_path: Path) -> tuple[Path, Path]:
    """The server's package and the flat tools modules, copied where a case may add to them."""
    mcp_root, tools_root = tmp_path / "mcp", tmp_path / "tools"
    shutil.copytree(
        MCP_ROOT / SERVER_PACKAGE,
        mcp_root / SERVER_PACKAGE,
        ignore=shutil.ignore_patterns("__pycache__"),
    )
    tools_root.mkdir()
    for source in TOOLS_ROOT.glob("*.py"):
        shutil.copy(source, tools_root / source.name)
    return mcp_root, tools_root


def test_no_module_of_the_server_package_reaches_kensai():
    assert find_client_reaches(MCP_ROOT, TOOLS_ROOT) == []


@pytest.mark.parametrize(
    ("statement", "reached"),
    [
        ("import kensai", "kensai"),
        ("import kensai.ports.skill_server", "kensai.ports.skill_server"),
        ("from kensai.domain import served_skill_fetch", "kensai.domain"),
        ("def late():\n    from kensai import domain", "kensai"),
    ],
)
def test_a_planted_direct_import_is_found(copy, statement, reached):
    mcp_root, tools_root = copy
    (mcp_root / SERVER_PACKAGE / "planted.py").write_text(f"{statement}\n", encoding="utf-8")

    findings = find_client_reaches(mcp_root, tools_root)

    assert findings == [f"{SERVER_PACKAGE}.planted -> {reached}"]


def test_a_planted_import_through_another_module_is_found(copy):
    mcp_root, tools_root = copy
    with (tools_root / "seat.py").open("a", encoding="utf-8") as seat:
        seat.write("\nimport kensai.domain.served_skill_fetch\n")

    findings = find_client_reaches(mcp_root, tools_root)

    assert len(findings) == 1
    assert findings[0].startswith(f"{SERVER_PACKAGE}.")
    assert findings[0].endswith(" -> seat -> kensai.domain.served_skill_fetch")


def test_a_planted_import_through_a_package_and_its_relative_import_is_found(copy):
    mcp_root, tools_root = copy
    (mcp_root / SERVER_PACKAGE / "planted.py").write_text("import helper\n", encoding="utf-8")
    package = tools_root / "helper"
    package.mkdir()
    (package / "__init__.py").write_text("from . import inner\n", encoding="utf-8")
    (package / "inner.py").write_text("import kensai\n", encoding="utf-8")

    findings = find_client_reaches(mcp_root, tools_root)

    assert findings == [f"{SERVER_PACKAGE}.planted -> helper -> helper.inner -> kensai"]
