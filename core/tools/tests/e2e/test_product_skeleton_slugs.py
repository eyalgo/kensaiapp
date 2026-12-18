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
from test_product_skeleton_manifest import (
    _substituted_token,
)



# --- Task 1 (behaviour 6) — Package slug: supplies the substitution value ------------------------


def test_no_package_slug_dies(run):
    run.project("example-product", languages="pylang", slug=None)
    run.sdd("products/thing")
    run.tree("pylang", files={"main.py": "print(1)\n"})

    result = run("example-product")

    assert result.returncode != 0
    assert "Package slug" in result.stderr
    assert _files_under(run.product_root()) == {"docs", "docs/SDD.md"}


def test_the_no_package_slug_refusal_names_the_token_the_launcher_actually_substitutes(run):
    """This message is an f-string, and while the placeholder was `{{project}}` it printed
    `{project}` — a token the launcher neither substituted nor refused, told to an author who had
    not yet written the line the message is about. The assertion reads the token out of
    `substitute()` rather than restating it, so the message and the code cannot drift apart."""
    run.project("example-product", languages="pylang", slug=None)
    run.sdd("products/thing")
    run.tree("pylang", files={"main.py": "print(1)\n"})

    result = run("example-product")

    assert result.returncode != 0
    assert _substituted_token() in result.stderr, result.stderr


def test_package_slug_is_substituted_in_file_contents(run):
    run.happy("example-product", lang="pylang", slug="myslug")

    result = run("example-product")

    assert result.returncode == 0, result.stderr
    content = (run.product_root() / "pkg.json").read_text()
    assert content == '{"name": "myslug"}\n'


def test_package_slug_is_substituted_in_a_path_name(run):
    run.project("example-product", languages="rustish", slug="myslug")
    run.sdd("products/thing", rows=(("connect-unit", "crates/__PROJECT__"),))
    run.tree("rustish", files={"crates/__PROJECT__/Cargo.toml": 'name = "__PROJECT__"\n'})

    result = run("example-product")

    assert result.returncode == 0, result.stderr
    assert (run.product_root() / "crates" / "myslug" / "Cargo.toml").is_file()
    assert not (run.product_root() / "crates" / "__PROJECT__").exists()
