#!/usr/bin/env python3
"""Compose the same standard-library runtime for host and independent zipapp use."""
from __future__ import annotations

import argparse
from dataclasses import asdict
from hashlib import sha256
from importlib import resources
import json
import os
from pathlib import Path
import platform
import shutil
import sys
import tempfile
import zipfile

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from kensai.adapters.code_quality.filesystem import (
    GitInventory, LocalFiles, LocalReportStore, LocalSnapshotReader,
)
from kensai.adapters.code_quality.process import LocalProcesses, declared_timeout
from kensai.adapters.code_quality.scc import Scc
from kensai.adapters.code_quality.jscpd import Jscpd
from kensai.adapters.code_quality.rust_code_analysis import RustCodeAnalysis
from kensai.adapters.code_quality.lizard import Lizard
from kensai.adapters.code_quality.shellmetrics import ShellMetrics
from kensai.adapters.code_quality.shellcheck import ShellCheck
from kensai.domain.code_quality.collect import AnalyzerJob, Collector
from kensai.domain.code_quality.effects import BaseReader
from kensai.domain.code_quality.model import RunOutcome, ScopeError
from kensai.domain.code_quality.report import (
    MEASUREMENT_FAILS, failing_sentences, has_invalid_output, size_budget_line,
)
from kensai.domain.code_quality.scope import EXTENSIONS, config_from_json
from kensai.ports.code_quality import AnalysisError, Processes


from kensai.ports.code_quality import PORTABLE_MODULES



def runner_identity() -> str:
    archive = Path(sys.argv[0])
    if archive.is_file() and zipfile.is_zipfile(archive):
        with zipfile.ZipFile(archive) as source:
            payload = b"".join(source.read(name) for name in PORTABLE_MODULES)
    else:
        root = Path(__file__).resolve().parents[2]
        payload = b"".join((root / name).read_bytes() for name in PORTABLE_MODULES)
    return sha256(payload).hexdigest()


def _materialize_shellmetrics(temporary: Path) -> Path:
    """Write the analyzer this runtime carries under `temporary`, for a shell to read."""
    # A package resource, because a member of the portable archive has no file path.
    packaged = resources.files("kensai.adapters.code_quality") / "vendor" / "shellmetrics"
    program = temporary / "shellmetrics"
    program.write_bytes(packaged.read_bytes())
    return program


def _version_probe(name: str, manifest: dict, environment: dict[str, str],
                   temporary: Path) -> tuple[tuple[str, ...], str]:
    """The command that asks `name` for its version, and the hash of the program it runs."""
    if name == "shellmetrics":
        program = _materialize_shellmetrics(temporary)
        parser = manifest["parser_profiles"][manifest["parser_profile"]]["command"]
        return ((*parser, "--noprofile", "--norc", str(program)),
                sha256(program.read_bytes()).hexdigest())
    command = tuple({**manifest["tools"], **manifest["runtimes"]}[name].get("command", [name]))
    resolved = shutil.which(command[0], path=environment.get("PATH", ""))
    return command, (sha256(Path(resolved).read_bytes()).hexdigest() if resolved
                     else "not-installed")


def tool_identities(manifest: dict, environment: dict[str, str], *,
                    process: Processes, temporary: Path) -> tuple[tuple[str, str], ...]:
    identities = [("runner", runner_identity()), ("Python", sys.version)]
    for name, tool in sorted({**manifest["tools"], **manifest["runtimes"]}.items()):
        command, identity = _version_probe(name, manifest, environment, temporary)
        arguments = tuple(tool.get("version_arguments", [] if "--version" in command
                                   else ["--version"]))
        observed = process.run((*command, *arguments), str(temporary))
        identities.append((name, f"{tool['version']}:{identity}:"
                           + json.dumps(asdict(observed), sort_keys=True)))
    profile = manifest["parser_profiles"][manifest["parser_profile"]]
    command = profile["command"][0]
    resolved = shutil.which(command, path=environment.get("PATH", ""))
    identities.append(("parser shell", profile["identity"] + ":" + (
        sha256(Path(resolved).read_bytes()).hexdigest() if resolved else "not-installed")))
    return tuple(identities)


