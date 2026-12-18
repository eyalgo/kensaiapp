"""Generation reads shared bytes and writes only a preflighted product-owned set."""
from __future__ import annotations


class SupportCollision(ValueError):
    """The caller reports conflicting or partial product-owned quality support."""


class QualitySource:

    def render(
        self, roots: tuple[tuple[str, tuple[str, ...]], ...]
    ) -> tuple[tuple[str, bytes], ...]:
        raise NotImplementedError


class QualityTarget:
    def read(self, path: str) -> bytes | None:
        raise NotImplementedError

    def write(self, path: str, content: bytes) -> None:
        raise NotImplementedError
