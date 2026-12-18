"""Read a file's counted lines at a change's base revision through git.

The content is read as bytes, so a file counts as the size budget counts it whatever its encoding
or line endings are.
"""
from __future__ import annotations

from collections.abc import Mapping
from pathlib import Path

from kensai.domain.code_quality.effects import BaseReader
from kensai.domain.code_quality.model import BaseSide, SourceFile
from kensai.domain.run_sizes.sizing import counted_lines
from kensai.ports.code_quality import AnalysisError
from kensai.ports.process_runner import ProcessRunner

__version__ = "1.0.0"


class GitBaseSizes(BaseReader):
    """Each file as `revision` holds it; `root` is the folder the measured paths start at."""

    def __init__(self, *, runner: ProcessRunner, git: str, root: Path,
                 environment: Mapping[str, str], revision: str) -> None:
        self._runner = runner
        self._git = git
        self._root = root
        self._environment = dict(environment)
        self._revision = revision

    def revision(self) -> str:
        return self._revision

    def side(self, source: SourceFile) -> BaseSide:
        listed = self._read("ls-tree", "-z", self._revision, "--", source.path)
        if not listed:
            return BaseSide(touched=True, lines=0, held=False)
        object_id = listed.split(b"\t", 1)[0].split()[2].decode()
        content = self._read("cat-file", "blob", object_id)
        return BaseSide(touched=content != source.content, lines=counted_lines(content))

    def _read(self, *arguments: str) -> bytes:
        refusal = f"git could not read the change's base {self._revision}"
        try:
            completed = self._runner.run_bytes([self._git, "--literal-pathspecs", *arguments],
                                               cwd=self._root, env=self._environment, input="")
        except OSError as error:
            raise AnalysisError(f"{refusal}: {error}") from error
        if completed.exit_code != 0:
            raise AnalysisError(f"{refusal}: {completed.stderr.strip()}")
        return completed.stdout
