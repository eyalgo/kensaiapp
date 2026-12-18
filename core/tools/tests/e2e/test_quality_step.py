"""Content-addressed evidence survives worktree cleanup and rejects partial/corrupt reports."""
from hashlib import sha256
import json
import os
from pathlib import Path
import shutil
import subprocess
from types import SimpleNamespace
from unittest.mock import create_autospec

import pytest

from kensai.adapters.git import CommandLineGit
from kensai.adapters.process_runner import SubprocessRunner
from kensai.adapters.quality_step import LocalQualityStep
from kensai.entrypoints.code_quality import build_collector
from kensai.ports.git import Git, GitError
from test_code_quality import add_shell_file, make_checkout, make_shell_checkout

DEFAULT_CONFIG = Path(__file__).resolve().parents[3] / "templates/code-quality/code-quality.json"


def commit_all(repo):
    """Commit what the fixture holds and return the commit, which stands as the change's base."""
    def git(*arguments):
        return subprocess.run(["git", "-C", str(repo), "-c", "user.name=fixture",
            "-c", "user.email=fixture@example.invalid", "-c", "core.hooksPath=/dev/null",
            *arguments], capture_output=True, text=True, check=True).stdout.strip()
    git("add", ".")
    git("commit", "-qm", "fixture", "--allow-empty")
    return git("rev-parse", "HEAD")


def git_with_base(base="0" * 40):
    """A git whose merge base is `base`; the default is read by no case with a file over budget."""
    git = create_autospec(Git, spec_set=True, instance=True)
    git.merge_base.return_value = base
    return git


def real_git():
    return CommandLineGit(runner=SubprocessRunner(), program=Path(shutil.which("git")),
                          env=os.environ)


@pytest.mark.parametrize("artifacts", [[], "invalid", None])
def test_malformed_completion_is_not_reusable_evidence(tmp_path, artifacts):
    """CP-2268: incomplete evidence asks for fresh measurement instead of crashing resume."""
    (tmp_path / "report.json").write_text(json.dumps({
        "identity": "snapshot", "outcome": "complete"}))
    (tmp_path / "completion.json").write_text(json.dumps({
        "identity": "snapshot", "outcome": "complete", "artifacts": artifacts}))
    assert not LocalQualityStep._matching(tmp_path, "snapshot")


def test_real_quality_step_reentry_preserves_report_identity(tmp_path):
    root = make_checkout(tmp_path)
    instance = tmp_path / "instance"
    change = SimpleNamespace(
        project="example", key="2026-12-05_quality", instance_root=str(instance)
    )
    resolver = create_autospec(lambda change: None, spec_set=True)
    resolver.return_value = {"kind": "external", "product_path": str(root),
        "product_repo": str(root), "product_worktree": str(root), "instance_repo": str(instance)}
    import os
    quality = LocalQualityStep(
        default_config=DEFAULT_CONFIG, resolve=resolver, runtime=build_collector,
        environment=dict(os.environ), git=git_with_base())
    first = quality.run(change)
    assert first.completed, first.diagnostic
    assert first.outcome == "complete"
    assert quality.valid(change)
    second = quality.run(change)
    assert second.identity == first.identity and second.reused
    report = Path(first.report)
    assert report.is_relative_to(instance / "system/logs/code-quality")
    (root / "a.py").write_text("def changed():\n    return 3\n")
    assert not quality.valid(change)
    third = quality.run(change)
    assert third.completed and third.identity != first.identity and not third.reused
    assert report.exists()
    Path(third.summary).unlink()
    assert not quality.valid(change)


def step_for(root, instance, runtime=build_collector, git=None):
    resolver = create_autospec(lambda change: None, spec_set=True)
    resolver.return_value = {"kind": "external", "product_path": str(root),
        "product_repo": str(root), "product_worktree": str(root), "instance_repo": str(instance)}
    return LocalQualityStep(
        default_config=DEFAULT_CONFIG, resolve=resolver, runtime=runtime,
        environment=dict(os.environ), git=git or git_with_base())


def take_scc_off_the_path(root):
    manifest = json.loads((root / "tools.json").read_text())
    manifest["tools"]["scc"]["command"] = ["not-installed-scc"]
    (root / "tools.json").write_text(json.dumps(manifest))


