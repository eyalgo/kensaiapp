"""Keep content-addressed, verified reports outside disposable code worktrees."""
from __future__ import annotations

from collections.abc import Callable
from hashlib import sha256
import json
from pathlib import Path
import tempfile

from development_path import ToolError
from kensai.domain.code_quality.collect import Collector
from kensai.domain.code_quality.model import RunOutcome
from kensai.domain.code_quality.report import MEASUREMENT_FAILS, failing_sentences
from kensai.ports.code_quality import AnalysisError
from kensai.ports.git import Git, GitError
from kensai.ports.quality_step import QualityStep, QualityStepResult

_UNUSABLE = (OSError, ValueError, KeyError, TypeError, ToolError, GitError)


def _gate_refuses_reuse(report: dict) -> bool:
    """A report is reusable only if it carries a passing verdict and, where the setting is
    `fail`, lists no unmeasured file: the owner's Mac ask clears reasons, never the file."""
    gate = report.get("gate")
    if not isinstance(gate, dict) or gate["fails"]:
        return True
    return gate["setting"] == "fail" and bool(gate["unmeasured"])


class LocalQualityStep(QualityStep):
    """`default_config` is the configuration that ships with core: the step measures a product
    by it when the product holds no `code-quality.json`. The instance root's configuration is the
    instance's measure of its own machinery, so it stands in only for a product inside the
    instance that is not under `products/`; a product under `products/` with none of its own is
    measured by the default (the owner, 2026-12-18)."""

    def __init__(self, *, resolve: Callable, runtime: Callable[..., Collector],
                 environment: dict[str, str], git: Git, default_config: Path) -> None:
        self._default_config = default_config
        self._git = git
        self._resolve = resolve
        self._runtime = runtime
        self._environment = dict(environment)

    def _change_base(self, repository: Path, branch: str) -> str:
        """The merge base of `main` and the change branch in the product's repository."""
        base = self._git.merge_base(repository, "main", f"refs/heads/{branch}")
        if base is None:
            raise AnalysisError(f"main and the branch {branch} share no commit, so the change "
                                "has no base to measure against.")
        return base

    def _prepare(self, change, owners_mac: bool = False):
        paths = self._resolve(change)
        product = Path(paths["product_path"])
        relative = (
            product if not product.is_absolute() else product.relative_to(paths["product_repo"])
        )
        root = Path(paths["product_worktree"]) / relative
        config = root / "code-quality.json"
        machinery = paths["kind"] == "relative" and relative.parts[:1] != ("products",)
        if not config.is_file() and machinery:
            config = Path(paths["product_worktree"]) / "code-quality.json"
        measured = config.parent
        if not config.is_file():
            config, measured = self._default_config, root
        logs = (
            Path(paths["instance_repo"]) / "system/logs/code-quality" / change.project / change.key
        )
        base = self._change_base(Path(paths["product_repo"]), change.key)
        collector = self._runtime(config_path=config, output=logs / "pending",
            environment=self._environment, temporary=Path(tempfile.gettempdir()),
            owners_mac=owners_mac, base=base, root=measured)
        identity = collector.snapshot().identity
        return (config, measured), logs / identity, identity, base

    @staticmethod
    def _matching(folder: Path, identity: str, base: str | None = None) -> bool:
        """Whether `folder` holds a complete, passing report of this source and this base."""
        try:
            completion = json.loads((folder / "completion.json").read_text())
            report = json.loads((folder / "report.json").read_text())
            if (completion["identity"] != identity or report["identity"] != identity
                    or report["outcome"] != "complete"):
                return False
            if not isinstance(completion["artifacts"], dict) or _gate_refuses_reuse(report):
                return False
            if report["gate"].get("base") != base:
                return False
            return all(sha256((folder / name).read_bytes()).hexdigest() == digest
                       for name, digest in completion["artifacts"].items()) and set(
                           completion["artifacts"]) == {"report.json", "summary.md"}
        except _UNUSABLE:
            return False

    def valid(self, change) -> bool:
        try:
            _, folder, identity, base = self._prepare(change)
            return self._matching(folder, identity, base)
        except _UNUSABLE:
            return False

    def run(self, change, *, owners_mac: bool = False) -> QualityStepResult:
        try:
            (config, measured), folder, identity, base = self._prepare(change, owners_mac)
            if self._matching(folder, identity, base):
                return QualityStepResult(True, identity, str(folder / "report.json"),
                    str(folder / "summary.md"), "complete", reused=True)
            with tempfile.TemporaryDirectory(prefix="code-quality-step-") as temporary:
                report = self._runtime(config_path=config, output=folder,
                    environment=self._environment, temporary=Path(temporary),
                    owners_mac=owners_mac, base=base, root=measured).run()
            summary = str(folder / "summary.md")
            gate_fails = report.gate is not None and report.gate.fails
            return QualityStepResult(
                report.outcome is not RunOutcome.FAILED and not gate_fails,
                report.identity,
                str(folder / "report.json"),
                summary,
                report.outcome.value,
                report.error
                or (
                    "Measurement incomplete. Do not use this run as a complete "
                    "code-quality report."
                    if report.outcome is RunOutcome.FAILED
                    else " ".join((MEASUREMENT_FAILS, *failing_sentences(report.gate),
                        f"The summary at {summary} lists each reason under Size budget."))
                    if gate_fails
                    else ""
                ),
            )
        except _UNUSABLE as exc:
            return QualityStepResult(False, diagnostic=str(exc))
