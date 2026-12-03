"""The disk adapter of the skeleton sources port, over folders it is handed under `tmp_path`."""

from __future__ import annotations

from pathlib import Path

import pytest

from kensai.adapters.skeleton_sources import DiskSkeletonSources


def disk(tmp_path: Path) -> tuple[DiskSkeletonSources, Path, Path]:
    templates, product = tmp_path / "templates", tmp_path / "product"
    templates.mkdir()
    product.mkdir()
    sources = DiskSkeletonSources(templates_root=str(templates), product_path=str(product))
    return sources, templates, product


def write(root: Path, rel: str, data: bytes) -> None:
    path = root / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)


def test_a_folder_and_a_link_to_a_folder_are_template_directories(tmp_path):
    sources, templates, _product = disk(tmp_path)
    write(templates, "pylang/package/main.py", b"x")
    (templates / "linked").symlink_to(templates / "pylang")

    assert sources.template_is_directory("pylang")
    assert sources.template_is_directory("pylang/package")
    assert sources.template_is_directory("linked")
    assert not sources.template_is_directory("pylang/package/main.py")
    assert not sources.template_is_directory("pylang/crate")


def test_a_tree_is_read_with_every_file_keyed_by_its_relative_path(tmp_path):
    sources, templates, _product = disk(tmp_path)
    write(templates, "pylang/README.md", b"about")
    write(templates, "pylang/.gitignore", b"dist/\n")
    write(templates, "pylang/src/__PROJECT__/main.py", "café __PROJECT__\n".encode())
    write(templates, "other/not_this.py", b"")

    assert sources.template_tree("pylang") == {
        "README.md": "about",
        ".gitignore": "dist/\n",
        "src/__PROJECT__/main.py": "café __PROJECT__\n",
    }


def test_a_linked_tree_and_a_linked_file_are_read(tmp_path):
    sources, templates, _product = disk(tmp_path)
    write(templates, "pylang/main.py", b"x")
    (templates / "pylang/alias.py").symlink_to(templates / "pylang/main.py")
    (templates / "linked").symlink_to(templates / "pylang")

    assert sources.template_tree("linked") == {"main.py": "x", "alias.py": "x"}


def test_a_tree_that_is_not_there_reads_as_empty(tmp_path):
    sources, _templates, _product = disk(tmp_path)

    assert sources.template_tree("pylang") == {}


def test_a_linked_folder_inside_a_tree_is_not_descended(tmp_path):
    sources, templates, _product = disk(tmp_path)
    write(templates, "pylang/main.py", b"x")
    write(templates, "elsewhere/inner.py", b"y")
    (templates / "pylang/linked").symlink_to(templates / "elsewhere")

    assert sources.template_tree("pylang") == {"main.py": "x"}


def test_a_crlf_template_file_reads_with_lf(tmp_path):
    sources, templates, _product = disk(tmp_path)
    write(templates, "pylang/main.py", b"one\r\ntwo\rthree\n")

    assert sources.template_tree("pylang") == {"main.py": "one\ntwo\nthree\n"}


def test_a_template_file_that_is_not_utf8_is_not_read_as_something_else(tmp_path):
    sources, templates, _product = disk(tmp_path)
    write(templates, "pylang/main.py", b"\xff\xfe")

    with pytest.raises(UnicodeDecodeError):
        sources.template_tree("pylang")


def test_a_file_a_folder_and_a_live_link_are_in_the_product(tmp_path):
    sources, _templates, product = disk(tmp_path)
    write(product, "app/main.py", b"x")
    (product / "link.py").symlink_to(product / "app/main.py")

    assert sources.product_has("app/main.py")
    assert sources.product_has("app")
    assert sources.product_has("link.py")


def test_a_missing_path_and_a_dangling_link_are_not_in_the_product(tmp_path):
    sources, _templates, product = disk(tmp_path)
    (product / "dangling.py").symlink_to(product / "nowhere.py")

    assert not sources.product_has("main.py")
    assert not sources.product_has("dangling.py")