CHANGE = SimpleNamespace(project="example", key="2026-12-05_quality")


def test_absent_tool_completes_only_under_the_ask_and_is_never_matching_evidence(tmp_path):
    root = make_shell_checkout(tmp_path, size_budget="report")
    take_scc_off_the_path(root)
    quality = step_for(root, tmp_path)
    refused = quality.run(CHANGE)
    assert not refused.completed and refused.outcome == "incomplete"
    assert "scc is not installed, and every analyzer is required." in refused.diagnostic
    asked = quality.run(CHANGE, owners_mac=True)
    assert asked.completed and asked.outcome == "incomplete" and not asked.diagnostic
    assert "scc" in Path(asked.summary).read_text()
    assert not quality.valid(CHANGE)


def test_a_missing_size_analyzer_under_fail_completes_only_under_the_ask(tmp_path):
    """CP-2527, CP-2528 and the spec's example: scc missing, setting fail. Without the ask the
    step fails for the analyzer and for each production file it left unmeasured; with the ask
    both are reported as not measured and the step does not fail."""
    root = make_shell_checkout(tmp_path, size_budget="fail")
    take_scc_off_the_path(root)
    quality = step_for(root, tmp_path)
    refused = quality.run(CHANGE)
    assert not refused.completed
    assert refused.diagnostic == (
        "This measurement fails. scc is not installed, and every analyzer is required. "
        "The size of a.sh was not measured. scc is not installed. "
        f"The summary at {refused.summary} lists each reason under Size budget.")
    asked = quality.run(CHANGE, owners_mac=True)
    assert asked.completed and asked.outcome == "incomplete" and not asked.diagnostic
    assert "| a.sh | Shell | scc is not installed. |" in Path(asked.summary).read_text()
    assert not quality.valid(CHANGE)


def test_the_ask_reaches_the_runtime(tmp_path):
    root = make_shell_checkout(tmp_path)
    runtime = create_autospec(build_collector, spec_set=True, side_effect=build_collector)
    quality = step_for(root, tmp_path, runtime)
    quality.run(CHANGE)
    assert {call.kwargs["owners_mac"] for call in runtime.call_args_list} == {False}
    runtime.reset_mock()
    quality.run(CHANGE, owners_mac=True)
    assert {call.kwargs["owners_mac"] for call in runtime.call_args_list} == {True}


def test_a_passing_measurement_is_reused_by_the_real_step(tmp_path):
    root = make_shell_checkout(tmp_path, size_budget="fail")
    quality = step_for(root, tmp_path)
    first = quality.run(CHANGE)
    assert first.completed, first.diagnostic
    assert quality.valid(CHANGE)
    second = quality.run(CHANGE)
    assert second.reused and second.identity == first.identity


def test_a_failing_verdict_is_not_completed(tmp_path):
    root = make_shell_checkout(tmp_path, size_budget="fail")
    base = commit_all(root)
    add_shell_file(root, "big.sh", 401)
    result = step_for(root, tmp_path, git=git_with_base(base)).run(CHANGE)
    assert not result.completed and result.outcome == "complete"
    assert result.diagnostic == (
        "This measurement fails. big.sh has 401 lines, over the Shell file budget of 400 lines, "
        "and the change's base does not hold it. "
        f"The summary at {result.summary} lists each reason under Size budget.")


def test_a_failing_report_is_never_reused(tmp_path):
    root = make_shell_checkout(tmp_path, size_budget="fail")
    base = commit_all(root)
    add_shell_file(root, "big.sh", 401)
    runtime = create_autospec(build_collector, spec_set=True, side_effect=build_collector)
    quality = step_for(root, tmp_path, runtime, git=git_with_base(base))
    first = quality.run(CHANGE)
    assert not first.completed and not quality.valid(CHANGE)
    measured = len([call for call in runtime.call_args_list if call.kwargs["output"].name != "pending"])
    second = quality.run(CHANGE)
    assert not second.completed and not second.reused
    assert len([call for call in runtime.call_args_list
                if call.kwargs["output"].name != "pending"]) == measured + 1


