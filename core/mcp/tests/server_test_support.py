"""What the journey server's test files share: the paths they derive, and the helpers and fixtures
more than one of them uses.

Every path a test needs is derived here, once: the package from `kensai_mcp.__file__`, the
instance root from this module's own place, and the start file, `START_FILE`, beside the package.
No test counts folders up from its own file, because that count changes with the layer folder the
file sits in. A helper only one test file uses stays in that file. This module holds no test.
"""

from __future__ import annotations

import ast
import io
import json
import os
import posixpath
import queue
import re
import shlex
import subprocess
import sys
import threading
from collections.abc import Callable
from contextlib import contextmanager, suppress
from dataclasses import dataclass
from enum import Enum
from pathlib import Path

import kensai_mcp
import pytest
import seat
from kensai_mcp.entrypoints.kensaiapp.server import build_server

__version__ = "1.1.0"

PACKAGE_ROOT = Path(kensai_mcp.__file__).resolve().parent
# The folder the start file and the `kensai_mcp` package sit in: `core/mcp/`.
MCP_DIR = PACKAGE_ROOT.parent
# What a launch runs.
START_FILE = MCP_DIR / "kensaiapp_server.py"
# Where the server's main module sits under a folder that holds a `core/`.
SERVER_PLACE = Path("core") / "mcp" / "kensai_mcp" / "entrypoints" / "kensaiapp" / "server.py"
# The server's entry package.
PACKAGE_DIR = PACKAGE_ROOT / "entrypoints" / "kensaiapp"
SERVER_FILE = PACKAGE_DIR / "server.py"
# The server's decisions, in the domain layer.
DOMAIN_DIR = PACKAGE_ROOT / "domain" / "journey"
REPO_ROOT = Path(__file__).resolve().parents[3]
# The folder `skill_path.py` and `seat.py` sit in.
TOOLS_DIR = REPO_ROOT / "core" / "tools"
# The server's source files, other than its tests and the `__init__.py` of `kensai_mcp` and of its
# four layer packages, keyed by the name each had when the server was one folder: its own modules
# by file name, and its ports and adapters as ports.py and adapters.py. The domain package's own
# `__init__.py` is keyed journey/__init__.py, so it does not take the place of the server
# package's.
SERVER_SOURCES = {
    **{
        (
            "journey/__init__.py"
            if folder == DOMAIN_DIR and path.name == "__init__.py"
            else path.name
        ): path
        for folder in (PACKAGE_DIR, DOMAIN_DIR)
        for path in sorted(folder.glob("*.py"))
    },
    "ports.py": PACKAGE_ROOT / "ports" / "journey.py",
    "adapters.py": PACKAGE_ROOT / "adapters" / "journey.py",
    START_FILE.name: START_FILE,
}


assert SERVER_SOURCES["__init__.py"] == PACKAGE_DIR / "__init__.py"


assert SERVER_SOURCES["journey/__init__.py"] == DOMAIN_DIR / "__init__.py"


READING_TOOLS = ("read_journey", "read_change_step", "read_walk_states")
# The owner's five launchers, as the server's own listing of them names them: written out here, so
# a test that uses them imports nothing the launchers' module adds.
OWNER_LAUNCHER_NAMES = ("walk", "change", "build-idea", "product-docs", "prd-and-finish-line")
LAUNCHER_TOOLS = (
    "start_walk",
    "start_change",
    "start_build_idea",
    "start_product_docs",
    "start_prd_and_finish_line",
    "stop_launcher",
    "preview_launcher",
)
PROJECT = "widgets"
TOOL = "read_change_step"
RESPONSE_TIMEOUT_SECONDS = 30
EXIT_TIMEOUT_SECONDS = 10
INITIALIZE = {
    "protocolVersion": "2025-11-25",
    "capabilities": {},
    "clientInfo": {"name": "test-client", "version": "0"},
}
TOOLS_LABEL = "The tools:"
ADD_LABEL = "Adding the server to a session:"
SKILLS_LABEL = "Seat-owned skills with no tool:"
LICENCES_LABEL = "Licences:"
LABELS = (TOOLS_LABEL, ADD_LABEL, SKILLS_LABEL, LICENCES_LABEL)
SHARED_OUTPUTS_ENTRY = "every move tool"
PLACEHOLDER = "<instance-root>"

_TOOL_NAME = re.compile(r"^    (every move tool|[a-z][a-z0-9_]*)$")
_TOOL_FIELD = re.compile(r"^        (inputs|outputs): (\S.*)$")
_CONTINUATION = re.compile(r"^            (\S.*)$")
_ADD_COMMAND = re.compile(r"^    (claude|codex) mcp add .*$")
_SKILL_ENTRY = re.compile(r"^    ([a-z][a-z0-9-]*): \S")

