"""The skeleton sources port — the three reads the frame planner asks for.

`SkeletonSources` is a plain class, never a structural interface: the real adapter subclasses it,
and a fake satisfies it by subclassing it. Every `rel` is a `/`-separated relative path: under the
templates root for the template reads, under the product folder for `product_has`.
"""

from __future__ import annotations

__all__ = ["SkeletonSources"]


class SkeletonSources:
    def template_is_directory(self, rel: str) -> bool:
        """`True` when a directory, or a link to one, is at `rel` under the templates root."""
        raise NotImplementedError

    def template_tree(self, rel: str) -> dict[str, str]:
        """Every file under the template tree at `rel`, keyed by its path relative to that tree.

        Each text is the file decoded as UTF-8, every line end read as `\\n`. A linked directory
        inside the tree is not descended. A tree that is not there gives `{}`.
        """
        raise NotImplementedError

    def product_has(self, rel: str) -> bool:
        """`True` when anything other than a dangling link sits at `rel` under the product."""
        raise NotImplementedError
