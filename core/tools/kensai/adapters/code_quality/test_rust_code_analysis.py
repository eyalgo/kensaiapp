"""Function metrics keep each native scope's own CCN and source span."""
import json
from unittest.mock import create_autospec

import pytest

from kensai.adapters.code_quality.rust_code_analysis import RustCodeAnalysis
from kensai.domain.code_quality.effects import Files
from kensai.ports.code_quality import Processes, ProcessResult, Stage, AnalysisError
from kensai.domain.code_quality.model import (
    FunctionMetric, InvalidOutput, Population, SourceFile,
)


def space(name, start, end, ccn, children=()):
    return {"name": name, "start_line": start, "end_line": end, "kind": "function",
            "spaces": list(children), "metrics": {"cyclomatic": {"sum": ccn}}}


def test_nested_functions_keep_their_own_locations_and_metrics():
    process = create_autospec(Processes, instance=True, spec_set=True)
    files = create_autospec(Files, instance=True, spec_set=True)
    files.stage.return_value = Stage("/stage", (("source000000.py", "src/a.py"),))
    root = {"name": "./source000000.py", "kind": "unit", "spaces": [
        space("outer", 1, 6, 3, (space("inner", 2, 5, 2),))],
        "metrics": {"nom": {"total": 2}}}
    process.run.side_effect = [ProcessResult(0, "rust-code-analysis-cli 0.0.25", ""),
        ProcessResult(0, "{module:1} from (1, 1) to (7, 1)\n", ""),
        ProcessResult(0, json.dumps(root), "")]
    result = RustCodeAnalysis(process=process, files=files, command=("rca",),
                              version="0.0.25").analyze((SourceFile(
                                  "src/a.py", "Python", Population.PRODUCTION, b"source"),))
    assert [(row.name, row.start, row.end, row.size, row.cyclomatic) for row in result] == [
        ("outer", 1, 6, 6, 1), ("inner", 2, 5, 4, 2)]
    files.release.assert_called_once()


@pytest.mark.parametrize("dump,root", [
    ("{ERROR:1} from (1, 1) to (1, 2)", {}),
    ("{):8} from (1, 12) to (1, 12)", {}),
    ("{module:1} from (1, 1) to (2, 1)", {"name": "source000000.py", "kind": "unit", "spaces": [],
        "metrics": {"nom": {"total": 1, "closures": 0}}}),
])
def test_parse_errors_and_omitted_functions_fail(dump, root):
    process = create_autospec(Processes, instance=True, spec_set=True)
    files = create_autospec(Files, instance=True, spec_set=True)
    files.stage.return_value = Stage("/stage", (("source000000.py", "a.py"),))
    process.run.side_effect = [ProcessResult(0, "rust-code-analysis-cli 0.0.25", ""),
                               ProcessResult(0, dump, ""),
                               ProcessResult(0, json.dumps(root), "")]
    with pytest.raises(AnalysisError):
        RustCodeAnalysis(process=process, files=files, command=("rca",),
                         version="0.0.25").analyze((SourceFile(
                             "a.py", "Python", Population.PRODUCTION, b"source"),))


SAMPLES = {
    "Python": (
        "def outer(x):\n"
        "    def inner(y):\n"
        "        if y:\n"
        "            return 1\n"
        "        return 0\n"
        "    return inner(x)\n"
    ),
    "JavaScript": (
        "function outer(x) {\n"
        "  function inner(y) {\n"
        "    if (y) { return 1; }\n"
        "    return 0;\n"
        "  }\n"
        "  return inner(x);\n"
        "}\n"
    ),
    "TypeScript": (
        "function outer(x: number): number {\n"
        "  function inner(y: number): number {\n"
        "    if (y) { return 1; }\n"
        "    return 0;\n"
        "  }\n"
        "  return inner(x);\n"
        "}\n"
    ),
    "Rust": (
        "fn outer(x: i32) -> i32 {\n"
        "  fn inner(y: i32) -> i32 {\n"
        "    if y > 0 { return 1; }\n"
        "    return 0;\n"
        "  }\n"
        "  return inner(x);\n"
        "}\n"
    ),
}
EXTENSIONS = {"Python": (".py",), "JavaScript": (".js", ".mjs", ".cjs"),
              "TypeScript": (".ts", ".tsx", ".mts", ".cts"), "Rust": (".rs",)}


