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



# --- Task 1 (behaviour 9) — the launcher substitutes its tokens and inspects nothing else --------
#
# The one line it does look for is a `binary crate` unit's library dependency line, matched exactly
# and replaced, never scanned for.
#
# It used to scan every copied file for a placeholder-shaped token it did not know and refuse the
# run. That check moved to `core/tools/test_skeleton_trees.py`, which holds the trees to the same
# rule at authoring time instead — the trees are ours, so a scan at the owner's copy time could
# only ever refuse something too late, and it could not tell a placeholder from ordinary code.
# The three cases below are what that scan kept getting wrong, and they are now what the launcher
# does with any file it does not understand: copies it, byte for byte.


def test_a_generic_type_parameter_is_copied_byte_for_byte(run):
    """Angle-bracket generics such as `Vec<String>` and `Option<T>` are ordinary code in three of
    the six languages (Rust, TypeScript and Swift), and the angle-bracketed placeholder this
    launcher started with refused both outright."""
    source = "fn f(v: Vec<String>) -> Option<T> { None }\n"
    run.project("example-product", languages="pylang", slug="examplepkg")
    run.sdd("products/thing")
    run.tree("pylang", files={"lib.rs": source})

    result = run("example-product")

    assert result.returncode == 0, result.stderr
    assert (run.product_root() / "lib.rs").read_text() == source


def test_html_markup_is_copied_byte_for_byte(run):
    """`<head>` is ordinary markup. Under the angle-bracket scan it had to be exempted by file
    extension, and that exemption then let a genuine stray token through in `.html` alone."""
    source = (
        "<!doctype html>\n<html><head><title>App</title></head>"
        "<body><script></script></body></html>\n"
    )
    run.project("example-product", languages="webby", slug="examplepkg")
    run.sdd("products/thing")
    run.tree("webby", files={"index.html": source})

    result = run("example-product")

    assert result.returncode == 0, result.stderr
    assert (run.product_root() / "index.html").read_text() == source


def test_a_typescript_generic_is_copied_byte_for_byte(run):
    source = "type LogContext = Record<string, unknown>;\n"
    run.project("example-product", languages="tslang", slug="examplepkg")
    run.sdd("products/thing")
    run.tree("tslang", files={"logger.ts": source})

    result = run("example-product")

    assert result.returncode == 0, result.stderr
    assert (run.product_root() / "logger.ts").read_text() == source


def test_a_format_string_brace_escape_is_copied_byte_for_byte(run):
    """`{{` / `}}` is the literal-brace escape in Python's `str.format` and f-strings and in
    Rust's `format!` family. While the launcher scanned for `{{…}}` a tree carrying one was
    refused at exit 1, and a tree carrying `{{project}}` inside a format string was silently
    rewritten at exit 0 — the second being a corruption the angle-bracket shape could not
    produce. The launcher no longer looks."""
    source = 'TEMPLATE = "hello {{name}} — config key {{scope}} must be quoted"\n'
    run.project("example-product", languages="pylang", slug="examplepkg")
    run.sdd("products/thing")
    run.tree("pylang", files={"fmt.py": source})

    result = run("example-product")

    assert result.returncode == 0, result.stderr
    assert (run.product_root() / "fmt.py").read_text() == source


def test_an_unknown_token_in_a_path_is_copied_as_that_path(run):
    """The path half of the same fact. A tree that carries a directory the launcher cannot
    substitute lands as that directory — which is why the rule over the trees exists, and why it
    checks paths as well as contents."""
    run.project("example-product", languages="pylang", slug="examplepkg")
    run.sdd("products/thing")
    run.tree("pylang", files={"src/{{Scope}}/main.py": "pass\n"})

    result = run("example-product")

    assert result.returncode == 0, result.stderr
    assert (run.product_root() / "src" / "{{Scope}}" / "main.py").is_file()
