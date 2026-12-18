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



_SCRIPT = (Path(__file__).resolve().parents[2] / 'kensai/entrypoints/product-skeleton') / "launcher.sh"
_LAUNCHER_PATH = "<CORE>/tools/kensai/entrypoints/product-skeleton/launcher.sh"
_USAGE_LINE = f"usage: {_LAUNCHER_PATH} <project> [--dry-run]"


@pytest.fixture
def run(tmp_path, _session_pin):
    """`run(*cli_args, cwd=None) -> CompletedProcess`, invoking the real launcher with `tmp_path`
    standing in for the instance root. Helpers hang off the callable: `run.project(...)` writes a
    project card, `run.sdd(...)` writes a product's `docs/SDD.md` with a § 3 parts table,
    `run.tree(...)` builds a fake language tree under the env-overridden templates root, and
    `run.happy(...)` wires a minimal end-to-end-valid fixture for tests that need a clean run.
    `run.core_dir` is the session pin's own `core/` — every `<CORE>`-derived value (the templates
    root when not overridden) resolves there, since the launcher enters that pin before anything
    else reads `CORE_DIR` (Task 20)."""
    templates_root = tmp_path / "templates"
    templates_root.mkdir()
    home = tmp_path / "home"
    home.mkdir()

    env = dict(os.environ)
    env["HOME"] = str(home)
    # The pin `run.core_dir` names, handed over here: a run that also collects `core/launchers/`
    # makes a second session pin, and the ambient variable then names whichever was made last.
    env["KENSAIAPP_PIN"] = str(_session_pin.root)
    # uv keeps its cache under HOME by default, and a refusal test snapshots the whole tree; the
    # launch's Python runs through uv, so its cache stays where pytest_guardrails.py guard 7 put
    # it (empty_home.py), outside the fixture.
    env["UV_CACHE_DIR"] = os.environ["UV_CACHE_DIR"]
    env["LAUNCH_PRODUCT_SKELETON_TEMPLATES_ROOT"] = str(templates_root)

    def _run(*cli_args, cwd=None, use_env=None):
        return subprocess.run(
            [str(_SCRIPT), *cli_args],
            cwd=cwd or str(tmp_path),
            capture_output=True,
            text=True,
            env=use_env if use_env is not None else env,
        )

    def _product_root(product_path="products/thing"):
        p = Path(product_path)
        return p if p.is_absolute() else tmp_path / product_path

    def _project(
        name, product_path="products/thing", card=None, languages="pylang", slug="thing", roots=None
    ):
        project_dir = tmp_path / "system" / "projects" / name
        project_dir.mkdir(parents=True, exist_ok=True)
        if card is None:
            lines = [f"# {name}", "", f"**Product path:** {product_path}", "**Behave:** none — a test card"]
            if languages is not None:
                lines.append(f"**Languages:** {languages}")
            if roots is not None:
                lines.append(f"**Language roots:** {roots}")
            if slug is not None:
                lines.append(f"**Package slug:** {slug}")
            card = "\n".join(lines) + "\n"
        (project_dir / "project.md").write_text(card)
        return project_dir

    def _sdd(
        product_path="products/thing",
        rows=(("connect-unit", "src"),),
        no_table=False,
        no_section=False,
        units=None,
    ):
        docs = _product_root(product_path) / "docs"
        docs.mkdir(parents=True, exist_ok=True)
        if no_section:
            text = "# SDD\n\nNo § 3 at all in this document.\n"
        elif no_table:
            text = (
                "## 3. The parts, and the seams between them\n\n"
                "Prose only — no table follows.\n\n## 4. What every slice inherits\nstuff\n"
            )
        else:
            header = "| Part | Lives in | Owns | Must not own |\n|---|---|---|---|\n"
            body = "".join(f"| `{slug}` | `{lives}` | owns it | not this |\n" for slug, lives in rows)
            units_table = ""
            if units is not None:
                units_table = (
                    "**The units.**\n\n| Unit | Language | Kind |\n|---|---|---|\n"
                    + "".join(
                        f"| `{unit}` | `{language}` | `{kind}` |\n"
                        for unit, language, kind in units
                    )
                    + "\n"
                )
            text = (
                "## 3. The parts, and the seams between them\n\n**The parts.**\n\n"
                f"{header}{body}\n"
                "**The seams.**\n\n| Seam | What crosses | Owner of the contract |\n|---|---|---|\n"
                "| `connect-unit` <-> `x` | data | connect-unit |\n\n"
                f"{units_table}"
                "## 4. What every slice inherits\nstuff\n"
            )
        (docs / "SDD.md").write_text(text)
        return docs / "SDD.md"

    def _tree(lang, files=None, readme_only=False):
        lang_dir = templates_root / lang
        lang_dir.mkdir(parents=True, exist_ok=True)
        (lang_dir / "README.md").write_text(f"{lang} skeleton tree — documentation only.\n")
        if not readme_only:
            for relpath, content in (files or {}).items():
                p = lang_dir / relpath
                p.parent.mkdir(parents=True, exist_ok=True)
                p.write_text(content)

    def _happy(name="example-product", product_path="products/thing", lang="pylang", slug="examplepkg", rows=(("connect-unit", "src"),)):
        _project(name, product_path=product_path, languages=lang, slug=slug)
        _sdd(product_path, rows=rows)
        _tree(lang, files={"main.py": "print('hi')\n", "pkg.json": '{"name": "__PROJECT__"}\n'})
        return name

    _run.root = tmp_path
    _run.templates_root = templates_root
    _run.env = env
    _run.core_dir = _session_pin.core
    _run.pin_root = _session_pin.root
    _run.product_root = _product_root
    _run.project = _project
    _run.sdd = _sdd
    _run.tree = _tree
    _run.happy = _happy
    return _run


def _files_under(root: Path):
    if not root.exists():
        return set()
    return {str(p.relative_to(root)) for p in root.rglob("*")}
