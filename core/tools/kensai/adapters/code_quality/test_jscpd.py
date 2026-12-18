"""Exact clones retain both locations and cannot cross production/test populations."""
import json
from unittest.mock import create_autospec

import pytest

from kensai.adapters.code_quality.jscpd import Jscpd, jscpd_arguments
from kensai.domain.code_quality.effects import Files
from kensai.ports.code_quality import Processes, ProcessResult, Stage, AnalysisError
from kensai.domain.code_quality.model import Clone, InvalidOutput, SourceFile, Population

VERSION = "5.4.3"
STAGE = Stage("/stage", (("source000000.py", "src/a.py"), ("source000001.py", "src/b.py")))
SOURCE_A = SourceFile("src/a.py", "Python", Population.PRODUCTION, b"source one\n")
SOURCE_B = SourceFile("src/b.py", "Python", Population.PRODUCTION, b"source two is longer\n")


def clone_row(first="source000000.py", second="source000001.py", *, lines=7,
              first_range=(1, 7), second_range=(2, 8), kind="exact"):
    def side(name, span):
        return {"name": f"/stage/{name}", "start": span[0], "end": span[1],
                "startLoc": {"line": span[0]}, "endLoc": {"line": span[1]}}
    return {"format": "python", "kind": kind, "lines": lines, "tokens": 60,
            "firstFile": side(first, first_range), "secondFile": side(second, second_range)}


def report(rows=(), *, inventory=("source000000.py", "source000001.py"), sources=None,
           clones=None):
    return json.dumps({
        "duplicates": list(rows),
        "statistics": {"formats": {"python": {"sources": len(inventory)}},
                       "total": {"clones": len(rows) if clones is None else clones,
                                 "sources": len(inventory) if sources is None else sources}},
        "summary": {"files": [{"path": f"/stage/{name}", "format": "python"}
                              for name in inventory]},
    }).encode()


def analyzer(output, *, stage=STAGE):
    process = create_autospec(Processes, instance=True, spec_set=True)
    files = create_autospec(Files, instance=True, spec_set=True)
    files.stage.return_value = stage
    process.run.side_effect = [ProcessResult(0, f"jscpd {VERSION}\n", ""),
                               ProcessResult(0, "Found clones\n", "")]
    files.read.return_value = output
    return Jscpd(process=process, files=files, command=("jscpd",), version=VERSION), process, files


def test_size_and_clones_normalize_locations():
    adapter, _, _ = analyzer(report([clone_row()]))
    result = adapter.analyze((SOURCE_A, SOURCE_B))
    assert len(result) == 1
    assert (result[0].first_path, result[0].second_path, result[0].lines) == (
        "src/a.py", "src/b.py", 7)
    assert (result[0].first_start, result[0].first_end) == (1, 7)
    assert (result[0].second_start, result[0].second_end) == (2, 8)
    assert "mild" in result[0].definition and "5 lines" in result[0].definition
    assert "50 tokens" in result[0].definition


def test_mixed_populations_are_rejected_at_adapter_boundary():
    process = create_autospec(Processes, instance=True, spec_set=True)
    files = create_autospec(Files, instance=True, spec_set=True)
    with pytest.raises(AnalysisError, match="population"):
        Jscpd(process=process, files=files, command=("jscpd",), version=VERSION).analyze((
            SourceFile("a.py", "Python", Population.PRODUCTION, b"source"),
            SourceFile("b.py", "Python", Population.TEST, b"source")))
    process.run.assert_not_called()


@pytest.mark.parametrize("output", [
    b"bad", b"{}", b'{"statistics": {}, "duplicates": []}',
    b'{"statistics":{"total":{"clones":0,"sources":0}},"duplicates":[]}',
    b'{"statistics":{"total":{"clones":0,"sources":0}},"duplicates":{},"summary":{"files":[]}}',
    b'{"statistics":{"total":{"clones":0,"sources":0}},"duplicates":[],"summary":{"files":{}}}',
    b'{"statistics":{"total":{"clones":1,"sources":0}},"duplicates":[],"summary":{"files":[]}}',
    b'{"statistics":{"total":{"clones":true,"sources":0}},"duplicates":[],"summary":{"files":[]}}',
])
def test_partial_output_is_not_a_clean_duplication_result(output):
    adapter, _, files = analyzer(output)
    with pytest.raises(AnalysisError):
        adapter.analyze((SOURCE_A, SOURCE_B))
    files.release.assert_called_once()


