"""Tests for the whole guard module, `core/tools/testing/pytest_guardrails.py`: guards 1 to 9, the
net every suite under `core/tools/`, `core/launchers/` and `core/mcp/` runs inside, and the
module's place in the tree.

The secret guard's end-to-end tests run a real pytest in a subprocess whose environment holds a fake
secret and nothing of this machine's, so a guard that stops working prints the fake, never a real
credential.
"""

from __future__ import annotations

import contextlib
import functools
import hashlib
import importlib.util
import os
import re
import shutil
import socket
import subprocess
import sys
import threading
import time
import types
import urllib.parse
from collections.abc import Callable, Iterator, Mapping
from dataclasses import dataclass
from pathlib import Path
from unittest.mock import create_autospec
from xml.etree import ElementTree

import pytest

from testing import pytest_guardrails as pg

_TOOLS = Path(__file__).resolve().parent.parent
# >= 64 chars, per the plan's Task 1 — long enough that pytest's own truncation (Task 2's
# territory) would shorten it if it were going to.
_FAKE = "fake-secret-value-" + "0123456789abcdef" * 4
# A fake with no repeating period, longer than pytest's default 240-character repr cap
# (`_pytest._io.saferepr.DEFAULT_REPR_MAX_SIZE`). `_FAKE` repeats every 16 characters, so a
# redaction that removes only a fixed-length head or tail run can still look complete on it — the
# same fixed tail recurs every 16 characters and gets chopped out along the middle. This one cannot
# hide a surviving run that way.
_LONG_FAKE = "fake-" + "".join(hashlib.sha256(str(i).encode()).hexdigest() for i in range(5))


def _run_pytest(
    tmp_path: Path,
    test_source: str,
    extra_env: dict[str, str],
    args: tuple[str, ...] = (),
    junit_name: str = "junit.xml",
) -> subprocess.CompletedProcess:
    """Run `test_source` under the real guard (`-p testing.pytest_guardrails`)."""
    test_file = tmp_path / "test_probe.py"
    test_file.write_text(test_source)
    env = {
        "PATH": os.environ.get("PATH", ""),
        "HOME": str(tmp_path),
        "PYTHONPATH": str(_TOOLS),
        **extra_env,
    }
    return subprocess.run(
        [sys.executable, "-m", "pytest", str(test_file), "-p", "testing.pytest_guardrails",
         "-p", "no:cacheprovider", "--junitxml", str(tmp_path / junit_name), *args],
        capture_output=True, text=True, env=env, cwd=tmp_path,
    )


def _longest_shared_run(text: str, secret: str) -> int:
    """The length of the longest contiguous run `text` and `secret` share — a cheap, exact
    longest-common-substring by sliding every window size down from `len(secret)`."""
    for size in range(len(secret), 0, -1):
        for start in range(len(secret) - size + 1):
            if secret[start : start + size] in text:
                return size
    return 0


def _run_pytest_bare(
    tmp_path: Path,
    test_source: str,
    extra_env: dict[str, str],
    args: tuple[str, ...] = (),
    junit_name: str = "junit_bare.xml",
) -> subprocess.CompletedProcess:
    """Run the same `test_source` with no guard plugin loaded — the parity baseline."""
    test_file = tmp_path / "test_probe.py"
    test_file.write_text(test_source)
    env = {
        "PATH": os.environ.get("PATH", ""),
        "HOME": str(tmp_path),
        "PYTHONPATH": str(_TOOLS),
        **extra_env,
    }
    return subprocess.run(
        [sys.executable, "-m", "pytest", str(test_file),
         "-p", "no:cacheprovider", "--junitxml", str(tmp_path / junit_name), *args],
        capture_output=True, text=True, env=env, cwd=tmp_path,
    )


_GUARD_IMPORT = "from testing.pytest_guardrails import ("
_MISSING_GUARD_MODULE = "pytest_guardrails_missing_module"
_BROKEN_GUARD_IMPORT = f"from {_MISSING_GUARD_MODULE} import ("
# What a run prints when a conftest's import of the missing module is what stopped it. A
# broken-guard case asserts it, so it passes because the guard import broke, not on any failure.
_MISSING_GUARD_MODULE_ERROR = f"No module named '{_MISSING_GUARD_MODULE}'"


def _suite_root_mirror(tmp_path: Path, suite_root: str, *, broken_guard: bool = False) -> Path:
    """A throwaway `core/` under `tmp_path` whose `<suite_root>/` collects a probe under that
    root's own `conftest.py`, so a probe never needs a folder inside the real `core/`.

    The real `core/pytest.ini`, the real `core/tools/` files and the real `conftest.py` of the root
    are reached through symlinks, so the root's own import of the guard is what runs. With
    `broken_guard`, the root's `conftest.py` is instead a copy whose import of
    `testing.pytest_guardrails` names a module that does not exist. Returns the `<suite_root>/`
    folder of the mirror.
    """
    core = _TOOLS.parent
    kind = "broken" if broken_guard else "real"
    mirror_core = tmp_path / f"mirror_{suite_root}_{kind}" / "core"
    mirror_tools = mirror_core / "tools"
    mirror_tools.mkdir(parents=True)
    (mirror_core / "pytest.ini").symlink_to(core / "pytest.ini")
    for entry in _TOOLS.iterdir():
        if entry.name not in ("__pycache__", ".pytest_cache"):
            (mirror_tools / entry.name).symlink_to(entry)
    mirror_root = mirror_core / suite_root
    mirror_root.mkdir(exist_ok=True)
    if suite_root != "tools":
        for entry in (core / suite_root).iterdir():
            if entry.name not in ("__pycache__", ".pytest_cache", "conftest.py"):
                (mirror_root / entry.name).symlink_to(entry)
    conftest = mirror_root / "conftest.py"
    if broken_guard:
        real_conftest = (core / suite_root / "conftest.py").read_text()
        assert _GUARD_IMPORT in real_conftest, f"{suite_root}/conftest.py lost its guard import"
        # The tools mirror holds a symlink here: unlink it, so no write reaches the real file.
        conftest.unlink(missing_ok=True)
        conftest.write_text(real_conftest.replace(_GUARD_IMPORT, _BROKEN_GUARD_IMPORT))
    elif suite_root != "tools":
        conftest.symlink_to(core / suite_root / "conftest.py")
    return mirror_root


class TestSecretValues:
    def test_secret_named_variables_are_collected(self):
        env = {
            "ALPACA_API_SECRET": _FAKE,
            "ALPACA_API_KEY_ID": "PKABCDEFGH",
            "GITHUB_TOKEN": "ghp_abcdefgh",
            "SOME_PASSWORD": "hunter2hunter2",
        }
        assert pg.secret_values(env) == env

    def test_ordinary_names_and_short_values_are_not(self):
        env = {
            "PATH": "/usr/bin:/bin",
            "HOME": "/Users/someone",
            "KEY_COUNT": "3",
            "CLAUDE_CODE_ENABLE_TELEMETRY": "1",
        }
        assert pg.secret_values(env) == {}


class TestRedact:
    def test_every_occurrence_is_replaced_by_its_name(self):
        text = f"assert 'X' in {{'ALPACA_API_SECRET': '{_FAKE}'}} and again {_FAKE}"
        out = pg.redact(text, {"ALPACA_API_SECRET": _FAKE})
        assert _FAKE not in out
        assert out.count("<redacted:ALPACA_API_SECRET>") == 2

    def test_text_without_a_secret_is_returned_unchanged(self):
        assert pg.redact("plain text", {"X_TOKEN": _FAKE}) == "plain text"

    def test_a_longer_secret_is_replaced_before_a_shorter_one_it_contains(self):
        out = pg.redact("abcdefgh12345678", {"A_TOKEN": "abcdefgh", "B_TOKEN": "abcdefgh12345678"})
        assert out == "<redacted:B_TOKEN>"

    def test_a_head_run_of_the_minimum_length_is_redacted(self):
        head = _FAKE[: pg._MIN_FRAGMENT_LENGTH]
        out = pg.redact(f"prefix {head} suffix", {"X_TOKEN": _FAKE})
        assert head not in out
        assert "<redacted:X_TOKEN>" in out

    def test_a_tail_run_of_the_minimum_length_is_redacted(self):
        tail = _FAKE[-pg._MIN_FRAGMENT_LENGTH :]
        out = pg.redact(f"prefix {tail} suffix", {"X_TOKEN": _FAKE})
        assert tail not in out
        assert "<redacted:X_TOKEN>" in out

    # Plan Task 2: "Any run of at least N characters taken from the start or the end of a secret
    # value is redacted" — the run, not its first or last N characters.
    @pytest.mark.parametrize("length", [pg._MIN_FRAGMENT_LENGTH + 1, 40, 118])
    def test_a_head_run_longer_than_the_minimum_is_redacted_whole(self, length):
        head = _LONG_FAKE[:length]
        out = pg.redact(f"prefix '{head}...' suffix", {"X_TOKEN": _LONG_FAKE})
        assert _longest_shared_run(out, _LONG_FAKE) < pg._MIN_FRAGMENT_LENGTH, out
        assert out == "prefix '<redacted:X_TOKEN>...' suffix"

    @pytest.mark.parametrize("length", [pg._MIN_FRAGMENT_LENGTH + 1, 40, 118])
    def test_a_tail_run_longer_than_the_minimum_is_redacted_whole(self, length):
        tail = _LONG_FAKE[-length:]
        out = pg.redact(f"prefix '...{tail}' suffix", {"X_TOKEN": _LONG_FAKE})
        assert _longest_shared_run(out, _LONG_FAKE) < pg._MIN_FRAGMENT_LENGTH, out
        assert out == "prefix '...<redacted:X_TOKEN>' suffix"

    def test_a_run_one_shorter_than_the_minimum_is_left_unchanged(self):
        short_head = _FAKE[: pg._MIN_FRAGMENT_LENGTH - 1]
        text = f"prefix {short_head} suffix"
        assert pg.redact(text, {"X_TOKEN": _FAKE}) == text


class TestShortenedFragmentThreshold:
    def test_the_constant_is_no_larger_than_what_pytest_actually_keeps(self, tmp_path):
        """`_MIN_FRAGMENT_LENGTH` must never exceed the shortest head or tail run pytest's own
        truncation (`_pytest._io.saferepr._ellipsize`, driven off `_pytest/assertion/util.py`'s
        `maxsize` for a two-character operator) is measured to keep — a run shorter than the
        constant would never be checked for. Measured here against a live, unguarded pytest run
        with a plain long value (no secret-shaped name), so this fails the day pytest's own
        truncation changes shape, rather than assuming today's formula holds forever."""
        probe = "V" * 200
        result = _run_pytest_bare(tmp_path, f"def test_fails():\n    assert '{probe}' == 'x'\n", {})
        line = next(
            candidate
            for candidate in result.stdout.splitlines()
            if "AssertionError: assert '" in candidate
        )
        head_run, _, tail_run = line.partition("...")
        head_len = len(head_run) - len(head_run.rstrip("V"))
        tail_len = len(tail_run) - len(tail_run.lstrip("V"))
        assert head_len >= pg._MIN_FRAGMENT_LENGTH, (head_len, pg._MIN_FRAGMENT_LENGTH)
        assert tail_len >= pg._MIN_FRAGMENT_LENGTH, (tail_len, pg._MIN_FRAGMENT_LENGTH)


class TestShortenedValuesLeakNoRun:
    def test_the_shortened_summary_line_shares_no_run_at_or_above_the_minimum(self, tmp_path):
        source = f"def test_leaks():\n    assert '{_FAKE}' == 'something else'\n"
        for extra_args in (("-rA",), ("-v", "-rA")):
            result = _run_pytest(tmp_path, source, {"PROBE_API_SECRET": _FAKE}, args=extra_args)
            output = result.stdout + result.stderr
            shared = _longest_shared_run(output, _FAKE)
            assert shared < pg._MIN_FRAGMENT_LENGTH, (
                f"a {shared}-char run of the secret survived under {extra_args}"
            )


class TestAFailingTestPrintsNoSecret:
    def test_the_report_the_summary_the_captured_output_and_junit_are_redacted(self, tmp_path):
        result = _run_pytest(
            tmp_path,
            "import os\n"
            "def test_leaks():\n"
            "    print(dict(os.environ))\n"
            "    assert 'NOT-THERE' in dict(os.environ)\n",
            {"PROBE_API_SECRET": _FAKE},
            args=("-rA",),
        )
        output = result.stdout + result.stderr
        assert result.returncode == 1, "the probe test was written to fail"
        assert _FAKE not in output, "the fake secret reached the terminal output"
        assert "<redacted:PROBE_API_SECRET>" in result.stdout
        assert _FAKE not in (tmp_path / "junit.xml").read_text(), "the fake secret reached junit"

    def test_a_secret_a_test_sets_for_itself_is_redacted_too(self, tmp_path):
        result = _run_pytest(
            tmp_path,
            "def test_leaks(monkeypatch):\n"
            f"    monkeypatch.setenv('LATE_TOKEN', '{_FAKE}')\n"
            f"    assert '{_FAKE}' == 'something else'\n",
            {},
            args=("-rA",),
        )
        assert result.returncode == 1
        assert _FAKE not in result.stdout + result.stderr

    def test_a_secret_a_test_sets_for_itself_is_redacted_under_xdist(self, tmp_path):
        """Under `-n`, the test runs in a worker and the report prints in the controller — which
        never saw the worker's `monkeypatch.setenv`."""
        pytest.importorskip("xdist")
        result = _run_pytest(
            tmp_path,
            "def test_leaks(monkeypatch):\n"
            f"    monkeypatch.setenv('LATE_TOKEN', '{_FAKE}')\n"
            f"    assert '{_FAKE}' == 'something else'\n",
            {},
            args=("-rA", "-n", "2"),
        )
        assert result.returncode == 1
        assert _FAKE not in result.stdout + result.stderr
        assert _FAKE not in (tmp_path / "junit.xml").read_text(), "the fake secret reached junit"


class TestACollectionErrorPrintsNoSecret:
    def test_a_module_that_raises_the_secret_at_import_leaks_nothing(self, tmp_path):
        source = f"raise RuntimeError('boom {_FAKE}')\n"
        guarded = _run_pytest(tmp_path, source, {"PROBE_API_SECRET": _FAKE}, args=("-rA",))
        bare = _run_pytest_bare(tmp_path, source, {"PROBE_API_SECRET": _FAKE}, args=("-rA",))
        output = guarded.stdout + guarded.stderr
        assert _FAKE not in output, "the fake secret reached a collection-error report"
        assert _FAKE not in (tmp_path / "junit.xml").read_text(), "the fake secret reached junit"
        assert guarded.returncode == bare.returncode, "the guard changed the run's outcome"


class TestAWarningPrintsNoSecret:
    def test_a_warning_carrying_the_secret_leaks_nothing_in_the_summary(self, tmp_path):
        source = (
            "import warnings\n"
            "def test_w():\n"
            f"    warnings.warn('careful: {_FAKE}')\n"
            "    assert True\n"
        )
        guarded = _run_pytest(tmp_path, source, {"PROBE_API_SECRET": _FAKE}, args=("-rA",))
        bare = _run_pytest_bare(tmp_path, source, {"PROBE_API_SECRET": _FAKE}, args=("-rA",))
        output = guarded.stdout + guarded.stderr
        assert _FAKE not in output, "the fake secret reached the warnings summary"
        assert _FAKE not in (tmp_path / "junit.xml").read_text(), "the fake secret reached junit"
        assert guarded.returncode == bare.returncode, "the guard changed the run's outcome"


class TestAParametrizeIdPrintsNoSecret:
    def test_a_parametrize_id_carrying_the_secret_leaks_nothing_under_v_and_rA(self, tmp_path):
        source = (
            "import pytest\n"
            f"@pytest.mark.parametrize('val', ['{_FAKE}'])\n"
            "def test_p(val):\n"
            "    assert True\n"
        )
        guarded = _run_pytest(tmp_path, source, {"PROBE_API_SECRET": _FAKE}, args=("-v", "-rA"))
        bare = _run_pytest_bare(tmp_path, source, {"PROBE_API_SECRET": _FAKE}, args=("-v", "-rA"))
        output = guarded.stdout + guarded.stderr
        assert _FAKE not in output, "the fake secret reached a parametrize id"
        assert _FAKE not in (tmp_path / "junit.xml").read_text(), "the fake secret reached junit"
        assert guarded.returncode == bare.returncode, "the guard changed the run's outcome"


class TestASkipReasonPrintsNoSecretAndExitsClean:
    def test_a_skip_reason_carrying_the_secret_leaks_nothing_and_exits_0_under_rA(self, tmp_path):
        source = (
            "import pytest\n"
            "def test_s():\n"
            f"    pytest.skip('skipping because {_FAKE}')\n"
        )
        guarded = _run_pytest(tmp_path, source, {"PROBE_API_SECRET": _FAKE}, args=("-rA",))
        bare = _run_pytest_bare(tmp_path, source, {"PROBE_API_SECRET": _FAKE}, args=("-rA",))
        output = guarded.stdout + guarded.stderr
        assert _FAKE not in output, "the fake secret reached the skip summary"
        assert _FAKE not in (tmp_path / "junit.xml").read_text(), "the fake secret reached junit"
        assert bare.returncode == 0, "a skip exits 0 with no guard at all — the baseline itself"
        assert guarded.returncode == 0, "replacing longrepr with the wrong type used to break this"
        assert guarded.returncode == bare.returncode, "the guard changed the run's outcome"


class TestTbLineKeepsPathAndLine:
    def test_tb_line_keeps_the_files_path_and_line_number(self, tmp_path):
        source = f"def test_fails():\n    assert '{_FAKE}' == 'x'\n"
        result = _run_pytest(tmp_path, source, {"PROBE_API_SECRET": _FAKE}, args=("--tb=line",))
        assert _FAKE not in result.stdout + result.stderr
        assert re.search(r"test_probe\.py:\d+: AssertionError", result.stdout), (
            "the --tb=line summary lost its path:line"
        )


class TestALongSecretShortenedByTheReprCapLeaksNoRun:
    """Plan Task 2, behaviour 1, on a channel the 64-character fake never reaches: pytest's
    assertion rewriting caps a repr at `DEFAULT_REPR_MAX_SIZE` (240) and keeps a head and a tail
    far longer than `_MIN_FRAGMENT_LENGTH`. Every run of at least N characters from either end
    must go, not only its outermost N."""

    @pytest.mark.parametrize("extra_args", [(), ("-q",), ("-q", "--tb=line"), ("-rA",)])
    def test_no_run_of_the_minimum_length_survives_on_any_channel(self, tmp_path, extra_args):
        source = (
            "import os\n"
            "def test_leaks():\n"
            "    assert 'NOT-THERE' in os.environ['PROBE_API_SECRET']\n"
        )
        result = _run_pytest(tmp_path, source, {"PROBE_API_SECRET": _LONG_FAKE}, args=extra_args)
        assert result.returncode == 1, "the probe test was written to fail"
        shared = _longest_shared_run(result.stdout + result.stderr, _LONG_FAKE)
        assert shared < pg._MIN_FRAGMENT_LENGTH, (
            f"a {shared}-char run of the secret survived under {extra_args}"
        )
        junit_shared = _longest_shared_run((tmp_path / "junit.xml").read_text(), _LONG_FAKE)
        assert junit_shared < pg._MIN_FRAGMENT_LENGTH, f"a {junit_shared}-char run reached junit"


