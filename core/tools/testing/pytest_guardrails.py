"""pytest_guardrails.py — the net every suite under `core/tools/`, `core/launchers/` and
`core/mcp/` runs inside. Each root's `conftest.py` imports the fixtures and the hooks below, and
`-p testing.pytest_guardrails` loads them into any other run.

Nine guards, all nets rather than mechanisms. The mechanism is a test building what its code
reads: the environment each subprocess it starts is handed, and a fake for each process, clock or
host it would reach. These exist for the test that forgets, as `conftest.py`'s notifier net does.

1. **No inherited telemetry.** A machine that turns telemetry on for every session exports
   `CLAUDE_CODE_ENABLE_TELEMETRY` and `OTEL_*` into each shell, and a test asserting what a tool
   exported must not read those as the tool's. They are cleared before every test; a test may still
   set its own.
2. **No inherited `GIT_CONFIG_*` override.** A session whose own `core.hooksPath` is injected via
   `GIT_CONFIG_COUNT` + `GIT_CONFIG_KEY_N`/`GIT_CONFIG_VALUE_N` (rather than a repo-local
   `.git/config`) leaks that override into every `git` subprocess a test spawns — including a
   throwaway fixture repo's own commit, which this repo's real `commit-msg` hook then refuses for
   trailers no fixture message carries. Measured 2026-09-23: under such a session, `pytest
   core/tools/` reported 234 failed; with the ambient variables cleared, 3762 passed, 1 skipped.
   Cleared before every test, the same way telemetry is; a test may still set its own.
3. **No secret in a report — whole, or shortened.** A failing assertion prints the objects it
   compared, and an object built from the environment prints every credential the shell carries —
   on 2026-09-10 one failing test printed two live API credentials into a session transcript. The
   value of every secret-named variable is replaced by `<redacted:NAME>` **where the output
   leaves** — the terminal writer every channel pytest itself prints through (an assertion
   failure, captured output, a collection error, the warnings summary, a parametrize id, a skip
   reason), and the junit file, once, after it is written — rather than by mutating each report
   object. No report's `longrepr` is ever replaced by a value of a different type, so nothing
   pytest inspects about a report (a skip's `(path, line, reason)` tuple included) breaks, and the
   guard never changes a run's exit code. pytest shortens a long repr to a head run and a tail run
   around `...`; a run of at least `_MIN_FRAGMENT_LENGTH` characters taken from a secret's start or
   end is redacted too, so the shortened form leaks no more than the full one does.

   **Not covered:** a test's own `print()` under `-s` / `--capture=no`. Disabling pytest's capture
   also bypasses the terminal writer this guard patches — the print goes straight to the real file
   descriptor. Measured, stated here and in `test_pytest_guardrails.py`'s
   `TestCaptureNoIsMeasuredNotAssumed`, not assumed away.
4. **No inherited colour request.** A shell exporting `FORCE_COLOR` makes Python 3.14's argparse
   colour `--help`, and the `test_commit_builder.py` help tests look for plain text: measured
   2026-10-02, `pytest core/tools/` gave 3 failed, 5585 passed, 1 skipped under it, and
   `NO_COLOR=1 pytest core/tools/` gave 5588 passed, 1 skipped. `FORCE_COLOR` is removed and
   `NO_COLOR` set before every test, so plain `pytest core/tools/` is green whatever the shell
   exports; a test may still set its own.
5. **No inherited provider force.** Every launcher reads an exported `KENSAIAPP_AGENT_PROVIDER` as
   a force and appends `--provider` to the argv a launcher test compares: measured 2026-10-03, the
   chain-* and build-idea launcher suites gave 5 failed, 268 passed under it. Cleared before every
   test; a test may still set its own.
6. **No live Ollama server.** An `ollama` command is refused unless a server answers at
   `KENSAIAPP_OLLAMA_URL`, else `http://localhost:11434`, which is the owner's own server. Left
   alone, a suite would pass or fail on whether that server happens to be running, and a test could
   spend the owner's local model. Every test is given an `http://127.0.0.1:<port>` address where
   nothing listens; a test that needs a server sets its own over it.
7. **No real home.** A test may read only what is committed beside it or what it makes itself
   (`<CORE>/doctrine/engineering/testing_doctrine.md` § *A test reads nothing of the machine it
   runs on*). `HOME` (and `USERPROFILE`) point at an empty folder made for each test, and the
   `XDG_*` folders that default under the home are cleared, so `Path.home()`, `expanduser("~")`
   and every process a test starts find nothing of the owner's. A test that passed only because
   the owner's files were there fails here, on the owner's Mac, rather than on the next machine.
   What is carried across is where each toolchain keeps its tools — a launcher under test runs
   Python through `locked_python.sh`, and an empty home would make `uv` download every Python
   again. That is the tool, not anything a test reads. On macOS the real `git` is carried across
   too, first on PATH, because Apple's `/usr/bin/git` wrapper runs an Xcode license check before
   every call under an empty home. Which variables, and why, is `empty_home.py`'s, which
   `gate_suite.py` shares for a product's suite on the owner's Mac.
8. **No real network.** A test that reaches another host passes where that host answers and fails
   where it does not (`<CORE>/doctrine/engineering/testing_doctrine.md` § *A test reads nothing of
   the machine it runs on*). Inside every test, a `connect` or `connect_ex` on an `AF_INET` or
   `AF_INET6` socket, and every `socket.getaddrinfo` call, is refused before anything is sent unless
   its host is `localhost` or an address written out as loopback or unspecified. `localhost` passes
   in any letter case, with or without one trailing dot. The loopback addresses are `127.0.0.0/8`,
   `::1` and `::ffff:127.x.x.x`, and the unspecified ones are `0.0.0.0` and `::`. A `getaddrinfo` on
   `None` or `""`, which a server asks for when it binds, passes too. Every other socket family
   passes, a Unix socket included. `bind`, `listen` and `accept` are never refused. In a unit test,
   guard 9 decides a connection to a host guard 8 lets pass. A library that connects or looks a host
   up through these calls is refused the same way, `socket.create_connection`, `http.client` and
   `urllib` among them.

   Only the host as written decides. The guard never asks which interfaces the machine has, so
   this machine's own LAN address is refused. So are its host name, a name under `.localhost`,
   and a loopback address spelled short, such as `127.1`. A name passed straight to `connect` is
   judged as a name, because it is resolved without passing through `socket.getaddrinfo`. The
   refusal is not an `OSError`. Code that handles a missing network would catch one, and
   `socket.create_connection` would move on to the next address, so the guard's message would be
   lost. No list of allowed hosts exists. No setting, option or marker turns the guard off or
   widens what passes.

   **Not covered:** a process the test starts, because the guard lives in the test's own Python
   process. Nor are the `socket` calls `sendto`, `gethostbyname`, `gethostbyname_ex`,
   `gethostbyaddr` and `getnameinfo`, which are not what the libraries named in this entry go
   through. The guard holds from its own setup to its own teardown around each test, so
   collection, module import, and session- or module-scoped fixtures run without it.

9. **No real process, sleep or loopback connection in a unit test.** A unit test that starts a
   process, waits on the real clock or opens a connection depends on the machine it runs on. The
   code it tests is handed each of those as a port through its constructor
   (`<CORE>/doctrine/engineering/languages/python/testing.md` § *Rules*, "The seam is the
   constructor"). A test is a unit test when the part of its file's path inside `core/tools/`,
   `core/launchers/` or `core/mcp/` holds a folder named `tests` with a folder named `unit` directly
   inside it, at any depth. Only that part of the path is read, so a checkout that itself sits
   inside a `tests/unit/` folder puts none of its tests in the tier. The folder alone decides. No
   marker, option, setting, environment variable, list of tests or fixture name moves a test into
   the tier or out of it, and none turns the guard off.

   Inside a unit test, each of these calls raises `RealResourceInUnitTest` before the resource is
   used:

   - `subprocess.Popen`, and every call that starts its process through it, `subprocess.run` and
     `os.popen` among them;
   - `os.fork`, `os.posix_spawn` and `os.system`;
   - `time.sleep`, for any number of seconds, `0` included;
   - `connect` on an `AF_INET` or `AF_INET6` socket, to a host guard 8 lets pass, and every
     library call that connects through it, `socket.create_connection` among them.

   The guard catches the calls through Python's audit events, so a name bound before the test began,
   such as `from time import sleep`, is refused too. Two calls share an event with a listed one and
   are refused with it: `os.posix_spawnp` as `os.posix_spawn`, and `os.spawn*` as `os.fork`. That
   follows from how the guard is built, and it is not a promise. A host off this machine is still
   guard 8's, which raises `RealNetworkConnectionError`. Each refusal of a call names the call and
   the port to use instead: `ProcessRunner`, `Clock` or `Http`, under `core/tools/kensai/ports/`.

   A unit test whose own files define a fixture or a `parametrize` argument named
   `_no_real_resource_in_unit_test`, the guard's own fixture, is refused with
   `RealResourceInUnitTest` before its body runs. The refusal comes at its setup, or, where a
   wrapper of the setup keeps the setup from failing, when its body is about to run, as the
   paragraph on wrappers of the setup below says. Such a definition would otherwise take the place
   of the guard's fixture, and the test would run without the guard.

   A unit test for which something other than the guard's own fixture answers
   `_no_real_resource_in_unit_test` is refused too. A `pytest_fixture_setup` hook that returns a
   value other than `None` for that fixture is one way this happens, whether it sits in a
   `conftest.py` at any level or in a plugin. pytest then takes the hook's value and never calls
   the guard's fixture, so the guard would not hold the test. Once a unit test's fixtures are set
   up, and before its body runs, the guard checks that its own fixture ran for the test. Where it
   did not, the test is refused with `RealResourceInUnitTest` at its setup. A hook that answers the
   fixture without setting its `cached_result` fails before that check, with pytest's own error at
   the setup. A hook that does not answer the fixture leaves the guard's fixture to run and the
   test under the guard. Such a hook may watch or wrap fixture setup, or answer another fixture.
   Under pytest's own `--setup-plan`, no test body runs, and the check refuses nothing there.

   A wrapper of a unit test's setup, a `pytest_runtest_setup` hook of either kind pytest offers, in
   a `conftest.py` at any level or in a plugin, can catch an exception raised during the setup and
   let the setup be reported as passed. The guard's own setup check is itself a wrapper of the
   setup. A wrapper the setup reaches before the guard's setup check can end the setup there, by
   raising an exception or calling `pytest.skip` before it hands the setup on, so that the guard's
   setup check never begins. Where another wrapper catches that exception, the test is refused with
   `RealResourceInUnitTest` when its body is about to run, with a message saying that the setup
   never reached guard 9's setup check. Where nothing catches it, the setup is reported as not
   passed, and pytest runs no body. Where the setup reached the guard's setup check, and the
   exception a wrapper caught was one of the guard's two refusals at the setup, the test is refused
   again with `RealResourceInUnitTest`, with that refusal's own message, when its body is about to
   run. Where the setup reached the guard's setup check, the guard's own fixture did not run for the
   test, and the setup raised neither refusal, the test is refused then too, with a message saying
   that the sandbox's fixture did not run. A failing session-scoped fixture, or a hook that answers
   the fixture without setting its `cached_result`, is one way the fixture does not run. pytest
   reports each test refused when its body is about to run as failed rather than as an error at its
   setup, and its body does not run. A setup wrapper under which the guard's own setup check and
   fixture run leaves the test under the guard, whether or not the wrapper would catch an exception.
   A wrapper that turns a refusal into a skip or into another exception leaves the setup reported as
   not passed, and pytest runs no body.

   The guard holds from its own setup to its own teardown around each test. That window covers the
   test's function-scoped fixtures, set up and torn down, and the test's body. It covers the test's
   own thread and every thread started in that window from a thread it covers, through `threading`
   or through any of the `_thread` functions that start a thread (`start_new_thread`, `start_new`,
   `start_joinable_thread`). Where the test kept its reference to a `_thread` start function does
   not matter, whether a module global, a class or instance attribute, a default argument or
   anywhere else, because the guard hears the start itself. Once a covered thread has started a
   thread through `_thread`, every thread that was not running at that start is covered from the
   first call the guard hears on it, a thread an uncovered thread started included. A refusal on a
   thread other than the test's own fails the test at the guard's teardown, whether or not the test
   joined that thread.

   The refusal is a subclass of the exception `pytest.fail()` raises, and not an `Exception`. A
   handler of `Exception`, or of a class `Exception` covers such as `OSError` or
   `subprocess.SubprocessError`, does not catch it, whether the handler sits in the test's body, in
   a fixture or in code the test calls. Code that handles a failed process or a refused connection
   would otherwise catch the refusal, and the guard's message would be lost.

   Guard 9 refuses no `connect_ex` until the test calls `monkeypatch.undo()`. After that call, a
   `connect_ex` to a host guard 8 lets pass is refused, unless it reaches a listener the test's own
   code started on `127.0.0.1`. Such a listener is an `AF_INET` socket that was bound and put into
   listening on a thread the guard covers, inside its window, and that is still open. The
   `connect_ex` reaches it when it is made on an `AF_INET` socket, to the host written `127.0.0.1`
   and that listener's port. A listener from a session-, module- or class-scoped fixture, from
   another process, or listening before the window opened is not the test's own.

   **Not covered:** a thread already running when the test began, and a call a thread makes after
   the test's teardown. A thread started through `_thread` that is given the identity of a thread
   still running at that start is not covered either. Collection, module import, and session-,
   module- or class-scoped fixtures run without the guard. The guard refuses none of these: a
   process started through `os.exec*`, `os.forkpty` or `pty.fork`, a wait other than `time.sleep`
   (`asyncio.sleep`, `threading.Event.wait`, `select`), a read of the real clock, a lookup on this
   machine, a Unix socket, `sendto`, and a file opened outside `tmp_path`. A refusal of a call on
   the test's own thread that a handler of `BaseException` or a bare `except:` catches is lost. A
   suite outside the three folders above runs without the guard, a product's own suite included.
"""

