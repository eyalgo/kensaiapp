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

_SCRIPT = Path(__file__).resolve().parent / "launcher.sh"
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


# --- the pin (Task 20): the launcher enters it before anything else reads CORE_DIR -------------


def test_dry_run_prints_the_pin_line(run):
    run.happy("example-product")

    result = run("example-product", "--dry-run")

    assert result.returncode == 0, result.stderr
    assert re.search(r"^Pin: .+\(inherited\)$", result.stdout, re.MULTILINE)


def test_units_table_builds_each_rust_crate_from_one_product_frame(run):
    run.project("example-product", languages="Rust", slug="example-product", roots="Rust=wrong-place")
    run.sdd(
        rows=(("reader", "crates/example-product-reader"), ("app", "crates/example-product-app")),
        units=(
            ("crates/example-product-reader", "Rust", "crate"),
            ("crates/example-product-app", "Rust", "crate"),
        ),
    )
    run.tree("rust/product", files={"Cargo.toml": '[workspace]\nmembers = ["crates/*"]\n'})
    run.tree(
        "rust/crate",
        files={"Cargo.toml": '[package]\nname = "__UNIT__"\n', "src/lib.rs": ""},
    )

    result = run("example-product")

    product = run.product_root()
    assert result.returncode == 0, result.stderr
    assert (product / "Cargo.toml").read_text() == '[workspace]\nmembers = ["crates/*"]\n'
    assert (product / "crates/example-product-reader/Cargo.toml").read_text() == (
        '[package]\nname = "example-product-reader"\n'
    )
    assert (product / "crates/example-product-app/Cargo.toml").read_text() == (
        '[package]\nname = "example-product-app"\n'
    )
    assert not (product / "wrong-place").exists()


def test_units_table_places_package_frame_at_its_unit(run):
    run.project("example-product", languages="TypeScript", slug="example-product")
    run.sdd(
        rows=(("renderer", "app-ui"),),
        units=(("app-ui", "TypeScript", "package"),),
    )
    run.tree(
        "typescript/package",
        files={"package.json": '{"name":"__UNIT__","product":"__PROJECT__"}\n'},
    )

    result = run("example-product")

    product = run.product_root()
    assert result.returncode == 0, result.stderr
    assert (product / "app-ui/package.json").read_text() == (
        '{"name":"app-ui","product":"example-product"}\n'
    )
    assert not (product / "package.json").exists()


def test_units_table_places_a_root_package_at_the_product_root(run):
    run.project("example-product", languages="TypeScript", slug="example-product")
    run.sdd(
        rows=(("renderer", ""),),
        units=(("", "TypeScript", "package"),),
    )
    run.tree("typescript/package", files={"package.json": '{"name":"__UNIT__"}\n'})

    result = run("example-product")

    assert result.returncode == 0, result.stderr
    assert (run.product_root() / "package.json").read_text() == '{"name":"example-product"}\n'


def test_a_crate_with_no_scoped_tree_takes_the_legacy_one_and_the_rest_of_the_tree_once(run):
    run.project("example-product", languages="Rust", slug="example-product")
    run.sdd(rows=(("reader", "crates/reader"),), units=(("crates/reader", "Rust", "crate"),))
    run.tree(
        "rust",
        files={
            "rustfmt.toml": "edition = 1\n",
            "crates/__PROJECT__/Cargo.toml": 'name = "__PROJECT__"\n',
        },
    )

    result = run("example-product")

    product = run.product_root()
    assert result.returncode == 0, result.stderr
    assert (product / "rustfmt.toml").read_text() == "edition = 1\n"
    assert (product / "crates/reader/Cargo.toml").read_text() == 'name = "reader"\n'
    assert sorted(path.name for path in (product / "crates").iterdir()) == ["reader"]


# --- a built frame is left whole ------------------------------------------------------------------
#   Measured 2026-10-14 on a built product: the per-file guard placed `src/main.rs` beside a
#   library crate's `src/lib.rs`, turning the crate into a binary and failing the build. A frame is
#   placed whole or not at all.


def _built_rust_product(run):
    run.project("example-product", languages="Rust", slug="example-product")
    run.sdd(rows=(("reader", "crates/reader"),), units=(("crates/reader", "Rust", "crate"),))
    run.tree("rust/product", files={"Cargo.toml": "[workspace]\n", "rustfmt.toml": "edition = 1\n"})
    run.tree(
        "rust/crate",
        files={
            "Cargo.toml": "[package]\n",
            "src/lib.rs": "",
            "src/main.rs": "fn main() {}\n",
            "src/error.rs": "",
        },
    )
    product = run.product_root()
    (product / "crates/reader/src").mkdir(parents=True)
    (product / "Cargo.toml").write_text("[workspace] # mine\n")
    (product / "crates/reader/Cargo.toml").write_text("[package] # mine\n")
    (product / "crates/reader/src/lib.rs").write_text("pub fn mine() {}\n")
    return product


def test_a_unit_that_already_holds_its_frames_files_gets_none_of_the_rest(run):
    product = _built_rust_product(run)

    result = run("example-product")

    assert result.returncode == 0, result.stderr
    assert not (product / "crates/reader/src/main.rs").exists()
    assert not (product / "crates/reader/src/error.rs").exists()
    assert not (product / "rustfmt.toml").exists()
    assert (product / "crates/reader/src/lib.rs").read_text() == "pub fn mine() {}\n"
    assert "already built" in result.stdout


def test_a_built_product_dry_runs_with_nothing_to_create(run):
    """product-card reads this dry run to decide whether to place anything at all."""
    _built_rust_product(run)

    result = run("example-product", "--dry-run")

    assert result.returncode == 0, result.stderr
    assert "  file: " not in result.stdout
    assert "  dir: " not in result.stdout
    assert "already built (skip): crates/reader" in result.stdout


def test_a_new_unit_beside_a_built_one_still_gets_its_frame(run):
    product = _built_rust_product(run)
    run.sdd(
        rows=(("reader", "crates/reader"), ("app", "crates/app")),
        units=(("crates/reader", "Rust", "crate"), ("crates/app", "Rust", "crate")),
    )

    result = run("example-product")

    assert result.returncode == 0, result.stderr
    assert (product / "crates/app/src/main.rs").is_file()
    assert not (product / "crates/reader/src/main.rs").exists()


def test_a_language_root_that_already_holds_its_frames_files_gets_none_of_the_rest(run):
    """The pre-units path: a language tree is one frame, at its root."""
    run.project("example-product", languages="pylang", slug="examplepkg")
    run.sdd("products/thing", rows=(("connect-unit", "src"),))
    run.tree("pylang", files={"main.py": "print(1)\n", "errors.py": "", "pkg.json": "{}\n"})
    product = run.product_root()
    (product / "main.py").write_text("print('mine')\n")

    result = run("example-product")

    assert result.returncode == 0, result.stderr
    assert not (product / "errors.py").exists()
    assert not (product / "pkg.json").exists()
    assert (product / "main.py").read_text() == "print('mine')\n"


def test_a_built_frames_ignore_entries_still_reach_the_products_gitignore(run):
    run.project("example-product", languages="pylang", slug="examplepkg", roots="pylang=app")
    run.sdd("products/thing", rows=(("connect-unit", "src"),))
    run.tree("pylang", files={"main.py": "print(1)\n", ".gitignore": "/dist\n"})
    product = run.product_root()
    (product / "app").mkdir(parents=True)
    (product / "app" / "main.py").write_text("print('mine')\n")

    result = run("example-product")

    assert result.returncode == 0, result.stderr
    assert "pylang frame at app: already built (app/main.py is there)" in result.stdout
    assert "/app/dist\n" in (product / ".gitignore").read_text()


def test_a_built_language_root_dry_runs_with_no_file_of_its_frame(run):
    run.project("example-product", languages="pylang", slug="examplepkg")
    run.sdd("products/thing", rows=(("connect-unit", "src"),))
    run.tree("pylang", files={"main.py": "print(1)\n", "errors.py": ""})
    product = run.product_root()
    (product / "src" / "connect-unit").mkdir(parents=True)
    (product / "src" / "connect-unit" / "mine.py").write_text("")
    (product / "main.py").write_text("print('mine')\n")

    result = run("example-product", "--dry-run")

    assert result.returncode == 0, result.stderr
    assert "  file: " not in result.stdout
    assert "  dir: " not in result.stdout
    assert "already built (skip): ." in result.stdout


def test_a_shared_gitkeep_does_not_make_a_new_languages_frame_look_built(run):
    """Python, JavaScript and TypeScript all ship `tests/e2e/.gitkeep`. A product with one of them at
    the root that adds another must still get the new language's frame."""
    run.project("example-product", languages="pylang, jslang", slug="examplepkg")
    run.sdd("products/thing", rows=(("connect-unit", "src"),))
    run.tree("pylang", files={"main.py": "print(1)\n", "tests/e2e/.gitkeep": ""})
    run.tree("jslang", files={"main.js": "1\n", "tests/e2e/.gitkeep": ""})
    product = run.product_root()
    (product / "tests" / "e2e").mkdir(parents=True)
    (product / "tests" / "e2e" / ".gitkeep").write_text("")
    (product / "main.py").write_text("print('mine')\n")

    result = run("example-product")

    assert result.returncode == 0, result.stderr
    assert (product / "main.js").is_file()
    assert (product / "main.py").read_text() == "print('mine')\n"


def test_units_table_refuses_when_a_lives_in_value_has_no_unit(run):
    run.project("example-product", languages="Rust", slug="example-product")
    run.sdd(
        rows=(("reader", "crates/example-product-reader"), ("app", "crates/example-product-app")),
        units=(("crates/example-product-reader", "Rust", "crate"),),
    )
    run.tree("rust/product", files={"Cargo.toml": "workspace\n"})
    run.tree("rust/crate", files={"Cargo.toml": "__UNIT__\n"})

    result = run("example-product")

    assert result.returncode != 0
    assert "crates/example-product-app" in result.stderr
    assert not (run.product_root() / "Cargo.toml").exists()
    assert not (run.product_root() / "crates").exists()


def test_directory_unit_creates_only_the_declared_directory(run):
    run.project("example-product", languages="Shell", slug="example-product")
    run.sdd(
        rows=(("acceptance", "checks"),),
        units=(("checks", "Shell", "directory"),),
    )
    run.tree("shell", files={"tests/unit/test_the_harness_runs.sh": "exit 0\n"})

    result = run("example-product")

    product = run.product_root()
    assert result.returncode == 0, result.stderr
    assert (product / "checks").is_dir()
    assert _files_under(product / "checks") == {".gitkeep"}


# --- Task 1 (behaviour 1) — the argument contract -----------------------------------------------


def test_no_args_dies_naming_the_project_as_required(run):
    result = run()

    assert result.returncode != 0
    assert "is required" in result.stderr


def test_no_args_dies_with_the_usage_line(run):
    result = run()

    assert result.returncode != 0
    assert _USAGE_LINE in result.stderr


def test_a_copy_with_no_core_above_it_refuses_before_writing(run, tmp_path):
    orphan = tmp_path / "orphan" / "product-skeleton"
    orphan.mkdir(parents=True)
    script = orphan / "launcher.sh"
    script.write_bytes(_SCRIPT.read_bytes())
    script.chmod(0o755)
    run.happy("example-product")
    before = _snapshot(tmp_path)

    result = subprocess.run(
        [str(script), "example-product"],
        cwd=str(tmp_path),
        capture_output=True,
        text=True,
        env=run.env,
    )

    assert result.returncode == 1
    assert result.stderr == (
        f"product-skeleton: no /tools/kensai/ ancestor above {orphan} — refusing to guess <CORE>\n"
    )
    assert _snapshot(tmp_path) == before


def test_instance_root_override_is_honoured(run, tmp_path_factory):
    elsewhere = tmp_path_factory.mktemp("elsewhere")
    run.happy("example-product")

    result = run("--instance-root", str(run.root), "example-product", "--dry-run", cwd=str(elsewhere))

    assert result.returncode == 0, result.stderr
    assert "example-product" in result.stdout


def test_more_than_one_positional_is_refused(run):
    run.happy("example-product")

    result = run("example-product", "other")

    assert result.returncode != 0
    assert _files_under(run.product_root()) == {"docs", "docs/SDD.md"}


def test_trailing_prose_after_the_project_is_refused_rather_than_ignored(run):
    run.happy("example-product")

    result = run("example-product", "and", "also", "summarise", "the", "previous", "round")

    assert result.returncode != 0


def test_unknown_flag_is_refused(run):
    run.happy("example-product")

    result = run("example-product", "--nonsense")

    assert result.returncode != 0


# --- Task 1 (behaviour 2) — a path is refused, not accepted -------------------------------------


def test_a_positional_with_a_slash_is_refused(run):
    result = run("system/projects/example-product")

    assert result.returncode != 0
    assert "looks like a path" in result.stderr
    assert "project name" in result.stderr.lower()


def test_a_positional_starting_with_a_dot_is_refused(run):
    result = run("./example-product")

    assert result.returncode != 0
    assert "looks like a path" in result.stderr


def test_a_path_shaped_positional_is_refused_even_when_it_points_at_a_real_project(run):
    """Behaviour 2 is a SHAPE rule: it never consults the filesystem, so a caller typing the card's
    own directory is refused for the shape, not for what is or is not there."""
    run.happy("example-product")

    result = run("system/projects/example-product")

    assert result.returncode != 0
    assert "looks like a path" in result.stderr


def test_a_bare_project_name_is_not_refused_as_a_path(run):
    run.project("example-product")

    result = run("example-product")

    assert "looks like a path" not in result.stderr


# --- Task 1 (behaviour 3) — the project must resolve ---------------------------------------------


def test_unknown_project_dies_naming_the_address_it_looked_at(run):
    result = run("nope")

    assert result.returncode != 0
    assert "system/projects/nope/project.md" in result.stderr


# --- Task 1 (behaviour 4) — Product path:, comment-stripped ---------------------------------------


def test_project_card_without_product_path_is_refused(run):
    run.project("example-product", card="# example-product\n\nno binding line here\n**Behave:** none — a test card\n")

    result = run("example-product")

    assert result.returncode != 0
    assert "Product path" in result.stderr


def test_the_product_path_is_read_through_the_trailing_html_comment(run):
    (run.root / "system" / "projects" / "example-product").mkdir(parents=True)
    (run.root / "system" / "projects" / "example-product" / "project.md").write_text(
        "# example-product\n\n**Product path:** products/thing   <!-- set at scaffold -->\n**Behave:** none — a test card\n"
        "**Languages:** pylang\n**Package slug:** examplepkg\n"
    )
    run.sdd("products/thing")
    run.tree("pylang", files={"main.py": "print(1)\n"})

    result = run("example-product", "--dry-run")

    assert result.returncode == 0, result.stderr
    assert "<!--" not in result.stdout


def test_relative_product_path_resolves_under_the_instance_root(run):
    run.happy("example-product", product_path="products/thing")

    result = run("example-product", "--dry-run")

    assert result.returncode == 0, result.stderr
    assert str(run.root / "products" / "thing") in result.stdout


def test_absolute_product_path_resolves_externally(run, tmp_path_factory):
    external = tmp_path_factory.mktemp("external_product")
    run.project("example-product", product_path=str(external), languages="pylang", slug="examplepkg")
    run.sdd(str(external))
    run.tree("pylang", files={"main.py": "print(1)\n"})

    result = run("example-product", "--dry-run")

    assert result.returncode == 0, result.stderr
    assert str(external) in result.stdout


def test_tilde_product_path_expands_to_home(run):
    run.project("example-product", product_path="~/products/thing", languages="pylang", slug="examplepkg")
    run.sdd(str(run.env["HOME"] + "/products/thing"))
    run.tree("pylang", files={"main.py": "print(1)\n"})

    result = run("example-product", "--dry-run")

    assert result.returncode == 0, result.stderr
    assert str(Path(run.env["HOME"]) / "products" / "thing") in result.stdout


# --- Task 1 (behaviour 5) — the three refusals fire before anything is written -------------------


def test_no_languages_line_dies_naming_the_file_and_what_is_missing(run):
    run.project("example-product", languages=None)
    run.sdd("products/thing")

    result = run("example-product")

    assert result.returncode != 0
    assert "project.md" in result.stderr
    assert "Languages" in result.stderr
    assert _files_under(run.product_root()) == {"docs", "docs/SDD.md"}


def test_sdd_with_no_section_3_dies(run):
    run.project("example-product", languages="pylang")
    run.sdd("products/thing", no_section=True)

    result = run("example-product")

    assert result.returncode != 0
    assert "SDD.md" in result.stderr


def test_a_lives_in_cell_that_is_not_a_bare_path_is_refused(run):
    """A settled § 3 on disk carries ``app-core`, behind the **Sync port**` in a Lives in cell —
    prose, backticks and bold, in a column a tool joins to a slug to make a directory. Taken at
    face value it creates a directory of that name, punctuation and all, at exit 0. The template
    now fixes the cell as a bare path; this is the launcher half of that."""
    run.project("example-product", languages="pylang", slug="examplepkg")
    run.sdd("products/thing", rows=(("sync-reader", "`core`, behind the **Sync port**"),))

    result = run("example-product")

    assert result.returncode != 0
    assert "Lives in" in result.stderr
    assert _files_under(run.product_root()) == {"docs", "docs/SDD.md"}


def test_a_lives_in_cell_escaping_the_product_root_is_refused(run):
    """`../..` in a Lives in cell wrote a directory outside the product at exit 0. The cell is
    joined to the product path, so anything that climbs out of it reaches the rest of the disk."""
    run.project("example-product", languages="pylang", slug="examplepkg")
    run.sdd("products/thing", rows=(("escapee", "../../elsewhere"),))

    result = run("example-product")

    assert result.returncode != 0
    assert "Lives in" in result.stderr
    assert _files_under(run.product_root()) == {"docs", "docs/SDD.md"}


def test_an_unfilled_template_parts_table_is_refused_rather_than_taken_literally(run):
    """`sdd_template.md`'s own placeholder row is a well-formed table row, so it parses. Taken at
    face value it makes a directory literally named `<slug>` inside one named after the whole
    guidance sentence — a skeleton nobody asked for, on a product whose § 3 was never written.
    An angle-bracketed cell is the template speaking, not the design."""
    run.project("example-product", languages="pylang", slug="examplepkg")
    run.sdd("products/thing", rows=(("<slug>", "<the module, package or crate this part belongs to>"),))

    result = run("example-product")

    assert result.returncode != 0
    assert "SDD.md" in result.stderr
    assert "<slug>" in result.stderr
    assert _files_under(run.product_root()) == {"docs", "docs/SDD.md"}


def test_a_part_slug_that_is_not_a_bare_kebab_case_slug_is_refused(run):
    """The `Part` column is whitelisted exactly as `Lives in` is, and for the same reason: the
    cell becomes a real directory name. `sdd_template.md` § 3 states the shape — "Lowercase letters
    and digits, single hyphens between them, and nothing else" — and names the positional label
    (`P-1`, `C-3`) as the thing a document reaches for on its own. A settled § 3 on disk is written
    in exactly that shape today."""
    run.happy("example-product", rows=(("P-1", "src"),))

    result = run("example-product")

    assert result.returncode != 0
    assert "P-1" in result.stderr
    assert "Part" in result.stderr
    assert _files_under(run.product_root()) == {"docs", "docs/SDD.md"}


def test_a_part_slug_with_a_space_in_it_is_refused(run):
    """A blacklist keyed on the template's `<...>` row let every other malformed cell through —
    a slug with a space became a directory with a space in its name at exit 0."""
    run.happy("example-product", rows=(("the connect unit", "src"),))

    result = run("example-product")

    assert result.returncode != 0
    assert "the connect unit" in result.stderr
    assert _files_under(run.product_root()) == {"docs", "docs/SDD.md"}


def test_a_partly_filled_placeholder_slug_is_refused_as_a_placeholder_not_as_a_malformed_slug(run):
    """The old blacklist matched a cell that *fullmatched* `<...>`, so `<slug>` was caught and
    `<slug>-unit` became a real directory of that name. Both are refused now, and the one that
    is still the template speaking says so — "you have not filled in the template" is a
    different problem, fixed in a different place, from "your slug is malformed"."""
    run.happy("example-product", rows=(("<slug>-unit", "src"),))

    result = run("example-product")

    assert result.returncode != 0
    assert "still carries the template's placeholder rows" in result.stderr
    assert "<slug>-unit" in result.stderr
    assert _files_under(run.product_root()) == {"docs", "docs/SDD.md"}


def test_a_part_slug_carrying_the_substitution_token_is_refused(run):
    """`Lives in` is checked on the SUBSTITUTED value because a module path may legitimately be
    named after the package. The slug may not, and the launcher proves it: the part directory is
    built from the RAW slug (`launcher.sh`'s `rel_dir = f"{lives_sub}/{slug}"`), so a token there
    would become a directory literally named `__PROJECT__-core`. The whitelist refuses it."""
    run.happy("example-product", rows=(("__PROJECT__-core", "src"),))

    result = run("example-product")

    assert result.returncode != 0
    assert _files_under(run.product_root()) == {"docs", "docs/SDD.md"}


def test_the_slugs_a_real_settled_sdd_carries_all_pass_the_whitelist(run):
    """Checked against the shape classes a settled § 3 actually carries, not against the template's
    own examples: a bare word, a two-segment name, a three-segment one, a two-character first
    segment, a digit-bearing slug, and a single character. Every class below was read off a real
    settled § 3 before being written here as a neutral name — the shape is what the whitelist sees,
    and it is all the shape that was ever load-bearing (`writing_bar.md` rule 2). `oauth2-client` is
    the one the template's prose admits by omission: kebab-case says nothing against a digit, and
    refusing it would be a shape stricter than the contract states. All create their
    directories."""
    real = (
        "io-reader", "feed-reader", "poller", "tree-model", "local-state",
        "template-renderer", "rpc-surface", "views", "end-to-end-harness",
        "oauth2-client", "s3", "a",
    )
    run.happy("example-product", rows=tuple((slug, "src") for slug in real))

    result = run("example-product")

    assert result.returncode == 0, result.stderr
    for slug in real:
        assert (run.product_root() / "src" / slug).is_dir(), slug


def test_sdd_section_3_with_no_table_dies_naming_the_file(run):
    run.project("example-product", languages="pylang")
    run.sdd("products/thing", no_table=True)

    result = run("example-product")

    assert result.returncode != 0
    assert "SDD.md" in result.stderr
    assert "parts table" in result.stderr
    assert _files_under(run.product_root()) == {"docs", "docs/SDD.md"}


def test_nothing_is_created_for_any_of_the_three_refusals_even_under_a_language_that_would_have_worked(run):
    """The three refusals fire before the per-language loop ever runs — a card whose Languages:
    would otherwise resolve cleanly still creates nothing when the SDD path is a directory."""
    _fix_sdd_is_a_directory(run)

    result = run("example-product")

    assert result.returncode != 0
    assert _files_under(run.product_root()) == {"docs", "docs/SDD.md"}


# --- Task 1 (behaviour 6) — Package slug: supplies the substitution value ------------------------


def test_no_package_slug_dies(run):
    run.project("example-product", languages="pylang", slug=None)
    run.sdd("products/thing")
    run.tree("pylang", files={"main.py": "print(1)\n"})

    result = run("example-product")

    assert result.returncode != 0
    assert "Package slug" in result.stderr
    assert _files_under(run.product_root()) == {"docs", "docs/SDD.md"}


def test_the_no_package_slug_refusal_names_the_token_the_launcher_actually_substitutes(run):
    """This message is an f-string, and while the placeholder was `{{project}}` it printed
    `{project}` — a token the launcher neither substituted nor refused, told to an author who had
    not yet written the line the message is about. The assertion reads the token out of
    `substitute()` rather than restating it, so the message and the code cannot drift apart."""
    run.project("example-product", languages="pylang", slug=None)
    run.sdd("products/thing")
    run.tree("pylang", files={"main.py": "print(1)\n"})

    result = run("example-product")

    assert result.returncode != 0
    assert _substituted_token() in result.stderr, result.stderr


def test_package_slug_is_substituted_in_file_contents(run):
    run.happy("example-product", lang="pylang", slug="myslug")

    result = run("example-product")

    assert result.returncode == 0, result.stderr
    content = (run.product_root() / "pkg.json").read_text()
    assert content == '{"name": "myslug"}\n'


def test_package_slug_is_substituted_in_a_path_name(run):
    run.project("example-product", languages="rustish", slug="myslug")
    run.sdd("products/thing", rows=(("connect-unit", "crates/__PROJECT__"),))
    run.tree("rustish", files={"crates/__PROJECT__/Cargo.toml": 'name = "__PROJECT__"\n'})

    result = run("example-product")

    assert result.returncode == 0, result.stderr
    assert (run.product_root() / "crates" / "myslug" / "Cargo.toml").is_file()
    assert not (run.product_root() / "crates" / "__PROJECT__").exists()


# --- Task 1 (behaviour 7) — one tree per declared language, three outcomes -----------------------


def test_a_language_with_a_real_tree_is_copied(run):
    run.happy("example-product", lang="pylang")

    result = run("example-product")

    assert result.returncode == 0, result.stderr
    assert (run.product_root() / "main.py").is_file()
    assert (run.product_root() / "pkg.json").is_file()


