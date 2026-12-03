"""The real skeleton sources — reads the templates root and the product folder from the disk.

The shared `FileSystem` port is not used here: its read turns newline translation off and its
listing follows a linked folder, so a template tree would be planned differently through it.
"""

from __future__ import annotations

import os

from kensai.ports.skeleton_sources import SkeletonSources

__all__ = ["DiskSkeletonSources"]


class DiskSkeletonSources(SkeletonSources):
    def __init__(self, *, templates_root: str, product_path: str) -> None:
        self._templates_root = templates_root
        self._product_path = product_path

    def template_is_directory(self, rel: str) -> bool:
        return os.path.isdir(os.path.join(self._templates_root, rel))

    def template_tree(self, rel: str) -> dict[str, str]:
        tree = os.path.join(self._templates_root, rel)
        texts: dict[str, str] = {}
        # `os.walk` leaves a linked folder undescended unless told otherwise.
        for folder, _folders, names in os.walk(tree):
            for name in names:
                path = os.path.join(folder, name)
                with open(path, encoding="utf-8") as file:
                    texts[os.path.relpath(path, tree)] = file.read()
        return texts

    def product_has(self, rel: str) -> bool:
        return os.path.exists(os.path.join(self._product_path, rel))
