"""One prerequisite check for real-analyzer fixtures; excluded from portable builds."""
from collections.abc import Callable, Mapping

import pytest


def require_tool(tool: str, variable: str, environment: Mapping[str, str],
                 lookup: Callable[[str], str | None]) -> str:
    configured = environment.get(variable)
    resolved = lookup(configured) if configured else None
    if resolved is None:
        pytest.skip(f"{tool} unavailable: set {variable} to the installed pinned executable")
    return resolved
