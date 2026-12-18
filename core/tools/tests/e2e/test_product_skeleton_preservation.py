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



# --- a built frame is left whole ------------------------------------------------------------------
#   Measured 2026-10-14 on a built product: the per-file guard placed `src/main.rs` beside a
#   library crate's `src/lib.rs`, turning the crate into a binary and failing the build. A frame is
#   placed whole or not at all.


def _built_rust_product(run):
    run.project("example-product", languages="Rust", slug="example-product")
    run.sdd(rows=(("reader", "crates/reader"),), units=(("crates/reader", "Rust", "crate"),))
    run.tree("rust/product", files={"Cargo.toml": "[workspace]\n", "rustfmt.toml": "edition = 1\n"})
    run.tree(
        "rust/crate",
        files={
            "Cargo.toml": "[package]\n",
            "src/lib.rs": "",
            "src/main.rs": "fn main() {}\n",
            "src/error.rs": "",
        },
    )
    product = run.product_root()
    (product / "crates/reader/src").mkdir(parents=True)
    (product / "Cargo.toml").write_text("[workspace] # mine\n")
    (product / "crates/reader/Cargo.toml").write_text("[package] # mine\n")
    (product / "crates/reader/src/lib.rs").write_text("pub fn mine() {}\n")
    return product


def test_a_unit_that_already_holds_its_frames_files_gets_none_of_the_rest(run):
    product = _built_rust_product(run)

    result = run("example-product")

    assert result.returncode == 0, result.stderr
    assert not (product / "crates/reader/src/main.rs").exists()
    assert not (product / "crates/reader/src/error.rs").exists()
    assert not (product / "rustfmt.toml").exists()
    assert (product / "crates/reader/src/lib.rs").read_text() == "pub fn mine() {}\n"
    assert "already built" in result.stdout


def test_a_built_product_dry_runs_with_only_quality_support_to_create(run):
    """product-card reads this dry run to decide whether to place anything at all."""
    _built_rust_product(run)

    result = run("example-product", "--dry-run")

    assert result.returncode == 0, result.stderr
    assert result.stdout.count("  file: ") == 5
    assert "  file: tools/code_quality.pyz" in result.stdout
    assert "  dir: " not in result.stdout
    assert "already built (skip): crates/reader" in result.stdout


def test_a_new_unit_beside_a_built_one_still_gets_its_frame(run):
    product = _built_rust_product(run)
    run.sdd(
        rows=(("reader", "crates/reader"), ("app", "crates/app")),
        units=(("crates/reader", "Rust", "crate"), ("crates/app", "Rust", "crate")),
    )

    result = run("example-product")

    assert result.returncode == 0, result.stderr
    assert (product / "crates/app/src/main.rs").is_file()
    assert not (product / "crates/reader/src/main.rs").exists()


def test_a_language_root_that_already_holds_its_frames_files_gets_none_of_the_rest(run):
    """The pre-units path: a language tree is one frame, at its root."""
    run.project("example-product", languages="pylang", slug="examplepkg")
    run.sdd("products/thing", rows=(("connect-unit", "src"),))
    run.tree("pylang", files={"main.py": "print(1)\n", "errors.py": "", "pkg.json": "{}\n"})
    product = run.product_root()
    (product / "main.py").write_text("print('mine')\n")

    result = run("example-product")

    assert result.returncode == 0, result.stderr
    assert not (product / "errors.py").exists()
    assert not (product / "pkg.json").exists()
    assert (product / "main.py").read_text() == "print('mine')\n"


def test_a_built_frames_ignore_entries_still_reach_the_products_gitignore(run):
    run.project("example-product", languages="pylang", slug="examplepkg", roots="pylang=app")
    run.sdd("products/thing", rows=(("connect-unit", "src"),))
    run.tree("pylang", files={"main.py": "print(1)\n", ".gitignore": "/dist\n"})
    product = run.product_root()
    (product / "app").mkdir(parents=True)
    (product / "app" / "main.py").write_text("print('mine')\n")

    result = run("example-product")

    assert result.returncode == 0, result.stderr
    assert "pylang frame at app: already built (app/main.py is there)" in result.stdout
    assert "/app/dist\n" in (product / ".gitignore").read_text()


def test_a_built_language_root_dry_runs_with_no_file_of_its_frame(run):
    run.project("example-product", languages="pylang", slug="examplepkg")
    run.sdd("products/thing", rows=(("connect-unit", "src"),))
    run.tree("pylang", files={"main.py": "print(1)\n", "errors.py": ""})
    product = run.product_root()
    (product / "src" / "connect-unit").mkdir(parents=True)
    (product / "src" / "connect-unit" / "mine.py").write_text("")
    (product / "main.py").write_text("print('mine')\n")

    result = run("example-product", "--dry-run")

    assert result.returncode == 0, result.stderr
    assert "  file: " not in result.stdout
    assert "  dir: " not in result.stdout
    assert "already built (skip): ." in result.stdout


def test_a_shared_gitkeep_does_not_make_a_new_languages_frame_look_built(run):
    """Python, JavaScript and TypeScript all ship `tests/e2e/.gitkeep`. A product with one of them at
    the root that adds another must still get the new language's frame."""
    run.project("example-product", languages="pylang, jslang", slug="examplepkg")
    run.sdd("products/thing", rows=(("connect-unit", "src"),))
    run.tree("pylang", files={"main.py": "print(1)\n", "tests/e2e/.gitkeep": ""})
    run.tree("jslang", files={"main.js": "1\n", "tests/e2e/.gitkeep": ""})
    product = run.product_root()
    (product / "tests" / "e2e").mkdir(parents=True)
    (product / "tests" / "e2e" / ".gitkeep").write_text("")
    (product / "main.py").write_text("print('mine')\n")

    result = run("example-product")

    assert result.returncode == 0, result.stderr
    assert (product / "main.js").is_file()
    assert (product / "main.py").read_text() == "print('mine')\n"


def test_units_table_refuses_when_a_lives_in_value_has_no_unit(run):
    run.project("example-product", languages="Rust", slug="example-product")
    run.sdd(
        rows=(("reader", "crates/example-product-reader"), ("app", "crates/example-product-app")),
        units=(("crates/example-product-reader", "Rust", "crate"),),
    )
    run.tree("rust/product", files={"Cargo.toml": "workspace\n"})
    run.tree("rust/crate", files={"Cargo.toml": "__UNIT__\n"})

    result = run("example-product")

    assert result.returncode != 0
    assert "crates/example-product-app" in result.stderr
    assert not (run.product_root() / "Cargo.toml").exists()
    assert not (run.product_root() / "crates").exists()


def test_directory_unit_creates_only_the_declared_directory(run):
    run.project("example-product", languages="Shell", slug="example-product")
    run.sdd(
        rows=(("acceptance", "checks"),),
        units=(("checks", "Shell", "directory"),),
    )
    run.tree("shell", files={"tests/unit/test_the_harness_runs.sh": "exit 0\n"})

    result = run("example-product")

    product = run.product_root()
    assert result.returncode == 0, result.stderr
    assert (product / "checks").is_dir()
    assert _files_under(product / "checks") == {".gitkeep"}
