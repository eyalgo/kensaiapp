"""The frame planner over a checked mock of its source port: which tree a unit takes, what a
frame places, and when the product already holds it. And the union rule's text decision: what an
external product's `.gitattributes` must hold."""

from __future__ import annotations

from unittest.mock import call, create_autospec

import pytest

from kensai.domain.skeleton_plan import (
    UNION_COMMENT,
    UNION_RULE,
    Frame,
    FramePlanner,
    FrameShapeError,
    UnitKind,
    reanchor_gitignore,
    union_rule_text,
)
from kensai.ports.skeleton_sources import SkeletonSources

SLUG = "widget"
THE_TWO_LINES = (
    "# Added by the product-skeleton launcher — every changelog merges by union\n"
    "CHANGELOG.md merge=union\n"
)


def sources_of(*, directories=(), tree=None, present=()):
    sources = create_autospec(SkeletonSources, spec_set=True, instance=True)
    sources.template_is_directory.side_effect = lambda rel: rel in directories
    sources.template_tree.return_value = dict(tree or {})
    sources.product_has.side_effect = lambda rel: rel in present
    return sources


def plan(tree_files, *, tree="pylang", language="pylang", present=(), **options) -> Frame:
    sources = sources_of(tree=tree_files, present=present)
    return FramePlanner(sources=sources, package_slug=SLUG).plan(tree, language, **options)


def tree_for(kind, *directories):
    sources = sources_of(directories=directories)
    return FramePlanner(sources=sources, package_slug=SLUG).tree_for("PyLang", kind)


def test_a_scoped_kind_tree_is_chosen_first():
    assert tree_for(UnitKind.CRATE, "pylang", "pylang/crate", "pylang/crates/__PROJECT__") == (
        "pylang/crate"
    )


def test_a_crate_falls_back_to_the_legacy_crate_tree():
    assert tree_for(UnitKind.CRATE, "pylang", "pylang/crates/__PROJECT__") == (
        "pylang/crates/__PROJECT__"
    )


def test_a_package_falls_back_to_the_language_tree():
    assert tree_for(UnitKind.PACKAGE, "pylang", "pylang/crates/__PROJECT__") == "pylang"


def test_a_missing_tree_gives_the_scoped_path():
    assert tree_for(UnitKind.CRATE, "pylang") == "pylang/crate"
    assert tree_for(UnitKind.PACKAGE) == "pylang/package"


def test_a_binary_crate_takes_the_scoped_tree_then_the_legacy_one_then_the_scoped_path():
    scoped, legacy = "pylang/binary crate", "pylang/crates/__PROJECT__-app"

    assert tree_for(UnitKind.BINARY_CRATE, "pylang", scoped, legacy) == scoped
    assert tree_for(UnitKind.BINARY_CRATE, "pylang", legacy) == legacy
    assert tree_for(UnitKind.BINARY_CRATE, "pylang", "pylang/crates/__PROJECT__") == scoped


BINARY_MANIFEST = (
    '[package]\nname = "__PROJECT__-app"\n\n'
    "[dependencies]\n"
    '__PROJECT__ = { path = "../__PROJECT__" }\n'
    'anyhow = "1"\n'
)
BINARY_TREE = "pylang/crates/__PROJECT__-app"


def plan_binary(unit_path, library_units, *, files=None, present=()) -> Frame:
    sources = sources_of(tree=files or {"Cargo.toml": BINARY_MANIFEST}, present=present)
    return FramePlanner(sources=sources, package_slug=SLUG).plan_binary_crate(
        BINARY_TREE, "PyLang", unit_path=unit_path, library_units=library_units
    )


def manifest_of(frame: Frame, unit_path: str) -> str:
    return dict(frame.files)[f"{unit_path}/Cargo.toml" if unit_path else "Cargo.toml"]


def test_the_binary_manifest_depends_on_each_library_unit_in_the_order_given():
    frame = plan_binary("crates/demo-app", ("crates/core", "crates/io"))

    assert manifest_of(frame, "crates/demo-app") == (
        '[package]\nname = "demo-app"\n\n'
        "[dependencies]\n"
        'core = { path = "../core" }\n'
        'io = { path = "../io" }\n'
        'anyhow = "1"\n'
    )


