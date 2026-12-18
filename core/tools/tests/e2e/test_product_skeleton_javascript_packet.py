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

from test_product_skeleton_shell_packet import (
    _SHELL_PACK_TESTING,
)



# --- a product's JavaScript has a unit tier, stated in the JavaScript pack ------------------------

# The two commands the JavaScript pack states for a product, run from the product root. The cases
# below that run them run these constants, so the commands proven are the commands the pack states.
JAVASCRIPT_UNIT_COMMAND = "node --test 'tests/unit/*.test.js'"
JAVASCRIPT_LAYERS_1_TO_3_COMMAND = (
    "node --test 'tests/unit/*.test.js' 'tests/integration/*.test.js' "
    "'tests/application/*.test.js'"
)
_JAVASCRIPT_E2E_COMMAND = "node --test 'tests/e2e/*.test.js'"
_JAVASCRIPT_HOST_COMMAND = "node --test '.claude/workflows/tests/*.test.js'"

_JAVASCRIPT_PACK = _SHELL_PACK_TESTING.parents[1] / "javascript"


def _layer_row(pack_text, layer):
    rows = [line for line in pack_text.splitlines() if line.startswith(f"| {layer} — ")]
    assert len(rows) == 1, (layer, rows)
    return rows[0]


def test_the_javascript_pack_states_the_product_tiers_and_keeps_the_instances():
    """The pack names a folder per layer for a product's JavaScript, the unit command and the
    layers-1–3 command, and drops the shared file. This instance keeps its own suite command."""
    text = (_JAVASCRIPT_PACK / "testing.md").read_text()
    unit_words = shlex.split(JAVASCRIPT_UNIT_COMMAND)
    all_words = shlex.split(JAVASCRIPT_LAYERS_1_TO_3_COMMAND)

    assert f"`{JAVASCRIPT_UNIT_COMMAND}`" in text
    assert f"`{JAVASCRIPT_LAYERS_1_TO_3_COMMAND}`" in text
    assert "tests/unit/*.test.js" in unit_words
    for other in ("tests/integration", "tests/application", "tests/e2e"):
        assert not [word for word in unit_words if word.startswith(other)], unit_words
    for folder in ("tests/unit", "tests/integration", "tests/application"):
        assert f"{folder}/*.test.js" in all_words
    assert not [word for word in all_words if word.startswith("tests/e2e")], all_words

    expected_rows = {
        1: ("tests/unit/", JAVASCRIPT_UNIT_COMMAND),
        2: ("tests/integration/", JAVASCRIPT_LAYERS_1_TO_3_COMMAND),
        3: ("tests/application/", JAVASCRIPT_LAYERS_1_TO_3_COMMAND),
        5: ("tests/e2e/", _JAVASCRIPT_E2E_COMMAND),
    }
    for layer, (folder, command) in expected_rows.items():
        row = _layer_row(text, layer)
        assert f"`{folder}" in row, row
        assert row.endswith(f"| `{command}` |"), row

    tier_lines = [line for line in text.splitlines() if line.startswith("Tier folders:")]
    assert len(tier_lines) == 1, tier_lines
    for folder in ("`tests/unit/`", "`tests/integration/`", "`tests/e2e/`"):
        assert folder in tier_lines[0], tier_lines[0]

    for gone in (
        "tests/<module>.test.js",
        "node --test 'tests/*.test.js'",
        "one file per module",
        "resolve to `.claude/workflows/tests/`",
    ):
        assert gone not in text, gone
    assert f"`{_JAVASCRIPT_HOST_COMMAND}`" in text
    gates = (_JAVASCRIPT_PACK / "quality_gates.md").read_text()
    assert f"| Suite | `{_JAVASCRIPT_HOST_COMMAND}` |" in gates