class TestTheGuardNeverChangesTheExitCode:
    """Plan Task 1: "For each probe, the exit code with the guard equals the exit code without
    it." The collection, warning, parametrize and skip probes check this themselves; these are the
    remaining probes — a failing assertion, captured output, and `--tb=line`."""

    @pytest.mark.parametrize(
        "source, args",
        [
            (f"def test_fails():\n    assert '{_FAKE}' == 'something else'\n", ("-rA",)),
            (f"def test_prints():\n    print('{_FAKE}')\n    assert True\n", ("-rA",)),
            (f"def test_prints_and_fails():\n    print('{_FAKE}')\n    assert False\n", ("-rA",)),
            (f"def test_fails():\n    assert '{_FAKE}' == 'x'\n", ("--tb=line",)),
        ],
        ids=["assertion", "captured-output-pass", "captured-output-fail", "tb-line"],
    )
    def test_guarded_and_bare_runs_exit_the_same(self, tmp_path, source, args):
        guarded = _run_pytest(tmp_path, source, {"PROBE_API_SECRET": _FAKE}, args=args)
        bare = _run_pytest_bare(tmp_path, source, {"PROBE_API_SECRET": _FAKE}, args=args)
        assert _FAKE not in guarded.stdout + guarded.stderr
        assert guarded.returncode == bare.returncode, (guarded.returncode, bare.returncode)


class TestNoReportChangesType:
    """Plan Task 1: "No report's `longrepr` is replaced by a value of a different type." Observed
    from inside the child run by a conftest that logs each report as pytest's own reporters receive
    it, and compared with the same run under no guard."""

    _RECORDER = (
        "import os\n"
        "def pytest_runtest_logreport(report):\n"
        "    with open(os.environ['LONGREPR_LOG'], 'a') as log:\n"
        "        log.write(f'{report.nodeid} {report.when} {report.outcome} '\n"
        "                  f'{type(report.longrepr).__name__}\\n')\n"
    )
    _PROBES = (
        "import pytest\n"
        "def test_passes():\n"
        f"    print('{_FAKE}')\n"
        "def test_fails():\n"
        f"    assert '{_FAKE}' == 'x'\n"
        "def test_skips():\n"
        f"    pytest.skip('because {_FAKE}')\n"
        f"@pytest.mark.xfail(reason='{_FAKE}')\n"
        "def test_xfails():\n"
        "    assert False\n"
    )

    def test_every_reports_longrepr_type_matches_the_unguarded_run(self, tmp_path):
        (tmp_path / "conftest.py").write_text(self._RECORDER)
        guarded_log, bare_log = tmp_path / "guarded.log", tmp_path / "bare.log"
        _run_pytest(tmp_path, self._PROBES, {"PROBE_API_SECRET": _FAKE,
                                             "LONGREPR_LOG": str(guarded_log)}, args=("-rA",))
        _run_pytest_bare(tmp_path, self._PROBES, {"PROBE_API_SECRET": _FAKE,
                                                  "LONGREPR_LOG": str(bare_log)}, args=("-rA",))
        guarded, bare = guarded_log.read_text().splitlines(), bare_log.read_text().splitlines()
        assert len(bare) == 12, bare  # four tests, three phases each
        assert guarded == bare


class TestCaptureNoIsMeasuredNotAssumed:
    def test_output_under_capture_no_is_not_covered_by_this_guard(self, tmp_path):
        """`-s`/`--capture=no` disables pytest's own capturing, so a test's `print()` writes
        straight to the real file descriptor rather than through the terminal writer this guard
        patches. Measured here, not assumed: the fake still leaks under `-s`. If this assertion
        ever starts failing, `-s` output has become covered — update the module docstring and
        this test together, in the same commit."""
        source = f"def test_leaks():\n    print('{_FAKE}')\n    assert True\n"
        result = _run_pytest(tmp_path, source, {"PROBE_API_SECRET": _FAKE}, args=("-s",))
        assert result.returncode == 0
        assert _FAKE in result.stdout, "this guard does not cover -s output — see the docstring"


class TestNoAmbientTelemetry:
    def test_a_test_sees_no_inherited_telemetry_variable(self, tmp_path):
        result = _run_pytest(
            tmp_path,
            "import os\n"
            "def test_clean():\n"
            "    assert [k for k in os.environ\n"
            "            if k.startswith(('OTEL_', 'CLAUDE_CODE_ENABLE_TELEMETRY'))] == []\n",
            {"CLAUDE_CODE_ENABLE_TELEMETRY": "1", "OTEL_LOGS_EXPORTER": "otlp"},
        )
        assert result.returncode == 0, result.stdout[-2000:]

    def test_a_test_that_sets_its_own_telemetry_variable_keeps_it(self, tmp_path):
        result = _run_pytest(
            tmp_path,
            "import os\n"
            "def test_sets(monkeypatch):\n"
            "    monkeypatch.setenv('OTEL_LOGS_EXPORTER', 'otlp')\n"
            "    assert os.environ['OTEL_LOGS_EXPORTER'] == 'otlp'\n",
            {},
        )
        assert result.returncode == 0, result.stdout[-2000:]


class TestNoAmbientColour:
    """A shell that exports `FORCE_COLOR` makes Python 3.14's argparse colour `--help`, and the
    three `test_commit_builder.py` help tests then look for plain text and fail. Measured
    2026-10-02: `pytest core/tools/` gave 3 failed, 5585 passed, 1 skipped under it, and
    `NO_COLOR=1 pytest core/tools/` gave 5588 passed, 1 skipped."""

    def test_a_test_sees_no_inherited_force_colour_and_a_no_colour_request(self, tmp_path):
        result = _run_pytest(
            tmp_path,
            "import os\n"
            "def test_clean():\n"
            "    assert 'FORCE_COLOR' not in os.environ\n"
            "    assert os.environ['NO_COLOR'] == '1'\n",
            {"FORCE_COLOR": "1"},
        )
        assert result.returncode == 0, result.stdout[-2000:]

    def test_a_test_that_sets_its_own_force_colour_keeps_it(self, tmp_path):
        result = _run_pytest(
            tmp_path,
            "import os\n"
            "def test_sets(monkeypatch):\n"
            "    monkeypatch.setenv('FORCE_COLOR', '1')\n"
            "    assert os.environ['FORCE_COLOR'] == '1'\n",
            {},
        )
        assert result.returncode == 0, result.stdout[-2000:]


class TestNoAmbientProviderForce:
    """A shell that exports `KENSAIAPP_AGENT_PROVIDER` forces every launcher a test drives, which
    then appends `--provider` to the argv the test compares. Measured 2026-10-03: the chain-*
    and build-idea launcher suites gave 5 failed, 268 passed under it."""

    def test_a_test_sees_no_inherited_provider_force(self, tmp_path):
        result = _run_pytest(
            tmp_path,
            "import os\n"
            "def test_clean():\n"
            "    assert 'KENSAIAPP_AGENT_PROVIDER' not in os.environ\n",
            {"KENSAIAPP_AGENT_PROVIDER": "claude"},
        )
        assert result.returncode == 0, result.stdout[-2000:]

    def test_a_test_that_sets_its_own_provider_force_keeps_it(self, tmp_path):
        result = _run_pytest(
            tmp_path,
            "import os\n"
            "def test_sets(monkeypatch):\n"
            "    monkeypatch.setenv('KENSAIAPP_AGENT_PROVIDER', 'codex')\n"
            "    assert os.environ['KENSAIAPP_AGENT_PROVIDER'] == 'codex'\n",
            {},
        )
        assert result.returncode == 0, result.stdout[-2000:]


class TestNoAmbientOllama:
    """A launcher or adapter case that builds an `ollama` command asks the server at
    `KENSAIAPP_OLLAMA_URL` whether it answers. Left unset it asks `http://localhost:11434`, the
    owner's live server, so a suite would pass or fail on whether Ollama happens to be running."""

    def test_the_ollama_address_points_where_nothing_listens(self):
        address = urllib.parse.urlsplit(os.environ["KENSAIAPP_OLLAMA_URL"])

        assert address.scheme == "http"
        assert address.hostname == "127.0.0.1"
        assert address.port == 0
        with pytest.raises(OSError):
            socket.create_connection((address.hostname, address.port), timeout=5).close()

    def test_the_guard_opens_no_socket_where_binding_is_refused(self, tmp_path):
        """A sandbox that refuses every bind, as Codex's does, must still run the suite: the
        guard names its address without opening a port to find one."""
        result = _run_pytest(
            tmp_path,
            "import os, socket\n"
            "def _refused(self, address):\n"
            "    raise PermissionError(1, 'Operation not permitted')\n"
            "socket.socket.bind = _refused\n"
            "def test_guarded():\n"
            "    assert os.environ['KENSAIAPP_OLLAMA_URL'] == 'http://127.0.0.1:0'\n",
            {},
        )
        assert result.returncode == 0, result.stdout[-2000:]

    def test_the_guard_overrides_an_inherited_ollama_address(self, tmp_path):
        result = _run_pytest(
            tmp_path,
            "import os\n"
            "def test_guarded():\n"
            "    assert os.environ['KENSAIAPP_OLLAMA_URL'] != 'http://localhost:11434'\n"
            "    assert os.environ['KENSAIAPP_OLLAMA_URL'].startswith('http://127.0.0.1:')\n",
            {"KENSAIAPP_OLLAMA_URL": "http://localhost:11434"},
        )
        assert result.returncode == 0, result.stdout[-2000:]

    def test_a_test_that_sets_its_own_ollama_address_keeps_it(self, tmp_path):
        result = _run_pytest(
            tmp_path,
            "import os\n"
            "def test_sets(monkeypatch):\n"
            "    monkeypatch.setenv('KENSAIAPP_OLLAMA_URL', 'http://127.0.0.1:1')\n"
            "    assert os.environ['KENSAIAPP_OLLAMA_URL'] == 'http://127.0.0.1:1'\n",
            {},
        )
        assert result.returncode == 0, result.stdout[-2000:]


class TestNoRealHome:
    """Guard 7: a test reads nothing of the machine it runs on, so it gets an empty home of its
    own. Each case runs a real pytest whose inherited home is a folder this test made and filled,
    standing in for the owner's."""

    def _inherited_home(self, tmp_path: Path) -> Path:
        home = tmp_path / "inherited-home"
        (home / ".claude").mkdir(parents=True)
        (home / ".claude" / "secret.txt").write_text("owner's file\n")
        return home

    def test_the_home_is_an_empty_folder_and_not_the_inherited_one(self, tmp_path):
        home = self._inherited_home(tmp_path)
        result = _run_pytest(
            tmp_path,
            "import os\n"
            "from pathlib import Path\n"
            "def test_guarded():\n"
            f"    assert Path.home() != Path({str(home)!r})\n"  # test-isolation: allowed — the guard's own subject
            "    assert Path.home().is_dir()\n"  # test-isolation: allowed — the guard's own subject
            "    assert list(Path.home().iterdir()) == []\n"  # test-isolation: allowed — the guard's own subject
            "    assert os.environ['USERPROFILE'] == os.environ['HOME']\n"  # test-isolation: allowed — the guard's own subject
            f"    assert not (Path.home() / '.claude' / 'secret.txt').exists()\n",  # test-isolation: allowed — the guard's own subject
            {"HOME": str(home)},
        )
        assert result.returncode == 0, result.stdout[-2000:]

    def test_a_process_the_test_starts_gets_the_empty_home_too(self, tmp_path):
        home = self._inherited_home(tmp_path)
        result = _run_pytest(
            tmp_path,
            "import subprocess, sys\n"
            "def test_child():\n"
            "    out = subprocess.run([sys.executable, '-c',\n"
            "        'from pathlib import Path; print(Path.home())'],\n"  # test-isolation: allowed — the guard's own subject
            "        capture_output=True, text=True, check=True).stdout.strip()\n"
            f"    assert out != {str(home)!r}\n",
            {"HOME": str(home)},
        )
        assert result.returncode == 0, result.stdout[-2000:]

    def test_each_test_gets_a_home_of_its_own(self, tmp_path):
        result = _run_pytest(
            tmp_path,
            "from pathlib import Path\n"
            "seen = []\n"
            "def test_one():\n"
            "    seen.append(Path.home())\n"  # test-isolation: allowed — the guard's own subject
            "    (Path.home() / 'left-behind').write_text('x')\n"  # test-isolation: allowed — the guard's own subject
            "def test_two():\n"
            "    assert Path.home() != seen[0]\n"  # test-isolation: allowed — the guard's own subject
            "    assert not (Path.home() / 'left-behind').exists()\n",  # test-isolation: allowed — the guard's own subject
            {},
        )
        assert result.returncode == 0, result.stdout[-2000:]

    def test_the_xdg_folders_are_cleared(self, tmp_path):
        result = _run_pytest(
            tmp_path,
            "import os\n"
            "def test_guarded():\n"
            "    assert [k for k in os.environ if k.startswith('XDG_')] == []\n",
            {"XDG_CONFIG_HOME": str(tmp_path / "cfg"), "XDG_DATA_HOME": str(tmp_path / "data")},
        )
        assert result.returncode == 0, result.stdout[-2000:]

    def test_uv_keeps_its_toolchain_from_the_inherited_home(self, tmp_path):
        home = self._inherited_home(tmp_path)
        result = _run_pytest(
            tmp_path,
            "import os\n"
            "def test_guarded():\n"
            f"    assert os.environ['UV_CACHE_DIR'] == {str(home / '.cache' / 'uv')!r}\n"
            f"    assert os.environ['UV_PYTHON_INSTALL_DIR'] == "
            f"{str(home / '.local' / 'share' / 'uv' / 'python')!r}\n",
            {"HOME": str(home)},
        )
        assert result.returncode == 0, result.stdout[-2000:]

    def test_an_explicit_uv_setting_wins(self, tmp_path):
        result = _run_pytest(
            tmp_path,
            "import os\n"
            "def test_guarded():\n"
            "    assert os.environ['UV_CACHE_DIR'] == '/opt/uv-cache'\n",
            {"UV_CACHE_DIR": "/opt/uv-cache"},
        )
        assert result.returncode == 0, result.stdout[-2000:]

    def test_a_test_that_sets_its_own_home_keeps_it(self, tmp_path):
        result = _run_pytest(
            tmp_path,
            "import os\n"
            "def test_sets(monkeypatch, tmp_path):\n"
            "    monkeypatch.setenv('HOME', str(tmp_path))\n"
            "    assert os.environ['HOME'] == str(tmp_path)\n",  # test-isolation: allowed — the guard's own subject
            {},
        )
        assert result.returncode == 0, result.stdout[-2000:]

    @pytest.mark.skipif(sys.platform != "darwin" or shutil.which("git") != "/usr/bin/git",
                        reason="only a Mac whose git is Apple's /usr/bin/git wrapper")
    def test_git_is_the_real_binary_not_the_apple_wrapper(self, tmp_path):
        result = _run_pytest(
            tmp_path,
            "import shutil, subprocess\n"
            "from pathlib import Path\n"
            "def test_guarded():\n"
            "    found = Path(shutil.which('git'))\n"
            "    assert found.resolve() != Path('/usr/bin/git')\n"
            "    assert [entry.name for entry in found.parent.iterdir()] == ['git']\n"
            "    subprocess.run(['git', '--version'], check=True, capture_output=True)\n",
            # The inner run is handed the wrapper's PATH, not this run's, which guard 7 already
            # leads with its own folder: the folder found must be the inner run's own.
            {"PATH": "/usr/bin:/bin"},
        )
        assert result.returncode == 0, result.stdout[-2000:]


