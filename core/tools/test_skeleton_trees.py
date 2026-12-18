"""A skeleton tree may carry no placeholder token but the one the launcher substitutes.

WHY THIS EXISTS, AND WHY IT IS A TEST RATHER THAN A CHECK IN THE LAUNCHER
    `core/tools/kensai/entrypoints/product-skeleton/launcher.sh` copies these
    trees into a product, substituting
    one token, and at a `binary crate` unit replacing the manifest's library dependency line too.
    It used to also scan every copied file and refuse the run on a placeholder-shaped
    token it did not know. That check was in the wrong place: **the trees are ours.** They are
    vendored under `core/templates/skeleton-templates/`, authored in this repo, and reviewed in
    this repo — so the scan was a check on our own artifacts, executed on the owner's machine at
    copy time, which is the last moment anything can be done about it and long after the bad tree
    shipped.

    It also could not tell code from a placeholder, and every shape tried made that worse in a
    different way. `<project>` refused `Vec<String>` and `Option<T>`, and `<head>` in
    `typescript/index.html` forced an exemption by file extension which then let a genuine stray
    token through in that one file type. `{{project}}` refused Python's and Rust's literal-brace
    escape, and silently rewrote a format string that happened to contain it. `__PROJECT__` — the
    token the launcher substitutes today — would have to be scanned for as `__…__`, which is
    `__name__`, `__main__`, `__future__`, `__file__` and `__pycache__`, five of them in `python/`
    alone, and `__DEV__` is a live bundler convention in the two JavaScript trees.

    That last one is why no shape ever fixes this. A placeholder is only a placeholder because we
    agreed it is; a scanner has nothing to tell it apart from the identifier beside it, and each
    shape simply moves which legitimate construct it collides with.

    A test does not have that problem. It runs in CI against a known set of files, its false
    positive is a red build at authoring time rather than a refusal in front of the owner, and
    when a tree legitimately needs one of these shapes the exemption is written here, once, with
    its reason — which is a conversation a launcher cannot have with anyone.

WHAT IS SCANNED
    Exactly what the launcher copies: every file under `core/templates/skeleton-templates/<lang>/`
    except that tree's own `README.md`, which is excluded from the copy by
    `core/tools/kensai/domain/skeleton_plan.py` (`_TREE_README`, and the `rel != _TREE_README`
    filter in `FramePlanner._tree_sources`) and may therefore quote any token it likes. Content
    and relative path both, because the launcher substitutes in both.

WHAT COUNTS AS A PLACEHOLDER-SHAPED TOKEN
    Three shapes, each with its own reason, and none of them a judgement call:

    - `__UPPERCASE__` other than `__PROJECT__` — the token's own shape, so this is the rule that
      catches a tree inventing a second one. That includes `__UNIT__`, which the launcher does
      substitute, but only when the SDD carries a units table: with none, `FramePlanner.plan` is
      given no `unit_path` and replaces `__PROJECT__` and nothing else, so a tree carrying
      `__UNIT__` would land with it literal. Every tree here is copied on both paths. Uppercase
      only, which is what keeps `__name__`, `__main__`, `__future__`, `__file__` and
      `__pycache__` out of it. `__DEV__` and `__VERSION__`
      are a real bundler convention and would trip this: if a tree ever needs one, exempt that file
      here, with the reason, rather than widening the shape.
    - the project-stamper's tokens `<project>`, `<name>`, `<scope>` — a closed set of three exact
      strings, so no generic and no HTML tag can trip it. They are here because they are the
      shapes a tree author reaches for by mistake:
      `skills/interactive-product/.claude/skills/project-stamp/` substitutes them when it stamps
      a project's **management folder**, and nothing substitutes them here.
      The two are separate systems that never touch the same files.
    - `{{identifier}}` — residue from the shape the placeholder briefly had on 2026-09-02, and the
      shape a hand-written template reaches for by habit. A Python or Rust format string wanting a
      literal brace around a bare identifier (`format!("{{name}}")`) is the one legitimate
      construct this refuses; no tree has needed it, and the day one does, exempt that file here.

    A generic (`Vec<String>`, `Record<string, unknown>`) and an HTML tag (`<head>`) match none of
    the three. That is the whole point of stating shapes rather than scanning for angle brackets.
"""

from __future__ import annotations

import json
import os
import re
import tomllib
from pathlib import Path

import pytest

from kensai.adapters.skeleton_sources import DiskSkeletonSources
from kensai.domain.skeleton_plan import (
    BINARY_LIBRARY_DEPENDENCY_LINE,
    FrameOutcome,
    FramePlanner,
    UnitKind,
)

