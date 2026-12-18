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
from test_product_skeleton_unit_command import (
    _one_line,
)



# --- the Shell pack's two sentences the Shell unit left stale ------------------------------------


def test_the_shell_pack_cites_a_gates_section_that_exists_and_scopes_pytest_to_this_host():
    """The vacuous-pass sentence cites the section of `shell/quality_gates.md` that refuses a suite
    that does not run, and pytest is named as the runner of this host's shell suites alone."""
    pack = _one_line(_SHELL_PACK_TESTING.read_text())
    gates = (_SHELL_PACK_TESTING.parent / "quality_gates.md").read_text()
    start = gates.index("\n## The two gates\n")
    two_gates = _one_line(gates[start : gates.index("\n## ", start + 1)])

    assert "quality_gates.md` § Suite" not in pack
    assert "the vacuous pass `quality_gates.md` § *The two gates* refuses" in pack
    assert "a suite that does not run is a failed gate" in two_gates

    assert "The one runner this file names is pytest" not in pack
    assert "The one runner of this host's own shell suites is pytest" in pack
