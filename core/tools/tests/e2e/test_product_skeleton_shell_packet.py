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




# --- a product's shell has a unit tier, stated in the Shell pack and placed by the frame ---------

# The one command the Shell pack states for a product's unit tier, run from the product root. The
# cases below that run it run this constant, so the command proven is the command the pack states.
SHELL_UNIT_COMMAND = "bash tests/run.sh tests/unit"

_SHELL_PACK_TESTING = (
    Path(__file__).resolve().parents[3]
    / "doctrine"
    / "engineering"
    / "languages"
    / "shell"
    / "testing.md"
)

_HOST_RUN_COMMAND_ROWS = (
    "| One file's suite | "
    "`uv run --locked pytest core/launchers/<identity>/test_<identity>.py -q` |",
    "| Every shell suite | `uv run --locked pytest core/launchers/ core/tools/ -q` |",
)


def test_the_shell_pack_states_the_product_unit_tier_and_keeps_the_hosts():
    """The pack names a product's unit command, its unit folder and its layer-5 folder, and states
    that nothing but bash is needed for it. It also keeps this host's own two run-command rows."""
    text = _SHELL_PACK_TESTING.read_text()
    words = shlex.split(SHELL_UNIT_COMMAND)

    assert f"`{SHELL_UNIT_COMMAND}`" in text
    assert words[0] == "bash"
    banned = {"uv", "pytest", "bats", "shunit"}
    assert not banned & set(words), words
    assert not [word for word in words if word.startswith("python")], words
    assert "tests/unit" in words
    assert not [word for word in words if word.startswith("tests/e2e")], words
    assert "`tests/e2e/`" in text
    assert "`tests/unit/`" in text
    assert "tests/unit/tests/e2e" not in text
    assert "tests/e2e/tests/unit" not in text
    for row in _HOST_RUN_COMMAND_ROWS:
        assert row in text, row