def real_analyzer(tmp_path):
    from shutil import which
    from kensai.adapters.code_quality.test_support import require_tool
    import os
    from kensai.adapters.code_quality.filesystem import LocalFiles
    from kensai.adapters.code_quality.process import LocalProcesses

    return RustCodeAnalysis(
        process=LocalProcesses(environment={"PATH": os.environ["PATH"]}, timeout=60),
        files=LocalFiles(base=tmp_path),
        command=(require_tool("rust-code-analysis", "CODE_QUALITY_RCA", os.environ, which),),
        version="0.0.25",
    )


@pytest.mark.parametrize("language,suffix", [(lang, suffix) for lang, values in EXTENSIONS.items()
                                            for suffix in values])
def test_real_functions_cover_all_five_languages_and_extensions(tmp_path, language, suffix):
    source = SourceFile(f"src/functions{suffix}", language, Population.PRODUCTION,
                        SAMPLES[language].encode())
    result = real_analyzer(tmp_path).analyze((source,))
    assert [(row.name, row.start, row.end, row.cyclomatic) for row in result] == [
        ("outer", 1, 6 if language == "Python" else 7, 1),
        ("inner", 2, 5, 2)]
    assert all(row.path == source.path for row in result)


@pytest.mark.parametrize("language,suffix,text", [
    ("Python", ".py", "# def pretend():\nx = 'def fake()'\n"),
    ("JavaScript", ".js", "// function pretend() {}\nconst x = 'function fake() {}';\n"),
    ("TypeScript", ".tsx", "// function pretend() {}\nconst x = <div>text</div>;\n"),
    ("Rust", ".rs", '// fn pretend() {}\nconst X: &str = "fn fake() {}";\n'),
])
def test_no_functions_is_a_measured_empty_collection(tmp_path, language, suffix, text):
    assert real_analyzer(tmp_path).analyze((SourceFile(
        f"src/empty{suffix}", language, Population.PRODUCTION, text.encode()),)) == ()


def test_real_invalid_input_cannot_return_function_metrics(tmp_path):
    with pytest.raises(AnalysisError):
        real_analyzer(tmp_path).analyze((SourceFile("bad.py", "Python", Population.PRODUCTION,
                                                  b"def broken(:\n    return 1\n"),))


@pytest.mark.parametrize("language,suffix,text,end", [
    ("Python", ".py", "async def f(x):\n    return (lambda y: y if y else 0)(x)\n", 2),
    ("JavaScript", ".js", "async function f(x) {\n  return ((y) => y ? y : 0)(x);\n}\n", 3),
    ("TypeScript", ".ts", (
        "async function f(x: number) {\n"
        "  return ((y: number) => y ? y : 0)(x);\n"
        "}\n"
    ), 3),
    ("Rust", ".rs", (
        "fn f(x: i32) -> i32 {\n"
        "  let g = |y| if y > 0 { y } else { 0 };\n"
        "  g(x)\n"
        "}\n"
    ), 4),
])
def test_async_and_closure_functions_have_separate_native_locations(
    tmp_path, language, suffix, text, end,
):
    result = real_analyzer(tmp_path).analyze((SourceFile(
        f"src/closure{suffix}", language, Population.PRODUCTION, text.encode()),))
    expected = ([("f", 1, end, 2)] if language == "Python" else
                [("f", 1, end, 1), ("<anonymous>", 2, 2, 2)])
    assert [(row.name, row.start, row.end, row.cyclomatic) for row in result] == expected


def test_python_lambda_counts_in_its_enclosing_function():
    process = create_autospec(Processes, instance=True, spec_set=True)
    files = create_autospec(Files, instance=True, spec_set=True)
    files.stage.return_value = Stage("/stage", (("source000000.py", "a.py"),))
    root = {"name": "source000000.py", "kind": "unit", "spaces": [space("f", 1, 2, 2)],
            "metrics": {"nom": {"total": 2, "closures": 1}}}
    process.run.side_effect = [ProcessResult(0, "0.0.25", ""),
        ProcessResult(0, "{module:1} from (1, 1) to (3, 1)", ""),
        ProcessResult(0, json.dumps(root), "")]
    result = RustCodeAnalysis(
        process=process, files=files, command=("rca",), version="0.0.25"
    ).analyze(
        (
            SourceFile(
                "a.py",
                "Python",
                Population.PRODUCTION,
                b"def f(x):\n    return lambda: x if x else 0\n",
            ),
        )
    )
    assert [(row.name, row.start, row.end, row.size, row.cyclomatic) for row in result] == [
        ("f", 1, 2, 2, 2)]