REPO = Path(__file__).resolve().parents[2]
TREES = REPO / "core" / "templates" / "skeleton-templates"

# The one token the launcher substitutes, from `launcher.sh`'s `substitute()`.
SUBSTITUTED_TOKEN = "__PROJECT__"

# `__UPPERCASE__` — the substituted token's own shape. Uppercase only, so `__name__`, `__main__`,
# `__future__`, `__file__` and `__pycache__` are not tokens.
_SCREAMING = re.compile(r"__([A-Z][A-Z0-9_]*)__")
# The project-stamper's set, as exact strings rather than a shape.
_STAMPER_TOKENS = ("<project>", "<name>", "<scope>")
# `{{identifier}}` — residue from the shape the placeholder briefly had; nothing substitutes it.
_BRACED = re.compile(r"\{\{([A-Za-z][A-Za-z0-9_]*)\}\}")


def _copied_files() -> list[Path]:
    """Every file the launcher would copy, from disk — never from a list here, so a file added to
    a tree tomorrow is covered without anyone remembering to add it."""
    if not TREES.is_dir():
        return []
    out = []
    for tree in sorted(p for p in TREES.iterdir() if p.is_dir()):
        for path in sorted(tree.rglob("*")):
            if path.is_file() and path.relative_to(tree) != Path("README.md"):
                out.append(path)
    return out


def _tokens_in(text: str) -> list[str]:
    found = [f"__{m}__" for m in _SCREAMING.findall(text) if f"__{m}__" != SUBSTITUTED_TOKEN]
    found += [t for t in _STAMPER_TOKENS if t in text]
    found += ["{{" + m + "}}" for m in _BRACED.findall(text)]
    return found


def _id(path: Path) -> str:
    return str(path.relative_to(TREES))


def test_there_are_trees_to_check():
    """Guard the guard. An empty glob would make every test below vacuously pass, so the walk
    must find the trees and the files the launcher copies from them."""
    assert TREES.is_dir(), f"no skeleton trees at {TREES}"
    assert _copied_files(), f"no copied files found under {TREES}"


def test_the_substituted_token_is_actually_used_by_a_tree():
    """The other half of the guard: if no tree carried the token, the rules below would be
    checking that nothing contains anything, and a migration that renamed the token everywhere
    except in the launcher would pass."""
    carriers = [
        p
        for p in _copied_files()
        if SUBSTITUTED_TOKEN in p.read_text(encoding="utf-8", errors="replace")
        or SUBSTITUTED_TOKEN in str(p)
    ]
    assert carriers, (
        f"no tree file carries {SUBSTITUTED_TOKEN} in its content or its path — either the token "
        "changed and this file was not updated with it, or the trees stopped naming the product "
        "at all"
    )


@pytest.mark.parametrize("path", _copied_files(), ids=_id)
def test_a_copied_file_carries_no_placeholder_token_the_launcher_will_not_substitute(path: Path):
    hits = _tokens_in(path.read_text(encoding="utf-8", errors="replace"))

    assert not hits, (
        f"{_id(path)} carries {sorted(set(hits))}, which the skeleton launcher does not "
        f"substitute — it would be copied into a product verbatim. The one token a tree may "
        f"carry is {SUBSTITUTED_TOKEN}."
    )


@pytest.mark.parametrize("path", _copied_files(), ids=_id)
def test_a_copied_files_path_carries_no_placeholder_token_the_launcher_will_not_substitute(path: Path):
    """Paths as well as contents: the launcher substitutes in both, so a directory named
    `crates/{{scope}}/` lands as a directory of that name just as surely as a line of text does."""
    rel = str(path.relative_to(TREES.parent))
    hits = _tokens_in(rel)

    assert not hits, (
        f"the path {rel} carries {sorted(set(hits))}, which the skeleton launcher does not "
        f"substitute — the directory would land in the product named exactly that."
    )


# --- the Shell tree holds a frame ----------------------------------------------------------------

SHELL_TREE = TREES / "shell"


def _shell_placed_files() -> list[str]:
    """The paths `shell/` places in a product, from disk: every file except its own README."""
    return sorted(
        str(p.relative_to(SHELL_TREE))
        for p in SHELL_TREE.rglob("*")
        if p.is_file() and p.relative_to(SHELL_TREE) != Path("README.md")
    )


def test_the_shell_readme_names_every_file_its_tree_places():
    readme = (SHELL_TREE / "README.md").read_text(encoding="utf-8")

    missing = [path for path in _shell_placed_files() if path not in readme]

    assert _shell_placed_files(), "shell/ places nothing, so the README has nothing to name"
    assert not missing, f"shell/README.md does not name {missing}"


