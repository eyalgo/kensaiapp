"""Registry-derived executable proof and repository-wide candidate accounting."""
import json
import os
import re
from pathlib import Path
import subprocess
import sys

import pytest
from types import SimpleNamespace
from unittest.mock import create_autospec

from kensai.adapters.code_quality.test_jscpd import SOURCES
from kensai.adapters.code_quality.filesystem import GitInventory
from kensai.adapters.code_quality.process import LocalProcesses
from kensai.adapters.quality_step import LocalQualityStep
from kensai.adapters.quality_support import LocalQualitySource, LocalQualityTarget
from kensai.domain.quality_support import QualitySupport
from kensai.domain.code_quality.scope import EXTENSIONS, select_sources
from kensai.domain.code_quality.model import Clone, FunctionMetric, InvalidOutput, QualityConfig
from kensai.entrypoints.code_quality import build_collector
from kensai.ports.git import Git
from test_code_quality import CLI, make_checkout


ROOT = Path(__file__).resolve().parents[4]
DEFAULT_CONFIG = ROOT / "core/templates/code-quality/code-quality.json"


def test_registry_has_real_fixture_proof_for_every_extension(tmp_path):
    root = make_checkout(tmp_path)
    (root / "a.py").unlink()
    (root / "a.sh").unlink()
    expected = {}
    for language, extensions in EXTENSIONS.items():
        assert language in SOURCES
        for number, extension in enumerate(extensions):
            for name in ("first", "second"):
                path = f"{name}{number}{extension}"
                (root / path).write_text(SOURCES[language][1])
                expected[path] = language
    configuration = json.loads((root / "code-quality.json").read_text())
    configuration["language_roots"] = {language: ["."] for language in EXTENSIONS}
    (root / "code-quality.json").write_text(json.dumps(configuration))
    subprocess.run(["git", "-C", str(root), "add", "-A"], check=True)
    result = subprocess.run([sys.executable, str(CLI), "--config", "code-quality.json",
        "--output", "artifacts/code-quality"], cwd=root, capture_output=True, text=True)
    assert result.returncode == 0, result.stderr
    report = json.loads((root / "artifacts/code-quality/report.json").read_text())
    assert report["outcome"] == "complete"
    for path, language in expected.items():
        results = [row for row in report["results"] if row["language"] == language]
        assert any(metric.get("path") == path and metric.get("measure") == "physical lines"
                   for row in results for metric in row["rows"])
        assert any(metric.get("path") == path and metric.get("cyclomatic") == 1
                   for row in results for metric in row["rows"])
        assert any(path in (metric.get("first_path"), metric.get("second_path"))
                   for row in results for metric in row["rows"])


def test_all_language_generated_checkout_and_pipeline_agree(tmp_path):
    root = make_checkout(tmp_path)
    (root / "code-quality.json").unlink()
    source = LocalQualitySource(core=ROOT / "core")
    service = QualitySupport(source=source, target=LocalQualityTarget(root=root))
    service.apply(service.plan(tuple((name, (".",)) for name in sorted(EXTENSIONS))))
    manifest = json.loads((root / "tools.json").read_text())
    (root / "code-quality-tools.json").write_text(json.dumps(manifest))
    for language, (extension, text) in SOURCES.items():
        (root / (language + extension)).write_text(text)
    subprocess.run(["git", "-C", str(root), "add", "."], check=True)
    result = subprocess.run(
        [
            sys.executable,
            "tools/code_quality.pyz",
            "--config",
            "code-quality.json",
            "--output",
            "artifacts/code-quality",
        ],
        cwd=root,
        capture_output=True,
        text=True,
    )
    assert result.returncode == 0, result.stderr
    standalone = json.loads((root / "artifacts/code-quality/report.json").read_text())
    resolver = create_autospec(lambda change: None, spec_set=True)
    resolver.return_value = {"kind": "external", "product_path": str(root),
        "product_repo": str(root), "product_worktree": str(root), "instance_repo": str(tmp_path)}
    change = SimpleNamespace(project="example", key="2026-12-05_quality")
    git = create_autospec(Git, spec_set=True, instance=True)
    git.merge_base.return_value = "0" * 40
    step = LocalQualityStep(
        default_config=DEFAULT_CONFIG, resolve=resolver, runtime=build_collector,
        environment=dict(os.environ), git=git)
    measured = step.run(change)
    assert measured.completed, measured.diagnostic
    assert json.loads(Path(measured.report).read_text()) == {
        **standalone, "gate": {**standalone["gate"], "base": "0" * 40}}