def test_collectors_not_installed_are_not_measured():
    from kensai.ports.code_quality import ToolNotInstalled
    process = create_autospec(Processes, instance=True, spec_set=True)
    files = create_autospec(Files, instance=True, spec_set=True)
    files.stage.return_value = Stage("/stage", (("source000000.py", "a.py"),))
    process.run.return_value = ProcessResult(None, "", "absent", not_installed=True)
    with pytest.raises(ToolNotInstalled):
        RustCodeAnalysis(process=process, files=files, command=("rca",),
                         version="0.0.25").analyze((SourceFile(
            "a.py", "Python", Population.PRODUCTION, b"pass\n"),))


@pytest.mark.parametrize("content", [b"", b"\n\n"])
def test_real_empty_source_has_no_functions(tmp_path, content):
    assert real_analyzer(tmp_path).analyze((SourceFile(
        "empty.py", "Python", Population.PRODUCTION, content),)) == ()


def test_tree_source_payload_is_not_an_error_node():
    from kensai.adapters.code_quality.rust_code_analysis import _check_tree
    _check_tree("{module:1} from (1, 1) to (2, 1)\n"
                "  └─ {string_content:232} from (1, 2) to (1, 40) : "
                "{ERROR:1} from (1, 1) to (1, 2)\n")


def _two_file_run(bad_root):
    """A population of a file whose output is rejected and a file that measures cleanly."""
    process = create_autospec(Processes, instance=True, spec_set=True)
    files = create_autospec(Files, instance=True, spec_set=True)
    files.stage.return_value = Stage("/stage", (("source000000.py", "src/bad.py"),
                                                ("source000001.py", "src/good.py")))
    good = {"name": "source000001.py", "kind": "unit", "spaces": [space("ok", 1, 3, 2)],
            "metrics": {"nom": {"total": 1}}}
    tree = ProcessResult(0, "{module:1} from (1, 1) to (4, 1)\n", "")
    process.run.side_effect = [ProcessResult(0, "rust-code-analysis-cli 0.0.25", ""),
        tree, ProcessResult(0, json.dumps(bad_root), ""),
        tree, ProcessResult(0, json.dumps(good), "")]
    sources = tuple(SourceFile(path, "Python", Population.PRODUCTION, b"source")
                    for path in ("src/bad.py", "src/good.py"))
    return RustCodeAnalysis(process=process, files=files, command=("rca",),
                            version="0.0.25"), sources


def _bad_unit(function_space, total=1):
    return {"name": "source000000.py", "kind": "unit", "spaces": [function_space],
            "metrics": {"nom": {"total": total}}}


@pytest.mark.parametrize("bad_root,defect", [
    (_bad_unit(space("zero_line", 0, 3, 1)), "line"),
    (_bad_unit(space("reversed", 5, 3, 1)), "line"),
    (_bad_unit(space("no_branches", 1, 3, 0)), "cyclomatic"),
    (_bad_unit(space("outer", 1, 6, 3, (space("inner", 2, 5, -1),)), total=2), "cyclomatic"),
    (_bad_unit(space("swallowed", 1, 6, 2, (space("inner", 2, 5, 2),)), total=2), "own-scope"),
    (_bad_unit(space("fine", 1, 3, 1), total=-1), "negative"),
], ids=["start-below-1", "end-before-start", "ccn-below-1", "negative-child-ccn",
        "own-scope-ccn-below-1", "negative-metric"])
def test_rejected_function_rows_mark_their_file_not_run_failure(bad_root, defect):
    analyzer, sources = _two_file_run(bad_root)
    result = analyzer.analyze(sources)
    invalid = [row for row in result if isinstance(row, InvalidOutput)]
    measured = [row for row in result if isinstance(row, FunctionMetric)]
    assert [(row.tool, row.version, row.path, row.measure, row.level) for row in invalid] == [
        ("rust-code-analysis", "0.0.25", "src/bad.py", "functions", "info")]
    assert defect in invalid[0].defect
    assert [(row.path, row.name) for row in measured] == [("src/good.py", "ok")]


def test_a_wrongly_typed_function_row_still_fails():
    analyzer, sources = _two_file_run(_bad_unit(space("typed", "1", 3, 1)))
    with pytest.raises(AnalysisError):
        analyzer.analyze(sources)


@pytest.mark.parametrize("malformed", [space("typed", "1", 3, 1),
                                       {"kind": "function"}, None])
def test_invalid_function_does_not_hide_a_malformed_sibling(malformed):
    """CP-2273 keeps wrong types and missing structure fatal beside invalid values."""
    root = _bad_unit(space("invalid", 0, 3, 1), total=2)
    root["spaces"].append(malformed)
    analyzer, sources = _two_file_run(root)
    with pytest.raises(AnalysisError):
        analyzer.analyze(sources)