# The stand-in launcher. It records the call, then answers as control.json says: success, a
# refusal on standard error with status 1, or success with a child left behind that holds the
# stand-in's two streams open and waits for SIGUSR1.
_STAND_IN = """#!@PYTHON@
import json, os, signal, subprocess, sys

here = os.path.dirname(os.path.abspath(__file__))
with open(os.path.join(here, "record.jsonl"), "a", encoding="utf-8") as record:
    record.write(json.dumps({"argv": sys.argv[1:], "cwd": os.getcwd()}) + "\\n")
with open(os.path.join(here, "control.json"), encoding="utf-8") as control_file:
    control = json.load(control_file)
if control["mode"] == "refuse":
    sys.stderr.write(control["line"])
    sys.exit(1)
if control["mode"] == "leftover":
    waiting = (
        "import signal; signal.pthread_sigmask(signal.SIG_BLOCK, {signal.SIGUSR1}); "
        "signal.sigwait({signal.SIGUSR1})"
    )
    child = subprocess.Popen([sys.executable, "-c", waiting], stdin=subprocess.DEVNULL)
    with open(os.path.join(here, "child.pid"), "w", encoding="utf-8") as pid_file:
        pid_file.write(str(child.pid))
    sys.exit(0)
sys.stdout.write("Provider:  claude\\n")
sys.exit(0)
"""

# The owner stand-in launcher, written to <root>/launchers/<name>/launcher.sh for each of the five.
# It records its argument vector, its working directory and its own folder's name, which says which
# launcher ran, into <root>/record.jsonl, then answers as <root>/control.json says: an exit status,
# the bytes of standard output and of standard error (hex, so a byte that is not UTF-8 survives the
# JSON), and a mode. In the leftover mode it leaves a child behind that holds both streams open
# and waits for SIGUSR1, as the skill stand-in's leftover mode does.
_OWNER_STAND_IN = """#!@PYTHON@
import json, os, subprocess, sys

here = os.path.dirname(os.path.abspath(__file__))
root = os.path.dirname(os.path.dirname(here))
with open(os.path.join(root, "record.jsonl"), "a", encoding="utf-8") as record:
    line = {"launcher": os.path.basename(here), "argv": sys.argv[1:], "cwd": os.getcwd()}
    record.write(json.dumps(line) + "\\n")
with open(os.path.join(root, "control.json"), encoding="utf-8") as control_file:
    control = json.load(control_file)
sys.stdout.buffer.write(bytes.fromhex(control["stdout"]))
sys.stdout.buffer.flush()
sys.stderr.buffer.write(bytes.fromhex(control["stderr"]))
sys.stderr.buffer.flush()
if control["mode"] == "leftover":
    waiting = (
        "import signal; signal.pthread_sigmask(signal.SIG_BLOCK, {signal.SIGUSR1}); "
        "signal.sigwait({signal.SIGUSR1})"
    )
    child = subprocess.Popen([sys.executable, "-c", waiting], stdin=subprocess.DEVNULL)
    with open(os.path.join(root, "child.pid"), "w", encoding="utf-8") as pid_file:
        pid_file.write(str(child.pid))
sys.exit(control["exit"])
"""


def _suite_environment_without_the_stamp() -> dict[str, str]:
    """A copy of the suite's environment, taken when a child is built and less the seat stamp, so
    a suite run under a stamp starts children that hold none."""
    environment = dict(os.environ)
    environment.pop(seat.SEAT_VARIABLE, None)
    return environment


class _ChildServer:
    """A child process spoken to line by line, every wait on it bounded."""

    def __init__(
        self, command: list[str], cwd: Path | None = None, env: dict[str, str] | None = None
    ) -> None:
        self.process = subprocess.Popen(
            command,
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            encoding="utf-8",
            cwd=cwd,
            env=_suite_environment_without_the_stamp() if env is None else env,
        )
        self._lines: queue.Queue[str | None] = queue.Queue()
        self.stderr_lines: list[str] = []
        self._threads = [
            threading.Thread(target=self._pump_stdout, daemon=True),
            threading.Thread(target=self._pump_stderr, daemon=True),
        ]
        for thread in self._threads:
            thread.start()
        self._next_id = 0

    def _pump_stdout(self) -> None:
        for line in self.process.stdout:
            self._lines.put(line)
        self._lines.put(None)

    def _pump_stderr(self) -> None:
        self.stderr_lines.extend(self.process.stderr)

    def send(self, message: dict) -> None:
        self.process.stdin.write(json.dumps(message) + "\n")
        self.process.stdin.flush()

    def ask(self, method: str, params: dict | None = None) -> dict:
        self._next_id += 1
        message: dict = {"jsonrpc": "2.0", "id": self._next_id, "method": method}
        if params is not None:
            message["params"] = params
        self.send(message)
        try:
            line = self._lines.get(timeout=RESPONSE_TIMEOUT_SECONDS)
        except queue.Empty:
            pytest.fail(f"the server gave no answer within {RESPONSE_TIMEOUT_SECONDS} seconds")
        if line is None:
            pytest.fail(f"the server ended without answering: {''.join(self.stderr_lines)}")
        reply = json.loads(line)
        assert reply["id"] == self._next_id
        return reply

    def close(self) -> None:
        with suppress(OSError):
            self.process.stdin.close()
        try:
            self.process.wait(timeout=EXIT_TIMEOUT_SECONDS)
        except subprocess.TimeoutExpired:
            self.process.kill()
            self.process.wait()
        for thread in self._threads:
            thread.join(timeout=EXIT_TIMEOUT_SECONDS)
        self.process.stdout.close()
        self.process.stderr.close()


