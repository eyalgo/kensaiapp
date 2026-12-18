"""The value sets an environment decision is made of."""

from __future__ import annotations

from enum import Enum

__version__ = "1.0.0"


class Architecture(str, Enum):
    ARM64 = "arm64"
    AMD64 = "amd64"


class OverrideKind(str, Enum):
    MACOS_GUEST = "macos-guest"
    CONTAINER = "container"
    OWNERS_MAC = "owners-mac"
    NEITHER = "neither"
