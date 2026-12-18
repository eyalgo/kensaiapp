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

from test_product_skeleton_root_crates import (
    _assert_refused_with_nothing_written,
)
from test_product_skeleton_header import (
    _header_prose,
)
from test_product_skeleton import (
    run,
)



# --- code integrity: the refusal order the header states for a root binary crate and both faults --

_LIVES_IN_REFUSAL = "§ 3's `Lives in` column must be a bare path relative to the product root"
_COVERAGE_REFUSAL = "§ 3 requires one unit per distinct `Lives in` value"
_NO_LIBRARY_REFUSAL = "has Kind 'binary crate' but the units table names no Rust 'crate' unit"
_ROOT_REFUSALS = ("at the product root", "last segment is '.'")


@pytest.mark.parametrize(
    "rows,units,expected",
    [
        (
            (("reader", "crates/demo"), ("app", ""), ("stray", "x y")),
            (("crates/demo", "Rust", "crate"), ("", "Rust", "binary crate")),
            _LIVES_IN_REFUSAL,
        ),
        (
            (("reader", "crates/demo"), ("app", ""), ("stray", "elsewhere")),
            (("crates/demo", "Rust", "crate"), ("", "Rust", "binary crate")),
            _COVERAGE_REFUSAL,
        ),
        ((("app", ""),), (("", "Rust", "binary crate"),), _NO_LIBRARY_REFUSAL),
        (
            (("app", ""), ("lib", "app/.")),
            (("", "Rust", "binary crate"), ("app/.", "Rust", "package")),
            _NO_LIBRARY_REFUSAL,
        ),
    ],
    ids=[
        "lives_in_cell_x_y",
        "lives_in_gap",
        "no_rust_crate_unit",
        "beside_a_dot_ending_package_and_no_rust_crate_unit",
    ],
)
def test_a_root_binary_crate_table_that_fails_an_earlier_check_gets_that_refusal(
    run, rows, units, expected
):
    # The header: the root binary crate's own refusal "comes after the table's other checks", and
    # the table gets neither the root `crate` refusal nor the `.`-segment refusal.
    run.project("example-product", languages="Rust", slug="demo")
    run.sdd(rows=rows, units=units)

    result = _assert_refused_with_nothing_written(run, expected)

    for refusal in _ROOT_REFUSALS:
        assert refusal not in result.stderr, result.stderr


def test_a_table_with_both_kinds_of_fault_gets_an_earlier_failing_check_first(run):
    # The header: such a table "gets the root refusal above, unless a check that runs ahead of
    # that refusal fails first".
    run.project("example-product", languages="Rust", slug="demo")
    run.sdd(
        rows=(("reader", ""), ("app", "app/."), ("stray", "x y")),
        units=(("", "Rust", "crate"), ("app/.", "Rust", "crate")),
    )

    result = _assert_refused_with_nothing_written(run, _LIVES_IN_REFUSAL)

    for refusal in _ROOT_REFUSALS:
        assert refusal not in result.stderr, result.stderr


@pytest.mark.parametrize(
    "statement",
    [
        "A table that names a Rust `binary crate` unit at the product root does not get the root "
        "`crate` refusal above or the `.`-segment refusal below. Its own refusal comes after the "
        "table's other checks, so a table that fails one of those first, such as one with a `Lives "
        "in` cell `x y` or one that names no Rust `crate` unit, gets that refusal instead.",
        "In a table that passes the run's other checks, a Rust `crate` unit below the root, under "
        "`crates/` or outside it, at a cell that does not end in a `.` segment, takes its frame at "
        "its own path. So does a Rust `binary crate` unit there when the table also names a Rust "
        "`crate` unit. With none, the run refuses the `binary crate` unit and writes nothing.",
    ],
    ids=["root_binary_crate_order", "below_the_root"],
)
def test_the_header_states_the_corrected_refusal_sentences(statement):
    assert statement in _header_prose()


def test_the_header_no_longer_says_a_root_binary_crate_gets_its_refusal_alone():
    assert "no other, whatever else" not in _header_prose()


def test_product_quality_support_is_planned_once_and_written_as_a_coherent_set(run):
    run.project("example", languages="Python", roots="Python=app")
    run.tree("python", {"main.py": "pass\n"})
    product = run.product_root()
    product.mkdir(parents=True)
    dry = run("example", "--dry-run")
    assert dry.returncode == 0, dry.stderr
    assert dry.stdout.count("Planned: add one combined code-quality command") == 1
    assert not (product / "tools/code_quality.pyz").exists()
    result = run("example")
    assert result.returncode == 0, result.stderr
    for name in ("tools/code_quality.pyz", "code-quality.json", "code-quality-tools.json",
                 "docs/code-quality.md", ".github/workflows/code-quality.yml"):
        assert (product / name).is_file()
    assert json.loads((product / "code-quality.json").read_text())["language_roots"] == {
        "Python": ["app"]}
    assert json.loads((product / "code-quality.json").read_text())["size_budget"] == "fail"