class _NumberedChildServer:
    """A child process spoken to line by line, every wait on it bounded, whose caller numbers
    its requests.

    A thread reads its stdout into a queue and another reads its stderr into a list, so a child
    that writes much to either cannot block on a full pipe, and a child that stays silent costs
    the test its timeout and not the run its hour.
    """

    def __init__(
        self,
        command: list[str],
        response_timeout: float = RESPONSE_TIMEOUT_SECONDS,
        cwd: Path | None = None,
        env: dict[str, str] | None = None,
    ):
        self._response_timeout = response_timeout
        self.process = subprocess.Popen(
            command,
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            encoding="utf-8",
            cwd=cwd,
            env=_suite_environment_without_the_stamp() if env is None else env,
        )
        self._lines: queue.Queue[str | None] = queue.Queue()
        self.stderr_lines: list[str] = []
        self._threads = [
            threading.Thread(target=self._pump_stdout, daemon=True),
            threading.Thread(target=self._pump_stderr, daemon=True),
        ]
        for thread in self._threads:
            thread.start()

    def _pump_stdout(self) -> None:
        for line in self.process.stdout:
            self._lines.put(line)
        self._lines.put(None)

    def _pump_stderr(self) -> None:
        self.stderr_lines.extend(self.process.stderr)

    def send(self, message: dict) -> None:
        self.process.stdin.write(json.dumps(message) + "\n")
        self.process.stdin.flush()

    def receive(self) -> dict:
        try:
            line = self._lines.get(timeout=self._response_timeout)
        except queue.Empty:
            pytest.fail(f"the server gave no answer within {self._response_timeout} seconds")
        if line is None:
            pytest.fail(f"the server ended without answering: {''.join(self.stderr_lines)}")
        return json.loads(line)

    def ask(self, request_id: int, method: str, params: dict | None = None) -> dict:
        message: dict = {"jsonrpc": "2.0", "id": request_id, "method": method}
        if params is not None:
            message["params"] = params
        self.send(message)
        reply = self.receive()
        assert reply["id"] == request_id
        return reply

    def close(self) -> None:
        try:
            self.process.stdin.close()
        except OSError:
            pass
        try:
            self.process.wait(timeout=EXIT_TIMEOUT_SECONDS)
        except subprocess.TimeoutExpired:
            self.process.kill()
            self.process.wait()
        for thread in self._threads:
            thread.join(timeout=EXIT_TIMEOUT_SECONDS)
        self.process.stdout.close()
        self.process.stderr.close()


@contextmanager
def _running_server(cwd: Path | None = None, command: list[str] | None = None):
    child = _NumberedChildServer(command or [sys.executable, "-B", str(START_FILE)], cwd=cwd)
    try:
        yield child
    finally:
        child.close()


def _open_session(child: _NumberedChildServer) -> None:
    child.ask(1, "initialize", INITIALIZE)
    child.send({"jsonrpc": "2.0", "method": "notifications/initialized"})


def _tree_snapshot(tree: Path) -> dict[str, bytes | None]:
    """Every path under the tree, folders included, with its bytes (None for a folder)."""
    snapshot: dict[str, bytes | None] = {".": None}
    for path in sorted(tree.rglob("*")):
        snapshot[str(path.relative_to(tree))] = path.read_bytes() if path.is_file() else None
    return snapshot


class _Session:
    """One open conversation with the server, and the instance tree its calls name."""

    def __init__(self, child: _ChildServer, instance: Path) -> None:
        self.child = child
        self.instance = instance
        self.child.ask("initialize", INITIALIZE)
        self.child.send({"jsonrpc": "2.0", "method": "notifications/initialized"})

    def listed(self) -> list[dict]:
        return self.child.ask("tools/list")["result"]["tools"]

    def move_tools(self) -> list[dict]:
        return [tool for tool in self.listed() if tool["name"].startswith("ask_")]

    def call(self, name: str, arguments: dict) -> dict:
        """One tools/call. The instance tree is the same, byte for byte, before and after it."""
        before = _tree_snapshot(self.instance)
        reply = self.child.ask("tools/call", {"name": name, "arguments": arguments})
        assert _tree_snapshot(self.instance) == before, f"{name} changed the instance tree"
        return reply


class _StandIn:
    """The recording stand-in launcher and the files it keeps beside itself."""

    def __init__(self, folder: Path, name: str = "launcher") -> None:
        self.folder = folder
        self.path = folder / name
        folder.mkdir(parents=True)
        self.path.write_text(_STAND_IN.replace("@PYTHON@", sys.executable), encoding="utf-8")
        self.path.chmod(0o755)
        self.answer("ok")

    def answer(self, mode: str, line: str = "") -> None:
        control = {"mode": mode, "line": line}
        (self.folder / "control.json").write_text(json.dumps(control), encoding="utf-8")

    def calls(self) -> list[dict]:
        record = self.folder / "record.jsonl"
        if not record.exists():
            return []
        return [json.loads(line) for line in record.read_text(encoding="utf-8").splitlines()]

    @property
    def child_pid(self) -> int:
        return int((self.folder / "child.pid").read_text(encoding="utf-8"))