class TestNoRealNetwork:
    """Guard 8: a test opens no real network connection. Each case runs a real pytest whose probe
    file connects to, or looks up, a host the guard must refuse. The hosts are reserved ones, so a
    run without the guard reaches no real machine: `192.0.2.0/24` (RFC 5737), `2001:db8::/32`
    (RFC 3849) and the `.invalid` domain (RFC 6761). Every probe socket carries a timeout of a few
    seconds, so a run without the guard fails fast instead of waiting on a silent address."""

    _CONNECT_PROBE_HOSTS = {
        "test_connect_ipv4": "192.0.2.1",
        "test_connect_ipv6": "2001:db8::1",
        "test_connect_ipv4_mapped_in_ipv6": "::ffff:192.0.2.1",
        "test_connect_straight_to_a_name": "host.invalid",
        "test_create_connection": "192.0.2.1",
        "test_connect_ex": "192.0.2.1",
    }
    _CONNECT_PROBE = (
        "import socket\n"
        "\n"
        "def _connect(family, address):\n"
        "    with socket.socket(family) as sock:\n"
        "        sock.settimeout(3)\n"
        "        sock.connect(address)\n"
        "\n"
        "def test_connect_ipv4():\n"
        "    _connect(socket.AF_INET, ('192.0.2.1', 80))\n"
        "\n"
        "def test_connect_ipv6():\n"
        "    _connect(socket.AF_INET6, ('2001:db8::1', 80))\n"
        "\n"
        "def test_connect_ipv4_mapped_in_ipv6():\n"
        "    _connect(socket.AF_INET6, ('::ffff:192.0.2.1', 80))\n"
        "\n"
        "def test_connect_straight_to_a_name():\n"
        "    _connect(socket.AF_INET, ('host.invalid', 80))\n"
        "\n"
        "def test_create_connection():\n"
        "    socket.create_connection(('192.0.2.1', 80), timeout=3)\n"
        "\n"
        "def test_connect_ex():\n"
        "    with socket.socket() as sock:\n"
        "        sock.settimeout(3)\n"
        "        sock.connect_ex(('192.0.2.1', 80))\n"
    )

    # The probe imports nothing of the guard. Each call it makes either returns or raises an
    # `OSError`, which is the machine's own answer (no IPv6 on loopback, a closed port, a resolver
    # that rejects `LOCALHOST.`), so only the guard's refusal, which is no `OSError`, fails it.
    _BOUNDARY_PROBE = (
        "import os\n"
        "import socket\n"
        "import tempfile\n"
        "\n"
        "def _closed_port():\n"
        "    with socket.socket() as sock:\n"
        "        sock.bind(('127.0.0.1', 0))\n"
        "        return sock.getsockname()[1]\n"
        "\n"
        "def _returns_or_raises_oserror(call):\n"
        "    try:\n"
        "        call()\n"
        "    except OSError:\n"
        "        pass\n"
        "\n"
        "def test_a_server_the_test_starts_on_loopback_is_reached():\n"
        "    with socket.socket() as server:\n"
        "        server.settimeout(3)\n"
        "        server.bind(('127.0.0.1', 0))\n"
        "        server.listen()\n"
        "        with socket.create_connection(server.getsockname(), timeout=3) as client:\n"
        "            connection, _ = server.accept()\n"
        "            with connection:\n"
        "                client.sendall(b'x')\n"
        "                assert connection.recv(1) == b'x'\n"
        "\n"
        "def test_a_unix_socket_the_test_binds_is_reached():\n"
        "    # /tmp keeps the path inside macOS's 104-byte sun_path, which tmp_path can exceed.\n"
        "    with tempfile.TemporaryDirectory(dir='/tmp') as directory:\n"
        "        path = os.path.join(directory, 'probe.sock')\n"
        "        with socket.socket(socket.AF_UNIX) as server:\n"
        "            server.settimeout(3)\n"
        "            server.bind(path)\n"
        "            server.listen()\n"
        "            with socket.socket(socket.AF_UNIX) as client:\n"
        "                client.settimeout(3)\n"
        "                client.connect(path)\n"
        "                connection, _ = server.accept()\n"
        "                connection.close()\n"
        "\n"
        "def test_a_connect_to_loopback_or_an_unspecified_address_is_not_refused():\n"
        "    port = _closed_port()\n"
        "    def connect(family, address):\n"
        "        with socket.socket(family) as sock:\n"
        "            sock.settimeout(3)\n"
        "            sock.connect(address)\n"
        "    def connect_ex():\n"
        "        with socket.socket() as sock:\n"
        "            sock.settimeout(3)\n"
        "            sock.connect_ex(('127.0.0.1', port))\n"
        "    _returns_or_raises_oserror(lambda: connect(socket.AF_INET6, ('::1', port)))\n"
        "    _returns_or_raises_oserror(lambda: connect(socket.AF_INET, ('0.0.0.0', port)))\n"
        "    _returns_or_raises_oserror(lambda: connect(socket.AF_INET6, ('::', port)))\n"
        "    _returns_or_raises_oserror(\n"
        "        lambda: connect(socket.AF_INET6, ('::ffff:127.0.0.1', port)))\n"
        "    _returns_or_raises_oserror(lambda: connect(socket.AF_INET, ('localhost', port)))\n"
        "    _returns_or_raises_oserror(connect_ex)\n"
        "\n"
        "def test_a_lookup_of_localhost_or_a_loopback_literal_is_not_refused():\n"
        "    for host in ('localhost', 'LOCALHOST.', b'localhost', None, '', '127.0.0.1',\n"
        "                 '127.255.255.254', '::1', '::ffff:127.0.0.1', '0.0.0.0', '::'):\n"
        "        _returns_or_raises_oserror(lambda host=host: socket.getaddrinfo(host, 80))\n"
    )

    @staticmethod
    def _failure_messages(junit: Path) -> dict[str, str | None]:
        """Each probe test's exception message, or `None` for one that passed. The message alone:
        a traceback also quotes the probe's own source line, which would name the host whether or
        not the guard did."""
        messages = {}
        for case in ElementTree.parse(junit).getroot().iter("testcase"):
            failure = case.find("failure")
            messages[case.get("name")] = None if failure is None else failure.get("message", "")
        return messages

    def _assert_each_refused(
        self, junit: Path, refused_hosts: dict[str, str], context: str
    ) -> None:
        messages = self._failure_messages(junit)
        assert set(messages) == set(refused_hosts), context
        for name, host in refused_hosts.items():
            message = messages[name]
            assert message is not None, f"{context}: {name} was not refused"
            assert "real network connection" in message, f"{context}: {name}: {message}"
            assert host in message, f"{context}: {name} did not name {host}: {message}"

    def _run_connect_probe_under_root(
        self, suite_root: str, tmp_path: Path, *, broken_guard: bool = False
    ) -> tuple[subprocess.CompletedProcess, Path]:
        """Collect the connect probe under a mirror of `core/<suite_root>/` whose `conftest.py` is
        the real one (or, with `broken_guard`, a copy with its guard import broken), with no `-p`
        flag, so only that root's own `conftest.py` can put the guard in force. Nothing is written
        under the real `core/`. Returns the run's result and the path its junit file is written
        to; a run whose conftest cannot import the guard stops before any probe test runs, so
        none of the probe's connects is made and it may write no junit file."""
        mirror_root = _suite_root_mirror(tmp_path, suite_root, broken_guard=broken_guard)
        probe_dir = mirror_root / "_pytest_guardrails_network_probe"
        probe_dir.mkdir()
        junit = tmp_path / f"junit_{suite_root}_{'broken' if broken_guard else 'real'}.xml"
        probe_file = probe_dir / "test_probe.py"
        probe_file.write_text(self._CONNECT_PROBE)
        result = subprocess.run(
            [sys.executable, "-m", "pytest", str(probe_file), "-p", "no:cacheprovider", "-q",
             "-n", "0", "--junitxml", str(junit)],
            capture_output=True, text=True, cwd=mirror_root,
            env={"PATH": os.environ.get("PATH", ""), "HOME": str(tmp_path),
                 "PYTHONDONTWRITEBYTECODE": "1"},
        )
        return result, junit

    def test_a_connect_to_an_address_off_this_machine_is_refused(self, tmp_path):
        # PYTHONDONTWRITEBYTECODE: the run imports the guard from the real core/tools/.
        result = _run_pytest(tmp_path, self._CONNECT_PROBE, {"PYTHONDONTWRITEBYTECODE": "1"})

        assert result.returncode == 1, result.stdout[-2000:]
        self._assert_each_refused(tmp_path / "junit.xml", self._CONNECT_PROBE_HOSTS, "-p run")
        for suite_root in ("tools", "launchers"):
            root_result, junit = self._run_connect_probe_under_root(suite_root, tmp_path)
            assert junit.exists(), root_result.stdout[-2000:] + root_result.stderr[-2000:]
            self._assert_each_refused(
                junit, self._CONNECT_PROBE_HOSTS, f"collected under core/{suite_root}/"
            )

    @pytest.mark.parametrize("suite_root", ["tools", "launchers"])
    def test_a_root_whose_guard_import_is_broken_leaves_the_connect_probe_unguarded(
        self, suite_root, tmp_path
    ):
        """The effect proof above can fail: under a copy of the root whose `conftest.py` imports a
        missing module in place of `testing.pytest_guardrails`, the run stops on that import and
        the probe is not refused."""
        result, junit = self._run_connect_probe_under_root(suite_root, tmp_path, broken_guard=True)

        output = result.stdout + result.stderr
        assert _MISSING_GUARD_MODULE_ERROR in output, (
            f"{suite_root}: the run did not stop on the broken guard import:\n{output[-2000:]}"
        )
        refused = [] if not junit.exists() else [
            name for name, message in self._failure_messages(junit).items()
            if message is not None and "real network connection" in message
        ]
        assert refused == [], f"{suite_root}: a broken conftest import still refused {refused}"

    def test_a_name_lookup_off_this_machine_is_refused(self, tmp_path):
        own_host_name = socket.gethostname()
        result = _run_pytest(
            tmp_path,
            "import socket\n"
            "import urllib.request\n"
            "\n"
            "def test_lookup_of_a_reserved_name():\n"
            "    socket.getaddrinfo('host.invalid', 80)\n"
            "\n"
            "def test_lookup_of_a_name_under_localhost():\n"
            "    socket.getaddrinfo('foo.localhost', 80)\n"
            "\n"
            "def test_lookup_of_this_machines_own_name():\n"
            "    socket.getaddrinfo(socket.gethostname(), 80)\n"
            "\n"
            "def test_lookup_of_an_ip_literal():\n"
            "    socket.getaddrinfo('192.0.2.1', 80)\n"
            "\n"
            "def test_lookup_with_the_host_as_a_keyword():\n"
            "    socket.getaddrinfo(host='host.invalid', port=80)\n"
            "\n"
            "def test_lookup_of_a_name_given_as_bytes():\n"
            "    socket.getaddrinfo(b'host.invalid', 80)\n"
            "\n"
            "def test_lookup_of_a_loopback_address_spelled_short():\n"
            "    socket.getaddrinfo('127.1', 80)\n"
            "\n"
            "def test_urlopen():\n"
            "    urllib.request.urlopen('http://host.invalid/', timeout=3)\n",
            {},
        )

        assert result.returncode == 1, result.stdout[-2000:]
        self._assert_each_refused(
            tmp_path / "junit.xml",
            {
                "test_lookup_of_a_reserved_name": "host.invalid",
                "test_lookup_of_a_name_under_localhost": "foo.localhost",
                "test_lookup_of_this_machines_own_name": own_host_name,
                "test_lookup_of_an_ip_literal": "192.0.2.1",
                "test_lookup_with_the_host_as_a_keyword": "host.invalid",
                # Decoded, as the message's text states: `host.invalid` alone would also be found
                # inside the bytes spelling `b'host.invalid'`.
                "test_lookup_of_a_name_given_as_bytes": "look up host.invalid.",
                "test_lookup_of_a_loopback_address_spelled_short": "127.1",
                "test_urlopen": "host.invalid",
            },
            "-p run",
        )

    def test_loopback_and_a_unix_socket_are_not_refused(self, tmp_path):
        result = _run_pytest(tmp_path, self._BOUNDARY_PROBE, {})

        assert result.returncode == 0, result.stdout[-2000:]
        assert "4 passed" in result.stdout, result.stdout[-2000:]


_GUARD_8_MESSAGES = {
    "connection": pg._CONNECTION_REFUSED,
    "lookup": pg._LOOKUP_REFUSED,
}


class TestGuardEightMessagesAdviceHoldsInBothTiers:
    """In a unit test guard 9 decides a connection to `127.0.0.1`, so a guard-8 message may not
    advise a server the test starts there, nor a Unix socket."""

    @pytest.mark.parametrize("message", _GUARD_8_MESSAGES.values(), ids=_GUARD_8_MESSAGES)
    def test_neither_guard_eight_message_advises_a_server_on_127_0_0_1(self, message):
        assert "starts itself on 127.0.0.1" not in message
        assert "on 127.0.0.1 or on a Unix socket" not in message

    @pytest.mark.parametrize("message", _GUARD_8_MESSAGES.values(), ids=_GUARD_8_MESSAGES)
    def test_each_guard_eight_message_names_its_host_and_ends_with_the_closing_sentence(
        self, message
    ):
        formatted = message.format(host="203.0.113.7")

        assert "203.0.113.7" in formatted
        assert formatted.endswith("No setting, option or marker turns guard 8 off.")


class TestNoAmbientGitConfig:
    """A session whose own `core.hooksPath` is injected via `GIT_CONFIG_COUNT` +
    `GIT_CONFIG_KEY_N`/`GIT_CONFIG_VALUE_N` (rather than a repo-local `.git/config`) leaks that
    override into every `git` subprocess a test spawns — including a throwaway fixture repo's own
    commit, which this repo's real `commit-msg` hook then refuses for trailers no fixture message
    carries. Measured 2026-09-23: under such a session, `pytest core/tools/` reported 234 failed;
    with the ambient variables cleared, 3762 passed, 1 skipped."""

    def test_a_test_sees_no_inherited_git_config_override(self, tmp_path):
        result = _run_pytest(
            tmp_path,
            "import os\n"
            "def test_clean():\n"
            "    assert [k for k in os.environ\n"
            "            if k == 'GIT_CONFIG_COUNT'\n"
            "            or k.startswith(('GIT_CONFIG_KEY_', 'GIT_CONFIG_VALUE_'))] == []\n",
            {
                "GIT_CONFIG_COUNT": "1",
                "GIT_CONFIG_KEY_0": "core.hooksPath",
                "GIT_CONFIG_VALUE_0": "/nonexistent",
            },
        )
        assert result.returncode == 0, result.stdout[-2000:]

    def test_a_test_that_sets_its_own_git_config_override_keeps_it(self, tmp_path):
        result = _run_pytest(
            tmp_path,
            "import os\n"
            "def test_sets(monkeypatch):\n"
            "    monkeypatch.setenv('GIT_CONFIG_COUNT', '1')\n"
            "    assert os.environ['GIT_CONFIG_COUNT'] == '1'\n",
            {},
        )
        assert result.returncode == 0, result.stdout[-2000:]

    def test_a_fixture_commit_is_not_refused_by_an_injected_hookspath(self, tmp_path):
        # Reproduces the observed failure directly: a throwaway fixture repo's own seed commit,
        # made under a session whose core.hooksPath is injected via GIT_CONFIG_* rather than
        # repo-local config, must not be refused by the real hook that path points at — the
        # fixture message carries none of the trailers that hook requires.
        real_hooks = tmp_path / "real_hooks"
        real_hooks.mkdir()
        hook = real_hooks / "commit-msg"
        hook.write_text("#!/bin/sh\nexit 1\n")
        hook.chmod(0o755)
        result = _run_pytest(
            tmp_path,
            "import subprocess\n"
            "def _git(repo, *args):\n"
            "    return subprocess.run(\n"
            "        ['git', '-C', str(repo), *args], capture_output=True, text=True\n"
            "    )\n"
            "def test_fixture_commit_lands(tmp_path):\n"
            "    repo = tmp_path / 'throwaway'\n"
            "    repo.mkdir()\n"
            "    _git(repo, 'init', '-q')\n"
            "    _git(repo, 'config', 'user.name', 'Test')\n"
            "    _git(repo, 'config', 'user.email', 'test@example.com')\n"
            "    _git(repo, 'config', 'commit.gpgsign', 'false')\n"
            "    (repo / 'seed.txt').write_text('seed\\n')\n"
            "    _git(repo, 'add', 'seed.txt')\n"
            "    result = _git(repo, 'commit', '-q', '-m', 'seed')\n"
            "    assert result.returncode == 0, result.stderr\n",
            {
                "GIT_CONFIG_COUNT": "1",
                "GIT_CONFIG_KEY_0": "core.hooksPath",
                "GIT_CONFIG_VALUE_0": str(real_hooks),
            },
        )
        assert result.returncode == 0, result.stdout[-4000:]


class TestEachSuiteRootLoadsTheGuardByEffect:
    """Proof by effect, not by text: a probe file collected *under the real root* — so its real
    `conftest.py` is on the ancestry pytest walks — runs with the fixture and the hook active,
    with no `-p testing.pytest_guardrails` anywhere on its command line. A conftest whose import is
    present but broken, or commented out, fails this; a text grep on the conftest would not
    have."""

    @staticmethod
    def _run_wiring_probe(suite_root: str, tmp_path: Path, *, broken_guard: bool):
        """Run the wiring probe under a mirror of `core/<suite_root>/`, writing nothing under the
        real `core/`. Returns the run's result and its junit file."""
        mirror_root = _suite_root_mirror(tmp_path, suite_root, broken_guard=broken_guard)
        probe_dir = mirror_root / "_pytest_guardrails_wiring_probe"
        probe_dir.mkdir()
        probe_file = probe_dir / "test_probe.py"
        probe_file.write_text(
            "import os\n"
            "def test_ambient_telemetry_is_cleared():\n"
            "    assert [k for k in os.environ\n"
            "            if k.startswith(('OTEL_', 'CLAUDE_CODE_ENABLE_TELEMETRY'))] == []\n"
            "    assert 'KENSAIAPP_AGENT_PROVIDER' not in os.environ\n"
            f"    assert os.environ['HOME'] != {str(tmp_path)!r}\n"  # test-isolation: allowed — the guard's own subject
            "\n"
            "def test_a_secret_is_redacted(monkeypatch):\n"
            f"    monkeypatch.setenv('WIRING_PROBE_TOKEN', '{_FAKE}')\n"
            f"    assert '{_FAKE}' == 'not it'\n"
        )
        env = {
            "PATH": os.environ.get("PATH", ""),
            "HOME": str(tmp_path),
            "PYTHONDONTWRITEBYTECODE": "1",
            "CLAUDE_CODE_ENABLE_TELEMETRY": "1",
            "OTEL_LOGS_EXPORTER": "otlp",
            "KENSAIAPP_AGENT_PROVIDER": "claude",
        }
        junit = tmp_path / f"junit_{suite_root}_{'broken' if broken_guard else 'real'}.xml"
        result = subprocess.run(
            [sys.executable, "-m", "pytest", str(probe_file), "-p", "no:cacheprovider", "-q",
             "--junitxml", str(junit)],
            capture_output=True, text=True, env=env, cwd=mirror_root,
        )
        return result, junit

    @pytest.mark.parametrize("suite_root", ["tools", "launchers"])
    def test_a_test_collected_under_the_root_runs_with_the_guard_active(self, suite_root, tmp_path):
        result, junit = self._run_wiring_probe(suite_root, tmp_path, broken_guard=False)

        output = result.stdout + result.stderr
        assert "1 failed, 1 passed" in output, (
            "expected exactly one clean pass (ambient telemetry) and one redacted failure "
            f"(the secret assertion) — got:\n{output}"
        )
        assert _FAKE not in output, f"{suite_root}/conftest.py did not load the guard"
        # The guard is three hooks and a fixture; the junit redaction is the one the terminal
        # assertions above cannot see, so a conftest that dropped it would otherwise pass.
        assert _FAKE not in junit.read_text(), (
            f"{suite_root}/conftest.py did not load the junit hook"
        )

    @pytest.mark.parametrize("suite_root", ["tools", "launchers"])
    def test_a_root_whose_guard_import_is_broken_leaves_the_wiring_probe_unguarded(
        self, suite_root, tmp_path
    ):
        """The effect proof above can fail: under a copy of the root whose `conftest.py` imports a
        missing module in place of `testing.pytest_guardrails`, the run stops on that import, so the
        probe does not run guarded and the run does not end on one clean pass and one redacted
        failure."""
        result, _junit = self._run_wiring_probe(suite_root, tmp_path, broken_guard=True)

        output = result.stdout + result.stderr
        assert _MISSING_GUARD_MODULE_ERROR in output, (
            f"{suite_root}: the run did not stop on the broken guard import:\n{output[-2000:]}"
        )
        assert "1 failed, 1 passed" not in output, (
            f"{suite_root}: the wiring probe still ran guarded with a broken conftest import"
        )


# --- guard 9, the unit-tier sandbox, and the module's place in the tree -------------------------

_CONNECT_EVENT = "socket.connect"


def test_no_plain_guard_module_is_importable_and_the_old_file_is_gone():
    assert importlib.util.find_spec("pytest_guardrails") is None
    assert not (_TOOLS / "pytest_guardrails.py").exists()


# --- the unit tier -------------------------------------------------------------------------------


@pytest.mark.parametrize(
    "test_file",
    [
        "/checkout/core/mcp/tests/unit/test_p.py",
        "/checkout/core/tools/tests/unit/deep/test_p.py",
        "/checkout/core/tools/kensai/tests/unit/test_p.py",
        "/checkout/core/launchers/tests/unit/test_p.py",
    ],
)
def test_a_file_under_tests_unit_of_a_root_is_in_the_unit_tier(test_file):
    assert pg.in_unit_tier(Path(test_file)) is True


@pytest.mark.parametrize(
    "test_file",
    [
        "/checkout/core/tools/tests/unitx/test_p.py",
        "/checkout/core/tools/unit/test_p.py",
        "/checkout/core/tools/tests/e2e/test_p.py",
        "/checkout/core/tools/tests/deep/unit/test_p.py",
        "/checkout/core/tools/tests/unit.py",
        "/scratch/tests/unit/clone/core/tools/test_p.py",
        "/checkout/core/tools/tests/unit/mirror/core/tools/test_p.py",
        "/checkout/product/tests/unit/test_p.py",
        "/checkout/other/tools/tests/unit/test_p.py",
    ],
)
def test_any_other_file_is_outside_the_unit_tier(test_file):
    assert pg.in_unit_tier(Path(test_file)) is False


# --- what is refused -----------------------------------------------------------------------------


def _socket_of(family: socket.AddressFamily) -> socket.socket:
    """A checked mock standing for a socket of `family`, so no real socket is made."""
    double = create_autospec(socket.socket, spec_set=True, instance=True)
    double.family = family
    return double


