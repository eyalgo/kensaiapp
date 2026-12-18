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

UPSTREAM_HASH = "1aab5caf551811a506f11e569a1c4cf00ddd960d9212428531efb075f45d0a5d"


IDENTITY = "GNU bash, version 3.2.57(1)-release (arm64-apple-darwin25)"


def test_manifest_records_the_fixture_proven_parser_identities_and_tool_source():
    # Layer 6: compare the shipped pins with the independently asserted fixture identities.
    manifest = json.loads(
        (Path(__file__).resolve().parents[3] / "templates/code-quality/tools.json").read_text())
    fixture = json.loads((Path(__file__).resolve().parents[2] / "kensai/adapters/code_quality/fixtures/shell_profiles.json").read_text())
    assert {
        name: profile["identity"] for name, profile in manifest["parser_profiles"].items()
    } == fixture["profiles"]
    assert manifest["tools"]["shellmetrics"]["sha256"] == "3e441936e204ca655c8551e73402d57c6e5b3cf995f2664320404a79959647da"
    assert manifest["tools"]["shellmetrics"]["version"] == "0.5.0"
    assert manifest["tools"]["shellcheck"]["version"] == "0.12.0"
    assert set(manifest["tools"]["shellcheck"]["archives"]) == {
        "Darwin_arm64",
        "Linux_arm64",
        "Linux_x86_64",
    }




def test_all_shellmetrics_carriers_agree_on_composed_source():
    import subprocess
    core = Path(__file__).resolve().parents[3]
    root = core.parent
    manifest = json.loads((core / "templates/code-quality/tools.json").read_text())
    pin = manifest["tools"]["shellmetrics"]
    patch = (core / "tools/gate-image/shellmetrics.patch").read_bytes()
    blob = sha256(patch).hexdigest()
    assert pin["patch_sha256"] == blob
    import hashlib
    oid = hashlib.sha1(f"blob {len(patch)}\0".encode() + patch).hexdigest()
    assert pin["patch_source_revision"] == f"git-blob:{oid}"
    upstream = "b3bfff2af6880443112cdbf2ea449440b30ab9b0"
    assert pin["source_revision"] == f"{upstream}+{oid}"
    assert pin["upstream_sha256"] == UPSTREAM_HASH
    carriers = subprocess.run(["git", "-C", str(root), "ls-files", "core", ".github"],
                              capture_output=True, text=True, check=True).stdout.splitlines()
    declared = []
    for name in carriers:
        path = root / name
        if path.suffix not in (".md", ".json", ".yml", ".py") and path.name != "Containerfile":
            continue
        text = path.read_text()
        if upstream in text and not name.startswith("core/tools/tests/"):
            declared.append(name)
            if name.endswith(".json") and "shellmetrics" in json.loads(text).get("tools", {}):
                assert json.loads(text)["tools"]["shellmetrics"] == pin
            else:
                assert pin["sha256"] in text, name
    # Each of these that the tree tracks carries the pin, and nothing else does. A tree may leave
    # one out whole: a release leaves out core/findings.
    assert set(declared) == {name for name in (
        "core/templates/code-quality/tools.json",
        "core/findings/code-quality-tools.json",
        "core/findings/docs/code-quality.md",
        "core/tools/kensai/adapters/code_quality/shellmetrics.py",
        "core/doctrine/engineering/languages/shell/toolchain.md",
    ) if name in carriers}
    assert json.loads((root / "code-quality-tools.json").read_text())["tools"]["shellmetrics"] == pin


def test_the_bundled_script_is_the_upstream_source_with_the_recorded_patch(tmp_path):
    import subprocess
    tools = Path(__file__).resolve().parents[2]
    pin = json.loads((tools.parent / "templates/code-quality/tools.json").read_text())[
        "tools"]["shellmetrics"]
    upstream = (tools / "kensai/adapters/code_quality/fixtures/shellmetrics_upstream.txt").read_bytes()
    assert sha256(upstream).hexdigest() == pin["upstream_sha256"]
    reproduced = tmp_path / "shellmetrics"
    reproduced.write_bytes(upstream)
    subprocess.run(["git", "apply", str(tools / "gate-image/shellmetrics.patch")],
                   cwd=tmp_path, check=True, capture_output=True)
    bundled = (tools / pin["bundled"]).read_bytes()
    assert reproduced.read_bytes() == bundled
    assert sha256(bundled).hexdigest() == pin["sha256"]
