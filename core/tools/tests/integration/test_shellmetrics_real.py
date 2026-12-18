"""ShellMetrics contract at its owning test layer."""
from hashlib import sha256
import json
import os
from pathlib import Path
import shlex
from unittest.mock import create_autospec
import pytest
from kensai.adapters.code_quality.shellmetrics import ShellMetrics
from kensai.domain.code_quality.model import FunctionMetric, InvalidOutput, SourceFile, Population
from kensai.domain.code_quality.effects import Files
from kensai.ports.code_quality import Processes, ProcessResult, Stage, AnalysisError

from testing.shellmetrics_cases import PHANTOM_FIXTURE

TOOL_HASH = "3e441936e204ca655c8551e73402d57c6e5b3cf995f2664320404a79959647da"


IDENTITY = "GNU bash, version 3.2.57(1)-release (arm64-apple-darwin25)"

PACKAGED = str(Path(__file__).resolve().parents[2] / "kensai/adapters/code_quality/vendor/shellmetrics")


def real_analyzer(tmp_path, *, identity=None, environment=None):
    from kensai.adapters.code_quality.filesystem import LocalFiles
    from kensai.adapters.code_quality.process import LocalProcesses
    from shutil import which
    from kensai.adapters.code_quality.test_support import require_tool
    fixture = json.loads((Path(__file__).resolve().parents[2] / "kensai/adapters/code_quality/fixtures/shell_profiles.json").read_text())
    profile = os.environ.get("CODE_QUALITY_PROFILE")
    if profile not in fixture["profiles"]:
        pytest.skip("parser profile unavailable: set CODE_QUALITY_PROFILE")
    return ShellMetrics(
        process=LocalProcesses(environment=environment or {"PATH": os.environ["PATH"]}, timeout=60),
        files=LocalFiles(base=tmp_path),
        parser=(require_tool("Bash", "CODE_QUALITY_BASH", os.environ, which),),
        parser_identity=identity or fixture["profiles"][profile],
        tool=PACKAGED,
        tool_hash=TOOL_HASH,
    )


def test_real_shell_metrics_are_repeatable_for_each_pinned_profile(tmp_path):
    fixture = json.loads((Path(__file__).resolve().parents[2] / "kensai/adapters/code_quality/fixtures/shell_profiles.json").read_text())
    source = SourceFile(
        "src/profile.sh", "Shell", Population.PRODUCTION, fixture["source"].encode())
    analyzer = real_analyzer(tmp_path)
    first = analyzer.analyze((source,))
    second = analyzer.analyze((source,))
    assert first == second
    assert [[row.name, row.start, row.size, row.cyclomatic] for row in first] == fixture["expected"]
    assert all(row.end is None for row in first)
    assert all(row.size_definition == "ShellMetrics logical lines (LLOC)" for row in first)


def test_analysis_never_triggers_fixture_side_effects(tmp_path):
    sentinel = shlex.quote(str(tmp_path / "SENTINEL"))
    source = (f"printf top > {sentinel}\n"
              f"value=$(printf substitution > {sentinel})\n"
              f"f() {{ printf called > {sentinel}; }}\nf\n"
              f"cat <<EOF\n$(printf heredoc > {sentinel})\nEOF\n"
              f"cat <(printf process > {sentinel})\n"
              f"g() {{ :; }} > {sentinel}\n"
              f"literal='$(printf quoted > {sentinel}); }}'\n"
              f'escaped="literal \\" $(printf expansion > {sentinel})"\n')
    analyzer = real_analyzer(tmp_path)
    rows = analyzer.analyze((SourceFile("src/name ' ; $(touch filename-sentinel).sh", "Shell",
                                       Population.PRODUCTION, source.encode()),))
    assert {row.name for row in rows} == {"f", "g"}
    assert not (tmp_path / "SENTINEL").exists()
    assert not (tmp_path / "filename-sentinel").exists()
    with pytest.raises(AnalysisError):
        analyzer.analyze((SourceFile("escape.sh", "Shell", Population.PRODUCTION,
                                    f"}}\nprintf escaped > {sentinel}\n".encode()),))
    assert not (tmp_path / "SENTINEL").exists()