def write_evidence(folder, gate, *, identity="snapshot"):
    """A report folder as the step keeps it, whose `gate` is whatever the test hands in."""
    document = {"identity": identity, "outcome": "complete"}
    if gate is not None:
        document["gate"] = gate
    (folder / "report.json").write_text(json.dumps(document))
    (folder / "summary.md").write_text("summary")
    (folder / "completion.json").write_text(json.dumps({
        "identity": identity, "outcome": "complete", "artifacts": {
            name: sha256((folder / name).read_bytes()).hexdigest()
            for name in ("report.json", "summary.md")}}))


PASSING = {"setting": "fail", "unmeasured": [], "breaches": [], "missing": [], "reasons": [],
           "fails": False, "owners_mac": False, "budgets": {}}


def test_a_passing_report_is_reusable_evidence(tmp_path):
    write_evidence(tmp_path, PASSING)
    assert LocalQualityStep._matching(tmp_path, "snapshot")


def test_an_unmeasured_file_under_fail_is_never_reused(tmp_path):
    """The owner's Mac ask clears the reasons; the unmeasured file stays in the report."""
    unmeasured = {"path": "a.py", "language": "Python", "reason": "scc is not installed."}
    write_evidence(tmp_path, {**PASSING, "unmeasured": [unmeasured], "owners_mac": True})
    assert not LocalQualityStep._matching(tmp_path, "snapshot")


def test_an_unmeasured_file_under_report_is_reusable(tmp_path):
    unmeasured = {"path": "a.py", "language": "Python", "reason": "scc is not installed."}
    write_evidence(tmp_path, {**PASSING, "setting": "report", "unmeasured": [unmeasured]})
    assert LocalQualityStep._matching(tmp_path, "snapshot")


def test_a_failing_verdict_in_a_report_is_never_reused(tmp_path):
    write_evidence(tmp_path, {**PASSING, "reasons": ["over budget"], "fails": True})
    assert not LocalQualityStep._matching(tmp_path, "snapshot")


def test_a_report_from_before_this_change_is_not_reused(tmp_path):
    write_evidence(tmp_path, None)
    assert not LocalQualityStep._matching(tmp_path, "snapshot")


def test_a_configuration_without_a_setting_halts_with_its_message(tmp_path):
    root = make_shell_checkout(tmp_path)
    configuration = json.loads((root / "code-quality.json").read_text())
    del configuration["size_budget"]
    (root / "code-quality.json").write_text(json.dumps(configuration))
    result = step_for(root, tmp_path).run(CHANGE)
    assert not result.completed
    assert result.diagnostic == (
        'code-quality.json has no "size_budget" setting, so nothing was measured. Add '
        '"size_budget": "fail" to make a production file over its size budget fail the '
        'measurement, or "size_budget": "report" to list such files without failing.')


def test_external_product_is_the_measured_checkout(tmp_path):
    import os
    import subprocess
    import development_path
    root = make_checkout(tmp_path)
    instance = tmp_path / "instance"
    instance.mkdir()
    key = "2026-12-05_quality"
    card = instance / "system/projects/example/project.md"
    card.parent.mkdir(parents=True)
    card.write_text(f"**Product path:** {root}\n")
    def git(repo, *arguments):
        return subprocess.run(["git", "-C", str(repo), "-c", "user.name=fixture",
            "-c", "user.email=fixture@example.invalid", "-c", "core.hooksPath=/dev/null",
            *arguments], capture_output=True, text=True, check=True).stdout.strip()
    for repo in (root, instance):
        if repo == instance:
            git(repo, "init", "-q")
        git(repo, "add", ".")
        git(repo, "commit", "-qm", "fixture")
        git(repo, "branch", "-M", "main")
        git(repo, "worktree", "add", "-q", "-b", key, str(repo / ".worktrees" / key))
    change = SimpleNamespace(project="example", key=key, instance_root=str(instance),
                             worktree=str(instance / ".worktrees" / key))
    def resolve(change):
        return development_path.resolve_from_paths(change.worktree, change.project, change.key,
            development_path.GitRepos(development_path.Git()))
    result = LocalQualityStep(
        default_config=DEFAULT_CONFIG, resolve=resolve, runtime=build_collector,
        environment=dict(os.environ), git=real_git()).run(change)
    assert result.completed, result.diagnostic
    document = json.loads(Path(result.report).read_text())
    assert document["revision"] == git(root, "rev-parse", key)
    assert {row["path"] for row in document["files"]} == {"a.py", "a.sh"}



