"""The real environment — answers from the mapping it is handed, and reads nothing of its own.

This module imports nothing from `os`: the process's own environment is read where the process is
wired together and handed in as `variables`, never reached for here.
"""

from __future__ import annotations

from collections.abc import Mapping

from kensai.ports.environment import Environment

__all__ = ["MappingEnvironment"]


class MappingEnvironment(Environment):
    def __init__(self, *, variables: Mapping[str, str]) -> None:
        # A copy, so a later change to the caller's mapping reaches no answer, and nothing here
        # ever writes to the mapping the caller handed in.
        self._variables = dict(variables)

    def get(self, name: str) -> str | None:
        return self._variables.get(name)
