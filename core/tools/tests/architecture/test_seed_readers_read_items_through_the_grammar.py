"""A module that reads a seed's items takes them from the grammar and keeps no pattern of its own.

WHY THIS EXISTS
    Each of the four readers once matched checklist lines with its own regular expression, and the
    four disagreed on what an item is. The modules are found by walking `core/tools/` from disk, so
    a fifth reader is held to the rule the day it imports the parser. The four are also named,
    so a walk that finds nothing cannot pass.
"""

from __future__ import annotations

import ast
from pathlib import Path

TOOLS = Path(__file__).resolve().parents[2]
GRAMMAR = "kensai.domain.seed_items"
KNOWN_READERS = {"chain_board.py", "journey_status.py", "seed_route.py", "setup_seed.py"}
# How a regular expression for a checklist line opens: the list marker, then an escaped bracket.
ITEM_PATTERN = r"- \["


def _imports_the_parser(source: str) -> bool:
    return any(
        isinstance(node, ast.ImportFrom)
        and node.module == GRAMMAR
        and any(alias.name == "parse_items" for alias in node.names)
        for node in ast.walk(ast.parse(source))
    )


def _modules_that_read_items() -> dict[str, str]:
    """The source of each top-level module that imports the parser, by file name."""
    sources = {
        path.name: path.read_text(encoding="utf-8")
        for path in sorted(TOOLS.glob("*.py"))
        if not path.name.startswith("test_") and path.name != "conftest.py"
    }
    return {name: source for name, source in sources.items() if _imports_the_parser(source)}


def test_the_four_readers_import_parse_items_from_the_grammar():
    missing = KNOWN_READERS - _modules_that_read_items().keys()

    assert not missing, f"these readers do not import parse_items from {GRAMMAR}: {sorted(missing)}"


def test_no_module_that_reads_items_keeps_an_item_pattern():
    sites = [
        f"{name}:{number}: {line.strip()}"
        for name, source in _modules_that_read_items().items()
        for number, line in enumerate(source.splitlines(), start=1)
        if ITEM_PATTERN in line
    ]

    assert not sites, "read items with parse_items, not a pattern:\n" + "\n".join(sites)