def _connect_arguments(host: object, family: socket.AddressFamily = socket.AF_INET) -> tuple:
    """The arguments of the `socket.connect` audit event: the socket, then the address."""
    return (_socket_of(family), (host, 8080))


@pytest.mark.parametrize(
    "event, call",
    [
        ("subprocess.Popen", "subprocess.Popen"),
        ("os.fork", "os.fork"),
        ("os.posix_spawn", "os.posix_spawn"),
        ("os.system", "os.system"),
        ("time.sleep", "time.sleep"),
        (_CONNECT_EVENT, "socket.socket.connect"),
    ],
)
def test_each_refused_event_names_its_call(event, call):
    arguments = _connect_arguments("127.0.0.1") if event == _CONNECT_EVENT else ()

    assert pg.refused_call(event, arguments) == call


@pytest.mark.parametrize("family", [socket.AF_INET, socket.AF_INET6])
@pytest.mark.parametrize(
    "host",
    [
        "127.0.0.1",
        "localhost",
        "LOCALHOST.",
        "::1",
        "::ffff:127.0.0.1",
        "0.0.0.0",
        "::",
        "",
        b"127.0.0.1",
    ],
)
def test_a_connect_to_a_host_on_this_machine_is_refused(host, family):
    arguments = _connect_arguments(host, family)

    assert pg.refused_call(_CONNECT_EVENT, arguments) == "socket.socket.connect"


@pytest.mark.parametrize(
    "family, address",
    [
        (socket.AF_INET, ("192.0.2.1", 80)),
        (socket.AF_UNIX, ("127.0.0.1", 80)),
        (socket.AF_INET, "/run/probe.sock"),
        (socket.AF_INET, ()),
        (socket.AF_INET, (None, 80)),
        (socket.AF_INET, (2130706433, 80)),
    ],
)
def test_other_connects_are_not_judged(family, address):
    assert pg.refused_call(_CONNECT_EVENT, (_socket_of(family), address)) is None


@pytest.mark.parametrize("event", ["open", "os.exec", "os.forkpty"])
def test_other_events_are_not_judged(event):
    assert pg.refused_call(event, ()) is None


_WAY_OUT = "No marker, option, setting, environment variable or list of tests turns guard 9 off."
_PROCESS_MESSAGE = (
    "This unit test tried to start a real process, and the call reached `{call}`. Guard 9 of the "
    "test guardrails, the unit-tier sandbox, refused the call before the process started. A unit "
    "test may not start a real process. Hand the code under test a `ProcessRunner` through its "
    "constructor, as a fake or a checked mock. `ProcessRunner` is in "
    "`core/tools/kensai/ports/process_runner.py`. A test that needs a real process belongs in "
    f"`tests/integration/` or `tests/e2e/`, not in `tests/unit/`. {_WAY_OUT}"
)
_SLEEP_MESSAGE = (
    "This unit test tried to wait on the real clock, and the call reached `time.sleep`. Guard 9 "
    "of the test guardrails, the unit-tier sandbox, refused the call before the wait began. A "
    "unit test may not wait on the real clock. Hand the code under test a `Clock` through its "
    "constructor, as a fake or a checked mock. `Clock` is in `core/tools/kensai/ports/clock.py`. "
    "A test that needs to wait in real time belongs in `tests/integration/` or `tests/e2e/`, not "
    f"in `tests/unit/`. {_WAY_OUT}"
)
_CONNECT_MESSAGE = (
    "This unit test tried to open a connection to {host} on this machine, and the call reached "
    "`socket.socket.connect`. Guard 9 of the test guardrails, the unit-tier sandbox, refused the "
    "call before the connection was made. A unit test may not open a network connection, even one "
    "that stays on this machine. Hand the code under test an `Http` through its constructor, as a "
    "fake or a checked mock. `Http` is in `core/tools/kensai/ports/http.py`. A test that needs a "
    "real connection belongs in `tests/integration/` or `tests/e2e/`, not in `tests/unit/`. "
    f"{_WAY_OUT}"
)


@pytest.mark.parametrize(
    "call, message",
    [
        ("subprocess.Popen", _PROCESS_MESSAGE.format(call="subprocess.Popen")),
        ("os.fork", _PROCESS_MESSAGE.format(call="os.fork")),
        ("os.posix_spawn", _PROCESS_MESSAGE.format(call="os.posix_spawn")),
        ("os.system", _PROCESS_MESSAGE.format(call="os.system")),
        ("time.sleep", _SLEEP_MESSAGE),
    ],
)
def test_each_message_names_the_call_and_its_port(call, message):
    assert pg.refusal_message(call, ()) == message


@pytest.mark.parametrize("host, read_as", [("localhost", "localhost"), (b"::1", "::1")])
def test_the_connect_message_names_the_host_and_the_http_port(host, read_as):
    message = pg.refusal_message("socket.socket.connect", _connect_arguments(host))

    assert message == _CONNECT_MESSAGE.format(host=read_as)


def test_the_refusal_is_not_an_error_code_under_test_catches():
    assert issubclass(pg.RealResourceInUnitTest, pytest.fail.Exception)
    assert not issubclass(pg.RealResourceInUnitTest, Exception)
    assert not issubclass(pg.RealResourceInUnitTest, OSError)
    assert not issubclass(pg.RealResourceInUnitTest, subprocess.SubprocessError)


def test_the_refusal_str_is_its_one_message():
    assert str(pg.RealResourceInUnitTest("a message")) == "a message"


# --- the state of one window ---------------------------------------------------------------------

_OPENER, _CHILD, _GRANDCHILD, _STRANGER, _STRANGERS_CHILD, _NEXT_OPENER = range(1, 7)


def _running_identities() -> frozenset[int]:
    """The shape of the sandbox's second collaborator: the identities of the threads running now."""
    raise NotImplementedError


class _Threads:
    """A sandbox over a checked identity source and a checked source of the running threads, and
    the switch for which thread is running."""

    def __init__(self) -> None:
        self._identity = create_autospec(threading.get_ident, spec_set=True)
        self._running = create_autospec(_running_identities, spec_set=True)
        self._running.return_value = frozenset()
        self.sandbox = pg.UnitTierSandbox(self._identity, self._running)
        self.run_as(_OPENER)

    def run_as(self, thread: int) -> None:
        self._identity.return_value = thread

    def running(self, *threads: int) -> None:
        """The threads the system says are running at the next raw start."""
        self._running.return_value = frozenset(threads)

    def refusal(self, event: str = "time.sleep", arguments: tuple = ()) -> str | None:
        return self.sandbox.refusal(event, arguments)

    def is_held_inside(self, thread: int, target: Callable[[], object]) -> bool:
        """Runs `target`, an adopted one or not, as `thread`, and says whether the sandbox held
        that thread while it ran."""
        seen = []

        def observed() -> None:
            seen.append(self.sandbox.holds_current_thread())

        self.run_as(thread)
        target(observed)
        return seen == [True]


def _call(observed: Callable[[], None]) -> None:
    """A thread's target: it runs what it is handed."""
    observed()


def test_the_state_holds_the_opening_thread_and_the_threads_it_adopts():
    threads = _Threads()
    assert not threads.sandbox.holds_current_thread()

    threads.sandbox.open()
    assert threads.sandbox.holds_current_thread()

    child = threads.sandbox.adopt(_call)
    threads.run_as(_CHILD)
    assert not threads.sandbox.holds_current_thread()
    assert threads.is_held_inside(_CHILD, child)

    threads.run_as(_STRANGER)
    assert not threads.sandbox.holds_current_thread()
    strangers_child = threads.sandbox.adopt(_call)
    assert not threads.is_held_inside(_STRANGERS_CHILD, strangers_child)
    assert not threads.is_held_inside(_CHILD, _call)


def test_a_thread_an_adopted_thread_starts_is_held_too():
    threads = _Threads()
    threads.sandbox.open()
    held = []

    def child_target() -> None:
        grandchild = threads.sandbox.adopt(_call)
        held.append(threads.is_held_inside(_GRANDCHILD, grandchild))

    child = threads.sandbox.adopt(child_target)
    threads.run_as(_CHILD)
    child()

    assert held == [True]


def test_an_adopted_target_keeps_its_arguments_and_its_result():
    threads = _Threads()
    threads.sandbox.open()

    child = threads.sandbox.adopt(lambda first, *, second: (first, second))
    threads.run_as(_CHILD)

    assert child(1, second=2) == (1, 2)


def test_a_marked_threads_connect_passes_and_only_while_marked():
    threads = _Threads()
    threads.sandbox.open()
    connect = _connect_arguments("127.0.0.1")
    seen = {}

    def child_target() -> None:
        threads.run_as(_OPENER)
        with threads.sandbox.connect_ex_mark():
            seen["marked"] = threads.refusal(_CONNECT_EVENT, connect)
            seen["marked, another call"] = threads.refusal()
            threads.run_as(_CHILD)
            seen["another thread"] = threads.refusal(_CONNECT_EVENT, connect)
            threads.run_as(_OPENER)
        seen["after"] = threads.refusal(_CONNECT_EVENT, connect)

    child = threads.sandbox.adopt(child_target)
    threads.run_as(_CHILD)
    child()

    refused = _CONNECT_MESSAGE.format(host="127.0.0.1")
    assert seen == {
        "marked": None,
        "marked, another call": _SLEEP_MESSAGE,
        "another thread": refused,
        "after": refused,
    }


def test_the_mark_is_cleared_when_the_marked_call_raises():
    threads = _Threads()
    threads.sandbox.open()

    with pytest.raises(OSError), threads.sandbox.connect_ex_mark():
        raise OSError("the marked call failed")

    assert threads.refusal(_CONNECT_EVENT, _connect_arguments("::1")) is not None


def test_a_refusal_on_another_thread_is_recorded():
    threads = _Threads()
    threads.sandbox.open()
    assert threads.refusal() == _SLEEP_MESSAGE

    def child_target() -> None:
        threads.refusal("open")
        threads.refusal("os.fork")
        threads.refusal()

    child = threads.sandbox.adopt(child_target)
    threads.run_as(_CHILD)
    child()

    threads.run_as(_STRANGER)
    assert threads.refusal() is None

    threads.run_as(_OPENER)
    assert threads.sandbox.close() == (
        _PROCESS_MESSAGE.format(call="os.fork"),
        _SLEEP_MESSAGE,
    )


@pytest.mark.parametrize("failure", [None, RuntimeError("the target failed")])
def test_a_finished_thread_is_released(failure):
    threads = _Threads()
    threads.sandbox.open()

    def child_target() -> None:
        if failure is not None:
            raise failure

    child = threads.sandbox.adopt(child_target)
    threads.run_as(_CHILD)
    if failure is None:
        child()
    else:
        with pytest.raises(RuntimeError):
            child()

    assert not threads.sandbox.holds_current_thread()
    assert threads.refusal() is None


def test_closing_drops_every_thread_and_every_record():
    threads = _Threads()
    threads.sandbox.open()
    started_late = threads.sandbox.adopt(_call)
    held_after_closing = []

    def child_target() -> None:
        threads.refusal()
        threads.run_as(_OPENER)
        assert threads.sandbox.close() == (_SLEEP_MESSAGE,)
        threads.run_as(_CHILD)
        held_after_closing.append(threads.sandbox.holds_current_thread())

    child = threads.sandbox.adopt(child_target)
    threads.run_as(_CHILD)
    child()

    assert held_after_closing == [False]
    threads.run_as(_OPENER)
    assert not threads.sandbox.holds_current_thread()
    assert threads.sandbox.close() == ()
    dropped_child = threads.sandbox.adopt(_call)

    threads.run_as(_NEXT_OPENER)
    threads.sandbox.open()
    assert not threads.is_held_inside(_CHILD, started_late)
    assert not threads.is_held_inside(_GRANDCHILD, dropped_child)
    threads.run_as(_NEXT_OPENER)
    assert threads.sandbox.close() == ()


def test_a_thread_missing_from_a_raw_starts_snapshot_is_held_at_its_first_refused_event():
    threads = _Threads()
    threads.sandbox.open()
    threads.running(_OPENER)

    threads.sandbox.thread_starting(_call)
    threads.run_as(_STRANGER)
    assert threads.refusal() == _SLEEP_MESSAGE

    threads.run_as(_OPENER)
    assert threads.sandbox.close() == (_SLEEP_MESSAGE,)


def test_a_thread_running_at_a_raw_start_is_not_held():
    threads = _Threads()
    threads.sandbox.open()
    threads.running(_OPENER, _STRANGER)

    threads.sandbox.thread_starting(_call)
    threads.run_as(_STRANGER)

    assert threads.refusal() is None
    assert not threads.sandbox.holds_current_thread()


def test_a_start_from_an_unheld_thread_claims_nothing():
    threads = _Threads()
    threads.sandbox.open()
    threads.running(_OPENER, _STRANGER)

    threads.run_as(_STRANGER)
    threads.sandbox.thread_starting(_call)
    threads.run_as(_CHILD)

    assert threads.refusal() is None
    assert not threads.sandbox.holds_current_thread()


def test_a_start_whose_target_adopt_made_records_nothing():
    threads = _Threads()
    threads.sandbox.open()
    threads.running(_OPENER)
    adopted = threads.sandbox.adopt(_call)

    threads.sandbox.thread_starting(adopted)
    threads.run_as(_STRANGER)

    assert threads.refusal() is None


def test_across_two_raw_starts_a_thread_missing_from_either_snapshot_is_claimable():
    threads = _Threads()
    threads.sandbox.open()

    threads.running(_OPENER, _CHILD, _GRANDCHILD)
    threads.sandbox.thread_starting(_call)
    threads.running(_OPENER, _STRANGER, _GRANDCHILD)
    threads.sandbox.thread_starting(_call)

    threads.run_as(_CHILD)
    assert threads.refusal() == _SLEEP_MESSAGE
    threads.run_as(_STRANGER)
    assert threads.refusal() == _SLEEP_MESSAGE
    threads.run_as(_GRANDCHILD)
    assert threads.refusal() is None


def test_closing_drops_every_claim():
    threads = _Threads()
    threads.sandbox.open()
    threads.running(_OPENER)
    threads.sandbox.thread_starting(_call)
    threads.run_as(_STRANGER)
    assert threads.refusal() == _SLEEP_MESSAGE
    threads.run_as(_OPENER)
    threads.sandbox.close()

    threads.run_as(_STRANGER)
    assert threads.refusal() is None
    assert not threads.sandbox.holds_current_thread()

    threads.run_as(_NEXT_OPENER)
    threads.sandbox.open()
    threads.run_as(_STRANGER)
    assert threads.refusal() is None


class _UnhashableTarget:
    """A target that takes a weak reference and has no hash."""

    __hash__ = None


@pytest.mark.parametrize("target", [42, "text", (1, 2), _UnhashableTarget()])
def test_a_start_target_that_holds_no_weak_reference_records_a_start_and_raises_nothing(target):
    threads = _Threads()
    threads.sandbox.open()
    threads.running(_OPENER)

    threads.sandbox.thread_starting(target)
    threads.run_as(_STRANGER)

    assert threads.refusal() == _SLEEP_MESSAGE


@pytest.mark.parametrize("event", ["_thread.start_new_thread", "_thread.start_joinable_thread"])
def test_the_audit_hook_passes_the_thread_starts_and_raises_nothing(event):
    sandbox = create_autospec(pg.UnitTierSandbox, spec_set=True, instance=True)
    target = object()

    result = pg._refusing_hook(sandbox)(event, (target, (), {}))

    assert result is None
    sandbox.thread_starting.assert_called_once_with(target)


# --- the test's own listeners ---------------------------------------------------------------------

_PORT = 8080  # the port of every connect `_connect_arguments` builds


def _listener(
    port: int = _PORT,
    host: str = "127.0.0.1",
    family: socket.AddressFamily = socket.AF_INET,
    is_open: bool = True,
) -> socket.socket:
    """A checked mock standing for a socket that listens at `host` and `port`."""
    double = _socket_of(family)
    double.fileno.return_value = 7 if is_open else -1
    name = (host, port) if family == socket.AF_INET else (host, port, 0, 0)
    double.getsockname.return_value = name
    return double


def _own(threads: _Threads, listener: socket.socket) -> None:
    """The held thread binds `listener`, then puts it into listening."""
    threads.sandbox.binding(listener)
    threads.sandbox.listening(listener)


def _noted_connect_ex(
    threads: _Threads, host: object = "127.0.0.1", family: socket.AddressFamily = socket.AF_INET
) -> str | None:
    """What the sandbox says of a `connect_ex` to `host` made on the held thread."""
    with threads.sandbox.connect_ex_note():
        return threads.refusal(_CONNECT_EVENT, _connect_arguments(host, family))


def test_a_noted_connect_ex_to_an_own_listener_passes():
    threads = _Threads()
    threads.sandbox.open()
    listener = _listener()
    _own(threads, listener)

    assert _noted_connect_ex(threads) is None


@pytest.mark.parametrize(
    "case, host, family",
    [
        ("bound outside the window", "127.0.0.1", socket.AF_INET),
        ("bound but never listened", "127.0.0.1", socket.AF_INET),
        ("closed", "127.0.0.1", socket.AF_INET),
        ("listening on another port", "127.0.0.1", socket.AF_INET),
        ("bound on 127.0.0.2", "127.0.0.1", socket.AF_INET),
        ("AF_INET6 on ::1", "::1", socket.AF_INET6),
        ("the address is written localhost", "localhost", socket.AF_INET),
        ("the connecting socket is AF_INET6", "127.0.0.1", socket.AF_INET6),
    ],
)
def test_a_noted_connect_ex_is_refused_unless_the_listener_is_own(case, host, family):
    threads = _Threads()
    if case == "bound outside the window":
        listener = _listener()
        threads.sandbox.binding(listener)
        threads.sandbox.open()
        threads.sandbox.listening(listener)
    else:
        threads.sandbox.open()
        listener = {
            "bound but never listened": _listener(),
            "closed": _listener(is_open=False),
            "listening on another port": _listener(port=_PORT + 1),
            "bound on 127.0.0.2": _listener(host="127.0.0.2"),
            "AF_INET6 on ::1": _listener(host="::1", family=socket.AF_INET6),
            "the address is written localhost": _listener(),
            "the connecting socket is AF_INET6": _listener(),
        }[case]
        threads.sandbox.binding(listener)
        if case != "bound but never listened":
            threads.sandbox.listening(listener)

    assert _noted_connect_ex(threads, host, family) == _CONNECT_MESSAGE.format(host=host)


def test_a_plain_connect_to_an_own_listener_is_refused():
    threads = _Threads()
    threads.sandbox.open()
    listener = _listener()
    _own(threads, listener)

    assert threads.refusal(_CONNECT_EVENT, _connect_arguments("127.0.0.1")) == (
        _CONNECT_MESSAGE.format(host="127.0.0.1")
    )


def test_the_base_mark_still_passes_any_loopback_connect_ex():
    threads = _Threads()
    threads.sandbox.open()

    with threads.sandbox.connect_ex_mark():
        passed = threads.refusal(_CONNECT_EVENT, _connect_arguments("::1", socket.AF_INET6))

    assert passed is None


