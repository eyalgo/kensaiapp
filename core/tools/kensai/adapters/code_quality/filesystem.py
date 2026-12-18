"""Temporary neutral filenames isolate source names and repository configuration from tools."""
from __future__ import annotations

from pathlib import Path, PurePosixPath
import shutil
import tempfile

from kensai.domain.code_quality.model import SourceFile
from kensai.domain.code_quality.effects import Files
from kensai.ports.code_quality import AnalysisError, Stage


_ALIASES = {".mjs": ".js", ".cjs": ".js", ".mts": ".ts", ".cts": ".ts"}


class LocalFiles(Files):
    def __init__(self, *, base: Path) -> None:
        self._base = base
        self._stages: set[str] = set()

    def stage(self, sources: tuple[SourceFile, ...]) -> Stage:
        path = tempfile.mkdtemp(prefix="code-quality-", dir=self._base)
        self._stages.add(path)
        names = []
        try:
            for index, source in enumerate(sources):
                suffix = PurePosixPath(source.path).suffix
                suffix = _ALIASES.get(suffix, suffix)
                name = f"source{index:06d}{suffix}"
                self.write(path, name, source.content)
                names.append((name, source.path))
        except OSError:
            self.release(Stage(path, ()))
            raise
        return Stage(path, tuple(names))

    def _path(self, stage: str, name: str) -> Path:
        if stage not in self._stages or not name or Path(name).name != name:
            raise AnalysisError(f"invalid analyzer staging path: {stage}/{name}")
        return Path(stage) / name

    def write(self, stage: str, name: str, content: bytes) -> None:
        self._path(stage, name).write_bytes(content)

    def read(self, stage: str, name: str) -> bytes:
        return self._path(stage, name).read_bytes()

    def read_tool(self, path: str) -> bytes:
        return Path(path).read_bytes()

    def release(self, stage: Stage) -> None:
        if stage.path not in self._stages:
            raise AnalysisError("attempt to release an unknown analyzer stage")
        shutil.rmtree(stage.path)
        self._stages.remove(stage.path)


class GitInventory:
    def __init__(self, *, root: Path, process, git: str) -> None:
        self._root = root.resolve()
        self._process = process
        self._git = git

    def tracked_files(self) -> tuple[str, ...]:
        result = self._process.run((self._git, "ls-files", "-z"), str(self._root))
        if result.returncode != 0:
            raise AnalysisError(f"cannot list tracked source: {result.stderr}")
        return tuple(path for path in result.stdout.split("\0") if path)

    def canonical_path(self, path: str) -> str:
        return (self._root / path).resolve().relative_to(self._root).as_posix()

    def read_source(self, path: str) -> bytes:
        return (self._root / path).read_bytes()


class LocalSnapshotReader:
    def __init__(self, *, config, inventory, process, root: Path, git: str,
                 config_path: Path, manifest_path: Path, identities) -> None:
        self._config = config
        self._inventory = inventory
        self._process = process
        self._root = root
        self._git = git
        self._config_path = config_path
        self._manifest_path = manifest_path
        self._identities = identities

    def take(self):
        from hashlib import sha256
        from kensai.domain.code_quality.scope import select_sources
        from kensai.domain.code_quality.model import SourceSnapshot, snapshot_identity
        selection = select_sources(self._config, self._inventory)
        identities = (*self._identities(),
            ("configuration bytes", sha256(self._config_path.read_bytes()).hexdigest()),
            ("manifest bytes", sha256(self._manifest_path.read_bytes()).hexdigest()))
        result = self._process.run((self._git, "rev-parse", "--verify", "HEAD"), str(self._root))
        revision = result.stdout.strip() if result.returncode == 0 else "unborn"
        return SourceSnapshot(revision, selection.files, selection.excluded,
                              snapshot_identity(selection.files, self._config, identities))


class LocalReportStore:
    def __init__(self, *, output: Path) -> None:
        self._output = output

    def invalidate(self) -> None:
        self._output.mkdir(parents=True, exist_ok=True)
        for name in ("completion.json", "report.json", "summary.md"):
            (self._output / name).unlink(missing_ok=True)

    def _replace(self, name: str, content: str) -> None:
        import os
        descriptor, temporary = tempfile.mkstemp(prefix=".quality-", dir=self._output)
        try:
            with os.fdopen(descriptor, "w", encoding="utf-8") as stream:
                stream.write(content)
                stream.flush()
                os.fsync(stream.fileno())
            Path(temporary).replace(self._output / name)
        finally:
            Path(temporary).unlink(missing_ok=True)

    def publish(self, report) -> None:
        import json
        from kensai.domain.code_quality.report import render_json, render_summary
        from kensai.domain.code_quality.model import RunOutcome
        self._replace("report.json", render_json(report))
        self._replace("summary.md", render_summary(report))
        if report.outcome is not RunOutcome.FAILED:
            from hashlib import sha256
            artifacts = {name: sha256((self._output / name).read_bytes()).hexdigest()
                         for name in ("report.json", "summary.md")}
            self._replace("completion.json", json.dumps({"identity": report.identity,
                "outcome": report.outcome.value, "artifacts": artifacts}) + "\n")