class _OwnerStandIns:
    """The five owner stand-in launchers and the files they keep beside their folder.

    `folder` is what the server's --launchers-folder is given: it holds <name>/launcher.sh for
    each of the five, and nothing else, so no launcher is left real."""

    def __init__(self, root: Path, *, fresh: bool = True) -> None:
        self.root = root
        self.folder = root / "launchers"
        if not fresh:
            return
        for name in OWNER_LAUNCHER_NAMES:
            path = self.folder / name / "launcher.sh"
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(_OWNER_STAND_IN.replace("@PYTHON@", sys.executable), encoding="utf-8")
            path.chmod(0o755)
        self.answer()

    @classmethod
    def beside(cls, stand_in: _StandIn) -> _OwnerStandIns:
        """The fresh folder of five stand-ins answering exit 0 that sits beside the skill
        stand-in: made the first time it is asked for and found again after, with its answer
        and its record as the test left them."""
        root = stand_in.folder.parent / "owner-stand-ins"
        return cls(root, fresh=not root.exists())

    def answer(
        self, exit_status: int = 0, stdout: bytes = b"", stderr: bytes = b"", mode: str = "ok"
    ) -> None:
        control = {
            "exit": exit_status,
            "stdout": stdout.hex(),
            "stderr": stderr.hex(),
            "mode": mode,
        }
        (self.root / "control.json").write_text(json.dumps(control), encoding="utf-8")

    def calls(self) -> list[dict]:
        record = self.root / "record.jsonl"
        if not record.exists():
            return []
        return [json.loads(line) for line in record.read_text(encoding="utf-8").splitlines()]

    @property
    def child_pid(self) -> int:
        return int((self.root / "child.pid").read_text(encoding="utf-8"))


@pytest.fixture
def instance(tmp_path: Path) -> Path:
    root = tmp_path / "instance"
    journey = root / "system" / "projects" / PROJECT / "journey"
    for folder in ("nemawashi", "shukuba", "tobiishi"):
        (journey / folder).mkdir(parents=True)
        (journey / folder / "a-file.md").write_text(f"# {folder}\n", encoding="utf-8")
    return root


@pytest.fixture
def stand_in(tmp_path: Path) -> _StandIn:
    return _StandIn(tmp_path / "stand-in")


@contextmanager
def _server(
    stand_in: _StandIn,
    instance: Path,
    option: str | None = None,
    cwd: Path | None = None,
    *,
    role: str | None = None,
    stamp: str | None = None,
    owner_launchers: _OwnerStandIns | None = None,
):
    launcher = str(stand_in.path) if option is None else option
    owners = _OwnerStandIns.beside(stand_in) if owner_launchers is None else owner_launchers
    command = [sys.executable, "-B", str(START_FILE), "--launcher", launcher]
    command += ["--launchers-folder", str(owners.folder)]
    if role is not None:
        command += ["--role", role]
    environment = _suite_environment_without_the_stamp()
    if stamp is not None:
        environment[seat.SEAT_VARIABLE] = stamp
    child = _ChildServer(command, cwd=cwd, env=environment)
    try:
        yield _Session(child, instance)
    finally:
        child.close()


def _structured(reply: dict) -> dict:
    assert reply["result"]["isError"] is False, reply
    return reply["result"]["structuredContent"]


def _alive(pid: int) -> bool:
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    return True


def _field(text: str, label: str) -> str:
    """A field read as the launcher reads it: the first line that begins with the label, less the
    label and anything from the comment marker on."""
    prefix = f"**{label}:**"
    for line in text.split("\n"):
        if line.startswith(prefix):
            return line[len(prefix) :].split("<!--", 1)[0].strip()
    return ""


def _launcher_md(agent: str | None = "pm", arguments: str | None = "<project>") -> str:
    """A launcher.md as the skills write them: a heading, prose, then the labelled lines."""
    lines = ["# a-skill — unattended launch", "", "What the launcher reads.", ""]
    if agent is not None:
        lines.append(f"**Agent:** {agent}")
    if arguments is not None:
        lines.append(f"**Arguments:** {arguments}")
    lines.append("**Prompt:** invoke the skill.")
    return "\n".join(lines) + "\n"


@dataclass(frozen=True)
class ToolEntry:
    inputs: tuple[tuple[str, bool], ...]  # each name, with whether the header brackets it
    outputs: tuple[str, ...] | None


@dataclass(frozen=True)
class ParsedHeader:
    text: str
    tools: dict[str, ToolEntry]
    shared_outputs: tuple[str, ...] | None
    add_commands: tuple[str, ...]  # each add line as written, in the header's order
    skills: tuple[str, ...]


def read_header(source: Path = SERVER_FILE) -> str:
    return ast.get_docstring(ast.parse(source.read_text(encoding="utf-8")))


def header_sections(text: str) -> dict[str, list[str]]:
    sections: dict[str, list[str]] = {}
    current: list[str] | None = None
    for line in text.split("\n"):
        if line in LABELS:
            current = sections.setdefault(line, [])
        elif current is not None:
            current.append(line)
    return sections


def _tool_entries(lines: list[str]) -> dict[str, dict[str, str]]:
    entries: dict[str, dict[str, str]] = {}
    entry: dict[str, str] | None = None
    field: str | None = None
    for line in lines:
        if name := _TOOL_NAME.match(line):
            entry = entries.setdefault(name.group(1), {})
            field = None
        elif entry is not None and (found := _TOOL_FIELD.match(line)):
            field = found.group(1)
            entry[field] = found.group(2)
        elif entry is not None and field and (more := _CONTINUATION.match(line)):
            entry[field] += " " + more.group(1)
    return entries