def test_the_note_is_cleared_when_the_noted_call_raises():
    threads = _Threads()
    threads.sandbox.open()
    listener = _listener()
    _own(threads, listener)

    with pytest.raises(OSError), threads.sandbox.connect_ex_note():
        raise OSError("the noted call failed")

    assert threads.refusal(_CONNECT_EVENT, _connect_arguments("127.0.0.1")) is not None


def test_binding_and_listening_on_an_unheld_thread_record_nothing():
    threads = _Threads()
    threads.sandbox.open()
    listener = _listener()

    threads.run_as(_STRANGER)
    _own(threads, listener)
    threads.run_as(_OPENER)

    assert _noted_connect_ex(threads) == _CONNECT_MESSAGE.format(host="127.0.0.1")


def test_listening_on_a_socket_never_bound_in_the_window_records_nothing():
    threads = _Threads()
    threads.sandbox.open()
    listener = _listener()

    threads.sandbox.listening(listener)

    assert _noted_connect_ex(threads) == _CONNECT_MESSAGE.format(host="127.0.0.1")


def test_closing_drops_the_listeners_and_the_notes():
    threads = _Threads()
    threads.sandbox.open()
    listener = _listener()
    _own(threads, listener)
    with threads.sandbox.connect_ex_note():
        threads.sandbox.close()
    threads.sandbox.open()

    assert _noted_connect_ex(threads) == _CONNECT_MESSAGE.format(host="127.0.0.1")


def test_the_audit_hook_passes_a_bind_and_raises_nothing():
    sandbox = create_autospec(pg.UnitTierSandbox, spec_set=True, instance=True)
    binding_socket = _listener()

    result = pg._refusing_hook(sandbox)("socket.bind", (binding_socket, ("127.0.0.1", 0)))

    assert result is None
    sandbox.binding.assert_called_once_with(binding_socket)


# --- the sandbox through each root's real bootstrap ----------------------------------------------
#
# Each case is a real pytest run over probe files in a temporary mirror of a suite root, collected
# through that root's real `conftest.py`. Nothing is written inside the checkout.

_ROOTS = ("tools", "launchers", "mcp")
_UNIT = "tests/unit"
_OUTSIDE = "tests/plant"
# The folders outside the unit tier that the control case runs each root's calls in. `core/mcp/`
# files its other two tiers beside its unit tier.
_CONTROL_FOLDERS = [(root, _OUTSIDE) for root in _ROOTS] + [
    ("mcp", "tests/integration"),
    ("mcp", "tests/e2e"),
]
_SANDBOX_IMPORT_LINE = "    _no_real_resource_in_unit_test,\n"
# A settle, not a wait for something to happen: it comes before a read that proves a marker file
# was not written or a connection was not made.
_SETTLE_SECONDS = 0.5

_PROBE_HEADER = """\
import _thread
import os
import shlex
import socket
import subprocess
import sys
import threading
import time
from pathlib import Path
from time import sleep

import pytest

MARKERS = Path(os.environ["PROBE_MARKERS"])
V4 = int(os.environ["PROBE_PORT_V4"])
V6 = int(os.environ["PROBE_PORT_V6"])


def writer(name):
    # The command of a process that writes the marker file `name`.
    return [sys.executable, "-c", f"open({str(MARKERS / name)!r}, 'w').close()"]


def connect(host, port, family=socket.AF_INET):
    with socket.socket(family) as client:
        client.connect((host, port))
"""

_CALLS_PROBE = """
def test_popen():
    subprocess.Popen(writer("popen")).wait()

def test_run():
    subprocess.run(writer("run"), check=True)

def test_check_output():
    subprocess.check_output(writer("check_output"))

def test_os_popen():
    with os.popen(shlex.join(writer("os_popen"))) as pipe:
        pipe.read()

def test_fork():
    child = os.fork()
    if child == 0:
        (MARKERS / "fork").touch()
        os._exit(0)
    os.waitpid(child, 0)

def test_posix_spawn():
    command = writer("posix_spawn")
    os.waitpid(os.posix_spawn(command[0], command, dict(os.environ)), 0)

def test_system():
    assert os.system(shlex.join(writer("system"))) == 0

def test_system_true():
    assert os.system("true") == 0

def test_sleep():
    time.sleep(5)

def test_sleep_zero():
    time.sleep(0)

def test_sleep_bound_before_the_test():
    sleep(0)

@pytest.mark.integration
def test_sleep_marked():
    time.sleep(0)

class RecordsItsConversion:
    def __index__(self):
        (MARKERS / "converted").touch()
        return 0

def test_sleep_converts_nothing():
    time.sleep(RecordsItsConversion())
"""

_CONNECTS_PROBE = """
def test_connect_ipv4():
    connect("127.0.0.1", V4)

def test_connect_localhost():
    connect("localhost", V4)

def test_connect_ipv6():
    connect("::1", V6, socket.AF_INET6)

def test_connect_unspecified():
    connect("0.0.0.0", V4)

def test_create_connection():
    socket.create_connection(("127.0.0.1", V4)).close()
"""

_FIXTURES_PROBE = """
@pytest.fixture
def sleeps_in_setup():
    time.sleep(0)

@pytest.fixture
def sleeps_in_teardown():
    yield
    time.sleep(0)

def test_fixture_setup(sleeps_in_setup):
    pass

def test_fixture_teardown(sleeps_in_teardown):
    pass
"""

_MODULE_AUTOUSE_PROBE = """
@pytest.fixture(autouse=True)
def sleeps_before_every_test():
    time.sleep(0)

def test_under_a_module_autouse_fixture():
    pass
"""

_THREADS_PROBE = """
def run_thread(target, *args):
    thread = threading.Thread(target=target, args=args)
    thread.start()
    thread.join()

def test_thread_sleeping():
    run_thread(time.sleep, 5)

@pytest.fixture
def thread_running_a_process():
    run_thread(subprocess.run, writer("thread_run"))

def test_fixture_thread(thread_running_a_process):
    pass

def test_thread_of_a_thread():
    run_thread(run_thread, time.sleep, 0)

def run_raw_thread(start):
    done = threading.Event()

    def body():
        try:
            time.sleep(0)
        finally:
            done.set()

    start(body, ())
    done.wait()

def test_raw_thread():
    run_raw_thread(_thread.start_new_thread)

def test_raw_thread_by_its_old_name():
    run_raw_thread(_thread.start_new)

def test_raw_joinable_thread():
    _thread.start_joinable_thread(lambda: time.sleep(0)).join()

from _thread import start_joinable_thread as joinable_bound_before_the_test
from _thread import start_new_thread as start_bound_before_the_test

def test_raw_thread_bound_before_the_test():
    run_raw_thread(start_bound_before_the_test)

def test_raw_joinable_thread_bound_before_the_test():
    joinable_bound_before_the_test(lambda: time.sleep(0)).join()

class Starter:
    start = _thread.start_new_thread

def test_start_function_held_on_a_class_attribute():
    run_raw_thread(Starter.start)

class Holder:
    pass

HOLDER = Holder()
HOLDER.start = _thread.start_joinable_thread

def test_joinable_start_function_held_on_an_instance_attribute():
    HOLDER.start(lambda: time.sleep(0)).join()

def test_start_function_taken_by_getattr_inside_the_test():
    run_raw_thread(getattr(_thread, "start_new_thread"))
"""

_HANDLERS_PROBE = """
def test_a_handler_of_os_errors():
    try:
        subprocess.run(writer("os_error"))
    except OSError:
        pass

def test_a_handler_of_subprocess_errors():
    try:
        subprocess.run(writer("subprocess_error"))
    except subprocess.SubprocessError:
        pass
"""

_EXCEPTION_HANDLERS_PROBE = """
def test_a_handler_of_exception_around_a_process():
    try:
        subprocess.run(writer("exception_process"))
    except Exception:
        pass

def test_a_handler_of_exception_around_a_sleep():
    try:
        time.sleep(0)
    except Exception:
        pass

@pytest.fixture
def swallows_a_sleep_in_setup():
    try:
        time.sleep(0)
    except Exception:
        pass

def test_a_fixture_with_a_handler_of_exception(swallows_a_sleep_in_setup):
    pass

def run_quietly():
    try:
        subprocess.run(writer("exception_called_code"))
    except Exception:
        return None

def test_code_the_test_calls_with_a_handler_of_exception():
    run_quietly()
"""

_AFTER_UNDO_PROBE = """
def own_listener():
    server = socket.socket()
    server.bind(("127.0.0.1", 0))
    server.listen()
    return server

def test_connect_ex_to_the_tests_own_listener_after_undo(monkeypatch):
    with own_listener() as server:
        monkeypatch.undo()
        with socket.socket() as client:
            assert client.connect_ex(("127.0.0.1", server.getsockname()[1])) == 0

@pytest.fixture
def function_listener():
    with own_listener() as server:
        yield server

def test_connect_ex_to_a_function_fixtures_own_listener_after_undo(monkeypatch, function_listener):
    monkeypatch.undo()
    with socket.socket() as client:
        assert client.connect_ex(("127.0.0.1", function_listener.getsockname()[1])) == 0

def test_connect_after_undo_to_the_tests_own_listener(monkeypatch):
    with own_listener() as server:
        monkeypatch.undo()
        with socket.socket() as client:
            client.connect(("127.0.0.1", server.getsockname()[1]))

@pytest.fixture(scope="module")
def module_listener():
    with own_listener() as server:
        yield server

def test_connect_ex_to_a_module_fixtures_listener_after_undo(monkeypatch, module_listener):
    monkeypatch.undo()
    with socket.socket() as client:
        client.connect_ex(("127.0.0.1", module_listener.getsockname()[1]))

def test_sleep_after_undo(monkeypatch):
    monkeypatch.undo()
    time.sleep(0)
"""

_REPLACED_FIXTURE = """
@pytest.fixture
def _no_real_resource_in_unit_test():
    yield
"""

_REPLACED_BY_MODULE_PROBE = _REPLACED_FIXTURE + """
def test_a_module_replaces_the_sandbox_fixture():
    time.sleep(0)
"""

_REPLACED_BY_CLASS_PROBE = """
class TestReplacesItsFixture:
    @pytest.fixture
    def _no_real_resource_in_unit_test(self):
        yield

    def test_a_class_replaces_the_sandbox_fixture(self):
        time.sleep(0)
"""

_REPLACED_BY_CONFTEST = _REPLACED_FIXTURE

_REPLACED_BY_CONFTEST_PROBE = """
def test_a_conftest_replaces_the_sandbox_fixture():
    time.sleep(0)
"""

_REPLACED_BY_PARAMETRIZE_PROBE = """
@pytest.mark.parametrize("_no_real_resource_in_unit_test", [None])
def test_a_parametrize_argument_is_named_like_the_sandbox_fixture(_no_real_resource_in_unit_test):
    time.sleep(0)
"""

_REPLACED_AND_QUIET_PROBE = _REPLACED_FIXTURE + """
def test_a_replaced_fixture_and_nothing_refused_is_called():
    pass
"""

_NOT_REACHED_PROBE = """
def start_waiting_thread():
    # A thread that sleeps once it is released, and says whether the sleep returned.
    release, done, slept = threading.Event(), threading.Event(), []

    def body():
        release.wait()
        try:
            time.sleep(0)
            slept.append(True)
        finally:
            done.set()

    threading.Thread(target=body, daemon=True).start()
    return release, done, slept

@pytest.fixture(scope="module")
def module_thread():
    time.sleep(0)
    yield start_waiting_thread()
    time.sleep(0)

def test_a_module_fixtures_thread(module_thread):
    release, done, slept = module_thread
    release.set()
    done.wait()
    assert slept == [True]

LEFT_WAITING = []

def test_leaves_a_thread_waiting():
    LEFT_WAITING.append(start_waiting_thread())

def test_releases_the_thread_the_last_test_left():
    release, done, slept = LEFT_WAITING.pop()
    release.set()
    done.wait()
    assert slept == [True]
"""

_GUARD_8_PROBE = """
def test_remote_connect():
    connect("192.0.2.1", 80)

def test_remote_create_connection():
    socket.create_connection(("192.0.2.1", 80))

def test_remote_connect_ex():
    with socket.socket() as client:
        client.connect_ex(("192.0.2.1", 80))

def test_remote_lookup():
    socket.getaddrinfo("example.com", 80)

def test_connect_ex_to_this_machine():
    with socket.socket() as client:
        assert client.connect_ex(("127.0.0.1", V4)) == 0

def test_connect_after_connect_ex():
    with socket.socket() as first:
        assert first.connect_ex(("127.0.0.1", V4)) == 0
    connect("127.0.0.1", V4)
"""

_WINDOW_UNIT_PROBE = """
def test_a_unit_test_that_passes():
    pass

def test_a_unit_test_whose_thread_is_refused():
    thread = threading.Thread(target=time.sleep, args=(0,))
    thread.start()
    thread.join()
"""

_AFTER_THE_WINDOW_PROBE = """
def test_a_later_test_starts_its_process():
    subprocess.run(writer("after"), check=True)

def test_a_later_test_sleeps():
    time.sleep(0)

def test_a_later_test_connects():
    connect("127.0.0.1", V4)

def test_a_later_test_starts_a_thread():
    slept = []

    def body():
        time.sleep(0)
        slept.append(True)

    thread = threading.Thread(target=body)
    thread.start()
    thread.join()
    assert slept == [True]
"""

# Every probe whose tests the sandbox stops: refused inside the unit tier, passing outside it.
_REFUSED_PROBES = {
    "test_probe_calls.py": _CALLS_PROBE,
    "test_probe_connects.py": _CONNECTS_PROBE,
    "test_probe_fixtures.py": _FIXTURES_PROBE,
    "test_probe_module_autouse.py": _MODULE_AUTOUSE_PROBE,
    "test_probe_threads.py": _THREADS_PROBE,
    "test_probe_handlers.py": _HANDLERS_PROBE,
    "test_probe_exception_handlers.py": _EXCEPTION_HANDLERS_PROBE,
    "test_probe_after_undo.py": _AFTER_UNDO_PROBE,
    "test_probe_replaced_by_module.py": _REPLACED_BY_MODULE_PROBE,
    "test_probe_replaced_by_class.py": _REPLACED_BY_CLASS_PROBE,
    "replaced/conftest.py": _REPLACED_BY_CONFTEST,
    "replaced/test_probe_replaced_by_conftest.py": _REPLACED_BY_CONFTEST_PROBE,
    "test_probe_replaced_by_parametrize.py": _REPLACED_BY_PARAMETRIZE_PROBE,
    "test_probe_replaced_and_quiet.py": _REPLACED_AND_QUIET_PROBE,
}
_PROCESS_MARKERS = {"popen", "run", "check_output", "os_popen", "fork", "posix_spawn", "system"}
_ALL_MARKERS = _PROCESS_MARKERS | {
    "converted",
    "thread_run",
    "os_error",
    "subprocess_error",
    "exception_process",
    "exception_called_code",
}


def _refused_process(call: str = "subprocess.Popen") -> str:
    return _PROCESS_MESSAGE.format(call=call)


_REFUSED_CALLS = {
    "test_popen": _refused_process(),
    "test_run": _refused_process(),
    "test_check_output": _refused_process(),
    "test_os_popen": _refused_process(),
    "test_fork": _refused_process("os.fork"),
    "test_posix_spawn": _refused_process("os.posix_spawn"),
    "test_system": _refused_process("os.system"),
    "test_system_true": _refused_process("os.system"),
    "test_sleep": _SLEEP_MESSAGE,
    "test_sleep_zero": _SLEEP_MESSAGE,
    "test_sleep_bound_before_the_test": _SLEEP_MESSAGE,
    "test_sleep_marked": _SLEEP_MESSAGE,
    "test_sleep_converts_nothing": _SLEEP_MESSAGE,
}
_REFUSED_CONNECTS = {
    "test_connect_ipv4": _CONNECT_MESSAGE.format(host="127.0.0.1"),
    "test_connect_localhost": _CONNECT_MESSAGE.format(host="localhost"),
    "test_connect_ipv6": _CONNECT_MESSAGE.format(host="::1"),
    "test_connect_unspecified": _CONNECT_MESSAGE.format(host="0.0.0.0"),
    "test_create_connection": _CONNECT_MESSAGE.format(host="127.0.0.1"),
}
_REPLACED_MESSAGE = (
    "This unit test was given its own `_no_real_resource_in_unit_test`, a fixture or a "
    "`parametrize` argument of that name defined outside the sandbox, in place of the sandbox's "
    "fixture. Guard 9 of the test guardrails, the unit-tier sandbox, refused the test at its "
    "setup, before its body ran. A unit test may not replace the sandbox's fixture, because that "
    f"fixture is what holds the test to guard 9. Rename the fixture or the argument. {_WAY_OUT}"
)
_THREAD_PREFIX = "A thread this unit test started made a call that guard 9 refuses. "
_REFUSED_THREADS = {
    "test_thread_sleeping": _THREAD_PREFIX + _SLEEP_MESSAGE,
    "test_fixture_thread": _THREAD_PREFIX + _refused_process(),
    "test_thread_of_a_thread": _THREAD_PREFIX + _SLEEP_MESSAGE,
    "test_raw_thread": _THREAD_PREFIX + _SLEEP_MESSAGE,
    "test_raw_thread_by_its_old_name": _THREAD_PREFIX + _SLEEP_MESSAGE,
    "test_raw_joinable_thread": _THREAD_PREFIX + _SLEEP_MESSAGE,
    "test_raw_thread_bound_before_the_test": _THREAD_PREFIX + _SLEEP_MESSAGE,
    "test_raw_joinable_thread_bound_before_the_test": _THREAD_PREFIX + _SLEEP_MESSAGE,
    "test_start_function_held_on_a_class_attribute": _THREAD_PREFIX + _SLEEP_MESSAGE,
    "test_joinable_start_function_held_on_an_instance_attribute": _THREAD_PREFIX + _SLEEP_MESSAGE,
    "test_start_function_taken_by_getattr_inside_the_test": _THREAD_PREFIX + _SLEEP_MESSAGE,
}
_REFUSED_HANDLERS = {
    "test_a_handler_of_os_errors": _refused_process(),
    "test_a_handler_of_subprocess_errors": _refused_process(),
}
_REFUSED_EXCEPTION_HANDLERS = {
    "test_a_handler_of_exception_around_a_process": _refused_process(),
    "test_a_handler_of_exception_around_a_sleep": _SLEEP_MESSAGE,
    "test_code_the_test_calls_with_a_handler_of_exception": _refused_process(),
}
_EXCEPTION_HANDLER_FIXTURE_TEST = "test_a_fixture_with_a_handler_of_exception"
_REPLACED_FIXTURE_TESTS = {
    "module": "test_a_module_replaces_the_sandbox_fixture",
    "class": "test_a_class_replaces_the_sandbox_fixture",
    "conftest": "test_a_conftest_replaces_the_sandbox_fixture",
    "parametrize": "test_a_parametrize_argument_is_named_like_the_sandbox_fixture[None]",
    "quiet": "test_a_replaced_fixture_and_nothing_refused_is_called",
}
_OWN_LISTENER_AFTER_UNDO_TESTS = {
    "test_connect_ex_to_the_tests_own_listener_after_undo",
    "test_connect_ex_to_a_function_fixtures_own_listener_after_undo",
}
_REFUSED_AFTER_UNDO = {
    "test_connect_after_undo_to_the_tests_own_listener": _CONNECT_MESSAGE.format(host="127.0.0.1"),
    "test_connect_ex_to_a_module_fixtures_listener_after_undo": _CONNECT_MESSAGE.format(
        host="127.0.0.1"
    ),
    "test_sleep_after_undo": _SLEEP_MESSAGE,
}
_FIXTURE_TESTS = {
    "test_fixture_setup",
    "test_fixture_teardown",
    "test_under_a_module_autouse_fixture",
}
_ALL_REFUSED_TESTS = {
    *_REFUSED_CALLS,
    *_REFUSED_CONNECTS,
    *_FIXTURE_TESTS,
    *_REFUSED_THREADS,
    *_REFUSED_HANDLERS,
    *_REFUSED_EXCEPTION_HANDLERS,
    _EXCEPTION_HANDLER_FIXTURE_TEST,
    *_OWN_LISTENER_AFTER_UNDO_TESTS,
    *_REFUSED_AFTER_UNDO,
    *_REPLACED_FIXTURE_TESTS.values(),
}


