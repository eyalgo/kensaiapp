"""The real standalone CLI measures a disposable tracked checkout with local tools."""
from hashlib import sha256
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys

import pytest
from kensai.adapters.code_quality.test_support import require_tool


ROOT = Path(__file__).resolve().parents[3]
CLI = ROOT / "tools/kensai/entrypoints/code_quality.py"


def test_tool_identity_changes_when_installed_package_changes_behind_same_launcher(tmp_path):
    from kensai.adapters.code_quality.process import LocalProcesses
    from kensai.entrypoints.code_quality import tool_identities

    version = tmp_path / "installed-version"
    version.write_text("1.0.0")
    launcher = tmp_path / "analyzer.py"
    launcher.write_text(
        "from pathlib import Path\n"
        "print(Path(__file__).with_name('installed-version').read_text())\n"
    )
    manifest = {
        "tools": {"analyzer": {"version": "1.0.0",
                               "command": [sys.executable, str(launcher)]}},
        "runtimes": {},
        "parser_profile": "fixture",
        "parser_profiles": {"fixture": {"identity": "fixture", "command": [sys.executable]}},
    }
    process = LocalProcesses(environment=dict(os.environ), timeout=60)
    before = tool_identities(manifest, dict(os.environ), process=process, temporary=tmp_path)
    version.write_text("2.0.0")
    after = tool_identities(manifest, dict(os.environ), process=process, temporary=tmp_path)
    assert dict(before)["analyzer"] != dict(after)["analyzer"]


TOOL_VARIABLES = {"scc": "SCC", "jscpd": "JSCPD", "rust-code-analysis": "RCA",
                  "lizard": "LIZARD", "shellcheck": "SHELLCHECK"}
SHELL_TOOLS = ("scc", "jscpd", "shellcheck")


def make_checkout(tmp_path, *, tools=tuple(TOOL_VARIABLES), languages=("Python", "Shell"),
                  size_budget="report"):
    """A tracked checkout whose configuration names the tools it needs; each is required."""
    root = tmp_path / "product"
    root.mkdir()
    subprocess.run(["git", "init", "-q", str(root)], check=True)
    if "Python" in languages:
        (root / "a.py").write_text("def f(x):\n    return (lambda y: y if y else 0)(x)\n")
    if "Shell" in languages:
        (root / "a.sh").write_text("#!/usr/bin/env bash\nf() { echo $1; }\n")
    manifest = json.loads((ROOT / "templates/code-quality/tools.json").read_text())
    for name in tools:
        manifest["tools"][name]["command"] = [require_tool(
            name, f"CODE_QUALITY_{TOOL_VARIABLES[name]}", os.environ, shutil.which)]
    manifest["parser_profile"] = os.environ.get("CODE_QUALITY_PROFILE", "darwin-bash-3.2.57")
    (root / "tools.json").write_text(json.dumps(manifest))
    (root / "code-quality.json").write_text(json.dumps({
        "language_roots": {language: ["."] for language in languages}, "exclusions": [],
        "production_patterns": ["*"], "test_patterns": [], "tools_manifest": "tools.json",
        "size_budget": size_budget}))
    subprocess.run(["git", "-C", str(root), "add", "."], check=True)
    return root


def make_shell_checkout(tmp_path, *, size_budget="fail"):
    """A Shell-only checkout: the arm64 gate image's analyzers are enough."""
    return make_checkout(tmp_path, tools=SHELL_TOOLS, languages=("Shell",),
                         size_budget=size_budget)


def add_shell_file(root, path, lines):
    target = root / path
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text("#!/usr/bin/env bash\n" + "".join(f"echo {n}\n" for n in range(lines - 1)))
    subprocess.run(["git", "-C", str(root), "add", "."], check=True)


def run_cli(root, environment=None):
    return subprocess.run([sys.executable, str(CLI), "--config", "code-quality.json",
                           "--output", "artifacts/code-quality"], cwd=root,
                          env=environment, capture_output=True, text=True)


def test_real_cli_uses_only_declared_local_prerequisites(tmp_path):
    root = make_checkout(tmp_path)
    result = run_cli(root)
    assert result.returncode == 0, result.stderr
    report = json.loads((root / "artifacts/code-quality/report.json").read_text())
    assert report["outcome"] == "complete"
    assert report["identity"] and report["tools"] and report["revision"]
    assert {row["analyzer"] for row in report["results"]} >= {
        "scc", "jscpd", "rust-code-analysis", "ShellMetrics", "ShellCheck"}
    assert "Measurement complete." in (root / "artifacts/code-quality/summary.md").read_text()


