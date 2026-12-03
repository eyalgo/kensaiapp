"""Tests for `empty_home.py`: the toolchain folders a test's empty home carries across.

Every home here is made up, so nothing of the machine running the tests is read.
"""
from __future__ import annotations

import os
import subprocess
from pathlib import Path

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
    def run(*args, **kwargs):
        assert kwargs["timeout"] == 30
        raise failure
    assert empty_home.find_with_xcrun("git", run=run) is None


def test_xcrun_that_fails_names_no_git():
    def run(*args, **kwargs):
        return subprocess.CompletedProcess(args[0], 1, stdout="", stderr="no git")
    assert empty_home.find_with_xcrun("git", run=run) is None


def test_xcrun_names_the_real_git():
    def run(argv, **kwargs):
        assert argv == ["xcrun", "--find", "git"]
        return subprocess.CompletedProcess(argv, 0, stdout="/made-up/xcode/git\n", stderr="")
    assert empty_home.find_with_xcrun("git", run=run) == Path("/made-up/xcode/git")


def _wrapper_which(name, path=None):
    return "/usr/bin/git" if name == "git" else None


def _real_binary(tmp_path: Path) -> Path:
    binary = tmp_path / "xcode" / "usr" / "bin" / "git"
    binary.parent.mkdir(parents=True)
    binary.write_text("")
    return binary


def test_the_wrapper_on_macos_gets_a_folder_holding_only_a_link_to_the_real_git(tmp_path):
    real = _real_binary(tmp_path)
    folder = tmp_path / "git-folder"
    folder.mkdir()
    made = empty_home.real_git_folder(folder, {"PATH": "/usr/bin"}, platform="darwin",
                                      which=_wrapper_which, find=lambda tool: real)
    assert made == folder
    assert [entry.name for entry in folder.iterdir()] == ["git"]
    assert (folder / "git").resolve() == real.resolve()


def test_the_path_searched_is_the_one_the_environment_gives(tmp_path):
    asked = []
    folder = tmp_path / "git-folder"
    folder.mkdir()
    empty_home.real_git_folder(folder, {"PATH": "/made-up/bin"}, platform="darwin",
                               which=lambda name, path=None: asked.append(path),
                               find=lambda tool: None)
    assert asked == ["/made-up/bin"]


@pytest.mark.parametrize("platform", ["linux", "win32"])
def test_no_folder_off_macos(tmp_path, platform):
    real = _real_binary(tmp_path)
    assert empty_home.real_git_folder(tmp_path, {"PATH": "/usr/bin"}, platform=platform,
                                      which=_wrapper_which, find=lambda tool: real) is None


def test_no_folder_where_git_is_not_the_wrapper(tmp_path):
    real = _real_binary(tmp_path)
    folder = tmp_path / "git-folder"
    folder.mkdir()
    made = empty_home.real_git_folder(folder, {"PATH": "/opt/homebrew/bin"}, platform="darwin",
                                      which=lambda name, path=None: str(real),
                                      find=lambda tool: real)
    assert made is None and list(folder.iterdir()) == []


def test_no_folder_where_no_git_is_on_the_path(tmp_path):
    assert empty_home.real_git_folder(tmp_path, {}, platform="darwin",
                                      which=lambda name, path=None: None,
                                      find=lambda tool: Path("/never/asked")) is None


@pytest.mark.parametrize("found", [None, Path("/made-up/missing/git")])
def test_no_folder_where_xcrun_names_no_real_git(tmp_path, found):
    folder = tmp_path / "git-folder"
    folder.mkdir()
    made = empty_home.real_git_folder(folder, {"PATH": "/usr/bin"}, platform="darwin",
                                      which=_wrapper_which, find=lambda tool: found)
    assert made is None and list(folder.iterdir()) == []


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
