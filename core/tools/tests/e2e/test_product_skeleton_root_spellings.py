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
from test_product_skeleton_binary_crates import (
    _units_table_card,
)
from test_product_skeleton import (
    run,
)



# --- code integrity: the other spellings CP-767 and CP-770 name, and CP-772 on the `.` refusal ---


@pytest.mark.parametrize(
    "languages,unit_cell,lives_in,kind,shown_unit,reason",
    [
        # The `Lives in` column drops no trailing `/`, so the part writes the cell without it.
        ("Rust", "/", "", "crate", "", "at the product root"),
        ("Rust", "./", ".", "crate", ".", "at the product root"),
        ("Rust", "app/./", "app/.", "crate", "app/.", "last segment is '.'"),
        ("Rust", "app/./.", "app/./.", "crate", "app/./.", "last segment is '.'"),
        ("TypeScript", "./.", "./.", "package", "./.", "last segment is '.'"),
    ],
    ids=[
        "crate_slash",
        "crate_dot_slash",
        "crate_app_dot_slash",
        "crate_app_dot_dot",
        "package_dot_slash_dot",
    ],
)
def test_every_spelling_of_the_root_or_a_dot_ending_cell_is_refused_and_nothing_is_written(
    run, languages, unit_cell, lives_in, kind, shown_unit, reason
):
    # CP-767: the cell is read with its leading and trailing `/` dropped, and `app/./.` ends in a
    # `.` segment as `app/.` does. CP-770 names a `package` at `./.` beside `.` and `app/.`.
    run.project("example-product", languages=languages, slug="demo")
    run.sdd(rows=(("reader", lives_in),), units=((unit_cell, languages, kind),))

    _assert_refused_with_nothing_written(run, f"unit {shown_unit!r}", f"{kind!r}", reason)


def test_a_dot_ending_unit_is_refused_under_dry_run(run):
    # CP-772: `--dry-run` refuses the `.` cell's table as the real run does, not the root's alone.
    _units_table_card(run, ("app/.", "Rust", "crate"))

    _assert_refused_with_nothing_written(
        run, "unit 'app/.'", "'crate'", "last segment is '.'", argv=("example-product", "--dry-run")
    )
