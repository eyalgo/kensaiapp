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



# --- Task 1 (behaviour 4) — Product path:, comment-stripped ---------------------------------------


def test_project_card_without_product_path_is_refused(run):
    run.project("example-product", card="# example-product\n\nno binding line here\n**Behave:** none — a test card\n")

    result = run("example-product")

    assert result.returncode != 0
    assert "Product path" in result.stderr


def test_the_product_path_is_read_through_the_trailing_html_comment(run):
    (run.root / "system" / "projects" / "example-product").mkdir(parents=True)
    (run.root / "system" / "projects" / "example-product" / "project.md").write_text(
        "# example-product\n\n**Product path:** products/thing   <!-- set at scaffold -->\n**Behave:** none — a test card\n"
        "**Languages:** pylang\n**Package slug:** examplepkg\n"
    )
    run.sdd("products/thing")
    run.tree("pylang", files={"main.py": "print(1)\n"})

    result = run("example-product", "--dry-run")

    assert result.returncode == 0, result.stderr
    assert "<!--" not in result.stdout


def test_relative_product_path_resolves_under_the_instance_root(run):
    run.happy("example-product", product_path="products/thing")

    result = run("example-product", "--dry-run")

    assert result.returncode == 0, result.stderr
    assert str(run.root / "products" / "thing") in result.stdout


def test_absolute_product_path_resolves_externally(run, tmp_path_factory):
    external = tmp_path_factory.mktemp("external_product")
    run.project("example-product", product_path=str(external), languages="pylang", slug="examplepkg")
    run.sdd(str(external))
    run.tree("pylang", files={"main.py": "print(1)\n"})

    result = run("example-product", "--dry-run")

    assert result.returncode == 0, result.stderr
    assert str(external) in result.stdout


def test_tilde_product_path_expands_to_home(run):
    run.project("example-product", product_path="~/products/thing", languages="pylang", slug="examplepkg")
    run.sdd(str(run.env["HOME"] + "/products/thing"))
    run.tree("pylang", files={"main.py": "print(1)\n"})

    result = run("example-product", "--dry-run")

    assert result.returncode == 0, result.stderr
    assert str(Path(run.env["HOME"]) / "products" / "thing") in result.stdout
