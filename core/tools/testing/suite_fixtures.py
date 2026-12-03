"""The two autouse fixtures the `core/tools/` and `core/mcp/` bootstraps share: the session pin and
the notifier net.

Each bootstrap imports both by name, so a run of either folder applies one copy of each.
`_session_pin` points `KENSAIAPP_PINS_HOME` and `KENSAIAPP_PIN` at a pin of the instance this file
sits in, made once per session under a temporary folder, never under the real
`~/.kensaiapp/pins/`. `_no_ambient_notifier` clears an inherited `KENSAIAPP_NOTIFIER` before each
test. `core/launchers/conftest.py` keeps a pin fixture of its own.
"""

from __future__ import annotations

import os
from collections.abc import Iterator
from pathlib import Path

import pin
import pytest

from testing import session_pin


@pytest.fixture(scope="session", autouse=True)
def _session_pin(tmp_path_factory: pytest.TempPathFactory) -> Iterator[pin.Pin]:
    """One pin of this worktree's host, made once for the whole test session (once per xdist
    worker) and inherited by every launcher a test starts, in place of a fresh copy on every
    launch — the same inheritance `pin_run.sh`'s own rule 2 gives a real nested launch. It is made
    by `testing.session_pin`, which starts no process.

    `KENSAIAPP_PINS_HOME` is pointed at a session-scoped temporary directory, never the real
    `~/.kensaiapp/pins/`, so nothing this suite runs writes there. A test that exercises the pin
    mechanism itself overrides both `KENSAIAPP_PINS_HOME` and `KENSAIAPP_PIN` (`monkeypatch`,
    function-scoped, restored to this session's values once that test ends).
    """
    host_root = Path(__file__).resolve().parents[3]
    pins_home_dir = tmp_path_factory.mktemp("session_pin_home")
    previous_pins_home = os.environ.get("KENSAIAPP_PINS_HOME")
    previous_pin = os.environ.get("KENSAIAPP_PIN")
    os.environ["KENSAIAPP_PINS_HOME"] = str(pins_home_dir)
    made = session_pin.make_session_pin(host_root, pins_home_dir)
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


@pytest.fixture(autouse=True)
def _no_ambient_notifier(monkeypatch: pytest.MonkeyPatch) -> None:
    """No test under a folder that imports this inherits the machine's real `KENSAIAPP_NOTIFIER`.

    A net, not the mechanism. The mechanism is injection — a tool takes its notifier as an
    argument (`chain.py`'s `notify`, `watch_agent.py`'s `--notify`). The one environment read,
    `watch_agent.default_notifier()`, happens when arguments are parsed, inside a test, where
    this fixture has already cleared the variable.
    This exists for the tool that forgets, because the failure is invisible
    to pytest: on 2026-08-31 a green `test_chain.py` sent six real messages to the owner's
    phone, and nothing in the suite, the integrity pass or the flow could see it — a send is
    not a failure. A person noticing their phone was the only detector.

    Tests that genuinely exercise sending set their own value, which still works: this only
    clears what was inherited.
    """
    monkeypatch.delenv("KENSAIAPP_NOTIFIER", raising=False)