from __future__ import annotations

import _thread
import contextlib
import functools
import ipaddress
import os
import re
import shutil
import socket
import subprocess
import sys
import threading
import weakref
from collections.abc import Callable, Iterable, Iterator, Mapping
from dataclasses import dataclass, field
from enum import Enum
from pathlib import Path
from types import ModuleType
from typing import NoReturn

import pytest

import empty_home

__version__ = "1.13.1"


class RealNetworkConnectionError(Exception):
    """What guard 8 raises when it refuses a connection or a lookup — see guard 8 in the module
    docstring for why it is not an `OSError`."""


class RealResourceInUnitTest(pytest.fail.Exception):
    """What guard 9 raises when it refuses a real process, a sleep or a loopback connection in a
    unit test, or a unit test that replaces its fixture or for which its fixture did not run — see
    guard 9 in the module docstring for why no handler of `Exception` catches it."""


_SECRET_NAME = re.compile(r"KEY|SECRET|TOKEN|PASSWORD|PASSWD|CREDENTIAL|PRIVATE", re.IGNORECASE)
# A value this short is a flag or a count, not a credential, and redacting it would scramble output.
_MIN_SECRET_LENGTH = 8
# pytest shortens a long repr by keeping a head run and a tail run around `...`
# (`_pytest._io.saferepr._ellipsize`), sized off `maxsize = (80 - 15 - len(op) - 2) // 2`
# (`_pytest/assertion/util.py`) for a two-character operator such as `==`. For that `maxsize`,
# `_ellipsize`'s own split keeps a 12-character head and a 13-character tail of the raw string
# once the repr's quote character is subtracted — 12 is the smaller of the two, so it is the run
# length guaranteed present whichever end shows. Measured against a live pytest run in
# `TestShortenedFragmentThreshold`, not read off pytest's source and assumed to hold.
_MIN_FRAGMENT_LENGTH = 12
_TELEMETRY_PREFIXES = ("OTEL_", "CLAUDE_CODE_ENABLE_TELEMETRY")


