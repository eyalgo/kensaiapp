"""Collaborators the code-quality collection is handed, whose signatures carry its own values."""
from __future__ import annotations

from kensai.domain.code_quality.model import (
    BaseSide, QualityReport, SourceFile, SourceSnapshot,
)
from kensai.ports.code_quality import Stage


class Files:
    def stage(self, sources: tuple[SourceFile, ...]) -> Stage:
        raise NotImplementedError

    def write(self, stage: str, name: str, content: bytes) -> None:
        raise NotImplementedError

    def read(self, stage: str, name: str) -> bytes:
        raise NotImplementedError

    def read_tool(self, path: str) -> bytes:
        raise NotImplementedError

    def release(self, stage: Stage) -> None:
        raise NotImplementedError


class Analyzer:
    """Return complete native rows or raise a typed analysis/installation error."""

    def analyze(self, sources: tuple[SourceFile, ...]) -> tuple:
        raise NotImplementedError


class SnapshotReader:
    """Select source and identify all measured inputs anew on every call."""

    def take(self) -> SourceSnapshot:
        raise NotImplementedError


class BaseReader:
    """A change's base: the revision it is, and each file as that revision holds it."""

    def revision(self) -> str:
        raise NotImplementedError

    def side(self, source: SourceFile) -> BaseSide:
        """Compare one measured file with the base, or raise a typed analysis error."""
        raise NotImplementedError


class ReportStore:
    """Invalidate old completion before collection; publish reports before completion."""

    def invalidate(self) -> None:
        raise NotImplementedError

    def publish(self, report: QualityReport) -> None:
        raise NotImplementedError
