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
    _files_under,
    run,
)
from test_product_skeleton_shell_frame import (
    _real_root_env,
)
from test_product_skeleton_binary_crates import (
    _real_rust_product,
    _units_table_card,
)
from test_product_skeleton_root_binary_refusal import (
    _root_binary_crate_refusal,
)
from test_product_skeleton_manifest import (
    _snapshot,
)



# --- the boundary of the root `crate` and dot-ending refusals: what they must not reach ----------


def test_a_dot_ending_binary_crate_with_no_library_crate_is_refused_naming_it(run):
    # No reason is asserted: which of the table's two faults the message gives is left open.
    _units_table_card(run, ("app/.", "Rust", "binary crate"))
    before = _snapshot(run.root)

    result = run("example-product", use_env=_real_root_env(run))

    assert result.returncode != 0, result.stdout
    assert result.stderr.startswith("product-skeleton: "), result.stderr
    assert "unit 'app/.'" in result.stderr, result.stderr
    assert _snapshot(run.root) == before


@pytest.mark.parametrize(
    "binary_cell,crate_cell",
    [("", "app/."), ("", "."), (".", "")],
    ids=["empty_beside_app_dot", "empty_beside_dot", "dot_beside_empty"],
)
def test_a_root_binary_crate_beside_a_newly_refused_crate_keeps_the_base_message(
    run, binary_cell, crate_cell
):
    _units_table_card(run, (crate_cell, "Rust", "crate"), (binary_cell, "Rust", "binary crate"))
    before = _snapshot(run.root)

    result = run("example-product", use_env=_real_root_env(run))

    assert result.returncode != 0, result.stdout
    assert result.stderr == _root_binary_crate_refusal(run, binary_cell)
    assert _snapshot(run.root) == before


@pytest.mark.parametrize("unit_cell", ["app", "./app"], ids=["app", "dot_slash_app"])
def test_a_rust_crate_unit_below_the_root_is_placed(run, unit_cell):
    result = _real_rust_product(run, (unit_cell, "Rust", "crate"))

    assert result.returncode == 0, result.stderr
    product = run.product_root()
    assert tomllib.loads((product / "app/Cargo.toml").read_text())["package"]["name"] == "app"
    assert (product / "app/src/lib.rs").is_file()
    assert (product / "app/src/error.rs").is_file()


def test_a_binary_crate_at_app_with_no_library_crate_keeps_the_base_refusal(run):
    _units_table_card(run, ("app", "Rust", "binary crate"))
    before = _snapshot(run.root)

    result = run("example-product", use_env=_real_root_env(run))

    assert result.returncode != 0, result.stdout
    assert (
        "unit 'app' has Kind 'binary crate' but the units table names no Rust 'crate' unit"
        in result.stderr
    ), result.stderr
    assert _snapshot(run.root) == before


def test_a_directory_or_module_root_unit_at_a_dot_ending_cell_is_placed_as_at_the_plain_cell(run):
    _units_table_card(run, ("app/.", "Shell", "directory"), languages="Shell")

    result = run("example-product", use_env=_real_root_env(run))

    assert result.returncode == 0, result.stderr
    assert (run.product_root() / "app").is_dir()
    assert (run.product_root() / "app/.gitkeep").is_file()

    placed = {}
    for name, cell in (("dotted", "app/."), ("plain", "app")):
        path = f"products/{name}"
        _units_table_card(
            run,
            ("crates/demo", "Rust", "crate"),
            (cell, "none", "module root"),
            name=name,
            path=path,
        )

        result = run(name, use_env=_real_root_env(run))

        assert result.returncode == 0, result.stderr
        placed[name] = _files_under(run.product_root(path))
    assert placed["dotted"] == placed["plain"]


def test_a_rust_package_unit_at_the_empty_cell_places_the_workspace_and_both_crates(run):
    result = _real_rust_product(run, ("", "Rust", "package"))

    assert result.returncode == 0, result.stderr
    product = run.product_root()
    assert "workspace" in tomllib.loads((product / "Cargo.toml").read_text())
    library = tomllib.loads((product / "crates/demo/Cargo.toml").read_text())
    assert library["package"]["name"] == "demo"
    assert (product / "crates/demo-app/Cargo.toml").is_file()
    assert (product / "crates/demo-app/src/main.rs").is_file()