def test_the_shell_tree_holds_a_frame_besides_its_readme():
    assert _shell_placed_files(), "shell/ holds only its README, so no frame is placed from it"


def test_the_shell_tree_places_its_runner_one_harness_test_and_the_layer5_keep():
    assert _shell_placed_files() == [
        "tests/e2e/.gitkeep",
        "tests/run.sh",
        "tests/unit/test_the_harness_runs.sh",
    ]


def test_the_shell_harness_test_says_it_is_scaffolding():
    text = (SHELL_TREE / "tests/unit/test_the_harness_runs.sh").read_text(encoding="utf-8")

    assert "Delete it once this product has a real test." in text


def test_the_shell_tree_scripts_are_executable_and_carry_no_version_line():
    scripts = [SHELL_TREE / path for path in _shell_placed_files() if path.endswith(".sh")]

    assert [s.name for s in scripts] == ["run.sh", "test_the_harness_runs.sh"]
    for script in scripts:
        assert os.access(script, os.X_OK), f"{script.name} is not executable on disk"
        lines = script.read_text(encoding="utf-8").splitlines()
        assert not [line for line in lines if line.startswith("# Version:")], script.name


# --- the JavaScript tree files its harness test in the unit folder -------------------------------

JAVASCRIPT_TREE = TREES / "javascript"
JAVASCRIPT_HARNESS_TEST = "tests/unit/the-harness-runs.test.js"


def _javascript_placed_files() -> list[str]:
    """The paths `javascript/` places in a product, from disk: every file except its own README."""
    return sorted(
        str(p.relative_to(JAVASCRIPT_TREE))
        for p in JAVASCRIPT_TREE.rglob("*")
        if p.is_file() and p.relative_to(JAVASCRIPT_TREE) != Path("README.md")
    )


def test_the_javascript_tree_places_its_harness_test_in_the_unit_folder():
    """The whole placed set, so the harness test sits in the unit folder and nowhere else, and no
    lockfile and no installed module ships with the frame."""
    assert _javascript_placed_files() == [
        ".gitignore",
        "errors.js",
        "main.js",
        "package.json",
        "tests/application/.gitkeep",
        "tests/e2e/.gitkeep",
        "tests/integration/.gitkeep",
        JAVASCRIPT_HARNESS_TEST,
    ]


def test_the_javascript_harness_test_says_it_is_scaffolding():
    text = (JAVASCRIPT_TREE / JAVASCRIPT_HARNESS_TEST).read_text(encoding="utf-8")

    assert "Delete it once this product has a real test." in text
    assert "from '../../errors.js'" in text
    assert f"// Run: node --test {JAVASCRIPT_HARNESS_TEST}" in text.splitlines()


# --- the Rust and TypeScript frames keep their scaffolding test, test script and dependencies ----

_RUST_TREE = TREES / "rust"
_RUST_CRATE = _RUST_TREE / "crates" / "__PROJECT__"
_RUST_APP_CRATE = _RUST_TREE / "crates" / "__PROJECT__-app"
_TYPESCRIPT_TREE = TREES / "typescript"
_SCAFFOLDING = "It is scaffolding, not a test of the product."


def _manifest(folder: Path) -> dict:
    return tomllib.loads((folder / "Cargo.toml").read_text(encoding="utf-8"))


def test_the_rust_and_typescript_harness_tests_say_they_are_scaffolding():
    rust_module = (_RUST_CRATE / "src/error.rs").read_text(encoding="utf-8")
    rust = (_RUST_CRATE / "src/error/tests.rs").read_text(encoding="utf-8")
    typescript = (_TYPESCRIPT_TREE / "tests/unit/the-harness-runs.test.ts").read_text(
        encoding="utf-8"
    )

    assert _SCAFFOLDING in rust
    assert "Delete it once this module has a real test." in rust
    assert "#[cfg(test)]\nmod tests;" in rust_module
    assert "mod tests {" not in rust_module
    assert "#[test]" not in rust_module
    assert _SCAFFOLDING in typescript
    assert "Delete it once this product has a real test." in typescript


def test_the_rust_harness_comment_and_readme_describe_the_child_file_layout():
    # CP-2289: the tree's README and the harness test's own comment describe the child file
    # `<module>/tests.rs`, and neither still places layer 1 inside the module's own file.
    harness_doc = " ".join(
        line.removeprefix("//!").strip()
        for line in (_RUST_CRATE / "src/error/tests.rs").read_text(encoding="utf-8").splitlines()
        if line.startswith("//!")
    )
    readme = " ".join((_RUST_TREE / "README.md").read_text(encoding="utf-8").split())

    assert "the child file `error/tests.rs` beside `error.rs`" in harness_doc
    assert "`#[cfg(test)] mod tests;`" in harness_doc
    assert "inside the module's own file" not in harness_doc
    assert "the child file `<module>/tests.rs` beside the module file" in readme
    assert "`#[cfg(test)] mod tests;`" in readme
    assert "inside the module they test" not in readme
    assert "inside the module's own file" not in readme