def _names(value: str) -> list[str]:
    return [name.strip() for name in value.split(",") if name.strip()]


def parse_header(text: str) -> ParsedHeader:
    sections = header_sections(text)
    entries = _tool_entries(sections.get(TOOLS_LABEL, []))
    shared = entries.pop(SHARED_OUTPUTS_ENTRY, {})
    tools = {
        name: ToolEntry(
            inputs=tuple(
                (item.strip("[]"), item.startswith("["))
                for item in _names(fields.get("inputs", ""))
            ),
            outputs=tuple(_names(fields["outputs"])) if "outputs" in fields else None,
        )
        for name, fields in entries.items()
    }
    add_commands = tuple(
        line.strip() for line in sections.get(ADD_LABEL, []) if _ADD_COMMAND.match(line)
    )
    skills = tuple(
        found.group(1)
        for line in sections.get(SKILLS_LABEL, [])
        if (found := _SKILL_ENTRY.match(line))
    )
    return ParsedHeader(
        text=text,
        tools=tools,
        shared_outputs=tuple(_names(shared["outputs"])) if "outputs" in shared else None,
        add_commands=add_commands,
        skills=skills,
    )


def provider_of(command: str) -> str:
    return shlex.split(command)[0]


PROVIDERS = {"claude": "Claude Code", "codex": "Codex"}


@pytest.fixture(scope="module")
def header() -> ParsedHeader:
    return parse_header(read_header())


NESTING = 100000


def _write_too_deep_state_file(root: Path) -> Path:
    state_file = root / "system" / "logs" / f"chain-change-{PROJECT}-state.json"
    state_file.parent.mkdir(parents=True)
    state_file.write_text("[" * NESTING + "]" * NESTING, encoding="utf-8")
    return state_file


@pytest.fixture
def too_deep_instance(tmp_path: Path) -> Path:
    _write_too_deep_state_file(tmp_path)
    return tmp_path


def _list_tools(skills_root: Path, tmp_path: Path) -> tuple[list[str], str]:
    """Run `tools/list` through `build_server` over in-memory streams: names and diagnostics."""
    requests = [
        {"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": INITIALIZE},
        {"jsonrpc": "2.0", "id": 2, "method": "tools/list"},
    ]
    incoming = io.StringIO("".join(json.dumps(request) + "\n" for request in requests))
    outgoing, diagnostics = io.StringIO(), io.StringIO()

    build_server(
        incoming=incoming,
        outgoing=outgoing,
        diagnostics=diagnostics,
        launcher=tmp_path / "launcher.sh",
        launchers_folder=tmp_path / "launchers",
        skills_root=skills_root,
        working_directory=None,
        role=None,
        environment={},
    ).serve()

    replies = [json.loads(line) for line in outgoing.getvalue().splitlines()]
    return [tool["name"] for tool in replies[1]["result"]["tools"]], diagnostics.getvalue()


# The package's ports, each with the methods the module handed it calls on it.
PORT_METHODS = {
    "InstanceRootMarks": {"is_instance_root"},
    "JourneyFiles": {"is_dir", "is_file", "names", "read_text"},
    "ChangeStateFiles": {"read_text"},
    "LauncherDeclarations": {"read"},
    "LauncherProcess": {"run"},
    "SkillFiles": {"files_under", "read_bytes"},
}

STATION_TEXT = (
    "# A station\n\n## What it is\nSomething.\n\n## Reached when\nfirst line\nsecond line\n\n"
    "## Guardrail\nkeep out\n"
)


def _build_tree(root: Path) -> Path:
    shukuba = root / "system" / "projects" / "demo" / "journey" / "shukuba"
    shukuba.mkdir(parents=True)
    (shukuba / "README.md").write_text("# Shukuba\n", encoding="utf-8")
    station = shukuba / "a-station.md"
    station.write_text(STATION_TEXT, encoding="utf-8")
    return station


PACKAGE = "kensaiapp"
# The server's own package, from `core/`, and the package its layers sit in.
LAYERED = "kensai_mcp"
PACKAGE_PATH = f"mcp/{LAYERED}/entrypoints/{PACKAGE}"
PACKAGE_FOLDER = f"core/{PACKAGE_PATH}"
DOMAIN_FOLDER = f"core/mcp/{LAYERED}/domain/journey"
ENTRY = "mcp/kensaiapp_server.py"  # under core/
ENTRY_FILE = f"core/{ENTRY}"
STANDARD_LIBRARY = "standard library"
# Each lets a package ship beside MIT code without terms that reach that code. GPL-3.0 and every
# other copyleft licence are outside it.
MIT_COMPATIBLE = frozenset({"MIT", "BSD-2-Clause", "BSD-3-Clause", "ISC", "Apache-2.0", "PSF-2.0"})
_LICENCE_ENTRY = re.compile(r"^    ([^:\s][^:]*): .*\(([A-Za-z0-9.+-]+)\)\s*$")


@dataclass(frozen=True)
class Import:
    file: Path
    module: str  # the top-level name the statement imports from
    dotted: str  # the module the statement names, as written
    names: tuple[str, ...]  # what a from-import takes from it


