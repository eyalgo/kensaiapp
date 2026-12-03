"""check_test_isolation.py — every kind, each end of its pattern, and both modes.

Every input is made here: a throwaway repo under `tmp_path`, its own projects and commits, and a
home handed to the check rather than read off the machine — this file is held to the rule it tests.
"""

from __future__ import annotations

import subprocess
import warnings
from pathlib import Path
from unittest.mock import create_autospec

import pytest

from testing import check_test_isolation as cti

HOME = "/home/someone-made-up"


def _git(repo: Path, *args: str) -> str:
    return subprocess.run(
        ["git", "-C", str(repo), "-c", "user.name=t", "-c", "user.email=t@t", *args],
        capture_output=True,
        text=True,
        check=True,
    ).stdout.strip()


def _sha_shaped(sha: str) -> bool:
    """Whether the check reads both `sha` and its nine-character prefix as a SHA."""
    return all(cti.HEX_TOKEN.fullmatch(form) for form in (sha, sha[:9]))


@pytest.fixture
def repo(tmp_path: Path) -> Path:
    root = tmp_path / "repo"
    (root / "system" / "projects" / "alpha" / "docs").mkdir(parents=True)
    (root / "system" / "projects" / "alpha" / "docs" / "note.md").write_text("x\n")
    _git(root, "init", "-q", "-b", "main")
    _git(root, "add", "-A")
    _git(root, "commit", "-q", "--no-verify", "-m", "seed")
    # The commit tests quote HEAD and its nine-character prefix, and the check reads a token as a
    # SHA only when it holds a digit and a letter (`HEX_TOKEN`). About one prefix in seventy is
    # all digits, so the head is re-rolled with empty commits until both forms are SHA-shaped.
    while not _sha_shaped(_git(root, "rev-parse", "HEAD")):
        _git(root, "commit", "-q", "--no-verify", "--allow-empty", "-m", "re-roll the head")
    return root


@pytest.fixture
def host_repo(repo: Path) -> Path:
    """The scratch repository `repo` makes, with the empty `core/tools/testing/` folder the host
    has."""
    (repo / "core" / "tools" / "testing").mkdir(parents=True)
    return repo


def _scan(repo: Path, path: str, text: str) -> list[cti.Hit]:
    r = cti.Repo(repo)
    return cti.scan_text(
        path,
        text,
        home=HOME,
        projects=r.projects(),
        exists=r.exists,
        commits=r.commits,
        host=r.is_host(),
    )


def _kinds(hits: list[cti.Hit]) -> list[str]:
    return [hit.kind for hit in hits]


class TestTestFile:
    @pytest.mark.parametrize(
        "path",
        [
            "tests/a.py",
            "pkg/test/a.rs",
            "web/__tests__/a.js",
            "spec/a.rb",
            "core/tools/test_x.py",
            "x_test.go",
            "a.test.ts",
            "a.spec.js",
            "conftest.py",
            "AppTests.swift",
            "AppTest.swift",
            "checks/a.bats",
            "core/tools/launcher_telemetry_test_support.py",
            "core/tools/test_support_python3_stub.py",
        ],
    )
    def test_named_as_a_test(self, path):
        assert cti.is_test_file(path)

    @pytest.mark.parametrize("path", ["core/tools/x.py", "docs/testing.md", "src/latest.py"])
    def test_not_a_test(self, path):
        assert not cti.is_test_file(path)


class TestHomePath:
    def test_the_running_home_written_out_is_a_hit(self, repo):
        assert _kinds(_scan(repo, "tests/a.py", f'p = "{HOME}/notes"\n')) == ["home-path"]

    def test_another_home_is_not(self, repo):
        assert _scan(repo, "tests/a.py", 'p = "/home/elsewhere/notes"\n') == []


class TestHomeLookup:
    @pytest.mark.parametrize(
        "line",
        [
            "root = Path.home() / 'x'",  # test-isolation: allowed — fixture text for the check
            "p = os.path.expanduser('~/x')",  # test-isolation: allowed — fixture text for the check
            "h = os.environ['HOME']",  # test-isolation: allowed — fixture text for the check
            'h = os.environ.get("HOME")',  # test-isolation: allowed — fixture text for the check
            'h = os.getenv("HOME")',  # test-isolation: allowed — fixture text for the check
            "const h = process.env.HOME;",  # test-isolation: allowed — fixture text for the check
            "const h = os.homedir();",  # test-isolation: allowed — fixture text for the check
            "let h = dirs::home_dir();",  # test-isolation: allowed — fixture text for the check
            'let h = std::env::var("HOME");',  # test-isolation: allowed — fixture text for the check
            "let h = FileManager.default.homeDirectoryForCurrentUser",  # test-isolation: allowed — fixture text for the check
            "let h = NSHomeDirectory()",  # test-isolation: allowed — fixture text for the check
            'const h = process.env["HOME"];',  # test-isolation: allowed — fixture text for the check
            "const h = process.env.USERPROFILE;",  # test-isolation: allowed — fixture text for the check
            "h = os.environ['USERPROFILE']",  # test-isolation: allowed — fixture text for the check
            'p = os.path.expandvars("$HOME/x")',  # test-isolation: allowed — fixture text for the check
            'let h = std::env::var_os("HOME");',  # test-isolation: allowed — fixture text for the check
            "h, _ := os.UserHomeDir()",  # test-isolation: allowed — fixture text for the check
        ],
    )
    def test_a_read_is_a_hit(self, repo, line):
        assert _kinds(_scan(repo, "tests/a.py", line + "\n")) == ["home-lookup"]

    @pytest.mark.parametrize(
        "line",
        [
            'monkeypatch.setenv("HOME", str(tmp_path))',
            "os.environ['HOME'] = str(tmp_path)",
            'env = {"HOME": str(tmp_path)}',
            'expected = "~/x expands to {home}/x"',
            'run("cat $HOME/.env")',
        ],
    )
    def test_a_write_or_text_is_not(self, repo, line):
        assert _scan(repo, "tests/a.py", line + "\n") == []

    def test_a_comparison_is_still_a_read(self, repo):
        line = "assert os.environ['HOME'] == x"  # test-isolation: allowed — fixture text for the check
        assert _kinds(_scan(repo, "tests/a.py", line + "\n")) == ["home-lookup"]