def test_resume_reuses_only_complete_matching_evidence(tmp_path):
    import os
    root = make_checkout(tmp_path)
    resolver = create_autospec(lambda change: None, spec_set=True)
    resolver.return_value = {"kind": "external", "product_path": str(root),
        "product_repo": str(root), "product_worktree": str(root), "instance_repo": str(tmp_path)}
    change = SimpleNamespace(project="example", key="2026-12-05_quality")
    quality = LocalQualityStep(
        default_config=DEFAULT_CONFIG, resolve=resolver, runtime=build_collector,
        environment=dict(os.environ), git=git_with_base())
    first = quality.run(change)
    assert first.completed and quality.valid(change)
    for name in ("report.json", "summary.md", "completion.json"):
        path = Path(first.report).parent / name
        original = path.read_bytes()
        path.unlink()
        assert not quality.valid(change), name
        path.write_bytes(original)
        assert quality.valid(change), name
    config = root / "code-quality.json"
    config.write_text(config.read_text() + "\n")
    assert not quality.valid(change)
    second = quality.run(change)
    assert second.completed and second.identity != first.identity and not second.reused
    manifest = root / "tools.json"
    manifest.write_text(manifest.read_text() + "\n")
    assert not quality.valid(change)


def test_invalid_tool_output_completes_and_is_reused(tmp_path):
    import os
    import subprocess
    from testing.shellmetrics_cases import PHANTOM_FIXTURE
    root = make_checkout(tmp_path, tools=(), languages=("Shell",))
    (root / "phantom.sh").write_bytes(PHANTOM_FIXTURE)
    subprocess.run(["git", "-C", str(root), "add", "."], check=True)
    resolver = create_autospec(lambda change: None, spec_set=True)
    resolver.return_value = {"kind": "external", "product_path": str(root),
        "product_repo": str(root), "product_worktree": str(root), "instance_repo": str(tmp_path)}
    change = SimpleNamespace(project="example", key="2026-12-05_quality")
    def controlled_runtime(**arguments):
        from kensai.domain.code_quality.collect import AnalyzerJob, Collector
        from kensai.domain.code_quality.effects import Analyzer
        from kensai.domain.code_quality.model import InvalidOutput
        original = build_collector(**arguments)
        analyzer = create_autospec(Analyzer, instance=True, spec_set=True)
        analyzer.analyze.side_effect = lambda sources: tuple(
            InvalidOutput("ShellMetrics", "0.5.0", source.path, "functions", "controlled invalid row")
            for source in sources if source.path == "phantom.sh")
        return Collector(reader=original._reader, store=original._store,
            jobs=(AnalyzerJob("ShellMetrics", "0.5.0", ("Shell",), "functions", analyzer),),
            config_identity=original._config, tools=original._tools, roots=original._roots,
            setting=original._setting, base_reader=original._base_reader)

    quality = LocalQualityStep(
        default_config=DEFAULT_CONFIG, resolve=resolver, runtime=controlled_runtime,
        environment=dict(os.environ), git=git_with_base())
    first = quality.run(change)
    assert first.completed, first.diagnostic
    assert first.outcome == "complete"
    report = json.loads(Path(first.report).read_text())
    entries = [row for result in report["results"] for row in result["rows"]
               if row.get("status") == "tool-output-invalid"]
    assert [(entry["tool"], entry["path"], entry["level"]) for entry in entries] == [
        ("ShellMetrics", "phantom.sh", "info")]
    assert quality.valid(change)
    second = quality.run(change)
    assert second.reused and second.identity == first.identity
    manifest = root / "tools.json"
    manifest.write_text(manifest.read_text() + "\n")
    assert not quality.valid(change)
    third = quality.run(change)
    assert third.completed and not third.reused and third.identity != first.identity