def imports_of(path: Path) -> list[Import]:
    """Every import and from-import in the file, wherever it stands, a function body included.

    The package's modules import each other by their package-qualified name, so a relative import
    is not read.
    """
    found = []
    for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
        if isinstance(node, ast.Import):
            found.extend(
                Import(path, alias.name.split(".")[0], alias.name, ()) for alias in node.names
            )
        elif isinstance(node, ast.ImportFrom) and node.level == 0 and node.module:
            names = tuple(alias.name for alias in node.names)
            found.append(Import(path, node.module.split(".")[0], node.module, names))
    return found


def _files_imported(imported: Import, core: Path) -> list[Path]:
    """The files under `core/` an import names: a module of the layered package by its dotted
    name under `core/mcp/`, with each package on the way its `__init__.py`, and any other module
    as a bare name in `core/tools/`. A from-import of a package names each module it takes from
    it."""
    parts = imported.dotted.split(".")
    if parts[0] != LAYERED:
        return [core / "tools" / f"{parts[0]}.py"]
    mcp = core / "mcp"
    target = mcp.joinpath(*parts)
    packages = [mcp.joinpath(*parts[:depth]) / "__init__.py" for depth in range(1, len(parts) + 1)]
    if target.is_dir():
        return [*packages, *(target / f"{name}.py" for name in imported.names)]
    return [*packages[:-1], target.with_suffix(".py")]


def server_files(entry: Path) -> list[Path]:
    """The entry file and every module it imports, directly or through another."""
    core = entry.parents[1]
    files: list[Path] = []
    waiting = [entry]
    while waiting:
        path = waiting.pop(0)
        if path in files:
            continue
        files.append(path)
        waiting.extend(
            file
            for imported in imports_of(path)
            for file in _files_imported(imported, core)
            if file.is_file()
        )
    return files


def licence_entries(header: str) -> dict[str, str] | None:
    """The header's licence entries, name to identifier, or None when it has no such section."""
    section = header_sections(header).get(LICENCES_LABEL)
    if section is None:
        return None
    return {
        found.group(1): found.group(2)
        for line in section
        if (found := _LICENCE_ENTRY.match(line))
    }


def licence_problems(files: list[Path], header: str) -> list[str]:
    """One message for each import the header's licences do not cover, and for each bad entry."""
    entries = licence_entries(header)
    problems = []
    if entries is None:
        problems.append("the header holds no Licences: section")
        entries = {}
    for name, identifier in entries.items():
        if identifier not in MIT_COMPATIBLE:
            problems.append(f"{name}: licence {identifier} is outside the MIT-compatible set")
    server_modules = {path.stem for path in files} | {PACKAGE, LAYERED}
    imports = [imported for path in files for imported in imports_of(path)]
    for imported in imports:
        module = imported.module
        if module in server_modules or module in sys.stdlib_module_names:
            continue
        if module not in entries:
            problems.append(
                f"{imported.file.name}: import {module} is neither the standard library"
                " nor a package the header names"
            )
        elif entries[module] not in MIT_COMPATIBLE:
            problems.append(
                f"{imported.file.name}: import {module} is named in the header under"
                f" {entries[module]}, outside the MIT-compatible set"
            )
    if any(imported.module in sys.stdlib_module_names for imported in imports) and (
        STANDARD_LIBRARY not in entries
    ):
        problems.append(
            "the files import the standard library and the header has no entry named"
            f" {STANDARD_LIBRARY}"
        )
    return problems


# ---- the path check: what a path is, and where it is looked for ---------------------------------

HEADER_SOURCE = f"{PACKAGE_FOLDER}/server.py"
ROOTED_FIRST_SEGMENTS = ("core", "skills", "system")
CHANGELOG_NAME = "CHANGELOG.md"  # a record of what stood where when an entry was written
PLACEHOLDER_CHARACTERS = "<>*$"
_WRAPPING = "`\"'[]()"
_PATH_CHARACTERS = re.compile(r"^[A-Za-z0-9._\-/<>*$]+$")
_EMPHASIS = re.compile(r"(\*+)(.+?)\1")
_LINK = re.compile(r"\[[^\]]*\]\(([^)\s]+)\)")
_LIST_MARKER = re.compile(r"^(\s*)(?:[-*+]|\d+[.)])\s+")
_FENCE = re.compile(r"^\s*(```|~~~)")


class GitIgnoreError(Exception):
    """`git check-ignore` answered with an exit status that means neither ignored nor not."""


class GitIgnore:
    """Whether the repository's ignore rules cover a path: the one place this file starts git."""

    def __init__(self, instance_root: Path, run: Callable[..., subprocess.CompletedProcess]):
        self._instance_root = instance_root
        self._run = run

    def ignores(self, relative_path: str) -> bool:
        command = ["git", "-C", str(self._instance_root), "check-ignore", "-q", "--", relative_path]
        done = self._run(command, capture_output=True, text=True, check=False)
        if done.returncode == 0:
            return True
        if done.returncode == 1:
            return False
        raise GitIgnoreError(f"git check-ignore exited {done.returncode} for {relative_path}")


class PathOutcome(str, Enum):
    EXISTS = "exists"
    PLACEHOLDER = "placeholder"
    RUN_TIME = "run-time"
    DEAD = "dead"


class PathKind(Enum):
    ROOTED = "rooted"
    RELATIVE = "relative"
    BARE_PYTHON_FILE = "bare-python-file"


