"""Gate fixtures: test_gate_suite_matrices_support."""

from __future__ import annotations

import contextlib
import dataclasses
import itertools
import threading
from pathlib import Path
import gate_suite
import shlex
import errno

from testing.test_gate_suite_execution_support import (
    DASH,
    FakeProcesses,
    Harness,
    WORKTREE,
)

from testing.test_gate_suite_findings_support import (
    CI_FILE,
    CI_TEXT,
    CORE,
    PACKET_DIR,
    PACKET_TEXT,
    candidate,
    ci_readable,
    raw_input,
    source,
    standard_files,
)

from testing.test_gate_suite_resources_support import (
    CLOSING,
    GUEST_NAME,
)

from testing.test_gate_suite_scheduler_support import (
    MatrixScheduler,
)


MATRIX_CI_TEXT = (CI_TEXT + '      - python-version: "3.13"\n' + '      - python-version: "3.11"\n'
                  + "      - node-version: 18\n" + "      - python-pin: 3.12\n")

def python_version(version: str, anchor: str | None = None) -> dict:
    return candidate("python", tag=version, tag_source=source(
        CI_FILE, anchor or f'python-version: "{version}"'))

def node_version(language: str, version: str) -> dict:
    return candidate(language, tag=version,
                     tag_source=source(CI_FILE, f"node-version: {version}"))

def matrix_files() -> FakeFiles:
    return standard_files(**{CI_FILE: MATRIX_CI_TEXT})

def mixed_raw(*platforms: str, versions=("3.11", "3.12"), **kwargs) -> dict:
    platforms = platforms or ("linux", "macos")
    kwargs.setdefault("candidates", [python_version(version) for version in versions])
    return raw_input(ci=ci_readable(*platforms), **kwargs)

CELL_TAGS = ("3.11", "3.12", "3.13")

CELL_REFS = tuple(f"python:{tag}" for tag in CELL_TAGS)

def matrix_inputs() -> dict:
    return raw_input(candidates=[python_version(version) for version in CELL_TAGS])

def passed_line(text: str) -> str:
    return f"gate_suite: the run in {text} passed."

def failed_line(text: str, status: int) -> str:
    return f"gate_suite: the run in {text} failed with exit status {status}."

class FakeWorkspaces:
    """The cell-workspace collaborator: each checkout is a context that logs when it is made and
    when it is let go, in the same log as the streams and the processes."""

    def __init__(self, events: Events) -> None:
        self.events = events
        self.made: list[str] = []
        self.released: list[str] = []
        self.sources: list[str] = []
        self.fail_making_at: int | None = None
        self.fail_release_of: set[str] = set()

    @contextlib.contextmanager
    def checkout(self, source: str):
        if self.fail_making_at == len(self.made):
            raise OSError(errno.ENOSPC, "No space left on device")
        path = f"/scratch/cell-{len(self.made)}"
        self.made.append(path)
        self.sources.append(source)
        self.events.log.append(("workspace", "make", path))
        try:
            yield path
        finally:
            self.events.log.append(("workspace", "release", path))
            if path in self.fail_release_of:
                raise OSError(errno.EBUSY, "Device or resource busy")
            self.released.append(path)

class MatrixProcesses(FakeProcesses):
    """Suites that cannot finish until every suite has started, and that finish in the reverse of
    their cell order: a run that issues them one by one never gets past the first."""

    def __init__(self, events: Events, results: dict[str, gate_suite.Completed] | None = None,
                 *, scheduler: MatrixScheduler):
        super().__init__(events)
        self.results = results or {}
        self.started = scheduler.gate(len(CELL_REFS))
        self.finished = {ref: scheduler.signal() for ref in CELL_REFS}

    def issue(self, argv: list[str], *, cwd: str):
        reference = argv[argv.index("sh") - 1]
        self.events.log.append(("process", "issue", list(argv)))
        self.issued.append((list(argv), cwd))
        self.started.wait()
        later = CELL_REFS.index(reference) + 1
        if later < len(CELL_REFS):
            self.finished[CELL_REFS[later]].wait()
        self.events.log.append(("process", "end", reference))
        self.finished[reference].set()
        return self.results.get(reference, gate_suite.Completed(0, f"{reference} ok\n", ""))