def test_kensai_scope_covers_tracked_candidates_without_folder_assumptions():
    raw = json.loads((ROOT / "code-quality.json").read_text())
    configuration = QualityConfig(tuple((name, tuple(roots))
        for name, roots in sorted(raw["language_roots"].items())), tuple(raw["exclusions"]),
        tuple(raw["production_patterns"]), tuple(raw["test_patterns"]), raw["tools_manifest"])
    process = LocalProcesses(environment=dict(os.environ), timeout=30)
    inventory = GitInventory(root=ROOT, process=process, git="git")
    selected = select_sources(configuration, inventory)
    candidates = {
        path
        for path in inventory.tracked_files()
        if Path(path).suffix
        in {extension for values in EXTENSIONS.values() for extension in values}
    }
    assert {source.path for source in selected.files} | {
        source.path for source in selected.excluded
    } == candidates
    assert all(source.reason for source in selected.excluded)
    assert any(source.population.value == "test" for source in selected.files)
    assert any(source.population.value == "production" for source in selected.files)


LAUNCHER = "core/tools/kensai/entrypoints/product-skeleton/launcher.sh"
DECLARATION = re.compile(r"^\s*(function\s+\w+|\w+\s*\(\s*\)\s*\{?)", re.MULTILINE)


@pytest.mark.parametrize("analyzer_name", ["jscpd", "ShellMetrics"])
def test_repository_native_analyzers_measure_shell_sources(tmp_path, analyzer_name):
    collector = build_collector(config_path=ROOT / "code-quality.json",
        output=tmp_path / "report", environment=dict(os.environ), temporary=tmp_path)
    sources = tuple(source for source in collector.snapshot().files
                    if source.language == "Shell" and source.population.value == "production")
    assert sources
    job = next(job for job in collector._jobs if job.name == analyzer_name)
    rows = job.analyzer.analyze(sources)
    invalid = [row for row in rows if isinstance(row, InvalidOutput)]
    if analyzer_name == "ShellMetrics":
        assert not invalid
        functions = [row for row in rows if isinstance(row, FunctionMetric)]
        launcher_names = {row.name for row in functions if row.path == LAUNCHER}
        assert "die" in launcher_names
        assert "paths=" not in launcher_names
        measured = {row.path for row in functions}
        for source in sources:
            if source.path not in measured:
                assert not DECLARATION.search(source.content.decode()), source.path
    else:
        for row in rows:
            if isinstance(row, Clone):
                assert row.first_start >= 1 and row.second_start >= 1
                assert row.first_end >= row.first_start and row.second_end >= row.second_start
        affected = {row.path for row in invalid}
        for row in invalid:
            assert (row.tool, row.version, row.measure, row.level) == (
                "jscpd", "5.4.3", "duplication", "info")
        assert not [row for row in rows if isinstance(row, Clone)
                    and {row.first_path, row.second_path} & affected]


def test_kensai_manifest_is_the_generated_template_and_declares_its_time_bound():
    template = json.loads((ROOT / "core/templates/code-quality/tools.json").read_text())
    manifest = json.loads((ROOT / "code-quality-tools.json").read_text())
    assert manifest == template
    assert manifest["process_timeout_seconds"] >= 120
    assert "heap" not in json.dumps(manifest).lower()