def test_a_readme_only_language_is_skipped_and_reported_and_the_run_continues(run):
    run.project("example-product", languages="shellish, pylang", slug="examplepkg")
    run.sdd("products/thing")
    run.tree("shellish", readme_only=True)
    run.tree("pylang", files={"main.py": "print(1)\n"})

    result = run("example-product")

    assert result.returncode == 0, result.stderr
    assert "shellish" in result.stdout
    assert "skipped" in result.stdout
    assert (run.product_root() / "main.py").is_file()
    assert not (run.product_root() / "README.md").exists()


def test_a_language_with_no_folder_at_all_is_fatal_naming_the_language_and_the_folder(run):
    run.project("example-product", languages="ghostlang", slug="examplepkg")
    run.sdd("products/thing")

    result = run("example-product")

    assert result.returncode != 0
    assert "ghostlang" in result.stderr
    assert str(run.templates_root / "ghostlang") in result.stderr
    assert _files_under(run.product_root()) == {"docs", "docs/SDD.md"}


def test_a_card_spelling_resolves_the_real_tree_lowercased(run):
    """The one case on this machine that can tell the case-fold from its absence.

    The volume is case-insensitive, so `<root>/Rust` and `<root>/rust` open the same directory
    whichever the code asks for and no placed file distinguishes them. What does distinguish them
    is the path the launcher says it looked for, which the refusal prints verbatim. Run against the
    pin's real templates root — the launcher enters the pin (Task 20) before this default is
    resolved, so what "real" means here is the pin's copy of the six trees, all lowercase, which
    is the string under test."""
    run.project("example-product", languages="Ghostlang", slug="examplepkg")
    run.sdd("products/thing")
    env = dict(run.env)
    env.pop("LAUNCH_PRODUCT_SKELETON_TEMPLATES_ROOT", None)

    result = run("example-product", use_env=env)

    assert result.returncode != 0
    assert "Ghostlang" in result.stderr, "the refusal must name the spelling the card used"
    assert str(run.core_dir / "templates" / "skeleton-templates" / "ghostlang") in result.stderr, (
        "the refusal must name the path actually looked for, and the lookup lowercases: the trees "
        "on disk are javascript, python, rust, shell, swift and typescript, while a card spells the "
        "language the way English does"
    )


def test_a_real_card_spelling_copies_the_real_tree(run):
    """The positive half, and the gap it closes: every other language case in this file runs
    against a fixture root of invented lowercase names — pylang, rustish, tslang, shellish, webby —
    so nothing here has ever asked a real tree for a real card's spelling. Dry run, because the
    product under tmp_path is not a git repo and the resolution is what is under test."""
    run.project("example-product", languages="Rust", slug="examplepkg")
    run.sdd("products/thing")
    env = dict(run.env)
    env.pop("LAUNCH_PRODUCT_SKELETON_TEMPLATES_ROOT", None)

    result = run("example-product", "--dry-run", use_env=env)

    assert result.returncode == 0, result.stderr
    for placed in ("Cargo.toml", "rustfmt.toml", "rust-toolchain.toml"):
        assert f"file: {placed}" in result.stdout, result.stdout


def test_a_real_swift_package_unit_places_the_real_tree_at_its_unit(run):
    """The Swift tree has no `package/` subtree, so a `package` unit resolves to the whole
    language tree and lands at the unit's path, with the token becoming the unit's name. Its two
    `.swiftpm` ignore entries are anchored by the slash in their middle, and the launcher re-anchors
    them under the unit; `/.build` was already rooted in the generated file, so it proves nothing on its own."""
    run.project("example-product", languages="Swift", slug="examplepkg")
    run.sdd(rows=(("shell", "app-mac"),), units=(("app-mac", "Swift", "package"),))
    env = dict(run.env)
    env.pop("LAUNCH_PRODUCT_SKELETON_TEMPLATES_ROOT", None)

    result = run("example-product", use_env=env)

    assert result.returncode == 0, result.stderr
    product = run.product_root()
    for placed in ("Package.swift", ".swift-format", "Sources/Core/CoreError.swift"):
        assert (product / "app-mac" / placed).is_file(), placed
    assert 'name: "app-mac"' in (product / "app-mac/Package.swift").read_text()
    ignore = (product / ".gitignore").read_text().splitlines()
    for entry in (
        "/app-mac/.build",
        "/app-mac/.swiftpm/configuration/registries.json",
        "/app-mac/.swiftpm/xcode/package.xcworkspace/contents.xcworkspacedata",
    ):
        assert entry in ignore, ignore


def test_multiple_languages_some_copied_some_skipped(run):
    run.project("example-product", languages="shellish, pylang, tslang", slug="examplepkg")
    run.sdd("products/thing")
    run.tree("shellish", readme_only=True)
    run.tree("pylang", files={"main.py": "print(1)\n"})
    run.tree("tslang", files={"main.ts": "export {};\n"})

    result = run("example-product")

    assert result.returncode == 0, result.stderr
    assert (run.product_root() / "main.py").is_file()
    assert (run.product_root() / "main.ts").is_file()
    assert "shellish" in result.stdout and "skipped" in result.stdout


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


# --- Task 1 (behaviour 10) — a tree's own README.md is never copied -------------------------------


def test_a_trees_own_readme_is_never_copied(run):
    run.happy("example-product", lang="pylang")

    result = run("example-product")

    assert result.returncode == 0, result.stderr
    assert not (run.product_root() / "README.md").exists()


# --- Task 1 (behaviour 11) — one directory per part, from the SDD's parts table -------------------


def test_parts_table_rows_become_directories_holding_only_a_gitkeep(run):
    run.project("example-product", languages="pylang", slug="examplepkg")
    run.sdd(
        "products/thing",
        rows=(("connect-unit", "src"), ("store-unit", "src/store")),
    )
    run.tree("pylang", files={"main.py": "print(1)\n"})

    result = run("example-product")

    assert result.returncode == 0, result.stderr
    connect = run.product_root() / "src" / "connect-unit"
    store = run.product_root() / "src" / "store" / "store-unit"
    # A part carries nothing but the marker — the code that fills it does not exist yet — and the
    # marker is what lets git hold the directory at all.
    assert [p.name for p in connect.iterdir()] == [".gitkeep"]
    assert [p.name for p in store.iterdir()] == [".gitkeep"]
    assert (connect / ".gitkeep").read_text() == ""


def test_a_part_directory_survives_a_commit(run):
    """The defect this marker exists for, proven against git rather than against the filesystem:
    the first two live runs created 21 part directories and git could see one of them."""
    run.project("example-product", languages="pylang", slug="examplepkg")
    run.sdd("products/thing", rows=(("connect-unit", "src"),))
    run.tree("pylang", files={"main.py": "print(1)\n"})

    assert run("example-product").returncode == 0

    product = run.product_root()
    for args in (["init"], ["add", "-A"]):
        assert subprocess.run(["git", *args], cwd=product, capture_output=True).returncode == 0
    tracked = subprocess.run(
        ["git", "ls-files"], cwd=product, capture_output=True, text=True
    ).stdout.split()

    assert "src/connect-unit/.gitkeep" in tracked


def test_a_part_directory_that_already_holds_content_gets_no_marker(run):
    run.project("example-product", languages="pylang", slug="examplepkg")
    run.sdd("products/thing", rows=(("connect-unit", "src"),))
    run.tree("pylang", files={"main.py": "print(1)\n"})
    part = run.product_root() / "src" / "connect-unit"
    part.mkdir(parents=True)
    (part / "keepme.txt").write_text("mine\n")

    result = run("example-product")

    assert result.returncode == 0, result.stderr
    assert not (part / ".gitkeep").exists()


def test_an_existing_but_empty_part_directory_gains_the_marker(run):
    """A product whose skeleton predates this behaviour is repaired by re-running, not by hand."""
    run.project("example-product", languages="pylang", slug="examplepkg")
    run.sdd("products/thing", rows=(("connect-unit", "src"),))
    run.tree("pylang", files={"main.py": "print(1)\n"})
    (run.product_root() / "src" / "connect-unit").mkdir(parents=True)

    result = run("example-product")

    assert result.returncode == 0, result.stderr
    assert (run.product_root() / "src" / "connect-unit" / ".gitkeep").is_file()


def test_a_part_directory_a_tree_writes_into_gets_no_marker(run):
    """The tree's own file is what git will hold, so a second marker beside it is noise."""
    run.project("example-product", languages="pylang", slug="examplepkg")
    run.sdd("products/thing", rows=(("connect-unit", "src"),))
    run.tree("pylang", files={"src/connect-unit/main.py": "print(1)\n"})

    result = run("example-product")

    assert result.returncode == 0, result.stderr
    part = run.product_root() / "src" / "connect-unit"
    assert (part / "main.py").is_file()
    assert not (part / ".gitkeep").exists()


def test_the_marker_is_listed_under_dry_run_and_written_by_neither_mode_twice(run):
    run.project("example-product", languages="pylang", slug="examplepkg")
    run.sdd("products/thing", rows=(("connect-unit", "src"),))
    run.tree("pylang", files={"main.py": "print(1)\n"})

    planned = run("example-product", "--dry-run")
    assert planned.returncode == 0, planned.stderr
    assert "file: src/connect-unit/.gitkeep" in planned.stdout
    assert not run.product_root().exists() or not (
        run.product_root() / "src" / "connect-unit"
    ).exists()

    assert run("example-product").returncode == 0
    again = run("example-product", "--dry-run")

    assert again.returncode == 0, again.stderr
    assert "would create:\n" in again.stdout or "DRY RUN" in again.stdout
    assert "  file: " not in again.stdout
    assert "  dir: " not in again.stdout


def test_a_part_directory_nests_inside_a_location_the_copied_tree_already_established(run):
    run.project("example-product", languages="rustish", slug="myslug")
    run.sdd("products/thing", rows=(("connect-unit", "crates/__PROJECT__"),))
    run.tree("rustish", files={"crates/__PROJECT__/Cargo.toml": 'name = "__PROJECT__"\n'})

    result = run("example-product")

    assert result.returncode == 0, result.stderr
    part_dir = run.product_root() / "crates" / "myslug" / "connect-unit"
    assert part_dir.is_dir()
    assert (run.product_root() / "crates" / "myslug" / "Cargo.toml").is_file()


# --- Task 1 (behaviour 12) — it never overwrites ---------------------------------------------------


def test_an_existing_file_is_not_overwritten_and_is_reported(run):
    run.happy("example-product", lang="pylang")
    run.product_root().mkdir(parents=True, exist_ok=True)
    (run.product_root() / "pkg.json").write_text('{"name": "already-here"}\n')

    result = run("example-product")

    assert result.returncode == 0, result.stderr
    assert (run.product_root() / "pkg.json").read_text() == '{"name": "already-here"}\n'
    assert "pkg.json" in result.stdout
    assert "already exists" in result.stdout


def test_an_existing_part_directory_is_not_disturbed_and_is_reported(run):
    run.project("example-product", languages="pylang", slug="examplepkg")
    run.sdd("products/thing", rows=(("connect-unit", "src"),))
    run.tree("pylang", files={"main.py": "print(1)\n"})
    (run.product_root() / "src" / "connect-unit").mkdir(parents=True)
    (run.product_root() / "src" / "connect-unit" / "keepme.txt").write_text("mine\n")

    result = run("example-product")

    assert result.returncode == 0, result.stderr
    assert (run.product_root() / "src" / "connect-unit" / "keepme.txt").is_file()
    assert "src/connect-unit" in result.stdout
    assert "already exists" in result.stdout


def test_rerunning_on_a_product_that_already_has_its_skeleton_is_safe(run):
    run.happy("example-product", lang="pylang")

    first = run("example-product")
    second = run("example-product")

    assert first.returncode == 0, first.stderr
    assert second.returncode == 0, second.stderr
    assert "already exists" in second.stdout


def test_a_second_trees_colliding_file_never_overwrites_the_first_trees(run):
    """Behaviour 12 states the invariant absolutely — *it never overwrites*. Two declared languages
    claiming the same product-root path is the ordinary multi-language case, not a defect. The first
    language declared on the card wins; the launcher must not silently replace what it has just
    written. (`.gitignore` is the one path this does not govern — see the combining section below,
    which is a deliberate exception rather than a hole in this invariant.)"""
    run.project("example-product", languages="jslang, rustish", slug="examplepkg")
    run.sdd("products/thing")
    run.tree("jslang", files={"shared.cfg": "from-js\n"})
    run.tree("rustish", files={"shared.cfg": "from-rust\n"})

    result = run("example-product")

    assert result.returncode == 0, result.stderr
    assert (run.product_root() / "shared.cfg").read_text() == "from-js\n"


def test_a_second_trees_colliding_file_is_reported_rather_than_dropped_in_silence(run):
    """Behaviour 12's second half — the launcher *must say what it skipped*. A file a later tree
    could not place is exactly that, so it is reported the same way an already-present one is."""
    run.project("example-product", languages="jslang, rustish", slug="examplepkg")
    run.sdd("products/thing")
    run.tree("jslang", files={"shared.cfg": "from-js\n"})
    run.tree("rustish", files={"shared.cfg": "from-rust\n"})

    result = run("example-product")

    assert result.returncode == 0, result.stderr
    assert "shared.cfg" in result.stdout
    assert "skipped" in result.stdout


def test_dry_run_lists_a_colliding_file_once_because_it_is_created_once(run):
    """Behaviour 13 — the listing is of what the run *would create*. One file is created, so it is
    listed once; listing it twice tells the reader two files land where one does."""
    run.project("example-product", languages="jslang, rustish", slug="examplepkg")
    run.sdd("products/thing")
    run.tree("jslang", files={"shared.cfg": "from-js\n"})
    run.tree("rustish", files={"shared.cfg": "from-rust\n"})

    result = run("example-product", "--dry-run")

    assert result.returncode == 0, result.stderr
    assert result.stdout.count("file: shared.cfg") == 1


# --- .gitignore is combined, not skipped ----------------------------------------------------------
#
# The one path where "never overwrites" would lose something the product needs. A tree's
# `.gitignore` is not a frame the product might already have its own version of — it is a list of
# what that language's toolchain generates, and a product that declares the language needs every
# entry of it whether or not it already has a file at that path. Measured 2026-09-03 on the first
# two live runs: one product gained Rust and was left with no `/target`, the other gained JavaScript
# and was left with no `node_modules/`. Both files were skipped correctly and both products were
# wrong.
#
# So `.gitignore` is combined: the product's own file is kept whole and the entries it lacks are
# appended. The owner's call, 2026-09-03.


def _gitignore(run):
    return (run.product_root() / ".gitignore").read_text()


def _write_product_gitignore(run, text):
    root = run.product_root()
    root.mkdir(parents=True, exist_ok=True)
    (root / ".gitignore").write_text(text)


def test_an_entry_the_products_own_gitignore_lacks_is_appended(run):
    run.project("example-product", languages="rustish", slug="examplepkg")
    run.sdd("products/thing")
    run.tree("rustish", files={".gitignore": "/target\n"})
    _write_product_gitignore(run, "node_modules/\n")

    result = run("example-product")

    assert result.returncode == 0, result.stderr
    assert "/target" in _gitignore(run)


def test_the_products_own_gitignore_is_kept_whole_and_first(run):
    """Appended, never rewritten: the product's file is its own and this launcher adds to the end
    of it. A reader who knows their file must still recognise it afterwards."""
    original = "# mine\nnode_modules/\n.DS_Store\n"
    run.project("example-product", languages="rustish", slug="examplepkg")
    run.sdd("products/thing")
    run.tree("rustish", files={".gitignore": "/target\n"})
    _write_product_gitignore(run, original)

    result = run("example-product")

    assert result.returncode == 0, result.stderr
    assert _gitignore(run).startswith(original)


def test_an_entry_the_product_already_has_is_not_duplicated(run):
    run.project("example-product", languages="rustish", slug="examplepkg")
    run.sdd("products/thing")
    run.tree("rustish", files={".gitignore": "/target\nnode_modules/\n"})
    _write_product_gitignore(run, "node_modules/\n")

    result = run("example-product")

    assert result.returncode == 0, result.stderr
    assert _gitignore(run).count("node_modules/") == 1


def test_every_declared_language_contributes_its_missing_entries(run):
    """The live case: a product declaring two languages needs both toolchains' entries, and under
    the plain never-overwrite rule the second language's file was dropped entirely."""
    run.project("example-product", languages="jslang, rustish", slug="examplepkg")
    run.sdd("products/thing")
    run.tree("jslang", files={".gitignore": "node_modules/\n"})
    run.tree("rustish", files={".gitignore": "/target\n"})
    _write_product_gitignore(run, ".DS_Store\n")

    result = run("example-product")

    assert result.returncode == 0, result.stderr
    text = _gitignore(run)
    assert "node_modules/" in text and "/target" in text


def test_a_comment_in_a_trees_gitignore_is_not_appended_as_an_entry(run):
    """Only entries carry over. The tree's own section headers describe that tree, not the product's
    file, and copying them in leaves a reader tracing a comment to a file they cannot see."""
    run.project("example-product", languages="rustish", slug="examplepkg")
    run.sdd("products/thing")
    run.tree("rustish", files={".gitignore": "# Build output\n\n/target\n"})
    _write_product_gitignore(run, "node_modules/\n")

    result = run("example-product")

    assert result.returncode == 0, result.stderr
    assert "# Build output" not in _gitignore(run)
    assert "/target" in _gitignore(run)


def test_the_appended_block_says_where_the_entries_came_from(run):
    """A line that appears in someone's `.gitignore` without explanation is a line nobody dares
    delete. The block names the launcher and the language."""
    run.project("example-product", languages="rustish", slug="examplepkg")
    run.sdd("products/thing")
    run.tree("rustish", files={".gitignore": "/target\n"})
    _write_product_gitignore(run, "node_modules/\n")

    result = run("example-product")

    assert result.returncode == 0, result.stderr
    text = _gitignore(run)
    assert "product-skeleton" in text
    assert "rustish" in text


def test_rerunning_appends_nothing_and_leaves_the_file_byte_identical(run):
    run.project("example-product", languages="rustish", slug="examplepkg")
    run.sdd("products/thing")
    run.tree("rustish", files={".gitignore": "/target\n"})
    _write_product_gitignore(run, "node_modules/\n")

    assert run("example-product").returncode == 0
    after_first = _gitignore(run)
    assert run("example-product").returncode == 0

    assert _gitignore(run) == after_first


def test_a_product_with_no_gitignore_gets_every_declared_languages_entries(run):
    """The same loss in the fresh case: the first tree placed its file and the second tree's was
    skipped as a collision, so a new product was short its second language's entries too."""
    run.project("example-product", languages="jslang, rustish", slug="examplepkg")
    run.sdd("products/thing")
    run.tree("jslang", files={".gitignore": "node_modules/\n"})
    run.tree("rustish", files={".gitignore": "/target\n"})

    result = run("example-product")

    assert result.returncode == 0, result.stderr
    text = _gitignore(run)
    assert "node_modules/" in text and "/target" in text


def test_the_dry_run_names_the_entries_it_would_append_and_writes_nothing(run):
    run.project("example-product", languages="rustish", slug="examplepkg")
    run.sdd("products/thing")
    run.tree("rustish", files={".gitignore": "/target\n"})
    _write_product_gitignore(run, "node_modules/\n")

    result = run("example-product", "--dry-run")

    assert result.returncode == 0, result.stderr
    assert "/target" in result.stdout
    assert _gitignore(run) == "node_modules/\n"


def test_a_gitignore_needing_nothing_is_reported_as_needing_nothing(run):
    run.project("example-product", languages="rustish", slug="examplepkg")
    run.sdd("products/thing")
    run.tree("rustish", files={".gitignore": "/target\n"})
    _write_product_gitignore(run, "/target\n")

    result = run("example-product")

    assert result.returncode == 0, result.stderr
    assert ".gitignore" in result.stdout
    assert _gitignore(run) == "/target\n"


# --- Task 1 (behaviour 13) — --dry-run --------------------------------------------------------------


def test_dry_run_creates_nothing(run):
    run.happy("example-product", lang="pylang")

    result = run("example-product", "--dry-run")

    assert result.returncode == 0, result.stderr
    assert not run.product_root().joinpath("main.py").exists()
    assert _files_under(run.product_root()) == {"docs", "docs/SDD.md"}


def test_dry_run_prints_every_file_and_every_directory_it_would_create(run):
    run.project("example-product", languages="pylang", slug="examplepkg")
    run.sdd("products/thing", rows=(("connect-unit", "src"),))
    run.tree("pylang", files={"tests/e2e/probe.py": "pass\n", "pkg.json": '{"name": "__PROJECT__"}\n'})

    result = run("example-product", "--dry-run")

    assert result.returncode == 0, result.stderr
    assert "DRY RUN" in result.stdout
    assert "file: pkg.json" in result.stdout
    assert "file: tests/e2e/probe.py" in result.stdout
    assert "dir: tests" in result.stdout
    assert "dir: tests/e2e" in result.stdout
    assert "dir: src/connect-unit" in result.stdout


@pytest.mark.parametrize(
    "break_it",
    [
        "bad_project",
        "path_shaped",
        "no_languages",
        "no_slug",
        "sdd_is_a_directory",
        "no_parts_table",
        "missing_language_folder",
    ],
)
def test_every_refusal_still_fires_under_dry_run(run, break_it):
    if break_it == "bad_project":
        result = run("nope", "--dry-run")
        assert "system/projects/nope/project.md" in result.stderr
    elif break_it == "path_shaped":
        result = run("some/path", "--dry-run")
        assert "looks like a path" in result.stderr
    elif break_it == "no_languages":
        run.project("example-product", languages=None)
        run.sdd("products/thing")
        result = run("example-product", "--dry-run")
        assert "Languages" in result.stderr
    elif break_it == "no_slug":
        run.project("example-product", languages="pylang", slug=None)
        run.sdd("products/thing")
        run.tree("pylang", files={"main.py": "print(1)\n"})
        result = run("example-product", "--dry-run")
        assert "Package slug" in result.stderr
    elif break_it == "sdd_is_a_directory":
        _fix_sdd_is_a_directory(run)
        result = run("example-product", "--dry-run")
        assert "a directory is here, not a file" in result.stderr
    elif break_it == "no_parts_table":
        run.project("example-product", languages="pylang")
        run.sdd("products/thing", no_table=True)
        result = run("example-product", "--dry-run")
        assert "parts table" in result.stderr
    elif break_it == "missing_language_folder":
        run.project("example-product", languages="ghostlang", slug="examplepkg")
        run.sdd("products/thing")
        result = run("example-product", "--dry-run")
        assert "ghostlang" in result.stderr

    assert result.returncode != 0
    assert not run.product_root().joinpath("main.py").exists()


# --- Task 1 (behaviour 14) — no model is ever spawned ------------------------------------------------


def test_the_launcher_source_spawns_no_model_and_holds_no_agent_permission_flags():
    text = _SCRIPT.read_text()
    code = "\n".join(line for line in text.splitlines() if not line.lstrip().startswith("#"))

    for forbidden in ("claude --bg", "--agent", "--permission-mode", "caffeinate", "watch_agent", "detach_watcher"):
        assert forbidden not in code, f"{forbidden!r} found in launcher.sh's executable code"


def test_a_full_run_never_touches_a_watcher_or_notifier(run):
    """Effect-based companion to the source check: a real end-to-end run leaves no watcher log and
    no trace of a background process."""
    run.happy("example-product", lang="pylang")

    run("example-product")

    assert not (run.root / "system" / "logs").exists()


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


# --- Task 3 — the manifest names the launcher and the trees --------------------------------------

_STRUCTURE_MAP = (
    Path(__file__).resolve().parents[4] / "doctrine" / "setup" / "kensaiapp_structure.md"
)


_SKELETON_FOLDER = "core/tools/kensai/entrypoints/product-skeleton"


def _section(heading: str) -> str:
    """One `###` section of the structure map, ending at the next heading of its level or above."""
    text = _STRUCTURE_MAP.read_text()
    start = text.index(heading)
    ends = (text.find(marker, start + 1) for marker in ("\n## ", "\n### "))
    return text[start : min(end for end in ends if end != -1)]


def _section_prose(heading: str) -> str:
    """A section's words on one line, so a sentence is found however the map wraps it."""
    return " ".join(_section(heading).split())


def test_the_manifest_names_the_new_launcher_within_its_section():
    section = _section("### Shared-tools layer")

    for name in ("launcher.sh", "test_product_skeleton.py"):
        assert f"- `{_SKELETON_FOLDER}/{name}` — `[create]`" in section


def test_the_owner_run_section_names_the_launcher_that_left():
    section = _section_prose("### Owner-run launcher folder")

    assert "destination for every owner-run launcher but one" in section
    assert (
        "The one owner-run launcher that left this folder is the product-skeleton launcher, "
        f"now `{_SKELETON_FOLDER}/launcher.sh`"
    ) in section


