"""The card-declared `ProductHome` — each answer is `core/tools/development_path.py`'s own.

How a card's line is read, and when an absolute path is still inside the instance, are that
module's rules. None is written a second time.
"""

from __future__ import annotations

from pathlib import Path

import development_path
from kensai.ports.product_home import ProductHome, ProductHomeError

__all__ = ["DeclaredProductHome"]


class DeclaredProductHome(ProductHome):
    def __init__(self, *, repos: development_path.Repos, user_home: str | None) -> None:
        self._repos = repos
        self._user_home = user_home

    def repository(self, instance: Path, card: str) -> Path | None:
        try:
            # The contract is asked for no one change: its repositories do not depend on the key.
            contract = development_path.resolve(
                card, str(instance), project="", key="", repos=self._repos, home=self._user_home
            )
        except development_path.ToolError as error:
            raise ProductHomeError(error.message) from error
        if contract["kind"] == development_path.RELATIVE:
            return None
        return Path(contract["product_repo"])