def default_profile(defaults: dict[str, str], system: str, machine: str) -> str:
    """The parser profile a manifest names for this system and processor: the entry keyed
    `<system>-<machine>` where the manifest has one, else the entry keyed by the system alone."""
    return defaults.get(f"{system}-{machine}") or defaults[system]


def _base_reader(base: str, *, root: Path, git: str, environment: dict[str, str]) -> BaseReader:
    # Imported here: only the host's step measures a change, so the portable bundle, which
    # measures none, carries neither module.
    from kensai.adapters.code_quality.base_sizes import GitBaseSizes
    from kensai.adapters.process_runner import SubprocessRunner

    return GitBaseSizes(runner=SubprocessRunner(), git=git, root=root,
                        environment=environment, revision=base)


def _analyzer_jobs(manifest: dict, *, process: LocalProcesses, files: LocalFiles,
                   shellmetrics: Path) -> tuple[AnalyzerJob, ...]:
    """One job for each analyzer the manifest pins, each run through `process` and `files`."""
    tools = manifest["tools"]
    def parameters(name: str) -> dict:
        tool = tools[name]
        return {"process": process, "files": files, "command": tuple(tool["command"]),
                "version": tool["version"]}
    profile = manifest["parser_profiles"][manifest["parser_profile"]]
    shell_tool = tools["shellmetrics"]
    swift = manifest["runtimes"]["swift"]
    return (
        AnalyzerJob("scc", tools["scc"]["version"], tuple(EXTENSIONS), "file size",
                    Scc(**parameters("scc"))),
        AnalyzerJob("jscpd", tools["jscpd"]["version"], tuple(EXTENSIONS), "duplication",
                    Jscpd(**parameters("jscpd"))),
        AnalyzerJob("rust-code-analysis", tools["rust-code-analysis"]["version"],
                    ("Python", "JavaScript", "TypeScript", "Rust"), "functions",
                    RustCodeAnalysis(**parameters("rust-code-analysis"))),
        AnalyzerJob("Lizard", tools["lizard"]["version"], ("Swift",), "functions",
                    Lizard(**parameters("lizard"), parser=tuple(swift["command"]),
                           parser_version=swift["version"])),
        AnalyzerJob("ShellMetrics", shell_tool["version"], ("Shell",), "functions",
                    ShellMetrics(process=process, files=files, parser=tuple(profile["command"]),
                                 parser_identity=profile["identity"], tool=str(shellmetrics),
                                 tool_hash=shell_tool["sha256"])),
        AnalyzerJob("ShellCheck", tools["shellcheck"]["version"], ("Shell",), "lint",
                    ShellCheck(**parameters("shellcheck"))),
    )


def build_collector(*, config_path: Path, output: Path, environment: dict[str, str],
                    temporary: Path, owners_mac: bool = False,
                    base: str | None = None, root: Path | None = None) -> Collector:
    """`base` is the revision of the change's base; None measures no change. `root` is the
    checkout measured, the configuration's own folder when None; the tools manifest is always
    read beside the configuration."""
    config_path = config_path.resolve()
    root = config_path.parent if root is None else root.resolve()
    raw = json.loads(config_path.read_text())
    config = config_from_json(raw)
    if config.size_budget is None:
        raise ScopeError(
            f'{config_path.name} has no "size_budget" setting, so nothing was measured. Add '
            '"size_budget": "fail" to make a production file over its size budget fail the '
            'measurement, or "size_budget": "report" to list such files without failing.')
    manifest_path = config_path.parent / config.tools_manifest
    manifest = json.loads(manifest_path.read_text())
    if "parser_profile" not in manifest:
        manifest["parser_profile"] = default_profile(
            manifest["default_profiles"], sys.platform, platform.machine())
    process = LocalProcesses(environment=environment, timeout=declared_timeout(manifest))
    files = LocalFiles(base=temporary)
    jobs = _analyzer_jobs(manifest, process=process, files=files,
                          shellmetrics=_materialize_shellmetrics(temporary))
    git = shutil.which("git", path=environment.get("PATH", "")) or "git"
    identities = lambda: tool_identities(manifest, environment,
                                         process=process, temporary=temporary)
    reader = LocalSnapshotReader(config=config,
        inventory=GitInventory(root=root, process=process, git=git), process=process,
        root=root, git=git, config_path=config_path, manifest_path=manifest_path,
        identities=identities)
    base_reader = None if base is None else _base_reader(
        base, root=root, git=git, environment=environment)
    return Collector(reader=reader, store=LocalReportStore(output=output), jobs=jobs,
        config_identity=sha256(config_path.read_bytes()).hexdigest(), tools=identities(),
        roots=config.language_roots, setting=config.size_budget, base_reader=base_reader,
        owners_mac=owners_mac)


