"""Preflight the whole product-level support set before any owned file is written."""
from __future__ import annotations

from dataclasses import dataclass
from kensai.ports.quality_support import QualitySource, QualityTarget, SupportCollision


@dataclass(frozen=True)
class SupportPlan:
    files: tuple[tuple[str, bytes], ...]


class QualitySupport:
    def __init__(self, *, source: QualitySource, target: QualityTarget) -> None:
        self._source = source
        self._target = target

    def plan(self, roots: tuple[tuple[str, tuple[str, ...]], ...]) -> SupportPlan:
        canonical = tuple(
            sorted((language, tuple(sorted(set(paths)))) for language, paths in roots)
        )
        files = self._source.render(canonical)
        existing = {path: self._target.read(path) for path, _ in files}
        present = [path for path, content in existing.items() if content is not None]
        if present and len(present) != len(files):
            missing = ", ".join(path for path, content in existing.items() if content is None)
            raise SupportCollision("Cannot install code-quality support: an incomplete support "
                f"set is already present. Missing parts: {missing}. Resolve the incomplete set "
                "before generating support again.")
        conflicts = [path for path, content in files if existing[path] not in (None, content)]
        if conflicts:
            raise SupportCollision("Cannot install code-quality support: existing product-owned "
                f"content conflicts at {', '.join(conflicts)}. Resolve the conflicts before "
                "generating support again.")
        return SupportPlan(() if present else files)

    def apply(self, plan: SupportPlan) -> None:
        for path, content in plan.files:
            self._target.write(path, content)
