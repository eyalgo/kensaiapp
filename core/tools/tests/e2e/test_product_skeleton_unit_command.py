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



# --- a unit command that runs only from the product root, as the card prompt handles it ----------

# The words a pack uses to say its unit command cannot be aimed at the product from above it.
_ONLY_FROM_THE_PRODUCT_ROOT = "runs only from the product root"
_CARD_PROMPT = (
    Path(__file__).resolve().parents[4]
    / "skills" / "interactive-product" / ".claude" / "skills" / "product-card" / "prompts"
    / "rich.md"
)


def _one_line(text):
    return " ".join(text.split())


def _unit_tier_command_section():
    assert _CARD_PROMPT.is_file(), _CARD_PROMPT
    text = _CARD_PROMPT.read_text()
    start = text.index("### `Unit-tier command:`")
    return _one_line(text[start : text.index("\n### ", start + 1)])


def test_only_the_typescript_pack_says_its_unit_command_runs_only_from_the_product_root():
    """The card prompt reads the phrase off the pack, so no other pack may carry it, and the two
    cases that leave a card's line alone keep their words."""
    packs = _SHELL_PACK_TESTING.parents[1]
    section = _unit_tier_command_section()

    typescript = _one_line((packs / "typescript" / "testing.md").read_text())
    assert typescript.count(_ONLY_FROM_THE_PRODUCT_ROOT) == 1
    others = [path for path in packs.glob("*/testing.md") if path.parent.name != "typescript"]
    named = {path.parent.name for path in others}
    assert {"python", "swift", "javascript", "shell", "rust"} <= named, named
    for path in others:
        assert _ONLY_FROM_THE_PRODUCT_ROOT not in _one_line(path.read_text()), path.parent.name

    assert "A pack that says its unit command runs only from the product root" in section
    in_instance = section[section.index("**A product inside the instance**") :]
    in_instance = in_instance[: in_instance.index("**A product in its own repository**")]
    assert f"unless the pack says its command {_ONLY_FROM_THE_PRODUCT_ROOT}" in in_instance

    assert "Leave it byte for byte" in section
    assert "the owner's to decide" in section