def test_a_machine_shellmetrics_and_a_command_override_do_not_select_the_analyzer(tmp_path):
    root = make_shell_checkout(tmp_path)
    impostor = tmp_path / "bin/shellmetrics"
    impostor.parent.mkdir()
    # A shebang, so the impostor would run and leave its mark if anything picked it.
    impostor.write_text(f"#!/bin/sh\necho ran > '{tmp_path / 'IMPOSTOR'}'\nexit 1\n")
    impostor.chmod(0o755)
    manifest = json.loads((root / "tools.json").read_text())
    manifest["tools"]["shellmetrics"]["command"] = [str(impostor)]
    (root / "tools.json").write_text(json.dumps(manifest))
    path = str(impostor.parent) + os.pathsep + os.environ["PATH"]
    result = run_cli(root, environment={**os.environ, "PATH": path,
                                        "CODE_QUALITY_SHELLMETRICS": str(impostor)})
    assert result.returncode == 0, result.stderr
    report = json.loads((root / "artifacts/code-quality/report.json").read_text())
    assert [row["status"] for row in report["results"]
            if row["analyzer"] == "ShellMetrics" and row["sources"]] == ["measured"]
    packaged = ROOT / "tools/kensai/adapters/code_quality/vendor/shellmetrics"
    assert sha256(packaged.read_bytes()).hexdigest() in dict(report["tools"])["shellmetrics"]
    assert not (tmp_path / "IMPOSTOR").exists()


def test_real_cli_with_a_tool_off_path_reports_it_not_installed(tmp_path):
    root = make_checkout(tmp_path)
    manifest = json.loads((root / "tools.json").read_text())
    manifest["tools"]["scc"]["command"] = ["scc"]
    (root / "tools.json").write_text(json.dumps(manifest))
    restricted = tmp_path / "bin"
    restricted.mkdir()
    for name in ("git", "node", "bash"):
        (restricted / name).symlink_to(shutil.which(name))
    path = str(restricted) + os.pathsep + os.pathsep.join(("/usr/bin", "/bin"))
    assert shutil.which("scc", path=path) is None
    result = run_cli(root, environment={**os.environ, "PATH": path})
    assert result.returncode == 1, result.stderr
    report = json.loads((root / "artifacts/code-quality/report.json").read_text())
    assert report["outcome"] == "incomplete"
    assert all(row["status"] == "not-installed" and row["rows"] == []
               for row in report["results"] if row["analyzer"] == "scc" and row["sources"])
    assert any(row["status"] == "measured" for row in report["results"])
    assert report["gate"]["reasons"] == ["missing analyzer"]


def test_failed_cli_rerun_invalidates_prior_completion(tmp_path):
    root = make_checkout(tmp_path)
    assert run_cli(root).returncode == 0
    manifest = json.loads((root / "tools.json").read_text())
    manifest["tools"]["scc"]["version"] = "0.0.0"
    (root / "tools.json").write_text(json.dumps(manifest))
    result = run_cli(root)
    assert result.returncode == 1
    output = root / "artifacts/code-quality"
    assert not (output / "completion.json").exists()
    assert json.loads((output / "report.json").read_text())["outcome"] == "failed"


def test_help_states_the_exit_contract_in_the_published_words():
    result = subprocess.run([sys.executable, str(CLI), "--help"], capture_output=True, text=True)
    assert " ".join(result.stdout.split()).endswith(
        'The configuration\'s "size_budget" setting decides whether a production file over its '
        'size budget fails the measurement. "fail" fails it, and "report" lists the file without '
        'failing. A configuration with no "size_budget" setting, or with any other value, is '
        'refused before anything is measured. An analyzer that is not installed fails the '
        'measurement, whatever the setting. Where the setting is "fail", a production file whose '
        'size was not measured fails it too. Other invalid per-file tool output is reported as '
        'information and does not fail the measurement. Function size, complexity, duplication '
        'and ShellCheck findings never change the exit status. Exit 0 means the measurement '
        'finished and nothing failed it. A nonzero exit means the measurement could not finish, '
        'the configuration was refused, or a reason listed under Size budget in the summary '
        'failed it.')


PHANTOM = (
    '{\n"$CORE_DIR/tools/locked_python.sh" - "$INSTANCE_ROOT" <<\'PYEOF\'\nPYEOF\n} | {\n'
    'paths=()\n[ ${#paths[@]} -gt 0 ] || exit 0\n'
    'if ! "$GIT" -C "$product_path" rev-parse --git-dir >/dev/null 2>&1; then\n'
    '  directional="x"\nfi\n}\n')