def matrix_harness(results=None, *, one_at_a_time: bool = False) -> Harness:
    harness = Harness()
    harness.files.files[Path(WORKTREE) / CI_FILE] = MATRIX_CI_TEXT
    harness.workspaces = FakeWorkspaces(harness.events)
    harness.pools = MatrixScheduler(one_at_a_time=one_at_a_time)
    harness.processes = MatrixProcesses(harness.events, results, scheduler=harness.pools)
    harness.host = dataclasses.replace(harness.host, processes=harness.processes,
                                       workspaces=harness.workspaces, pools=harness.pools)
    return harness

MIXED_CI_TEXT = MATRIX_CI_TEXT + '      - python-version: "3"\n'

MIXED_VERSIONS = ("3", "3.11")

GUEST_VERSION = "3.11"

LINUX_REFS = tuple(f"python:{version}" for version in MIXED_VERSIONS)

LINUX_LINES = [f"Environment: container {DASH} {ref}, arm64" for ref in LINUX_REFS]

GUEST_LINES = [f"Environment: macos-guest {DASH} {GUEST_NAME}, toolchain {GUEST_VERSION}"]

PYTHON_3_11 = gate_suite.Completed(0, "Python 3.11.9\n", "")

MISSING_PYTHON = gate_suite.Completed(1, "", "sh: python3: not found\n")

def guest_passed(version: str, name: str = GUEST_NAME) -> str:
    return f"gate_suite: the run in the macOS guest {name}, toolchain {version} passed."

def version_refusal(tool: str, version: str, language: str, where: str = "on the guest's PATH"):
    return (f"gate_suite: the macOS guest {GUEST_NAME} has no {tool} at version {version}, the "
            f"version the product's CI states for {language}, {where}.\n{CLOSING}\n")

