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
from test_product_skeleton_javascript_packet import (
    _layer_row,
)



# --- a product's Rust and TypeScript unit tiers, stated in their packs ----------------------------

# The one command the Rust pack states for a product's unit tier, run from the product root.
RUST_UNIT_COMMAND = "cargo test --locked --workspace --lib"
_RUST_LAYERS_1_TO_3_COMMAND = "cargo test --locked -p <library-crate>"
_RUST_PACK = _SHELL_PACK_TESTING.parents[1] / "rust"


def test_the_rust_pack_states_a_unit_command_apart_from_its_wider_suite():
    """The layer-1 row alone carries the unit command, which selects every library crate's unit
    tests and nothing else. The layers-1–3 command and every other row's command stay."""
    text = (_RUST_PACK / "testing.md").read_text()
    words = shlex.split(RUST_UNIT_COMMAND)

    assert f"`{RUST_UNIT_COMMAND}`" in text
    assert f"`{_RUST_LAYERS_1_TO_3_COMMAND}`" in text
    assert {"--locked", "--workspace", "--lib"} <= set(words), words
    assert not {"-p", "--test", "--tests", "--bins", "--all-targets", "--doc"} & set(words), words

    assert _layer_row(text, 1).endswith(f"| `{RUST_UNIT_COMMAND}` |"), _layer_row(text, 1)
    other_rows = {
        2: f"{_RUST_LAYERS_1_TO_3_COMMAND} --test <area>",
        3: f"{_RUST_LAYERS_1_TO_3_COMMAND} --test <use_case>",
        5: "cargo test --locked -p <binary-crate> --test <flow>",
        6: "cargo test --locked -p <crate> --test architecture",
    }
    for layer, command in other_rows.items():
        row = _layer_row(text, layer)
        assert row.endswith(f"| `{command}` |"), row
        assert RUST_UNIT_COMMAND not in row, row

    tier_lines = [line for line in text.splitlines() if line.startswith("Tier folders:")]
    assert len(tier_lines) == 1, tier_lines
    assert "#[cfg(test)]" in tier_lines[0], tier_lines[0]
    assert "library crate" in tier_lines[0], tier_lines[0]
    assert f"`{RUST_UNIT_COMMAND}`" in tier_lines[0], tier_lines[0]


# The one command the TypeScript pack states for a product's unit tier, run from the product root.
TYPESCRIPT_UNIT_COMMAND = "pnpm exec vitest run --reporter=verbose tests/unit/"
_TYPESCRIPT_LAYERS_1_TO_4_COMMAND = "pnpm exec vitest run"
_TYPESCRIPT_E2E_COMMAND = "pnpm exec playwright test"
_TYPESCRIPT_PACK = _SHELL_PACK_TESTING.parents[1] / "typescript"


def test_the_typescript_pack_states_a_unit_command_apart_from_the_layers_1_to_4_run():
    """The layer-1 row alone carries the unit command, which runs `tests/unit/` and no other folder.
    Layers 2, 3, 4 and 6 keep the layers-1–4 run and layer 5 keeps Playwright's."""
    text = (_TYPESCRIPT_PACK / "testing.md").read_text()
    words = shlex.split(TYPESCRIPT_UNIT_COMMAND)

    assert words[:4] == ["pnpm", "exec", "vitest", "run"], words
    assert {"--reporter=verbose", "tests/unit/"} <= set(words), words
    assert [word for word in words if word.startswith("tests/")] == ["tests/unit/"], words
    assert f"`{_TYPESCRIPT_LAYERS_1_TO_4_COMMAND}`" in text

    assert _layer_row(text, 1).endswith(f"| `{TYPESCRIPT_UNIT_COMMAND}` |"), _layer_row(text, 1)
    other_rows = {
        2: _TYPESCRIPT_LAYERS_1_TO_4_COMMAND,
        3: _TYPESCRIPT_LAYERS_1_TO_4_COMMAND,
        4: _TYPESCRIPT_LAYERS_1_TO_4_COMMAND,
        5: _TYPESCRIPT_E2E_COMMAND,
        6: _TYPESCRIPT_LAYERS_1_TO_4_COMMAND,
    }
    for layer, command in other_rows.items():
        row = _layer_row(text, layer)
        assert row.endswith(f"| `{command}` |"), row

    tier_lines = [line for line in text.splitlines() if line.startswith("Tier folders:")]
    assert len(tier_lines) == 1, tier_lines
    assert "`tests/unit/`" in tier_lines[0], tier_lines[0]
    assert f"`{TYPESCRIPT_UNIT_COMMAND}`" in tier_lines[0], tier_lines[0]