def test_the_changelog_section_names_the_skeletons_external_products():
    section = _section_prose("### The changelog")

    assert "A product that is its own repository holds the rule" in section
    assert f"`{_SKELETON_FOLDER}/launcher.sh`" in section
    assert "inside the instance none, because the instance root's file already covers it" in section


def test_the_manifest_names_the_skeleton_templates_trees():
    section = _section("### Templates layer")

    assert "skeleton-templates" in section
    assert "shell" in section


def _substituted_token() -> str:
    """The token out of the launcher itself — `substitute()`'s own argument, so the two manifest
    rules below cannot both be updated to agree on a token the code does not use."""
    _, body = _halves()
    match = re.search(r"return text\.replace\(\"([^\"]+)\", package_slug\)", body)
    assert match, "launcher.sh's substitute() no longer reads `text.replace(\"<token>\", package_slug)`"
    return match.group(1)


def test_both_manifest_entries_name_the_token_the_launcher_actually_substitutes():
    """The one fact in those two entries a launcher change can silently invalidate, and it has:
    the placeholder was `<project>`, then `{{project}}`, then `__PROJECT__`, and each move left the
    manifest a revision behind while both tests above stayed green. They assert the sections exist;
    this asserts they are still true."""
    token = _substituted_token()

    for heading in ("### Shared-tools layer", "### Templates layer"):
        section = _section(heading)
        assert token in section, (
            f"{heading} does not name {token!r}, which is what "
            "`core/tools/kensai/entrypoints/product-skeleton/launcher.sh` substitutes today"
        )


# =====================================================================================
# The two absolutes — rules over every path, and the sweep the rules keep complete
# =====================================================================================
#
# `core/doctrine/engineering/testing_doctrine.md:75` — "Layers 1–5 prove behaviour for the
# paths a test happened to walk. Layer 6 proves a property over *every* path... A guarantee
# stated as an absolute ("never writes", "never executes") wants a layer-6 rule, not only a
# layer-5 test."
#
# This launcher states exactly two absolutes: it CREATES NOTHING WHEN IT REFUSES, and it
# SPAWNS NO MODEL. An independent audit broke both on purpose and the suite stayed green at
# 58 passed — mutations M6 and M13 in
# `system/projects/launchers/docs/skeleton-branch-audit-launcher/delegate-report.md` (F1, F4).
# Both were covered only by cases someone had thought of, which is what an absolute cannot be.
#
# So each absolute gets a RULE — a property of the launcher's own structure that holds for
# every path, including a refusal added next year — and, where a rule cannot reach (a spelling
# no list enumerates, a process that only exists at runtime), an EFFECT check that watches the
# behaviour rather than the text. The per-case sweep below is still layer 5, but its
# completeness is enforced by a rule: a new `die` in the launcher with no case in the sweep
# turns the suite red.
#
# Every check here was proved to discriminate by mutation; the mutations and their results are
# in `system/projects/launchers/docs/launcher-absolutes-guarded/delegate-report.md`.

_HEREDOC_RE = re.compile(
    r"^\"\$CORE_DIR/tools/locked_python.sh\" - .*<<'PYEOF'\n(?P<body>.*?)\n^PYEOF$",
    re.MULTILINE | re.DOTALL,
)


def _halves() -> tuple[str, str]:
    """`(bash_half, python_half)`. Fails closed: every rule below is stated in terms of this
    boundary, so if the launcher stops embedding its Python in a `<<'PYEOF'` heredoc the rules
    must be re-derived rather than quietly go on passing over a file they can no longer read."""
    text = _SCRIPT.read_text()
    match = _HEREDOC_RE.search(text)
    assert match, (
        "launcher.sh no longer embeds its Python half in a `locked_python.sh - ... <<'PYEOF'` "
        "heredoc. "
        "Every rule in this section reads the two halves through that boundary — re-derive them "
        "against the new shape rather than deleting this assertion."
    )
    return text[: match.start()], match.group("body")


def _bash_code_lines() -> list[tuple[int, str]]:
    """Executable bash lines, numbered from 1 of launcher.sh, with whole-line and trailing
    ` #` comments removed — the header block is prose that names `claude --bg` and
    would trip every rule below on its own."""
    bash, _ = _halves()
    out = []
    for lineno, line in enumerate(bash.splitlines(), 1):
        if not line.strip() or line.lstrip().startswith("#"):
            continue
        out.append((lineno, re.sub(r"\s#.*$", "", line)))
    return out


def _python_tree():
    """`(tree, parents)` for the embedded Python. The ordering rule below is only sound for
    calls at module level and outside a loop, so it establishes both rather than assuming
    them — which needs the parent links."""
    _, body = _halves()
    tree = ast.parse(body)
    parents = {child: node for node in ast.walk(tree) for child in ast.iter_child_nodes(node)}
    return tree, parents


def _in_function(node, parents) -> str | None:
    while node in parents:
        node = parents[node]
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            return node.name
        if isinstance(node, ast.Lambda):
            return "<lambda>"
    return None


def _enclosing_loops(node, parents) -> list:
    loops = []
    while node in parents:
        node = parents[node]
        if isinstance(node, (ast.For, ast.AsyncFor, ast.While)):
            loops.append(node)
    return loops


def _die_calls(tree) -> list:
    return [
        node
        for node in ast.walk(tree)
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id == "die"
    ]


# Python's filesystem-mutation surface, split by how it is spelled. Qualified: `os.rename`.
# Unqualified: `fh.write`, `path.mkdir` — deliberately narrower, because `str.replace` and
# `list.remove` share names with `os.replace` and `os.remove` and are not writes.
_QUALIFIED_WRITE_FUNCS = frozenset(
    """makedirs mkdir rename renames replace remove removedirs unlink rmdir symlink link
    truncate chmod chown utime mknod copy copy2 copyfile copytree copymode copystat move
    rmtree make_archive unpack_archive write writelines""".split()
)
_UNQUALIFIED_WRITE_METHODS = frozenset(
    """write writelines write_text write_bytes touch mkdir makedirs unlink rmdir rename
    symlink_to hardlink_to""".split()
)
_WRITE_MODULES = frozenset({"os", "shutil", "pathlib", "tempfile"})


def _is_std_stream(node) -> bool:
    """`sys.stderr.write(...)` is output, not a write to the disk."""
    return isinstance(node, ast.Attribute) and node.attr in ("stdout", "stderr")


def _python_write_sites(tree) -> list[tuple[int, str, object]]:
    """`(lineno, what, node)` for every call in the embedded Python that can touch the disk."""
    sites = []
    for node in ast.walk(tree):
        if not isinstance(node, ast.Call):
            continue
        func = node.func
        if isinstance(func, ast.Attribute):
            base = func.value.id if isinstance(func.value, ast.Name) else None
            if base in _WRITE_MODULES and func.attr in _QUALIFIED_WRITE_FUNCS:
                sites.append((node.lineno, f"{base}.{func.attr}", node))
            elif (
                base not in _WRITE_MODULES
                and func.attr in _UNQUALIFIED_WRITE_METHODS
                and not _is_std_stream(func.value)
            ):
                sites.append((node.lineno, f".{func.attr}", node))
        elif isinstance(func, ast.Name) and func.id == "open":
            mode = None
            if len(node.args) > 1 and isinstance(node.args[1], ast.Constant):
                mode = node.args[1].value
            for kw in node.keywords:
                if kw.arg == "mode" and isinstance(kw.value, ast.Constant):
                    mode = kw.value.value
            if isinstance(mode, str) and set(mode) & set("wax+"):
                sites.append((node.lineno, f"open(mode={mode!r})", node))
    return sites


class _RefusalSite:
    """One `die` call in the launcher, and the literal fragments of its message — the parts a
    run actually prints, with every interpolated value removed."""

    def __init__(self, origin: str, lineno: int, chunks: tuple[str, ...]):
        self.origin = origin
        self.lineno = lineno
        self.chunks = chunks

    @property
    def key(self):
        return (self.origin, self.lineno)

    def __repr__(self):
        longest = max(self.chunks, key=len) if self.chunks else ""
        return f"{self.origin} die at line {self.lineno}: {longest.strip()[:70]!r}"


def _refusal_sites() -> list[_RefusalSite]:
    """Every refusal the launcher can raise, read out of the launcher rather than listed here —
    which is the whole point: a refusal added later appears in this list on its own."""
    bash, body = _halves()
    sites = []

    for match in re.finditer(r'die\s+"((?:[^"\\]|\\.)*)"', bash, re.DOTALL):
        chunks = tuple(
            c for c in re.split(r"\$\{?[A-Za-z_][A-Za-z0-9_]*\}?", match.group(1)) if c.strip()
        )
        sites.append(_RefusalSite("bash", bash[: match.start()].count("\n") + 1, chunks))

    tree, _parents = _python_tree()
    for node in _die_calls(tree):
        if not node.args:
            continue
        arg = node.args[0]
        if isinstance(arg, ast.Constant) and isinstance(arg.value, str):
            chunks = (arg.value,)
        elif isinstance(arg, ast.JoinedStr):
            chunks = tuple(
                v.value for v in arg.values if isinstance(v, ast.Constant) and isinstance(v.value, str)
            )
        else:
            chunks = ()
        sites.append(_RefusalSite("python", node.lineno, chunks))

    return sites


def _snapshot(root: Path) -> dict[str, str]:
    """Every path under `root`, files by content hash — so "created nothing" also covers
    "changed nothing", and covers it everywhere in the fixture world rather than only inside
    the product root. A file the run's user cannot read has no hash to take, so its mode, size
    and modification time stand for it."""
    out = {}
    for path in sorted(root.rglob("*")):
        rel = str(path.relative_to(root))
        if path.is_symlink():
            out[rel] = "symlink:" + os.readlink(path)
        elif path.is_dir():
            out[rel] = "dir"
        elif os.access(path, os.R_OK):
            out[rel] = hashlib.sha256(path.read_bytes()).hexdigest()
        else:
            held = path.lstat()
            out[rel] = f"unreadable:{held.st_mode}:{held.st_size}:{held.st_mtime_ns}"
    return out


# --- Absolute 1 — it creates nothing when it refuses ---------------------------------------
#
# THE RULE. The launcher's own header
# (`<CORE>/tools/kensai/entrypoints/product-skeleton/launcher.sh` § THE THREE REFUSALS THAT FIRE
# BEFORE ANYTHING IS WRITTEN) states it for every refusal, not only the three the plan named:
# "everything is validated and planned before the first byte is written". In a straight-line script
# that is a statement about source order, and source order is checkable: if every `die` sits above
# every write, and neither is hidden inside a function that could be called out of order, then no
# refusal can fire after a byte has been written — for the refusals that exist today and for any
# added later. That is the layer-6 half.


def test_every_refusal_in_the_python_half_sits_above_every_write_it_could_reach():
    """The two-phase guarantee, as a property of the source rather than of the cases below.

    Three clauses, and all three are load-bearing — source order only implies execution order
    when nothing jumps: a write hidden in a helper can run before a later refusal, and a write
    inside a loop that also refuses runs before the NEXT iteration's refusal even though it sits
    below it in the file. That last one is how the audit's mutation M6 (an eager write at the
    foot of phase 1's per-language loop) survives a plain line-order rule."""
    tree, parents = _python_tree()
    dies = _die_calls(tree)
    writes = _python_write_sites(tree)

    # Not vacuous: a scan that has stopped seeing either half would otherwise pass silently. The
    # floor exists to catch an extractor that has stopped working, so it stays below the real count.
    assert len(dies) >= 7, f"only {len(dies)} refusals found — the `die` scan has stopped working"
    assert len(writes) >= 3, f"only {len(writes)} writes found — the write scan has stopped working"

    misplaced_dies = [(n.lineno, _in_function(n, parents)) for n in dies if _in_function(n, parents)]
    assert not misplaced_dies, (
        f"a refusal is raised inside a function ({misplaced_dies}) — source order no longer "
        "implies execution order, so the rule below cannot be trusted. Keep refusals at module "
        "level, or replace this rule with one that follows the call graph."
    )
    misplaced_writes = [
        (line, what, _in_function(node, parents))
        for line, what, node in writes
        if _in_function(node, parents)
    ]
    assert not misplaced_writes, (
        f"a write is hidden inside a function ({misplaced_writes}) — a phase-1 helper could then "
        "write before a later refusal fires, which is exactly what this rule exists to forbid."
    )

    writes_in_a_refusing_loop = [
        (line, what, loop.lineno)
        for line, what, node in writes
        for loop in _enclosing_loops(node, parents)
        if any(die in ast.walk(loop) for die in dies)
    ]
    assert not writes_in_a_refusing_loop, (
        f"a write shares a loop with a refusal ({writes_in_a_refusing_loop} — write line, what, "
        "loop line). Line order says nothing here: the loop's next iteration can refuse after "
        "this iteration has already written, which is the multi-language half-written skeleton "
        "the launcher's header exists to forbid."
    )

    last_refusal = max(n.lineno for n in dies)
    first_write = min(line for line, _what, _node in writes)
    assert last_refusal < first_write, (
        f"a write at heredoc line {first_write} precedes the last refusal at heredoc line "
        f"{last_refusal} — a refusal after that write leaves a half-written skeleton, which the "
        "launcher's header calls worse than none."
    )


def test_the_bash_half_creates_nothing_before_the_python_half_is_reached():
    """The other half of the same rule: every write in this launcher lives in the Python half,
    so the bash half — which is where the first five refusals fire — must touch nothing at all."""
    forbidden_commands = re.compile(r"\b(mkdir|touch|cp|mv|ln|rm|rmdir|tee|dd|install|rsync)\b")
    # `>&2` is not a file and neither is `/dev/null` — this rule is about creating something.
    to_a_device = re.compile(r">>?\s*/dev/\w+")
    file_redirect = re.compile(r"(?:^|\s|\s\d)>>?(?!&)")

    offenders = []
    for lineno, line in _bash_code_lines():
        if forbidden_commands.search(line) or file_redirect.search(to_a_device.sub("", line)):
            offenders.append((lineno, line.strip()))

    assert not offenders, (
        f"the bash half writes to the filesystem: {offenders}. Every refusal in the bash half "
        "fires before the Python half runs, so anything it creates is created before the run "
        "has decided whether to proceed."
    )


# THE SWEEP, and the rule that keeps it complete. The sweep is layer 5 — one case per refusal,
# each asserting the whole fixture world is byte-identical afterwards. What makes it more than
# "two more tests that pass" is the coverage rule below it, which reads the refusals out of
# launcher.sh: a refusal with no case here is a failing test, not a silent gap.


def _fix_card_without_product_path(run):
    run.project("example-product", card="# example-product\n\n**Languages:** pylang\n**Package slug:** thing\n**Behave:** none — a test card\n")


def _fix_nothing(run):
    return None


def _fix_no_languages(run):
    run.project("example-product", languages=None)
    run.sdd("products/thing")


def _card_with_no_sdd(run, **card):
    """A product folder with no `docs/`, a card and one language tree that would place a file."""
    run.project("example-product", **{"slug": "examplepkg", **card})
    run.tree("pylang", files={"main.py": "print(1)\n"})
    product = run.product_root()
    product.mkdir(parents=True, exist_ok=True)
    return product


def _sdd_path(run):
    return run.product_root() / "docs" / "SDD.md"


def _template_line(card: str, label: str) -> str:
    return next(line for line in card.splitlines() if line.startswith(f"**{label}:**"))


def test_a_card_from_the_template_with_its_language_roots_line_untouched_places_the_frame_at_the_root(
    run,
):
    committed = Path(__file__).resolve().parents[4] / "templates" / "project_template.md"
    template = committed.read_text(encoding="utf-8")
    filled = {
        "products/<product-dir>   ": "products/thing   ",
        "**Package slug:** <slug>": "**Package slug:** examplepkg",
        "**Languages:** <blank>": "**Languages:** pylang",
        "**Behave:** behave | none — <reason>": "**Behave:** none — a test card",
    }
    card = template
    for stamped, value in filled.items():
        assert stamped in card, stamped
        card = card.replace(stamped, value, 1)
    assert _template_line(card, "Language roots") == _template_line(template, "Language roots")
    run.project("example-product", card=card)
    run.tree("pylang", files={"main.py": "print(1)\n"})
    product = run.product_root()
    product.mkdir(parents=True, exist_ok=True)

    result = run("example-product")

    assert result.returncode == 0, result.stderr
    assert (product / "main.py").read_text() == "print(1)\n"


@pytest.mark.parametrize("placeholder", ["<blank>", "none"])
def test_a_placeholder_language_roots_value_is_refused_on_a_card_with_no_sdd(run, placeholder):
    product = _card_with_no_sdd(run, roots=placeholder)

    result = run("example-product")

    assert result.returncode == 1, result.stderr
    assert "not a `<language>=<path>` pair" in result.stderr
    assert _files_under(product) == set()


def _fix_sdd_is_a_directory(run):
    _card_with_no_sdd(run)
    _sdd_path(run).mkdir(parents=True)


def _fix_sdd_is_a_dangling_link(run):
    _card_with_no_sdd(run)
    _sdd_path(run).parent.mkdir()
    _sdd_path(run).symlink_to("nowhere.md")


def _fix_sdd_is_a_link_through_a_file(run):
    product = _card_with_no_sdd(run)
    (product / "notes").write_text("a file\n")
    _sdd_path(run).parent.mkdir()
    _sdd_path(run).symlink_to("../notes/SDD.md")


def _fix_sdd_is_a_looping_link(run):
    _card_with_no_sdd(run)
    _sdd_path(run).parent.mkdir()
    _sdd_path(run).symlink_to("SDD.md")


def _fix_docs_is_a_file(run):
    product = _card_with_no_sdd(run)
    (product / "docs").write_text("a file\n")


def _fix_docs_is_a_dangling_link(run):
    product = _card_with_no_sdd(run)
    (product / "docs").symlink_to("nowhere")


def _fix_docs_is_a_looping_link(run):
    product = _card_with_no_sdd(run)
    (product / "docs").symlink_to("docs")


def _fix_docs_is_a_link_through_a_file(run):
    product = _card_with_no_sdd(run)
    (product / "notes").write_text("a file\n")
    (product / "docs").symlink_to("notes/docs")


def _fix_docs_is_a_link_to_a_file(run):
    product = _card_with_no_sdd(run)
    (product / "notes").write_text("a file\n")
    (product / "docs").symlink_to("notes")


def _fix_docs_is_a_pipe(run):
    os.mkfifo(_card_with_no_sdd(run) / "docs")


def _fix_docs_is_a_link_to_a_pipe(run):
    product = _card_with_no_sdd(run)
    os.mkfifo(product / "pipe")
    (product / "docs").symlink_to("pipe")


def _fix_docs_is_a_link_to_a_device(run):
    (_card_with_no_sdd(run) / "docs").symlink_to(os.devnull)


def _fix_docs_is_a_link_with_a_name_too_long(run):
    """A link the system cannot follow for a reason that is neither absence nor a loop."""
    (_card_with_no_sdd(run) / "docs").symlink_to("x" * 300)


def _fix_sdd_is_a_pipe(run):
    _card_with_no_sdd(run)
    _sdd_path(run).parent.mkdir()
    os.mkfifo(_sdd_path(run))


def _fix_product_path_is_a_file(run):
    run.project("example-product", slug="examplepkg")
    run.tree("pylang", files={"main.py": "print(1)\n"})
    run.product_root().parent.mkdir(parents=True)
    run.product_root().write_text("a file\n")


def _fix_product_path_is_a_link_to_a_file(run):
    run.project("example-product", slug="examplepkg")
    run.tree("pylang", files={"main.py": "print(1)\n"})
    run.product_root().parent.mkdir(parents=True)
    run.product_root().with_name("notes").write_text("a file\n")
    run.product_root().symlink_to("notes")


def _fix_empty_product_path_line(run):
    run.project("example-product", product_path="")


def _fix_no_sdd_and_no_product_folder(run):
    run.project("example-product", slug="examplepkg")
    run.tree("pylang", files={"main.py": "print(1)\n"})


def _fix_no_sdd_and_no_package_slug(run):
    _card_with_no_sdd(run, slug=None)


def _fix_no_sdd_and_a_root_that_is_not_a_pair(run):
    _card_with_no_sdd(run, roots="pylang")


def _fix_no_sdd_and_a_root_for_an_undeclared_language(run):
    _card_with_no_sdd(run, roots="rustlang=x")


def _fix_no_sdd_and_a_language_without_a_tree(run):
    _card_with_no_sdd(run, languages="pylang, ghostlang")


def _fix_sdd_without_section_3(run):
    run.project("example-product", languages="pylang")
    run.sdd("products/thing", no_section=True)
    run.tree("pylang", files={"main.py": "print(1)\n"})


def _fix_sdd_section_3_without_a_table(run):
    run.project("example-product", languages="pylang")
    run.sdd("products/thing", no_table=True)
    run.tree("pylang", files={"main.py": "print(1)\n"})


def _fix_unfilled_parts_table(run):
    run.project("example-product", languages="pylang", slug="examplepkg")
    run.sdd("products/thing", rows=(("<slug>", "<the module this part belongs to>"),))
    run.tree("pylang", files={"main.py": "print(1)\n"})


def _fix_no_package_slug(run):
    run.project("example-product", languages="pylang", slug=None)
    run.sdd("products/thing")
    run.tree("pylang", files={"main.py": "print(1)\n"})


def _fix_lives_in_is_prose(run):
    run.project("example-product", languages="pylang", slug="examplepkg")
    run.sdd("products/thing", rows=(("sync-reader", "`core`, behind the **Sync port**"),))
    run.tree("pylang", files={"main.py": "print(1)\n"})


def _fix_lives_in_escapes_the_product(run):
    run.project("example-product", languages="pylang", slug="examplepkg")
    run.sdd("products/thing", rows=(("escapee", "../../elsewhere"),))
    run.tree("pylang", files={"main.py": "print(1)\n"})


def _fix_part_slug_is_not_a_slug(run):
    run.project("example-product", languages="pylang", slug="examplepkg")
    run.sdd("products/thing", rows=(("P-1", "src"),))
    run.tree("pylang", files={"main.py": "print(1)\n"})


def _fix_language_without_a_tree(run):
    run.project("example-product", languages="ghostlang", slug="examplepkg")
    run.sdd("products/thing")


def _fix_a_good_language_then_one_without_a_tree(run):
    """The mid-loop refusal M6 exposed: the first language is fully planned and would have been
    written under a write-as-you-go launcher before the second language is even looked at."""
    run.project("example-product", languages="goodlang, ghostlang", slug="examplepkg")
    run.sdd("products/thing")
    run.tree("goodlang", files={"main.py": "print(1)\n", "src/app.py": "print(2)\n"})


# --- `Language roots:` — a frame lands where the card says -------------------------------------


def test_a_language_with_no_root_declared_lands_at_the_product_root(run):
    """The default, and the whole reason the field is optional. Every product written before it
    existed says nothing, and must come out exactly as it did."""
    run.happy()

    run("example-product")

    assert (run.product_root() / "main.py").is_file()


def test_a_language_given_a_root_lands_under_it_and_not_at_the_product_root(run):
    run.project("example-product", languages="tslang", slug="examplepkg", roots="tslang=ui")
    run.sdd("products/thing")
    run.tree("tslang", files={"package.json": '{"name": "__PROJECT__"}\n', "src/main.ts": "export {}\n"})

    run("example-product")

    assert (run.product_root() / "ui" / "package.json").is_file()
    assert (run.product_root() / "ui" / "src" / "main.ts").is_file()
    assert not (run.product_root() / "package.json").exists()
    # `src/` at the product root DOES exist, and not from this tree: the default SDD fixture's parts
    # table puts its parts in `src`, and a part's `Lives in` is product-root-relative by the
    # template's own definition — a part belongs to a module, not to a language. The two placements
    # compose rather than compete, so the assertion is on the tree's own file.
    assert not (run.product_root() / "src" / "main.ts").exists()


def test_one_language_is_rooted_and_the_other_is_not_in_the_same_run(run):
    """A live product's shape: a Rust host at the product root and a TypeScript renderer in its own
    directory. The defect this field exists for put both at the root."""
    run.project("example-product", languages="rustish, tslang", slug="examplepkg", roots="tslang=ui")
    run.sdd("products/thing")
    run.tree("rustish", files={"Cargo.toml": "[package]\n"})
    run.tree("tslang", files={"package.json": "{}\n"})

    run("example-product")

    assert (run.product_root() / "Cargo.toml").is_file()
    assert (run.product_root() / "ui" / "package.json").is_file()
    assert not (run.product_root() / "package.json").exists()


def test_a_root_of_dot_means_the_product_root(run):
    """A card may state the default rather than leave it implied."""
    run.project("example-product", languages="pylang", slug="examplepkg", roots="pylang=.")
    run.sdd("products/thing")
    run.tree("pylang", files={"main.py": "print(1)\n"})

    run("example-product")

    assert (run.product_root() / "main.py").is_file()