class TestPrivateProject:
    def test_a_real_path_in_a_real_project_is_a_hit(self, repo):
        hits = _scan(repo, "tests/a.py", 'p = root / "system/projects/alpha/docs/note.md"\n')
        assert _kinds(hits) == ["private-project"]

    def test_the_project_folder_itself_is_a_hit(self, repo):
        hits = _scan(repo, "tests/a.py", 'p = "system/projects/alpha"\n')
        assert _kinds(hits) == ["private-project"]

    def test_a_made_up_path_under_a_real_project_is_not(self, repo):
        assert _scan(repo, "tests/a.py", 'parse("system/projects/alpha/journey/x.md")\n') == []

    def test_a_project_that_does_not_exist_is_not(self, repo):
        assert _scan(repo, "tests/a.py", '"system/projects/<name>/docs"\n') == []

    def test_a_project_reading_itself_is_not(self, repo):
        path = "system/projects/alpha/tests/test_a.py"
        assert _scan(repo, path, '"system/projects/alpha/docs/note.md"\n') == []

    def test_the_instances_own_check_reading_its_tree_is_not(self, repo):
        path = "system/tests/test_tree.py"
        assert _scan(repo, path, 'p = root / "system/projects/alpha/docs/note.md"\n') == []

    def test_a_comment_citing_a_real_path_is_not(self, repo):
        assert _scan(repo, "tests/a.py", "# see system/projects/alpha/docs/note.md\n") == []


class TestCommit:
    def test_a_quoted_real_commit_is_a_hit(self, repo):
        sha = _git(repo, "rev-parse", "HEAD")
        assert _kinds(_scan(repo, "tests/a.py", f'BASE = "{sha}"\n')) == ["commit"]
        assert _kinds(_scan(repo, "tests/a.py", f"BASE = '{sha[:9]}'\n")) == ["commit"]

    def test_a_cited_commit_is_not(self, repo):
        sha = _git(repo, "rev-parse", "HEAD")
        assert _scan(repo, "tests/a.py", f"# fixed at `{sha[:9]}`\n") == []

    def test_a_made_up_sha_is_not(self, repo):
        assert _scan(repo, "tests/a.py", 'BASE = "abc1234def5678"\n') == []

    def test_a_commit_inside_a_longer_string_is_a_hit(self, repo):
        sha = _git(repo, "rev-parse", "HEAD")[:9]
        assert _kinds(_scan(repo, "tests/a.py", f'run("git diff {sha}..HEAD")\n')) == ["commit"]
        assert _kinds(_scan(repo, "tests/a.py", f'args = ["--base={sha}"]\n')) == ["commit"]

    def test_a_commit_in_a_docstring_is_not(self, repo):
        sha = _git(repo, "rev-parse", "HEAD")[:9]
        text = f'def test_x():\n    """Fixed at {sha}, see there."""\n    assert True\n'
        assert _scan(repo, "tests/a.py", text) == []

    def test_a_commit_in_recorded_data_is_not(self, repo):
        sha = _git(repo, "rev-parse", "HEAD")
        assert _scan(repo, "tests/capture.json", f'{{"commit": "{sha}"}}\n') == []

    def test_a_tree_is_not_a_commit(self, repo):
        tree = _git(repo, "rev-parse", "HEAD^{tree}")
        assert _scan(repo, "tests/a.py", f'T = "{tree}"\n') == []


class TestComments:
    def test_a_home_lookup_in_a_comment_is_not(self, repo):
        assert _scan(repo, "tests/a.py", "# both read Path.home(), so we patch it\n") == []  # test-isolation: allowed — fixture text for the check

    def test_a_home_lookup_in_a_docstring_is_not(self, repo):
        text = '"""Both read Path.home() so we patch it."""\nx = 1\n'  # test-isolation: allowed — fixture text for the check
        assert _scan(repo, "tests/a.py", text) == []

    def test_a_home_lookup_in_a_js_line_comment_is_not(self, repo):
        assert _scan(repo, "a.test.js", "// os.homedir() is mocked below\n") == []  # test-isolation: allowed — fixture text for the check

    def test_the_real_home_in_a_comment_is_still_a_hit(self, repo):
        assert _kinds(_scan(repo, "tests/a.py", f"# ran at {HOME}/x\n")) == ["home-path"]

    def test_a_file_that_does_not_tokenize_falls_back_to_line_comments(self, repo):
        text = "def broken(:\n# Path.home() here\nx = Path.home()\n"  # test-isolation: allowed — fixture text for the check
        hits = _scan(repo, "tests/a.py", text)
        assert [(h.line, h.kind) for h in hits] == [(3, "home-lookup")]


class TestShell:
    def test_a_home_read_in_a_shell_test_is_a_hit(self, repo):
        hits = _scan(repo, "tests/t.bats", 'run cat "$HOME/.claude/settings.json"\n')
        assert _kinds(hits) == ["home-lookup"]
        assert _kinds(_scan(repo, "tests/t.sh", "ls ~/projects\n")) == ["home-lookup"]

    def test_a_shell_test_that_sets_its_own_home_is_not(self, repo):
        text = 'export HOME="$BATS_TEST_TMPDIR"\nrun cat "$HOME/x"\n'
        assert _scan(repo, "tests/t.bats", text) == []

    def test_dollar_home_in_a_python_string_is_not(self, repo):
        assert _scan(repo, "tests/a.py", 'run("cat $HOME/.env")\n') == []


