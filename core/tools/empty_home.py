"""empty_home.py — the environment a test runs in when it may see nothing of the owner's home.

The rule is `core/doctrine/engineering/testing_doctrine.md` § *A test reads nothing of the machine
it runs on*. Two places give a test an empty home, and both take the environment from here so they
cannot drift apart: `pytest_guardrails.py` guard 7, for every Python test under `core/`, and
`gate_suite.py`, for a product's whole suite run on the owner's Mac, in any language. A suite run
in a container or the macOS guest already has a home that is not the owner's.

`HOME` and `USERPROFILE` point at the empty folder, and every `XDG_*` folder is dropped, because
each of them defaults under the home and a test reads through them as readily as through `HOME`.

**What is carried across is the toolchain, and nothing a test reads.** `uv`, `cargo`, `rustup`,
`npm`, Playwright and Selenium Manager each keep their tools and caches under the home by default.
Given an empty home they would download every Python, Rust toolchain, package and browser again —
or, for Playwright and for Selenium run offline, fail at once: neither fetches a browser or a driver
it cannot find, so an end-to-end suite errors on every case for a reason that has nothing to do with
the test. Why an end-to-end suite may drive the machine's own released browsers through Selenium is
the same section's exception for the end-to-end layer. Each one's own setting is pinned to where it
already resolves, so the tool finds what it has; an explicit setting the caller already has wins. A
test that reads one of those folders itself is still caught by the commit-time check
(`check_test_isolation.py`).

**On macOS, `git` is carried across too.** The `git` on a Mac's PATH is usually `/usr/bin/git`,
Apple's wrapper, which finds the real binary inside the developer folder and runs it. Under an empty
home the wrapper also starts `xcodebuild -license check` before every call: one process per git
call, about 80 ms on a quiet machine and seconds on a loaded one, where a test may make hundreds. So
where `git` resolves to that wrapper, `real_git_folder` makes a folder holding one entry, `git`, a
small script that starts the binary `xcrun --find git` names by that binary's own path, and
`changes` puts that folder first on PATH. It is the same git the wrapper would have run. A link to
the binary is not enough: git finds its templates, helper programs and own configuration from the
path it was started by, and through a link it falls back to the Xcode folder it was built with,
which a Mac with the Command Line Tools alone does not have. The folder holds that one entry and
nothing else, because the developer folder's `usr/bin` also holds its own `python3` and would put it
ahead of the machine's."""

from __future__ import annotations

import os
import shlex
import subprocess
import sys
from collections.abc import Callable, Mapping
from pathlib import Path

__version__ = "1.4.0"


def toolchain_dirs(
    environ: Mapping[str, str], home: Path, platform: str = sys.platform
) -> dict[str, str]:
    """Where each toolchain keeps its tools and caches, resolved against the real `home` before it
    is replaced: the caller's own setting if it has one, else the tool's default on `platform`."""
    cache = Path(environ.get("XDG_CACHE_HOME") or home / ".cache")
    data = Path(environ.get("XDG_DATA_HOME") or home / ".local" / "share")
    defaults = {
        "UV_CACHE_DIR": cache / "uv",
        "UV_PYTHON_INSTALL_DIR": data / "uv" / "python",
        "CARGO_HOME": home / ".cargo",
        "RUSTUP_HOME": home / ".rustup",
        "npm_config_cache": home / ".npm",
        "PLAYWRIGHT_BROWSERS_PATH": _playwright_browsers(environ, home, cache, platform),
        # Selenium Manager joins `.cache/selenium` to the home on every system and never reads
        # XDG_CACHE_HOME, so the path is the home's, not `cache`.
        "SE_CACHE_PATH": home / ".cache" / "selenium",
    }
    return {name: environ.get(name) or str(default) for name, default in defaults.items()}


def _playwright_browsers(
    environ: Mapping[str, str], home: Path, cache: Path, platform: str
) -> Path:
    """Playwright's default browser folder: the user's cache folder on each system it supports."""
    if platform == "darwin":
        return home / "Library" / "Caches" / "ms-playwright"
    if platform == "win32":
        return Path(environ.get("LOCALAPPDATA") or home / "AppData" / "Local") / "ms-playwright"
    return cache / "ms-playwright"


# Apple's `git` wrapper on macOS: it runs the developer folder's real `git`.
APPLE_GIT_WRAPPER = Path("/usr/bin/git")


# How long `xcrun --find` may take before the run goes on with the wrapper.
_XCRUN_SECONDS = 30


def find_with_xcrun(tool: str, *, run: Callable[..., subprocess.CompletedProcess]) -> Path | None:
    """The real binary `xcrun --find` names for `tool`, or `None` where it names none, fails,
    is missing, or takes longer than `_XCRUN_SECONDS`."""
    try:
        done = run(["xcrun", "--find", tool], capture_output=True, text=True, check=False,
                   timeout=_XCRUN_SECONDS)
    except (OSError, subprocess.TimeoutExpired):
        return None
    found = done.stdout.strip()
    return Path(found) if done.returncode == 0 and found else None


def real_git_folder(
    folder: Path,
    environ: Mapping[str, str],
    platform: str = sys.platform,
    *,
    which: Callable[..., str | None],
    find: Callable[[str], Path | None],
) -> Path | None:
    """On macOS, where `git` on `environ`'s PATH is Apple's wrapper, `folder` given one executable,
    `git`, that starts the real binary `find` names; `None` everywhere else, and wherever no real
    binary is found. `folder` must exist and is not cleaned up here."""
    if platform != "darwin":
        return None
    on_path = which("git", path=environ.get("PATH"))
    if on_path is None or Path(on_path).resolve() != APPLE_GIT_WRAPPER:
        return None
    real = find("git")
    if real is None or not real.is_file():
        return None
    _write_launcher(folder / "git", real)
    return folder


def _write_launcher(launcher: Path, binary: Path) -> None:
    """Writes `launcher`, an executable that replaces itself with `binary`, started by `binary`'s
    own path, with the arguments it was given."""
    script = ("#!/usr/bin/env bash\n"
              "# Written by empty_home.py: starts the real git by its own path.\n"
              "set -euo pipefail\n"
              f'exec {shlex.quote(str(binary))} "$@"\n')
    # The path's own bytes, whatever encoding the locale would pick for the text of a file.
    launcher.write_bytes(os.fsencode(script))
    launcher.chmod(0o755)


def changes(
    environ: Mapping[str, str], real_home: Path, empty: Path, git_folder: Path | None = None
) -> tuple[dict[str, str], list[str]]:
    """What to set and what to drop so a process started under `environ` sees `empty` as its home:
    `(set, unset)`. A `git_folder` from `real_git_folder` is put first on PATH, ahead of
    `environ`'s PATH, or of `os.defpath` where it has none."""
    to_set = {**toolchain_dirs(environ, real_home), "HOME": str(empty), "USERPROFILE": str(empty)}
    if git_folder is not None:
        # With no PATH a process searches `os.defpath`, and so it still does, after the folder.
        rest = environ.get("PATH") or os.defpath
        to_set["PATH"] = f"{git_folder}{os.pathsep}{rest}"
    to_unset = sorted(name for name in environ if name.startswith("XDG_"))
    return to_set, to_unset