class MixedProcesses(FakeProcesses):
    """A host whose Linux suites cannot finish until every Linux suite has started, and which
    finish in the reverse of their cell order; whose guest answers `--version` from `reports`; and
    which records where each suite ran, so what one cell writes can be traced to its folder."""

    def __init__(self, events: Events, *, scheduler: MatrixScheduler, reports=None, results=None,
                 linux_cells: int = 2):
        super().__init__(events)
        self.reports = {"python3": PYTHON_3_11, **(reports or {})}
        self.results = results or {}
        self.started = scheduler.gate(linux_cells)
        self.finished = {ref: scheduler.signal() for ref in LINUX_REFS}
        self.guest_suites = 0
        self.locations: list[str] = []
        self.suite_pythons: list[str] = []
        self.refusals: list[tuple] = []
        self.raise_in_guest_suite: Exception | None = None
        self._guard = threading.Lock()

    def fail_when(self, matches, result) -> None:
        self.refusals.append((matches, result))

    def probe(self, argv: list[str]):
        for matches, result in self.refusals:
            if matches(argv):
                self.events.log.append(("process", "probe", list(argv)))
                self.probes.append(list(argv))
                return result
        if argv[:2] == ["tart", "exec"] and argv[-1].endswith(" --version"):
            self.events.log.append(("process", "probe", list(argv)))
            self.probes.append(list(argv))
            location = shlex.split(argv[-1])[-2]
            # A tool addressed by an absolute location is run there or not at all.
            absent = gate_suite.Completed(1, "", "") if location.startswith("/") else (
                gate_suite.Completed(0, "", ""))
            return self.reports.get(location, absent)
        return super().probe(argv)

    def effective_python(self, tokens: list[str]) -> str:
        """The `python3` a guest suite reaches: the first folder of its PATH prefix that holds
        one, else the guest's own."""
        folders = []
        if tokens[:1] == ["export"] and tokens[1].startswith("PATH="):
            folders = tokens[1][len("PATH="):].split(":")[:-1]
        for folder in folders:
            held = self.reports.get(f"{folder}/python3", gate_suite.Completed(1, "", ""))
            if held.status == 0:
                return f"{folder}/python3"
        return "python3"

    def issue(self, argv: list[str], *, cwd: str):
        with self._guard:
            self.events.log.append(("process", "issue", list(argv)))
            self.issued.append((list(argv), cwd))
        if argv[0] == "podman":
            reference = argv[argv.index("sh") - 1]
            with self._guard:
                self.locations.append(argv[4].split(":")[0])
            self.started.wait()
            later = LINUX_REFS.index(reference) + 1 if reference in LINUX_REFS else len(LINUX_REFS)
            if later < len(LINUX_REFS):
                self.finished[LINUX_REFS[later]].wait()
            self.events.log.append(("process", "end", reference))
            if reference in self.finished:
                self.finished[reference].set()
            return self.results.get(reference, gate_suite.Completed(0, f"{reference} ok\n", ""))
        tokens = shlex.split(argv[-1])
        with self._guard:
            self.locations.append(tokens[tokens.index("cd") + 1])
            number = self.guest_suites
            self.guest_suites += 1
        if self.raise_in_guest_suite is not None:
            raise self.raise_in_guest_suite
        location = self.effective_python(tokens)
        with self._guard:
            self.suite_pythons.append(location)
        self.events.log.append(("process", "end", f"guest-{number}"))
        if tokens[tokens.index("cd") + 2:] == ["&&", "python3", "--version"]:
            report = self.reports[location]
            return self.results.get(f"guest-{number}",
                                    gate_suite.Completed(0, report.stdout, report.stderr))
        return self.results.get(f"guest-{number}",
                                gate_suite.Completed(0, f"guest-{number} ok\n", ""))

def mixed_harness(*, results=None, reports=None, lock=None, linux_cells: int = 2,
                  ci_text: str = MIXED_CI_TEXT, card: str | None = None,
                  one_at_a_time: bool = False) -> Harness:
    harness = Harness(guest_lock=lock, card=card)
    harness.files.files[Path(WORKTREE) / CI_FILE] = ci_text
    harness.workspaces = FakeWorkspaces(harness.events)
    harness.pools = MatrixScheduler(one_at_a_time=one_at_a_time)
    harness.processes = MixedProcesses(harness.events, scheduler=harness.pools, reports=reports,
                                       results=results, linux_cells=linux_cells)
    tokens = (f"tok{number}" for number in itertools.count(1))
    harness.host = dataclasses.replace(
        harness.host, processes=harness.processes, workspaces=harness.workspaces,
        new_token=lambda: next(tokens), pools=harness.pools)
    return harness

def mixed_run(harness: Harness, *platforms: str, versions=MIXED_VERSIONS, **kwargs):
    return harness.run(raw=mixed_raw(*platforms, versions=versions, **kwargs))

def event_indexes(harness: Harness, *prefix) -> list[int]:
    return [index for index, event in enumerate(harness.events.log)
            if event[:len(prefix)] == prefix]

VERSION_REPORTS = [
    ("python", "3.12", "Python 3.12.4\n", "", 0, True),
    ("python", "3.12", "Python 3.1.2\n", "", 0, False),
    ("python", "3.12", "Python 3.9.6\n", "", 0, False),
    ("python", "3.12", "Python 3.13.0\n", "", 0, False),
    ("python", "3.12", "Python 3.012.1\n", "", 0, False),
    ("python", "3.12", "Python 3.12.04\n", "", 0, True),
    ("python", "3.12", "Python 3.12.4+\n", "", 0, True),
    ("python", "3.12", "", "Python 3.12.4\n", 0, True),
    ("python", "3.12", "", "", 0, False),
    ("python", "3.12", "Python\n", "", 0, False),
    ("python", "3.12", "Python 3.12.4\n", "", 1, False),
    ("python", "3.12", "Python 3.9.6 (headers for 3.12.4)\n", "", 0, False),
    ("python", "3.12", "python3 3.9.6\n", "", 0, False),
    ("javascript", "22", "v22.3.0\n", "", 0, True),
    ("javascript", "22", "v2.2\n", "", 0, False),
    ("javascript", "22", "v20.1.0\n", "", 0, False),
    ("javascript", "22", "22.3.0\n", "", 0, True),
]