class TestExcuse:
    def test_a_reasoned_excuse_clears_the_line(self, repo):
        line = f'p = "{HOME}"  # test-isolation: allowed — the guard\'s own subject\n'
        assert _scan(repo, "tests/a.py", line) == []

    def test_an_excuse_with_no_reason_clears_nothing(self, repo):
        line = f'p = "{HOME}"  # test-isolation: allowed —\n'
        assert _kinds(_scan(repo, "tests/a.py", line)) == ["home-path"]


class TestOneLineOnce:
    def test_several_kinds_on_one_line_report_once(self, repo):
        line = f'p = Path.home() / "{HOME}"'  # test-isolation: allowed — fixture text for the check
        hits = _scan(repo, "tests/a.py", line + "\n")
        assert _kinds(hits) == ["home-path+home-lookup"]


def _stage(repo: Path, relative: str, text: str) -> None:
    (repo / relative).parent.mkdir(parents=True, exist_ok=True)
    (repo / relative).write_text(text)
    _git(repo, "add", relative)


class TestMain:
    _stage = staticmethod(_stage)

    def test_staged_reads_the_index_and_only_test_files(self, repo, capsys):
        self._stage(repo, "tests/test_a.py", f'P = "{HOME}/x"\n')
        self._stage(repo, "src/a.py", f'P = "{HOME}/x"\n')
        (repo / "tests" / "test_a.py").write_text("clean = 1\n")  # the working tree differs

        assert cti.main(["--staged", "--repo", str(repo)], home=HOME) == 1
        err = capsys.readouterr().err
        assert f"tests/test_a.py:1: [home-path] P = \"{HOME}/x\"" in err
        assert "src/a.py" not in err
        assert "1 lines in 1 test files" in err
        assert "testing_doctrine.md" in err
        assert "test-isolation: allowed — <reason>" in err
        assert "Fix these lines on this branch" in err
        assert "found_while_walking.md" in err

    def test_staged_clean_exits_zero_and_prints_nothing(self, repo, capsys):
        self._stage(repo, "tests/test_a.py", "x = 1\n")
        assert cti.main(["--staged", "--repo", str(repo)], home=HOME) == 0
        assert capsys.readouterr().err == ""

    def test_staged_ignores_a_deletion(self, repo):
        self._stage(repo, "tests/test_a.py", f'P = "{HOME}"  # test-isolation: allowed — seed\n')
        _git(repo, "commit", "-q", "--no-verify", "-m", "add")
        _git(repo, "rm", "-q", "tests/test_a.py")
        assert cti.main(["--staged", "--repo", str(repo)], home=HOME) == 0

    def test_all_reads_every_tracked_test_file(self, repo, capsys):
        self._stage(repo, "tests/test_a.py", f'P = "{HOME}/x"\n')
        _git(repo, "commit", "-q", "--no-verify", "-m", "add")
        assert cti.main(["--all", "--repo", str(repo)], home=HOME) == 1
        assert "tests/test_a.py:1: [home-path]" in capsys.readouterr().err

    def test_a_binary_test_file_is_skipped(self, repo):
        (repo / "tests").mkdir()
        (repo / "tests" / "blob.bin").write_bytes(b"\xff\xfe\x00")
        _git(repo, "add", "tests/blob.bin")
        assert cti.main(["--all", "--repo", str(repo)], home=HOME) == 0


def _src(*lines: str) -> str:
    return "\n".join(lines) + "\n"