def secret_values(environ: Mapping[str, str]) -> dict[str, str]:
    """The variables in `environ` whose name marks them as secret and whose value is long enough
    to be one."""
    return {
        name: value
        for name, value in environ.items()
        if _SECRET_NAME.search(name) and len(value) >= _MIN_SECRET_LENGTH
    }


def _redact_head_runs(text: str, value: str, marker: str) -> str:
    """`text` with every run that starts like `value` for at least `_MIN_FRAGMENT_LENGTH`
    characters replaced by `marker` — the whole run, however far it keeps matching `value`, not
    only its first `_MIN_FRAGMENT_LENGTH`. pytest's repr cap keeps a head far longer than that
    (about 118 characters at the default 240), and cutting only its first 12 leaves the rest
    printed."""
    head = value[:_MIN_FRAGMENT_LENGTH]
    pieces = []
    start = 0
    while (found := text.find(head, start)) != -1:
        end = found + len(head)
        while end - found < len(value) and end < len(text) and text[end] == value[end - found]:
            end += 1
        pieces.append(text[start:found])
        pieces.append(marker)
        start = end
    pieces.append(text[start:])
    return "".join(pieces)


def _redact_tail_runs(text: str, value: str, marker: str) -> str:
    """The mirror of `_redact_head_runs`: every run that ends like `value` for at least
    `_MIN_FRAGMENT_LENGTH` characters, replaced whole."""
    return _redact_head_runs(text[::-1], value[::-1], marker[::-1])[::-1]


def redact(text: str, secrets: Mapping[str, str]) -> str:
    """`text` with every occurrence of each secret value redacted — whole, or shortened to a run
    of at least `_MIN_FRAGMENT_LENGTH` characters taken from its start or its end, which is what
    pytest's own truncation leaves behind; such a run is redacted in full, whatever its length.
    Longest value first so a secret that contains another is replaced whole before its shorter
    shared runs are considered."""
    for name, value in sorted(secrets.items(), key=lambda item: len(item[1]), reverse=True):
        marker = f"<redacted:{name}>"
        text = text.replace(value, marker)
        if len(value) < _MIN_FRAGMENT_LENGTH:
            continue
        text = _redact_head_runs(text, value, marker)
        text = _redact_tail_runs(text, value, marker)
    return text


# Taken at import, before any fixture runs, so a value a guard or a test later removes from the
# environment is still known to the hook. Grown by `pytest_runtest_makereport` below with whatever
# a test sets for itself, because output is printed at session end — after a `monkeypatch.setenv`
# a test made has already been undone by that test's own teardown.
_SECRETS_SEEN = dict(secret_values(os.environ))


@pytest.fixture(autouse=True)
def _no_ambient_telemetry(monkeypatch):
    for name in [name for name in os.environ if name.startswith(_TELEMETRY_PREFIXES)]:
        monkeypatch.delenv(name)


@pytest.fixture(autouse=True)
def _no_ambient_git_config(monkeypatch):
    """No test in this folder inherits the invoking session's `GIT_CONFIG_*` override
    variables — see guard 2 in the module docstring for why an inherited `core.hooksPath`
    override breaks a throwaway fixture repo's own commit. A test that genuinely exercises one
    of these variables sets it for itself, which still works; this only clears what was
    inherited."""
    for name in [
        name for name in os.environ
        if name == "GIT_CONFIG_COUNT" or name.startswith(("GIT_CONFIG_KEY_", "GIT_CONFIG_VALUE_"))
    ]:
        monkeypatch.delenv(name)


@pytest.fixture(autouse=True)
def _no_ambient_colour(monkeypatch):
    """No test inherits the invoking shell's `FORCE_COLOR` — see guard 4 in the module docstring.
    Colour is declined for the test and for every process it starts."""
    monkeypatch.delenv("FORCE_COLOR", raising=False)
    monkeypatch.setenv("NO_COLOR", "1")


@pytest.fixture(autouse=True)
def _no_ambient_provider_force(monkeypatch):
    """No test inherits the invoking shell's `KENSAIAPP_AGENT_PROVIDER` — see guard 5 in the module
    docstring."""
    monkeypatch.delenv("KENSAIAPP_AGENT_PROVIDER", raising=False)


@pytest.fixture(autouse=True)
def _no_ambient_ollama(monkeypatch):
    """No test reaches the owner's Ollama server — see guard 6 in the module docstring. The port
    is one the OS just handed out and this fixture has closed again, so nothing listens on it."""
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        port = probe.getsockname()[1]
    monkeypatch.setenv("KENSAIAPP_OLLAMA_URL", f"http://127.0.0.1:{port}")


# The real home and environment, read at import, before any fixture has replaced the home.
_REAL_HOME = Path.home()
_REAL_ENVIRON = dict(os.environ)


# The folder that puts the real `git` first on PATH on macOS, made by the first test of a process
# (one per xdist worker) and shared by the rest: `None` inside where none is needed.
_REAL_GIT: list[Path | None] = []


def _real_git(tmp_path_factory) -> Path | None:
    if not _REAL_GIT:
        _REAL_GIT.append(empty_home.real_git_folder(
            tmp_path_factory.mktemp("git"), _REAL_ENVIRON, which=shutil.which,
            find=functools.partial(empty_home.find_with_xcrun, run=subprocess.run)))
    return _REAL_GIT[0]


@pytest.fixture(autouse=True)
def _no_real_home(monkeypatch, tmp_path_factory):
    """No test sees the owner's home — see guard 7 in the module docstring."""
    to_set, to_unset = empty_home.changes(
        _REAL_ENVIRON, _REAL_HOME, tmp_path_factory.mktemp("home"),
        git_folder=_real_git(tmp_path_factory))
    for name in to_unset:
        monkeypatch.delenv(name, raising=False)
    for name, value in to_set.items():
        monkeypatch.setenv(name, value)


