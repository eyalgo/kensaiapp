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
    run,
)



# --- the pin (Task 20): the launcher enters it before anything else reads CORE_DIR -------------


def test_dry_run_prints_the_pin_line(run):
    run.happy("example-product")

    result = run("example-product", "--dry-run")

    assert result.returncode == 0, result.stderr
    assert re.search(r"^Pin: .+\(inherited\)$", result.stdout, re.MULTILINE)


def test_units_table_builds_each_rust_crate_from_one_product_frame(run):
    run.project("example-product", languages="Rust", slug="example-product", roots="Rust=wrong-place")
    run.sdd(
        rows=(("reader", "crates/example-product-reader"), ("app", "crates/example-product-app")),
        units=(
            ("crates/example-product-reader", "Rust", "crate"),
            ("crates/example-product-app", "Rust", "crate"),
        ),
    )
    run.tree("rust/product", files={"Cargo.toml": '[workspace]\nmembers = ["crates/*"]\n'})
    run.tree(
        "rust/crate",
        files={"Cargo.toml": '[package]\nname = "__UNIT__"\n', "src/lib.rs": ""},
    )

    result = run("example-product")

    product = run.product_root()
    assert result.returncode == 0, result.stderr
    assert (product / "Cargo.toml").read_text() == '[workspace]\nmembers = ["crates/*"]\n'
    assert (product / "crates/example-product-reader/Cargo.toml").read_text() == (
        '[package]\nname = "example-product-reader"\n'
    )
    assert (product / "crates/example-product-app/Cargo.toml").read_text() == (
        '[package]\nname = "example-product-app"\n'
    )
    assert not (product / "wrong-place").exists()


def test_units_table_places_package_frame_at_its_unit(run):
    run.project("example-product", languages="TypeScript", slug="example-product")
    run.sdd(
        rows=(("renderer", "app-ui"),),
        units=(("app-ui", "TypeScript", "package"),),
    )
    run.tree(
        "typescript/package",
        files={"package.json": '{"name":"__UNIT__","product":"__PROJECT__"}\n'},
    )

    result = run("example-product")

    product = run.product_root()
    assert result.returncode == 0, result.stderr
    assert (product / "app-ui/package.json").read_text() == (
        '{"name":"app-ui","product":"example-product"}\n'
    )
    assert not (product / "package.json").exists()


def test_units_table_places_a_root_package_at_the_product_root(run):
    run.project("example-product", languages="TypeScript", slug="example-product")
    run.sdd(
        rows=(("renderer", ""),),
        units=(("", "TypeScript", "package"),),
    )
    run.tree("typescript/package", files={"package.json": '{"name":"__UNIT__"}\n'})

    result = run("example-product")

    assert result.returncode == 0, result.stderr
    assert (run.product_root() / "package.json").read_text() == '{"name":"example-product"}\n'


def test_a_crate_with_no_scoped_tree_takes_the_legacy_one_and_the_rest_of_the_tree_once(run):
    run.project("example-product", languages="Rust", slug="example-product")
    run.sdd(rows=(("reader", "crates/reader"),), units=(("crates/reader", "Rust", "crate"),))
    run.tree(
        "rust",
        files={
            "rustfmt.toml": "edition = 1\n",
            "crates/__PROJECT__/Cargo.toml": 'name = "__PROJECT__"\n',
        },
    )

    result = run("example-product")

    product = run.product_root()
    assert result.returncode == 0, result.stderr
    assert (product / "rustfmt.toml").read_text() == "edition = 1\n"
    assert (product / "crates/reader/Cargo.toml").read_text() == 'name = "reader"\n'
    assert sorted(path.name for path in (product / "crates").iterdir()) == ["reader"]