class TestPatchRoutes:
    """`patching_kinds` on text alone: the `patch` of `unittest.mock`, every way a file reaches
    it."""

    @pytest.mark.parametrize(
        "text",
        [
            _src('with mock.patch("os.getcwd"):', "    pass"),
            _src('unittest.mock.patch.object(os, "getcwd")'),
            _src('@mock.patch("pkg.f")', "def test_a(): ..."),
            _src("mock.patch.dict(os.environ, {})"),
            _src('mock.patch.multiple("pkg", a=1)'),
        ],
    )
    def test_a_dotted_mock_patch_form_is_a_patch_hit(self, text):
        assert cti.patching_kinds(text) == {1: ["patch"]}

    def test_patch_object_written_in_code_is_a_hit_with_no_import(self):
        assert cti.patching_kinds(_src('patch.object(os, "getcwd")')) == {1: ["patch"]}

    def test_a_name_imported_from_unittest_mock_is_a_patch_hit(self):
        text = _src("from unittest.mock import patch", "", "", 'patch("x")')
        assert cti.patching_kinds(text) == {1: ["patch"], 4: ["patch"]}

    def test_an_alias_from_the_mock_package_is_followed(self):
        text = _src("from mock import patch as p", "", 'p("x")')
        assert cti.patching_kinds(text) == {1: ["patch"], 3: ["patch"]}

    def test_a_star_import_binds_patch(self):
        text = _src("from unittest.mock import *", "", "patch.dict(os.environ, {})")
        assert cti.patching_kinds(text) == {3: ["patch"]}

    def test_an_attribute_of_the_bound_mock_module_is_a_patch_hit(self):
        text = _src(
            "import os", "import unittest.mock as um", "", "", "", "um.patch.dict(os.environ, {})"
        )
        assert cti.patching_kinds(text) == {6: ["patch"]}

    def test_a_multi_line_import_hits_on_the_line_the_binding_name_stands_on(self):
        text = _src("from unittest.mock import (", "    call,", "    patch,", ")")
        assert cti.patching_kinds(text) == {3: ["patch"]}

    def test_the_hit_line_of_a_multi_line_attribute_is_where_patch_stands(self):
        text = _src("with (", "    mock.", '    patch("x")', "):", "    pass")
        assert cti.patching_kinds(text) == {3: ["patch"]}

    def test_a_patch_imported_from_elsewhere_is_not_the_mock_patch(self):
        text = _src("from patchlib import patch", "", 'patch("x")')
        assert cti.patching_kinds(text) == {}

    def test_a_patch_the_file_defines_is_not_the_mock_patch(self):
        text = _src("def patch(x): ...", "", "patch(1)")
        assert cti.patching_kinds(text) == {}

    def test_a_form_in_a_comment_docstring_or_string_is_not_read(self):
        text = _src(
            '# mock.patch("a")',
            '"""mock.patch("a") in a docstring"""',
            "x = 'mock.patch(\"a\")'",
            'y = f"{x} mock.patch(a)"',
            "z = 1  # patch.object(a, b)",
        )
        assert cti.patching_kinds(text) == {}

    def test_a_file_that_does_not_parse_reads_non_comment_lines_as_text(self):
        text = _src("x = (", 'monkeypatch.setattr(os, "x", 1)', "# mock.patch here")
        assert cti.patching_kinds(text) == {2: ["patch"]}

    @pytest.mark.parametrize(
        "line",
        [
            'mock.patch("x")',
            'patch.object(os, "x")',
            'monkeypatch.setattr(os, "x", 1)',
            'monkeypatch.delattr(os, "x")',
        ],
    )
    def test_each_patch_spelling_is_a_hit_in_a_file_that_does_not_parse(self, line):
        # CP-2240 names four spellings for the text reading; each is a hit on its own.
        assert cti.patching_kinds(_src("x = (", line)) == {2: ["patch"]}

    @pytest.mark.parametrize(
        ("text", "expected"),
        [
            (_src("patcher = mock.patch"), {1: ["patch"]}),
            (
                _src("from unittest.mock import patch", "", "p = patch"),
                {1: ["patch"], 3: ["patch"]},
            ),
        ],
    )
    def test_a_reference_to_patch_that_is_not_called_is_a_hit(self, text, expected):
        # CP-2241: "as a call, a decorator, or a reference".
        assert cti.patching_kinds(text) == expected

    def test_a_star_import_from_the_mock_package_binds_patch(self):
        text = _src("from mock import *", "", 'patch("x")')
        assert cti.patching_kinds(text) == {3: ["patch"]}

    def test_a_file_with_an_invalid_escape_sequence_parses_with_nothing_on_stderr(self, capsys):
        # The trailing comment would be a text hit in the fallback, so `{}` shows the file parsed.
        text = _src('x = "\\d"  # mock.patch here')
        with warnings.catch_warnings(record=True) as caught:
            warnings.simplefilter("always")
            result = cti.patching_kinds(text)
        assert result == {}
        assert [str(w.message) for w in caught] == []
        assert capsys.readouterr().err == ""

    def test_lines_with_no_hit_are_absent(self):
        text = _src("x = 1", 'mock.patch("a")', "y = 2")
        assert cti.patching_kinds(text) == {2: ["patch"]}


class TestMonkeypatchPair:
    """`monkeypatch.setattr` and `monkeypatch.delattr` are `patch` hits when aimed outside
    `testing/`."""

    @pytest.mark.parametrize(
        "text",
        [
            _src("import os", 'monkeypatch.setattr(os, "getcwd", f)'),
            _src("import os", 'monkeypatch.delattr(os, "x")'),
            _src("from core.tools import chain", 'monkeypatch.setattr(chain, "_run", f)'),
            _src("from core.tools import chain", 'monkeypatch.setattr(chain.subprocess, "run", f)'),
            _src("import sys", 'monkeypatch.setattr(sys.modules["x"], "a", 1)'),
        ],
    )
    def test_a_setattr_aimed_at_an_imported_module_is_a_patch_hit(self, text):
        assert cti.patching_kinds(text) == {2: ["patch"]}

    def test_a_dotted_string_target_outside_testing_is_a_patch_hit(self):
        text = _src('monkeypatch.delattr("persistence.saved_data.os")')
        assert cti.patching_kinds(text) == {1: ["patch"]}

    @pytest.mark.parametrize(
        "text",
        [
            _src('monkeypatch.setattr(make(), "x", 1)'),
            _src('monkeypatch.setattr(f"{a}.b", "x", 1)'),
            _src('monkeypatch.setattr(name, "x")'),
            _src("monkeypatch.delattr(name)"),
            _src("monkeypatch.setattr(*args)"),
            _src("monkeypatch.setattr(**options)"),
            _src("from . import chain", 'monkeypatch.setattr(chain, "x", 1)'),
        ],
    )
    def test_a_target_the_text_does_not_settle_is_a_patch_hit(self, text):
        assert list(cti.patching_kinds(text).values()) == [["patch"]]

    def test_the_target_keyword_is_read_like_the_positional_target(self):
        outside = _src("import os", 'monkeypatch.setattr(target=os, name="x", value=1)')
        inside = _src(
            "from testing.fakes import clock",
            'monkeypatch.setattr(target=clock, name="x", value=1)',
        )
        assert cti.patching_kinds(outside) == {2: ["patch"]}
        assert cti.patching_kinds(inside) == {}

    @pytest.mark.parametrize(
        "text",
        [
            _src('monkeypatch.setattr("testing.fakes.clock.now", 1)'),
            _src('monkeypatch.setattr(testing.fakes.clock, "now", 1)'),
            _src("from testing.fakes import clock", 'monkeypatch.setattr(clock, "now", 1)'),
            _src(
                "import testing.fakes.clock as fake_clock",
                'monkeypatch.setattr(fake_clock, "now", 1)',
            ),
            _src("from testing import fakes", 'monkeypatch.setattr(fakes.clock, "now", 1)'),
        ],
    )
    def test_a_target_inside_testing_is_not_a_hit(self, text):
        assert cti.patching_kinds(text) == {}

    def test_an_attribute_chain_on_a_testing_name_is_not_a_hit(self):
        text = _src("from testing.fakes import clock", 'monkeypatch.setattr(clock.state, "x", 1)')
        assert cti.patching_kinds(text) == {}

    @pytest.mark.parametrize(
        "text",
        [
            _src("def test_a(chain, monkeypatch):", '    monkeypatch.setattr(chain, "x", 1)'),
            _src("def test_a(self, monkeypatch):", '    monkeypatch.setattr(self, "x", 1)'),
            _src("thing = Thing()", 'monkeypatch.setattr(thing, "x", 1)'),
            _src('monkeypatch.setattr(print, "x", 1)'),
        ],
    )
    def test_a_target_that_is_not_a_module_is_not_a_hit(self, text):
        assert cti.patching_kinds(text) == {}

    def test_the_hit_line_is_the_monkeypatch_names_line_for_a_call_spanning_lines(self):
        text = _src("import os", "(", "    monkeypatch", '    .setattr(os, "x", 1)', ")")
        assert cti.patching_kinds(text) == {3: ["patch"]}

    @pytest.mark.parametrize(
        "call",
        [
            'monkeypatch.setenv("A", "1")',
            'monkeypatch.delenv("A")',
            'monkeypatch.setitem(os.environ, "A", "1")',
            'monkeypatch.delitem(os.environ, "A")',
            "monkeypatch.chdir(tmp_path)",
            "monkeypatch.syspath_prepend(tmp_path)",
            "monkeypatch.context()",
        ],
    )
    def test_other_monkeypatch_methods_are_not_hits(self, call):
        assert cti.patching_kinds(_src("import os", call)) == {}

    def test_a_monkeypatch_fixture_under_another_name_is_not_read(self):
        # CP-2242: "the name `monkeypatch`, as written"; another name is out of scope.
        assert cti.patching_kinds(_src("import os", 'mp.setattr(os, "x", 1)')) == {}


