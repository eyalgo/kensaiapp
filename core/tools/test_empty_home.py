"""Tests for `empty_home.py`: the toolchain folders a test's empty home carries across.

Every home here is made up, so nothing of the machine running the tests is read.
"""
from __future__ import annotations

import functools
import os
import shutil
import stat
import subprocess
from pathlib import Path
from unittest.mock import create_autospec

import pytest

import empty_home

HOME = Path("/made-up/home")


def test_playwright_browsers_are_carried_from_the_macos_cache():
    dirs = empty_home.toolchain_dirs({}, HOME, platform="darwin")
    assert dirs["PLAYWRIGHT_BROWSERS_PATH"] == "/made-up/home/Library/Caches/ms-playwright"


def test_playwright_browsers_are_carried_from_the_linux_cache():
    dirs = empty_home.toolchain_dirs({}, HOME, platform="linux")
    assert dirs["PLAYWRIGHT_BROWSERS_PATH"] == "/made-up/home/.cache/ms-playwright"


def test_playwright_browsers_follow_the_linux_cache_setting():
    dirs = empty_home.toolchain_dirs({"XDG_CACHE_HOME": "/made-up/cache"}, HOME, platform="linux")
    assert dirs["PLAYWRIGHT_BROWSERS_PATH"] == "/made-up/cache/ms-playwright"


def test_playwright_browsers_are_carried_from_the_windows_local_app_data():
    dirs = empty_home.toolchain_dirs({"LOCALAPPDATA": "/made-up/local"}, HOME, platform="win32")
    assert dirs["PLAYWRIGHT_BROWSERS_PATH"] == str(Path("/made-up/local") / "ms-playwright")


def test_a_playwright_setting_the_caller_has_wins():
    environ = {"PLAYWRIGHT_BROWSERS_PATH": "/opt/browsers"}
    dirs = empty_home.toolchain_dirs(environ, HOME, platform="darwin")
    assert dirs["PLAYWRIGHT_BROWSERS_PATH"] == "/opt/browsers"


def test_the_empty_home_sets_the_browser_folder_beside_the_other_toolchains(tmp_path):
    to_set, _ = empty_home.changes({}, HOME, tmp_path)
    assert to_set["HOME"] == str(tmp_path)
    assert to_set["PLAYWRIGHT_BROWSERS_PATH"].startswith("/made-up/home/")
    assert to_set["UV_CACHE_DIR"] == "/made-up/home/.cache/uv"


def test_selenium_drivers_are_carried_from_the_home_cache_on_every_system():
    for platform in ("darwin", "linux", "win32"):
        dirs = empty_home.toolchain_dirs({}, HOME, platform=platform)
        assert dirs["SE_CACHE_PATH"] == str(HOME / ".cache" / "selenium")


def test_selenium_drivers_ignore_the_linux_cache_setting():
    # Selenium Manager joins `.cache/selenium` to the home and never reads XDG_CACHE_HOME.
    dirs = empty_home.toolchain_dirs({"XDG_CACHE_HOME": "/made-up/cache"}, HOME, platform="linux")
    assert dirs["SE_CACHE_PATH"] == "/made-up/home/.cache/selenium"


def test_a_selenium_setting_the_caller_has_wins():
    dirs = empty_home.toolchain_dirs({"SE_CACHE_PATH": "/opt/drivers"}, HOME, platform="darwin")
    assert dirs["SE_CACHE_PATH"] == "/opt/drivers"


def test_the_empty_home_sets_the_driver_folder_beside_the_other_toolchains(tmp_path):
    to_set, _ = empty_home.changes({}, HOME, tmp_path)
    assert to_set["SE_CACHE_PATH"] == "/made-up/home/.cache/selenium"


# --- the real git on macOS ------------------------------------------------------------------------


@pytest.mark.parametrize("failure", [subprocess.TimeoutExpired(["xcrun"], 30),
                                     FileNotFoundError("xcrun")])
def test_xcrun_that_hangs_or_is_missing_names_no_git(failure):
    run = create_autospec(subprocess.run, spec_set=True, side_effect=failure)
    assert empty_home.find_with_xcrun("git", run=run) is None
    run.assert_called_once_with(["xcrun", "--find", "git"], capture_output=True,
                                text=True, check=False, timeout=30)


def test_xcrun_that_fails_names_no_git():
    run = create_autospec(subprocess.run, spec_set=True,
                          return_value=subprocess.CompletedProcess(
                              [], 1, stdout="", stderr="no git"))
    assert empty_home.find_with_xcrun("git", run=run) is None


def test_xcrun_names_the_real_git():
    run = create_autospec(subprocess.run, spec_set=True,
                          return_value=subprocess.CompletedProcess(
                              [], 0, stdout="/made-up/xcode/git\n", stderr=""))
    assert empty_home.find_with_xcrun("git", run=run) == Path("/made-up/xcode/git")
    run.assert_called_once_with(["xcrun", "--find", "git"], capture_output=True,
                                text=True, check=False, timeout=30)


def _which_returning(path):
    return create_autospec(shutil.which, spec_set=True, return_value=path)


def _find_returning(path):
    find = create_autospec(empty_home.find_with_xcrun, spec_set=True, return_value=path)
    return functools.partial(find, run=create_autospec(subprocess.run, spec_set=True))


def _real_binary(tmp_path: Path) -> Path:
    binary = tmp_path / "xcode" / "usr" / "bin" / "git"
    binary.parent.mkdir(parents=True)
    binary.write_text("")
    return binary