_INTERNET_FAMILIES = frozenset({socket.AF_INET, socket.AF_INET6})
_LOCALHOST = "localhost"
_CONNECTION_REFUSED = (
    "This test tried to open a network connection to {host}. Guard 8 of the test guardrails "
    "refused it before anything was sent. A test may not open a real network connection. The guard "
    "cannot tell from {host} alone that this one would stay on this machine. Hand the code under "
    "test a fake or a checked mock through its constructor, in place of the connection. No "
    "setting, option or marker turns guard 8 off."
)
_LOOKUP_REFUSED = (
    "This test tried to look up {host}. Guard 8 of the test guardrails refused the lookup before "
    "it was made. A test may not open a real network connection. The guard cannot tell from {host} "
    "alone that a connection to it would stay on this machine. Hand the code under test a fake or "
    "a checked mock through its constructor, in place of the lookup. No setting, option or marker "
    "turns guard 8 off."
)


def _as_text(host: str | bytes) -> str:
    return host.decode("utf-8", errors="replace") if isinstance(host, bytes) else host


def _stays_on_this_machine(host: str | bytes | None) -> bool:
    """Whether `host`, read as written, is one a test may reach: no host, `localhost`, or an IP
    literal that is loopback or unspecified. A spelling `ipaddress` cannot parse is not."""
    if host is None:
        return True
    text = _as_text(host)
    if text == "" or text.removesuffix(".").casefold() == _LOCALHOST:
        return True
    try:
        address = ipaddress.ip_address(text)
    except ValueError:
        return False
    if isinstance(address, ipaddress.IPv6Address) and address.ipv4_mapped is not None:
        address = address.ipv4_mapped
    return address.is_loopback or address.is_unspecified


def _refuse_unless_local(host: object, message: str) -> None:
    """Raise `RealNetworkConnectionError` with `message` for a host that is not on this machine. A
    value that is no host at all is left to the call, which raises its own `TypeError`."""
    if isinstance(host, (str, bytes)) and not _stays_on_this_machine(host):
        raise RealNetworkConnectionError(message.format(host=_as_text(host)))


def _refusing_connect(connect: Callable) -> Callable:
    """`connect`, or `connect_ex`, refusing an internet socket's address unless its host stays on
    this machine. A socket of another family, and an address that is not a tuple, go straight to
    the original."""

    def guarded(self: socket.socket, address: object) -> object:
        if self.family in _INTERNET_FAMILIES and isinstance(address, tuple) and address:
            _refuse_unless_local(address[0], _CONNECTION_REFUSED)
        return connect(self, address)

    return guarded


def _refusing_getaddrinfo(getaddrinfo: Callable) -> Callable:
    """`socket.getaddrinfo`, refusing a host that does not stay on this machine."""

    def guarded(host: object, *arguments: object, **keywords: object) -> object:
        _refuse_unless_local(host, _LOOKUP_REFUSED)
        return getaddrinfo(host, *arguments, **keywords)

    return guarded


@pytest.fixture(autouse=True)
def _no_real_network(monkeypatch):
    """No test opens a real network connection — see guard 8 in the module docstring."""
    monkeypatch.setattr(socket.socket, "connect", _refusing_connect(socket.socket.connect))
    monkeypatch.setattr(socket.socket, "connect_ex", _refusing_connect(socket.socket.connect_ex))
    monkeypatch.setattr(socket, "getaddrinfo", _refusing_getaddrinfo(socket.getaddrinfo))


# A suite root is a folder of one of these names directly inside a folder named `core`.
_SUITE_ROOTS = frozenset({"tools", "launchers", "mcp"})
_SUITE_ROOTS_PARENT = "core"
_UNIT_TIER_FOLDERS = ("tests", "unit")


def in_unit_tier(test_file: Path) -> bool:
    """Whether `test_file` is filed in the unit tier: in a `unit` folder directly inside a `tests`
    folder, at any depth inside the nearest suite root above it. Only the path is read."""
    for root in test_file.parents:
        if root.name in _SUITE_ROOTS and root.parent.name == _SUITE_ROOTS_PARENT:
            folders = test_file.relative_to(root).parts[:-1]
            return _UNIT_TIER_FOLDERS in zip(folders, folders[1:])
    return False


_GUARD_9_STAYS_ON = (
    "No marker, option, setting, environment variable or list of tests turns guard 9 off."
)
_PROCESS_REFUSED = (
    "This unit test tried to start a real process, and the call reached `{call}`. Guard 9 of the "
    "test guardrails, the unit-tier sandbox, refused the call before the process started. A unit "
    "test may not start a real process. Hand the code under test a `ProcessRunner` through its "
    "constructor, as a fake or a checked mock. `ProcessRunner` is in "
    "`core/tools/kensai/ports/process_runner.py`. A test that needs a real process belongs in "
    "`tests/integration/` or `tests/e2e/`, not in `tests/unit/`. " + _GUARD_9_STAYS_ON
)
_SLEEP_REFUSED = (
    "This unit test tried to wait on the real clock, and the call reached `{call}`. Guard 9 of "
    "the test guardrails, the unit-tier sandbox, refused the call before the wait began. A unit "
    "test may not wait on the real clock. Hand the code under test a `Clock` through its "
    "constructor, as a fake or a checked mock. `Clock` is in `core/tools/kensai/ports/clock.py`. "
    "A test that needs to wait in real time belongs in `tests/integration/` or `tests/e2e/`, not "
    "in `tests/unit/`. " + _GUARD_9_STAYS_ON
)
_LOOPBACK_REFUSED = (
    "This unit test tried to open a connection to {host} on this machine, and the call reached "
    "`{call}`. Guard 9 of the test guardrails, the unit-tier sandbox, refused the call before the "
    "connection was made. A unit test may not open a network connection, even one that stays on "
    "this machine. Hand the code under test an `Http` through its constructor, as a fake or a "
    "checked mock. `Http` is in `core/tools/kensai/ports/http.py`. A test that needs a real "
    "connection belongs in `tests/integration/` or `tests/e2e/`, not in `tests/unit/`. "
    + _GUARD_9_STAYS_ON
)

_SANDBOX_FIXTURE_REPLACED = (
    "This unit test was given its own `_no_real_resource_in_unit_test`, a fixture or a "
    "`parametrize` argument of that name defined outside the sandbox, in place of the sandbox's "
    "fixture. Guard 9 of the test guardrails, the unit-tier sandbox, refused the test at its "
    "setup, before its body ran. A unit test may not replace the sandbox's fixture, because that "
    "fixture is what holds the test to guard 9. Rename the fixture or the argument. "
    + _GUARD_9_STAYS_ON
)
_SANDBOX_FIXTURE_ANSWERED = (
    "This unit test's fixtures were set up, but the sandbox's fixture, "
    "`_no_real_resource_in_unit_test`, did not run for it. Something other than the sandbox "
    "answered that fixture in the sandbox's place. A `pytest_fixture_setup` hook in a "
    "`conftest.py` or a plugin that returns a value other than `None` for that fixture is one way "
    "this happens. Guard 9 of the test guardrails, the unit-tier sandbox, refused the test at its "
    "setup, before its body ran. A unit test may not run without the sandbox's fixture, because "
    "that fixture is what holds the test to guard 9. Stop answering "
    "`_no_real_resource_in_unit_test`. A `pytest_fixture_setup` hook that returns `None` for it "
    "leaves the sandbox's fixture to run. " + _GUARD_9_STAYS_ON
)
_SANDBOX_FIXTURE_DID_NOT_RUN = (
    "This unit test's setup was reported as passed, but the sandbox's fixture, "
    "`_no_real_resource_in_unit_test`, did not run for it. A `pytest_runtest_setup` wrapper in a "
    "`conftest.py` or a plugin that catches an exception raised during the setup, such as a "
    "failing fixture's, is one way this happens. Guard 9 of the test guardrails, the unit-tier "
    "sandbox, refused the test before its body ran. A unit test may not run without the "
    "sandbox's fixture, because that fixture is what holds the test to guard 9. Let every "
    "exception raised during the setup through, so that pytest reports the setup's own error. "
    "Guard 9 refuses no `pytest_runtest_setup` wrapper that lets every exception through. "
    + _GUARD_9_STAYS_ON
)
_SETUP_CHECK_NOT_REACHED = (
    "This unit test's setup was reported as passed, but it never reached guard 9's setup check, "
    "the check guard 9 makes around every unit test's setup. Nothing confirmed that the sandbox's "
    "fixture, `_no_real_resource_in_unit_test`, ran for the test. A `pytest_runtest_setup` "
    "wrapper in a `conftest.py` or a plugin that raises an exception, or calls `pytest.skip`, "
    "before it hands the setup on, and another wrapper that catches that exception, are one way "
    "this happens. Guard 9 of the test guardrails, the unit-tier sandbox, refused the test before "
    "its body ran. A unit test may not run without guard 9's setup check, because that check and "
    "the sandbox's fixture are what hold the test to guard 9. Let every exception raised during "
    "the setup through, so that pytest reports the setup's own error. Guard 9 refuses no "
    "`pytest_runtest_setup` wrapper that lets every exception through. "
    + _GUARD_9_STAYS_ON
)


