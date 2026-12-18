"""Gate fixtures: test_gate_suite_execution_support."""

from __future__ import annotations

import contextlib
from pathlib import Path
import gate_suite
import io
import json
import shlex

from testing.test_gate_suite_findings_support import (
    CI_NONE,
    CORE,
    FakeFiles,
    FakeGuestJob,
    HOST_GUEST,
    PRODUCT,
    PRODUCTS_SHARE,
    PROJECT,
    ci_readable,
    guest_of,
    raw_input,
    standard_files,
)

from testing.test_gate_suite_scheduler_support import (
    MatrixScheduler,
)


WORKTREE = "/work/instance/.worktrees/key1"

PRODUCT_WORKTREE = "/work/product-repo/.worktrees/key1"

CARD_COMMAND = "python3 -m pytest core/tools/ -q"

TOKEN = "tok123"

MAPPED = "/Volumes/My Shared Files/instance/.worktrees/key1"

SCRATCH = f"/tmp/kensaiapp-gate-suite-{TOKEN}"

COPY = (f"{gate_suite.stop_leftovers(gate_suite.from_any_copy())}; "
        f"rm -rf /tmp/kensaiapp-gate-suite-* && mkdir {shlex.quote(SCRATCH)} && "
        f"tar -C {shlex.quote(SCRATCH)} -xf -")

CLEAN = (f"{gate_suite.stop_leftovers(gate_suite.from_copy(SCRATCH))}; "
         f"rm -rf {shlex.quote(SCRATCH)}")

def packed(folder: str, *excluded: str) -> list[str]:
    """The host-side half of the copy: the checkout as a tar stream, each named build folder
    left out by its exact path."""
    return ["tar", "-C", folder, "--no-mac-metadata",
            *(arg for path in excluded for arg in ("--exclude", path)), "-cf", "-", "."]

TOKEN_PATH = Path(WORKTREE) / f".gate_suite_token_{TOKEN}"

DASH = "—"

def card_text(command: str = CARD_COMMAND) -> str:
    return (f"# Project Context\n\n**Product path:** .claude\n"
            f"**Test command:** {command}       <!-- the project's own suite -->\n")

def contract(kind: str = "relative", product_worktree: str | None = None) -> dict:
    external = kind != "relative"
    return {"kind": kind,
            "product_worktree": product_worktree or (PRODUCT_WORKTREE if external else WORKTREE),
            "pipeline_worktree": WORKTREE, "product_repo": "/work/product-repo",
            "product_path": "/work/product-repo" if external else ".claude",
            "instance_worktree": WORKTREE}

class Events:
    """One ordered log shared by the streams, the probes and the process runner."""

    def __init__(self) -> None:
        self.log: list[tuple] = []

class RecordingStream(io.StringIO):
    def __init__(self, events: Events, name: str) -> None:
        super().__init__()
        self._events, self._name = events, name

    def write(self, text: str) -> int:
        self._events.log.append((self._name, "write", text))
        return super().write(text)

    def flush(self) -> None:
        self._events.log.append((self._name, "flush"))
        super().flush()

class GateFiles(FakeFiles):
    """FakeFiles plus the two writes the guest identity token needs."""

    def __init__(self, *args, events: Events, **kwargs) -> None:
        super().__init__(*args, **kwargs)
        self.events = events
        self.written: list[Path] = []
        self.removed: list[Path] = []
        self.fail_write = False

    def write_text(self, path: Path, text: str) -> None:
        self.events.log.append(("files", "write", path))
        self.written.append(path)
        self.files[path] = text

    def remove(self, path: Path) -> None:
        self.events.log.append(("files", "remove", path))
        self.removed.append(path)
        self.files.pop(path, None)

class FakeGuestLock:
    """The lock collaborator a test host is given: it records when it was entered and left, in the
    same log as the streams, the files and the processes."""

    def __init__(self, events: Events) -> None:
        self.events = events
        self.holds = 0

    @contextlib.contextmanager
    def hold(self):
        self.holds += 1
        self.events.log.append(("lock", "acquire"))
        try:
            yield
        finally:
            self.events.log.append(("lock", "release"))