def test_the_typescript_test_script_and_both_frames_dependencies_are_unchanged():
    """The `test` script keeps covering layers 1–4, and neither frame gains a framework."""
    package = json.loads((_TYPESCRIPT_TREE / "package.json").read_text(encoding="utf-8"))
    members = {"library": _manifest(_RUST_CRATE), "binary": _manifest(_RUST_APP_CRATE)}

    assert package["scripts"]["test"] == "vitest run"
    assert package["scripts"]["test:e2e"] == "playwright test"
    assert sorted(package["devDependencies"]) == [
        "@playwright/test",
        "@vitest/browser-playwright",
        "oxfmt",
        "oxlint",
        "oxlint-tsgolint",
        "typescript",
        "vite",
        "vitest",
    ]
    assert "dependencies" not in package
    external, local = set(), {}
    for role, manifest in members.items():
        assert not {"dev-dependencies", "build-dependencies", "target"} & set(manifest), role
        for name, spec in manifest["dependencies"].items():
            if isinstance(spec, dict) and "path" in spec:
                local[(role, name)] = spec["path"]
            else:
                external.add(name)
    assert sorted(external) == ["anyhow", "thiserror"]
    assert local == {("binary", "__PROJECT__"): "../__PROJECT__"}


# --- the Rust frame's README cites the pack by section, and each quote sits under its section ----

_RUST_PACK_TESTING = (
    REPO / "core" / "doctrine" / "engineering" / "languages" / "rust" / "testing.md"
)


def _pack_section(text, heading):
    """The `## ` section of a pack whose heading is `heading`, up to the next `## ` heading."""
    start = text.index(f"\n## {heading}\n")
    end = text.find("\n## ", start + 1)
    return text[start:] if end == -1 else text[start:end]


def test_the_rust_readme_cites_the_pack_by_section_and_each_quote_sits_under_it():
    """A line citation goes stale when the pack moves; a section citation holds while its quote
    does. A quote is matched on its words, so a full stop the README closes it with is not part
    of it."""
    readme = " ".join((TREES / "rust" / "README.md").read_text(encoding="utf-8").split())
    pack = _RUST_PACK_TESTING.read_text(encoding="utf-8")

    assert "testing.md:74" not in readme
    assert "testing.md:135" not in readme
    cited = {
        "The rules that make that table work": (
            "optional, and inapplicable without a UI. A CLI or a library has no components"
        ),
        "Layers 6–7 — acceptance-time": (
            "The content of a layer-6 or layer-7 rule is the product's"
        ),
    }
    for heading, quote in cited.items():
        assert f"`testing.md` § *{heading}*" in readme, heading
        assert quote in readme, quote
        assert quote in " ".join(_pack_section(pack, heading).split()), heading


# --- the Rust frame is a library crate and a binary crate ----------------------------------------


def _files_under(folder: Path) -> set[str]:
    return {p.relative_to(folder).as_posix() for p in folder.rglob("*") if p.is_file()}


def test_the_rust_frame_holds_a_library_crate_and_a_binary_crate():
    crates = _RUST_TREE / "crates"
    library, binary = _manifest(_RUST_CRATE), _manifest(_RUST_APP_CRATE)
    root = _manifest(_RUST_TREE)

    assert {p.name for p in crates.iterdir() if p.is_dir()} == {"__PROJECT__", "__PROJECT__-app"}
    assert _files_under(_RUST_CRATE) == {
        "Cargo.toml",
        "src/error.rs",
        "src/error/tests.rs",
        "src/lib.rs",
    }
    assert _files_under(_RUST_APP_CRATE) == {"Cargo.toml", "src/main.rs"}
    assert library["package"]["name"] == "__PROJECT__"
    assert binary["package"]["name"] == "__PROJECT__-app"
    for manifest in (library, binary):
        assert manifest["package"]["edition"] == "2024"
        assert manifest["lints"]["workspace"] is True
        assert not {"bin", "lib"} & set(manifest)
    assert binary["dependencies"]["__PROJECT__"]["path"] == "../__PROJECT__"
    assert root["workspace"]["members"] == ["crates/*"]
    assert root["workspace"]["lints"]["rust"]["unsafe_code"] == "forbid"
    assert "package" not in root