class RefusedCall(str, Enum):
    """A call guard 9 refuses, valued as its message names it."""

    POPEN = "subprocess.Popen"
    FORK = "os.fork"
    POSIX_SPAWN = "os.posix_spawn"
    SYSTEM = "os.system"
    SLEEP = "time.sleep"
    CONNECT = "socket.socket.connect"


_REFUSAL_BY_CALL = {
    RefusedCall.POPEN: _PROCESS_REFUSED,
    RefusedCall.FORK: _PROCESS_REFUSED,
    RefusedCall.POSIX_SPAWN: _PROCESS_REFUSED,
    RefusedCall.SYSTEM: _PROCESS_REFUSED,
    RefusedCall.SLEEP: _SLEEP_REFUSED,
    RefusedCall.CONNECT: _LOOPBACK_REFUSED,
}
# Each refused call raises an audit event of its own name, except the connect.
_CONNECT_EVENT = "socket.connect"
_BIND_EVENT = "socket.bind"
# The only host a test's own listener is reached at, as the connect writes it.
_OWN_HOST = "127.0.0.1"
_CALL_BY_EVENT = {
    (_CONNECT_EVENT if call is RefusedCall.CONNECT else call.value): call for call in RefusedCall
}


def _connects_on_this_machine(connecting: socket.socket, address: object) -> bool:
    """Whether the connect is an internet socket's, to a host guard 8 lets pass. A value that is no
    host at all is left to the call, as guard 8 leaves it."""
    if connecting.family not in _INTERNET_FAMILIES or not isinstance(address, tuple):
        return False
    if not address or not isinstance(address[0], (str, bytes)):
        return False
    return _stays_on_this_machine(address[0])


def refused_call(event: str, args: tuple) -> RefusedCall | None:
    """The call guard 9 refuses for the audit event `event` raised with `args`, or `None`."""
    if event == _CONNECT_EVENT and not _connects_on_this_machine(*args):
        return None
    return _CALL_BY_EVENT.get(event)


def refusal_message(call: RefusedCall, args: tuple) -> str:
    """The message refusing `call`. `args` are its audit event's, which only the connect message
    reads, for the host."""
    call = RefusedCall(call)
    host = _as_text(args[1][0]) if call is RefusedCall.CONNECT else ""
    return _REFUSAL_BY_CALL[call].format(call=call.value, host=host)


def _reaches_own_listener(window: _Window, args: tuple) -> bool:
    """Whether a connect, with the audit event's `args`, is an `AF_INET` socket's to the host
    written `127.0.0.1` and the port of a socket this window recorded as put into listening and
    that is still open and listens there."""
    connecting, address = args
    if connecting.family != socket.AF_INET or len(address) != 2 or address[0] != _OWN_HOST:
        return False
    wanted = (_OWN_HOST, address[1])
    for listener in list(window.listening):
        try:
            if (
                listener.fileno() != -1
                and listener.family == socket.AF_INET
                and listener.getsockname() == wanted
            ):
                return True
        except OSError:
            continue
    return False


@dataclass
class _Window:
    """What one unit test's window holds, by thread identity. `raw_running` is the identities
    running at every thread start the sandbox did not adopt, taken together, and `None` before the
    first of them."""

    opener: int
    held: set[int]
    marked: set[int] = field(default_factory=set)
    # The threads inside a `connect_ex` call, whose note survives a test's `monkeypatch.undo()`.
    noted: set[int] = field(default_factory=set)
    refusals: list[str] = field(default_factory=list)
    raw_running: frozenset[int] | None = None
    # The sockets the test's own code bound, and of those, put into listening.
    bound: weakref.WeakSet[socket.socket] = field(default_factory=weakref.WeakSet)
    listening: weakref.WeakSet[socket.socket] = field(default_factory=weakref.WeakSet)


