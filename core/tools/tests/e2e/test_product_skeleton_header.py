"""Contract tests for `core/tools/kensai/entrypoints/product-skeleton/launcher.sh`.

**The model was the `seeds-from-product-docs` launcher**, read 2026-09-02 and removed 2026-09-25, for
the argument surface and card resolution this launcher shares with every sibling: `--instance-root`
first, one positional that is a PROJECT NAME (never a path — the shape check is the exact inverse
of the bare-word rule the `seeds-from-idea` launcher held until it was removed on 2026-10-24),
the project resolved through
`system/projects/<project>/project.md`, and its `Product path:` line read through the trailing HTML
comment exactly as every sibling reads it.

**The one design difference is the whole plan**
(`docs/proposals/product-skeleton-launcher/ad_hoc_plan.md`): every sibling launcher spawns a model
behind a fixed `claude --bg` prompt. This one spawns nothing. It reads the project's card and,
where the product has one, its settled `docs/SDD.md`, copies the language-and-kind trees under
`core/templates/skeleton-templates/` for the units the SDD's own § 3 table names, and exits. A
pre-units SDD retains the original language-root and part-directory behavior. No `claude`, no
`--agent`, no `--permission-mode`, no prompt, no completion watcher, no `--keep-awake`.

**A product with no `docs/SDD.md` is built from the card alone.** Each declared language's frame
lands at the folder the card's `Language roots:` names for it, or at the product root, and no part
directory is made. Only "nothing is at that path" counts as no SDD, and anything else there that
is not a file is refused.

**A product that is its own repository gets `CHANGELOG.md merge=union` in its root
`.gitattributes`.** A product inside the instance gets none, because the instance root's own
`.gitattributes` covers it.

**The templates root is overridable** via `LAUNCH_PRODUCT_SKELETON_TEMPLATES_ROOT` — the same reason
`$WATCHER` is overridable on every sibling that spawns one: this suite builds its own fake trees
(the plan's own instruction, so the suite does not break every time a real tree changes) except in
the cases that read a real tree through the pin.

Isolation: the real script at its real location, an independent `tmp_path` tree standing in for a
whole instance (and its own fake skeleton-templates root, except in the cases that read a real tree
through the session pin).
"""


from __future__ import annotations
import ast
import hashlib
import io
import itertools
import json
import os
import re
import shlex
import subprocess
import tokenize
import tomllib
from pathlib import Path
import pytest
from test_support_python3_stub import python3_calls_outside_uv, python3_that_only_fails

from test_product_skeleton import (
    _SCRIPT,
)

# --- Absolute 1 — it creates nothing when it refuses ---------------------------------------
#
# THE RULE. The launcher's own header
# (`<CORE>/tools/kensai/entrypoints/product-skeleton/launcher.sh` § THE THREE REFUSALS THAT FIRE
# BEFORE ANYTHING IS WRITTEN) states it for every refusal, not only the three the plan named:
# "everything is validated and planned before the first byte is written". In a straight-line script
# that is a statement about source order, and source order is checkable: if every `die` sits above
# every write, and neither is hidden inside a function that could be called out of order, then no
# refusal can fire after a byte has been written — for the refusals that exist today and for any
# added later. That is the layer-6 half.




# --- the header's account, and this suite's own --------------------------------------------------
#   Source-text assertions, because here the text is the contract: the header is what an owner reads
#   to learn what a run does, and no run of the launcher can prove what its prose says.

_REFUSAL_ORDER_STATEMENT = "everything is validated and planned before the first byte is written"


def _prose(lines: list[str]) -> str:
    """Comment lines as one line of prose, so a statement reads the same however it wraps."""
    return " ".join(" ".join(line.lstrip("#").strip() for line in lines).split())


def _header_lines() -> list[str]:
    """The launcher's header comment block, without the shebang line."""
    header = _SCRIPT.read_text().split("\nset -euo pipefail\n", 1)[0]
    return header.splitlines()[1:]


def _header_prose() -> str:
    """The whole header as one line of prose."""
    return _prose(_header_lines())


def _header_section(lines: list[str], heading: str) -> list[str]:
    """The indented lines under the one header line that is `# <heading>`, up to the first line
    that is not indented: a blank comment line or the next heading. Empty unless exactly one line
    carries the heading."""
    starts = [index for index, line in enumerate(lines) if line == f"# {heading}"]
    if len(starts) != 1:
        return []
    body = itertools.takewhile(lambda line: line.startswith("#   "), lines[starts[0] + 1 :])
    return list(body)


