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
    run,
)



# --- executable / syntax -----------------------------------------------------------------------------


def test_launcher_is_executable():
    assert os.access(_SCRIPT, os.X_OK), f"{_SCRIPT} is not executable"


def test_launcher_syntax_is_valid_bash():
    result = subprocess.run(["bash", "-n", str(_SCRIPT)], capture_output=True, text=True)

    assert result.returncode == 0, result.stderr


def test_the_default_templates_root_is_core_templates_skeleton_templates_when_not_overridden(run):
    """No override set — proves `CORE_DIR` resolves from the script's own location (a prefix
    strip at the `/tools/kensai/` boundary, not a fixed number of parent steps), rather than the
    caller's instance root. The launcher enters the pin (Task 20) before this default is built, so the
    root it names is the pin's own `core/templates/skeleton-templates`."""
    run.project("example-product", languages="a-language-nobody-registered", slug="examplepkg")
    run.sdd("products/thing")
    env = dict(run.env)
    env.pop("LAUNCH_PRODUCT_SKELETON_TEMPLATES_ROOT", None)

    result = run("example-product", use_env=env)

    assert result.returncode != 0
    assert str(run.core_dir / "templates" / "skeleton-templates") in result.stderr
