"""Process outcomes preserve missing, timeout and unsuccessful execution as failures."""
from unittest.mock import create_autospec

import pytest

from kensai.adapters.code_quality.process import checked_run, require_version
from kensai.ports.code_quality import Processes, ProcessResult, AnalysisError


def test_failed_or_incomplete_tool_output_is_not_clean():
    process = create_autospec(Processes, spec_set=True, instance=True)
    for result in (ProcessResult(1, "failure", ""), ProcessResult(1, "", "bad"),
                   ProcessResult(0, "", "bad"),
                   ProcessResult(None, "", "missing executable"),
                   ProcessResult(None, "", "timeout")):
        process.run.return_value = result
        with pytest.raises(AnalysisError):
            checked_run(process, ("tool",), "/stage")
    process.run.return_value = ProcessResult(0, "version 0.1.1\n", "")
    with pytest.raises(AnalysisError, match="version"):
        require_version(process, ("tool",), "0.1.0", "/stage")
    process.run.return_value = ProcessResult(0, "tool version 0.1.0\n", "")
    require_version(process, ("tool",), "0.1.0", "/stage")


def test_real_process_reports_missing_and_sanitizes_environment(tmp_path):
    from kensai.adapters.code_quality.process import LocalProcesses
    import sys

    process = LocalProcesses(environment={"PATH": "", "BASH_ENV": "must-not-cross"}, timeout=5)
    missing = process.run((str(tmp_path / "absent"),), str(tmp_path))
    assert missing.returncode is None and missing.stderr
    result = process.run((sys.executable, "-c", "import os; print(os.environ.get('BASH_ENV'))"),
                         str(tmp_path))
    assert result.returncode == 0
    assert result.stdout == "None\n"


def test_executable_not_found_is_not_installed():
    from kensai.ports.code_quality import ToolNotInstalled
    process = create_autospec(Processes, spec_set=True, instance=True)
    process.run.return_value = ProcessResult(None, "", "absent", not_installed=True)
    with pytest.raises(ToolNotInstalled, match="tool"):
        checked_run(process, ("tool",), "/stage")
    process.run.return_value = ProcessResult(None, "", "timeout")
    with pytest.raises(AnalysisError):
        checked_run(process, ("tool",), "/stage")


def test_real_tool_tests_skip_when_the_tool_is_absent():
    from kensai.adapters.code_quality.test_support import require_tool
    for environment, lookup in (({}, lambda _: "/tool"),
                                ({"CODE_QUALITY_SCC": "scc"}, lambda _: None)):
        with pytest.raises(pytest.skip.Exception, match="scc.*CODE_QUALITY_SCC"):
            require_tool("scc", "CODE_QUALITY_SCC", environment, lookup)
    assert require_tool("scc", "CODE_QUALITY_SCC", {"CODE_QUALITY_SCC": "scc"},
                        lambda _: "/tool") == "/tool"


def test_declared_time_bound_reaches_the_process(tmp_path):
    import sys
    from kensai.adapters.code_quality.process import LocalProcesses, declared_timeout

    manifest = {"process_timeout_seconds": 0.5}
    assert declared_timeout(manifest) == 0.5
    process = LocalProcesses(environment={"PATH": ""}, timeout=declared_timeout(manifest))
    started = process.run((sys.executable, "-c", "import time; time.sleep(30)"), str(tmp_path))
    assert started.returncode is None and not started.not_installed
    with pytest.raises(AnalysisError):
        checked_run(process, (sys.executable, "-c", "import time; time.sleep(30)"), str(tmp_path))
    probe = process.run((sys.executable, "-c",
        "import os; print(os.environ.get('NODE_OPTIONS'), sorted(os.environ))"), str(tmp_path))
    assert probe.stdout.startswith("None ") and "heap" not in probe.stdout


@pytest.mark.parametrize("manifest", [{}, {"process_timeout_seconds": 0},
                                      {"process_timeout_seconds": "120"},
                                      {"process_timeout_seconds": True}])
def test_a_manifest_without_a_usable_time_bound_is_refused(manifest):
    from kensai.adapters.code_quality.process import declared_timeout
    with pytest.raises(AnalysisError, match="process_timeout_seconds"):
        declared_timeout(manifest)