@dataclass(frozen=True)
class ListedPath:
    token: str
    source: str
    passage: str  # the passage's first line
    outcome: PathOutcome

    @property
    def message(self) -> str:
        return f"{self.token}: not found; named in {self.source}, in the passage {self.passage!r}"


def markdown_blocks(text: str) -> list[str]:
    """The passages of a Markdown text: a paragraph, a list entry with its nested lines, a table
    row, a heading, a fenced block, or a run of quoted lines."""
    lines = text.split("\n")
    blocks = []
    index = 0
    while index < len(lines):
        if not lines[index].strip():
            index += 1
            continue
        end = _block_end(lines, index)
        blocks.append("\n".join(lines[index:end]).rstrip())
        index = end
    return blocks


def _indent(line: str) -> int:
    return len(line) - len(line.lstrip())


def _starts_a_block_of_its_own(line: str) -> bool:
    stripped = line.lstrip()
    return bool(
        _FENCE.match(line)
        or _LIST_MARKER.match(line)
        or re.match(r"#{1,6}\s", stripped)
        or stripped.startswith(("|", ">"))
    )


def _block_end(lines: list[str], start: int) -> int:
    line = lines[start]
    stripped = line.lstrip()
    if fence := _FENCE.match(line):
        end = start + 1
        while end < len(lines) and not lines[end].lstrip().startswith(fence.group(1)):
            end += 1
        return min(end + 1, len(lines))
    if re.match(r"#{1,6}\s", stripped) or stripped.startswith("|"):
        return start + 1
    if stripped.startswith(">"):
        end = start + 1
        while end < len(lines) and lines[end].lstrip().startswith(">"):
            end += 1
        return end
    if marker := _LIST_MARKER.match(line):
        marker_indent, last, probe = len(marker.group(1)), start + 1, start + 1
        while probe < len(lines) and (
            not lines[probe].strip() or _indent(lines[probe]) > marker_indent
        ):
            probe += 1
            last = probe if lines[probe - 1].strip() else last
        return last
    end = start + 1
    while end < len(lines) and lines[end].strip() and not _starts_a_block_of_its_own(lines[end]):
        end += 1
    return end


def _cleaned(raw: str) -> str:
    token = raw
    while True:
        cleaned = token.strip(_WRAPPING).rstrip(".,;:")
        if found := _EMPHASIS.fullmatch(cleaned):
            cleaned = found.group(2)
        if cleaned == token:
            return token
        token = cleaned


def path_kind(token: str) -> PathKind | None:
    """What kind of path the token is, or None when it is a name and not a path."""
    if "://" in token or token.startswith(("/", "-", "~")) or not _PATH_CHARACTERS.match(token):
        return None
    segments = [segment for segment in token.split("/") if segment]
    if "/" in token and token.split("/")[0] in ROOTED_FIRST_SEGMENTS:
        return PathKind.ROOTED
    if len(segments) >= 2 and (token.endswith("/") or "." in segments[-1][1:]):
        return PathKind.RELATIVE
    if "/" not in token and token.endswith(".py") and len(token) > len(".py"):
        return PathKind.BARE_PYTHON_FILE
    return None


def paths_in(passage: str) -> list[tuple[str, PathKind]]:
    """Every path the passage writes, each with its kind, in the order written."""
    found = []
    for raw in _LINK.sub(r" \1 ", passage).split():
        token = _cleaned(raw)
        if token and (kind := path_kind(token)):
            found.append((token, kind))
    return found


def _candidates(
    token: str,
    kind: PathKind,
    source_folders: list[str],
    named_folders: list[str],
    project_folder: str,
) -> list[str]:
    """Where the token is looked for, as paths from the instance root, in the order tried."""
    if kind is PathKind.ROOTED:
        folders = [""]
    elif kind is PathKind.BARE_PYTHON_FILE:
        folders = [PACKAGE_FOLDER, DOMAIN_FOLDER, "core/mcp", "core/tools", *named_folders]
    else:
        folders = [*source_folders, project_folder, *named_folders]
    joined = (posixpath.normpath(posixpath.join(folder, token)) for folder in folders)
    return [
        candidate + ("/" if token.endswith("/") else "")
        for candidate in joined
        if not candidate.startswith("..")
    ]


def _folders_above(source_folder: str) -> list[str]:
    folders = [source_folder]
    while folders[-1]:
        folders.append(posixpath.dirname(folders[-1]))
    return folders


def _is_a_placeholder(token: str) -> bool:
    return any(mark in token for mark in PLACEHOLDER_CHARACTERS)


def _named_folders(
    root: Path,
    entries: list[tuple[str, PathKind]],
    source_folders: list[str],
    project_folder: str,
) -> list[str]:
    named = []
    for token, kind in entries:
        if kind is PathKind.BARE_PYTHON_FILE or _is_a_placeholder(token):
            continue
        for candidate in _candidates(token, kind, source_folders, [], project_folder):
            if (root / candidate).is_dir():
                named.append(candidate.rstrip("/"))
    return named


def _the_candidate_and_its_folders(candidate: str) -> list[str]:
    folders_above = _folders_above(posixpath.dirname(candidate.rstrip("/")))
    return [candidate, *(folder + "/" for folder in folders_above if folder)]