EPILOG = (
    'The configuration\'s "size_budget" setting decides whether a production file over its size '
    'budget fails the measurement. "fail" fails it, and "report" lists the file without '
    'failing. A configuration with no "size_budget" setting, or with any other value, is '
    'refused before anything is measured. An analyzer that is not installed fails the '
    'measurement, whatever the setting. Where the setting is "fail", a production file whose '
    'size was not measured fails it too. Other invalid per-file tool output is reported as '
    'information and does not fail the measurement. Function size, complexity, duplication and '
    'ShellCheck findings never change the exit status. Exit 0 means the measurement finished '
    'and nothing failed it. A nonzero exit means the measurement could not finish, the '
    'configuration was refused, or a reason listed under Size budget in the summary failed it.')


def _measurement_line(report, locations: str) -> str:
    invalid = has_invalid_output(report)
    if report.outcome is RunOutcome.INCOMPLETE and invalid:
        return ("Measurement incomplete because tools are not installed and some tool output "
                f"is invalid. {locations} Review each unmeasured result before relying on "
                "coverage.")
    if report.outcome is RunOutcome.INCOMPLETE:
        return (f"Measurement incomplete because tools are not installed. {locations} "
                "Review each unmeasured result before relying on coverage.")
    if invalid:
        return (f"Measurement incomplete because some tool output is invalid. {locations} "
                "Review each affected result before relying on coverage.")
    return f"Measurement complete. {locations}"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=("Measure source size, function complexity and "
        "duplication locally. Report ShellCheck findings for Shell source."), epilog=EPILOG)
    parser.add_argument(
        "--config",
        required=True,
        help="Read language roots, exclusions and production/test "
        "classification from this configuration.",
    )
    parser.add_argument(
        "--output",
        required=True,
        help="Write the machine-readable report and human summary to this " "output location.",
    )
    arguments = parser.parse_args(argv)
    output = Path(arguments.output).resolve()
    try:
        LocalReportStore(output=output).invalidate()
        with tempfile.TemporaryDirectory(prefix="code-quality-") as temporary:
            report = build_collector(config_path=Path(arguments.config), output=output,
                environment=dict(os.environ), temporary=Path(temporary)).run()
        if report.outcome is RunOutcome.FAILED:
            print("Measurement incomplete. Do not use this run as a complete code-quality report.",
                  file=sys.stderr)
            return 1
        locations = (f"Human summary: {output / 'summary.md'}. "
                     f"Machine-readable report: {output / 'report.json'}.")
        print(_measurement_line(report, locations))
        if report.gate is not None and report.gate.fails:
            print("\n".join((MEASUREMENT_FAILS, *failing_sentences(report.gate),
                f"The summary at {output / 'summary.md'} lists each reason under Size budget.")),
                file=sys.stderr)
            return 1
        print(size_budget_line(report))
        return 0
    except (OSError, ValueError, KeyError, TypeError, AnalysisError) as exc:
        print(f"Cannot use the scope configuration: {str(exc).rstrip('.')}. "
              "Correct the configuration and run the measurement again.", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
