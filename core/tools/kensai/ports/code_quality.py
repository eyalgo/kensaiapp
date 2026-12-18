"""Portable effect contracts; concrete inventory and analyzers are wired at the entry point."""
from __future__ import annotations

from dataclasses import dataclass


class Inventory:
    """Tracked repository-relative paths and exact source bytes, without following aliases."""

    def tracked_files(self) -> tuple[str, ...]:
        raise NotImplementedError

    def canonical_path(self, path: str) -> str:
        raise NotImplementedError

    def read_source(self, path: str) -> bytes:
        raise NotImplementedError


class AnalysisError(ValueError):
    """The entry point records a required analysis that could not be completed."""


class ToolNotInstalled(Exception):
    """The configured executable cannot be found; coverage stays unavailable."""


@dataclass(frozen=True)
class ProcessResult:
    returncode: int | None
    stdout: str
    stderr: str
    not_installed: bool = False


@dataclass(frozen=True)
class Stage:
    path: str
    names: tuple[tuple[str, str], ...]


class Processes:
    def run(self, command: tuple[str, ...], cwd: str) -> ProcessResult:
        raise NotImplementedError


PORTABLE_MODULES = (
    "kensai/__init__.py", "kensai/domain/__init__.py", "kensai/ports/__init__.py",
    "kensai/adapters/__init__.py", "kensai/entrypoints/__init__.py",
    "kensai/domain/code_quality/__init__.py", "kensai/domain/code_quality/model.py",
    "kensai/domain/code_quality/budget.py", "kensai/domain/code_quality/scope.py",
    "kensai/domain/code_quality/collect.py",
    "kensai/domain/code_quality/effects.py", "kensai/domain/code_quality/report.py", "kensai/ports/code_quality.py",
    "kensai/adapters/code_quality/__init__.py", "kensai/adapters/code_quality/process.py",
    "kensai/adapters/code_quality/filesystem.py", "kensai/adapters/code_quality/scc.py",
    "kensai/adapters/code_quality/jscpd.py", "kensai/adapters/code_quality/rust_code_analysis.py",
    "kensai/adapters/code_quality/lizard.py", "kensai/adapters/code_quality/shellmetrics.py",
    "kensai/adapters/code_quality/shellmetrics_declarations.py",
    "kensai/adapters/code_quality/shellcheck.py", "kensai/entrypoints/code_quality.py",
    "kensai/adapters/code_quality/vendor/shellmetrics",
)