class TestBareMock:
    """`Mock()` and `MagicMock()` of `unittest.mock` with no spec are `bare-mock` hits."""

    @pytest.mark.parametrize(
        "call",
        [
            "MagicMock()",
            "Mock()",
            'MagicMock(returncode=0, stdout="", stderr="")',
            "Mock(**options)",
        ],
    )
    def test_a_call_with_no_spec_is_a_bare_mock_hit(self, call):
        text = _src("from unittest.mock import Mock, MagicMock", f"m = {call}")
        assert cti.patching_kinds(text) == {2: ["bare-mock"]}

    @pytest.mark.parametrize(
        "text",
        [
            _src("m = mock.MagicMock()"),
            _src("from unittest.mock import MagicMock as MM", "m = MM()"),
            _src("from mock import *", "m = Mock()"),
            _src("import unittest.mock as um", "m = um.Mock()"),
        ],
    )
    def test_every_route_to_the_class_is_followed(self, text):
        assert list(cti.patching_kinds(text).values()) == [["bare-mock"]]

    @pytest.mark.parametrize("call", ["Mock(Port)", "MagicMock(spec=Port)", "Mock(spec_set=Port)"])
    def test_a_spec_given_by_position_or_keyword_is_not_a_hit(self, call):
        text = _src("from unittest.mock import Mock, MagicMock", f"m = {call}")
        assert cti.patching_kinds(text) == {}

    def test_a_spec_on_the_next_line_is_not_a_hit(self):
        text = _src("from unittest.mock import MagicMock", "m = MagicMock(", "    spec=Port)")
        assert cti.patching_kinds(text) == {}

    def test_a_starred_first_argument_is_no_spec(self):
        text = _src("from unittest.mock import Mock", "m = Mock(*args)")
        assert cti.patching_kinds(text) == {2: ["bare-mock"]}

    def test_create_autospec_asyncmock_and_an_uncalled_reference_are_not_hits(self):
        text = _src(
            "from unittest.mock import AsyncMock, MagicMock, create_autospec",
            "a = create_autospec(Port, spec_set=True, instance=True)",
            "b = AsyncMock()",
            "c = MagicMock",
        )
        assert cti.patching_kinds(text) == {}

    def test_a_mock_class_imported_from_elsewhere_is_not_a_bare_mock(self):
        text = _src("from fakelib import Mock", "m = Mock()")
        assert cti.patching_kinds(text) == {}

    def test_a_multi_line_bare_call_hits_on_the_class_names_line(self):
        by_name = _src(
            "from unittest.mock import MagicMock", "m = MagicMock(", "    returncode=0,", ")"
        )
        by_attribute = _src("m = (", "    mock.", "    MagicMock()", ")")
        assert cti.patching_kinds(by_name) == {2: ["bare-mock"]}
        assert cti.patching_kinds(by_attribute) == {3: ["bare-mock"]}

    def test_the_fallback_reads_mock_and_magicmock_only_where_a_name_starts(self):
        text = _src(
            "x = (",
            "x = Mock(",
            "y = AsyncMock(",
            "z = NonCallableMock(",
            "# Mock(",
            "w = my_Mock(",
            "v = MagicMock(",
        )
        assert cti.patching_kinds(text) == {2: ["bare-mock"], 7: ["bare-mock"]}

    def test_the_fallback_reads_no_other_mock_class(self):
        # CP-2240 names these two as not hits in the text reading either.
        text = _src("x = (", "a = NonCallableMagicMock(", "b = PropertyMock(")
        assert cti.patching_kinds(text) == {}

    def test_a_line_with_both_kinds_lists_patch_first(self):
        parsed = _src(
            "from unittest.mock import MagicMock", 'with mock.patch("x", MagicMock()):', "    pass"
        )
        fallback = _src("x = (", 'with mock.patch("x", MagicMock()):')
        assert cti.patching_kinds(parsed) == {2: ["patch", "bare-mock"]}
        assert cti.patching_kinds(fallback) == {2: ["patch", "bare-mock"]}