class UnitTierSandbox:
    """The threads one unit test's window holds, the `connect_ex` calls marked on them, and what
    was refused on a thread other than the test's own. `current_thread` answers the identity of
    the thread that calls it, and `running_threads` the identities of the threads running now."""

    def __init__(
        self, current_thread: Callable[[], int], running_threads: Callable[[], frozenset[int]]
    ) -> None:
        self._current_thread = current_thread
        self._running_threads = running_threads
        self._window: _Window | None = None
        # The targets `adopt` made, so that a start of one is not a raw start.
        self._adopted: weakref.WeakSet[Callable] = weakref.WeakSet()

    def open(self) -> None:
        """Open a window for a test running on the current thread."""
        opener = self._current_thread()
        self._window = _Window(opener=opener, held={opener})

    def close(self) -> tuple[str, ...]:
        """Close the window, dropping every thread it holds, and return the messages of the
        refusals made on threads other than the opener's, in the order made. A sandbox with no
        open window returns none."""
        window, self._window = self._window, None
        return () if window is None else tuple(window.refusals)

    def holds_current_thread(self) -> bool:
        return self._window_holding_current_thread() is not None

    def adopt(self, target: Callable) -> Callable:
        """`target`, for a thread the current one is about to start. From a held thread, the new
        thread is held while `target` runs, in the window open now and in no later one. From any
        other thread, `target` is returned as it is."""
        window = self._window_holding_current_thread()
        if window is None:
            return target

        def held_target(*args: object, **kwargs: object) -> object:
            thread = self._current_thread()
            window.held.add(thread)
            try:
                return target(*args, **kwargs)
            finally:
                # The system hands a finished thread's identity to a later one.
                window.held.discard(thread)

        self._adopted.add(held_target)
        return held_target

    def thread_starting(self, target: object) -> None:
        """Record a thread start the current thread is making. From a held thread, a start of a
        target `adopt` did not make is a raw start, made through a start function the patching did
        not reach: the threads running now are the only ones that cannot be the new thread. Never
        raises, because a raise here would fail the thread's start itself."""
        window = self._window_holding_current_thread()
        if window is None or self._was_adopted(target):
            return
        running = frozenset(self._running_threads())
        window.raw_running = running if window.raw_running is None else window.raw_running & running

    def _was_adopted(self, target: object) -> bool:
        try:
            return target in self._adopted
        except TypeError:
            # A target with no weak reference, or no hash, is not one `adopt` made.
            return False

    def binding(self, sock: socket.socket) -> None:
        """Record `sock` as bound by the test's own code, when a window holds the current thread.
        Never raises, because a raise here would fail the bind itself."""
        window = self._window_holding_current_thread()
        if window is not None:
            window.bound.add(sock)

    def listening(self, sock: socket.socket) -> None:
        """Record `sock` as put into listening by the test's own code, when a window holds the
        current thread and `sock` was bound in this window."""
        window = self._window_holding_current_thread()
        if window is not None and sock in window.bound:
            window.listening.add(sock)

    @contextlib.contextmanager
    def connect_ex_mark(self) -> Iterator[None]:
        """Mark the current thread for the length of its `connect_ex` call, which raises the same
        audit event as `connect` and is not refused."""
        with self._noting(lambda window: window.marked):
            yield

    @contextlib.contextmanager
    def connect_ex_note(self) -> Iterator[None]:
        """Note the current thread for the length of its `connect_ex` call. Unlike the mark, the
        note survives a test's `monkeypatch.undo()`, and passes only a connect to an own
        listener."""
        with self._noting(lambda window: window.noted):
            yield

    @contextlib.contextmanager
    def _noting(self, threads_of: Callable[[_Window], set[int]]) -> Iterator[None]:
        window = self._window_holding_current_thread()
        if window is None:
            yield
            return
        thread = self._current_thread()
        threads_of(window).add(thread)
        try:
            yield
        finally:
            threads_of(window).discard(thread)

    def refusal(self, event: str, args: tuple) -> str | None:
        """The message to refuse the audit event `event` with on the current thread, or `None` to
        let it pass. A refusal on a thread other than the opener's is recorded."""
        window = self._window_holding_current_thread()
        if window is None:
            return None
        call = refused_call(event, args)
        thread = self._current_thread()
        if call is None:
            return None
        if call is RefusedCall.CONNECT and (
            thread in window.marked
            or (thread in window.noted and _reaches_own_listener(window, args))
        ):
            return None
        message = refusal_message(call, args)
        if thread != window.opener:
            window.refusals.append(message)
        return message

    def _window_holding_current_thread(self) -> _Window | None:
        """The open window, when it holds the current thread. A thread not running at a raw start
        is claimed first: it is held for the rest of the window, because nothing tells the sandbox
        when such a thread finishes."""
        window = self._window
        if window is None:
            return None
        thread = self._current_thread()
        if (
            thread not in window.held
            and window.raw_running is not None
            and thread not in window.raw_running
        ):
            window.held.add(thread)
        return window if thread in window.held else None


_THREAD_REFUSED = "A thread this unit test started made a call that guard 9 refuses. {refusal}"
# The functions of `_thread` that start a thread.
_THREAD_START_NAMES = ("start_joinable_thread", "start_new_thread", "start_new")
# The audit events a `_thread` start function raises, on the starting thread, whatever reference
# the call went through. `start_new` raises the first.
_THREAD_START_EVENTS = frozenset({"_thread.start_new_thread", "_thread.start_joinable_thread"})


def _refusing_hook(sandbox: UnitTierSandbox) -> Callable[[str, tuple], None]:
    """The audit hook that raises `RealResourceInUnitTest` for what `sandbox` refuses."""

    def refuse(event: str, args: tuple) -> None:
        # The hook hears every audited event of the process, `open` and `import` among them.
        if event in _THREAD_START_EVENTS:
            sandbox.thread_starting(args[0])
            return
        if event == _BIND_EVENT:
            sandbox.binding(args[0])
            return
        if event not in _CALL_BY_EVENT:
            return
        message = sandbox.refusal(event, args)
        if message is not None:
            raise RealResourceInUnitTest(message)

    return refuse


@functools.cache
def _process_sandbox() -> UnitTierSandbox:
    """The process's one sandbox, built and its audit hook registered the first time it is asked
    for. A hook cannot be removed, and this one refuses nothing outside a window."""
    sandbox = UnitTierSandbox(threading.get_ident, lambda: frozenset(sys._current_frames()))
    sys.addaudithook(_refusing_hook(sandbox))
    return sandbox


def _adopting(sandbox: UnitTierSandbox, start: Callable) -> Callable:
    """`start`, which starts a thread, handing the thread a target `sandbox` holds. A target that
    cannot be called is left to `start`, which raises its own `TypeError`."""

    def starting(function: object, *args: object, **kwargs: object) -> object:
        if callable(function):
            function = sandbox.adopt(function)
        return start(function, *args, **kwargs)

    return starting


def _module_bindings(
    modules: Iterable[object], functions: Iterable[Callable]
) -> Iterator[tuple[ModuleType, str, Callable]]:
    """Every global of `modules` bound to one of `functions`, as (module, name, function)."""
    sought = {id(function) for function in functions}
    for module in modules:
        if not isinstance(module, ModuleType):
            continue
        # Read past the module's class, so that a lazy module is not loaded by being looked at.
        namespace = object.__getattribute__(module, "__dict__")
        for name, value in list(namespace.items()):
            if id(value) in sought:
                yield module, name, value


def _marking(sandbox: UnitTierSandbox, connect_ex: Callable) -> Callable:
    """`connect_ex`, marked in `sandbox` for the length of the call."""

    def marked(self: socket.socket, address: object) -> object:
        with sandbox.connect_ex_mark():
            return connect_ex(self, address)

    return marked


# Set on each wrapper the setup hook puts on `socket.socket`, so that the hook can tell by what the
# class holds whether its own is in place.
_CLASS_WRAPPER = "_guard_9_class_wrapper"


def _noting(sandbox: UnitTierSandbox, connect_ex: Callable) -> Callable:
    """`connect_ex`, noted in `sandbox` for the length of the call."""

    def noted(self: socket.socket, address: object) -> object:
        with sandbox.connect_ex_note():
            return connect_ex(self, address)

    return noted


def _recording_listen(sandbox: UnitTierSandbox, listen: Callable) -> Callable:
    """`listen`, telling `sandbox` the socket was put into listening once the call returns."""

    def recording(self: socket.socket, *arguments: object) -> object:
        result = listen(self, *arguments)
        sandbox.listening(self)
        return result

    return recording


def _install_socket_wrappers(sandbox: UnitTierSandbox) -> None:
    """Make `socket.socket` hold the two wrappers, each wrapping what the class answers for its
    name now. They are set on the class directly and never removed: a test's `monkeypatch` saves
    what the class holds before it patches `connect_ex` and puts that back on `undo()`, so a
    wrapper that is in place first is what `undo()` restores, where a name the class only inherits
    would be removed. Outside an open window each only calls through."""
    for name, wrapping in (("connect_ex", _noting), ("listen", _recording_listen)):
        if getattr(socket.socket.__dict__.get(name), _CLASS_WRAPPER, False):
            continue
        wrapper = wrapping(sandbox, getattr(socket.socket, name))
        setattr(wrapper, _CLASS_WRAPPER, True)
        setattr(socket.socket, name, wrapper)


_SANDBOX_FIXTURE = "_no_real_resource_in_unit_test"