PY_VERSIONS = ("3.11", "3.12", "3.13", "3.14")

PY_FOLDERS = tuple(f"/opt/pythons/{version}/bin" for version in PY_VERSIONS)

PYTHON_3_9 = gate_suite.Completed(0, "Python 3.9.6\n", "")

def py_report(version: str) -> gate_suite.Completed:
    return gate_suite.Completed(0, f"Python {version}.2\n", "")

def python_packet(folders=PY_FOLDERS, *, row_folder: str = "—", line_before_table: bool = False,
                  line_after_section: bool = False) -> str:
    """The Python packet as the gate reads it, its guest section carrying the versioned-folder
    line the packet protocol adds beside the table."""
    line = ("**Versioned Python folders:** " + ", ".join(f"`{folder}`" for folder in folders)
            + "\n\n")
    table = "| Tool | Folder |\n|---|---|\n" + (
        f"| `python3` | {row_folder if row_folder == '—' else f'`{row_folder}`'} |\n\n")
    head = PACKET_TEXT["python"].split("\n## In the macOS guest")[0]
    body = (line + table) if line_before_table else (table + line)
    if line_after_section:
        return (f"{head}\n## In the macOS guest\n\n{table}**Guest install:** none\n\n"
                f"## Next\n\n{line}")
    return f"{head}\n## In the macOS guest\n\n{body}**Guest install:** none\n\n## Next\n"

def versioned_harness(*, installed=None, ordinary=PYTHON_3_9, folders=PY_FOLDERS,
                      linux_cells: int = 1, card: str | None = None,
                      row_folder: str = "—") -> Harness:
    """A mixed-gate harness whose guest holds the Pythons in `installed` (folder -> report), every
    other candidate folder being absent, and whose own `python3` reports `ordinary`."""
    reports = {f"{folder}/python3": report for folder, report in (installed or {}).items()}
    if ordinary is not None:
        reports["python3"] = ordinary
    stated = "".join(f'      - python-version: "{version}"\n'
                     for version in (*PY_VERSIONS, "3.10", "3.8"))
    harness = mixed_harness(reports=reports, linux_cells=linux_cells, card=card,
                            ci_text=MIXED_CI_TEXT + stated)
    if ordinary is None:
        harness.processes.reports.pop("python3")
        # No python3 on the guest's own PATH: neither its lookup nor its report answers.
        harness.processes.fail_when(
            lambda argv: argv[:2] == ["tart", "exec"] and not argv[-1].startswith("test -x ")
            and (argv[-1].endswith("python3 --version") or "command -v python3" in argv[-1]),
            MISSING_PYTHON)
    harness.files.files[CORE / PACKET_DIR / "python" / "environment.md"] = python_packet(
        folders, row_folder=row_folder)
    return harness

def installed_all() -> dict:
    return {folder: py_report(version) for folder, version in zip(PY_FOLDERS, PY_VERSIONS)}

def run_python_cells(harness: Harness, versions, *platforms: str):
    platforms = platforms or ("linux", "macos")
    return harness.run(raw=mixed_raw(*platforms, languages=("python",), versions=versions))

CELL_CONTAINERS = tuple(f"python:{tag}, arm64" for tag in CELL_TAGS)

CELL_DECLARATIONS = [f"Environment: container {DASH} {text}" for text in CELL_CONTAINERS]