@dataclass(frozen=True)
class _ProbeRun:
    """What one nested run left behind."""

    # By test name, the (kind, message) of each failure or error; none for a test that passed.
    outcomes: dict[str, list[tuple[str, str]]]
    # The names in the order the run reported them.
    order: list[str]
    markers_folder: Path
    listeners: tuple[socket.socket, socket.socket]
    output: str

    def markers(self) -> set[str]:
        time.sleep(_SETTLE_SECONDS)
        return {marker.name for marker in self.markers_folder.iterdir()}

    def connections(self) -> tuple[int, int]:
        """How many connections reached the IPv4 listener and the IPv6 one."""
        time.sleep(_SETTLE_SECONDS)
        return tuple(_accepted(listener) for listener in self.listeners)


def _accepted(listener: socket.socket) -> int:
    listener.setblocking(False)
    count = 0
    while True:
        try:
            connection, _ = listener.accept()
        except BlockingIOError:
            return count
        connection.close()
        count += 1


@pytest.fixture
def listeners() -> Iterator[tuple[socket.socket, socket.socket]]:
    """A listener on each loopback address, held outside the nested run so it can be asked
    afterwards what reached it."""
    with contextlib.ExitStack() as stack:
        yield (
            stack.enter_context(socket.create_server(("127.0.0.1", 0), backlog=32)),
            stack.enter_context(
                socket.create_server(("::1", 0), family=socket.AF_INET6, backlog=32)
            ),
        )


def _mirror(tmp_path: Path, root: str, *, sandbox: bool) -> Path:
    """The mirror of `root` with a `tests/` folder of its own. Without `sandbox`, its
    `conftest.py` is a copy that does not import the sandbox's fixture."""
    mirror_root = _suite_root_mirror(tmp_path, root)
    tests = mirror_root / "tests"
    if tests.is_symlink():
        # Unlinked, so no probe is written through it into the checkout.
        tests.unlink()
    if not sandbox:
        real = (_TOOLS.parent / root / "conftest.py").read_text()
        assert _SANDBOX_IMPORT_LINE in real, f"{root}/conftest.py does not import the sandbox"
        conftest = mirror_root / "conftest.py"
        conftest.unlink()
        conftest.write_text(real.replace(_SANDBOX_IMPORT_LINE, ""))
    return mirror_root


def _run_probes(
    tmp_path: Path,
    root: str,
    listeners: tuple[socket.socket, socket.socket],
    probes: Mapping[str, str],
    *,
    folder: str = _UNIT,
    sandbox: bool = True,
    arguments: tuple[str, ...] = (),
    variables: Mapping[str, str] | None = None,
) -> _ProbeRun:
    """Run `probes`, in their order and in one serial run, under the mirror of `root`. A probe's
    name is a path under `folder`, or a path from the root when it starts with `tests/`. A
    `conftest.py` among them is written and left to be collected, not named to pytest."""
    mirror_root = _mirror(tmp_path, root, sandbox=sandbox)
    paths = []
    for name, source in probes.items():
        path = mirror_root / (name if name.startswith("tests/") else f"{folder}/{name}")
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(_PROBE_HEADER + source)
        if path.name != "conftest.py":
            paths.append(str(path.relative_to(mirror_root)))
    markers = tmp_path / "markers"
    markers.mkdir()
    junit = tmp_path / "junit.xml"
    result = subprocess.run(
        [sys.executable, "-m", "pytest", *paths, "-p", "no:cacheprovider", "-q", "-n", "0",
         "--junitxml", str(junit), *arguments],
        capture_output=True, text=True, cwd=mirror_root,
        env={
            "PATH": os.environ.get("PATH", ""),
            "HOME": str(tmp_path),
            "PYTHONDONTWRITEBYTECODE": "1",
            "PROBE_MARKERS": str(markers),
            "PROBE_PORT_V4": str(listeners[0].getsockname()[1]),
            "PROBE_PORT_V6": str(listeners[1].getsockname()[1]),
            **(variables or {}),
        },
    )
    output = (result.stdout + result.stderr)[-4000:]
    assert junit.exists(), output
    outcomes: dict[str, list[tuple[str, str]]] = {}
    order = []
    for case in ElementTree.parse(junit).iter("testcase"):
        name = case.get("name")
        if name not in outcomes:
            order.append(name)
        outcomes.setdefault(name, []).extend(
            (child.tag, child.get("message", ""))
            for child in case
            if child.tag in ("failure", "error", "skipped")
        )
    return _ProbeRun(outcomes, order, markers, listeners, output)


def _assert_refused(
    run: _ProbeRun, expected: Mapping[str, str], *, kind: str = "failure", stage: str = ""
) -> None:
    for name, message in expected.items():
        assert len(run.outcomes.get(name, [])) == 1, f"{name}: {run.outcomes}\n{run.output}"
        [(seen_kind, seen)] = run.outcomes[name]
        assert seen_kind == kind, f"{name}: {seen_kind}: {seen}"
        assert stage in seen, f"{name}: {seen}"
        assert "RealResourceInUnitTest" in seen and message in seen, f"{name}: {seen}"


def _assert_passed(run: _ProbeRun, names: set[str]) -> None:
    assert run.outcomes == {name: [] for name in names}, run.output


@pytest.mark.parametrize("root", _ROOTS)
def test_each_call_is_refused_in_a_unit_test(root, tmp_path, listeners):
    run = _run_probes(tmp_path, root, listeners, {"test_probe_calls.py": _CALLS_PROBE})

    assert set(run.outcomes) == set(_REFUSED_CALLS), run.output
    _assert_refused(run, _REFUSED_CALLS)


@pytest.mark.parametrize("root", _ROOTS)
def test_each_loopback_connect_is_refused_and_reaches_no_listener(root, tmp_path, listeners):
    run = _run_probes(tmp_path, root, listeners, {"test_probe_connects.py": _CONNECTS_PROBE})

    assert set(run.outcomes) == set(_REFUSED_CONNECTS), run.output
    _assert_refused(run, _REFUSED_CONNECTS)
    assert run.connections() == (0, 0)


@pytest.mark.parametrize("root", _ROOTS)
def test_a_refused_call_uses_nothing(root, tmp_path, listeners):
    run = _run_probes(tmp_path, root, listeners, {"test_probe_calls.py": _CALLS_PROBE})

    _assert_refused(run, {"test_sleep_converts_nothing": _SLEEP_MESSAGE})
    assert run.markers() == set()


@pytest.mark.parametrize("root", _ROOTS)
def test_the_window_covers_the_tests_fixtures(root, tmp_path, listeners):
    run = _run_probes(
        tmp_path,
        root,
        listeners,
        {
            "test_probe_fixtures.py": _FIXTURES_PROBE,
            "test_probe_module_autouse.py": _MODULE_AUTOUSE_PROBE,
        },
    )

    assert set(run.outcomes) == _FIXTURE_TESTS, run.output
    in_setup = ("test_fixture_setup", "test_under_a_module_autouse_fixture")
    _assert_refused(
        run, dict.fromkeys(in_setup, _SLEEP_MESSAGE), kind="error", stage="on setup"
    )
    _assert_refused(
        run, {"test_fixture_teardown": _SLEEP_MESSAGE}, kind="error", stage="on teardown"
    )


@pytest.mark.parametrize("root", _ROOTS)
def test_a_thread_the_test_starts_is_refused_and_fails_the_test(root, tmp_path, listeners):
    run = _run_probes(tmp_path, root, listeners, {"test_probe_threads.py": _THREADS_PROBE})

    assert set(run.outcomes) == set(_REFUSED_THREADS), run.output
    _assert_refused(run, _REFUSED_THREADS, kind="error", stage="on teardown")
    assert run.markers() == set()


@pytest.mark.parametrize("root", _ROOTS)
def test_code_that_handles_a_failed_process_does_not_swallow_the_refusal(
    root, tmp_path, listeners
):
    run = _run_probes(tmp_path, root, listeners, {"test_probe_handlers.py": _HANDLERS_PROBE})

    assert set(run.outcomes) == set(_REFUSED_HANDLERS), run.output
    _assert_refused(run, _REFUSED_HANDLERS)


@pytest.mark.parametrize("root", _ROOTS)
def test_a_handler_of_exception_does_not_swallow_the_refusal(root, tmp_path, listeners):
    run = _run_probes(
        tmp_path, root, listeners, {"test_probe_exception_handlers.py": _EXCEPTION_HANDLERS_PROBE}
    )

    assert set(run.outcomes) == {*_REFUSED_EXCEPTION_HANDLERS, _EXCEPTION_HANDLER_FIXTURE_TEST}
    _assert_refused(run, _REFUSED_EXCEPTION_HANDLERS)
    _assert_refused(
        run, {_EXCEPTION_HANDLER_FIXTURE_TEST: _SLEEP_MESSAGE}, kind="error", stage="on setup"
    )
    assert run.markers() == set()


def _run_after_undo(tmp_path: Path, root: str, listeners) -> _ProbeRun:
    run = _run_probes(tmp_path, root, listeners, {"test_probe_after_undo.py": _AFTER_UNDO_PROBE})
    assert set(run.outcomes) == {*_OWN_LISTENER_AFTER_UNDO_TESTS, *_REFUSED_AFTER_UNDO}, run.output
    return run


@pytest.mark.parametrize("root", _ROOTS)
def test_a_connect_ex_to_the_tests_own_listener_passes_after_undo(root, tmp_path, listeners):
    run = _run_after_undo(tmp_path, root, listeners)

    assert {name: run.outcomes[name] for name in _OWN_LISTENER_AFTER_UNDO_TESTS} == {
        name: [] for name in _OWN_LISTENER_AFTER_UNDO_TESTS
    }, run.output


@pytest.mark.parametrize("root", _ROOTS)
def test_a_connect_after_undo_is_refused_with_the_loopback_message(root, tmp_path, listeners):
    run = _run_after_undo(tmp_path, root, listeners)

    _assert_refused(
        run,
        {
            "test_connect_after_undo_to_the_tests_own_listener": _CONNECT_MESSAGE.format(
                host="127.0.0.1"
            )
        },
    )


@pytest.mark.parametrize("root", _ROOTS)
def test_a_connect_ex_to_a_listener_the_test_did_not_start_is_refused_after_undo(
    root, tmp_path, listeners
):
    run = _run_after_undo(tmp_path, root, listeners)

    _assert_refused(
        run,
        {
            "test_connect_ex_to_a_module_fixtures_listener_after_undo": _CONNECT_MESSAGE.format(
                host="127.0.0.1"
            )
        },
    )


@pytest.mark.parametrize("root", _ROOTS)
def test_a_sleep_after_undo_is_still_refused(root, tmp_path, listeners):
    run = _run_after_undo(tmp_path, root, listeners)

    _assert_refused(run, {"test_sleep_after_undo": _SLEEP_MESSAGE})


_REPLACED_PROBE_FILES = {
    "module": {"test_probe_replaced_by_module.py": _REPLACED_BY_MODULE_PROBE},
    "class": {"test_probe_replaced_by_class.py": _REPLACED_BY_CLASS_PROBE},
    "conftest": {
        "replaced/conftest.py": _REPLACED_BY_CONFTEST,
        "replaced/test_probe_replaced_by_conftest.py": _REPLACED_BY_CONFTEST_PROBE,
    },
    "parametrize": {"test_probe_replaced_by_parametrize.py": _REPLACED_BY_PARAMETRIZE_PROBE},
    "quiet": {"test_probe_replaced_and_quiet.py": _REPLACED_AND_QUIET_PROBE},
}


def _assert_replaced_fixture_is_refused_at_setup(
    tmp_path: Path, root: str, listeners, replaced_by: str
) -> None:
    name = _REPLACED_FIXTURE_TESTS[replaced_by]
    run = _run_probes(tmp_path, root, listeners, _REPLACED_PROBE_FILES[replaced_by])

    assert set(run.outcomes) == {name}, run.output
    _assert_refused(run, {name: _REPLACED_MESSAGE}, kind="error", stage="on setup")


@pytest.mark.parametrize("root", _ROOTS)
def test_a_module_that_replaces_the_sandbox_fixture_is_refused_at_setup(root, tmp_path, listeners):
    _assert_replaced_fixture_is_refused_at_setup(tmp_path, root, listeners, "module")


@pytest.mark.parametrize("root", _ROOTS)
def test_a_class_that_replaces_the_sandbox_fixture_is_refused_at_setup(root, tmp_path, listeners):
    _assert_replaced_fixture_is_refused_at_setup(tmp_path, root, listeners, "class")


@pytest.mark.parametrize("root", _ROOTS)
def test_a_conftest_that_replaces_the_sandbox_fixture_is_refused_at_setup(
    root, tmp_path, listeners
):
    _assert_replaced_fixture_is_refused_at_setup(tmp_path, root, listeners, "conftest")


@pytest.mark.parametrize("root", _ROOTS)
def test_a_parametrize_argument_named_like_the_sandbox_fixture_is_refused_at_setup(
    root, tmp_path, listeners
):
    _assert_replaced_fixture_is_refused_at_setup(tmp_path, root, listeners, "parametrize")


@pytest.mark.parametrize("root", _ROOTS)
def test_a_replaced_fixture_is_refused_though_the_test_calls_nothing_refused(
    root, tmp_path, listeners
):
    _assert_replaced_fixture_is_refused_at_setup(tmp_path, root, listeners, "quiet")


# --- guard 9 tells its own fixture by what a test cannot set -------------------------------------
#
# Each forgery defines a function of its own and gives it the names of the sandbox's. A probe that
# needs `functools` or the guard module imports it itself: the probe header holds neither.

_FORGED_FIXTURE = """
def _no_real_resource_in_unit_test():
    yield

_no_real_resource_in_unit_test.__module__ = "testing.pytest_guardrails"

_no_real_resource_in_unit_test = pytest.fixture(autouse=True)(_no_real_resource_in_unit_test)
"""

_FORGED_BY_QUALNAME = """
from testing import pytest_guardrails

_real = pytest_guardrails._no_real_resource_in_unit_test._get_wrapped_function()


def _no_real_resource_in_unit_test():
    yield

_no_real_resource_in_unit_test.__module__ = _real.__module__
_no_real_resource_in_unit_test.__qualname__ = _real.__qualname__
_no_real_resource_in_unit_test.__doc__ = _real.__doc__

_no_real_resource_in_unit_test = pytest.fixture(autouse=True)(_no_real_resource_in_unit_test)
"""

_FORGED_BY_WRAPS = """
import functools

from testing import pytest_guardrails

_real = pytest_guardrails._no_real_resource_in_unit_test._get_wrapped_function()


@functools.wraps(_real)
def _no_real_resource_in_unit_test(*args, **kwargs):
    yield


_no_real_resource_in_unit_test = pytest.fixture(autouse=True)(_no_real_resource_in_unit_test)
"""

_FORGED_AFTER_WRAPPING = """
@pytest.fixture(autouse=True)
def _no_real_resource_in_unit_test():
    yield

_no_real_resource_in_unit_test._get_wrapped_function().__module__ = "testing.pytest_guardrails"
"""

_FORGED_IN_A_CLASS_PROBE = """
class TestForgedInAClass:
    def _no_real_resource_in_unit_test(self):
        yield

    _no_real_resource_in_unit_test.__module__ = "testing.pytest_guardrails"
    _no_real_resource_in_unit_test = pytest.fixture(autouse=True)(_no_real_resource_in_unit_test)

    def test_forged_in_a_class_sleeps(self):
        time.sleep(0)
"""

_FORGED_TESTS = {
    "module": "test_forged_module_sleeps",
    "qualname": "test_forged_qualname_sleeps",
    "wraps": "test_forged_wraps_sleeps",
    "after": "test_forged_after_wrapping_sleeps",
    "class": "test_forged_in_a_class_sleeps",
    "conftest": "test_forged_in_a_conftest_sleeps",
}


def _sleeping(name: str) -> str:
    return f"\ndef {name}():\n    time.sleep(0)\n"


_FORGED_PROBE_FILES = {
    "module": {"test_probe_forged_module.py": _FORGED_FIXTURE + _sleeping(_FORGED_TESTS["module"])},
    "qualname": {
        "test_probe_forged_qualname.py": _FORGED_BY_QUALNAME + _sleeping(_FORGED_TESTS["qualname"])
    },
    "wraps": {"test_probe_forged_wraps.py": _FORGED_BY_WRAPS + _sleeping(_FORGED_TESTS["wraps"])},
    "after": {
        "test_probe_forged_after.py": _FORGED_AFTER_WRAPPING + _sleeping(_FORGED_TESTS["after"])
    },
    "class": {"test_probe_forged_class.py": _FORGED_IN_A_CLASS_PROBE},
    "conftest": {
        "forged/conftest.py": _FORGED_FIXTURE,
        "forged/test_probe_forged_conftest.py": _sleeping(_FORGED_TESTS["conftest"]),
    },
}


@pytest.mark.parametrize("forgery", _FORGED_PROBE_FILES)
@pytest.mark.parametrize("root", _ROOTS)
def test_a_forged_sandbox_fixture_is_refused_at_setup(root, forgery, tmp_path, listeners):
    name = _FORGED_TESTS[forgery]
    run = _run_probes(tmp_path, root, listeners, _FORGED_PROBE_FILES[forgery])

    assert set(run.outcomes) == {name}, run.output
    _assert_refused(run, {name: _REPLACED_MESSAGE}, kind="error", stage="on setup")


@pytest.mark.parametrize("root", _ROOTS)
def test_a_forged_sandbox_fixture_outside_tests_unit_passes(root, tmp_path, listeners):
    run = _run_probes(
        tmp_path, root, listeners, _FORGED_PROBE_FILES["module"], folder=_OUTSIDE
    )

    _assert_passed(run, {_FORGED_TESTS["module"]})


_IMPORTS_THE_SANDBOX_PROBE = """
from testing.pytest_guardrails import _no_real_resource_in_unit_test

def test_a_module_that_imports_the_sandbox_fixture_sleeps():
    time.sleep(0)
"""


@pytest.mark.parametrize("root", _ROOTS)
def test_a_test_module_that_imports_the_sandbox_fixture_runs_under_guard_nine(
    root, tmp_path, listeners
):
    name = "test_a_module_that_imports_the_sandbox_fixture_sleeps"
    run = _run_probes(
        tmp_path, root, listeners, {"test_probe_imports_sandbox.py": _IMPORTS_THE_SANDBOX_PROBE}
    )

    assert set(run.outcomes) == {name}, run.output
    _assert_refused(run, {name: _SLEEP_MESSAGE})


