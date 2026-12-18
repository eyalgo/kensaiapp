"""KensaiApp's own code-quality.json: it reports a file over budget and fails nothing for it."""
import json
from pathlib import Path
import subprocess

from kensai.domain.code_quality.model import Population, SizeBudget
from kensai.domain.code_quality.scope import TEST_PATTERNS, classify, config_from_json


ROOT = Path(__file__).resolve().parents[4]


def load():
    return config_from_json(json.loads((ROOT / "code-quality.json").read_text()))


def test_kensaiapp_reports_only():
    assert load().size_budget is SizeBudget.REPORT


def test_kensaiapp_test_patterns_are_the_conventional_ones():
    config = load()
    assert config.test_patterns == TEST_PATTERNS
    assert config.production_patterns == ("*", *("!" + pattern for pattern in TEST_PATTERNS))


def test_kensaiapp_conftest_files_are_tests():
    config = load()
    tracked = subprocess.run(["git", "-C", str(ROOT), "ls-files", "*conftest.py"], check=True,
                             capture_output=True, text=True).stdout.split()
    assert "core/tools/conftest.py" in tracked
    classified = {path: classify(path, config) for path in tracked}
    assert all(result is None or result[1] is Population.TEST for result in classified.values())
    assert classified["core/tools/conftest.py"][1] is Population.TEST