def test_two_trees_that_would_collide_at_the_root_do_not_when_one_is_rooted(run):
    """The collision machinery exists because every tree lands at the same root. Give one of them a
    root of its own and both files are written, neither skipped as claimed."""
    run.project("example-product", languages="jslang, tslang", slug="examplepkg", roots="tslang=ui")
    run.sdd("products/thing")
    run.tree("jslang", files={"package.json": '{"from": "js"}\n'})
    run.tree("tslang", files={"package.json": '{"from": "ts"}\n'})

    run("example-product")

    assert (run.product_root() / "package.json").read_text() == '{"from": "js"}\n'
    assert (run.product_root() / "ui" / "package.json").read_text() == '{"from": "ts"}\n'


def test_a_rooted_trees_leading_slash_ignore_pattern_is_reanchored(run):
    """A leading slash anchors a pattern to the directory its `.gitignore` sits in. Merged into the
    product-root file unchanged it would ignore a path nothing writes and leave the real one
    tracked. `rust/.gitignore`'s `/target` and `swift/.gitignore`'s rooted entries are the only ones
    across the six real trees."""
    run.project("example-product", languages="rustish", slug="examplepkg", roots="rustish=host")
    run.sdd("products/thing")
    run.tree("rustish", files={"Cargo.toml": "[package]\n", ".gitignore": "/target\n"})

    run("example-product")

    body = (run.product_root() / ".gitignore").read_text()
    assert "/host/target" in body
    assert not re.search(r"^/target$", body, re.MULTILINE)


def test_a_rooted_trees_middle_slash_ignore_pattern_is_reanchored(run):
    """A slash in the middle anchors a pattern exactly as a leading one does ("If there is a
    separator at the beginning or middle ... the pattern is relative to the directory level of the
    particular .gitignore file itself", git-scm.com/docs/gitignore). Merged unchanged, `a/b` from a
    tree rooted at `host/` would match `<product>/a/b` and leave `<product>/host/a/b` tracked. A
    `**/` pattern matches at any depth and stays as it is."""
    run.project("example-product", languages="rustish", slug="examplepkg", roots="rustish=host")
    run.sdd("products/thing")
    run.tree(
        "rustish",
        files={"Cargo.toml": "[package]\n", ".gitignore": "gen/out\n!gen/keep\n**/cache/x\n"},
    )

    run("example-product")

    body = (run.product_root() / ".gitignore").read_text()
    assert re.search(r"^/host/gen/out$", body, re.MULTILINE)
    assert re.search(r"^!/host/gen/keep$", body, re.MULTILINE)
    assert re.search(r"^\*\*/cache/x$", body, re.MULTILINE)
    assert not re.search(r"^gen/out$", body, re.MULTILINE)


def test_an_ordinary_ignore_pattern_is_left_alone_when_a_tree_is_rooted(run):
    """A pattern with no leading slash already matches at any depth, so re-anchoring it would be
    wrong as well as unnecessary."""
    run.project("example-product", languages="jslang", slug="examplepkg", roots="jslang=ui")
    run.sdd("products/thing")
    run.tree("jslang", files={"package.json": "{}\n", ".gitignore": "node_modules/\ndist/\n"})

    run("example-product")

    body = (run.product_root() / ".gitignore").read_text()
    assert "node_modules/" in body
    assert "dist/" in body
    assert "/ui/node_modules/" not in body
    assert "/ui/dist/" not in body


def _fix_language_root_is_not_a_pair(run):
    run.project("example-product", languages="pylang", slug="examplepkg", roots="pylang")
    run.sdd("products/thing")
    run.tree("pylang", files={"main.py": "print(1)\n"})


def _fix_language_root_names_an_undeclared_language(run):
    run.project("example-product", languages="pylang", slug="examplepkg", roots="tslang=ui")
    run.sdd("products/thing")
    run.tree("pylang", files={"main.py": "print(1)\n"})


def _fix_units_table_has_no_rows(run):
    run.project("example-product", languages="Rust", slug="example-product")
    run.sdd(rows=(("reader", "crates/reader"),), units=())


def _fix_unit_path_is_not_bare(run):
    run.project("example-product", languages="Rust", slug="example-product")
    run.sdd(rows=(("reader", "crates/reader"),), units=(("../reader", "Rust", "crate"),))


def _fix_duplicate_unit(run):
    run.project("example-product", languages="Rust", slug="example-product")
    run.sdd(
        rows=(("reader", "crates/reader"),),
        units=(("crates/reader", "Rust", "crate"), ("crates/reader", "Rust", "crate")),
    )


def _fix_unit_language_is_undeclared(run):
    run.project("example-product", languages="Rust", slug="example-product")
    run.sdd(rows=(("ui", "app-ui"),), units=(("app-ui", "TypeScript", "package"),))


def _fix_unit_kind_is_unknown(run):
    run.project("example-product", languages="Rust", slug="example-product")
    run.sdd(rows=(("reader", "crates/reader"),), units=(("crates/reader", "Rust", "bundle"),))


def _fix_buildable_unit_has_no_language(run):
    run.project("example-product", languages="Rust", slug="example-product")
    run.sdd(rows=(("reader", "crates/reader"),), units=(("crates/reader", "none", "crate"),))


def _fix_unit_has_no_lives_in(run):
    run.project("example-product", languages="Shell", slug="example-product")
    run.sdd(
        rows=(("checks", "checks"),),
        units=(("checks", "Shell", "directory"), ("fixtures", "none", "directory")),
    )


def _fix_buildable_unit_has_no_kind_tree(run):
    run.project("example-product", languages="Rust", slug="example-product")
    run.sdd(rows=(("reader", "crates/reader"),), units=(("crates/reader", "Rust", "crate"),))


_BINARY_TREE_MANIFEST = '[dependencies]\n__PROJECT__ = { path = "../__PROJECT__" }\n'


def _binary_crate_tree(run, manifest=_BINARY_TREE_MANIFEST):
    run.tree("rust/crate", files={"Cargo.toml": '[package]\nname = "__UNIT__"\n'})
    run.tree("rust/binary crate", files={"Cargo.toml": manifest})


def _binary_beside_a_library(run, *, language="Rust", library=True, binary_lives_in=True):
    """A Rust card whose SDD names a binary crate at `crates/demo-app`, beside a library crate at
    `crates/demo` unless `library` is False."""
    run.project("example-product", languages="Rust", slug="demo")
    rows = [("reader", "crates/demo")] if library else []
    units = [("crates/demo", "Rust", "crate")] if library else []
    if binary_lives_in:
        rows.append(("app", "crates/demo-app"))
    units.append(("crates/demo-app", language, "binary crate"))
    run.sdd(rows=tuple(rows), units=tuple(units))


def _fix_binary_crate_has_no_library_crate(run):
    _binary_beside_a_library(run, library=False)
    _binary_crate_tree(run)


def _fix_binary_crate_has_no_language(run):
    _binary_beside_a_library(run, language="none")
    _binary_crate_tree(run)


def _fix_binary_crate_has_no_lives_in(run):
    _binary_beside_a_library(run, binary_lives_in=False)
    _binary_crate_tree(run)


def _fix_binary_crate_has_no_binary_tree(run):
    _binary_beside_a_library(run)
    run.tree("rust/crate", files={"Cargo.toml": '[package]\nname = "__UNIT__"\n'})


def _fix_binary_tree_lacks_the_dependency_line(run):
    _binary_beside_a_library(run)
    _binary_crate_tree(run, manifest="[dependencies]\n")


def _fix_typescript_binary_crate(run):
    run.project("example-product", languages="TypeScript", slug="demo")
    run.sdd(
        rows=(("app", "crates/demo-app"),),
        units=(("crates/demo-app", "TypeScript", "binary crate"),),
    )


def _root_binary_crate_table(run, unit_cell="", lives_in=None, languages="Rust"):
    """A card with the slug `demo`, whose SDD names a library crate at `crates/demo` and a binary
    crate at `unit_cell`. The part living there writes the cell `lives_in`, the same by default."""
    run.project("example-product", languages=languages, slug="demo")
    run.sdd(
        rows=(("reader", "crates/demo"), ("app", unit_cell if lives_in is None else lives_in)),
        units=(("crates/demo", languages, "crate"), (unit_cell, languages, "binary crate")),
    )


def _fix_binary_crate_at_the_product_root(run):
    _root_binary_crate_table(run)
    _binary_crate_tree(run)


def _fix_crate_at_the_product_root(run):
    run.project("example-product", languages="Rust", slug="demo")
    run.sdd(rows=(("reader", ""),), units=(("", "Rust", "crate"),))
    _binary_crate_tree(run)


def _fix_package_at_a_dot_ending_cell(run):
    run.project("example-product", languages="TypeScript", slug="demo")
    run.sdd(rows=(("ui", "app/."),), units=(("app/.", "TypeScript", "package"),))
    run.tree("typescript/package", files={"package.json": '{"name": "__UNIT__"}\n'})


@pytest.mark.parametrize(
    "fixture,words",
    [
        (
            _fix_binary_crate_has_no_library_crate,
            "unit 'crates/demo-app' has Kind 'binary crate' but the units table names no Rust "
            "'crate' unit",
        ),
        (
            _fix_binary_crate_has_no_language,
            "buildable unit 'crates/demo-app' has Kind 'binary crate' but no language",
        ),
        (_fix_binary_crate_has_no_lives_in, "units with no `Lives in` value: 'crates/demo-app'"),
        (
            _fix_typescript_binary_crate,
            "no binary crate skeleton for language 'TypeScript' — looked for "
            "{templates}/typescript/binary crate\n",
        ),
        (
            _fix_binary_tree_lacks_the_dependency_line,
            "cannot place the binary crate frame — the Rust tree 'rust/binary crate' has no",
        ),
    ],
    ids=["no_library_crate", "no_language", "no_lives_in", "no_frame", "tree_lacks_the_line"],
)
def test_a_binary_crate_refusal_says_its_words(run, fixture, words):
    fixture(run)

    result = run("example-product")

    assert result.returncode != 0
    assert result.stderr.startswith("product-skeleton: "), result.stderr
    assert words.replace("{templates}", str(run.templates_root)) in result.stderr
    assert _files_under(run.product_root()) == {"docs", "docs/SDD.md"}


def test_a_binary_crate_beside_only_another_languages_crate_is_refused(run):
    run.project("example-product", languages="Rust, TypeScript", slug="demo")
    run.sdd(
        rows=(("reader", "crates/reader"), ("app", "crates/demo-app")),
        units=(
            ("crates/reader", "TypeScript", "crate"),
            ("crates/demo-app", "Rust", "binary crate"),
        ),
    )
    _binary_crate_tree(run)
    run.tree("typescript/crate", files={"package.json": "{}\n"})

    result = run("example-product")

    assert result.returncode != 0
    assert "the units table names no Rust 'crate' unit" in result.stderr
    assert _files_under(run.product_root()) == {"docs", "docs/SDD.md"}


def test_a_missing_kind_tree_is_refused_naming_the_whole_path_it_looked_at(run):
    _fix_buildable_unit_has_no_kind_tree(run)

    result = run("example-product")

    assert result.returncode != 0
    assert f"looked for {run.templates_root / 'rust' / 'crate'}\n" in result.stderr


def _external_product(run, *, with_sdd):
    """A product that is its own repository, with a card and a tree that would place a file."""
    product = _init_product_repo(run)
    if with_sdd:
        run.happy()
    else:
        _card_with_no_sdd(run)
    return product


def _fix_gitattributes_is_a_directory(run):
    (_external_product(run, with_sdd=True) / ".gitattributes").mkdir()


def _fix_no_sdd_and_gitattributes_is_a_directory(run):
    (_external_product(run, with_sdd=False) / ".gitattributes").mkdir()


def _fix_gitattributes_is_a_dangling_link(run):
    (_external_product(run, with_sdd=True) / ".gitattributes").symlink_to("nowhere")


def _fix_no_sdd_and_gitattributes_is_a_dangling_link(run):
    (_external_product(run, with_sdd=False) / ".gitattributes").symlink_to("nowhere")


def _skip_under_the_superuser():
    if os.geteuid() == 0:
        pytest.skip("the superuser reads and writes a file whatever its mode")


_OWN_ATTRIBUTES = b"*.png binary\n"
_UNREADABLE = 0o200
_UNWRITABLE = 0o444


def _held_attributes(product, mode, held=_OWN_ATTRIBUTES):
    """The product's own `.gitattributes`, holding `held`, at `mode`."""
    attributes = product / ".gitattributes"
    attributes.write_bytes(held)
    attributes.chmod(mode)
    return attributes


def _fix_gitattributes_cannot_be_read(run):
    _skip_under_the_superuser()
    _held_attributes(_external_product(run, with_sdd=True), _UNREADABLE)


def _fix_gitattributes_cannot_be_written(run):
    _skip_under_the_superuser()
    _held_attributes(_external_product(run, with_sdd=True), _UNWRITABLE)


_SDD_REFUSAL = "the skeleton launcher reads the SDD only from a file at this path"
_GITATTRIBUTES_REFUSAL = "it writes nothing while something else holds it"

# (case id, fixture, argv, a fragment of the refusal's own message)
REFUSAL_CASES = [
    ("no_positional", _fix_nothing, (), "is required — a project under"),
    ("path_shaped_positional", _fix_nothing, ("some/path",), "looks like a path"),
    ("unknown_flag", _fix_nothing, ("example-product", "--wat"), "unknown argument: "),
    ("unknown_project", _fix_nothing, ("nope",), "no project card at "),
    ("card_without_product_path", _fix_card_without_product_path, ("example-product",), "no 'Product path:' line in "),
    (
        "empty_product_path_line",
        _fix_empty_product_path_line,
        ("example-product",),
        "is empty — the product's folder",
    ),
    (
        "product_path_is_a_file",
        _fix_product_path_is_a_file,
        ("example-product",),
        "a file is here, not a folder — Product path: in ",
    ),
    (
        "gitattributes_cannot_be_read",
        _fix_gitattributes_cannot_be_read,
        ("example-product",),
        "it cannot be read — the product is its own repository",
    ),
    (
        "gitattributes_cannot_be_written",
        _fix_gitattributes_cannot_be_written,
        ("example-product",),
        "it cannot be written — the product is its own repository",
    ),
    ("no_languages_line", _fix_no_languages, ("example-product",), "no 'Languages:' line"),
    ("sdd_is_a_directory", _fix_sdd_is_a_directory, ("example-product",), _SDD_REFUSAL),
    ("sdd_is_a_dangling_link", _fix_sdd_is_a_dangling_link, ("example-product",), _SDD_REFUSAL),
    ("sdd_is_a_looping_link", _fix_sdd_is_a_looping_link, ("example-product",), _SDD_REFUSAL),
    ("docs_is_a_file", _fix_docs_is_a_file, ("example-product",), _SDD_REFUSAL),
    ("docs_is_a_dangling_link", _fix_docs_is_a_dangling_link, ("example-product",), _SDD_REFUSAL),
    (
        "no_sdd_and_no_product_folder",
        _fix_no_sdd_and_no_product_folder,
        ("example-product",),
        "it creates no product folder itself",
    ),
    (
        "no_sdd_no_package_slug",
        _fix_no_sdd_and_no_package_slug,
        ("example-product",),
        "no 'Package slug:' line",
    ),
    (
        "no_sdd_root_is_not_a_pair",
        _fix_no_sdd_and_a_root_that_is_not_a_pair,
        ("example-product",),
        "must be `<language>=<path>` pairs",
    ),
    (
        "no_sdd_root_names_an_undeclared_language",
        _fix_no_sdd_and_a_root_for_an_undeclared_language,
        ("example-product",),
        "which `Languages:` does not declare",
    ),
    (
        "no_sdd_language_without_a_tree",
        _fix_no_sdd_and_a_language_without_a_tree,
        ("example-product",),
        "no skeleton tree for language '",
    ),
    ("sdd_without_section_3", _fix_sdd_without_section_3, ("example-product",), "§ 3 carries no parts table"),
    ("sdd_section_3_without_a_table", _fix_sdd_section_3_without_a_table, ("example-product",), "§ 3 carries no parts table"),
    ("unfilled_parts_table", _fix_unfilled_parts_table, ("example-product",), "still carries the template's placeholder rows"),
    ("no_package_slug", _fix_no_package_slug, ("example-product",), "no 'Package slug:' line"),
    ("part_slug_is_not_a_slug", _fix_part_slug_is_not_a_slug, ("example-product",), "column must be a slug"),
    ("lives_in_is_prose", _fix_lives_in_is_prose, ("example-product",), "The column is joined to the part's slug"),
    ("lives_in_escapes_the_product", _fix_lives_in_escapes_the_product, ("example-product",), "The column is joined to the part's slug"),
    ("language_root_is_not_a_pair", _fix_language_root_is_not_a_pair, ("example-product",), "must be `<language>=<path>` pairs"),
    ("language_root_names_an_undeclared_language", _fix_language_root_names_an_undeclared_language, ("example-product",), "which `Languages:` does not declare"),
    ("units_table_has_no_rows", _fix_units_table_has_no_rows, ("example-product",), "units table has no rows"),
    ("unit_path_is_not_bare", _fix_unit_path_is_not_bare, ("example-product",), "unit path"),
    ("duplicate_unit", _fix_duplicate_unit, ("example-product",), "more than once"),
    ("unit_language_is_undeclared", _fix_unit_language_is_undeclared, ("example-product",), "which the project card does not declare"),
    ("unit_kind_is_unknown", _fix_unit_kind_is_unknown, ("example-product",), "has unknown Kind"),
    ("buildable_unit_has_no_language", _fix_buildable_unit_has_no_language, ("example-product",), "buildable unit"),
    ("unit_has_no_lives_in", _fix_unit_has_no_lives_in, ("example-product",), "one unit per distinct `Lives in` value"),
    ("buildable_unit_has_no_kind_tree", _fix_buildable_unit_has_no_kind_tree, ("example-product",), "skeleton for language"),
    (
        "binary_crate_has_no_library_crate",
        _fix_binary_crate_has_no_library_crate,
        ("example-product",),
        "but the units table names no",
    ),
    (
        "binary_crate_has_no_language",
        _fix_binary_crate_has_no_language,
        ("example-product",),
        "buildable unit",
    ),
    (
        "binary_crate_has_no_lives_in",
        _fix_binary_crate_has_no_lives_in,
        ("example-product",),
        "one unit per distinct `Lives in` value",
    ),
    (
        "binary_crate_has_no_binary_tree",
        _fix_binary_crate_has_no_binary_tree,
        ("example-product",),
        "skeleton for language",
    ),
    (
        "binary_tree_lacks_the_dependency_line",
        _fix_binary_tree_lacks_the_dependency_line,
        ("example-product",),
        "cannot place the binary crate frame",
    ),
    (
        "binary_crate_at_the_product_root",
        _fix_binary_crate_at_the_product_root,
        ("example-product",),
        "is at the product root",
    ),
    (
        "crate_at_the_product_root",
        _fix_crate_at_the_product_root,
        ("example-product",),
        "sits at the product root",
    ),
    (
        "package_at_a_dot_ending_cell",
        _fix_package_at_a_dot_ending_cell,
        ("example-product",),
        "last segment is '.'",
    ),
    ("language_without_a_tree", _fix_language_without_a_tree, ("example-product",), "no skeleton tree for language '"),
    ("good_language_then_one_without_a_tree", _fix_a_good_language_then_one_without_a_tree, ("example-product",), "no skeleton tree for language '"),
    (
        "gitattributes_is_a_directory",
        _fix_gitattributes_is_a_directory,
        ("example-product",),
        _GITATTRIBUTES_REFUSAL,
    ),
    (
        "no_sdd_gitattributes_is_a_directory",
        _fix_no_sdd_and_gitattributes_is_a_directory,
        ("example-product",),
        _GITATTRIBUTES_REFUSAL,
    ),
    (
        "gitattributes_is_a_dangling_link",
        _fix_gitattributes_is_a_dangling_link,
        ("example-product",),
        _GITATTRIBUTES_REFUSAL,
    ),
    (
        "no_sdd_gitattributes_is_a_dangling_link",
        _fix_no_sdd_and_gitattributes_is_a_dangling_link,
        ("example-product",),
        _GITATTRIBUTES_REFUSAL,
    ),
]


@pytest.mark.parametrize(
    "fixture,argv,expect", [c[1:] for c in REFUSAL_CASES], ids=[c[0] for c in REFUSAL_CASES]
)
def test_a_refusal_leaves_the_whole_tree_exactly_as_it_found_it(run, fixture, argv, expect):
    fixture(run)
    before = _snapshot(run.root)

    result = run(*argv)

    assert result.returncode != 0, f"expected a refusal, got exit 0:\n{result.stdout}"
    assert expect in result.stderr, f"refused for the wrong reason:\n{result.stderr}"
    after = _snapshot(run.root)
    assert after == before, (
        "the refusal changed the tree — created: "
        f"{sorted(set(after) - set(before))}, removed: {sorted(set(before) - set(after))}, "
        f"modified: {sorted(k for k in set(before) & set(after) if before[k] != after[k])}"
    )