def test_installing_a_missing_tool_changes_identity_and_measures_again(tmp_path):
    import os
    root = make_checkout(tmp_path)
    manifest_path = root / "tools.json"
    manifest = json.loads(manifest_path.read_text())
    installed = manifest["tools"]["scc"]["command"]
    manifest["tools"]["scc"]["command"] = ["not-installed-scc"]
    manifest_path.write_text(json.dumps(manifest))
    resolver = create_autospec(lambda change: None, spec_set=True)
    resolver.return_value = {"kind": "external", "product_path": str(root),
        "product_repo": str(root), "product_worktree": str(root), "instance_repo": str(tmp_path)}
    change = SimpleNamespace(project="example", key="2026-12-05_quality")
    quality = LocalQualityStep(
        default_config=DEFAULT_CONFIG, resolve=resolver, runtime=build_collector,
        environment=dict(os.environ), git=git_with_base())
    absent = quality.run(change, owners_mac=True)
    assert absent.completed and absent.outcome == "incomplete"
    assert "scc" in Path(absent.summary).read_text()
    manifest["tools"]["scc"]["command"] = installed
    manifest_path.write_text(json.dumps(manifest))
    assert not quality.valid(change)
    installed_run = quality.run(change)
    assert installed_run.completed and installed_run.outcome == "complete"
    assert not installed_run.reused and installed_run.identity != absent.identity


def test_the_step_measures_against_the_change_branchs_merge_base_with_main(tmp_path):
    """CP-2688: main's advance after the branch left it is not the base."""
    root = make_shell_checkout(tmp_path, size_budget="fail")
    add_shell_file(root, "big.sh", 500)
    base = commit_all(root)
    def git(*arguments):
        subprocess.run(["git", "-C", str(root), *arguments], check=True)
    git("branch", "-M", "main")
    git("checkout", "-q", "-b", CHANGE.key)
    add_shell_file(root, "big.sh", 450)
    commit_all(root)
    git("checkout", "-q", "main")
    (root / "main-only.txt").write_text("advance\n")
    commit_all(root)
    git("checkout", "-q", CHANGE.key)
    result = step_for(root, tmp_path, git=real_git()).run(CHANGE)
    assert result.completed, result.diagnostic
    gate = json.loads(Path(result.report).read_text())["gate"]
    assert gate["base"] == base
    assert [(item["path"], item["base_lines"], item["lines"], item["fails"])
            for item in gate["breaches"]] == [("big.sh", 500, 450, False)]


def test_a_report_measured_for_another_base_is_not_reused(tmp_path):
    root = make_shell_checkout(tmp_path, size_budget="fail")
    git = git_with_base("1" * 40)
    quality = step_for(root, tmp_path, git=git)
    first = quality.run(CHANGE)
    assert first.completed, first.diagnostic
    git.merge_base.return_value = "2" * 40
    assert not quality.valid(CHANGE)
    second = quality.run(CHANGE)
    assert second.completed and not second.reused and second.identity == first.identity
    assert json.loads(Path(second.report).read_text())["gate"]["base"] == "2" * 40


def test_a_branch_with_no_merge_base_is_a_failed_step_never_a_measurement(tmp_path):
    root = make_shell_checkout(tmp_path, size_budget="fail")
    quality = step_for(root, tmp_path, git=git_with_base(None))
    result = quality.run(CHANGE)
    assert not result.completed and not result.report
    assert CHANGE.key in result.diagnostic and "main" in result.diagnostic
    assert not quality.valid(CHANGE)


def test_a_git_that_cannot_find_the_base_is_a_failed_step(tmp_path):
    root = make_shell_checkout(tmp_path, size_budget="fail")
    git = git_with_base()
    git.merge_base.side_effect = GitError(128, "fatal: not a valid object name main")
    result = step_for(root, tmp_path, git=git).run(CHANGE)
    assert not result.completed and "not a valid object name main" in result.diagnostic


def test_a_base_that_cannot_be_read_is_a_failed_step_with_the_readers_message(tmp_path):
    root = make_shell_checkout(tmp_path, size_budget="fail")
    add_shell_file(root, "big.sh", 401)
    result = step_for(root, tmp_path, git=git_with_base("3" * 40)).run(CHANGE)
    assert not result.completed and "3" * 40 in result.diagnostic