def test_failed_or_incomplete_tool_output_is_not_clean_for_every_row_shape():
    for broken in ({"firstFile": {"name": "/stage/source000000.py", "start": "1", "end": 7}},
                   {"firstFile": {"name": "/stage/unstaged.py", "start": 1, "end": 7}},
                   {"lines": "7"}, {"lines": True}):
        row = clone_row()
        row.update({key: {**row[key], **value} if isinstance(value, dict) else value
                    for key, value in broken.items()})
        adapter, _, _ = analyzer(report([row]))
        with pytest.raises(AnalysisError):
            adapter.analyze((SOURCE_A, SOURCE_B))


@pytest.mark.parametrize("inventory", [
    ["source000000.py", "source000000.py"],
    ["source000000.py", "unstaged.py"],
    ["/stage/../elsewhere/source000000.py"],
])
def test_duplicate_source_inventory_is_not_a_complete_measurement(inventory):
    adapter, _, files = analyzer(report(inventory=inventory))
    with pytest.raises(AnalysisError, match="inventory"):
        adapter.analyze((SOURCE_A, SOURCE_B))
    files.release.assert_called_once_with(STAGE)


def test_rejected_clone_rows_mark_their_files_not_run_failure():
    third = SourceFile("src/c.py", "Python", Population.PRODUCTION, b"c\n")
    fourth = SourceFile("src/d.py", "Python", Population.PRODUCTION, b"d\n")
    stage = Stage("/stage", (("source000000.py", "src/a.py"), ("source000001.py", "src/b.py"),
                             ("source000002.py", "src/c.py"), ("source000003.py", "src/d.py")))
    names = tuple(name for name, _ in stage.names)
    valid = clone_row("source000000.py", "source000002.py")
    reversed_range = clone_row("source000000.py", "source000001.py", first_range=(9, 3))
    line_zero = clone_row("source000002.py", "source000003.py", second_range=(0, 4))
    adapter, _, _ = analyzer(report([valid, reversed_range, line_zero], inventory=names),
                             stage=stage)
    rows = adapter.analyze((SOURCE_A, SOURCE_B, third, fourth))
    clones = [row for row in rows if isinstance(row, Clone)]
    invalid = [row for row in rows if isinstance(row, InvalidOutput)]
    assert [(c.first_path, c.second_path) for c in clones] == [("src/a.py", "src/c.py")]
    assert sorted(entry.path for entry in invalid) == [
        "src/a.py", "src/b.py", "src/c.py", "src/d.py"]
    assert {(entry.tool, entry.version, entry.measure, entry.level) for entry in invalid} == {
        ("jscpd", "5.4.3", "duplication", "info")}
    by_path = {entry.path: entry.defect for entry in invalid}
    assert "9-3" in by_path["src/a.py"] and "9-3" in by_path["src/b.py"]
    assert "0-4" in by_path["src/c.py"] and "0-4" in by_path["src/d.py"]


def test_total_that_disagrees_with_rows_or_non_integer_location_still_fails():
    for output in (report([clone_row()], clones=2),
                   report([clone_row(first_range=("1", 7))])):
        adapter, _, _ = analyzer(output)
        with pytest.raises(AnalysisError):
            adapter.analyze((SOURCE_A, SOURCE_B))


def test_jscpd_runs_at_its_defaults_with_flags_only():
    adapter, process, files = analyzer(report([clone_row(lines=2, first_range=(1, 2),
                                                          second_range=(5, 6))]))
    rows = adapter.analyze((SOURCE_A, SOURCE_B))
    version, run = process.run.call_args_list
    assert version.args[0] == ("jscpd", "--version")
    command = run.args[0]
    assert command == ("jscpd", *jscpd_arguments(2, len(SOURCE_B.content)))
    assert command[command.index("--max-size") + 1] == str(len(SOURCE_B.content) + 1)
    assert command[command.index("--summary-top") + 1] == "2"
    for flag in ("--no-gitignore", "--absolute", "--silent", "--summary"):
        assert flag in command
    assert command[command.index("--pattern") + 1] == "source*"
    assert command[command.index("--reporters") + 1] == "json"
    for refused in ("--config", "--mode", "--min-lines", "--min-tokens", "--max-lines",
                    "--threshold", "--exit-code"):
        assert refused not in command
    files.write.assert_not_called()
    assert [row.lines for row in rows] == [2]


def test_jscpd_inventory_comes_from_the_summary():
    adapter, _, _ = analyzer(report(inventory=("source000000.py",)))
    assert adapter.analyze((SOURCE_A, SOURCE_B)) == ()
    for output in (report([clone_row(kind="similar")]),
                   report(inventory=("source000000.py",), sources=2)):
        adapter, _, _ = analyzer(output)
        with pytest.raises(AnalysisError):
            adapter.analyze((SOURCE_A, SOURCE_B))


