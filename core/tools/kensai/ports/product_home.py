"""The product-home port — where a project's card says its product lives.

`ProductHome` is a plain class: the real adapter subclasses it.
"""

from __future__ import annotations

from pathlib import Path

__all__ = ["ProductHome", "ProductHomeError"]


class ProductHomeError(Exception):
    """The card places no product that is there; the message says why and what to fix."""


class ProductHome:
    def repository(self, instance: Path, card: str) -> Path | None:
        """The root of the repository the product of `card` has apart from `instance`'s own.

        None when the product lives inside the instance's repository. `card` is the text of the
        project's `project.md`. A card that names no product, or one that is not there, raises
        `ProductHomeError`.
        """
        raise NotImplementedError