class FakeProcesses:
    """Probes and suite issues are separate calls and separate lists. A script entry is
    `(argv prefix, Completed | exception)`; a probe no entry matches answers ready."""

    def __init__(self, events: Events) -> None:
        self.events = events
        self.probes: list[list[str]] = []
        self.issued: list[tuple[list[str], str]] = []
        self.script: list[tuple[tuple[str, ...], object]] = []
        self.suite = gate_suite.Completed(0, "suite out\n", "")
        self.suite_error: Exception | None = None
        self.pipes: list[tuple[list[str], list[str], str]] = []
        self.pipe_result: object = gate_suite.Completed(0, "", "")

    def when(self, *prefix: str, result) -> None:
        self.script.append((prefix, result))

    def probe(self, argv: list[str]):
        self.events.log.append(("process", "probe", list(argv)))
        self.probes.append(list(argv))
        for prefix, result in self.script:
            if tuple(argv[:len(prefix)]) == prefix:
                if isinstance(result, BaseException):
                    raise result
                return result
        if argv[:2] == ["tart", "list"]:
            return gate_suite.Completed(0, json.dumps([{"Name": "swift-guest",
                                                       "State": "running"}]), "")
        return gate_suite.Completed(0, "", "")

    def issue(self, argv: list[str], *, cwd: str):
        self.events.log.append(("process", "issue", list(argv)))
        self.issued.append((list(argv), cwd))
        if self.suite_error is not None:
            raise self.suite_error
        return self.suite

    def pipe(self, producer: list[str], consumer: list[str], *, cwd: str):
        self.events.log.append(("process", "pipe", list(consumer)))
        self.pipes.append((list(producer), list(consumer), cwd))
        if isinstance(self.pipe_result, Exception):
            raise self.pipe_result
        return self.pipe_result

class Harness:
    def __init__(self, *, card: str | None = None, kind: str = "relative",
                 run_folder: str | None = None, guest_lock=None,
                 guest: "gate_suite.Guest | None" = HOST_GUEST) -> None:
        self.events = Events()
        self.contract = contract(kind, run_folder)
        product_root = Path(self.contract["product_worktree"])
        # The product's own files live where the contract says its checkout is.
        moved = {(product_root / path.relative_to(PRODUCT) if PRODUCT in path.parents else path):
                 text for path, text in standard_files().files.items()}
        self.files = GateFiles(moved, tracked=["src/app.py"], events=self.events)
        self.files.files[Path(WORKTREE) / "system/projects/demo/project.md"] = (
            card if card is not None else card_text())
        self.processes = FakeProcesses(self.events)
        self.lock = guest_lock if guest_lock is not None else FakeGuestLock(self.events)
        self.guest_job = FakeGuestJob(guest)
        self.pools = MatrixScheduler()
        self.out = RecordingStream(self.events, "stdout")
        self.err = RecordingStream(self.events, "stderr")
        self.host = gate_suite.Host(
            files=self.files, contract=lambda worktree, project, key: self.contract,
            processes=self.processes, new_token=lambda: TOKEN, core_root=CORE,
            guest_lock=self.lock, guest_job=self.guest_job, pools=self.pools)

    def run(self, gate: str = "close", raw: dict | None = None, owners_ask: bool = False,
            step: str = "close"):
        return gate_suite.run_gate(gate=gate, step=step, worktree=WORKTREE, project=PROJECT,
                                   key="key1", inputs=raw, owners_ask=owners_ask,
                                   host=self.host, out=self.out, err=self.err)

    @property
    def first_line(self) -> str:
        return self.out.getvalue().split("\n")[0]

def guest_raw() -> dict:
    """A plan for a macOS CI. It gives no guest: the host's login job does (`Harness.guest_job`)."""
    return raw_input(ci=ci_readable("macos"))

def with_guest(harness: "Harness", guest: dict | None) -> "Harness":
    """`harness` whose login job starts `guest` (a name and shares, as `GUEST` is written)."""
    harness.guest_job.value = guest_of(guest)
    return harness

def container_raw(**kwargs) -> dict:
    return raw_input(**kwargs)

def mac_raw() -> dict:
    return raw_input(ci=CI_NONE)

def _unreachable(harness: Harness, *, stderr_fragment: str, issued: int = 0):
    assert harness.processes.issued == [] if issued == 0 else True
    assert stderr_fragment in harness.err.getvalue()
    assert harness.err.getvalue().rstrip("\n").endswith(
        "The test command was not run, on the owner's Mac or anywhere else.")

def _guest_outcomes() -> dict:
    """One harness per way a guest run can end, each already run."""
    outcomes = {}
    passed = Harness()
    passed.run(raw=guest_raw())
    outcomes["pass"] = passed
    red = Harness()
    red.processes.suite = gate_suite.Completed(3, "", "bad\n")
    red.run(raw=guest_raw())
    outcomes["red suite"] = red
    missing = Harness()
    missing.processes.when("tart", "list", result=gate_suite.Completed(0, "[]", ""))
    missing.run(raw=guest_raw())
    outcomes["missing guest"] = missing
    unreachable = Harness()
    unreachable.processes.when("tart", "exec", "swift-guest", "true",
                               result=gate_suite.Completed(1, "", "no route\n"))
    unreachable.run(raw=guest_raw())
    outcomes["unreachable guest"] = unreachable
    invisible = Harness()
    invisible.processes.when("tart", "exec", "swift-guest", "sh", "-c",
                             result=gate_suite.Completed(1, "", ""))
    invisible.run(raw=guest_raw())
    outcomes["invisible token"] = invisible
    unshared = with_guest(Harness(), {"name": "swift-guest", "shares": [PRODUCTS_SHARE]})
    unshared.run(raw=guest_raw())
    outcomes["unshared"] = unshared
    return outcomes