PATCH_LINE = _src('with mock.patch("os.getcwd"):', "    pass")
BARE_MOCK_TEXT = _src("from unittest.mock import MagicMock", "m = MagicMock()")


class TestHost:
    def test_is_host_is_true_only_with_the_testing_folder(self, repo):
        assert cti.Repo(repo).is_host() is False
        (repo / "core" / "tools" / "testing").mkdir(parents=True)
        assert cti.Repo(repo).is_host() is True

    def test_a_host_repo_is_a_host(self, host_repo):
        assert cti.Repo(host_repo).is_host() is True

    @pytest.mark.parametrize(
        "path",
        [
            "core/tools/test_a.py",
            ".claude/hooks/test_a.py",
            "skills/developer/test_a.py",
            "system/tests/test_a.py",
        ],
    )
    def test_the_patching_rule_reads_the_hosts_own_python_tests(self, host_repo, path):
        assert _kinds(_scan(host_repo, path, PATCH_LINE)) == ["patch"]

    @pytest.mark.parametrize(
        "path",
        ["products/tracker17/tests/test_a.py", "tests/test_a.py", "core/tools/web/a.test.js"],
    )
    def test_the_patching_rule_reads_nothing_else_in_the_host(self, host_repo, path):
        assert _scan(host_repo, path, PATCH_LINE) == []

    def test_the_patching_rule_reads_nothing_in_a_repository_that_is_not_the_host(self, repo):
        assert _scan(repo, "core/tools/test_a.py", PATCH_LINE) == []

    def test_the_existing_kinds_still_read_a_javascript_file_in_the_host(self, host_repo):
        hits = _scan(host_repo, "core/tools/web/a.test.js", f'x = "{HOME}/a"\n')
        assert _kinds(hits) == ["home-path"]

    def test_the_existing_kinds_read_the_same_in_the_host(self, repo):
        texts = (
            f'p = "{HOME}/x"\n',
            "root = Path.home()\n",  # test-isolation: allowed — fixture text for the check
            'run("cat system/projects/alpha/docs/note.md")\n',
        )
        before = [_scan(repo, "core/tools/test_a.py", text) for text in texts]
        (repo / "core" / "tools" / "testing").mkdir(parents=True)
        assert [_scan(repo, "core/tools/test_a.py", text) for text in texts] == before
        assert [_kinds(hits) for hits in before] == [
            ["home-path"],
            ["home-lookup"],
            ["private-project"],
        ]


class TestPatchingLabelsAndExcuse:
    def test_a_patch_and_a_bare_mock_on_one_line_carry_both_labels(self, host_repo):
        text = _src(
            "from unittest.mock import MagicMock", 'with mock.patch("x", MagicMock()):', "    pass"
        )
        assert _kinds(_scan(host_repo, "core/tools/test_a.py", text)) == ["patch+bare-mock"]

    def test_an_existing_kind_and_a_bare_mock_on_one_line_report_once(self, host_repo):
        text = _src(
            "from unittest.mock import Mock",
            "root = Path.home(); m = Mock()",  # test-isolation: allowed — fixture text
        )
        hits = _scan(host_repo, "core/tools/test_a.py", text)
        assert _kinds(hits) == ["home-lookup+bare-mock"]

    def test_a_reasoned_marker_clears_a_patch_line_and_a_bare_mock_line(self, host_repo):
        patch = _src(
            'with mock.patch("x"):  '
            "# test-isolation: allowed — patches nothing of the code under test",
            "    pass",
        )
        bare = _src(
            "from unittest.mock import Mock",
            "m = Mock()  # test-isolation: allowed — a layer 5 test",
        )
        assert _scan(host_repo, "core/tools/test_a.py", patch) == []
        assert _scan(host_repo, "core/tools/test_a.py", bare) == []

    def test_a_marker_with_no_reason_clears_neither(self, host_repo):
        patch = _src('with mock.patch("x"):  # test-isolation: allowed —', "    pass")
        bare = _src("from unittest.mock import Mock", "m = Mock()  # test-isolation: allowed —")
        assert _kinds(_scan(host_repo, "core/tools/test_a.py", patch)) == ["patch"]
        assert _kinds(_scan(host_repo, "core/tools/test_a.py", bare)) == ["bare-mock"]

    def test_on_a_two_line_bare_call_the_marker_on_the_class_names_line_clears_it(self, host_repo):
        on_class = _src(
            "from unittest.mock import MagicMock",
            "m = MagicMock(  # test-isolation: allowed — a layer 5 test",
            "    returncode=0)",
        )
        on_other = _src(
            "from unittest.mock import MagicMock",
            "m = MagicMock(",
            "    returncode=0)  # test-isolation: allowed — a layer 5 test",
        )
        assert _scan(host_repo, "core/tools/test_a.py", on_class) == []
        assert _kinds(_scan(host_repo, "core/tools/test_a.py", on_other)) == ["bare-mock"]

    # Python ends a line only at `\n`, `\r\n` or `\r`; the checker numbers a file's lines as
    # `str.splitlines` does, which also breaks at a form feed, a vertical tab, `\x1c`-`\x1e`, `\x85`
    # and `\u2028`/`\u2029`. Each text below holds one of those, written as an escape here.
    LINE_BREAK_TEXTS = [
        pytest.param(f'x = "a{sep}b"; m = MagicMock()', id=name)
        for name, sep in [("form-feed", "\x0c"), ("vertical-tab", "\x0b"), ("x1c", "\x1c"),
                          ("x85", "\x85"), ("u2028", "\u2028"), ("u2029", "\u2029")]
    ] + [pytest.param("\x0cm = MagicMock()", id="form-feed-leading")]

    @pytest.mark.parametrize("line", LINE_BREAK_TEXTS)
    def test_a_hit_names_the_line_its_form_stands_on_whatever_else_breaks_a_line(
        self, host_repo, line
    ):
        # CP-2244 / CP-2245: the hit is the line the class's name stands on, printed as the file
        # holds it.
        text = _src("from unittest.mock import MagicMock", line)
        hits = _scan(host_repo, "core/tools/test_a.py", text)
        assert len(hits) == 1
        assert "MagicMock()" in hits[0].text
        assert text.splitlines()[hits[0].line - 1].strip() == hits[0].text

    @pytest.mark.parametrize("line", LINE_BREAK_TEXTS)
    def test_the_marker_on_the_forms_own_line_clears_it_whatever_else_breaks_a_line(
        self, host_repo, line
    ):
        # CP-2246: the marker excuses the line CP-2244 reports.
        text = _src(
            "from unittest.mock import MagicMock",
            f"{line}  # test-isolation: allowed — a layer 5 test",
        )
        assert _scan(host_repo, "core/tools/test_a.py", text) == []