def test_the_wrapper_on_macos_gets_a_folder_holding_only_an_executable_git_that_is_not_a_link(
        tmp_path):
    real = _real_binary(tmp_path)
    folder = tmp_path / "git-folder"
    folder.mkdir()
    made = empty_home.real_git_folder(folder, {"PATH": "/usr/bin"}, platform="darwin",
                                      which=_which_returning("/usr/bin/git"),
                                      find=_find_returning(real))
    assert made == folder
    assert [entry.name for entry in folder.iterdir()] == ["git"]
    entry = folder / "git"
    assert entry.is_file() and not entry.is_symlink()
    assert entry.stat().st_mode & stat.S_IXUSR


# A real binary of the test's own making: it prints the path it was started by, then each argument,
# one per line, and ends with the status it was written with.
def _echoing_binary(folder: Path, status: int = 0) -> Path:
    binary = folder / "usr" / "bin" / "git"
    binary.parent.mkdir(parents=True)
    binary.write_text(f"#!/usr/bin/env bash\nprintf '%s\\n' \"$0\" \"$@\"\nexit {status}\n")
    binary.chmod(0o755)
    return binary


def _harness_git(tmp_path: Path, real: Path) -> Path:
    folder = tmp_path / "git-folder"
    folder.mkdir()
    empty_home.real_git_folder(folder, {"PATH": "/usr/bin"}, platform="darwin",
                               which=_which_returning("/usr/bin/git"), find=_find_returning(real))
    return folder / "git"


def test_the_harness_git_runs_the_real_binary_by_its_own_path_with_every_argument(tmp_path):
    real = _echoing_binary(tmp_path / "xcode")
    arguments = ["log", "", "two words", "it's \"quoted\"", "$HOME *", "-c"]
    done = subprocess.run([_harness_git(tmp_path, real), *arguments], capture_output=True,
                          text=True, check=False)
    assert done.stdout.split("\n") == [str(real), *arguments, ""]
    assert done.returncode == 0


def test_the_harness_git_returns_the_real_binarys_exit_status(tmp_path):
    real = _echoing_binary(tmp_path / "xcode", status=7)
    done = subprocess.run([_harness_git(tmp_path, real), "status"], capture_output=True,
                          text=True, check=False)
    assert done.returncode == 7


def test_a_real_binary_whose_path_holds_a_space_and_a_quote_is_still_run(tmp_path):
    real = _echoing_binary(tmp_path / "it's a $HOME folder é")
    done = subprocess.run([_harness_git(tmp_path, real)], capture_output=True, text=True,
                          check=False)
    assert (done.returncode, done.stdout) == (0, f"{real}\n")


def test_the_path_searched_is_the_one_the_environment_gives(tmp_path):
    which = _which_returning(None)
    folder = tmp_path / "git-folder"
    folder.mkdir()
    empty_home.real_git_folder(folder, {"PATH": "/made-up/bin"}, platform="darwin",
                               which=which,
                               find=_find_returning(None))
    which.assert_called_once_with("git", path="/made-up/bin")


@pytest.mark.parametrize("platform", ["linux", "win32"])
def test_no_folder_off_macos(tmp_path, platform):
    real = _real_binary(tmp_path)
    assert empty_home.real_git_folder(tmp_path, {"PATH": "/usr/bin"}, platform=platform,
                                      which=_which_returning("/usr/bin/git"),
                                      find=_find_returning(real)) is None


def test_no_folder_where_git_is_not_the_wrapper(tmp_path):
    real = _real_binary(tmp_path)
    folder = tmp_path / "git-folder"
    folder.mkdir()
    made = empty_home.real_git_folder(folder, {"PATH": "/opt/homebrew/bin"}, platform="darwin",
                                      which=_which_returning(str(real)),
                                      find=_find_returning(real))
    assert made is None and list(folder.iterdir()) == []


def test_no_folder_where_no_git_is_on_the_path(tmp_path):
    assert empty_home.real_git_folder(tmp_path, {}, platform="darwin",
                                      which=_which_returning(None),
                                      find=_find_returning(None)) is None


@pytest.mark.parametrize("missing", [False, True])
def test_no_folder_where_xcrun_names_no_real_git(tmp_path, missing):
    found = tmp_path / "missing-git" if missing else None
    folder = tmp_path / "git-folder"
    folder.mkdir()
    made = empty_home.real_git_folder(folder, {"PATH": "/usr/bin"}, platform="darwin",
                                      which=_which_returning("/usr/bin/git"),
                                      find=_find_returning(found))
    assert made is None and list(folder.iterdir()) == []


@pytest.mark.parametrize("missing", [("which", "find"), ("which",), ("find",)])
def test_the_real_git_folder_takes_its_collaborators_with_no_default(missing):
    collaborators = {"which": _which_returning("/usr/bin/git"), "find": _find_returning(None)}
    for name in missing:
        del collaborators[name]
    with pytest.raises(TypeError):
        empty_home.real_git_folder(Path("/made-up/folder"), {}, platform="darwin",
                                   **collaborators)


def test_xcrun_is_run_by_a_runner_it_is_handed():
    with pytest.raises(TypeError):
        empty_home.find_with_xcrun("git")


def test_the_git_folder_goes_first_on_the_path(tmp_path):
    to_set, _ = empty_home.changes({"PATH": "/a:/b"}, HOME, tmp_path / "home",
                                   git_folder=Path("/made-up/git"))
    assert to_set["PATH"] == "/made-up/git:/a:/b"


def test_the_default_search_path_follows_the_git_folder_where_there_was_no_path(tmp_path):
    to_set, _ = empty_home.changes({}, HOME, tmp_path / "home", git_folder=Path("/made-up/git"))
    assert to_set["PATH"] == f"/made-up/git{os.pathsep}{os.defpath}"


def test_no_git_folder_leaves_the_path_alone(tmp_path):
    to_set, _ = empty_home.changes({"PATH": "/a"}, HOME, tmp_path / "home")
    assert "PATH" not in to_set