def test_the_binary_manifest_keeps_the_order_given_when_it_is_not_the_names_order():
    """`core` before `io` is also the names' own order, so the case above cannot tell the order
    given from a sorted one."""
    frame = plan_binary("crates/demo-app", ("crates/io", "crates/core"))

    assert '[dependencies]\nio = { path = "../io" }\ncore = { path = "../core" }\n' in (
        manifest_of(frame, "crates/demo-app")
    )


def test_the_binary_crate_is_named_for_its_unit_whatever_the_slug():
    files = {"Cargo.toml": BINARY_MANIFEST, "src/__UNIT__.rs": "__PROJECT__ __UNIT__"}

    frame = plan_binary("crates/server", ("crates/core",), files=files)

    assert 'name = "server"\n' in manifest_of(frame, "crates/server")
    assert dict(frame.files)["crates/server/src/server.rs"] == "widget server"


def test_a_library_unit_at_the_product_root_takes_the_slug_and_a_relative_path():
    frame = plan_binary("crates/server", ("",))

    assert 'widget = { path = "../.." }\n' in manifest_of(frame, "crates/server")


def test_a_binary_unit_at_the_product_root_takes_the_slug():
    files = {"Cargo.toml": BINARY_MANIFEST, "src/main.rs": ""}

    frame = plan_binary("", ("crates/core",), files=files)

    assert [path for path, _text in frame.files] == ["Cargo.toml", "src/main.rs"]
    assert 'name = "widget"\n' in manifest_of(frame, "")
    assert 'core = { path = "crates/core" }\n' in manifest_of(frame, "")


@pytest.mark.parametrize(
    "files",
    [
        {"Cargo.toml": '[dependencies]\nanyhow = "1"\n'},
        {"Cargo.toml": '[dependencies]\n# __PROJECT__ = { path = "../__PROJECT__" }\n'},
        {"src/main.rs": ""},
    ],
    ids=["no_line", "the_line_commented_out", "no_manifest"],
)
def test_a_binary_tree_without_the_library_dependency_line_is_refused_as_our_defect(files):
    with pytest.raises(FrameShapeError, match=BINARY_TREE):
        plan_binary("crates/server", ("crates/core",), files=files)


def test_a_binary_frame_with_one_file_already_in_the_product_is_built():
    files = {"Cargo.toml": BINARY_MANIFEST, "src/main.rs": ""}

    frame = plan_binary(
        "crates/server", ("crates/core",), files=files, present=("crates/server/src/main.rs",)
    )

    assert frame.outcome == "built"
    assert frame.built == ("crates/server/src/main.rs",)


def test_a_readme_only_tree_is_skipped():
    assert plan({"README.md": "about"}) == Frame("skip", (), None, ())

    nested = plan({"README.md": "about", "docs/README.md": "kept"})

    assert nested.outcome == "copy"
    assert nested.files == (("docs/README.md", "kept"),)


def test_the_project_token_takes_the_slug_in_paths_and_contents():
    frame = plan({"src/__PROJECT__/main.py": "name = '__PROJECT__' __UNIT__"})

    assert frame.files == (("src/widget/main.py", "name = 'widget' __UNIT__"),)


def test_unit_tokens_take_the_unit_name_at_a_unit():
    files = {"__PROJECT__/__UNIT__.py": "__PROJECT__ __UNIT__"}
    options = {"tree": "pylang/package", "destination": "ui/app"}

    at_a_unit = plan(files, unit_path="ui/app/", **options)
    at_the_root = plan(files, unit_path="", tree="pylang/package")

    assert at_a_unit.files == (("ui/app/widget/app.py", "widget app"),)
    assert at_the_root.files == (("widget/widget.py", "widget widget"),)


def test_a_legacy_unit_tree_gives_both_tokens_the_unit_name():
    files = {"__PROJECT__/__UNIT__.py": "__PROJECT__ __UNIT__"}

    for tree in ("pylang", "pylang/crates/__PROJECT__"):
        frame = plan(files, tree=tree, language="PyLang", unit_path="libs/core")

        assert frame.files == (("core/core.py", "core core"),), tree


def test_files_are_prefixed_with_the_destination_in_sorted_source_order():
    frame = plan({"z.py": "z", "a/b.py": "b", "a.py": "a"}, destination="ui")

    assert [path for path, _ in frame.files] == ["ui/a.py", "ui/a/b.py", "ui/z.py"]