# Every character that ends a line for `str.splitlines` and not for Python, written as an escape.
SPLITLINES_ONLY_BREAKS = [
    pytest.param(sep, id=name)
    for name, sep in [("vertical-tab", "\x0b"), ("form-feed", "\x0c"), ("x1c", "\x1c"),
                      ("x1d", "\x1d"), ("x1e", "\x1e"), ("x85", "\x85"), ("u2028", "\u2028"),
                      ("u2029", "\u2029")]
]
UNIT_TEST = "core/tools/tests/unit/test_a.py"
LOOKUP_CALL = "y = Path.home()"  # test-isolation: allowed — fixture text


def _commented_lookup(sep):
    return f'x = "a{sep}b"  # Path.home() in a comment'  # test-isolation: allowed — fixture text


class TestBlankingWhatPythonReads:
    """A comment or docstring is blanked where Python reads it, whatever else ends a line for
    `str.splitlines`, by which a hit is numbered."""

    @staticmethod
    def _lookups(text):
        repo = create_autospec(cti.Repo, spec_set=True, instance=True)
        repo.exists.return_value = False
        repo.commits.return_value = set()
        hits = cti.scan_text(
            UNIT_TEST,
            text,
            home=HOME,
            projects=set(),
            exists=repo.exists,
            commits=repo.commits,
            host=True,
        )
        return [(hit.line, hit.kind, hit.text) for hit in hits]

    @pytest.mark.parametrize("sep", SPLITLINES_ONLY_BREAKS)
    def test_a_lookup_in_a_comment_after_the_character_is_no_hit(self, sep):
        assert self._lookups(_src(_commented_lookup(sep))) == []

    @pytest.mark.parametrize("sep", SPLITLINES_ONLY_BREAKS)
    def test_a_real_lookup_after_that_line_is_the_one_hit(self, sep):
        text = _src(_commented_lookup(sep), LOOKUP_CALL)
        assert self._lookups(text) == [(3, "home-lookup", LOOKUP_CALL)]

    @pytest.mark.parametrize("sep", SPLITLINES_ONLY_BREAKS)
    def test_a_docstring_holding_the_character_is_blanked_and_the_call_after_it_is_hit(self, sep):
        prose = "Path.home() in a docstring"  # test-isolation: allowed — fixture text
        text = _src(f'"""Doc a{sep}{prose}."""', LOOKUP_CALL)
        assert self._lookups(text) == [(len(text.splitlines()), "home-lookup", LOOKUP_CALL)]

    @pytest.mark.parametrize("sep", SPLITLINES_ONLY_BREAKS)
    def test_a_comment_running_past_the_character_is_blanked_to_its_end(self, sep):
        text = _src(f"x = 1  # a{sep}Path.home()")  # test-isolation: allowed — fixture text
        assert self._lookups(text) == []

    @pytest.mark.parametrize("sep", SPLITLINES_ONLY_BREAKS)
    def test_a_real_lookup_is_not_read_as_a_later_comment(self, sep):
        later = "# a comment long enough to cover the whole of the line above"
        text = _src(f'x = "a{sep}b"', LOOKUP_CALL, later)
        assert self._lookups(text) == [(3, "home-lookup", LOOKUP_CALL)]

    @pytest.mark.parametrize("sep", SPLITLINES_ONLY_BREAKS)
    @pytest.mark.parametrize("newline", ["\n", "\r\n"], ids=["lf", "crlf"])
    def test_code_lines_keeps_every_line_under_its_number(self, sep, newline):
        lines = [f'"""one{sep}two', f'three{sep}"""', f"x = 1  # c{sep}d", "y = 2", ""]
        text = newline.join(lines)
        code = cti.code_lines(UNIT_TEST, text)
        assert len(code) == len(text.splitlines())
        assert [line.strip() for line in code if line.strip()] == ["x = 1", "y = 2"]

    @pytest.mark.parametrize("newline", ["\n", "\r\n"], ids=["lf", "crlf"])
    def test_a_file_without_the_characters_is_blanked_in_place(self, newline):
        docstring_end = 'Path.home() two"""'  # test-isolation: allowed — fixture text
        commented = "x = 1  # Path.home()"  # test-isolation: allowed — fixture text
        lines = ['"""one', docstring_end, commented, LOOKUP_CALL]
        text = newline.join(lines) + newline
        assert cti.code_lines(UNIT_TEST, text) == [
            " " * len(lines[0]),
            " " * len(lines[1]),
            "x = 1" + " " * 15,
            LOOKUP_CALL,
        ]


