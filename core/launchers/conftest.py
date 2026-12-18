"""Pytest bootstrap for `core/launchers` — loads the net `core/tools/testing/pytest_guardrails.py`
holds, so a launcher suite runs inside the same guards as `core/tools`: no inherited telemetry
variable, no inherited `GIT_CONFIG_*` override, no secret value in a failure report, no real network
connection, and no real process, sleep or loopback connection in a unit test. The git-config one
earns its place here — under a pin the injected `core.hooksPath` reaches every `git` a fixture
spawns, and a throwaway repo's own seed commit is then refused by the pin's `commit-msg` hook
(measured inside a pinned chain run, 2026-09-23: 18 failures across 17 launcher files, 16 of them
that refusal).

`core/tools` is appended to `sys.path`, not inserted, so no module a launcher suite imports is
shadowed by one there.

WHY THE `warm_executables` FIXTURE EXISTS. Every launcher suite writes its stubs (`caffeinate`,
`claude`, the notifier, a synthetic launcher) as a new executable file for each case and then runs
them inside a timing window. On this machine the FIRST exec of a newly written file is slow, and
under a full `-n 32` run those first execs queue behind each other: an idle machine measured a
freshly written file at a median 238 ms against 4.6 ms for one exec'd before, and 64 fresh files
exec'd at once at a median 8.5 s, while an already-exec'd file stayed at 5.5 ms through the same
burst. A case's stub start latency was therefore decided by the rest of the machine, and the cases
that bound it (a keep-awake presence check, `elapsed < 4.0`) failed only when the suite ran loaded.
The cost belongs to the file, not to its path or its text — a fresh file with an identical body
still measured 110 ms, and a symlink to a warm file 4.8 ms — so the fix reuses the same FILE: one
per distinct body, per worker, exec'd once during fixture setup, reached from each case through a
symlink in its own `bin/`. A longer wait was rejected because it leaves the dependence in place.

The facility itself is `core/tools/testing/warm_executables.py`; this file and `core/tools`'
conftest each offer it as a session fixture.

This file defines its own `_session_pin`. The `core/tools/` and `core/mcp/` bootstraps share
theirs from `core/tools/testing/suite_fixtures.py`.
"""

from __future__ import annotations

import http.server
import json
import os
import sys
import threading
from collections.abc import Iterator
from pathlib import Path

import pytest

sys.path.append(str(Path(__file__).resolve().parent.parent / "tools"))
sys.path.append(str(Path(__file__).resolve().parent.parent / "tools" / "tests" / "e2e"))

from testing.pytest_guardrails import (  # noqa: E402,F401
    _no_ambient_colour,
    _no_ambient_git_config,
    _no_ambient_ollama,
    _no_ambient_provider_force,
    _no_ambient_telemetry,
    _no_real_home,
    _no_real_network,
    _no_real_resource_in_unit_test,
    pytest_configure,
    pytest_runtest_call,
    pytest_runtest_makereport,
    pytest_runtest_setup,
    pytest_sessionfinish,
    pytest_testnodedown,
)

# One time limit for every test under core/tools/, core/launchers/ and core/mcp/: the hang-limit
# guard stops a run before any test runs when the plugin is missing, a test's limit differs from
# the fixed value, or the limit leaves out setup and teardown.
from hang_limit_guard import pytest_collection_modifyitems  # noqa: E402,F401

import pin  # noqa: E402
import walk_stop  # noqa: E402
from codex_test_support import CODEX_STUB
from testing.session_pin import make_session_pin  # noqa: E402
from testing.warm_executables import WarmExecutables, build_warm_executables  # noqa: E402


def _granted_dirs(argv):
    """Every directory `--add-dir` grants, in order, whichever spelling the caller used.

    The pin's own grant is written as ONE token (`--add-dir=<pin root>`, `agent_run.py`'s Claude
    delivery, `b7fe07e8d`) so that a prompt sitting after it is not read as its value; a group or
    product grant the launcher appends itself is still two. A test asserting on what was granted
    is asking which directories, never which spelling.
    """
    dirs = []
    skip = False
    for index, token in enumerate(argv):
        if skip:
            skip = False
            continue
        if token == "--add-dir":
            dirs.append(argv[index + 1])
            skip = True
        elif token.startswith("--add-dir="):
            dirs.append(token[len("--add-dir="):])
    return dirs


def _plugin_skills(argv):
    """What the launched command's plugin offers under `skills/`: every name it lists, and the
    set of groups the listed grouped skills belong to. The pin is read off the plugin's own path
    (`<pin>/instances/<instance key>/plugins/<grant key>`), so a case needs no pin handle."""
    plugin = Path(argv[argv.index("--plugin-dir") + 1])
    listed = {entry.name for entry in (plugin / "skills").iterdir()}
    pin_root = plugin.parents[3]
    group_of = {
        entry.name: group.name
        for group in (pin_root / "skills").iterdir()
        for entry in (group / ".claude" / "skills").glob("*")
    }
    return listed, {group_of[name] for name in listed if name in group_of}


# The `claude` flags `agent_run.ClaudeAdapter` writes with a separate value — `Shape.TURN`'s and the
# pin delivery's. Every other token is a bare flag (`--print`, `--verbose`), a one-token
# `--add-dir=<dir>`, or the run's one positional argument, its prompt.
_CLAUDE_VALUE_FLAGS = frozenset({
    "--output-format", "--session-id", "--resume", "--name", "--agent", "--model", "--effort",
    "--permission-mode", "--permission-prompts", "--settings", "--setting-sources",
    "--plugin-dir", "--agents", "--append-system-prompt-file",
})

# How every detached `claude` run a launcher starts opens (`agent_run.py`, `Shape.TURN`).
_PRINT_RUN_HEAD = ["--print", "--output-format", "stream-json", "--verbose"]