def test_real_cli_reports_invalid_tool_output_as_information_and_exits_zero(tmp_path):
    root = make_checkout(tmp_path)
    (root / "phantom.sh").write_text(PHANTOM)
    subprocess.run(["git", "-C", str(root), "add", "."], check=True)
    result = run_cli(root)
    assert result.returncode == 0, result.stderr
    assert result.stdout.startswith(
        "Measurement incomplete because some tool output is invalid. Human summary: ")
    report = json.loads((root / "artifacts/code-quality/report.json").read_text())
    assert report["outcome"] == "complete"
    entries = [row for result_row in report["results"] for row in result_row["rows"]
               if row.get("status") == "tool-output-invalid"]
    assert [(row["tool"], row["version"], row["path"], row["measure"], row["level"])
            for row in entries] == [("ShellMetrics", "0.5.0", "phantom.sh", "functions", "info")]
    assert "paths=" in entries[0]["defect"] and "line 0" in entries[0]["defect"]
    summary = (root / "artifacts/code-quality/summary.md").read_text()
    assert "Info: functions was not measured for phantom.sh, production source." in summary
    assert (root / "artifacts/code-quality/completion.json").exists()


def test_manifest_without_a_declared_time_bound_is_refused(tmp_path):
    root = make_checkout(tmp_path)
    manifest = json.loads((root / "tools.json").read_text())
    manifest.pop("process_timeout_seconds", None)
    (root / "tools.json").write_text(json.dumps(manifest))
    result = run_cli(root)
    assert result.returncode == 1
    assert "process_timeout_seconds" in result.stderr


def test_the_declared_time_bound_reaches_the_analyzer_processes(tmp_path):
    root = make_checkout(tmp_path)
    manifest = json.loads((root / "tools.json").read_text())
    manifest["process_timeout_seconds"] = 0.001
    (root / "tools.json").write_text(json.dumps(manifest))
    result = run_cli(root)
    assert result.returncode == 1
    assert "timed out after 0.001 seconds" in result.stderr


def test_the_default_profile_follows_the_processor_where_the_manifest_names_one():
    # Layer 1: the arm64 gate image's Bash 5.2.21 is not the amd64 CI image's.
    from kensai.entrypoints.code_quality import default_profile
    manifest = json.loads((ROOT / "templates/code-quality/tools.json").read_text())
    defaults = manifest["default_profiles"]
    assert default_profile(defaults, "linux", "aarch64") == "linux-arm64-bash-5.2.21"
    assert default_profile(defaults, "linux", "x86_64") == "linux-bash-5.2.21"
    assert default_profile(defaults, "darwin", "arm64") == "darwin-bash-3.2.57"


NO_SETTING = (
    'Cannot use the scope configuration: code-quality.json has no "size_budget" setting, so '
    'nothing was measured. Add "size_budget": "fail" to make a production file over its size '
    'budget fail the measurement, or "size_budget": "report" to list such files without '
    'failing. Correct the configuration and run the measurement again.')


def report_of(root):
    return json.loads((root / "artifacts/code-quality/report.json").read_text())


def test_cli_refuses_a_configuration_without_a_setting(tmp_path):
    root = make_shell_checkout(tmp_path)
    configuration = json.loads((root / "code-quality.json").read_text())
    del configuration["size_budget"]
    (root / "code-quality.json").write_text(json.dumps(configuration))
    result = run_cli(root)
    assert result.returncode == 1
    assert result.stderr.strip() == NO_SETTING
    assert not (root / "artifacts/code-quality/report.json").exists()


def test_cli_refuses_another_setting(tmp_path):
    root = make_shell_checkout(tmp_path, size_budget="warn")
    result = run_cli(root)
    assert result.returncode == 1
    assert result.stderr.strip() == (
        'Cannot use the scope configuration: the "size_budget" setting is "warn", which is '
        'neither "fail" nor "report". Set it to "fail" to make a production file over its size '
        'budget fail the measurement, or to "report" to list such files without failing. '
        'Correct the configuration and run the measurement again.')
    assert not (root / "artifacts/code-quality/report.json").exists()


def test_cli_fails_on_a_breach_where_the_setting_is_fail(tmp_path):
    root = make_shell_checkout(tmp_path, size_budget="fail")
    add_shell_file(root, "big.sh", 401)
    result = run_cli(root)
    assert result.returncode == 1, result.stdout
    assert result.stdout.startswith("Measurement complete. Human summary: ")
    errors = result.stderr.splitlines()
    assert errors[0] == "This measurement fails."
    assert errors[1] == "big.sh has 401 lines, over the Shell file budget of 400 lines."
    assert errors[-1].startswith("The summary at ") and errors[-1].endswith(
        "summary.md lists each reason under Size budget.")
    assert len(errors) == 3
    gate = report_of(root)["gate"]
    assert gate["reasons"] == ["over budget"] and gate["fails"] is True
    assert [item["path"] for item in gate["breaches"]] == ["big.sh"]