def test_every_refusal_the_launcher_can_raise_has_a_case_in_the_sweep():
    """The rule that makes the sweep above worth more than the cases in it. The refusals are
    read out of `launcher.sh` — every `die` in either half — so a refusal path added later with
    no case here fails this test instead of going uncovered in silence."""
    sites = _refusal_sites()
    # The floor guards the extractor, not the launcher's size.
    assert len(sites) >= 12, (
        f"only {len(sites)} refusals found in launcher.sh — the extractor has stopped seeing "
        "them, which would make this rule pass over anything"
    )

    covered = {}
    for case_id, _fixture, _argv, expect in REFUSAL_CASES:
        hits = [site for site in sites if any(expect in chunk for chunk in site.chunks)]
        assert len(hits) == 1, (
            f"case {case_id!r} expects {expect!r}, which matches {len(hits)} refusals in "
            f"launcher.sh ({hits}). Each case must name exactly one, or this rule cannot tell "
            "which refusals are actually covered."
        )
        covered.setdefault(hits[0].key, []).append(case_id)

    uncovered = [site for site in sites if site.key not in covered]
    assert not uncovered, (
        f"{len(uncovered)} refusal(s) in launcher.sh have no case in REFUSAL_CASES: {uncovered}. "
        "Add one — 'nothing is created' is an absolute, so a refusal nobody exercises is the "
        "half of it that goes unproven."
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


_TOOLS_DIR = Path(__file__).resolve().parents[3]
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


# --- the Python half plans through the house modules ------------------------------------------


def test_the_python_half_plans_through_the_planner_and_the_disk_sources():
    tree, _ = _python_tree()
    defined = {node.name for node in ast.walk(tree) if isinstance(node, ast.FunctionDef)}

    assert not defined & {"plan_tree", "kind_tree_for", "reanchor_gitignore"}
    assert {"kensai.domain.skeleton_plan", "kensai.adapters.skeleton_sources"} <= _house_imports(
        tree
    )


def test_every_function_in_the_python_half_is_annotated():
    tree, _ = _python_tree()
    unannotated = []
    for node in ast.walk(tree):
        if not isinstance(node, ast.FunctionDef):
            continue
        signature = node.args
        parameters = [
            *signature.posonlyargs,
            *signature.args,
            *signature.kwonlyargs,
            *filter(None, (signature.vararg, signature.kwarg)),
        ]
        if node.returns is None or any(parameter.annotation is None for parameter in parameters):
            unannotated.append(node.name)

    assert not unannotated


@pytest.mark.parametrize("shadow", ["kensai/__init__.py", "dataclasses.py", "re.py"])
def test_the_imports_come_from_the_handed_core(run, shadow):
    """The Python half runs from the instance root, whose own files must answer for none of its
    imports."""
    run.happy("example-product", lang="pylang")
    module = run.root / shadow
    module.parent.mkdir(parents=True, exist_ok=True)
    module.write_text(f"raise RuntimeError('imported the instance root {shadow}')\n")

    result = run("example-product")

    assert result.returncode == 0, result.stderr
    assert (run.product_root() / "main.py").is_file()


def test_the_bash_half_names_no_model_and_holds_no_way_to_detach_one():
    """A spawn needs two things a rule can see: the name of something to run, and — for a
    watcher — a way to leave it running. `claude` is word-bounded rather than flag-bounded, so
    `claude --print`, `claude -p` and a bare `claude` are all caught, which the six-string
    blocklist above (kept, and now subsumed) was not: audit mutation M13 inserted
    `MODEL_CMD="claude --print"` and a live `nohup ... &` and stayed green at 58 passed."""
    detachers = re.compile(
        r"\b(nohup|setsid|disown|coproc|caffeinate|osascript|screen|tmux|launchctl|crontab)\b"
    )
    background = re.compile(r"(?<![&>0-9])&(?!&)")
    agent_flags = re.compile(r"--(agent|permission-mode|keep-awake|bg)\b")

    offenders = []
    for lineno, line in _bash_code_lines():
        for what, pattern in (
            ("names `claude`", re.compile(r"\bclaude\b")),
            ("detaches a process", detachers),
            ("backgrounds a command", background),
            ("carries an agent/permission flag", agent_flags),
        ):
            if pattern.search(line):
                offenders.append((lineno, what, line.strip()))

    assert not offenders, f"the bash half can spawn a model: {offenders}"


_SPAWN_SHIMS = (
    "claude", "caffeinate", "nohup", "setsid", "osascript", "screen", "tmux", "launchctl", "open",
)


def _with_spawn_shims(run):
    """A PATH whose front holds a fake `claude` (and every detacher a watcher would use), each
    of which records that it ran. Catches a spawn by any spelling that resolves through PATH —
    which a source blocklist structurally cannot."""
    shim_dir = run.root / "spawn-shims"
    shim_dir.mkdir(exist_ok=True)
    marker = run.root / "spawn-marker.txt"
    for name in _SPAWN_SHIMS:
        script = shim_dir / name
        script.write_text(f'#!/bin/sh\necho "$0 $@" >> "{marker}"\n')
        script.chmod(0o755)
    env = dict(run.env)
    env["PATH"] = f"{shim_dir}{os.pathsep}{env.get('PATH', '')}"
    return env, marker


def _fixture_for_mode(run, mode):
    if mode == "refusal":
        run.project("example-product", languages="ghostlang", slug="examplepkg")
        run.sdd("products/thing")
        return ("example-product",)
    run.happy("example-product", lang="pylang")
    return ("example-product", "--dry-run") if mode == "dry_run" else ("example-product",)


@pytest.mark.parametrize("mode", ["real_run", "dry_run", "refusal"])
def test_no_run_reaches_a_model_or_a_detacher_on_PATH(run, mode):
    """The `proof` run first is not ceremony: a shim that is never reached looks exactly like a
    launcher that never spawns, so the test proves the trap is armed before trusting it empty."""
    argv = _fixture_for_mode(run, mode)
    env, marker = _with_spawn_shims(run)

    proof = subprocess.run(
        ["sh", "-c", "claude --print hello; nohup true"],
        cwd=str(run.root), env=env, capture_output=True, text=True,
    )
    assert marker.exists(), (
        f"the shims are not on the launcher's PATH, so this test proves nothing: {proof.stderr}"
    )
    marker.unlink()

    run(*argv, use_env=env)

    assert not marker.exists(), (
        f"the launcher invoked something it must never invoke:\n{marker.read_text()}"
    )


def _survivors_after(argv, env, cwd, tmp) -> tuple[subprocess.CompletedProcess, bool]:
    """Run in its own process group and ask, the moment the launcher itself exits, whether
    anything is still alive in that group. A detached watcher stays in the group it inherited,
    so this catches a spawn by any spelling at all — including one the PATH shim never sees
    because it was invoked by absolute path.

    Output goes to FILES, not pipes, and the wait is on the launcher alone. With pipes, a
    background child inherits them and `communicate()` blocks until that child exits — so the
    probe would find the group empty every time and report clean over a live spawn. Measured:
    it reported clean over a plain `sleep 2 &` before this was changed."""
    out_path, err_path = tmp / "run.out", tmp / "run.err"
    with open(out_path, "w") as out_fh, open(err_path, "w") as err_fh:
        proc = subprocess.Popen(
            argv, cwd=str(cwd), env=env, stdout=out_fh, stderr=err_fh, start_new_session=True,
        )
        proc.wait(timeout=120)
    try:
        os.killpg(proc.pid, 0)
        survivors = True
    except ProcessLookupError:
        survivors = False
    except PermissionError:
        survivors = True
    return (
        subprocess.CompletedProcess(argv, proc.returncode, out_path.read_text(), err_path.read_text()),
        survivors,
    )


@pytest.mark.parametrize("spawner_line", ["sleep 5 &", "nohup sleep 5 >/dev/null 2>&1 &"])
def test_the_process_group_probe_would_catch_a_detached_child(
    tmp_path, warm_executables, spawner_line
):
    """Same guard, for the probe below: prove it reports True for a script that does background
    something — both the naive spelling that inherits the caller's file descriptors and the
    detached one — so a False from the launcher means what it says. The two scripts come from
    `warm_executables` so the probe's `wait(timeout=120)` holds no first exec of either."""
    spawner = warm_executables.link(
        tmp_path / "spawner.sh", f"#!/bin/sh\n{spawner_line}\necho done\n")
    quiet = warm_executables.link(tmp_path / "quiet.sh", "#!/bin/sh\necho done\n")

    _, spawner_survivors = _survivors_after([str(spawner)], dict(os.environ), tmp_path, tmp_path)
    _, quiet_survivors = _survivors_after([str(quiet)], dict(os.environ), tmp_path, tmp_path)

    assert spawner_survivors, "the probe cannot see a backgrounded child — it proves nothing"
    assert not quiet_survivors, "the probe reports survivors for a script that spawns nothing"


@pytest.mark.parametrize("mode", ["real_run", "dry_run", "refusal"])
def test_the_launcher_leaves_no_process_behind(run, mode, tmp_path_factory):
    argv = _fixture_for_mode(run, mode)
    scratch = tmp_path_factory.mktemp("probe")

    result, survivors = _survivors_after([str(_SCRIPT), *argv], run.env, run.root, scratch)

    assert not survivors, (
        "something the launcher started is still running after it exited — every sibling "
        f"launcher detaches a watcher, and this one must not.\nstderr: {result.stderr}"
    )


# --- the run commits, in the product's own repo ----------------------------------------------------
#
# The launcher spawns no model, so nobody was left to commit what it wrote and the owner found the
# tree sitting uncommitted after the first two live runs. It commits through the one builder
# (`<CORE>/tools/commit_builder.py`) rather than calling git itself — same trailers as every other
# commit in the fleet, with `Surface: product-skeleton` and no `Co-Authored-By:`, because no model
# authored these bytes. The owner's call, 2026-09-03.


def _git(root, *args):
    return subprocess.run(
        ["git", "-C", str(root), *args], capture_output=True, text=True, check=True
    ).stdout


def _init_repo(root):
    """`root` as a git repository of its own, holding one seed commit."""
    root.mkdir(parents=True, exist_ok=True)
    for args in (["init", "-q"], ["config", "user.email", "t@t"], ["config", "user.name", "t"]):
        _git(root, *args)
    (root / "README.md").write_text("product\n")
    _git(root, "add", "README.md")
    _git(root, "commit", "-qm", "seed")
    return root


def _init_product_repo(run, product_path="products/thing"):
    return _init_repo(run.product_root(product_path))


def _log(root, fmt="%B"):
    return subprocess.run(
        ["git", "-C", str(root), "log", "-1", f"--format={fmt}"], capture_output=True, text=True
    ).stdout


def _committed_files(root):
    """The paths the last commit touched, sorted."""
    return sorted(
        subprocess.run(
            ["git", "-C", str(root), "show", "--name-only", "--format=", "HEAD"],
            capture_output=True,
            text=True,
            check=True,
        ).stdout.split()
    )


def test_the_run_commits_what_it_wrote_in_the_product_repo(run):
    root = _init_product_repo(run)
    run.happy("example-product", lang="pylang")

    result = run("example-product")

    assert result.returncode == 0, result.stderr
    tracked = subprocess.run(
        ["git", "-C", str(root), "ls-files"], capture_output=True, text=True
    ).stdout.split()
    # What the launcher wrote is committed. The fixture's own docs/SDD.md is not, and must not be:
    # the launcher commits what it wrote, not whatever happened to be lying around.
    assert "main.py" in tracked
    assert "src/connect-unit/.gitkeep" in tracked
    assert "docs/SDD.md" not in tracked


def test_the_commit_carries_surface_product_skeleton_and_no_model(run):
    root = _init_product_repo(run)
    run.happy("example-product", lang="pylang")

    assert run("example-product").returncode == 0

    message = _log(root)
    assert "Surface: product-skeleton" in message
    assert "Co-Authored-By:" not in message
    assert "Role: Product" in message


def test_the_commit_carries_the_products_own_finish_line_directional(run):
    root = _init_product_repo(run)
    run.happy("example-product", lang="pylang")

    assert run("example-product").returncode == 0

    assert "Finish-line: example-product" in _log(root)


def test_the_commit_body_names_the_launchers_path(run):
    root = _init_product_repo(run)
    run.happy("example-product", lang="pylang")

    assert run("example-product").returncode == 0

    assert (
        f"Written by {_LAUNCHER_PATH}, run by the owner after the foundation step settled. No "
        "model ran: language frames are copied from <CORE>/templates/skeleton-templates/, and "
        "the product's own SDD section 3 determines each unit's path, language and kind."
    ) in _log(root)


_NO_SDD_BODY = (
    f"Written by {_LAUNCHER_PATH}, run by the owner. No model ran: language frames are copied "
    "from <CORE>/templates/skeleton-templates/. The product has no docs/SDD.md, so each frame "
    "sits at the folder the card's Language roots: names for its language, or at the product "
    "root, and no part directory is made."
)


def _assert_no_sdd_commit(root, subject):
    assert _log(root, "%s").strip() == subject
    lines = _log(root).splitlines()
    assert _NO_SDD_BODY in lines
    assert (
        "Finish-line: example-product — progress: the product has the frame its declared "
        "languages call for"
    ) in lines
    assert "Role: Product" in lines
    assert "Surface: product-skeleton" in lines
    assert not any(line.startswith("Co-Authored-By:") for line in lines)


def test_the_no_sdd_commit_claims_no_sdd_and_no_parts(run):
    root = _init_product_repo(run)
    # Card order is not alphabetical here, a README-only language is copied from nowhere, and the
    # combined .gitignore is committed without being counted.
    _card_with_no_sdd(run, languages="zlang, shelllang, pylang", roots="zlang=z")
    run.tree("zlang", files={"z.txt": "z\n", ".gitignore": "dist/\n"})
    run.tree("shelllang", readme_only=True)

    result = run("example-product")

    assert result.returncode == 0, result.stderr
    _assert_no_sdd_commit(root, "skeleton: 2 files, from: zlang, pylang")
    assert _committed_files(root) == [".gitattributes", ".gitignore", "main.py", "z/z.txt"]


def test_a_no_sdd_commit_with_every_frame_built_counts_no_file_and_no_tree(run):
    root = _init_product_repo(run)
    _card_with_no_sdd(run)
    run.tree("pylang", files={".gitignore": "dist/\n"})
    (root / "main.py").write_text("print('mine')\n")

    result = run("example-product")

    assert result.returncode == 0, result.stderr
    _assert_no_sdd_commit(root, "skeleton: 0 files, from: no tree")
    assert _committed_files(root) == [".gitattributes", ".gitignore"]


def test_the_sdd_commit_keeps_its_subject_and_directional(run):
    root = _init_product_repo(run)
    run.happy("example-product", lang="pylang")

    assert run("example-product").returncode == 0

    assert _log(root, "%s").strip() == "skeleton: 3 files and 1 part directories, from: pylang"
    assert (
        "Finish-line: example-product — progress: the product has the frame its declared "
        "languages call for and a directory per part its SDD names"
    ) in _log(root).splitlines()


def test_no_marker_line_reaches_the_owner(run):
    _init_product_repo(run)
    run.happy("example-product", lang="pylang")

    result = run("example-product")

    assert result.returncode == 0, result.stderr
    assert "__SKELETON_" not in result.stdout


def test_a_dry_run_commits_nothing(run):
    root = _init_product_repo(run)
    run.happy("example-product", lang="pylang")
    head = _log(root, "%H")

    result = run("example-product", "--dry-run")

    assert result.returncode == 0, result.stderr
    assert _log(root, "%H") == head


def test_a_run_that_writes_nothing_makes_no_commit(run):
    """Re-running on a product that already has its skeleton changes no file, so there is nothing to
    commit and an empty commit would be a lie about what happened."""
    root = _init_product_repo(run)
    run.happy("example-product", lang="pylang")
    assert run("example-product").returncode == 0
    head = _log(root, "%H")

    second = run("example-product")

    assert second.returncode == 0, second.stderr
    assert _log(root, "%H") == head


def test_the_commit_stages_only_what_the_launcher_wrote(run):
    """The product may hold the owner's own uncommitted work; the run must not sweep it in."""
    root = _init_product_repo(run)
    run.happy("example-product", lang="pylang")
    (root / "mine.txt").write_text("not the launcher's\n")

    assert run("example-product").returncode == 0

    status = subprocess.run(
        ["git", "-C", str(root), "status", "--porcelain"], capture_output=True, text=True
    ).stdout
    assert "mine.txt" in status


def test_a_product_that_is_not_a_git_repo_still_gets_its_tree(run):
    """The tree is the job; the commit is bookkeeping on top of it. A product with no repo yet keeps
    what was written and is told the commit did not happen, rather than losing the run."""
    run.happy("example-product", lang="pylang")

    result = run("example-product")

    assert (run.product_root() / "main.py").is_file()
    assert "commit" in (result.stdout + result.stderr).lower()


def test_the_python_heredoc_is_never_nested_in_a_substitution():
    """The landmine that cost a full implementation pass, 2026-09-03.

    Inside `$( )` or `< <( )`, bash keeps parsing the body of a quoted heredoc and chokes on an ODD
    number of backticks in it. The Python half's comments carry 97. The failure passes `bash -n`
    and appears only at runtime as `bad substitution: no closing )`, which names neither the
    heredoc nor the backtick — so the obvious shape for handing the written paths back to the shell
    is a trap that looks correct and is not.

    The launcher's answer is a pipe off a brace group, which does no such re-parse. This holds it
    there: an editor reaching for `$(locked_python.sh - ... <<'PYEOF')` gets told why it will not
    work rather than discovering it from a runtime message about a paren nobody wrote."""
    text = _SCRIPT.read_text()
    opener = re.search(
        r"^(?P<prefix>.*)\"\$CORE_DIR/tools/locked_python.sh\" - .*<<'PYEOF'$", text, re.MULTILINE
    )
    assert opener, "the Python half no longer opens with a `locked_python.sh - ... <<'PYEOF'` line"
    prefix = opener.group("prefix")

    assert "$(" not in prefix and "<(" not in prefix, (
        f"the Python heredoc is nested inside a substitution: {prefix!r}. Bash re-parses the "
        "heredoc body there and an odd backtick count in the Python half's comments breaks the "
        "launcher at runtime while `bash -n` still passes. Pipe off a brace group instead."
    )


def test_the_two_halves_spell_the_markers_the_same_way():
    """The path handover is a string contract across a language boundary: Python prints the marker,
    bash matches it. Nothing but this test connects the two spellings, and a mismatch would mean a
    run that writes the tree and silently commits nothing."""
    text = _SCRIPT.read_text()
    _, body = _halves()

    for marker in ("__SKELETON_PATH__", "__SKELETON_SUMMARY__", "__SKELETON_SHAPE__"):
        assert marker in body, f"the Python half no longer emits {marker}"
        after = text[text.index("\nPYEOF") :]
        assert marker in after, f"the shell half no longer reads {marker}"


# --- characterization: the bare-path refusals no test reached (refactor sweep, 2026-09-23) ------
# The Lives in refusal is covered above; the same bare-path rule also guards a Language roots
# destination and a units-table path, and nothing exercised either. These pin today's refusal
# for each, on both halves of the rule: a path the pattern rejects, and one that climbs out.


@pytest.mark.parametrize("dest", ["../out", "ui dir"])
def test_a_language_root_that_is_not_a_bare_path_is_refused(run, dest):
    run.project("example-product", languages="tslang", slug="examplepkg", roots=f"tslang={dest}")
    run.sdd("products/thing")
    run.tree("tslang", files={"package.json": "{}\n"})

    result = run("example-product")

    assert result.returncode != 0
    assert "Language roots" in result.stderr
    assert "not a bare product-root-relative path" in result.stderr
    assert _files_under(run.product_root()) == {"docs", "docs/SDD.md"}


@pytest.mark.parametrize("unit", ["../escape", "crates/a b"])
def test_a_units_table_path_that_is_not_a_bare_path_is_refused(run, unit):
    run.project("example-product", languages="Rust", slug="example-product")
    # The parts row stays bare so the Lives in refusal does not fire first; the unit row alone is bad.
    run.sdd(rows=(("reader", "crates/reader"),), units=((unit, "Rust", "crate"),))
    run.tree("rust/crate", files={"Cargo.toml": "__UNIT__\n"})

    result = run("example-product")

    assert result.returncode != 0
    assert f"unit path {unit!r} must be bare and relative to the product root" in result.stderr
    assert _files_under(run.product_root()) == {"docs", "docs/SDD.md"}


def test_product_skeleton_runs_no_python3(run, tmp_path):
    run.project("example-product", languages="Shell", slug="example-product")
    run.sdd(
        rows=(("acceptance", "checks"),),
        units=(("checks", "Shell", "directory"),),
    )
    run.tree("shell", files={"tests/unit/test_the_harness_runs.sh": "exit 0\n"})
    path, marker = python3_that_only_fails(tmp_path, run.env["PATH"])
    run.env["PATH"] = path

    result = run("example-product")

    assert result.returncode == 0, result.stderr
    assert (run.product_root() / "checks").is_dir()
    assert python3_calls_outside_uv(marker) == []


# --- a product with no SDD is built from the card ----------------------------------------------


def _sdd_refusal(run, what_is_there):
    return (
        f"product-skeleton: {_sdd_path(run)}: {what_is_there} — the skeleton launcher reads the "
        "SDD only from a file at this path, and builds from the card alone only when nothing is "
        "at this path"
    )


@pytest.mark.parametrize(
    "fixture,what_is_there",
    [
        (_fix_sdd_is_a_directory, "a directory is here, not a file"),
        (_fix_sdd_is_a_dangling_link, "a link is here, and it leads to nothing"),
        (_fix_sdd_is_a_link_through_a_file, "a link is here, and it leads to nothing"),
        (_fix_sdd_is_a_looping_link, "a link is here, and it loops"),
        (_fix_docs_is_a_file, "docs is a file, not a folder"),
        (_fix_docs_is_a_dangling_link, "docs is a link, and it leads to nothing"),
        (_fix_docs_is_a_link_through_a_file, "docs is a link, and it leads to nothing"),
        (_fix_docs_is_a_looping_link, "docs is a link, and it loops"),
        (_fix_docs_is_a_link_to_a_file, "docs is a link to a file, not a folder"),
        (_fix_docs_is_a_link_with_a_name_too_long, "docs is a link, and it cannot be followed"),
        (_fix_docs_is_a_pipe, "docs is not a folder"),
        (_fix_docs_is_a_link_to_a_pipe, "docs is not a folder"),
        (_fix_docs_is_a_link_to_a_device, "docs is not a folder"),
        (_fix_sdd_is_a_pipe, "something other than a file is here"),
    ],
)
def test_an_sdd_path_that_cannot_be_read_as_the_sdd_is_refused_saying_what_is_there(
    run, fixture, what_is_there
):
    fixture(run)

    result = run("example-product")

    assert result.returncode == 1
    assert _sdd_refusal(run, what_is_there) in result.stderr.splitlines()
    assert "not found" not in result.stderr
    assert "No such file" not in result.stderr


def test_a_docs_folder_that_cannot_be_searched_is_refused(run):
    if os.geteuid() == 0:
        pytest.skip("the superuser searches every folder")
    product = _card_with_no_sdd(run)
    docs = product / "docs"
    docs.mkdir()
    mode = docs.stat().st_mode
    docs.chmod(0)
    try:
        result = run("example-product")
    finally:
        docs.chmod(mode)

    assert result.returncode == 1
    expected = _sdd_refusal(run, "a folder on the way to it cannot be searched")
    assert expected in result.stderr.splitlines()
    assert _files_under(product) == {"docs"}


def test_a_docs_link_behind_a_folder_that_cannot_be_searched_is_refused(run):
    if os.geteuid() == 0:
        pytest.skip("the superuser searches every folder")
    product = _card_with_no_sdd(run)
    locked = product / "locked"
    (locked / "docs").mkdir(parents=True)
    (product / "docs").symlink_to("locked/docs")
    mode = locked.stat().st_mode
    locked.chmod(0)
    try:
        result = run("example-product")
    finally:
        locked.chmod(mode)

    assert result.returncode == 1
    expected = _sdd_refusal(run, "docs is a link, and it cannot be followed")
    assert expected in result.stderr.splitlines()
    assert not (product / "main.py").exists()


def test_a_docs_link_to_a_folder_is_read_as_a_folder(run):
    product = _card_with_no_sdd(run)
    (product / "papers").mkdir()
    (product / "docs").symlink_to("papers")

    result = run("example-product", "--dry-run")

    assert result.returncode == 0, result.stderr
    assert "docs" not in result.stderr


def test_the_launcher_no_longer_says_nothing_can_be_under_docs():
    assert "nothing can be under it" not in _SCRIPT.read_text()


def _card_path(run):
    return run.root / "system" / "projects" / "example-product" / "project.md"


def _assert_refused_as_a_file(run, result):
    assert result.returncode == 1
    refusal = (
        f"product-skeleton: {run.product_root()}: a file is here, not a folder — Product path: "
        f"in {_card_path(run)} must name the product's folder. Correct it, and run again."
    )
    assert refusal in result.stderr.splitlines()
    for unwanted in ("docs/SDD.md", "cannot be looked up", "not found", "No such file"):
        assert unwanted not in result.stderr


@pytest.mark.parametrize(
    "fixture", [_fix_product_path_is_a_file, _fix_product_path_is_a_link_to_a_file]
)
def test_a_product_path_that_names_a_file_is_refused_naming_it_and_the_card(run, fixture):
    fixture(run)

    result = run("example-product")

    _assert_refused_as_a_file(run, result)


@pytest.mark.parametrize("flags", [(), ("--dry-run",)], ids=["real", "dry_run"])
@pytest.mark.parametrize("slashes", ["/", "///"], ids=["one_slash", "three_slashes"])
@pytest.mark.parametrize(
    "fixture", [_fix_product_path_is_a_file, _fix_product_path_is_a_link_to_a_file]
)
def test_a_product_path_naming_a_file_with_trailing_slashes_is_refused_the_same_way(
    run, fixture, slashes, flags
):
    fixture(run)
    run.project("example-product", product_path=f"products/thing{slashes}", slug="examplepkg")
    before = _snapshot(run.root)

    result = run("example-product", *flags)

    _assert_refused_as_a_file(run, result)
    assert "DRY RUN" not in result.stdout
    assert _snapshot(run.root) == before


def test_a_product_folder_written_with_a_trailing_slash_is_still_built(run):
    run.happy("example-product", product_path="products/thing/")

    result = run("example-product")

    assert result.returncode == 0, result.stderr
    assert (run.product_root() / "src" / "connect-unit").is_dir()


def test_a_card_with_no_languages_line_hears_that_before_its_product_path_names_a_file(run):
    _fix_product_path_is_a_file(run)
    run.project("example-product", languages=None)

    result = run("example-product")

    assert result.returncode == 1
    assert "no 'Languages:' line" in result.stderr
    assert "a file is here" not in result.stderr


_NO_PRODUCT_PATH_LINE = (
    "product-skeleton: no 'Product path:' line in {card} — the product's folder, where the "
    "skeleton lands, is named only by that line, so this run cannot proceed without one"
)
_EMPTY_PRODUCT_PATH_LINE = (
    "product-skeleton: the 'Product path:' line in {card} is empty — the product's folder, where "
    "the skeleton lands, is named only by that line, so this run cannot proceed without a value"
)


@pytest.mark.parametrize(
    "line,message",
    [
        ("", _NO_PRODUCT_PATH_LINE),
        ("**Product path:**\n", _EMPTY_PRODUCT_PATH_LINE),
        ("**Product path:**   \n", _EMPTY_PRODUCT_PATH_LINE),
        ("**Product path:** <!-- where the product is -->\n", _EMPTY_PRODUCT_PATH_LINE),
    ],
    ids=["no_line", "bare", "only_spaces", "only_a_comment"],
)
def test_a_card_that_names_no_product_folder_is_told_which_way(run, line, message):
    run.project(
        "example-product",
        card=f"# example-product\n\n{line}**Languages:** pylang\n**Package slug:** thing\n"
        "**Behave:** none — a test card\n",
    )

    result = run("example-product")

    assert result.returncode == 1
    assert result.stderr == message.format(card=_card_path(run)) + "\n"
    assert "SDD" not in result.stderr


def test_the_comment_above_the_product_path_read_names_no_sdd():
    lines = _SCRIPT.read_text().splitlines()
    read_at = next(
        index
        for index, line in enumerate(lines)
        if not line.startswith("#") and r"\*\*Product path:\*\*" in line
    )
    above = []
    for line in reversed(lines[:read_at]):
        if not line.startswith("#"):
            break
        above.append(line)

    assert len(above) > 1, "no comment stands directly above the Product path: read"
    assert not [line for line in above if "SDD" in line]


@pytest.mark.parametrize(
    "fixture,refusal",
    [
        (_fix_card_without_product_path, "no 'Product path:' line in "),
        (_fix_empty_product_path_line, "is empty — the product's folder"),
        (_fix_product_path_is_a_file, "a file is here, not a folder — Product path: in "),
        (_fix_product_path_is_a_link_to_a_file, "a file is here, not a folder — Product path: in "),
    ],
    ids=["no_line", "empty_line", "a_file", "a_link_to_a_file"],
)
def test_a_product_path_refusal_fires_under_dry_run_and_lists_nothing(run, fixture, refusal):
    """The spec's CP-932 holds every refusal to firing under `--dry-run` as under a real run. These
    are the refusals this change gives `Product path:`; the sweep runs each one real only."""
    fixture(run)
    before = _snapshot(run.root)

    result = run("example-product", "--dry-run")

    assert result.returncode == 1
    assert refusal in result.stderr
    assert "DRY RUN" not in result.stdout
    assert _snapshot(run.root) == before


def test_a_missing_product_folder_with_no_sdd_is_refused_naming_it_and_the_card(run):
    _fix_no_sdd_and_no_product_folder(run)
    card = run.root / "system" / "projects" / "example-product" / "project.md"

    result = run("example-product")

    assert result.returncode == 1
    assert (
        f"product-skeleton: {run.product_root()}: not a folder — the product has no docs/SDD.md, "
        "so the skeleton launcher builds from the card inside this folder, and it creates no "
        "product folder itself. Make the folder, or correct Product path: in "
        f"{card}, and run again."
    ) in result.stderr.splitlines()
    assert not run.product_root().exists()


def test_with_no_sdd_a_language_root_gets_the_frame(run):
    product = _card_with_no_sdd(run, roots="pylang=app")

    result = run("example-product")

    assert result.returncode == 0, result.stderr
    assert _files_under(product) == {"app", "app/main.py"}


def test_with_no_sdd_and_no_roots_the_frame_lands_at_the_product_root(run):
    product = _card_with_no_sdd(run)

    result = run("example-product")

    assert result.returncode == 0, result.stderr
    assert _files_under(product) == {"main.py"}


def test_with_no_sdd_each_language_is_placed_in_card_order_at_its_own_place(run):
    product = _card_with_no_sdd(run, languages="pylang, jslang", roots="jslang=ui, pylang=.")
    run.tree("jslang", files={"main.py": "from the second tree\n", "main.js": "1\n"})

    result = run("example-product")

    assert result.returncode == 0, result.stderr
    assert _files_under(product) == {"main.py", "ui", "ui/main.py", "ui/main.js"}
    assert result.stdout.index("Copied pylang tree.") < result.stdout.index("Copied jslang tree.")


def test_a_linked_sdd_that_resolves_to_a_file_is_read(run):
    run.happy("example-product", lang="pylang")
    sdd = _sdd_path(run)
    sdd.rename(sdd.with_name("real.md"))
    sdd.symlink_to("real.md")

    result = run("example-product")

    assert result.returncode == 0, result.stderr
    assert (run.product_root() / "src" / "connect-unit" / ".gitkeep").is_file()


def test_with_no_sdd_a_built_frame_is_reported_and_left(run):
    product = _card_with_no_sdd(run)
    run.tree("pylang", files={"errors.py": ""})
    (product / "main.py").write_text("print('mine')\n")

    result = run("example-product")

    assert result.returncode == 0, result.stderr
    assert (
        "pylang frame at .: already built (main.py is there) — none of it is placed"
        in result.stdout.splitlines()
    )
    assert _files_under(product) == {"main.py"}
    assert (product / "main.py").read_text() == "print('mine')\n"


def test_with_no_sdd_the_products_gitignore_is_kept_and_appended_to(run):
    product = _card_with_no_sdd(run)
    run.tree("pylang", files={".gitignore": "/dist\n"})
    (product / ".gitignore").write_text("mine/\n")

    result = run("example-product")

    assert result.returncode == 0, result.stderr
    text = (product / ".gitignore").read_text()
    assert text.startswith("mine/\n")
    assert text.endswith("/dist\n")


def test_with_no_sdd_a_readme_only_language_is_skipped(run):
    product = _card_with_no_sdd(run, languages="shelllang")
    run.tree("shelllang", readme_only=True)

    result = run("example-product")

    assert result.returncode == 0, result.stderr
    assert "shelllang: README-only skeleton — skipped" in result.stdout.splitlines()
    assert _files_under(product) == set()


def test_a_no_sdd_dry_run_lists_files_and_no_part_directory(run):
    product = _card_with_no_sdd(run, roots="pylang=app")

    result = run("example-product", "--dry-run")

    assert result.returncode == 0, result.stderr
    listing = result.stdout[result.stdout.index("DRY RUN — would create:") :].splitlines()
    assert listing == ["DRY RUN — would create:", "  file: app/main.py", "  dir: app"]
    assert _files_under(product) == set()


@pytest.mark.parametrize("argv", [("example-product",), ("example-product", "--dry-run")])
def test_a_no_sdd_run_leaves_the_card_byte_for_byte(run, argv):
    _card_with_no_sdd(run, roots="pylang=app")
    card = run.root / "system" / "projects" / "example-product" / "project.md"
    before = card.read_bytes()

    result = run(*argv)

    assert result.returncode == 0, result.stderr
    assert card.read_bytes() == before


# =====================================================================================
# The union rule — an external product only
# =====================================================================================

_RULE = "CHANGELOG.md merge=union"
_UNION_LINES = (
    f"# Added by the product-skeleton launcher — every changelog merges by union\n{_RULE}\n"
).encode()


def _gitattributes(product):
    return product / ".gitattributes"


def _run_ok(run, *flags, use_env=None):
    result = run("example-product", *flags, use_env=use_env)
    assert result.returncode == 0, result.stderr
    return result


def _gitattributes_lines(result):
    """What the launcher printed about `.gitattributes`: git's own report of the commit aside."""
    return [
        line
        for line in result.stdout.splitlines()
        if ".gitattributes" in line and not line.startswith(" create mode ")
    ]


def _build_every_frame(product):
    """What `run.happy` would place is already there, part directory included."""
    (product / "main.py").write_text("print('mine')\n")
    (product / "src" / "connect-unit").mkdir(parents=True)
    (product / "src" / "connect-unit" / "code.py").write_text("code\n")


def test_an_external_product_with_no_gitattributes_gets_the_two_lines(run):
    product = _external_product(run, with_sdd=True)

    _run_ok(run)

    assert _gitattributes(product).read_bytes() == _UNION_LINES


def test_an_external_product_built_from_the_card_alone_gets_the_two_lines_too(run):
    product = _external_product(run, with_sdd=False)

    _run_ok(run)

    assert _gitattributes(product).read_bytes() == _UNION_LINES


def test_an_external_products_own_gitattributes_is_kept_and_followed_by_the_rule(run):
    product = _external_product(run, with_sdd=True)
    _gitattributes(product).write_bytes(b"*.png binary")

    _run_ok(run)

    assert _gitattributes(product).read_bytes() == b"*.png binary\n" + _UNION_LINES


def test_a_rerun_leaves_gitattributes_byte_for_byte(run):
    product = _external_product(run, with_sdd=True)
    _gitattributes(product).write_bytes(b"*.png binary")
    _run_ok(run)
    after_the_first = _gitattributes(product).read_bytes()

    _run_ok(run)

    assert after_the_first == b"*.png binary\n" + _UNION_LINES
    assert _gitattributes(product).read_bytes() == after_the_first


def test_a_product_inside_the_instance_gets_no_gitattributes(run):
    _init_repo(run.root)
    run.happy()

    _assert_the_instances_gitattributes_covers_the_product(run)


def test_a_product_inside_the_instance_and_without_an_sdd_gets_none_either(run):
    _init_repo(run.root)
    _card_with_no_sdd(run)

    _assert_the_instances_gitattributes_covers_the_product(run)


def _assert_the_instances_gitattributes_covers_the_product(run):
    """A run on a product inside the instance changes no `.gitattributes` and prints no line."""
    (run.root / ".gitattributes").write_bytes(b"CHANGELOG.md merge=union\n")
    own = _gitattributes(run.product_root())
    own.write_bytes(b"*.png binary\n")

    result = _run_ok(run)

    assert (run.product_root() / "main.py").is_file()
    assert own.read_bytes() == b"*.png binary\n"
    assert (run.root / ".gitattributes").read_bytes() == b"CHANGELOG.md merge=union\n"
    assert _gitattributes_lines(result) == []


def test_an_absolute_product_that_is_its_own_repository_is_external(run, tmp_path_factory):
    _init_repo(run.root)
    product = _init_repo(tmp_path_factory.mktemp("outside"))
    run.project("example-product", product_path=str(product), slug="examplepkg")
    run.tree("pylang", files={"main.py": "print(1)\n"})

    _run_ok(run)

    assert _gitattributes(product).read_bytes() == _UNION_LINES


def test_a_relative_product_that_is_its_own_repository_is_external(run):
    _init_repo(run.root)
    product = _external_product(run, with_sdd=False)

    _run_ok(run)

    assert _gitattributes(product).read_bytes() == _UNION_LINES
    assert not _gitattributes(run.root).exists()


def test_a_product_reached_through_a_link_to_its_repository_is_external(run, tmp_path_factory):
    product = _init_repo(tmp_path_factory.mktemp("outside"))
    linked = tmp_path_factory.mktemp("links") / "product"
    linked.symlink_to(product)
    run.project("example-product", product_path=str(linked), slug="examplepkg")
    run.tree("pylang", files={"main.py": "print(1)\n"})

    _run_ok(run)

    assert _gitattributes(product).read_bytes() == _UNION_LINES


def test_a_product_in_no_repository_gets_none(run):
    _card_with_no_sdd(run)

    result = _run_ok(run)

    assert (run.product_root() / "main.py").is_file()
    assert not _gitattributes(run.product_root()).exists()
    assert _gitattributes_lines(result) == []


def test_a_product_below_the_top_of_another_repository_gets_none_and_prints_nothing(
    run, tmp_path_factory
):
    other = _init_repo(tmp_path_factory.mktemp("other"))
    product = other / "sub"
    product.mkdir()
    run.project("example-product", product_path=str(product), slug="examplepkg")
    run.tree("pylang", files={"main.py": "print(1)\n"})

    result = _run_ok(run)

    assert (product / "main.py").is_file()
    assert not _gitattributes(product).exists()
    assert not _gitattributes(other).exists()
    assert _gitattributes_lines(result) == []


def test_a_linked_worktree_of_the_instances_repository_counts_as_inside(run, tmp_path_factory):
    _init_repo(run.root)
    worktree = tmp_path_factory.mktemp("linked") / "product"
    _git(run.root, "worktree", "add", "-q", str(worktree))
    run.project("example-product", product_path=str(worktree), slug="examplepkg")
    run.tree("pylang", files={"main.py": "print(1)\n"})

    result = _run_ok(run)

    assert (worktree / "main.py").is_file()
    assert not _gitattributes(worktree).exists()
    assert _gitattributes_lines(result) == []


@pytest.mark.parametrize(
    "with_sdd,subject",
    [
        (True, "skeleton: 0 files and 0 part directories, from: no tree"),
        (False, "skeleton: 0 files, from: no tree"),
    ],
    ids=["sdd", "no_sdd"],
)
def test_the_rule_is_ensured_when_every_frame_is_already_built(run, with_sdd, subject):
    product = _external_product(run, with_sdd=with_sdd)
    _build_every_frame(product)

    _run_ok(run)

    assert _gitattributes(product).read_bytes() == _UNION_LINES
    assert _log(product, "%s").strip() == subject
    assert _committed_files(product) == [".gitattributes"]


def test_a_trimmed_rule_line_leaves_the_file_untouched(run):
    product = _external_product(run, with_sdd=False)
    held = f"*.png binary\n  {_RULE}  \n*.gif binary".encode()
    _gitattributes(product).write_bytes(held)

    _run_ok(run)

    assert _gitattributes(product).read_bytes() == held


@pytest.mark.parametrize(
    "held",
    [b"*.png binary\r\n# caf\xe9 \xff\r\n", f"*.png binary\r\n{_RULE}\r\n".encode() + b"# \xff"],
    ids=["appended", "untouched"],
)
def test_crlf_and_non_utf8_bytes_in_gitattributes_are_kept(run, held):
    product = _external_product(run, with_sdd=False)
    _gitattributes(product).write_bytes(held)

    _run_ok(run)

    expected = held if _RULE.encode() in held else held + _UNION_LINES
    assert _gitattributes(product).read_bytes() == expected


def test_a_gitattributes_that_links_to_a_file_gets_the_rule_through_the_link(run):
    product = _external_product(run, with_sdd=False)
    (product / "attributes").write_bytes(b"*.png binary\n")
    _gitattributes(product).symlink_to("attributes")

    _run_ok(run)

    assert _gitattributes(product).is_symlink()
    assert (product / "attributes").read_bytes() == b"*.png binary\n" + _UNION_LINES


@pytest.mark.parametrize(
    "own", [b"dist/\r\nmine\r\n", b"# caf\xe9\r\ndist/\r\n"], ids=["crlf", "not_utf8"]
)
def test_a_products_crlf_gitignore_is_kept_byte_for_byte(run, own):
    _card_with_no_sdd(run)
    run.tree("pylang", files={".gitignore": "dist/\nbuild/\n"})
    (run.product_root() / ".gitignore").write_bytes(own)

    _run_ok(run)

    written = (run.product_root() / ".gitignore").read_bytes()
    assert written.startswith(own)
    assert written[len(own):] == (
        b"\n# Added by the product-skeleton launcher \xe2\x80\x94 what the pylang toolchain "
        b"generates\nbuild/\n"
    )


@pytest.mark.parametrize(
    "block,obstacle",
    [
        (lambda path: path.mkdir(), "a directory is here, not a file"),
        (lambda path: path.symlink_to("nowhere"), "a link is here, and it leads to nothing"),
        (lambda path: path.symlink_to(path.name), "a link is here, and it loops"),
        (lambda path: os.mkfifo(path), "something other than a file is here"),
    ],
    ids=["directory", "dangling_link", "looping_link", "pipe"],
)
def test_a_gitattributes_path_that_cannot_hold_the_rule_is_refused_naming_it(run, block, obstacle):
    product = _external_product(run, with_sdd=False)
    block(_gitattributes(product))

    result = run("example-product", "--dry-run")

    assert result.returncode == 1
    assert result.stderr.endswith(
        f"product-skeleton: {_gitattributes(product)}: {obstacle} — the product is its own "
        f"repository, so the skeleton launcher keeps {_RULE} in a .gitattributes file at this "
        "path, and it writes nothing while something else holds it\n"
    )
    assert not (product / "main.py").exists()


@pytest.mark.parametrize(
    "card,expected",
    [
        ({"slug": None}, "no 'Package slug:' line"),
        ({"languages": "pylang, ghostlang"}, "no skeleton tree for language 'ghostlang'"),
    ],
    ids=["a_card_refusal", "the_last_older_refusal"],
)
@pytest.mark.parametrize(
    "mode",
    [None, _UNREADABLE, _UNWRITABLE],
    ids=["a_directory", "an_unreadable_file", "an_unwritable_file"],
)
def test_an_older_refusal_still_speaks_first(run, card, expected, mode):
    product = _init_product_repo(run)
    _card_with_no_sdd(run, **card)
    if mode is None:
        _gitattributes(product).mkdir()
    else:
        _skip_under_the_superuser()
        _held_attributes(product, mode)

    result = run("example-product")

    assert result.returncode == 1
    assert expected in result.stderr
    assert ".gitattributes" not in result.stderr


_GITATTRIBUTES_STATES = {
    "no_file": None,
    "own_lines": b"*.png binary\n",
    "holds_the_rule": f"{_RULE}\n".encode(),
}


@pytest.mark.parametrize(
    "state,line",
    [
        ("no_file", f"  would create .gitattributes: {_RULE}"),
        ("own_lines", f"  would append to .gitattributes: {_RULE}"),
        ("holds_the_rule", f"  .gitattributes: already carries {_RULE}"),
    ],
)
def test_the_dry_run_lines_for_gitattributes(run, state, line):
    product = _external_product(run, with_sdd=False)
    held = _GITATTRIBUTES_STATES[state]
    if held is not None:
        _gitattributes(product).write_bytes(held)
    before = _snapshot(product)

    result = _run_ok(run, "--dry-run")

    assert _gitattributes_lines(result) == [line]
    assert not line.lstrip().startswith(("file:", "dir:"))
    assert _snapshot(product) == before


@pytest.mark.parametrize(
    "state,line",
    [
        ("no_file", f"Wrote .gitattributes: {_RULE}"),
        ("own_lines", f"Appended to .gitattributes: {_RULE}"),
        ("holds_the_rule", f".gitattributes: already carries {_RULE} — untouched"),
    ],
)
def test_the_real_run_lines_for_gitattributes(run, state, line):
    product = _external_product(run, with_sdd=False)
    held = _GITATTRIBUTES_STATES[state]
    if held is not None:
        _gitattributes(product).write_bytes(held)

    result = _run_ok(run)

    assert _gitattributes_lines(result) == [line]


def test_an_appended_gitattributes_is_in_the_runs_commit(run):
    product = _external_product(run, with_sdd=False)
    _gitattributes(product).write_bytes(b"*.png binary\n")
    _git(product, "add", ".gitattributes")
    _git(product, "commit", "-qm", "own attributes")

    _run_ok(run)

    assert _committed_files(product) == [".gitattributes", "main.py"]
    assert _git(product, "status", "--porcelain") == ""


@pytest.mark.parametrize("built", [True, False], ids=["every_frame_built", "a_frame_to_place"])
def test_an_untouched_gitattributes_is_not_staged(run, built):
    product = _external_product(run, with_sdd=False)
    _gitattributes(product).write_bytes(f"{_RULE}\n".encode())
    if built:
        (product / "main.py").write_text("print('mine')\n")
    seed = _git(product, "rev-parse", "HEAD")

    _run_ok(run)

    assert "?? .gitattributes\n" in _git(product, "status", "--porcelain")
    if built:
        assert _git(product, "rev-parse", "HEAD") == seed
    else:
        assert _committed_files(product) == ["main.py"]


@pytest.mark.parametrize("flags", [(), ("--dry-run",)], ids=["real_run", "dry_run"])
def test_an_external_run_leaves_the_card_byte_for_byte(run, flags):
    _external_product(run, with_sdd=False)
    card = run.root / "system" / "projects" / "example-product" / "project.md"
    before = card.read_bytes()

    _run_ok(run, *flags)

    assert card.read_bytes() == before


def _attributes_behind(product, linked, mode):
    """The file that holds the product's attributes, at `mode`: `.gitattributes` itself, or the
    file it links to."""
    if not linked:
        return _held_attributes(product, mode)
    target = product / "attributes"
    target.write_bytes(_OWN_ATTRIBUTES)
    target.chmod(mode)
    _gitattributes(product).symlink_to("attributes")
    return target


_ATTRIBUTES_REFUSALS = {
    _UNREADABLE: (
        "it cannot be read — the product is its own repository, so the skeleton launcher reads "
        f"this file to keep {_RULE} in it, and it writes nothing while it cannot"
    ),
    _UNWRITABLE: (
        "it cannot be written — the product is its own repository, so the skeleton launcher keeps "
        f"{_RULE} in this file, and it writes nothing while it cannot"
    ),
}


@pytest.mark.parametrize("mode", [_UNREADABLE, _UNWRITABLE], ids=["unreadable", "unwritable"])
@pytest.mark.parametrize("linked", [False, True], ids=["a_file", "a_link_to_a_file"])
@pytest.mark.parametrize("flags", [(), ("--dry-run",)], ids=["real_run", "dry_run"])
def test_a_gitattributes_the_run_cannot_use_is_refused_before_anything_is_written(
    run, mode, linked, flags
):
    _skip_under_the_superuser()
    product = _external_product(run, with_sdd=False)
    run.tree("pylang", files={".gitignore": "dist/\n"})
    (product / ".gitignore").write_text("mine/\n")
    held = _attributes_behind(product, linked, mode)
    head = _git(product, "rev-parse", "HEAD")
    before = _snapshot(product)

    try:
        result = run("example-product", *flags)
        after = _snapshot(product)
    finally:
        held.chmod(0o644)

    assert result.returncode == 1
    assert (
        f"product-skeleton: {_gitattributes(product)}: {_ATTRIBUTES_REFUSALS[mode]}"
    ) in result.stderr.splitlines()
    assert "Traceback" not in result.stderr
    assert "would append to .gitattributes" not in result.stdout
    assert after == before
    assert _git(product, "rev-parse", "HEAD") == head
    assert held.read_bytes() == _OWN_ATTRIBUTES


def test_an_unwritable_gitattributes_that_holds_the_rule_is_left_and_the_run_goes_on(run):
    _skip_under_the_superuser()
    product = _external_product(run, with_sdd=False)
    held = f"{_RULE}\n".encode()
    attributes = _held_attributes(product, _UNWRITABLE, held)

    result = _run_ok(run)

    assert f".gitattributes: already carries {_RULE} — untouched" in result.stdout.splitlines()
    assert attributes.read_bytes() == held
    assert _committed_files(product) == ["main.py"]


def test_a_product_inside_the_instance_is_not_refused_for_a_gitattributes_it_cannot_read(run):
    _skip_under_the_superuser()
    run.happy()
    attributes = _held_attributes(run.product_root(), 0)

    try:
        result = run("example-product")
    finally:
        attributes.chmod(0o644)

    assert result.returncode == 0, result.stderr
    assert result.stderr == ""
    assert (run.product_root() / "main.py").is_file()
    assert attributes.read_bytes() == _OWN_ATTRIBUTES


_RECORDING_GIT = '#!/bin/sh\nprintf \'%s\\n\' "$*" >> "$RECORDED_GIT_CALLS"\nexec git "$@"\n'


def test_git_is_reached_through_the_handed_program(run, tmp_path_factory, warm_executables):
    product = _external_product(run, with_sdd=False)
    scratch = tmp_path_factory.mktemp("git-recorder")
    recorder = warm_executables.link(scratch / "git-recorder.sh", _RECORDING_GIT)
    calls = scratch / "calls"
    env = dict(
        run.env,
        LAUNCH_PRODUCT_SKELETON_GIT=str(recorder),
        RECORDED_GIT_CALLS=str(calls),
    )

    _run_ok(run, use_env=env)

    instance = run.root.resolve()
    recorded = [
        line.replace(str(run.root), str(instance)) for line in calls.read_text().splitlines()
    ]
    product_at = str(product).replace(str(run.root), str(instance))
    assert sorted(recorded) == sorted(
        [
            f"-C {product_at} rev-parse --show-toplevel",
            f"-C {product_at} rev-parse --path-format=absolute --git-common-dir",
            f"-C {instance} rev-parse --path-format=absolute --git-common-dir",
            f"-C {product_at} rev-parse --git-dir",
        ]
    )


def test_the_bash_half_names_git_only_as_the_overrides_default():
    bare_calls = [
        (lineno, line.strip())
        for lineno, line in _bash_code_lines()
        if re.search(r'(?<![\w$"{.-])git\s+-', line)
    ]

    assert not bare_calls, f"git is run by name, past LAUNCH_PRODUCT_SKELETON_GIT: {bare_calls}"
    assert any(
        'GIT="${LAUNCH_PRODUCT_SKELETON_GIT:-git}"' in line for _lineno, line in _bash_code_lines()
    )


# --- the header's account, and this suite's own --------------------------------------------------
#   Source-text assertions, because here the text is the contract: the header is what an owner reads
#   to learn what a run does, and no run of the launcher can prove what its prose says.

_REFUSAL_ORDER_STATEMENT = "everything is validated and planned before the first byte is written"


def _prose(lines: list[str]) -> str:
    """Comment lines as one line of prose, so a statement reads the same however it wraps."""
    return " ".join(" ".join(line.lstrip("#").strip() for line in lines).split())


def _header_lines() -> list[str]:
    """The launcher's header comment block, without the shebang line."""
    header = _SCRIPT.read_text().split("\nset -euo pipefail\n", 1)[0]
    return header.splitlines()[1:]


def _header_prose() -> str:
    """The whole header as one line of prose."""
    return _prose(_header_lines())


def _header_section(lines: list[str], heading: str) -> list[str]:
    """The indented lines under the one header line that is `# <heading>`, up to the first line
    that is not indented: a blank comment line or the next heading. Empty unless exactly one line
    carries the heading."""
    starts = [index for index, line in enumerate(lines) if line == f"# {heading}"]
    if len(starts) != 1:
        return []
    body = itertools.takewhile(lambda line: line.startswith("#   "), lines[starts[0] + 1 :])
    return list(body)


def _comments_and_docstrings() -> str:
    """Every comment and docstring of this suite, as one line of prose in lower case."""
    source = Path(__file__).read_text()
    comments = [
        token.string
        for token in tokenize.generate_tokens(io.StringIO(source).readline)
        if token.type == tokenize.COMMENT
    ]
    documented = (ast.Module, ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)
    docstrings = [
        ast.get_docstring(node) or ""
        for node in ast.walk(ast.parse(source))
        if isinstance(node, documented)
    ]
    return " ".join(f"{_prose(comments)} {' '.join(docstrings)}".split()).lower()


@pytest.mark.parametrize(
    "statement",
    [
        "from its project card and, where the product has one, its SDD.",
        "<CORE>/tools/kensai/entrypoints/product-skeleton/. It moved here from",
        "<CORE>/tools/kensai/entrypoints/product-skeleton/launcher.sh <project> [--dry-run]",
        "A PRODUCT WITH NO SDD IS BUILT FROM THE CARD ALONE",
        "Each declared language's frame goes at the folder the card's `Language roots:` names for "
        "that language, or at the product root where the card names none. "
        "No part directory is made",
        "No `Languages:` line, a `docs/SDD.md` that cannot be read as the SDD, or an SDD whose § 3 "
        "has no parts table — each is a refusal, never a partial write.",
        "(an unregistered language, a malformed part slug, a `Lives in` cell that is not a path, "
        "a Rust `binary crate` unit at the product root, a Rust `crate` unit at the product root, "
        "a `crate`, `binary crate` or `package` unit whose Unit cell ends in a `.` segment, "
        "a `Product path:` that names a file, "
        "a product folder that is not there on a product with no SDD, and, on a product that is "
        "its own repository, a `.gitattributes` path that is not a file, or a `.gitattributes` "
        "file the run cannot read, or cannot write when it would write it)",
    ],
)
def test_the_header_states_the_no_sdd_build_and_the_refusals(statement):
    assert statement in _header_prose()


def test_the_header_states_the_external_only_union_rule_and_why_it_is_combined():
    header = _header_prose()

    for statement in (
        "A product inside the instance's repository is covered by the instance root's own "
        "`.gitattributes`, so it gets none from here.",
        "every real run that is not refused leaves the folder's `.gitattributes` holding "
        "`CHANGELOG.md merge=union`",
        "IT IS COMBINED, LIKE .gitignore, AND FOR THE SAME REASON. The product's lines are its "
        "own, and the rule is one line every external product needs whatever else the file holds.",
    ):
        assert statement in header
    assert (
        header.index("SO IT IS COMBINED, NOT REPLACED")
        < header.index("A PRODUCT THAT IS ITS OWN REPOSITORY GETS THE UNION RULE")
        < header.index("A PART DIRECTORY CARRIES A .gitkeep")
    )


def test_the_module_docstring_states_the_path_the_no_sdd_build_and_the_external_rule():
    docstring = " ".join(__doc__.split())

    for statement in (
        "`core/tools/kensai/entrypoints/product-skeleton/launcher.sh`",
        "A product with no `docs/SDD.md` is built from the card alone.",
        "A product that is its own repository gets `CHANGELOG.md merge=union` in its root "
        "`.gitattributes`.",
        "A product inside the instance gets none",
    ):
        assert statement in docstring


def test_the_suite_names_no_old_folder_and_no_missing_sdd_refusal():
    # Built from parts, so a search for the old folder finds no hit in this file.
    old_folder = "/".join(("launchers", "product-skeleton"))
    account = _comments_and_docstrings()

    assert old_folder not in Path(__file__).read_text()
    for claim in ("missing sdd", "missing `docs/sdd.md`", "no `docs/sdd.md`, or"):
        assert claim not in account


def test_the_refusal_order_citation_holds_the_statement_it_quotes():
    comments = _prose(
        [line for line in Path(__file__).read_text().splitlines() if line.startswith("#")]
    )
    cited = re.search(
        r"header \(`<CORE>/tools/kensai/entrypoints/product-skeleton/launcher\.sh` § ([^)]+)\)",
        comments,
    )

    assert cited, "the refusal-order comment cites no header section of the launcher at its path"
    section = _header_section(_header_lines(), cited.group(1))
    assert _REFUSAL_ORDER_STATEMENT in _prose(section)


@pytest.mark.parametrize(
    "lines,expected",
    [
        (["# CITED", "#   held", "#", "#   later"], ["#   held"]),
        (["# CITED", "#   held", "# NEXT", "#   later"], ["#   held"]),
        (["# Version: 9.9.9", "# CITED", "#   held"], ["#   held"]),
        (["# RENAMED", "#   held"], []),
        (["# CITED", "#   held", "#", "# CITED", "#   twice"], []),
    ],
    ids=["ends_at_a_blank_line", "ends_at_a_heading", "moved_down", "absent", "ambiguous"],
)
def test_a_header_section_holds_only_the_lines_under_its_own_heading(lines, expected):
    assert _header_section(lines, "CITED") == expected


# --- a product's shell has a unit tier, stated in the Shell pack and placed by the frame ---------

# The one command the Shell pack states for a product's unit tier, run from the product root. The
# cases below that run it run this constant, so the command proven is the command the pack states.
SHELL_UNIT_COMMAND = "bash tests/run.sh tests/unit"

_SHELL_PACK_TESTING = (
    Path(__file__).resolve().parents[4]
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


# --- the Shell frame, placed by the real launcher from the real templates root -------------------

_SYSTEM_BASH_PATH = "/bin:/usr/bin"


def _real_root_env(run):
    """The run's env with its fake templates root dropped, so the launcher reads the real trees."""
    env = dict(run.env)
    env.pop("LAUNCH_PRODUCT_SKELETON_TEMPLATES_ROOT", None)
    return env


def _a_placed_shell_frame(run):
    """A card declaring only Shell, no SDD, and a real run that places the real Shell tree."""
    run.project("example-product", languages="Shell", slug="example-product")
    product = run.product_root()
    product.mkdir(parents=True, exist_ok=True)
    result = run("example-product", use_env=_real_root_env(run))
    assert result.returncode == 0, result.stderr
    return product


def _run_the_shell_unit_command(cwd, command=SHELL_UNIT_COMMAND):
    """The pack's command with `shell=False`, on the system bash, from `cwd`."""
    env = dict(os.environ)
    env["PATH"] = f"{_SYSTEM_BASH_PATH}:{env['PATH']}"
    return subprocess.run(
        shlex.split(command), cwd=str(cwd), capture_output=True, text=True, env=env
    )


def test_a_real_shell_card_with_no_sdd_lists_the_harness_test_on_a_dry_run(run):
    run.project("example-product", languages="Shell", slug="example-product")
    run.product_root().mkdir(parents=True, exist_ok=True)

    result = run("example-product", "--dry-run", use_env=_real_root_env(run))

    assert result.returncode == 0, result.stderr
    assert "DRY RUN — would create:" in result.stdout
    assert "  file: tests/unit/test_the_harness_runs.sh" in result.stdout.splitlines()
    assert "Shell: README-only skeleton — skipped" not in result.stdout


def test_a_real_shell_package_unit_lists_the_harness_test_under_its_unit(run):
    run.project("example-product", languages="Shell", slug="example-product")
    run.sdd(rows=(("scripts", "scripts"),), units=(("scripts", "Shell", "package"),))

    result = run("example-product", "--dry-run", use_env=_real_root_env(run))

    assert result.returncode == 0, result.stderr
    assert "  file: scripts/tests/unit/test_the_harness_runs.sh" in result.stdout.splitlines()


def test_a_real_run_places_the_shell_frame_and_its_unit_command_passes(run):
    run.project("example-product", languages="Shell", slug="example-product")
    product = run.product_root()
    product.mkdir(parents=True, exist_ok=True)

    placed = run("example-product", use_env=_real_root_env(run))

    assert placed.returncode == 0, placed.stderr
    assert "Copied Shell tree." in placed.stdout
    assert "skipped" not in placed.stdout
    assert (product / "tests/unit/test_the_harness_runs.sh").is_file()
    result = _run_the_shell_unit_command(product)
    assert result.returncode == 0, result.stdout + result.stderr
    assert "tests/unit/test_the_harness_runs.sh: passed" in result.stdout.splitlines()


def test_the_shell_unit_command_does_not_run_a_layer5_test(run):
    product = _a_placed_shell_frame(run)
    (product / "tests/e2e").mkdir(parents=True, exist_ok=True)
    (product / "tests/e2e/test_fails_when_run.sh").write_text("#!/usr/bin/env bash\nexit 1\n")

    result = _run_the_shell_unit_command(product)

    assert result.returncode == 0, result.stdout + result.stderr
    assert "test_fails_when_run" not in result.stdout + result.stderr


def test_the_shell_unit_command_runs_prefixed_from_above_the_product(run):
    product = _a_placed_shell_frame(run)
    above, folder = product.parent, product.name
    command = f"bash {folder}/tests/run.sh {folder}/tests/unit/"

    result = _run_the_shell_unit_command(above, command)

    assert result.returncode == 0, result.stdout + result.stderr
    named = f"{folder}/tests/unit/test_the_harness_runs.sh: passed"
    assert named in result.stdout.splitlines()


def test_a_failing_shell_unit_test_fails_the_command_and_is_named_failed(run):
    product = _a_placed_shell_frame(run)
    (product / "tests/unit/test_fails.sh").write_text("#!/usr/bin/env bash\nexit 1\n")

    result = _run_the_shell_unit_command(product)

    assert result.returncode == 1, result.stdout + result.stderr
    lines = result.stdout.splitlines()
    assert "tests/unit/test_fails.sh: failed" in lines
    assert "tests/unit/test_the_harness_runs.sh: passed" in lines


def test_the_shell_unit_command_refuses_a_folder_with_no_test(run):
    product = _a_placed_shell_frame(run)
    (product / "tests/unit/test_the_harness_runs.sh").unlink()

    empty = _run_the_shell_unit_command(product)
    no_folder = _run_the_shell_unit_command(product, "bash tests/run.sh")
    not_a_folder = _run_the_shell_unit_command(product, "bash tests/run.sh tests/nowhere")
    empty_argument = _run_the_shell_unit_command(product, 'bash tests/run.sh ""')
    two_folders = _run_the_shell_unit_command(product, "bash tests/run.sh tests/unit tests/e2e")

    for result in (empty, no_folder, not_a_folder, empty_argument, two_folders):
        assert result.returncode == 1, result.stdout + result.stderr
        assert ": passed" not in result.stdout and ": failed" not in result.stdout
        assert result.stderr.startswith("run.sh:"), result.stderr


def test_a_shell_unit_test_that_reads_stdin_does_not_stop_the_later_tests(run):
    product = _a_placed_shell_frame(run)
    unit = product / "tests/unit"
    reads_stdin = "#!/usr/bin/env bash\nread -r line || true\nexit 0\n"
    (unit / "test_a_reads_stdin.sh").write_text(reads_stdin)
    (unit / "test_z_after.sh").write_text("#!/usr/bin/env bash\nexit 0\n")

    result = _run_the_shell_unit_command(product)

    assert result.returncode == 0, result.stdout + result.stderr
    lines = result.stdout.splitlines()
    for name in ("test_a_reads_stdin.sh", "test_the_harness_runs.sh", "test_z_after.sh"):
        assert f"tests/unit/{name}: passed" in lines, lines


# --- the rest of the runner's contract, from the design's runner contract and the change text ---


def _named_tests(stdout):
    """The test lines the command printed, in the order it printed them."""
    return [line for line in stdout.splitlines() if line.endswith((": passed", ": failed"))]


def test_the_shell_unit_command_runs_every_test_at_any_depth_in_path_order(run):
    """Every `test_*.sh` at any depth under the folder runs, in a fixed order sorted by path."""
    product = _a_placed_shell_frame(run)
    unit = product / "tests/unit"
    (unit / "zeta").mkdir()
    (unit / "alpha" / "deeper").mkdir(parents=True)
    for rel in ("zeta/test_m.sh", "test_b.sh", "alpha/deeper/test_y.sh", "alpha/test_z.sh"):
        (unit / rel).write_text("#!/usr/bin/env bash\nexit 0\n")

    result = _run_the_shell_unit_command(product)

    assert result.returncode == 0, result.stdout + result.stderr
    assert _named_tests(result.stdout) == [
        "tests/unit/alpha/deeper/test_y.sh: passed",
        "tests/unit/alpha/test_z.sh: passed",
        "tests/unit/test_b.sh: passed",
        "tests/unit/test_the_harness_runs.sh: passed",
        "tests/unit/zeta/test_m.sh: passed",
    ]


def test_the_shell_unit_command_runs_no_file_that_is_not_named_test_sh(run):
    """A helper kept in the unit folder, not named `test_*.sh`, is not run as a test."""
    product = _a_placed_shell_frame(run)
    unit = product / "tests/unit"
    fails = "#!/usr/bin/env bash\nexit 1\n"
    (unit / "helper.sh").write_text(fails)
    (unit / "test_notes.txt").write_text(fails)
    (unit / "check_test_x.sh").write_text(fails)

    result = _run_the_shell_unit_command(product)

    assert result.returncode == 0, result.stdout + result.stderr
    assert _named_tests(result.stdout) == ["tests/unit/test_the_harness_runs.sh: passed"]


def test_a_shell_unit_test_runs_from_where_the_command_runs_and_its_output_passes_through(run):
    """A test runs from the caller's directory, and what it prints reaches the caller."""
    product = _a_placed_shell_frame(run)
    (product / "tests/unit/test_where.sh").write_text(
        "#!/usr/bin/env bash\n"
        "echo 'own output of test_where'\n"
        "[ -f tests/run.sh ]\n"
    )

    result = _run_the_shell_unit_command(product)

    assert result.returncode == 0, result.stdout + result.stderr
    lines = result.stdout.splitlines()
    assert "own output of test_where" in lines
    assert "tests/unit/test_where.sh: passed" in lines


def test_the_shell_unit_command_refusals_are_the_change_texts_lines(run):
    """Each refusal is one stderr line, worded as `change_text.md` publishes it."""
    product = _a_placed_shell_frame(run)
    above, folder = product.parent, product.name
    (product / "tests/unit/test_the_harness_runs.sh").unlink()
    usage = "usage: bash {} <folder> — give one folder, and every test_*.sh file under it runs"

    cases = (
        (
            product,
            "bash tests/run.sh tests/unit/",
            "run.sh: no test_*.sh file under tests/unit, so nothing ran — add a test there, "
            "or name the folder that holds the tests",
        ),
        (product, "bash tests/run.sh", "run.sh: " + usage.format("tests/run.sh")),
        (product, 'bash tests/run.sh ""', "run.sh: " + usage.format("tests/run.sh")),
        (
            above,
            f"bash {folder}/tests/run.sh",
            "run.sh: " + usage.format(f"{folder}/tests/run.sh"),
        ),
        (
            product,
            "bash tests/run.sh tests/nowhere/",
            "run.sh: no folder at tests/nowhere/ — "
            "name the folder whose test_*.sh files should run",
        ),
    )

    for cwd, command, line in cases:
        result = _run_the_shell_unit_command(cwd, command)
        assert result.returncode == 1, (command, result.stdout + result.stderr)
        assert result.stdout == "", (command, result.stdout)
        assert result.stderr.splitlines() == [line], (command, result.stderr)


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


# --- the JavaScript frame, placed by the real launcher from the real templates root --------------

_JAVASCRIPT_HARNESS_TEST = "tests/unit/the-harness-runs.test.js"
_JAVASCRIPT_HARNESS_NAME = "the harness runs and can import the product"
# Node picks its default reporter by version and by whether stdout is a terminal: "When stdout is a
# TTY, the spec reporter is used by default. Otherwise, the tap reporter is used by default"
# (https://nodejs.org/docs/latest-v22.x/api/test.html § Test reporters), while v26 prints spec
# into a pipe too. Both shapes are read, so the cases hold from the packet's floor upward.
_NODE_RESULT_LINES = (
    re.compile(r"^\s*(?P<mark>✔|✖) (?P<name>.+?) \(\d[\d.]*ms\)$"),
    re.compile(r"^\s*(?P<mark>ok|not ok) \d+ - (?P<name>.+?)(?: # .*)?$"),
)
_NODE_PASS_MARKS = {"✔", "ok"}
_NODE_SUMMARY_LINE = re.compile(r"^(?:ℹ|#) (?P<key>tests|pass|fail) (?P<count>\d+)$")


def _node_results(output):
    """Each named result the runner printed, as `{name: {passed, ...}}`."""
    results = {}
    for line in output.splitlines():
        for shape in _NODE_RESULT_LINES:
            found = shape.match(line)
            if found:
                passed = found["mark"] in _NODE_PASS_MARKS
                results.setdefault(found["name"], set()).add(passed)
    return results


def _node_summary(output):
    matches = (_NODE_SUMMARY_LINE.match(line) for line in output.splitlines())
    return {found["key"]: int(found["count"]) for found in matches if found}


def _a_placed_javascript_frame(run):
    """A card declaring only JavaScript, no SDD, and a real run that places the real tree."""
    run.project("example-product", languages="JavaScript", slug="example-product")
    product = run.product_root()
    product.mkdir(parents=True, exist_ok=True)
    result = run("example-product", use_env=_real_root_env(run))
    assert result.returncode == 0, result.stderr
    assert (product / _JAVASCRIPT_HARNESS_TEST).is_file()
    return product


# A real tool the test runs is given settings the test wrote, never the machine's
# (testing_doctrine.md § A test at layer 2 or 5 waits on the event). So every `NODE_*` and
# `npm_config_*` variable is dropped, npm reading the latter in any case, with `FORCE_COLOR`:
# each changes what node or npm runs or prints, and an inherited `NODE_TEST_CONTEXT` makes
# `node --test` run no file and exit 0.
_INHERITED_NODE_SETTINGS = ("NODE_", "NPM_CONFIG_")


def _node_env():
    return {
        name: value
        for name, value in os.environ.items()
        if name != "FORCE_COLOR" and not name.upper().startswith(_INHERITED_NODE_SETTINGS)
    }


def _run_node_command(cwd, command):
    """A pack command with `shell=False`, so `node` receives each glob unexpanded."""
    return subprocess.run(
        shlex.split(command), cwd=str(cwd), capture_output=True, text=True, env=_node_env()
    )


def _run_npm(run, product, *args):
    """`npm` in the placed product, with no update check, and its cache, logs and HOME in the
    test's own folder, so it reaches no network and writes nowhere else."""
    scratch = Path(run.env["HOME"]).parent / "npm"
    env = _node_env()
    env.update(
        HOME=run.env["HOME"],
        npm_config_update_notifier="false",
        npm_config_cache=str(scratch / "cache"),
        npm_config_logs_dir=str(scratch / "logs"),
    )
    return subprocess.run(
        ["npm", *args], cwd=str(product), capture_output=True, text=True, env=env
    )


def _add_javascript_test(product, folder, name, *, fails=False):
    body = "assert.fail('written to fail')" if fails else "assert.ok(true)"
    path = product / folder / f"{name.replace(' ', '-')}.test.js"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        "import assert from 'node:assert/strict'\n"
        "import { test } from 'node:test'\n\n"
        f"test('{name}', () => {{\n  {body}\n}})\n"
    )


def _installed_leftovers(product):
    return [name for name in ("package-lock.json", "node_modules") if (product / name).exists()]


def test_a_real_javascript_card_with_no_sdd_lists_the_harness_test_on_a_dry_run(run):
    run.project("example-product", languages="JavaScript", slug="example-product")
    run.product_root().mkdir(parents=True, exist_ok=True)

    result = run("example-product", "--dry-run", use_env=_real_root_env(run))

    assert result.returncode == 0, result.stderr
    assert "DRY RUN — would create:" in result.stdout
    listed = result.stdout.split("DRY RUN — would create:", 1)[1].splitlines()
    assert f"  file: {_JAVASCRIPT_HARNESS_TEST}" in listed
    assert "  file: tests/the-harness-runs.test.js" not in listed


def test_a_real_run_places_the_javascript_frame_and_its_scripts_pass(run):
    run.project("example-product", languages="JavaScript", slug="example-product")
    product = run.product_root()
    product.mkdir(parents=True, exist_ok=True)
    assert _installed_leftovers(product) == []

    placed = run("example-product", use_env=_real_root_env(run))

    assert placed.returncode == 0, placed.stderr
    assert "Copied JavaScript tree." in placed.stdout
    assert (product / _JAVASCRIPT_HARNESS_TEST).is_file()
    assert not (product / "tests/the-harness-runs.test.js").exists()
    manifest = json.loads((product / "package.json").read_text())
    assert manifest["scripts"]["test"] == JAVASCRIPT_LAYERS_1_TO_3_COMMAND
    assert manifest["scripts"]["test:e2e"] == _JAVASCRIPT_E2E_COMMAND
    assert manifest["dependencies"] == {}
    assert _installed_leftovers(product) == []

    suite = _run_npm(run, product, "test")
    end_to_end = _run_npm(run, product, "run", "test:e2e")

    assert suite.returncode == 0, suite.stdout + suite.stderr
    assert _node_results(suite.stdout)[_JAVASCRIPT_HARNESS_NAME] == {True}, suite.stdout
    assert end_to_end.returncode == 0, end_to_end.stdout + end_to_end.stderr
    assert _installed_leftovers(product) == []


def test_the_javascript_unit_command_runs_the_harness_test_alone(run):
    product = _a_placed_javascript_frame(run)

    result = _run_node_command(product, JAVASCRIPT_UNIT_COMMAND)

    assert result.returncode == 0, result.stdout + result.stderr
    assert _node_results(result.stdout) == {_JAVASCRIPT_HARNESS_NAME: {True}}, result.stdout
    assert _node_summary(result.stdout) == {"tests": 1, "pass": 1, "fail": 0}, result.stdout
    assert _installed_leftovers(product) == []


def test_the_javascript_unit_command_runs_no_layer_2_3_or_5_test(run):
    product = _a_placed_javascript_frame(run)
    outside = {
        "tests/integration": "an integration probe",
        "tests/application": "an application probe",
        "tests/e2e": "an end to end probe",
    }
    for folder, name in outside.items():
        _add_javascript_test(product, folder, name, fails=True)

    result = _run_node_command(product, JAVASCRIPT_UNIT_COMMAND)

    assert result.returncode == 0, result.stdout + result.stderr
    assert _node_results(result.stdout)[_JAVASCRIPT_HARNESS_NAME] == {True}, result.stdout
    for name in outside.values():
        assert name not in result.stdout + result.stderr, name


def test_npm_test_runs_layers_1_to_3_and_the_unit_command_runs_layer_1_alone(run):
    product = _a_placed_javascript_frame(run)
    _add_javascript_test(product, "tests/unit", "a unit probe")
    _add_javascript_test(product, "tests/integration", "an integration probe")
    _add_javascript_test(product, "tests/application", "an application probe")

    suite = _run_npm(run, product, "test")
    unit = _run_node_command(product, JAVASCRIPT_UNIT_COMMAND)

    assert suite.returncode == 0, suite.stdout + suite.stderr
    ran = _node_results(suite.stdout)
    for name in (
        _JAVASCRIPT_HARNESS_NAME,
        "a unit probe",
        "an integration probe",
        "an application probe",
    ):
        assert ran.get(name) == {True}, (name, suite.stdout)
    assert unit.returncode == 0, unit.stdout + unit.stderr
    assert _node_results(unit.stdout) == {
        _JAVASCRIPT_HARNESS_NAME: {True},
        "a unit probe": {True},
    }, unit.stdout
    for name in ("an integration probe", "an application probe"):
        assert name not in unit.stdout + unit.stderr, name
    assert _installed_leftovers(product) == []


def test_the_javascript_unit_command_runs_prefixed_from_above_the_product(run):
    product = _a_placed_javascript_frame(run)
    words = [
        f"{product.name}/{word}" if word.startswith("tests/") else word
        for word in shlex.split(JAVASCRIPT_UNIT_COMMAND)
    ]

    result = _run_node_command(product.parent, shlex.join(words))

    assert result.returncode == 0, result.stdout + result.stderr
    assert _node_results(result.stdout) == {_JAVASCRIPT_HARNESS_NAME: {True}}, result.stdout


def test_npm_test_does_not_run_a_layer_5_test(run):
    product = _a_placed_javascript_frame(run)
    _add_javascript_test(product, "tests/e2e", "an end to end probe", fails=True)

    result = _run_npm(run, product, "test")

    assert result.returncode == 0, result.stdout + result.stderr
    assert "an end to end probe" not in result.stdout + result.stderr
    assert _installed_leftovers(product) == []


def test_a_failing_javascript_unit_test_fails_the_unit_command_and_is_named_failed(run):
    product = _a_placed_javascript_frame(run)
    _add_javascript_test(product, "tests/unit", "a failing unit probe", fails=True)

    result = _run_node_command(product, JAVASCRIPT_UNIT_COMMAND)

    assert result.returncode != 0, result.stdout + result.stderr
    ran = _node_results(result.stdout)
    assert ran["a failing unit probe"] == {False}, result.stdout
    assert ran[_JAVASCRIPT_HARNESS_NAME] == {True}, result.stdout


def test_npm_test_fails_and_names_a_failing_layer_2_or_3_test(run):
    """The layers-1–3 command exits non-zero when a test it runs fails (CP-667), so a red layer 2
    or layer 3 stops `npm test` rather than passing unseen."""
    product = _a_placed_javascript_frame(run)
    _add_javascript_test(product, "tests/integration", "a failing integration probe", fails=True)
    _add_javascript_test(product, "tests/application", "a failing application probe", fails=True)

    suite = _run_npm(run, product, "test")

    assert suite.returncode != 0, suite.stdout + suite.stderr
    ran = _node_results(suite.stdout)
    assert ran.get("a failing integration probe") == {False}, suite.stdout
    assert ran.get("a failing application probe") == {False}, suite.stdout
    assert ran.get(_JAVASCRIPT_HARNESS_NAME) == {True}, suite.stdout


def test_the_javascript_commands_take_no_node_or_npm_setting_from_the_machine(run, monkeypatch):
    """A real tool the test runs is given settings the test wrote, never the machine's
    (`testing_doctrine.md` § *A test at layer 2 or 5 waits on the event…*). Under an inherited
    `NODE_TEST_CONTEXT` `node --test` runs no file and exits 0, which would pass every case here
    that proves a test was not run; an inherited npm setting changes how `npm test` runs."""
    product = _a_placed_javascript_frame(run)
    monkeypatch.setenv("NODE_TEST_CONTEXT", "child")
    monkeypatch.setenv("npm_config_script_shell", "/usr/bin/false")

    unit = _run_node_command(product, JAVASCRIPT_UNIT_COMMAND)
    suite = _run_npm(run, product, "test")

    assert unit.returncode == 0, unit.stdout + unit.stderr
    assert _node_results(unit.stdout) == {_JAVASCRIPT_HARNESS_NAME: {True}}, unit.stdout
    assert suite.returncode == 0, suite.stdout + suite.stderr
    assert _node_results(suite.stdout).get(_JAVASCRIPT_HARNESS_NAME) == {True}, suite.stdout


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


# --- a unit command that runs only from the product root, as the card prompt handles it ----------

# The words a pack uses to say its unit command cannot be aimed at the product from above it.
_ONLY_FROM_THE_PRODUCT_ROOT = "runs only from the product root"
_CARD_PROMPT = (
    Path(__file__).resolve().parents[5]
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


# --- a units-table Rust product gets its binary crate, placed from the real Rust tree ------------


def _units_table_card(run, *units, languages="Rust", name="example-product", path="products/thing"):
    """A card with the slug `demo` and an SDD naming `units`, one part living at each."""
    run.project(name, product_path=path, languages=languages, slug="demo")
    run.sdd(
        path,
        rows=tuple((f"part-{index}", unit) for index, (unit, _language, _kind) in enumerate(units)),
        units=units,
    )


def _real_rust_product(run, *units, languages="Rust"):
    """A real run over the real templates, on a product whose SDD names `units`."""
    _units_table_card(run, *units, languages=languages)
    return run("example-product", use_env=_real_root_env(run))


def _binary_manifest(run):
    return tomllib.loads((run.product_root() / "crates/demo-app/Cargo.toml").read_text())


def test_a_units_table_binary_crate_depends_on_the_library_named_for_the_slug(run):
    result = _real_rust_product(
        run, ("crates/demo", "Rust", "crate"), ("crates/demo-app", "Rust", "binary crate")
    )

    assert result.returncode == 0, result.stderr
    product = run.product_root()
    assert _files_under(product / "crates/demo") == {
        "Cargo.toml", "src", "src/lib.rs", "src/error.rs",
    }
    assert _files_under(product / "crates/demo-app") == {"Cargo.toml", "src", "src/main.rs"}
    manifest = _binary_manifest(run)
    assert manifest["package"]["name"] == "demo-app"
    assert manifest["dependencies"]["demo"] == {"path": "../demo"}
    assert "Copied Rust binary crate at crates/demo-app tree.\n" in result.stdout


def test_a_units_table_binary_crate_depends_on_a_library_named_otherwise(run):
    result = _real_rust_product(
        run, ("crates/engine", "Rust", "crate"), ("crates/demo-app", "Rust", "binary crate")
    )

    assert result.returncode == 0, result.stderr
    assert _binary_manifest(run)["dependencies"]["engine"] == {"path": "../engine"}


def test_a_binary_crate_depends_on_every_rust_crate_unit_and_on_nothing_else_in_the_table(run):
    result = _real_rust_product(
        run,
        ("crates/core", "Rust", "crate"),
        ("crates/io", "Rust", "crate"),
        ("checks", "Rust", "directory"),
        ("app-ui", "TypeScript", "package"),
        ("crates/demo-app", "Rust", "binary crate"),
        languages="Rust, TypeScript",
    )

    assert result.returncode == 0, result.stderr
    dependencies = _binary_manifest(run)["dependencies"]
    assert list(dependencies) == ["core", "io", "anyhow"]
    assert dependencies["core"] == {"path": "../core"}
    assert dependencies["io"] == {"path": "../io"}


def test_a_binary_crate_lists_its_library_crates_in_table_order_not_by_name(run):
    """`core` before `io` is also the names' own order, so the case above cannot tell table order
    from a sorted one."""
    result = _real_rust_product(
        run,
        ("crates/io", "Rust", "crate"),
        ("crates/core", "Rust", "crate"),
        ("crates/demo-app", "Rust", "binary crate"),
    )

    assert result.returncode == 0, result.stderr
    assert list(_binary_manifest(run)["dependencies"]) == ["io", "core", "anyhow"]


def test_a_binary_crate_already_built_over_is_left_whole(run):
    main = run.product_root() / "crates/demo-app/src/main.rs"
    main.parent.mkdir(parents=True)
    main.write_text("fn main() {}\n")

    result = _real_rust_product(
        run, ("crates/demo", "Rust", "crate"), ("crates/demo-app", "Rust", "binary crate")
    )

    assert result.returncode == 0, result.stderr
    assert (
        "Rust frame at crates/demo-app: already built (crates/demo-app/src/main.rs is there)"
        in result.stdout
    )
    assert main.read_text() == "fn main() {}\n"
    assert not (run.product_root() / "crates/demo-app/Cargo.toml").exists()
    assert (run.product_root() / "crates/demo/src/lib.rs").is_file()


# --- a Rust binary crate unit at the product root is refused, through the real launcher -----------


def _assert_refused_at_the_product_root(result, shown_unit):
    assert result.returncode != 0, f"expected a refusal, got exit 0:\n{result.stdout}"
    assert result.stderr.startswith("product-skeleton: "), result.stderr
    named = f"unit {shown_unit!r} has Kind 'binary crate' and is at the product root"
    assert named in result.stderr, result.stderr
    assert not [line for line in result.stdout.splitlines() if "file:" in line or "dir:" in line]


@pytest.mark.parametrize(
    "unit_cell,lives_in,shown_unit",
    [
        ("", None, ""),
        (".", None, "."),
        ("./.", None, "./."),
        # The `Lives in` column drops no trailing `/`, so the part writes the cell without it.
        ("./", ".", "."),
        ("/", "", ""),
    ],
    ids=["empty", "dot", "dot_slash_dot", "dot_slash", "slash"],
)
def test_a_root_binary_crate_unit_is_refused_and_nothing_is_written(
    run, unit_cell, lives_in, shown_unit
):
    _root_binary_crate_table(run, unit_cell, lives_in)
    before = _snapshot(run.root)

    result = run("example-product", use_env=_real_root_env(run))

    _assert_refused_at_the_product_root(result, shown_unit)
    assert _snapshot(run.root) == before


def _root_binary_crate_refusal(run, shown_unit):
    """The whole of stderr when a Rust binary crate unit sits at the product root."""
    return (
        f"product-skeleton: {_sdd_path(run)}: unit {shown_unit!r} has Kind 'binary crate' and is "
        "at the product root — the Rust tree makes the root Cargo.toml the workspace's virtual "
        "manifest, with no [package] table, so no crate can be placed there and nothing was "
        "written. Move the unit, and the `Lives in` cell of each part that lives in it, to a path "
        "under crates/, and run again.\n"
    )


@pytest.mark.parametrize("unit_cell", ["", "."], ids=["empty", "dot"])
def test_a_root_binary_crate_refusal_is_the_change_texts_one_line(run, unit_cell):
    # The words are change_text.md's, verbatim, and the whole message is one line on stderr.
    _root_binary_crate_table(run, unit_cell)

    result = run("example-product", use_env=_real_root_env(run))

    assert result.returncode != 0
    assert result.stderr == _root_binary_crate_refusal(run, unit_cell)


def test_a_root_binary_crate_unit_is_refused_whatever_case_the_card_spells_rust_in(run):
    _root_binary_crate_table(run, languages="rust")
    before = _snapshot(run.root)

    result = run("example-product", use_env=_real_root_env(run))

    _assert_refused_at_the_product_root(result, "")
    assert _snapshot(run.root) == before


def test_a_root_binary_crate_unit_is_refused_under_dry_run(run):
    _root_binary_crate_table(run)
    before = _snapshot(run.root)

    result = run("example-product", "--dry-run", use_env=_real_root_env(run))

    _assert_refused_at_the_product_root(result, "")
    assert _snapshot(run.root) == before


def test_a_root_binary_crate_unit_is_refused_over_a_built_product(run):
    built = _real_rust_product(
        run, ("crates/demo", "Rust", "crate"), ("crates/demo-app", "Rust", "binary crate")
    )
    assert built.returncode == 0, built.stderr
    _root_binary_crate_table(run)
    before = _snapshot(run.root)

    result = run("example-product", use_env=_real_root_env(run))

    _assert_refused_at_the_product_root(result, "")
    assert _snapshot(run.root) == before


def test_a_root_binary_crate_unit_on_its_own_repository_writes_no_gitattributes_and_no_commit(run):
    product = _init_product_repo(run)
    _root_binary_crate_table(run)
    head = _log(product, "%H")
    before = _snapshot(run.root)

    result = run("example-product", use_env=_real_root_env(run))

    _assert_refused_at_the_product_root(result, "")
    assert not (product / ".gitattributes").exists()
    assert _log(product, "%H") == head
    assert _snapshot(run.root) == before


def test_a_root_binary_crate_with_no_library_crate_is_refused(run):
    run.project("example-product", languages="Rust", slug="demo")
    run.sdd(rows=(("app", ""),), units=(("", "Rust", "binary crate"),))
    before = _snapshot(run.root)

    result = run("example-product", use_env=_real_root_env(run))

    assert result.returncode != 0, result.stdout
    assert result.stderr.startswith("product-skeleton: "), result.stderr
    assert "unit ''" in result.stderr
    assert _snapshot(run.root) == before


def test_a_binary_crate_unit_outside_crates_is_placed_whole(run):
    result = _real_rust_product(
        run, ("crates/demo", "Rust", "crate"), ("app", "Rust", "binary crate")
    )

    assert result.returncode == 0, result.stderr
    product = run.product_root()
    manifest = tomllib.loads((product / "app/Cargo.toml").read_text())
    assert manifest["package"]["name"] == "app"
    assert list(manifest["dependencies"]) == ["demo", "anyhow"]
    assert manifest["dependencies"]["demo"] == {"path": "../crates/demo"}
    assert (product / "app/src/main.rs").is_file()


@pytest.mark.parametrize("has_sdd", [False, True], ids=["no_sdd", "parts_and_no_units_table"])
def test_a_rust_product_with_no_units_table_still_gets_both_crates(run, has_sdd):
    run.project("example-product", languages="Rust", slug="demo")
    product = run.product_root()
    product.mkdir(parents=True, exist_ok=True)
    if has_sdd:
        run.sdd(rows=(("reader", "crates/demo"),))

    result = run("example-product", use_env=_real_root_env(run))

    assert result.returncode == 0, result.stderr
    for relpath in (
        "crates/demo/Cargo.toml",
        "crates/demo/src/lib.rs",
        "crates/demo/src/error.rs",
        "crates/demo-app/Cargo.toml",
        "crates/demo-app/src/main.rs",
    ):
        assert (product / relpath).is_file(), relpath


# --- the boundary of the root `crate` and dot-ending refusals: what they must not reach ----------


def test_a_dot_ending_binary_crate_with_no_library_crate_is_refused_naming_it(run):
    # No reason is asserted: which of the table's two faults the message gives is left open.
    _units_table_card(run, ("app/.", "Rust", "binary crate"))
    before = _snapshot(run.root)

    result = run("example-product", use_env=_real_root_env(run))

    assert result.returncode != 0, result.stdout
    assert result.stderr.startswith("product-skeleton: "), result.stderr
    assert "unit 'app/.'" in result.stderr, result.stderr
    assert _snapshot(run.root) == before


@pytest.mark.parametrize(
    "binary_cell,crate_cell",
    [("", "app/."), ("", "."), (".", "")],
    ids=["empty_beside_app_dot", "empty_beside_dot", "dot_beside_empty"],
)
def test_a_root_binary_crate_beside_a_newly_refused_crate_keeps_the_base_message(
    run, binary_cell, crate_cell
):
    _units_table_card(run, (crate_cell, "Rust", "crate"), (binary_cell, "Rust", "binary crate"))
    before = _snapshot(run.root)

    result = run("example-product", use_env=_real_root_env(run))

    assert result.returncode != 0, result.stdout
    assert result.stderr == _root_binary_crate_refusal(run, binary_cell)
    assert _snapshot(run.root) == before


@pytest.mark.parametrize("unit_cell", ["app", "./app"], ids=["app", "dot_slash_app"])
def test_a_rust_crate_unit_below_the_root_is_placed(run, unit_cell):
    result = _real_rust_product(run, (unit_cell, "Rust", "crate"))

    assert result.returncode == 0, result.stderr
    product = run.product_root()
    assert tomllib.loads((product / "app/Cargo.toml").read_text())["package"]["name"] == "app"
    assert (product / "app/src/lib.rs").is_file()
    assert (product / "app/src/error.rs").is_file()


def test_a_binary_crate_at_app_with_no_library_crate_keeps_the_base_refusal(run):
    _units_table_card(run, ("app", "Rust", "binary crate"))
    before = _snapshot(run.root)

    result = run("example-product", use_env=_real_root_env(run))

    assert result.returncode != 0, result.stdout
    assert (
        "unit 'app' has Kind 'binary crate' but the units table names no Rust 'crate' unit"
        in result.stderr
    ), result.stderr
    assert _snapshot(run.root) == before


def test_a_directory_or_module_root_unit_at_a_dot_ending_cell_is_placed_as_at_the_plain_cell(run):
    _units_table_card(run, ("app/.", "Shell", "directory"), languages="Shell")

    result = run("example-product", use_env=_real_root_env(run))

    assert result.returncode == 0, result.stderr
    assert (run.product_root() / "app").is_dir()
    assert (run.product_root() / "app/.gitkeep").is_file()

    placed = {}
    for name, cell in (("dotted", "app/."), ("plain", "app")):
        path = f"products/{name}"
        _units_table_card(
            run,
            ("crates/demo", "Rust", "crate"),
            (cell, "none", "module root"),
            name=name,
            path=path,
        )

        result = run(name, use_env=_real_root_env(run))

        assert result.returncode == 0, result.stderr
        placed[name] = _files_under(run.product_root(path))
    assert placed["dotted"] == placed["plain"]


def test_a_rust_package_unit_at_the_empty_cell_places_the_workspace_and_both_crates(run):
    result = _real_rust_product(run, ("", "Rust", "package"))

    assert result.returncode == 0, result.stderr
    product = run.product_root()
    assert "workspace" in tomllib.loads((product / "Cargo.toml").read_text())
    library = tomllib.loads((product / "crates/demo/Cargo.toml").read_text())
    assert library["package"]["name"] == "demo"
    assert (product / "crates/demo-app/Cargo.toml").is_file()
    assert (product / "crates/demo-app/src/main.rs").is_file()


# --- a Rust crate at the root, and a unit cell ending in `.`, are refused, through the launcher ---


def _assert_refused(result, *fragments):
    assert result.returncode != 0, f"expected a refusal, got exit 0:\n{result.stdout}"
    assert result.stderr.startswith("product-skeleton: "), result.stderr
    for fragment in fragments:
        assert fragment in result.stderr, result.stderr
    assert not [line for line in result.stdout.splitlines() if "file:" in line or "dir:" in line]


def _assert_refused_with_nothing_written(run, *fragments, argv=("example-product",)):
    before = _snapshot(run.root)

    result = run(*argv, use_env=_real_root_env(run))

    _assert_refused(result, *fragments)
    assert _snapshot(run.root) == before
    return result


@pytest.mark.parametrize(
    "unit_cell,reason",
    [
        ("", "at the product root"),
        (".", "at the product root"),
        ("./.", "at the product root"),
        ("app/.", "last segment is '.'"),
    ],
    ids=["empty", "dot", "dot_slash_dot", "app_dot"],
)
def test_a_rust_crate_unit_at_the_root_or_a_dot_ending_cell_is_refused_and_nothing_is_written(
    run, unit_cell, reason
):
    _units_table_card(run, (unit_cell, "Rust", "crate"))

    _assert_refused_with_nothing_written(run, f"unit {unit_cell!r}", "'crate'", reason)


@pytest.mark.parametrize(
    "languages,units,shown_unit,kind",
    [
        ("TypeScript", ((".", "TypeScript", "package"),), ".", "package"),
        ("TypeScript", (("app/.", "TypeScript", "package"),), "app/.", "package"),
        ("Python", ((".", "Python", "package"),), ".", "package"),
        ("JavaScript", (("app/.", "JavaScript", "package"),), "app/.", "package"),
        ("Rust", ((".", "Rust", "package"),), ".", "package"),
        ("Rust", (("crates/demo/.", "Rust", "crate"),), "crates/demo/.", "crate"),
        (
            "Rust",
            (("crates/demo", "Rust", "crate"), ("app/.", "Rust", "binary crate")),
            "app/.",
            "binary crate",
        ),
        ("Rust", (("app", "Rust", "crate"), ("app/.", "Rust", "crate")), "app/.", "crate"),
    ],
    ids=[
        "typescript_package_dot",
        "typescript_package_app_dot",
        "python_package_dot",
        "javascript_package_app_dot",
        "rust_package_dot",
        "rust_crate_crates_demo_dot",
        "rust_binary_crate_app_dot",
        "rust_crate_beside_the_plain_cell",
    ],
)
def test_a_buildable_unit_whose_cell_ends_in_a_dot_segment_is_refused_and_nothing_is_written(
    run, languages, units, shown_unit, kind
):
    _units_table_card(run, *units, languages=languages)

    _assert_refused_with_nothing_written(
        run, f"unit {shown_unit!r}", f"{kind!r}", "last segment is '.'"
    )


def test_a_root_crate_unit_refusal_is_the_change_texts_one_line(run):
    _units_table_card(run, ("", "Rust", "crate"))

    result = _assert_refused_with_nothing_written(run)

    assert result.stderr == (
        f"product-skeleton: {_sdd_path(run)}: unit '' has Kind 'crate' and sits at the product "
        "root — the Rust tree makes the root Cargo.toml the workspace's virtual manifest, with no "
        "[package] table, so no crate can be placed there and nothing was written. Move the unit, "
        "and the `Lives in` cell of each part that lives in it, to a path under crates/, and run "
        "again.\n"
    )


def test_a_dot_ending_unit_refusal_is_the_change_texts_one_line(run):
    _units_table_card(run, ("app/.", "Rust", "crate"))

    result = _assert_refused_with_nothing_written(run)

    assert result.stderr == (
        f"product-skeleton: {_sdd_path(run)}: unit 'app/.' has Kind 'crate' and its Unit cell's "
        "last segment is '.' — the launcher names what it places at a unit after that segment, "
        "and '.' is not a name, so the unit was refused and nothing was written. Write the cell "
        "without its trailing '.' segments, as `app` for `app/.` or as the empty cell for `.`, "
        "change the `Lives in` cell of each part that lives in it to match, and run again.\n"
    )


def test_a_root_crate_is_named_ahead_of_a_dot_ending_unit(run):
    _units_table_card(run, ("crates/demo/.", "Rust", "crate"), ("", "Rust", "crate"))

    _assert_refused_with_nothing_written(run, "unit ''", "'crate'", "at the product root")


@pytest.mark.parametrize(
    "first,second,reason",
    [
        (".", "", "at the product root"),
        ("zed/.", "app/.", "last segment is '.'"),
    ],
    ids=["two_root_crates", "two_dot_ending_crates"],
)
def test_the_first_unit_at_fault_in_table_order_is_named(run, first, second, reason):
    _units_table_card(run, (first, "Rust", "crate"), (second, "Rust", "crate"))

    _assert_refused_with_nothing_written(run, f"unit {first!r}", reason)


def test_a_dot_ending_unit_with_a_lives_in_gap_is_refused_naming_it(run):
    run.project("example-product", languages="Rust", slug="demo")
    run.sdd(
        rows=(("reader", "app/."), ("stray", "elsewhere")), units=(("app/.", "Rust", "crate"),)
    )

    _assert_refused_with_nothing_written(run, "unit 'app/.'")


def test_a_root_crate_unit_is_refused_whatever_case_the_card_spells_rust_in(run):
    _units_table_card(run, ("", "rust", "crate"), languages="rust")

    _assert_refused_with_nothing_written(run, "unit ''", "'crate'", "at the product root")


def test_a_root_crate_unit_is_refused_under_dry_run(run):
    _units_table_card(run, ("", "Rust", "crate"))

    _assert_refused_with_nothing_written(
        run, "unit ''", "'crate'", "at the product root", argv=("example-product", "--dry-run")
    )


def test_a_root_crate_unit_on_its_own_repository_writes_no_gitattributes_and_no_commit(run):
    product = _init_product_repo(run)
    _units_table_card(run, ("", "Rust", "crate"))
    head = _log(product, "%H")

    _assert_refused_with_nothing_written(run, "unit ''", "at the product root")

    assert not (product / ".gitattributes").exists()
    assert _log(product, "%H") == head


def test_a_dot_ending_crate_unit_over_a_built_product_of_its_own_repository_writes_nothing_and_commits_nothing(
    run,
):
    product = _init_product_repo(run)
    seed = _log(product, "%H")
    built = _real_rust_product(run, ("crates/demo", "Rust", "crate"))
    assert built.returncode == 0, built.stderr
    head = _log(product, "%H")
    assert head != seed
    _units_table_card(run, ("app/.", "Rust", "crate"))

    _assert_refused_with_nothing_written(run, "unit 'app/.'")

    assert _log(product, "%H") == head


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


# --- code integrity: the refusal order the header states for a root binary crate and both faults --

_LIVES_IN_REFUSAL = "§ 3's `Lives in` column must be a bare path relative to the product root"
_COVERAGE_REFUSAL = "§ 3 requires one unit per distinct `Lives in` value"
_NO_LIBRARY_REFUSAL = "has Kind 'binary crate' but the units table names no Rust 'crate' unit"
_ROOT_REFUSALS = ("at the product root", "last segment is '.'")


@pytest.mark.parametrize(
    "rows,units,expected",
    [
        (
            (("reader", "crates/demo"), ("app", ""), ("stray", "x y")),
            (("crates/demo", "Rust", "crate"), ("", "Rust", "binary crate")),
            _LIVES_IN_REFUSAL,
        ),
        (
            (("reader", "crates/demo"), ("app", ""), ("stray", "elsewhere")),
            (("crates/demo", "Rust", "crate"), ("", "Rust", "binary crate")),
            _COVERAGE_REFUSAL,
        ),
        ((("app", ""),), (("", "Rust", "binary crate"),), _NO_LIBRARY_REFUSAL),
        (
            (("app", ""), ("lib", "app/.")),
            (("", "Rust", "binary crate"), ("app/.", "Rust", "package")),
            _NO_LIBRARY_REFUSAL,
        ),
    ],
    ids=[
        "lives_in_cell_x_y",
        "lives_in_gap",
        "no_rust_crate_unit",
        "beside_a_dot_ending_package_and_no_rust_crate_unit",
    ],
)
def test_a_root_binary_crate_table_that_fails_an_earlier_check_gets_that_refusal(
    run, rows, units, expected
):
    # The header: the root binary crate's own refusal "comes after the table's other checks", and
    # the table gets neither the root `crate` refusal nor the `.`-segment refusal.
    run.project("example-product", languages="Rust", slug="demo")
    run.sdd(rows=rows, units=units)

    result = _assert_refused_with_nothing_written(run, expected)

    for refusal in _ROOT_REFUSALS:
        assert refusal not in result.stderr, result.stderr


def test_a_table_with_both_kinds_of_fault_gets_an_earlier_failing_check_first(run):
    # The header: such a table "gets the root refusal above, unless a check that runs ahead of
    # that refusal fails first".
    run.project("example-product", languages="Rust", slug="demo")
    run.sdd(
        rows=(("reader", ""), ("app", "app/."), ("stray", "x y")),
        units=(("", "Rust", "crate"), ("app/.", "Rust", "crate")),
    )

    result = _assert_refused_with_nothing_written(run, _LIVES_IN_REFUSAL)

    for refusal in _ROOT_REFUSALS:
        assert refusal not in result.stderr, result.stderr


@pytest.mark.parametrize(
    "statement",
    [
        "A table that names a Rust `binary crate` unit at the product root does not get the root "
        "`crate` refusal above or the `.`-segment refusal below. Its own refusal comes after the "
        "table's other checks, so a table that fails one of those first, such as one with a `Lives "
        "in` cell `x y` or one that names no Rust `crate` unit, gets that refusal instead.",
        "In a table that passes the run's other checks, a Rust `crate` unit below the root, under "
        "`crates/` or outside it, at a cell that does not end in a `.` segment, takes its frame at "
        "its own path. So does a Rust `binary crate` unit there when the table also names a Rust "
        "`crate` unit. With none, the run refuses the `binary crate` unit and writes nothing.",
    ],
    ids=["root_binary_crate_order", "below_the_root"],
)
def test_the_header_states_the_corrected_refusal_sentences(statement):
    assert statement in _header_prose()


def test_the_header_no_longer_says_a_root_binary_crate_gets_its_refusal_alone():
    assert "no other, whatever else" not in _header_prose()