def test_the_gitignore_is_kept_out_of_files_and_reanchored():
    frame = plan(
        {".gitignore": "/__PROJECT__\nnode_modules/\n", "main.py": "x"}, destination="ui"
    )

    assert frame.files == (("ui/main.py", "x"),)
    assert frame.gitignore == "/ui/widget\nnode_modules/\n"


def test_excluded_top_directories_are_left_out():
    files = {"crates/x/lib.rs": "", "crates": "a file", "src/crates/y.rs": "", "main.rs": ""}

    frame = plan(files, exclude_top=("crates",))

    assert [path for path, _ in frame.files] == ["crates", "main.rs", "src/crates/y.rs"]


def test_a_present_file_makes_the_frame_built_naming_the_first():
    files = {"a.py": "", "b.py": "", "c.py": ""}

    frame = plan(files, destination="ui", present=("ui/c.py", "ui/b.py"))

    assert frame.outcome == "built"
    assert frame.built == ("ui/b.py", "ui/c.py")


def test_a_present_gitkeep_alone_does_not_make_the_frame_built():
    frame = plan({"tests/.gitkeep": "", "main.py": ""}, present=("tests/.gitkeep",))

    assert frame.outcome == "copy"
    assert frame.built == ()


def test_a_built_frame_still_hands_back_its_gitignore():
    frame = plan({".gitignore": "dist/\n", "main.py": ""}, present=("main.py",))

    assert (frame.outcome, frame.gitignore) == ("built", "dist/\n")


def test_the_product_is_asked_about_planned_files_only():
    sources = sources_of(
        tree={"README.md": "", ".gitignore": "", "kept/.gitkeep": "", "__PROJECT__.py": ""}
    )

    FramePlanner(sources=sources, package_slug=SLUG).plan("pylang", "pylang", destination="ui")

    assert sources.mock_calls == [
        call.template_tree("pylang"),
        call.product_has("ui/widget.py"),
    ]


def test_reanchoring_moves_a_leading_slash_and_a_middle_slash_and_a_negation_and_leaves_a_double_star():
    text = "# a/comment\n\n/target\ngen/out\n!/build\n**/cache/x\nnode_modules/\n"

    assert reanchor_gitignore(text, "ui") == (
        "# a/comment\n\n/ui/target\n/ui/gen/out\n!/ui/build\n**/cache/x\nnode_modules/\n"
    )
    assert reanchor_gitignore(text, "") == text


def test_no_file_gives_exactly_the_comment_and_the_rule():
    assert union_rule_text(None) == THE_TWO_LINES
    assert THE_TWO_LINES == f"{UNION_COMMENT}\n{UNION_RULE}\n"


def test_an_empty_file_gets_the_two_lines_with_no_blank_line():
    assert union_rule_text("") == THE_TWO_LINES


def test_a_last_line_with_no_newline_gets_one_before_the_two_lines():
    assert union_rule_text("*.png binary") == f"*.png binary\n{THE_TWO_LINES}"


def test_a_text_ending_in_a_newline_gains_no_blank_line():
    assert union_rule_text("*.png binary\n") == f"*.png binary\n{THE_TWO_LINES}"


def test_crlf_line_ends_are_kept_and_the_two_lines_follow():
    existing = "*.png binary\r\n*.sh eol=lf\r\n"

    assert union_rule_text(existing) == existing + THE_TWO_LINES


def test_a_trimmed_line_equal_to_the_rule_needs_nothing():
    assert union_rule_text("  CHANGELOG.md merge=union  ") is None
    assert union_rule_text("*.png binary\r\nCHANGELOG.md merge=union\r\n*.sh eol=lf\r\n") is None


def test_a_comment_holding_the_rule_does_not_hold_it():
    existing = "# CHANGELOG.md merge=union\n"

    assert union_rule_text(existing) == existing + THE_TWO_LINES


def test_only_a_newline_ends_a_line_so_a_comment_is_never_split_into_the_rule():
    # git ends an attributes line at a newline alone; a separator Python's `splitlines` also
    # breaks on stays inside the comment.
    existing = "# note\u2028CHANGELOG.md merge=union\n"

    assert union_rule_text(existing) == existing + THE_TWO_LINES


def test_other_attributes_for_the_changelog_are_followed_by_the_rule():
    for other in ("CHANGELOG.md -merge\n", "CHANGELOG.md merge=union -text\n"):
        assert union_rule_text(other) == other + THE_TWO_LINES, other