def _is_sandbox_fixture(definition: object) -> bool:
    """Whether pytest will call this module's own sandbox fixture function for `definition`, once
    per test. It is its function object, by identity, and its scope that decide, and nothing a
    test's file can set on a function it defines: a definition built around any other function is
    not the sandbox's own, whatever it is named."""
    return (
        getattr(definition, "func", None) is _SANDBOX_FUNCTION
        and getattr(definition, "scope", None) == "function"
    )


def _sandbox_fixture_is_replaced(item: pytest.Item) -> bool:
    """Whether this module's own sandbox fixture is visible to `item` and is not the definition in
    effect for it. Where the item has no fixture information, or the root did not import the
    fixture, nothing is replaced. Reads pytest's private fixture information, as the module reads
    the terminal writer's."""
    fixtureinfo = getattr(item, "_fixtureinfo", None)
    if fixtureinfo is None:
        return False
    in_effect = fixtureinfo.name2fixturedefs.get(_SANDBOX_FIXTURE)
    visible = item.session._fixturemanager.getfixturedefs(_SANDBOX_FIXTURE, item)
    if not in_effect or not any(_is_sandbox_fixture(definition) for definition in visible or ()):
        return False
    return not _is_sandbox_fixture(in_effect[-1])


# The note the sandbox's fixture leaves on a test's item once guard 9's window is open for it. It
# is the guard's only evidence that its own fixture ran for the test. The alternative was to ask
# which hook answered the fixture, and that would need a list of hooks and would refuse a hook that
# only watches or wraps fixture setup, which leaves the guard's fixture to run (CP-2295).
_SANDBOX_WINDOW_OPENED = pytest.StashKey[bool]()


def _sandbox_fixture_was_answered(item: pytest.Item) -> bool:
    """Whether this module's own sandbox fixture is the definition in effect for `item` and left no
    note that it ran. False where the item has no fixture information, where the fixture is not
    among the item's fixtures, or where another definition is in effect, which
    `_sandbox_fixture_is_replaced` refuses before the setup."""
    fixtureinfo = getattr(item, "_fixtureinfo", None)
    if fixtureinfo is None:
        return False
    in_effect = fixtureinfo.name2fixturedefs.get(_SANDBOX_FIXTURE)
    if not in_effect or not _is_sandbox_fixture(in_effect[-1]):
        return False
    return not item.stash.get(_SANDBOX_WINDOW_OPENED, False)


# Guard 9's record of the refusal its setup check raised for a test, holding that refusal's message.
# The setup check clears it before each unit-tier test's setup and writes it just before it raises.
# The check at the start of the call reads it once it has confirmed that the setup check began in
# this run, so a refusal that a wrapper of the setup caught is raised again, with its own message,
# before the body runs. The alternative was to rewrite the setup's report as failed. This module
# never mutates a report (guard 3, and the report hook's "Observe, never mutate"), and refusing at
# the start of the call needs no report rewritten.
_SETUP_REFUSAL = pytest.StashKey[str]()


def _refusal_before_the_body(item: pytest.Item) -> str | None:
    """What guard 9 refuses a test with at the start of its call, for a test whose setup check began
    in this run, or `None` where it refuses such a test nothing. The check at the start of the call
    asks this only once it has confirmed that the setup check began, and it refuses a test whose
    setup never reached that check without asking. The refusal the setup check recorded for the test
    comes first, with that refusal's own message. Otherwise, where the sandbox's own fixture is the
    definition in effect and left no note that it ran, the answer is the message that the sandbox's
    fixture did not run. Otherwise it is `None`. A test that meets both conditions, one whose
    answered refusal a wrapper of the setup caught, is refused with the recorded message, because
    the record is read first."""
    recorded = item.stash.get(_SETUP_REFUSAL, None)
    if recorded is not None:
        return recorded
    if _sandbox_fixture_was_answered(item):
        return _SANDBOX_FIXTURE_DID_NOT_RUN
    return None


# Guard 9's stamp that its setup check began for a test in this run of the test's protocol. The
# setup check writes it on the test's item before anything in the check can raise. It holds the
# request object pytest makes fresh for each run of a test's protocol, so a stamp left by an earlier
# run of the same item never stands for a later one. The check at the start of the call reads it
# first, and refuses a test whose setup never reached the setup check. A wrapper the setup reaches
# before the setup check can end the setup by raising, and another wrapper can catch that exception
# and let the setup be reported as passed. The alternative was a plain flag. A flag would outlive a
# run whose setup failed with nothing catching the failure, and would then stand for a later run of
# the same item whose setup never reached the setup check. Clearing the stamp at teardown was not
# taken either, because it needs a new hook, which each suite root's `conftest.py` would then have
# to import.
_SETUP_CHECK_BEGAN = pytest.StashKey[object]()
_NO_STAMP = object()


def _setup_check_was_reached(item: pytest.Item) -> bool:
    """Whether guard 9's setup check began for `item` in this run of its protocol. True where the
    stamp on the item is the item's current request object, the same object and not an equal one.
    False where the item carries no stamp, or carries a stamp that is another object, as a stamp
    left by an earlier run of the same item is. Every test function has a request object. An item
    without one is stamped with `None`, and for such an item the stamp is not tied to one run."""
    return item.stash.get(_SETUP_CHECK_BEGAN, _NO_STAMP) is getattr(item, "_request", None)


def _setup_plan_runs_no_body(config: pytest.Config) -> bool:
    """Whether the run is pytest's own `--setup-plan`, under which pytest answers every fixture and
    runs no test body. The `setupplan` option set without `setuponly`, as a `conftest.py` can set
    it, still lets the body run, so it is not this. Both options are read with a default, because
    `-p no:setupplan` leaves `setupplan` undefined."""
    return bool(config.getoption("setupplan", False) and config.getoption("setuponly", False))


def _refuse_at_setup(item: pytest.Item, message: str) -> NoReturn:
    """Raise guard 9's setup refusal `message`, recorded on `item` first."""
    item.stash[_SETUP_REFUSAL] = message
    raise RealResourceInUnitTest(message)


@pytest.hookimpl(wrapper=True, trylast=True)
def pytest_runtest_setup(item: pytest.Item) -> Iterator[None]:
    """Guard 9's two checks around a unit-tier test's setup — see guard 9 in the module docstring.
    For any other test it only calls through. Before any fixture is set up it clears what an earlier
    setup left on the test's item, the sandbox's note and guard 9's record of a refusal. It then
    stamps the item for this run of the test, before anything else here can raise, so that the check
    at the start of the test's call can confirm that this check began. After that it puts the
    class-level socket wrappers in place and refuses a test whose fixture a definition of its own
    replaces. Checked for every unit-tier test and never cached: a test that nests pytest in its own
    process can have its `monkeypatch` take a wrapper away. After the setup returned normally, and
    before the body runs, it refuses a test whose sandbox fixture something else answered, unless
    the run is pytest's own `--setup-plan`, where no body runs. Each of the two refusals is recorded
    on the test's item, with its message, just before it is raised. A wrapper of the setup that
    catches the refusal therefore does not lose it, because the check at the start of the test's
    call reads the record and refuses the test again. An exception the setup raised passes through
    unchanged. A `trylast` wrapper is the innermost one, so a refusal before the yield still happens
    inside pytest's own setup wrappers. A wrapper the setup reaches before this one can still end
    the setup before this check begins, and the missing stamp is what lets the check at the start of
    the call refuse such a test."""
    unit_tier = in_unit_tier(item.path)
    if unit_tier:
        for left_by_an_earlier_setup in (_SANDBOX_WINDOW_OPENED, _SETUP_REFUSAL):
            if left_by_an_earlier_setup in item.stash:
                del item.stash[left_by_an_earlier_setup]
        item.stash[_SETUP_CHECK_BEGAN] = getattr(item, "_request", None)
        _install_socket_wrappers(_process_sandbox())
        if _sandbox_fixture_is_replaced(item):
            _refuse_at_setup(item, _SANDBOX_FIXTURE_REPLACED)
    result = yield
    if (
        unit_tier
        and not _setup_plan_runs_no_body(item.config)
        and _sandbox_fixture_was_answered(item)
    ):
        _refuse_at_setup(item, _SANDBOX_FIXTURE_ANSWERED)
    return result