_REWRAPPED = """
from testing import pytest_guardrails

_own = pytest_guardrails._no_real_resource_in_unit_test._get_wrapped_function()
_no_real_resource_in_unit_test = pytest.fixture(autouse=True{scope})(_own)
"""
_REWRAPPED_AT_FUNCTION_SCOPE = _REWRAPPED.format(scope="") + _sleeping("test_rewrapped_at_function")
_REWRAPPED_AT_MODULE_SCOPE = _REWRAPPED.format(scope=', scope="module"') + _sleeping(
    "test_rewrapped_at_module"
)
_BOUND_AS_A_CLASS_ATTRIBUTE = """
from testing import pytest_guardrails


class TestBindsTheSandboxFixture:
    _no_real_resource_in_unit_test = pytest_guardrails._no_real_resource_in_unit_test

    def test_bound_as_a_class_attribute(self):
        time.sleep(0)
"""


@pytest.mark.parametrize("root", _ROOTS)
def test_the_sandbox_function_rewrapped_never_lets_a_refused_call_through(
    root, tmp_path, listeners
):
    probes = {
        "test_probe_rewrapped_function.py": _REWRAPPED_AT_FUNCTION_SCOPE,
        "test_probe_rewrapped_module.py": _REWRAPPED_AT_MODULE_SCOPE,
        "test_probe_bound_attribute.py": _BOUND_AS_A_CLASS_ATTRIBUTE,
    }
    run = _run_probes(tmp_path, root, listeners, probes)

    assert set(run.outcomes) == {
        "test_rewrapped_at_function",
        "test_rewrapped_at_module",
        "test_bound_as_a_class_attribute",
    }, run.output
    # Pytest calls the sandbox's own body, so guard 9 is in force for it.
    _assert_refused(run, {"test_rewrapped_at_function": _SLEEP_MESSAGE})
    # Registered at a wider scope, or bound to a test instance, it does not hold the test.
    _assert_refused(
        run,
        {
            "test_rewrapped_at_module": _REPLACED_MESSAGE,
            "test_bound_as_a_class_attribute": _REPLACED_MESSAGE,
        },
        kind="error",
        stage="on setup",
    )


class _Definition:
    """What `_is_sandbox_fixture` reads of a pytest `FixtureDef`: its function and its scope."""

    def __init__(self, func: object, scope: str = "function") -> None:
        self.func = func
        self.scope = scope


def _sandbox_function() -> Callable[..., object]:
    return pg._no_real_resource_in_unit_test._get_wrapped_function()


def _copy_of_every_name(function: Callable[..., object]) -> Callable[..., object]:
    def forged(*args, **kwargs):
        yield

    functools.update_wrapper(forged, function)
    forged.__module__ = function.__module__
    forged.__qualname__ = function.__qualname__
    forged.__func__ = function
    forged.__wrapped__ = function
    return forged


def test_the_sandbox_fixture_is_known_by_its_function_object_and_its_scope():
    own = _sandbox_function()

    assert pg._is_sandbox_fixture(_Definition(own))
    assert not pg._is_sandbox_fixture(_Definition(own, scope="module"))
    assert not pg._is_sandbox_fixture(_Definition(_copy_of_every_name(own)))
    assert not pg._is_sandbox_fixture(_Definition(types.MethodType(own, object())))
    assert not pg._is_sandbox_fixture(object())


@pytest.mark.parametrize("root", _ROOTS)
def test_what_the_sandbox_does_not_reach_is_not_refused(root, tmp_path, listeners):
    run = _run_probes(
        tmp_path, root, listeners, {"test_probe_not_reached.py": _NOT_REACHED_PROBE}
    )

    _assert_passed(
        run,
        {
            "test_a_module_fixtures_thread",
            "test_leaves_a_thread_waiting",
            "test_releases_the_thread_the_last_test_left",
        },
    )


@pytest.mark.parametrize("root", _ROOTS)
def test_guard_eight_is_unchanged_in_a_unit_test(root, tmp_path, listeners):
    run = _run_probes(tmp_path, root, listeners, {"test_probe_guard_8.py": _GUARD_8_PROBE})

    guard_8 = {
        "test_remote_connect": pg._CONNECTION_REFUSED.format(host="192.0.2.1"),
        "test_remote_connect_ex": pg._CONNECTION_REFUSED.format(host="192.0.2.1"),
        # It looks the address up before it connects, so the lookup is what is refused.
        "test_remote_create_connection": pg._LOOKUP_REFUSED.format(host="192.0.2.1"),
        "test_remote_lookup": pg._LOOKUP_REFUSED.format(host="example.com"),
    }
    for name, message in guard_8.items():
        [(kind, seen)] = run.outcomes[name]
        assert kind == "failure", f"{name}: {seen}"
        assert "RealNetworkConnectionError" in seen and message in seen, f"{name}: {seen}"
    assert run.outcomes["test_connect_ex_to_this_machine"] == [], run.output
    _assert_refused(
        run, {"test_connect_after_connect_ex": _CONNECT_MESSAGE.format(host="127.0.0.1")}
    )


@pytest.mark.parametrize("root", _ROOTS)
def test_no_option_or_variable_changes_the_tier(root, tmp_path, listeners):
    run = _run_probes(
        tmp_path,
        root,
        listeners,
        {"test_probe_calls.py": _CALLS_PROBE, "test_probe_connects.py": _CONNECTS_PROBE},
        arguments=("-m", "not slow", "-o", "addopts=", "-p", "no:randomly"),
        variables={"UNIT_TIER": "off", "KENSAIAPP_UNIT_TIER": "0"},
    )

    expected = {**_REFUSED_CALLS, **_REFUSED_CONNECTS}
    assert set(run.outcomes) == set(expected), run.output
    _assert_refused(run, expected)


@pytest.mark.parametrize("root, folder", _CONTROL_FOLDERS)
def test_the_same_calls_pass_outside_tests_unit(root, folder, tmp_path, listeners):
    run = _run_probes(tmp_path, root, listeners, _REFUSED_PROBES, folder=folder)

    _assert_passed(run, _ALL_REFUSED_TESTS)
    assert run.markers() == _ALL_MARKERS
    assert run.connections() == (4, 1)


@pytest.mark.parametrize("root", _ROOTS)
def test_the_window_closes_after_each_unit_test(root, tmp_path, listeners):
    run = _run_probes(
        tmp_path,
        root,
        listeners,
        {
            f"{_UNIT}/test_probe_window.py": _WINDOW_UNIT_PROBE,
            f"{_OUTSIDE}/test_probe_after_the_window.py": _AFTER_THE_WINDOW_PROBE,
        },
    )

    later = [
        "test_a_later_test_starts_its_process",
        "test_a_later_test_sleeps",
        "test_a_later_test_connects",
        "test_a_later_test_starts_a_thread",
    ]
    assert run.order == [
        "test_a_unit_test_that_passes",
        "test_a_unit_test_whose_thread_is_refused",
        *later,
    ], run.output
    _assert_refused(
        run,
        {"test_a_unit_test_whose_thread_is_refused": _THREAD_PREFIX + _SLEEP_MESSAGE},
        kind="error",
        stage="on teardown",
    )
    assert {name: run.outcomes[name] for name in later} == {name: [] for name in later}
    assert run.markers() == {"after"}
    assert run.connections() == (1, 0)


@pytest.mark.parametrize("root", _ROOTS)
def test_every_refusal_depends_on_the_roots_import(root, tmp_path, listeners):
    run = _run_probes(tmp_path, root, listeners, _REFUSED_PROBES, sandbox=False)

    _assert_passed(run, _ALL_REFUSED_TESTS)
    assert run.markers() == _ALL_MARKERS
    assert run.connections() == (4, 1)


# --- guard 9 confirms its own fixture ran before a unit test's body runs --------------------------
#
# A `pytest_fixture_setup` hook that returns a value for the sandbox's fixture makes pytest take the
# value and never call the fixture, so the test would run with no guard. Each probe hook below is
# placed in a `conftest.py` or named as a plugin, and each root is run under it.

_ANSWERED_MESSAGE = (
    "This unit test's fixtures were set up, but the sandbox's fixture, "
    "`_no_real_resource_in_unit_test`, did not run for it. Something other than the sandbox "
    "answered that fixture in the sandbox's place. A `pytest_fixture_setup` hook in a "
    "`conftest.py` or a plugin that returns a value other than `None` for that fixture is one way "
    "this happens. Guard 9 of the test guardrails, the unit-tier sandbox, refused the test at its "
    "setup, before its body ran. A unit test may not run without the sandbox's fixture, because "
    "that fixture is what holds the test to guard 9. Stop answering "
    "`_no_real_resource_in_unit_test`. A `pytest_fixture_setup` hook that returns `None` for it "
    f"leaves the sandbox's fixture to run. {_WAY_OUT}"
)

_ANSWERING_HOOK = """
import pytest

@pytest.hookimpl(tryfirst=True)
def pytest_fixture_setup(fixturedef, request):
    if fixturedef.argname == "_no_real_resource_in_unit_test":
        fixturedef.cached_result = ("answered", fixturedef.cache_key(request), None)
        return "answered"
"""
_ANSWERING_WITHOUT_A_RESULT_HOOK = """
import pytest

@pytest.hookimpl(tryfirst=True)
def pytest_fixture_setup(fixturedef, request):
    if fixturedef.argname == "_no_real_resource_in_unit_test":
        return "answered"
"""
_DECLINING_HOOK = """
import pytest

@pytest.hookimpl(tryfirst=True)
def pytest_fixture_setup(fixturedef, request):
    if fixturedef.argname == "_no_real_resource_in_unit_test":
        fixturedef.cached_result = (1, None, None)
        return None
"""
_OTHER_FIXTURE_HOOK = """
import pytest

@pytest.fixture
def other():
    return 1

@pytest.hookimpl(tryfirst=True)
def pytest_fixture_setup(fixturedef, request):
    if fixturedef.argname == "other":
        fixturedef.cached_result = (2, fixturedef.cache_key(request), None)
        return 2

def pytest_collection_modifyitems(items):
    pass
"""
_WRAPPING_HOOK = """
import pytest

@pytest.hookimpl(hookwrapper=True)
def pytest_fixture_setup(fixturedef, request):
    yield
"""
_SLEEPS_PROBE = """
def test_answered_and_sleeps():
    (MARKERS / "body_ran").touch()
    time.sleep(0)
"""
_SLEEPS_WITH_OTHER_PROBE = """
def test_answered_and_sleeps(other):
    assert other == 2, "the hook did not answer `other`"
    time.sleep(0)
"""
_TURNS_ON_SETUP_PLAN_HOOK = """
def pytest_configure(config):
    config.option.setupplan = True
"""

_ANSWERED_PLACEMENTS = {
    "in tests/unit": {
        "conftest.py": _ANSWERING_HOOK,
        "test_probe_answered.py": _SLEEPS_PROBE,
    },
    "one folder up": {
        "tests/conftest.py": _ANSWERING_HOOK,
        "test_probe_answered.py": _SLEEPS_PROBE,
    },
}
_NOT_ANSWERING = {
    "returns None": {"conftest.py": _DECLINING_HOOK, "test_probe_answered.py": _SLEEPS_PROBE},
    "answers another fixture": {
        "conftest.py": _OTHER_FIXTURE_HOOK,
        "test_probe_answered.py": _SLEEPS_WITH_OTHER_PROBE,
    },
    "wraps the setup": {"conftest.py": _WRAPPING_HOOK, "test_probe_answered.py": _SLEEPS_PROBE},
}


@pytest.mark.parametrize("placement", _ANSWERED_PLACEMENTS)
@pytest.mark.parametrize("root", _ROOTS)
def test_a_hook_that_answers_the_sandbox_fixture_is_refused_at_setup(
    root, placement, tmp_path, listeners
):
    run = _run_probes(tmp_path, root, listeners, _ANSWERED_PLACEMENTS[placement])

    assert set(run.outcomes) == {"test_answered_and_sleeps"}, run.output
    _assert_refused(
        run, {"test_answered_and_sleeps": _ANSWERED_MESSAGE}, kind="error", stage="on setup"
    )
    assert run.markers() == set(), "the body ran"


@pytest.mark.parametrize("root", _ROOTS)
def test_a_plugin_that_answers_the_sandbox_fixture_is_refused_at_setup(root, tmp_path, listeners):
    plugins = tmp_path / "plugins"
    plugins.mkdir()
    (plugins / "answering_plugin.py").write_text(_ANSWERING_HOOK)
    run = _run_probes(
        tmp_path / "run",
        root,
        listeners,
        {"test_probe_answered.py": _SLEEPS_PROBE},
        arguments=("-p", "answering_plugin"),
        variables={"PYTHONPATH": str(plugins)},
    )

    assert set(run.outcomes) == {"test_answered_and_sleeps"}, run.output
    _assert_refused(
        run, {"test_answered_and_sleeps": _ANSWERED_MESSAGE}, kind="error", stage="on setup"
    )
    assert run.markers() == set(), "the body ran"


@pytest.mark.parametrize("root", _ROOTS)
def test_a_hook_that_answers_without_a_cached_result_errors_at_setup(root, tmp_path, listeners):
    run = _run_probes(
        tmp_path,
        root,
        listeners,
        {"conftest.py": _ANSWERING_WITHOUT_A_RESULT_HOOK, "test_probe_answered.py": _SLEEPS_PROBE},
    )

    assert set(run.outcomes) == {"test_answered_and_sleeps"}, run.output
    [(kind, seen)] = run.outcomes["test_answered_and_sleeps"]
    assert kind == "error" and "on setup" in seen, f"{kind}: {seen}"
    assert run.markers() == set(), "the body ran"


@pytest.mark.parametrize("hook", _NOT_ANSWERING)
@pytest.mark.parametrize("root", _ROOTS)
def test_a_hook_that_does_not_answer_the_sandbox_fixture_leaves_the_test_under_guard_nine(
    root, hook, tmp_path, listeners
):
    run = _run_probes(tmp_path, root, listeners, _NOT_ANSWERING[hook])

    assert set(run.outcomes) == {"test_answered_and_sleeps"}, run.output
    _assert_refused(run, {"test_answered_and_sleeps": _SLEEP_MESSAGE})


@pytest.mark.parametrize("root", _ROOTS)
def test_setup_plan_is_not_refused_in_a_unit_test(root, tmp_path, listeners):
    run = _run_probes(
        tmp_path,
        root,
        listeners,
        {"test_probe_answered.py": _SLEEPS_PROBE},
        arguments=("--setup-plan",),
    )

    failed = {name: found for name, found in run.outcomes.items() if found}
    assert not failed, f"{failed}\n{run.output}"
    assert run.markers() == set(), "a body ran under --setup-plan"


@pytest.mark.parametrize("root", _ROOTS)
def test_a_conftest_that_turns_on_the_setup_plan_option_is_refused_at_setup(
    root, tmp_path, listeners
):
    # Set from a `conftest.py` rather than by `--setup-plan`, the option makes pytest's own plugin
    # answer every fixture while the body still runs, so no option turns guard 9 off this way.
    run = _run_probes(
        tmp_path,
        root,
        listeners,
        {"conftest.py": _TURNS_ON_SETUP_PLAN_HOOK, "test_probe_answered.py": _SLEEPS_PROBE},
    )

    assert set(run.outcomes) == {"test_answered_and_sleeps"}, run.output
    _assert_refused(
        run, {"test_answered_and_sleeps": _ANSWERED_MESSAGE}, kind="error", stage="on setup"
    )
    assert run.markers() == set(), "the body ran"


@pytest.mark.parametrize("root", _ROOTS)
def test_a_unit_test_stays_under_guard_nine_with_pytests_setup_plan_plugin_off(
    root, tmp_path, listeners
):
    run = _run_probes(
        tmp_path,
        root,
        listeners,
        {"test_probe_answered.py": _SLEEPS_PROBE},
        arguments=("-p", "no:setupplan"),
    )

    assert set(run.outcomes) == {"test_answered_and_sleeps"}, run.output
    _assert_refused(run, {"test_answered_and_sleeps": _SLEEP_MESSAGE})


@pytest.mark.parametrize("root", _ROOTS)
def test_a_hook_that_answers_the_sandbox_fixture_outside_tests_unit_passes(
    root, tmp_path, listeners
):
    run = _run_probes(
        tmp_path,
        root,
        listeners,
        {
            f"{_OUTSIDE}/conftest.py": _ANSWERING_HOOK,
            f"{_OUTSIDE}/test_probe_answered.py": _SLEEPS_PROBE,
        },
    )

    _assert_passed(run, {"test_answered_and_sleeps"})


class _FixtureInfo:
    """What `_sandbox_fixture_was_answered` reads of an item's fixture information."""

    def __init__(self, name2fixturedefs: dict[str, tuple[object, ...]]) -> None:
        self.name2fixturedefs = name2fixturedefs


class _Item:
    """A stand-in for the item the predicate reads: fixture information and a stash."""

    def __init__(self, fixtureinfo: object | None, *, opened: bool = False) -> None:
        if fixtureinfo is not None:
            self._fixtureinfo = fixtureinfo
        self.stash = pytest.Stash()
        if opened:
            self.stash[pg._SANDBOX_WINDOW_OPENED] = True


def test_the_sandbox_fixture_is_answered_only_when_its_own_definition_left_no_note():
    own = _Definition(_sandbox_function())
    other = _Definition(_copy_of_every_name(_sandbox_function()))
    in_effect = _FixtureInfo({pg._SANDBOX_FIXTURE: (own,)})

    assert pg._sandbox_fixture_was_answered(_Item(in_effect))
    assert not pg._sandbox_fixture_was_answered(_Item(in_effect, opened=True))
    replaced = _FixtureInfo({pg._SANDBOX_FIXTURE: (own, other)})
    assert not pg._sandbox_fixture_was_answered(_Item(replaced))
    assert not pg._sandbox_fixture_was_answered(_Item(None))
    assert not pg._sandbox_fixture_was_answered(_Item(_FixtureInfo({})))


# --- guard 9 refuses again at the start of the call when a wrapper swallowed its setup ------------
#
# A wrapper of `pytest_runtest_setup` can catch guard 9's refusal and report the setup as passed.

_DID_NOT_RUN_MESSAGE = (
    "This unit test's setup was reported as passed, but the sandbox's fixture, "
    "`_no_real_resource_in_unit_test`, did not run for it. A `pytest_runtest_setup` wrapper in a "
    "`conftest.py` or a plugin that catches an exception raised during the setup, such as a "
    "failing fixture's, is one way this happens. Guard 9 of the test guardrails, the unit-tier "
    "sandbox, refused the test before its body ran. A unit test may not run without the sandbox's "
    "fixture, because that fixture is what holds the test to guard 9. Let every exception raised "
    "during the setup through, so that pytest reports the setup's own error. Guard 9 refuses no "
    f"`pytest_runtest_setup` wrapper that lets every exception through. {_WAY_OUT}"
)


def _item_with_record(fixtureinfo: object | None, record: str, *, opened: bool = False) -> _Item:
    item = _Item(fixtureinfo, opened=opened)
    item.stash[pg._SETUP_REFUSAL] = record
    return item


