"""Unit contracts for the name of a production file's test file."""
import pytest

from kensai.domain.mirror_tests import MirrorNames, is_mirror_test, mirror_test_names


def test_a_python_file_is_mirrored_by_test_stem_or_test_folder_stem():
    assert mirror_test_names("core/tools/kensai/adapters/git.py", "Python") == MirrorNames(
        ("test_git.py", "test_adapters_git.py"), None)


def test_a_file_at_the_top_has_no_folder_name():
    assert mirror_test_names("git.py", "Python") == MirrorNames(("test_git.py",), None)


def test_a_javascript_file_is_mirrored_by_its_three_test_extensions():
    assert mirror_test_names("src/parse.mjs", "JavaScript") == MirrorNames(
        ("parse.test.js", "parse.test.mjs", "parse.test.cjs"), None)


def test_a_typescript_file_is_mirrored_by_test_ts_and_test_tsx():
    assert mirror_test_names("src/View.tsx", "TypeScript") == MirrorNames(
        ("View.test.ts", "View.test.tsx"), None)
    assert not is_mirror_test("src/View.spec.ts", "src/View.tsx", "TypeScript")


def test_a_swift_file_is_mirrored_by_stem_tests():
    assert mirror_test_names("Sources/App/Parser.swift", "Swift") == MirrorNames(
        ("ParserTests.swift",), None)


@pytest.mark.parametrize("module, tests", [
    ("src/error.rs", "src/error/tests.rs"),
    ("src/parse/mod.rs", "src/parse/tests.rs"),
    ("error.rs", "error/tests.rs"),
])
def test_a_rust_module_is_mirrored_by_tests_rs_in_its_folder(module, tests):
    assert mirror_test_names(module, "Rust") == MirrorNames((), tests)
    assert is_mirror_test(tests, module, "Rust")
    assert not is_mirror_test("other/tests.rs", module, "Rust")


def test_a_shell_file_has_no_mirror():
    assert mirror_test_names("core/tools/pin_run.sh", "Shell") is None
    assert not is_mirror_test("tests/test_pin_run.py", "core/tools/pin_run.sh", "Shell")


def test_a_test_file_in_any_folder_matches_by_name():
    subject = "core/tools/kensai/adapters/git.py"
    assert is_mirror_test("core/tools/tests/unit/test_git.py", subject, "Python")
    assert is_mirror_test("elsewhere/test_adapters_git.py", subject, "Python")
    assert not is_mirror_test("core/tools/tests/unit/test_git_index.py", subject, "Python")


def test_an_unregistered_language_is_refused():
    with pytest.raises(ValueError, match="Cobol"):
        mirror_test_names("a.cbl", "Cobol")