def test_every_file_below_the_minimum_is_a_measured_empty_result():
    from kensai.adapters.code_quality.jscpd import NO_FILES_WARNING
    adapter, process, _ = analyzer(report(inventory=()))
    process.run.side_effect = [ProcessResult(0, "jscpd 5.4.3\n", ""),
                               ProcessResult(0, "", NO_FILES_WARNING + "\n")]
    assert adapter.analyze((SOURCE_A, SOURCE_B)) == ()
    for output in (report([clone_row()], inventory=()), report()):
        adapter, process, _ = analyzer(output)
        process.run.side_effect = [ProcessResult(0, "jscpd 5.4.3\n", ""),
                                   ProcessResult(0, "", NO_FILES_WARNING)]
        with pytest.raises(AnalysisError):
            adapter.analyze((SOURCE_A, SOURCE_B))
    adapter, process, _ = analyzer(report())
    process.run.side_effect = [ProcessResult(0, "jscpd 5.4.3\n", ""),
                               ProcessResult(0, "", "Warning: something else\n")]
    with pytest.raises(AnalysisError):
        adapter.analyze((SOURCE_A, SOURCE_B))
    process.run.side_effect = [ProcessResult(0, "jscpd 5.4.3\n", ""),
                               ProcessResult(None, "", "absent", not_installed=True)]
    from kensai.ports.code_quality import ToolNotInstalled
    with pytest.raises(ToolNotInstalled):
        adapter.analyze((SOURCE_A, SOURCE_B))


def _body(first, step, last, count=12):
    lines = [first.format(i=0, p="value")]
    lines += [step.format(i=i, p=f"v{i - 1}") for i in range(1, count)]
    return "".join(f"{line}\n" for line in lines) + last.replace("}}", "}")


SOURCES = {
    "Python": (".py", _body("def f(value):\n    v{i} = {p} + 1", "    v{i} = {p} + {i}",
                            "    return v11\n")),
    "JavaScript": (".js", _body("function f(value) {{\n  const v{i} = {p} + 1;",
                                "  const v{i} = {p} + {i};", "  return v11;\n}}\n")),
    "TypeScript": (".ts", _body("function f(value: number): number {{\n  const v{i} = {p} + 1;",
                                "  const v{i} = {p} + {i};", "  return v11;\n}}\n")),
    "Rust": (".rs", _body("fn f(value: i32) -> i32 {{\n  let v{i} = {p} + 1;",
                          "  let v{i} = {p} + {i};", "  return v11;\n}}\n")),
    "Swift": (".swift", _body("func f(_ value: Int) -> Int {{\n  let v{i} = {p} + 1",
                              "  let v{i} = {p} + {i}", "  return v11\n}}\n")),
    "Shell": (".sh", _body("f() {{\n  v{i}=$(({p} + 1))", "  v{i}=$(({p} + {i}))",
                           "  echo \"$v11\"\n}}\n")),
}


def real_tools(tmp_path):
    import os
    from kensai.adapters.code_quality.scc import Scc
    from kensai.adapters.code_quality.filesystem import LocalFiles
    from kensai.adapters.code_quality.process import LocalProcesses

    from shutil import which
    from kensai.adapters.code_quality.test_support import require_tool
    process = LocalProcesses(environment={"PATH": os.environ["PATH"]}, timeout=60)
    files = LocalFiles(base=tmp_path)
    scc = Scc(process=process, files=files, version="4.1.0",
              command=(require_tool("scc", "CODE_QUALITY_SCC", os.environ, which),))
    jscpd = Jscpd(process=process, files=files, version=VERSION,
                  command=(require_tool("jscpd", "CODE_QUALITY_JSCPD", os.environ, which),))
    return scc, jscpd, process, files


def real_analyzers(tmp_path):
    return real_tools(tmp_path)[:2]


@pytest.mark.parametrize("language", SOURCES)
def test_real_size_and_duplication_cover_every_language(tmp_path, language):
    suffix, text = SOURCES[language]
    sources = tuple(SourceFile(f"src/{name}{suffix}", language, Population.PRODUCTION,
                               text.encode()) for name in ("a", "b"))
    comment = "#" if language in ("Python", "Shell") else "//"
    control = SourceFile(f"src/control{suffix}", language, Population.PRODUCTION,
                         f"{comment} distinct control, below the minimum block\n".encode())
    scc, clones = real_analyzers(tmp_path)
    lines = text.count("\n")
    sizes = scc.analyze((*sources, control))
    assert {row.path: row.value for row in sizes if row.measure == "physical lines"} == {
        sources[0].path: lines, sources[1].path: lines, control.path: 1}
    matches = clones.analyze(sources)
    assert len(matches) == 1
    assert {matches[0].first_path, matches[0].second_path} == {source.path for source in sources}
    assert matches[0].lines >= 5
    assert clones.analyze((sources[0], control)) == ()