def test_shell_runtime_mismatch_is_not_a_fallback(tmp_path):
    sentinel = tmp_path / "STARTUP"
    startup = tmp_path / "startup.sh"
    startup.write_text(f"printf startup > {shlex.quote(str(sentinel))}\n")
    environment = {"PATH": os.environ["PATH"], "BASH_ENV": str(startup), "ENV": str(startup)}
    source = SourceFile("f.sh", "Shell", Population.PRODUCTION, b"f() { :; }\n")
    assert real_analyzer(tmp_path, environment=environment).analyze((source,))
    assert not sentinel.exists()
    with pytest.raises(AnalysisError, match="profile"):
        real_analyzer(
            tmp_path, identity="GNU bash, version 0.0.0", environment=environment,
        ).analyze((source,))
    assert not sentinel.exists()


def test_function_text_inside_literals_is_not_a_function(tmp_path):
    source = b"cat <<'EOF'\nfake() {\n  :\n}\nEOF\nreal() { :; }\n"
    rows = real_analyzer(tmp_path).analyze((
        SourceFile("literal.sh", "Shell", Population.PRODUCTION, source),))
    assert [(row.name, row.start) for row in rows] == [("real", 6)]


FIXTURES = Path(__file__).resolve().parents[2] / "kensai/adapters/code_quality/fixtures"
PROBE = b"probe() {\n  printf '%s\\n' 'fn main() {\n    :\n}'\n  :\n}\n"


def csv_and_adapter(tmp_path, content, expected):
    import csv
    import io
    import subprocess
    analyzer = real_analyzer(tmp_path)
    path = tmp_path / "input.sh"
    path.write_bytes(content)
    csv_run = subprocess.run([os.environ["CODE_QUALITY_BASH"], "--noprofile", "--norc",
        PACKAGED, "--shell", "-", "--csv", str(path)],
        capture_output=True, text=True, env={"PATH": os.environ["PATH"]}, check=True)
    assert not csv_run.stderr
    rows = list(csv.DictReader(io.StringIO(csv_run.stdout)))
    actual = {(row["func"], int(row["lineno"])) for row in rows
              if row["func"] not in ("<begin>", "<main>", "<end>")}
    assert actual == set(expected), csv_run.stdout
    measured = analyzer.analyze((SourceFile("input.sh", "Shell", Population.TEST, content),))
    assert all(isinstance(row, FunctionMetric) for row in measured)
    assert {(row.name, row.start) for row in measured} == set(expected)


def test_probe_csv_and_adapter_keep_the_enclosing_function(tmp_path):
    csv_and_adapter(tmp_path, PROBE, {("probe", 1)})


def test_reader_csv_and_adapter_keep_the_original_declaration(tmp_path):
    # Exact acceptance bytes required by CP-2724; names inside this data are load-bearing.
    content = (FIXTURES / "test_quoted_source.txt").read_bytes()
    metadata = json.loads((FIXTURES / "shell_quoted.json").read_text())
    assert sha256(content).hexdigest() == metadata["reader_sha256"]
    import re
    expected = {(match[1].decode(), index) for index, line in enumerate(content.splitlines(), 1)
                if (match := re.fullmatch(rb"([a-zA-Z_][a-zA-Z_0-9]*)\(\) \{", line))}
    assert ("test_build_script_reads_stay_excluded", 2311) in expected
    csv_and_adapter(tmp_path, content, expected)


@pytest.mark.parametrize("case", json.loads((FIXTURES / "shell_quoted.json").read_text())["variants"],
                         ids=lambda case: case["name"])
def test_quoted_data_does_not_change_structural_marks(tmp_path, case):
    csv_and_adapter(tmp_path, case["source"].encode(), {tuple(row) for row in case["expected"]})


def test_array_assignment_is_not_a_function(tmp_path):
    csv_and_adapter(tmp_path, PHANTOM_FIXTURE, set())
    rows = real_analyzer(tmp_path).analyze((
        SourceFile("array.sh", "Shell", Population.PRODUCTION, PHANTOM_FIXTURE),
        SourceFile("clean.sh", "Shell", Population.PRODUCTION, b"f() { :; }\n")))
    assert not any(isinstance(row, InvalidOutput) for row in rows)
    assert [(row.path, row.name) for row in rows] == [("clean.sh", "f")]


@pytest.mark.parametrize("delimiter", ["END-DATA", "END DATA", ""])
def test_quoted_heredoc_delimiter_keeps_real_functions(tmp_path, delimiter):
    content = (f"outer() {{\n  cat <<'{delimiter}'\nfunction fake() {{\n}}\n"
               f"{delimiter}\n}}\nafter() {{ :; }}\n").encode()
    csv_and_adapter(tmp_path, content, {("outer", 1), ("after", 7)})