def _prompt_of(argv):
    """The one positional token of a `claude` argv, wherever the shape puts it — the run's prompt."""
    positional, skip = [], False
    for token in argv:
        if skip:
            skip = False
        elif token in _CLAUDE_VALUE_FLAGS:
            skip = True
        elif not token.startswith("--"):
            positional.append(token)
    assert len(positional) == 1, argv
    return positional[0]


def _provider_argv(tokens):
    """`tokens` from the provider's own name on: the leading `env KEY=value …` that hands a detached
    run its variables (`agent_run._env_prefix`) belongs to the launch, not to the provider."""
    tokens = list(tokens)
    if tokens[:1] == ["env"]:
        tokens = tokens[1:]
        while tokens and "=" in tokens[0] and not tokens[0].startswith("-"):
            tokens = tokens[1:]
    if len(tokens) > 1 and Path(tokens[1]).name == "codex_skill_run.py":
        return ["codex-skill", *tokens[2:]]
    return tokens


def _without_session_id(argv):
    """`argv` with its `--session-id` value masked: every launch names a fresh conversation."""
    argv = list(argv)
    if "--session-id" in argv:
        argv[argv.index("--session-id") + 1] = "<session>"
    return argv


def assert_launch_recorded_its_identity(stdout, identity_file):
    """What a launch leaves for the engine that named `identity_file` (CP-370): the run pid the
    runner's JSON record printed, and a watcher pid. Every run launcher records it through the one
    shared function, so the three suites ask the one question."""
    record = next(json.loads(line) for line in stdout.splitlines() if line.startswith("{"))
    identity = walk_stop.read_identity(walk_stop.DiskFiles(), str(identity_file))
    assert identity is not None, f"no identity recorded at {identity_file}"
    assert identity.run.pid == record["pid"]
    assert isinstance(identity.watcher.pid, int)


# Every suite under `core/launchers/` reaches `_granted_dirs` above through this key, never
# through `import conftest`. Pytest's default "prepend" import mode names an unpackaged
# conftest.py by its bare basename, and `.claude/conftest.py` — an ancestor of `.claude/hooks/`,
# collected in the same run by this repo's own verify command — answers to that same bare name.
# Whichever of the two conftest.py files a worker happens to import last wins the shared
# `sys.modules["conftest"]` slot, so a bare `from conftest import _granted_dirs` in a launcher
# suite can silently resolve to `.claude/conftest.py` and raise ImportError. Pytest itself never
# hits this: it tracks every conftest.py it loads by absolute path, not by this name, and always
# loads this file before collecting anything under `core/launchers/`. A private, never-reused key
# gives every suite that same guarantee.
sys.modules["kensaiapp_launchers_conftest"] = sys.modules[__name__]


@pytest.fixture(scope="session", autouse=True)
def _session_pin(tmp_path_factory: pytest.TempPathFactory) -> Iterator[pin.Pin]:
    """One pin of this worktree's host, made once for the whole test session (once per xdist
    worker) and inherited by every launcher a test starts, in place of a fresh copy on every
    launch — the same inheritance `pin_run.sh`'s own rule 2 gives a real nested launch.

    `KENSAIAPP_PINS_HOME` is pointed at a session-scoped temporary directory, never the real
    `~/.kensaiapp/pins/`, so nothing this suite runs writes there. A test that exercises the pin
    mechanism itself overrides both `KENSAIAPP_PINS_HOME` and `KENSAIAPP_PIN` (`monkeypatch`,
    function-scoped, restored to this session's values once that test ends).
    """
    host_root = Path(__file__).resolve().parents[2]
    pins_home_dir = tmp_path_factory.mktemp("session_pin_home")
    previous_pins_home = os.environ.get("KENSAIAPP_PINS_HOME")
    previous_pin = os.environ.get("KENSAIAPP_PIN")
    os.environ["KENSAIAPP_PINS_HOME"] = str(pins_home_dir)
    made = make_session_pin(host_root, pins_home_dir)
    os.environ["KENSAIAPP_PIN"] = str(made.root)
    yield made
    if previous_pins_home is None:
        os.environ.pop("KENSAIAPP_PINS_HOME", None)
    else:
        os.environ["KENSAIAPP_PINS_HOME"] = previous_pins_home
    if previous_pin is None:
        os.environ.pop("KENSAIAPP_PIN", None)
    else:
        os.environ["KENSAIAPP_PIN"] = previous_pin


@pytest.fixture(scope="session")
def warm_executables(tmp_path_factory: pytest.TempPathFactory) -> WarmExecutables:
    """The worker's warm stubs — `warm_executables.link(bin_dir / "claude", CLAUDE_STUB)`."""
    return build_warm_executables(tmp_path_factory.mktemp("warm_executables"))


class OllamaStub:
    """A stub Ollama server on `127.0.0.1` that answers `GET /api/version` with 200.

    A launcher case that needs an answering server sets `KENSAIAPP_OLLAMA_URL` in the run's
    environment to `address`; a case about an absent server leaves the suite guard's address,
    where nothing listens.
    """

    def __init__(self) -> None:
        class Handler(http.server.BaseHTTPRequestHandler):
            def do_GET(self):
                self.send_response(200)
                self.send_header("Content-Length", "0")
                self.end_headers()

            def log_message(self, *arguments):
                pass

        self._server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.address = f"http://127.0.0.1:{self._server.server_address[1]}"
        threading.Thread(target=self._server.serve_forever, daemon=True).start()

    def close(self) -> None:
        self._server.shutdown()
        self._server.server_close()


@pytest.fixture
def ollama_server():
    """An answering stub Ollama server, closed when the case ends."""
    stub = OllamaStub()
    yield stub
    stub.close()
