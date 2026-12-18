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

from test_product_skeleton_manifest import (
    _python_tree,
)



# --- Absolute 2 — it spawns no model -------------------------------------------------------
#
# Two rules and two effect checks, because the two halves of this script are not equally
# checkable. Python's process-creation surface is a closed set, so the Python half gets a real
# rule: no import and no call that could start a process, whatever it is spelled. Bash's is
# not closed — any word on a line is a command — so the bash half gets a rule over the
# constructs that detach (which is what a spawn needs) plus two runtime checks that watch for
# the effect: a PATH shim that catches a spawn by any spelling that resolves through PATH, and
# a process-group probe that catches one that outlives the run however it was invoked.


_TOOLS_DIR = Path(__file__).resolve().parents[2]
_HOUSE_PACKAGE = "kensai"


def _module_source(dotted_name: str) -> Path | None:
    path = _TOOLS_DIR.joinpath(*dotted_name.split("."))
    source = path / "__init__.py" if path.is_dir() else path.with_suffix(".py")
    return source if source.is_file() else None


def _house_imports(tree) -> set[str]:
    """The `kensai` modules `tree` imports by name."""
    names = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            names.update(alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom) and node.level == 0 and node.module:
            names.add(node.module)
            # `from package import module` runs the module as well
            names.update(
                name
                for name in (f"{node.module}.{alias.name}" for alias in node.names)
                if _module_source(name)
            )
    return {name for name in names if name.split(".")[0] == _HOUSE_PACKAGE}


def _house_modules_run_by(tree) -> dict[str, ast.Module]:
    """Every `kensai` module that importing `tree`'s imports runs: the named ones, their packages
    and whatever those import in turn."""
    pending = _house_imports(tree)
    modules = {}
    while pending:
        name = pending.pop()
        if name in modules:
            continue
        source = _module_source(name)
        assert source, f"{name} is imported and has no source under {_TOOLS_DIR}"
        modules[name] = ast.parse(source.read_text())
        pending |= _house_imports(modules[name])
        package = name.rpartition(".")[0]
        if package:
            pending.add(package)
    return modules


def _process_starts(tree) -> list[tuple[int, str]]:
    forbidden_imports = {"subprocess", "multiprocessing", "pty", "asyncio", "sh", "pexpect"}
    forbidden_builtins = {"eval", "exec", "compile", "__import__"}
    offenders = []

    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                if alias.name.split(".")[0] in forbidden_imports:
                    offenders.append((node.lineno, f"import {alias.name}"))
        elif isinstance(node, ast.ImportFrom):
            if (node.module or "").split(".")[0] in forbidden_imports:
                offenders.append((node.lineno, f"from {node.module} import ..."))
        elif isinstance(node, ast.Call):
            func = node.func
            if isinstance(func, ast.Attribute) and isinstance(func.value, ast.Name):
                qualified = f"{func.value.id}.{func.attr}"
                starts_a_process = func.value.id == "os" and (
                    func.attr.startswith(("exec", "spawn", "posix_spawn"))
                    or func.attr in {"system", "popen", "fork", "forkpty", "startfile"}
                )
                if starts_a_process or func.value.id in forbidden_imports:
                    offenders.append((node.lineno, qualified))
            elif isinstance(func, ast.Name) and func.id in forbidden_builtins:
                offenders.append((node.lineno, func.id))
    return offenders


def test_the_python_half_cannot_start_a_process_at_all():
    """A closed-set rule, not a blocklist: this is Python's entire process-creation surface,
    plus the dynamic-execution builtins that would let any of it back in unseen. It reads the
    heredoc and every house module the heredoc's imports run."""
    tree, _ = _python_tree()
    modules = _house_modules_run_by(tree)
    assert {"kensai.domain.skeleton_plan", "kensai.adapters.skeleton_sources"} <= set(modules)

    offenders = [
        (source, line, what)
        for source, module in {"the heredoc": tree, **modules}.items()
        for line, what in _process_starts(module)
    ]

    assert not offenders, (
        f"the launcher's Python can start a process: {offenders} (source, line, call). This "
        "launcher is a copier — the whole design difference from every sibling is that no model "
        "runs behind it."
    )
