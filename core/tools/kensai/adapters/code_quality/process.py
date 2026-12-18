"""Every analyzer runs without a shell or inherited user/startup configuration."""
from __future__ import annotations

import re
import subprocess
import shutil

from kensai.ports.code_quality import AnalysisError, Processes, ProcessResult, ToolNotInstalled


class LocalProcesses(Processes):
    def __init__(self, *, environment: dict[str, str], timeout: float) -> None:
        self._path = environment.get("PATH", "")
        self._timeout = timeout

    def run(self, command: tuple[str, ...], cwd: str) -> ProcessResult:
        environment = {"PATH": self._path, "HOME": cwd, "LANG": "C", "LC_ALL": "C"}
        if shutil.which(command[0], path=self._path) is None:
            return ProcessResult(None, "", f"{command[0]} is not installed", True)
        try:
            result = subprocess.run(command, cwd=cwd, env=environment, capture_output=True,
                                    text=True, timeout=self._timeout, check=False)
        except (OSError, UnicodeError, subprocess.TimeoutExpired) as exc:
            return ProcessResult(None, "", str(exc))
        return ProcessResult(result.returncode, result.stdout, result.stderr)


def checked_run(process: Processes, command: tuple[str, ...], cwd: str) -> str:
    result = process.run(command, cwd)
    if result.not_installed:
        raise ToolNotInstalled(f"{command[0]} is not installed")
    if result.returncode != 0 or result.stderr.strip():
        raise AnalysisError(f"{command[0]} failed: {result.returncode}: {result.stderr}")
    return result.stdout


def require_version(process: Processes, command: tuple[str, ...], version: str, cwd: str) -> None:
    output = checked_run(process, (*command, "--version"), cwd)
    versions = re.findall(r"(?<!\w)\d+\.\d+\.\d+(?:[-+][\w.-]+)?", output)
    if versions != [version]:
        raise AnalysisError(
            f"{command[0]} version mismatch: expected {version}; received {output!r}")


def declared_timeout(manifest: dict) -> float:
    """The per-process time bound is a declared manifest value, never a literal in the runner."""
    value = manifest.get("process_timeout_seconds")
    if isinstance(value, bool) or not isinstance(value, (int, float)) or value <= 0:
        raise AnalysisError("the tools manifest must declare process_timeout_seconds as a "
                            "positive number of seconds")
    return value
