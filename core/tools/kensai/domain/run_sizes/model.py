"""A run's record: the files it touched with their sizes, beside its cost, and their JSON form.

A figure that could not be had is `None` with its reason, never `0`.
"""
from __future__ import annotations

from dataclasses import dataclass
from enum import Enum
import json

from kensai.domain.code_quality.budget import FILE_BUDGET
from kensai.domain.code_quality.model import Population

CAP_TOKENS = 250_000
BUDGET_LINES = FILE_BUDGET["Python"]
SCHEMA = 1


class Access(str, Enum):
    READ = "read"
    CHANGED = "changed"


class NotSized(str, Enum):
    OUTSIDE = "outside the run's repositories"
    NOT_IN_REVISION = "not in the revision"
    NO_REVISION = "revision not found"
    NO_CONFIG = "no code-quality configuration"


class CostGap(str, Enum):
    NO_RUN_LOG = "run log not found"
    NO_PACKAGE = "telemetry package not installed"
    NO_USAGE = "no usage in the run log"


@dataclass(frozen=True)
class FileSize:
    path: str
    access: Access
    language: str | None
    population: Population | None
    lines: int | None
    not_sized: NotSized | None

    def __post_init__(self) -> None:
        if (self.lines is None) == (self.not_sized is None):
            raise ValueError("exactly one of lines and not_sized is set")


@dataclass(frozen=True)
class Cost:
    classes: tuple[tuple[str, str, int], ...]
    peak_context: int | None
    gap: CostGap | None = None

    def __post_init__(self) -> None:
        if self.gap is not None and (self.classes or self.peak_context is not None):
            raise ValueError("a cost with a gap carries no figure")

    @property
    def over_cap(self) -> bool | None:
        return None if self.peak_context is None else self.peak_context > CAP_TOKENS


@dataclass(frozen=True)
class RunRecord:
    run_id: str
    walk_id: str | None
    project: str | None
    key: str | None
    skill: str | None
    provider: str
    model: str | None
    began: str | None
    ended: str | None
    files: tuple[FileSize, ...]
    uncounted_read: int
    uncounted_changed: int
    cost: Cost


def _file_json(size: FileSize) -> dict:
    return {"path": size.path, "access": size.access.value, "language": size.language,
            "population": size.population.value if size.population else None,
            "lines": size.lines,
            "not_sized": size.not_sized.value if size.not_sized else None}


def to_json(record: RunRecord) -> str:
    cost = record.cost
    document = {
        "schema": SCHEMA, "run_id": record.run_id, "walk_id": record.walk_id,
        "project": record.project, "key": record.key, "skill": record.skill,
        "provider": record.provider, "model": record.model, "began": record.began,
        "ended": record.ended, "files": [_file_json(item) for item in record.files],
        "uncounted_read": record.uncounted_read, "uncounted_changed": record.uncounted_changed,
        "cost": {"classes": [list(item) for item in cost.classes],
                 "peak_context": cost.peak_context, "over_cap": cost.over_cap,
                 "gap": cost.gap.value if cost.gap else None},
    }
    return json.dumps(document, sort_keys=True, indent=2) + "\n"


def _file_from(data: dict) -> FileSize:
    return FileSize(
        data["path"], Access(data["access"]), data["language"],
        Population(data["population"]) if data["population"] else None, data["lines"],
        NotSized(data["not_sized"]) if data["not_sized"] else None)


def from_json(text: str) -> RunRecord:
    data = json.loads(text)
    cost = data["cost"]
    return RunRecord(
        data["run_id"], data["walk_id"], data["project"], data["key"], data["skill"],
        data["provider"], data["model"], data["began"], data["ended"],
        tuple(_file_from(item) for item in data["files"]), data["uncounted_read"],
        data["uncounted_changed"],
        Cost(tuple((model, name, tokens) for model, name, tokens in cost["classes"]),
             cost["peak_context"], CostGap(cost["gap"]) if cost["gap"] else None))