class TestPatchingMain:
    def test_staged_refuses_a_bare_mock_with_file_line_and_kind(self, host_repo, capsys):
        _stage(host_repo, "core/tools/test_a.py", BARE_MOCK_TEXT)
        assert cti.main(["--staged", "--repo", str(host_repo)], home=HOME) == 1
        err = capsys.readouterr().err
        assert "core/tools/test_a.py:2: [bare-mock] m = MagicMock()" in err
        assert "1 lines in 1 test files" in err
        assert cti.REMEDY in err

    def test_all_refuses_the_same_committed_file(self, host_repo, capsys):
        _stage(host_repo, "core/tools/test_a.py", BARE_MOCK_TEXT)
        _git(host_repo, "commit", "-q", "--no-verify", "-m", "add")
        assert cti.main(["--all", "--repo", str(host_repo)], home=HOME) == 1
        assert "core/tools/test_a.py:2: [bare-mock] m = MagicMock()" in capsys.readouterr().err

    def test_lines_of_every_kind_sort_by_path_then_line_and_all_are_counted(
        self, host_repo, capsys
    ):
        # CP-2245: one sorted list and one count line over the existing kinds and the patching ones.
        _stage(host_repo, "core/tools/test_b.py", _src('mock.patch("x")'))
        _stage(
            host_repo,
            "core/tools/test_a.py",
            _src("from unittest.mock import MagicMock", f'P = "{HOME}/x"', "m = MagicMock()"),
        )
        assert cti.main(["--staged", "--repo", str(host_repo)], home=HOME) == 1
        err = capsys.readouterr().err
        assert err.startswith(
            f'core/tools/test_a.py:2: [home-path] P = "{HOME}/x"\n'
            "core/tools/test_a.py:3: [bare-mock] m = MagicMock()\n"
            'core/tools/test_b.py:1: [patch] mock.patch("x")\n'
            "\n3 lines in 2 test files\n"
        )

    def test_a_test_using_create_autospec_and_setenv_is_committed(self, host_repo, capsys):
        text = _src(
            "from unittest.mock import create_autospec",
            "def test_a(monkeypatch):",
            "    port = create_autospec(Port, spec_set=True, instance=True)",
            '    monkeypatch.setenv("A", "1")',
        )
        _stage(host_repo, "core/tools/test_a.py", text)
        assert cti.main(["--staged", "--repo", str(host_repo)], home=HOME) == 0
        assert capsys.readouterr().err == ""


class TestPatchRemedy:
    """The guidance a refusal carries on fixing a line labelled `patch` or `bare-mock`."""

    def _refusal(self, repo: Path, text: str, capsys) -> str:
        _stage(repo, "core/tools/test_a.py", text)
        assert cti.main(["--staged", "--repo", str(repo)], home=HOME) == 1
        return capsys.readouterr().err

    def test_the_patching_guidance_follows_the_base_message_when_a_patching_hit_is_reported(
        self, host_repo, capsys
    ):
        err = self._refusal(host_repo, BARE_MOCK_TEXT, capsys)
        assert err.endswith(f"1 lines in 1 test files\n\n{cti.REMEDY}\n\n{cti.PATCH_REMEDY}\n")

    def test_the_patching_guidance_carries_the_five_things_and_the_two_pointers(self):
        guidance = cti.PATCH_REMEDY
        assert "through the unit's own inputs" in guidance
        assert "`create_autospec(<class>, spec_set=True, instance=True)`" in guidance
        assert "`monkeypatch.setenv`" in guidance
        assert "patches nothing of the code under test" in guidance
        assert "`test-isolation: allowed — <reason>`" in guidance
        assert "layer 5" in guidance
        assert (
            "<CORE>/doctrine/engineering/testing_doctrine.md § Below end-to-end, a test's double "
            "is the language's checked library mock, and, in the same file, the bullet Reach a "
            "collaborator through a seam; never patch the subject."
        ) in guidance
        assert "\n" not in guidance

    def test_the_guidance_follows_a_combined_label(self, host_repo, capsys):
        text = (
            'root = Path.home(); mock.patch("x")\n'  # test-isolation: allowed — fixture text
        )
        err = self._refusal(host_repo, text, capsys)
        assert "[home-lookup+patch]" in err
        assert cti.PATCH_REMEDY in err

    def test_the_guidance_is_absent_when_the_patching_hit_is_excused(self, host_repo, capsys):
        text = _src(
            f'P = "{HOME}/x"',
            'with mock.patch("a"):  '
            "# test-isolation: allowed — patches nothing of the code under test",
            "    pass",
        )
        err = self._refusal(host_repo, text, capsys)
        assert "[home-path]" in err
        assert cti.PATCH_REMEDY not in err

    def test_a_run_with_only_existing_kinds_prints_the_base_message_byte_for_byte(
        self, host_repo, capsys
    ):
        err = self._refusal(host_repo, f'P = "{HOME}/x"\n', capsys)
        assert err == (
            f'core/tools/test_a.py:1: [home-path] P = "{HOME}/x"\n'
            f"\n1 lines in 1 test files\n\n{cti.REMEDY}\n"
        )

    def test_the_module_docstring_lists_six_kinds(self):
        assert "six kinds" in cti.__doc__
        for kind in ("home-path", "home-lookup", "private-project", "commit", "patch", "bare-mock"):
            assert f"- `{kind}`:" in cti.__doc__