def test_the_standalone_command_measures_with_no_base(tmp_path):
    """CP-2690: a collector built with no base judges every file as one no base holds."""
    root = make_shell_checkout(tmp_path, size_budget="fail")
    add_shell_file(root, "big.sh", 401)
    report = build_collector(config_path=root / "code-quality.json", output=tmp_path / "out",
                             environment=dict(os.environ), temporary=tmp_path).run()
    assert report.gate.base_revision is None
    assert [(item.path, item.fails) for item in report.gate.breaches] == [("big.sh", True)]


def tracked_checkout(root):
    """A git checkout at `root` holding one Python file and no code-quality.json. No Shell file: a
    Shell source needs the parser shell the manifest pins, which these tests of which configuration
    is read do not measure."""
    root.mkdir(parents=True)
    subprocess.run(["git", "init", "-q", str(root)], check=True)
    (root / "a.py").write_text("def f():\n    return 1\n")
    subprocess.run(["git", "-C", str(root), "add", "."], check=True)
    return root


def relative_step(instance, runtime, product_path="products/example"):
    resolver = create_autospec(lambda change: None, spec_set=True)
    resolver.return_value = {"kind": "relative", "product_path": product_path,
        "product_repo": str(instance), "product_worktree": str(instance),
        "instance_repo": str(instance)}
    return LocalQualityStep(default_config=DEFAULT_CONFIG, resolve=resolver, runtime=runtime,
                            environment=dict(os.environ), git=git_with_base())


def test_a_product_without_a_configuration_is_measured_by_the_default_core_ships(tmp_path):
    """A product that holds no code-quality.json, outside the instance, is measured by the
    default under core/templates/code-quality/, over the product's own checkout."""
    root = tracked_checkout(tmp_path / "product")
    runtime = create_autospec(build_collector, spec_set=True, side_effect=build_collector)
    result = step_for(root, tmp_path / "instance", runtime).run(CHANGE, owners_mac=True)
    assert result.completed, result.diagnostic
    assert {(call.kwargs["config_path"], call.kwargs["root"])
            for call in runtime.call_args_list} == {(DEFAULT_CONFIG, root)}
    document = json.loads(Path(result.report).read_text())
    assert {row["path"] for row in document["files"]} == {"a.py"}


def test_a_product_inside_the_instance_falls_back_to_core_when_the_root_holds_none(tmp_path):
    instance = tmp_path / "instance"
    product = tracked_checkout(instance / "products/example")
    runtime = create_autospec(build_collector, spec_set=True, side_effect=build_collector)
    result = relative_step(instance, runtime).run(CHANGE, owners_mac=True)
    assert result.completed, result.diagnostic
    assert {(call.kwargs["config_path"], call.kwargs["root"])
            for call in runtime.call_args_list} == {(DEFAULT_CONFIG, product)}


def _root_configuration(instance):
    configuration = json.loads(DEFAULT_CONFIG.read_text())
    configuration["tools_manifest"] = str(DEFAULT_CONFIG.with_name("tools.json"))
    (instance / "code-quality.json").write_text(json.dumps(configuration))


def test_the_instance_machinery_takes_the_root_configuration_before_core(tmp_path):
    instance = tmp_path / "instance"
    tracked_checkout(instance / "core/tools")
    _root_configuration(instance)
    runtime = create_autospec(build_collector, spec_set=True, side_effect=build_collector)
    relative_step(instance, runtime, product_path="core/tools").valid(CHANGE)
    assert {(call.kwargs["config_path"], call.kwargs["root"])
            for call in runtime.call_args_list} == {(instance / "code-quality.json", instance)}


def test_a_product_under_products_takes_core_default_even_when_the_root_holds_one(tmp_path):
    """The release ships the instance root's configuration; a product with none of its own is
    still measured by core's default, over its own folder (the owner, 2026-12-18)."""
    instance = tmp_path / "instance"
    product = tracked_checkout(instance / "products/example")
    _root_configuration(instance)
    runtime = create_autospec(build_collector, spec_set=True, side_effect=build_collector)
    relative_step(instance, runtime).valid(CHANGE)
    assert {(call.kwargs["config_path"], call.kwargs["root"])
            for call in runtime.call_args_list} == {(DEFAULT_CONFIG, product)}