def test_duplicate_populations_do_not_cross(tmp_path):
    scc, clones = real_analyzers(tmp_path)
    text = SOURCES["Python"][1].encode()
    production = (SourceFile("src/a.py", "Python", Population.PRODUCTION, text),)
    tests = (SourceFile("tests/a.py", "Python", Population.TEST, text),)
    assert clones.analyze(production) == ()
    assert clones.analyze(tests) == ()


def test_real_empty_file_is_distinct_from_omitted_nonempty_source(tmp_path):
    scc, clones = real_analyzers(tmp_path)
    empty = SourceFile("src/empty.py", "Python", Population.PRODUCTION, b"")
    assert clones.analyze((empty,)) == ()
    assert [row.value for row in scc.analyze((empty,)) if row.measure == "physical lines"] == [0]


def test_real_tsx_embedded_javascript_is_one_candidate(tmp_path):
    _, analyzer = real_analyzers(tmp_path)
    source = SourceFile("view.tsx", "TypeScript", Population.PRODUCTION,
        b"export function View() { return <div onClick={() => alert('ok')}>Hi</div>; }\n")
    assert analyzer.analyze((source,)) == ()


def test_real_jscpd_contract_holds_on_5_4_3(tmp_path):
    from kensai.domain.code_quality.scope import EXTENSIONS
    _, _, process, files = real_tools(tmp_path)
    staged_formats = {".py": "python", ".js": "javascript", ".ts": "typescript",
                      ".tsx": "tsx", ".rs": "rust", ".swift": "swift", ".sh": "bash"}
    registered = {ext for extensions in EXTENSIONS.values() for ext in extensions}
    assert registered <= set(staged_formats) | {".mjs", ".cjs", ".mts", ".cts"}
    sources = []
    for language, (suffix, text) in SOURCES.items():
        sources.append(SourceFile(f"{language}{suffix}", language, Population.PRODUCTION,
                                  text.encode()))
    sources.append(SourceFile("view.tsx", "TypeScript", Population.PRODUCTION,
                              SOURCES["TypeScript"][1].encode()))
    for extension in (".mjs", ".cjs", ".mts", ".cts"):
        language = "JavaScript" if extension in (".mjs", ".cjs") else "TypeScript"
        sources.append(SourceFile(f"alias{extension}", language, Population.PRODUCTION,
                                  SOURCES[language][1].encode()))
    tiny = SourceFile("tiny.py", "Python", Population.PRODUCTION, b"x = 1\n")
    sources.append(tiny)
    largest = max(len(source.content) for source in sources)
    stage = files.stage(tuple(sources))
    try:
        result = process.run(("jscpd", *jscpd_arguments(len(sources), largest)), stage.path)
        assert (result.returncode, result.stderr) == (0, "")
        document = json.loads(files.read(stage.path, "jscpd-report.json"))
        names = dict(stage.names)
        inventory = {entry["path"].rsplit("/", 1)[1]: entry["format"]
                     for entry in document["summary"]["files"]}
        assert len(document["summary"]["files"]) == document["statistics"]["total"]["sources"]
        assert document["statistics"]["total"]["clones"] == len(document["duplicates"])
        tiny_name = next(name for name, path in names.items() if path == "tiny.py")
        assert tiny_name not in inventory
        for name, path in names.items():
            if name != tiny_name:
                expected = staged_formats["." + name.rsplit(".", 1)[1]]
                assert inventory[name] == expected, (path, inventory[name])
        assert {fmt for name, fmt in inventory.items() if name.endswith(".tsx")} == {"tsx"}
        for row in document["duplicates"]:
            assert row["kind"] == "exact"
            for side in ("firstFile", "secondFile"):
                assert row[side]["start"] == row[side]["startLoc"]["line"]
                assert row[side]["end"] == row[side]["endLoc"]["line"]
        # a file of exactly the declared --max-size is analysed; one byte over would be skipped
        exact = len(sources[0].content)
        again = process.run(("jscpd", *jscpd_arguments(len(sources), exact)), stage.path)
        assert again.returncode == 0
        inventory = json.loads(files.read(stage.path, "jscpd-report.json"))["summary"]["files"]
        assert any(entry["path"].endswith(next(
            name for name, path in names.items() if path == sources[0].path)) for entry in inventory)
    finally:
        files.release(stage)