def _comments_and_docstrings() -> str:
    """Every comment and docstring of this suite, as one line of prose in lower case."""
    source = Path(__file__).read_text()
    comments = [
        token.string
        for token in tokenize.generate_tokens(io.StringIO(source).readline)
        if token.type == tokenize.COMMENT
    ]
    documented = (ast.Module, ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)
    docstrings = [
        ast.get_docstring(node) or ""
        for node in ast.walk(ast.parse(source))
        if isinstance(node, documented)
    ]
    return " ".join(f"{_prose(comments)} {' '.join(docstrings)}".split()).lower()


@pytest.mark.parametrize(
    "statement",
    [
        "from its project card and, where the product has one, its SDD.",
        "<CORE>/tools/kensai/entrypoints/product-skeleton/. It moved here from",
        "<CORE>/tools/kensai/entrypoints/product-skeleton/launcher.sh <project> [--dry-run]",
        "A PRODUCT WITH NO SDD IS BUILT FROM THE CARD ALONE",
        "Each declared language's frame goes at the folder the card's `Language roots:` names for "
        "that language, or at the product root where the card names none. "
        "No part directory is made",
        "No `Languages:` line, a `docs/SDD.md` that cannot be read as the SDD, or an SDD whose § 3 "
        "has no parts table — each is a refusal, never a partial write.",
        "(an unregistered language, a malformed part slug, a `Lives in` cell that is not a path, "
        "a Rust `binary crate` unit at the product root, a Rust `crate` unit at the product root, "
        "a `crate`, `binary crate` or `package` unit whose Unit cell ends in a `.` segment, "
        "a `Product path:` that names a file, "
        "a product folder that is not there on a product with no SDD, and, on a product that is "
        "its own repository, a `.gitattributes` path that is not a file, or a `.gitattributes` "
        "file the run cannot read, or cannot write when it would write it)",
    ],
)
def test_the_header_states_the_no_sdd_build_and_the_refusals(statement):
    assert statement in _header_prose()


def test_the_header_states_the_external_only_union_rule_and_why_it_is_combined():
    header = _header_prose()

    for statement in (
        "A product inside the instance's repository is covered by the instance root's own "
        "`.gitattributes`, so it gets none from here.",
        "every real run that is not refused leaves the folder's `.gitattributes` holding "
        "`CHANGELOG.md merge=union`",
        "IT IS COMBINED, LIKE .gitignore, AND FOR THE SAME REASON. The product's lines are its "
        "own, and the rule is one line every external product needs whatever else the file holds.",
    ):
        assert statement in header
    assert (
        header.index("SO IT IS COMBINED, NOT REPLACED")
        < header.index("A PRODUCT THAT IS ITS OWN REPOSITORY GETS THE UNION RULE")
        < header.index("A PART DIRECTORY CARRIES A .gitkeep")
    )


def test_the_module_docstring_states_the_path_the_no_sdd_build_and_the_external_rule():
    docstring = " ".join(__doc__.split())

    for statement in (
        "`core/tools/kensai/entrypoints/product-skeleton/launcher.sh`",
        "A product with no `docs/SDD.md` is built from the card alone.",
        "A product that is its own repository gets `CHANGELOG.md merge=union` in its root "
        "`.gitattributes`.",
        "A product inside the instance gets none",
    ):
        assert statement in docstring


def test_the_suite_names_no_old_folder_and_no_missing_sdd_refusal():
    # Built from parts, so a search for the old folder finds no hit in this file.
    old_folder = "/".join(("launchers", "product-skeleton"))
    account = _comments_and_docstrings()

    assert old_folder not in Path(__file__).read_text()
    for claim in ("missing sdd", "missing `docs/sdd.md`", "no `docs/sdd.md`, or"):
        assert claim not in account


def test_the_refusal_order_citation_holds_the_statement_it_quotes():
    comments = _prose(
        [line for line in Path(__file__).read_text().splitlines() if line.startswith("#")]
    )
    cited = re.search(
        r"header \(`<CORE>/tools/kensai/entrypoints/product-skeleton/launcher\.sh` § ([^)]+)\)",
        comments,
    )

    assert cited, "the refusal-order comment cites no header section of the launcher at its path"
    section = _header_section(_header_lines(), cited.group(1))
    assert _REFUSAL_ORDER_STATEMENT in _prose(section)


@pytest.mark.parametrize(
    "lines,expected",
    [
        (["# CITED", "#   held", "#", "#   later"], ["#   held"]),
        (["# CITED", "#   held", "# NEXT", "#   later"], ["#   held"]),
        (["# Version: 9.9.9", "# CITED", "#   held"], ["#   held"]),
        (["# RENAMED", "#   held"], []),
        (["# CITED", "#   held", "#", "# CITED", "#   twice"], []),
    ],
    ids=["ends_at_a_blank_line", "ends_at_a_heading", "moved_down", "absent", "ambiguous"],
)
def test_a_header_section_holds_only_the_lines_under_its_own_heading(lines, expected):
    assert _header_section(lines, "CITED") == expected