@pytest.hookimpl(tryfirst=True)
def pytest_runtest_call(item: pytest.Item) -> None:
    """Guard 9's check at the start of a unit-tier test's call, before pytest runs the test's body —
    see guard 9 in the module docstring. For any other test it does nothing, and it does nothing
    under pytest's own `--setup-plan`, where no body runs. pytest starts a test's call only once its
    setup was reported as passed, so this check meets a unit test whose setup passed, or one whose
    setup failed and a wrapper of the setup caught the exception. It first confirms, from the stamp
    guard 9's setup check leaves on the test's item, that the setup check began in this run of the
    test. Where the stamp is missing, or was left by an earlier run, it refuses the test with
    `RealResourceInUnitTest` and the message that the setup never reached guard 9's setup check. It
    then reads nothing else on the item, because what an earlier run left there says nothing about
    this run. Once the stamp is this run's, where the setup check recorded a refusal, it refuses the
    test with `RealResourceInUnitTest` and that refusal's own message. Where nothing was recorded
    and the sandbox's fixture did not run for the test, it refuses the test with the message that
    the sandbox's fixture did not run. Otherwise it returns `None`, and the body runs under the
    guard. A plain `tryfirst` implementation runs before pytest's own implementation of the call,
    which is the one that runs the body, so a refusal here comes before the body starts. A wrapper
    of the setup cannot reach this point."""
    if not in_unit_tier(item.path) or _setup_plan_runs_no_body(item.config):
        return
    if not _setup_check_was_reached(item):
        raise RealResourceInUnitTest(_SETUP_CHECK_NOT_REACHED)
    message = _refusal_before_the_body(item)
    if message is not None:
        raise RealResourceInUnitTest(message)


@pytest.fixture(autouse=True)
def _no_real_resource_in_unit_test(
    request: pytest.FixtureRequest, monkeypatch: pytest.MonkeyPatch
) -> Iterator[None]:
    """No unit test starts a real process, sleeps or connects on this machine — see guard 9 in the
    module docstring. Once its window is open it leaves a note on the test's item, which
    `pytest_runtest_setup` reads to confirm this fixture ran for the test."""
    if not in_unit_tier(request.node.path):
        yield
        return
    sandbox = _process_sandbox()
    monkeypatch.setattr(socket.socket, "connect_ex", _marking(sandbox, socket.socket.connect_ex))
    # A patch of its own, so that a test undoing its `monkeypatch` early keeps its threads held.
    with pytest.MonkeyPatch.context() as thread_starts:
        # Wherever a module holds one: `threading` binds its own at its import, and a module
        # may bind one before the test begins.
        starts = [getattr(_thread, name) for name in _THREAD_START_NAMES]
        for module, name, start in _module_bindings(list(sys.modules.values()), starts):
            thread_starts.setattr(module, name, _adopting(sandbox, start))
        sandbox.open()
        request.node.stash[_SANDBOX_WINDOW_OPENED] = True
        yield
        refused_off_thread = sandbox.close()
    if refused_off_thread:
        raise RealResourceInUnitTest(_THREAD_REFUSED.format(refusal=refused_off_thread[0]))


# The function object pytest registers for the fixture above, read back through the accessor pytest
# fills `FixtureDef.func` from, so the two are the same object by construction. Every name and
# attribute of a function, and of the object `pytest.fixture` returns, is something a test's file
# can set, so none of them decides which definition is the sandbox's own: only this object does.
# It is set once, here, below the fixture; `_is_sandbox_fixture` reads it when it is called.
_SANDBOX_FUNCTION = _no_real_resource_in_unit_test._get_wrapped_function()


@pytest.hookimpl(tryfirst=True)
def pytest_runtest_makereport(item: pytest.Item, call: pytest.CallInfo) -> None:
    """Observe, never mutate. A plain (non-wrapper) hookimpl that returns `None` never blocks the
    real report from being built, and reads `os.environ` while a test's own `monkeypatch.setenv`
    is still in effect — before that test's teardown unsets it — so a secret set only inside the
    test body is not lost by the time the deferred terminal output for it is finally written."""
    _SECRETS_SEEN.update(secret_values(os.environ))


def _current_secrets() -> dict[str, str]:
    """Every secret-named variable seen at any point in this process: at import, and at every
    report `pytest_runtest_makereport` observed since."""
    return dict(_SECRETS_SEEN)


@pytest.hookimpl(trylast=True)
def pytest_configure(config: pytest.Config) -> None:
    """Redact at the one place every terminal-bound line passes through: the session's
    `TerminalReporter._tw.write`. `trylast` so `_pytest.terminal`'s own `pytest_configure` has
    already registered the `terminalreporter` plugin this reads — a plain hookimpl here runs before
    it and finds nothing.
    """
    terminal_reporter = config.pluginmanager.get_plugin("terminalreporter")
    if terminal_reporter is None:
        return
    tw = terminal_reporter._tw
    original_write = tw.write

    def _redacting_write(msg, *, flush: bool = False, **markup: bool) -> None:
        if isinstance(msg, str):
            secrets = _current_secrets()
            if secrets:
                msg = redact(msg, secrets)
        original_write(msg, flush=flush, **markup)

    tw.write = _redacting_write


@pytest.hookimpl(wrapper=True)
def pytest_sessionfinish(session: pytest.Session):
    """Redact the junit file once, after the `junitxml` plugin has written it. A hookwrapper always
    runs after every plain hookimpl for the same spec, `junitxml`'s included, whatever registration
    order gave it — so this needs no ordering marker of its own."""
    workeroutput = getattr(session.config, "workeroutput", None)
    if workeroutput is not None:
        # An xdist worker: hand what it saw to the controller, which prints the reports.
        workeroutput["secrets_seen"] = _current_secrets()
    result = yield
    xmlpath = getattr(session.config.option, "xmlpath", None)
    if xmlpath:
        secrets = _current_secrets()
        if secrets:
            path = Path(xmlpath)
            if path.exists():
                text = path.read_text(encoding="utf-8")
                cleaned = redact(text, secrets)
                if cleaned != text:
                    path.write_text(cleaned, encoding="utf-8")
    return result


@pytest.hookimpl(optionalhook=True)
def pytest_testnodedown(node, error) -> None:
    """Under `pytest-xdist` a test runs in a worker, so a secret it set for itself is seen there by
    `pytest_runtest_makereport` — while its report is printed here, in the controller. Each worker
    hands its `_SECRETS_SEEN` over as it finishes (`pytest_sessionfinish` above); the failure
    sections and the junit file are written after every worker is down, so they redact it too."""
    _SECRETS_SEEN.update(getattr(node, "workeroutput", {}).get("secrets_seen", {}))