def _outcome(root: Path, token: str, candidates: list[str], ignore: GitIgnore) -> PathOutcome:
    if _is_a_placeholder(token):
        return PathOutcome.PLACEHOLDER
    if any((root / candidate).exists() for candidate in candidates):
        return PathOutcome.EXISTS
    for candidate in candidates:
        if any(ignore.ignores(path) for path in _the_candidate_and_its_folders(candidate)):
            return PathOutcome.RUN_TIME
    return PathOutcome.DEAD


def path_report(
    root: Path, header: str, ignore: GitIgnore, project_folder: str
) -> list[ListedPath]:
    """Every path the header writes, and every path of a doc or doctrine passage that names a
    server file, each with what became of it. A changelog is read by none: its earlier entries
    name the paths of the day they were written. A relative path is also looked for under
    `project_folder`, an instance-root path the caller names."""
    # A package's `__init__.py` names no one file, so a passage naming one is not read for it.
    server_names = {path.name for path in server_files(root / ENTRY_FILE)} - {"__init__.py"}
    sources = [(HEADER_SOURCE, header, False)]
    for pattern in ("core/docs/**/*.md", "core/doctrine/**/*.md"):
        sources.extend(
            (path.relative_to(root).as_posix(), path.read_text(encoding="utf-8"), True)
            for path in sorted(root.glob(pattern))
            if path.name != CHANGELOG_NAME
        )
    report = []
    for source, text, only_where_a_server_file_is_named in sources:
        source_folders = _folders_above(posixpath.dirname(source))
        for passage in markdown_blocks(text):
            entries = paths_in(passage)
            names_a_server_file = any(
                token.rstrip("/").split("/")[-1] in server_names for token, _ in entries
            )
            if only_where_a_server_file_is_named and not names_a_server_file:
                continue
            named = _named_folders(root, entries, source_folders, project_folder)
            first_line = passage.split("\n")[0].strip()
            for token, kind in entries:
                candidates = _candidates(token, kind, source_folders, named, project_folder)
                report.append(
                    ListedPath(token, source, first_line, _outcome(root, token, candidates, ignore))
                )
    return report


def _tokens(report) -> list[str]:
    return [entry.token for entry in report]


def _dead(report) -> list:
    return [entry for entry in report if entry.outcome is PathOutcome.DEAD]


# ---- the skill-folder check: a served file that tells a run to read a skill folder --------------

# A segment naming one of the two Tech Lead skills, with a path character after it. A bare folder
# name (a heading, a tree line) has none and is not looked at.
_PLAN_SKILL_SEGMENT = re.compile(r"(?:development-plan|ad-hoc-plan)/(?=[^\s`\"')])")
# What the segment may follow: a `../` that starts the path.
_SIBLING_HEAD = re.compile(r"(?:^|[\s`\"'(])\.\./$")
_PATH_TOKEN_END = re.compile(r"[\s`\"')]")
_PATH_TOKEN_START = re.compile(r"[\s`\"'(]")
# A line anchor right after the file name: `SKILL.md:L3` or `SKILL.md:L3-L3`. The name is the
# path's last part and holds no `/`, so an anchor after a folder (`development-plan/:L3`) is none.
_LINE_ANCHOR = re.compile(r"(?:^|/)[^\s:/]+:L\d+(?:-L\d+)?$")


def skill_folder_paths(text: str) -> list[tuple[int, str]]:
    """Each occurrence in one served file's text that tells a run to read a file of
    `development-plan` or `ad-hoc-plan` at a skill-folder place, as its line (from 1) and the path
    found. An empty answer means the file passes.

    A path is not a skill-folder place when its segment follows a `../` that starts the path (the
    sibling form every served copy resolves), or when a line anchor follows its file name (a
    provenance line, not an instruction to read). A segment with no path after it, and a path
    that names no such segment, are not looked at.
    """
    found = []
    for number, line in enumerate(text.split("\n"), start=1):
        for segment in _PLAN_SKILL_SEGMENT.finditer(line):
            if _SIBLING_HEAD.search(line[: segment.start()]):
                continue
            token = _path_token(line, segment.start()).rstrip(".,;")
            if not _LINE_ANCHOR.search(token):
                found.append((number, token))
    return found


def _path_token(line: str, segment_start: int) -> str:
    """The run of non-space, non-wrapping characters that holds the segment."""
    start = segment_start
    while start > 0 and not _PATH_TOKEN_START.match(line[start - 1]):
        start -= 1
    end = _PATH_TOKEN_END.search(line, segment_start)
    return line[start : end.start() if end else len(line)]


STAMP = "KENSAIAPP_SEAT"
LISTED_READING_TOOLS = ["read_journey", "read_change_step", "read_walk_states"]
PM_MOVES = [
    "ask_seed_pick",
    "ask_stations_from_seed",
    "ask_stations_blind_review",
    "ask_shukuba_open",
    "ask_tobiishi_open",
    "ask_shukuba_refine",
    "ask_tobiishi_drop",
]
SCRUM_MASTER_MOVES = ["ask_shukuba_retire", "ask_nemawashi_retire"]
PRINCIPAL_PM_MOVES = ["ask_nemawashi_refine", "ask_seeds_from_product_docs", "ask_product_fdr"]
BASE_TOOLS = [*LISTED_READING_TOOLS, *PM_MOVES, *SCRUM_MASTER_MOVES, *PRINCIPAL_PM_MOVES]
ALL_TOOLS = [*BASE_TOOLS, *LAUNCHER_TOOLS]