def test_cli_reports_a_breach_where_the_setting_is_report(tmp_path):
    root = make_shell_checkout(tmp_path, size_budget="report")
    add_shell_file(root, "big.sh", 401)
    result = run_cli(root)
    assert result.returncode == 0, result.stderr
    assert result.stderr == ""
    assert result.stdout.splitlines()[1] == (
        "The size budget is set to report. A production file or a test file over its budget is "
        "listed under Size budget and does not fail this measurement.")
    summary = (root / "artifacts/code-quality/summary.md").read_text()
    assert "| big.sh | Shell | production | 0 | 401 | 400 | listed |" in summary
    assert report_of(root)["gate"]["reasons"] == []


def test_cli_passes_a_file_at_the_budget(tmp_path):
    root = make_shell_checkout(tmp_path, size_budget="fail")
    add_shell_file(root, "edge.sh", 400)
    result = run_cli(root)
    assert result.returncode == 0, result.stderr
    assert result.stdout.splitlines()[1] == (
        "No measured production file or test file is over its size budget. The size budget is "
        "set to fail.")


def test_cli_holds_a_test_file_to_its_own_budget_not_the_production_one(tmp_path):
    from kensai.domain.code_quality.scope import TEST_PATTERNS
    root = make_shell_checkout(tmp_path, size_budget="fail")
    configuration = json.loads((root / "code-quality.json").read_text())
    configuration["test_patterns"] = list(TEST_PATTERNS)
    configuration["production_patterns"] = ["*", *("!" + item for item in TEST_PATTERNS)]
    (root / "code-quality.json").write_text(json.dumps(configuration))
    add_shell_file(root, "tests/x.sh", 401)
    result = run_cli(root)
    assert result.returncode == 0, result.stderr
    assert report_of(root)["gate"]["breaches"] == []


def test_cli_with_scc_off_path_fails_naming_the_missing_analyzer(tmp_path):
    root = make_shell_checkout(tmp_path, size_budget="fail")
    manifest = json.loads((root / "tools.json").read_text())
    manifest["tools"]["scc"]["command"] = ["scc"]
    (root / "tools.json").write_text(json.dumps(manifest))
    restricted = tmp_path / "bin"
    restricted.mkdir()
    for name in ("git", "node", "bash"):
        (restricted / name).symlink_to(shutil.which(name))
    path = str(restricted) + os.pathsep + os.pathsep.join(("/usr/bin", "/bin"))
    assert shutil.which("scc", path=path) is None
    result = run_cli(root, environment={**os.environ, "PATH": path})
    assert result.returncode == 1
    errors = result.stderr.splitlines()
    assert errors[:2] == ["This measurement fails.",
                          "scc is not installed, and every analyzer is required."]
    assert "The size of a.sh was not measured. scc is not installed." in errors
    gate = report_of(root)["gate"]
    assert gate["reasons"] == ["missing analyzer", "size not measured"]
    assert gate["missing"] == ["scc"]


def test_the_command_takes_no_owners_mac_ask(tmp_path):
    """CP-2529: only the walk's step carries the owner's-Mac ask. The product's own command has
    no option for it, and the walk's variable in its environment lifts nothing."""
    from gate_suite import OWNERS_MAC_VARIABLE
    root = make_shell_checkout(tmp_path, size_budget="report")
    manifest = json.loads((root / "tools.json").read_text())
    manifest["tools"]["scc"]["command"] = ["not-installed-scc"]
    (root / "tools.json").write_text(json.dumps(manifest))
    result = run_cli(root, environment={**os.environ, OWNERS_MAC_VARIABLE: "1"})
    assert result.returncode == 1
    gate = report_of(root)["gate"]
    assert gate["owners_mac"] is False and gate["reasons"] == ["missing analyzer"]
    flagged = subprocess.run([sys.executable, str(CLI), "--config", "code-quality.json",
                              "--output", "artifacts/code-quality", "--gate-owners-mac"],
                             cwd=root, capture_output=True, text=True)
    assert flagged.returncode == 2 and "--gate-owners-mac" in flagged.stderr


def test_the_owners_mac_ask_reaches_the_collector_the_command_builds(tmp_path):
    from kensai.entrypoints.code_quality import build_collector
    root = make_shell_checkout(tmp_path)
    collector = build_collector(config_path=root / "code-quality.json", output=tmp_path / "out",
        environment=dict(os.environ), temporary=tmp_path, owners_mac=True)
    assert collector.run().gate.owners_mac is True