def test_the_rust_frame_places_both_members_from_the_card_and_only_the_library_crate_for_a_crate_unit(
    tmp_path,
):
    planner = FramePlanner(
        sources=DiskSkeletonSources(templates_root=str(TREES), product_path=str(tmp_path)),
        package_slug="example-product",
    )

    card_only = planner.plan("rust", "Rust")
    unit_tree = planner.tree_for("Rust", UnitKind.CRATE)
    unit = planner.plan(unit_tree, "Rust", destination="crates/reader", unit_path="crates/reader")
    product_level = planner.plan("rust", "Rust", exclude_top=("crates",))

    placed = dict(card_only.files)
    assert card_only.outcome is FrameOutcome.COPY
    assert {path for path in placed if path.startswith("crates/")} == {
        "crates/example-product/Cargo.toml",
        "crates/example-product/src/error.rs",
        "crates/example-product/src/error/tests.rs",
        "crates/example-product/src/lib.rs",
        "crates/example-product-app/Cargo.toml",
        "crates/example-product-app/src/main.rs",
    }
    library = tomllib.loads(placed["crates/example-product/Cargo.toml"])
    binary = tomllib.loads(placed["crates/example-product-app/Cargo.toml"])
    assert library["package"]["name"] == "example-product"
    assert binary["package"]["name"] == "example-product-app"
    assert binary["dependencies"]["example-product"]["path"] == "../example-product"

    assert unit_tree == "rust/crates/__PROJECT__"
    unit_files = dict(unit.files)
    assert set(unit_files) == {
        "crates/reader/Cargo.toml",
        "crates/reader/src/error.rs",
        "crates/reader/src/error/tests.rs",
        "crates/reader/src/lib.rs",
    }
    assert tomllib.loads(unit_files["crates/reader/Cargo.toml"])["package"]["name"] == "reader"

    assert {path for path, _text in product_level.files} == {
        "Cargo.toml",
        "rust-toolchain.toml",
        "rustfmt.toml",
    }
    assert product_level.gitignore == (_RUST_TREE / ".gitignore").read_text(encoding="utf-8")


def test_the_real_binary_manifest_holds_the_library_dependency_line_once_under_dependencies():
    """The line the planner replaces at a `binary crate` unit. Without it the planner raises, so a
    tree that lost it must fail here and never reach an owner."""
    lines = (_RUST_APP_CRATE / "Cargo.toml").read_text(encoding="utf-8").splitlines()

    assert lines.count(BINARY_LIBRARY_DEPENDENCY_LINE) == 1
    above = lines[: lines.index(BINARY_LIBRARY_DEPENDENCY_LINE)]
    assert [line for line in above if line.startswith("[")][-1] == "[dependencies]"


@pytest.mark.parametrize("library", ["demo", "engine"])
def test_the_real_rust_frame_places_a_binary_crate_at_a_unit(tmp_path, library):
    planner = FramePlanner(
        sources=DiskSkeletonSources(templates_root=str(TREES), product_path=str(tmp_path)),
        package_slug="demo",
    )

    tree = planner.tree_for("Rust", UnitKind.BINARY_CRATE)
    frame = planner.plan_binary_crate(
        tree, "Rust", unit_path="crates/demo-app", library_units=(f"crates/{library}",)
    )

    placed = dict(frame.files)
    assert tree == "rust/crates/__PROJECT__-app"
    assert frame.outcome is FrameOutcome.COPY
    assert set(placed) == {"crates/demo-app/Cargo.toml", "crates/demo-app/src/main.rs"}
    manifest = tomllib.loads(placed["crates/demo-app/Cargo.toml"])
    shipped = _manifest(_RUST_APP_CRATE)
    assert manifest["package"]["name"] == "demo-app"
    assert manifest["package"]["edition"] == shipped["package"]["edition"]
    assert manifest["lints"] == shipped["lints"] == {"workspace": True}
    assert manifest["dependencies"] == {
        library: {"path": f"../{library}"},
        "anyhow": shipped["dependencies"]["anyhow"],
    }
    assert placed["crates/demo-app/src/main.rs"] == (_RUST_APP_CRATE / "src/main.rs").read_text(
        encoding="utf-8"
    )


def test_the_rust_readme_file_table_names_exactly_the_files_its_tree_places():
    """A row's first backticked span is its path; what follows it in the cell is a qualifier."""
    readme = (_RUST_TREE / "README.md").read_text(encoding="utf-8")
    table = _pack_section(readme, "What is here, and which packet file fixed it")

    named = {line.split("`")[1] for line in table.splitlines() if line.startswith("| `")}

    assert named == _files_under(_RUST_TREE) - {"README.md"}