def test_the_refusal_before_the_body_is_the_recorded_one_first_then_a_fixture_that_did_not_run():
    own = _Definition(_sandbox_function())
    other = _Definition(_copy_of_every_name(_sandbox_function()))
    in_effect = _FixtureInfo({pg._SANDBOX_FIXTURE: (own,)})
    replaced = _FixtureInfo({pg._SANDBOX_FIXTURE: (own, other)})
    refusal = pg._refusal_before_the_body

    assert refusal(_Item(in_effect, opened=True)) is None
    assert refusal(_Item(in_effect)) == _DID_NOT_RUN_MESSAGE
    assert refusal(_item_with_record(in_effect, _ANSWERED_MESSAGE)) == _ANSWERED_MESSAGE
    assert refusal(_item_with_record(replaced, _REPLACED_MESSAGE)) == _REPLACED_MESSAGE
    assert refusal(_Item(replaced)) is None
    assert refusal(_Item(None)) is None


_SWALLOWING_WRAPPER = """
@pytest.hookimpl(wrapper=True, tryfirst=True)
def pytest_runtest_setup(item):
    try:
        return (yield)
    except BaseException:
        return None
"""
_SWALLOWING_WRAPPER_PLAIN = """
@pytest.hookimpl(wrapper=True)
def pytest_runtest_setup(item):
    try:
        return (yield)
    except BaseException:
        return None
"""
_SWALLOWING_OLD_WRAPPER = """
@pytest.hookimpl(hookwrapper=True)
def pytest_runtest_setup(item):
    outcome = yield
    outcome.force_result(None)
"""
_SKIPPING_WRAPPER = """
@pytest.hookimpl(wrapper=True, tryfirst=True)
def pytest_runtest_setup(item):
    try:
        return (yield)
    except BaseException:
        pytest.skip("swallowed")
"""
_PASSING_WRAPPER = """
@pytest.hookimpl(wrapper=True, tryfirst=True)
def pytest_runtest_setup(item):
    return (yield)
"""
_ANSWERING_WITH_ONE_HOOK = """
def pytest_fixture_setup(fixturedef, request):
    if fixturedef.argname == "_no_real_resource_in_unit_test":
        fixturedef.cached_result = (1, None, None)
        return 1
    return None
"""
_BROKEN_SESSION_FIXTURE = """
@pytest.fixture(scope="session", autouse=True)
def _session_broken():
    raise RuntimeError("a session fixture failed")
"""
_LEFT_RECORD_HOOK = """
from testing import pytest_guardrails

def pytest_collection_modifyitems(items):
    for item in items:
        item.stash[pytest_guardrails._SETUP_REFUSAL] = "a refusal an earlier setup left"
"""
_OWN_FIXTURE_SLEEPS_PROBE = """
@pytest.fixture(autouse=True)
def _no_real_resource_in_unit_test():
    yield

def test_own_sleeps():
    (MARKERS / "body_ran").touch()
    time.sleep(0)
"""
_PARAMETRIZE_SLEEPS_PROBE = """
@pytest.mark.parametrize("_no_real_resource_in_unit_test", [1])
def test_parametrized_sleeps(_no_real_resource_in_unit_test):
    (MARKERS / "body_ran").touch()
    time.sleep(0)
"""
_ADDS_PROBE = """
def test_adds():
    assert 1 + 1 == 2
"""
_ADDS_AND_SLEEPS_PROBE = _ADDS_PROBE + """
def test_sleeps():
    time.sleep(0)
"""

_SWALLOWED_REPLACEMENTS = {
    "new-style tryfirst": {"conftest.py": _SWALLOWING_WRAPPER},
    "new-style plain": {"conftest.py": _SWALLOWING_WRAPPER_PLAIN},
    "old-style": {"conftest.py": _SWALLOWING_OLD_WRAPPER},
    "one folder up": {"tests/conftest.py": _SWALLOWING_WRAPPER},
}
_SETUPS_WITHOUT_THE_SANDBOX = {
    "a session fixture fails": _SWALLOWING_WRAPPER + _BROKEN_SESSION_FIXTURE,
    "an answer with no cached result": _SWALLOWING_WRAPPER + _ANSWERING_WITHOUT_A_RESULT_HOOK,
}
_SWALLOWING_PLANTS = {
    "an answered fixture": (
        {
            "conftest.py": _SWALLOWING_WRAPPER + _ANSWERING_WITH_ONE_HOOK,
            "test_probe_answered.py": _SLEEPS_PROBE,
        },
        "test_answered_and_sleeps",
    ),
    "a replaced fixture": (
        {"conftest.py": _SWALLOWING_WRAPPER, "test_probe_own.py": _OWN_FIXTURE_SLEEPS_PROBE},
        "test_own_sleeps",
    ),
}


def _assert_refused_before_the_body(run: _ProbeRun, name: str, message: str) -> None:
    assert set(run.outcomes) == {name}, run.output
    _assert_refused(run, {name: message})
    assert run.markers() == set(), "the body ran"


@pytest.mark.parametrize("wrapper", _SWALLOWED_REPLACEMENTS)
@pytest.mark.parametrize("root", _ROOTS)
def test_a_swallowed_replaced_refusal_still_refuses_the_test(root, wrapper, tmp_path, listeners):
    probes = {**_SWALLOWED_REPLACEMENTS[wrapper], "test_probe_own.py": _OWN_FIXTURE_SLEEPS_PROBE}

    run = _run_probes(tmp_path, root, listeners, probes)

    _assert_refused_before_the_body(run, "test_own_sleeps", _REPLACED_MESSAGE)


@pytest.mark.parametrize("root", _ROOTS)
def test_a_plugin_that_swallows_the_setup_refusal_still_refuses_the_test(root, tmp_path, listeners):
    plugins = tmp_path / "plugins"
    plugins.mkdir()
    (plugins / "swallowing_plugin.py").write_text("import pytest\n" + _SWALLOWING_WRAPPER)

    run = _run_probes(
        tmp_path / "run",
        root,
        listeners,
        {"test_probe_own.py": _OWN_FIXTURE_SLEEPS_PROBE},
        arguments=("-p", "swallowing_plugin"),
        variables={"PYTHONPATH": str(plugins)},
    )

    _assert_refused_before_the_body(run, "test_own_sleeps", _REPLACED_MESSAGE)


@pytest.mark.parametrize("root", _ROOTS)
def test_a_swallowed_answered_refusal_still_refuses_the_test(root, tmp_path, listeners):
    probes, name = _SWALLOWING_PLANTS["an answered fixture"]

    run = _run_probes(tmp_path, root, listeners, probes)

    _assert_refused_before_the_body(run, name, _ANSWERED_MESSAGE)


@pytest.mark.parametrize("root", _ROOTS)
def test_a_swallowed_parametrize_refusal_names_the_sandbox(root, tmp_path, listeners):
    run = _run_probes(
        tmp_path,
        root,
        listeners,
        {"conftest.py": _SWALLOWING_WRAPPER, "test_probe_param.py": _PARAMETRIZE_SLEEPS_PROBE},
    )

    name = "test_parametrized_sleeps[1]"
    _assert_refused_before_the_body(run, name, _REPLACED_MESSAGE)
    assert "KeyError" not in run.outcomes[name][0][1]


@pytest.mark.parametrize("cause", _SETUPS_WITHOUT_THE_SANDBOX)
@pytest.mark.parametrize("root", _ROOTS)
def test_a_swallowed_setup_without_the_sandbox_fixture_refuses_the_test(
    root, cause, tmp_path, listeners
):
    probes = {
        "conftest.py": _SETUPS_WITHOUT_THE_SANDBOX[cause],
        "test_probe_answered.py": _SLEEPS_PROBE,
    }

    run = _run_probes(tmp_path, root, listeners, probes)

    _assert_refused_before_the_body(run, "test_answered_and_sleeps", _DID_NOT_RUN_MESSAGE)


def _assert_under_guard_nine(tmp_path: Path, root: str, listeners, wrapper: str) -> None:
    run = _run_probes(
        tmp_path,
        root,
        listeners,
        {"conftest.py": wrapper, "test_probe_adds.py": _ADDS_AND_SLEEPS_PROBE},
    )

    assert set(run.outcomes) == {"test_adds", "test_sleeps"}, run.output
    assert run.outcomes["test_adds"] == [], run.output
    _assert_refused(run, {"test_sleeps": _SLEEP_MESSAGE})


@pytest.mark.parametrize("root", _ROOTS)
def test_a_setup_wrapper_that_does_not_swallow_leaves_the_test_under_guard_nine(
    root, tmp_path, listeners
):
    _assert_under_guard_nine(tmp_path, root, listeners, _PASSING_WRAPPER)


@pytest.mark.parametrize("root", _ROOTS)
def test_a_swallowing_wrapper_with_nothing_to_swallow_leaves_the_test_under_guard_nine(
    root, tmp_path, listeners
):
    _assert_under_guard_nine(tmp_path, root, listeners, _SWALLOWING_WRAPPER)


@pytest.mark.parametrize("root", _ROOTS)
def test_a_setup_refusal_turned_into_a_skip_never_runs_the_body(root, tmp_path, listeners):
    probes = {"conftest.py": _SKIPPING_WRAPPER, "test_probe_own.py": _OWN_FIXTURE_SLEEPS_PROBE}

    run = _run_probes(tmp_path, root, listeners, probes)

    assert set(run.outcomes) == {"test_own_sleeps"}, run.output
    [(kind, seen)] = run.outcomes["test_own_sleeps"]
    assert kind == "skipped" or "RealResourceInUnitTest" in seen, f"{kind}: {seen}"
    assert run.markers() == set(), "the body ran"


@pytest.mark.parametrize("plant", _SWALLOWING_PLANTS)
@pytest.mark.parametrize("root", _ROOTS)
def test_a_swallowing_wrapper_outside_tests_unit_is_not_refused(root, plant, tmp_path, listeners):
    probes, name = _SWALLOWING_PLANTS[plant]

    run = _run_probes(tmp_path, root, listeners, probes, folder=_OUTSIDE)

    _assert_passed(run, {name})
    assert run.markers() == {"body_ran"}


@pytest.mark.parametrize("root", _ROOTS)
def test_a_refusal_an_earlier_setup_left_does_not_refuse_the_next(root, tmp_path, listeners):
    probes = {"conftest.py": _LEFT_RECORD_HOOK, "test_probe_adds.py": _ADDS_PROBE}

    run = _run_probes(tmp_path, root, listeners, probes)

    _assert_passed(run, {"test_adds"})


# A failure set up after the sandbox's fixture ran, and swallowed, leaves nothing for guard 9 to
# refuse again: the sandbox's window is open, and the body runs under it (CP-2308).
_BROKEN_AFTER_THE_SANDBOX = """
@pytest.fixture
def _broken():
    raise RuntimeError("a fixture set up after the sandbox failed")

@pytest.fixture(autouse=True)
def _after_the_sandbox(_broken):
    yield
"""


@pytest.mark.parametrize("root", _ROOTS)
def test_a_swallowed_failure_after_the_sandbox_ran_leaves_the_test_under_guard_nine(
    root, tmp_path, listeners
):
    _assert_under_guard_nine(
        tmp_path, root, listeners, _SWALLOWING_WRAPPER + _BROKEN_AFTER_THE_SANDBOX
    )


# --- guard 9 refuses a test whose setup never reached its setup check -----------------------------
#
# A wrapper the setup reaches before guard 9's setup check can end the setup by raising before it
# hands the setup on, and a second wrapper can catch that and report the setup as passed.

_NOT_REACHED_MESSAGE = (
    "This unit test's setup was reported as passed, but it never reached guard 9's setup check, "
    "the check guard 9 makes around every unit test's setup. Nothing confirmed that the sandbox's "
    "fixture, `_no_real_resource_in_unit_test`, ran for the test. A `pytest_runtest_setup` "
    "wrapper in a `conftest.py` or a plugin that raises an exception, or calls `pytest.skip`, "
    "before it hands the setup on, and another wrapper that catches that exception, are one way "
    "this happens. Guard 9 of the test guardrails, the unit-tier sandbox, refused the test before "
    "its body ran. A unit test may not run without guard 9's setup check, because that check and "
    "the sandbox's fixture are what hold the test to guard 9. Let every exception raised during "
    "the setup through, so that pytest reports the setup's own error. Guard 9 refuses no "
    f"`pytest_runtest_setup` wrapper that lets every exception through. {_WAY_OUT}"
)


def _planted_raiser(mark: str = "wrapper=True", ending: str = "") -> str:
    """A `conftest.py` that registers a plugin whose setup wrapper ends the setup before it hands
    it on, by `ending`, which raises unless another is given."""
    ending = ending or 'raise RuntimeError("raised before yield")'
    return f"""
class _Raiser:
    @pytest.hookimpl({mark})
    def pytest_runtest_setup(self, item):
        {ending}
        yield


def pytest_configure(config):
    config.pluginmanager.register(_Raiser(), "planted-raiser")
"""


_RAISER_ONE_FOLDER_UP = """
@pytest.hookimpl(wrapper=True)
def pytest_runtest_setup(item):
    raise RuntimeError("raised before yield")
    yield
"""
_UNREACHED_AND_SWALLOWED = {"conftest.py": _planted_raiser() + _SWALLOWING_WRAPPER}
_UNREACHED_ENDINGS = {
    "raises": _UNREACHED_AND_SWALLOWED,
    "old-style": {"conftest.py": _planted_raiser("hookwrapper=True") + _SWALLOWING_WRAPPER},
    "skips": {
        "conftest.py": _planted_raiser(ending='pytest.skip("skipped before yield")')
        + _SWALLOWING_WRAPPER
    },
    "one folder up": {
        "tests/conftest.py": _RAISER_ONE_FOLDER_UP,
        "conftest.py": _SWALLOWING_WRAPPER,
    },
}


def test_the_setup_check_counts_as_reached_only_with_this_runs_note():
    item = _Item(None)

    assert not pg._setup_check_was_reached(item)
    item._request = object()
    assert not pg._setup_check_was_reached(item)
    item.stash[pg._SETUP_CHECK_BEGAN] = item._request
    assert pg._setup_check_was_reached(item)
    item.stash[pg._SETUP_CHECK_BEGAN] = object()
    assert not pg._setup_check_was_reached(item)
    item.stash[pg._SETUP_CHECK_BEGAN] = item._request
    item._request = object()
    assert not pg._setup_check_was_reached(item)


@pytest.mark.parametrize("ending", _UNREACHED_ENDINGS)
@pytest.mark.parametrize("root", _ROOTS)
def test_a_swallowed_setup_that_never_reached_the_guard_is_still_refused(
    root, ending, tmp_path, listeners
):
    probes = {**_UNREACHED_ENDINGS[ending], "test_probe_own.py": _OWN_FIXTURE_SLEEPS_PROBE}

    run = _run_probes(tmp_path, root, listeners, probes)

    _assert_refused_before_the_body(run, "test_own_sleeps", _NOT_REACHED_MESSAGE)


@pytest.mark.parametrize("root", _ROOTS)
def test_a_parametrize_argument_whose_setup_never_reached_the_guard_names_the_sandbox(
    root, tmp_path, listeners
):
    probes = {**_UNREACHED_AND_SWALLOWED, "test_probe_param.py": _PARAMETRIZE_SLEEPS_PROBE}

    run = _run_probes(tmp_path, root, listeners, probes)

    name = "test_parametrized_sleeps[1]"
    _assert_refused_before_the_body(run, name, _NOT_REACHED_MESSAGE)
    assert "KeyError" not in run.outcomes[name][0][1]


@pytest.mark.parametrize("root", _ROOTS)
def test_a_plain_test_whose_setup_never_reached_the_guard_is_refused(root, tmp_path, listeners):
    probes = {**_UNREACHED_AND_SWALLOWED, "test_probe_answered.py": _SLEEPS_PROBE}

    run = _run_probes(tmp_path, root, listeners, probes)

    _assert_refused_before_the_body(run, "test_answered_and_sleeps", _NOT_REACHED_MESSAGE)


@pytest.mark.parametrize("root", _ROOTS)
def test_a_setup_ended_before_the_guard_and_not_swallowed_errors_as_before(
    root, tmp_path, listeners
):
    probes = {"conftest.py": _planted_raiser(), "test_probe_own.py": _OWN_FIXTURE_SLEEPS_PROBE}

    run = _run_probes(tmp_path, root, listeners, probes)

    assert set(run.outcomes) == {"test_own_sleeps"}, run.output
    [(kind, seen)] = run.outcomes["test_own_sleeps"]
    assert kind == "error", f"{kind}: {seen}"
    assert "raised before yield" in seen and "RealResourceInUnitTest" not in seen, seen
    assert run.markers() == set(), "the body ran"


@pytest.mark.parametrize("root", _ROOTS)
def test_a_setup_that_never_reached_the_guard_outside_tests_unit_is_not_refused(
    root, tmp_path, listeners
):
    probes = {**_UNREACHED_AND_SWALLOWED, "test_probe_own.py": _OWN_FIXTURE_SLEEPS_PROBE}

    run = _run_probes(tmp_path, root, listeners, probes, folder=_OUTSIDE)

    _assert_passed(run, {"test_own_sleeps"})
    assert run.markers() == {"body_ran"}


# A test run twice, as a re-run plugin runs it, whose first setup reached guard 9's setup check and
# whose second never did: the first run's stamp must not stand for the second. The plugin here runs
# the protocol twice itself, so the case needs no re-run plugin installed.
_SECOND_RUN_NEVER_REACHES_THE_GUARD = """
from _pytest.runner import runtestprotocol

_FINISHED_RUNS = []


class _RaisesOnTheSecondRun:
    @pytest.hookimpl(wrapper=True)
    def pytest_runtest_setup(self, item):
        if _FINISHED_RUNS:
            raise RuntimeError("raised before yield")
        return (yield)


def pytest_configure(config):
    config.pluginmanager.register(_RaisesOnTheSecondRun(), "planted-raiser")


@pytest.hookimpl(tryfirst=True)
def pytest_runtest_protocol(item, nextitem):
    item.ihook.pytest_runtest_logstart(nodeid=item.nodeid, location=item.location)
    runtestprotocol(item, nextitem=None)
    _FINISHED_RUNS.append(item.nodeid)
    runtestprotocol(item, nextitem=nextitem)
    item.ihook.pytest_runtest_logfinish(nodeid=item.nodeid, location=item.location)
    return True
"""
_COUNTS_ITS_RUNS_PROBE = """
def test_counts_its_runs():
    (MARKERS / f"body_ran_{len(list(MARKERS.iterdir()))}").touch()
"""


@pytest.mark.parametrize("root", _ROOTS)
def test_a_second_run_whose_setup_never_reached_the_guard_is_refused(root, tmp_path, listeners):
    probes = {
        "conftest.py": _SECOND_RUN_NEVER_REACHES_THE_GUARD + _SWALLOWING_WRAPPER,
        "test_probe_runs.py": _COUNTS_ITS_RUNS_PROBE,
    }

    run = _run_probes(tmp_path, root, listeners, probes)

    assert set(run.outcomes) == {"test_counts_its_runs"}, run.output
    _assert_refused(run, {"test_counts_its_runs": _NOT_REACHED_MESSAGE})
    assert run.markers() == {"body_ran_0"}, "the second run's body ran"
