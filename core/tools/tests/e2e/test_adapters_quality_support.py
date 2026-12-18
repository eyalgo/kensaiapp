"""Portable archive is exactly the shared runtime and runs outside the host checkout."""
import io
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import zipfile

import pytest
from kensai.ports.quality_support import SupportCollision

from kensai.adapters.quality_support import LocalQualitySource, LocalQualityTarget
from kensai.domain.code_quality.scope import TEST_PATTERNS
from kensai.domain.quality_support import QualitySupport
from kensai.entrypoints.code_quality import PORTABLE_MODULES
from test_code_quality import make_checkout


CORE = Path(__file__).resolve().parents[3]


def test_bundle_manifest_matches_shared_runtime():
    source = LocalQualitySource(core=CORE)
    files = dict(source.render((("Python", (".",)),)))
    with zipfile.ZipFile(io.BytesIO(files["tools/code_quality.pyz"])) as archive:
        assert set(archive.namelist()) == set(PORTABLE_MODULES) | {"__main__.py", "bundle.json"}
        for name in PORTABLE_MODULES:
            assert archive.read(name) == (CORE / "tools" / name).read_bytes()
        assert json.loads(archive.read("bundle.json"))["version"] == "1.0.0"


def rendered_configuration():
    source = LocalQualitySource(core=CORE)
    return json.loads(dict(source.render((("Python", (".",)),)))["code-quality.json"])


def test_rendered_configuration_starts_at_fail():
    assert rendered_configuration()["size_budget"] == "fail"


def test_rendered_configuration_carries_the_conventional_test_patterns():
    configuration = rendered_configuration()
    assert configuration["test_patterns"] == list(TEST_PATTERNS)
    assert configuration["production_patterns"] == ["*", *("!" + item for item in TEST_PATTERNS)]
    assert {"tests.rs", "conftest.py", "**/*.spec.tsx", "**/*.test.cjs"} <= set(TEST_PATTERNS)


def generate(root):
    source = LocalQualitySource(core=CORE)
    service = QualitySupport(source=source, target=LocalQualityTarget(root=root))
    plan = service.plan((("Python", (".",)), ("Shell", (".",))))
    service.apply(plan)
    return plan


def test_generated_product_runs_without_host_checkout(tmp_path):
    root = make_checkout(tmp_path)
    (root / "code-quality.json").unlink()
    generate(root)
    # Use fixture tool paths without importing anything from the host into the child.
    generated = json.loads((root / "code-quality-tools.json").read_text())
    fixture = json.loads((root / "tools.json").read_text())
    for name in generated["tools"]:
        generated["tools"][name]["command"] = fixture["tools"][name]["command"]
    (root / "code-quality-tools.json").write_text(json.dumps(generated))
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
    assert (
        json.loads((root / "artifacts/code-quality/report.json").read_text())["outcome"]
        == "complete"
    )


def require_the_pinned_parser_shell(manifest):
    """ShellMetrics measures only on the Bash its manifest pins for this system, and any other Bash
    fails the whole measurement. This machine's Bash not being that one is a missing tool, so the
    test fails here and names it, rather than further on as a measurement that failed."""
    import platform
    from kensai.entrypoints.code_quality import default_profile
    profile = manifest["parser_profiles"][default_profile(
        manifest["default_profiles"], sys.platform, platform.machine())]
    found = subprocess.run([*profile["command"], "--noprofile", "--norc", "--version"],
                           capture_output=True, text=True).stdout.splitlines()[:1]
    assert found == [profile["identity"]], (
        f"the parser shell is {found}, not the pinned {profile['identity']!r} "
        f"({profile['install_identity']}): run the suite in the tools gate image, "
        "core/tools/gate-image/Containerfile")


def test_generated_product_without_tools_reports_not_installed(tmp_path):
    root = tmp_path / "empty"
    root.mkdir()
    subprocess.run(["git", "init", "-q", str(root)], check=True)
    generate(root)
    (root / "a.py").write_text("def f():\n    return 1\n")
    (root / "a.sh").write_text("f() { :; }\n")
    subprocess.run(["git", "-C", str(root), "add", "."], check=True)
    import os
    import shutil
    restricted = tmp_path / "bin"
    restricted.mkdir()
    # The bundled ShellMetrics is always there, so it gets the userland its script runs.
    for name in ("git", "bash", "awk", "cat", "sed"):
        (restricted / name).symlink_to(shutil.which(name))
    manifest_bytes = (root / "code-quality-tools.json").read_bytes()
    require_the_pinned_parser_shell(json.loads(manifest_bytes))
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
        env={**os.environ, "PATH": str(restricted)},
    )
    assert result.returncode == 1, result.stderr
    assert (root / "code-quality-tools.json").read_bytes() == manifest_bytes
    report = json.loads((root / "artifacts/code-quality/report.json").read_text())
    assert report["outcome"] == "incomplete"
    assert report["gate"]["reasons"] == ["missing analyzer", "size not measured"]
    statuses = {(row["analyzer"] == "ShellMetrics", row["status"])
                for row in report["results"] if row["sources"]}
    assert statuses == {(True, "measured"), (False, "not-installed")}
    assert ("An analyzer that is not installed fails the measurement, and each measurement it "
            "would have made is reported as not measured.") in (
        root / "docs/code-quality.md").read_text()


def test_generated_prerequisites_install_the_pinned_jscpd_and_check_its_integrity():
    files = dict(LocalQualitySource(core=CORE).render((("Python", (".",)),)))
    manifest = json.loads(files["code-quality-tools.json"])
    jscpd = manifest["tools"]["jscpd"]
    assert jscpd["version"] == "5.4.3" and jscpd["node"] == ">=18"
    platform = jscpd["platform_packages"]["linux-x64-gnu"]
    for text in (files["docs/code-quality.md"].decode(),
                 files[".github/workflows/code-quality.yml"].decode()):
        assert "jscpd@5.4.3" in text
        assert jscpd["npm_integrity"] in text
        assert platform["npm_integrity"] in text
        assert "4.0.5" not in text
        assert "NODE_OPTIONS" not in text and "max-old-space" not in text
        assert "process.versions.node" in text


def test_generated_instructions_install_every_pinned_analyzer_on_a_mac():
    files = dict(LocalQualitySource(core=CORE).render((("Python", (".",)),)))
    tools = json.loads(files["code-quality-tools.json"])["tools"]
    text = files["docs/code-quality.md"].decode()
    mac = text[text.index("Install prerequisites for macOS on Apple silicon"):]
    mac = mac[mac.index("```bash"):mac.index("```", mac.index("```bash") + 3)]
    for name in ("scc", "shellcheck"):
        archive = tools[name]["archives"]["Darwin_arm64"]
        assert archive["url"] in mac and f"{archive['sha256']}  " in mac
    assert "shasum -a 256 -c -" in mac and "sha256sum" not in mac
    assert f"jscpd@{tools['jscpd']['version']}" in mac
    assert tools["jscpd"]["platform_packages"]["darwin-arm64"]["npm_integrity"] in mac
    assert f"lizard=={tools['lizard']['version']}" in mac
    assert (f"cargo install rust-code-analysis-cli --version "
            f"{tools['rust-code-analysis']['version']} --locked") in mac
    assert "apt-get" not in mac and "CODE_QUALITY_PROFILE" not in mac
    assert text.count("ShellMetrics ships inside tools/code_quality.pyz") == 1


def test_generated_instructions_state_invalid_output_in_the_published_words():
    files = dict(LocalQualitySource(core=CORE).render((("Python", (".",)),)))
    text = files["docs/code-quality.md"].decode()
    assert ("Exit 0 means the measurement finished and nothing failed it. Function size, "
            "complexity, duplication and ShellCheck findings never fail it. A nonzero exit means "
            "one of these happened: an analyzer is not installed, a production file or a test "
            'file is over its size budget where the setting is `"fail"`, a production file\'s '
            'size was not measured where the setting is `"fail"`, the configuration was '
            "refused, an installed "
            "version is incompatible, an analysis failed, or the report could not be written. "
            "The command prints each reason, and the summary lists the size budget's reasons "
            "under Size budget.") in text
    assert ("Invalid per-file tool output is reported as information. Each affected result "
            "names the tool, its version, the source location and the defect. Rejected "
            'measurements have no numeric value. Where the setting is `"fail"`, invalid size '
            "output for a production file leaves that file's size not measured, and that fails "
            "the measurement. Output that cannot be parsed or is incomplete for the run still "
            "makes the measurement fail.") in text


def test_generated_instructions_say_which_size_budget_a_new_product_starts_at():
    text = dict(LocalQualitySource(core=CORE).render((("Python", (".",)),)))[
        "docs/code-quality.md"].decode()
    assert "## Choose whether a file over its size budget fails" in text
    assert '`"size_budget": "fail"`' in text and '`"size_budget": "report"`' in text
    assert 'This product was created with `"size_budget": "fail"`.' in text
    assert "The job fails when the command exits nonzero, and it uploads the report either way." in text
    assert text.count("{prerequisites}") == text.count("{environment}") == 0


def test_generated_manifest_declares_the_time_bound_the_checkout_uses(tmp_path):
    root = tmp_path / "product"
    root.mkdir()
    subprocess.run(["git", "init", "-q", str(root)], check=True)
    generate(root)
    (root / "a.py").write_text("def f():\n    return 1\n")
    subprocess.run(["git", "-C", str(root), "add", "."], check=True)
    manifest = json.loads((root / "code-quality-tools.json").read_text())
    assert manifest["process_timeout_seconds"] >= 120
    assert "heap" not in json.dumps(manifest).lower()
    manifest["process_timeout_seconds"] = 0.5
    (root / "code-quality-tools.json").write_text(json.dumps(manifest))
    # The only program on the run's PATH is a git that never finishes, so the declared bound is
    # what ends the run whatever the machine's speed or load: no analyzer resolves, and the
    # first process the run waits on is the inventory's git.
    restricted = tmp_path / "bin"
    restricted.mkdir()
    never_finishes = restricted / "git"
    never_finishes.write_text(f"#!/bin/sh\nexec {shutil.which('sleep')} 3600\n")
    never_finishes.chmod(0o755)
    result = subprocess.run(
        [sys.executable, "tools/code_quality.pyz", "--config", "code-quality.json",
         "--output", "artifacts/code-quality"], cwd=root, capture_output=True, text=True,
        env={**os.environ, "PATH": str(restricted)})
    assert result.returncode != 0
    assert "timed out after 0.5 seconds" in result.stderr


def test_generated_ci_commands_execute_the_same_operation(tmp_path):
    import os
    import shutil
    import pytest
    from kensai.adapters.code_quality.test_jscpd import SOURCES
    from kensai.domain.code_quality.scope import EXTENSIONS

    podman = shutil.which("podman")
    if podman is None:
        pytest.skip("CI container prerequisite podman is not installed")
    if sys.platform == "darwin" and not os.environ.get("CONTAINER_HOST"):
        pytest.skip("CI container connection unavailable: set CONTAINER_HOST and CONTAINER_SSHKEY")
    root = make_checkout(tmp_path)
    (root / "code-quality.json").unlink()
    source = LocalQualitySource(core=CORE)
    service = QualitySupport(source=source, target=LocalQualityTarget(root=root))
    service.apply(service.plan(tuple((name, (".",)) for name in sorted(EXTENSIONS))))
    for language, (extension, text) in SOURCES.items():
        (root / (language + extension)).write_text(text)
    subprocess.run(["git", "-C", str(root), "add", "."], check=True)
    workflow = (root / ".github/workflows/code-quality.yml").read_text().splitlines()
    image = next(line.split("image:", 1)[1].strip() for line in workflow if "image:" in line)
    start = workflow.index("        run: |") + 1
    finish = next(
        index
        for index in range(start, len(workflow))
        if workflow[index].startswith("      - uses:")
    )
    command = "\n".join(line[10:] for line in workflow[start:finish]) + "\n"
    (root / "ci-proof.sh").write_text(command)
    result = subprocess.run(
        [
            podman,
            "run",
            "--rm",
            "--arch",
            "amd64",
            "-v",
            str(root) + ":/work",
            "-w",
            "/work",
            image,
            "bash",
            "ci-proof.sh",
        ],
        capture_output=True,
        text=True,
        env=dict(os.environ),
    )
    assert result.returncode == 0, result.stdout + result.stderr
    report = json.loads((root / "artifacts/code-quality/report.json").read_text())
    assert report["outcome"] == "complete"
    assert {row["language"] for row in report["files"]} == set(EXTENSIONS)
    assert all(row["status"] == "measured" for row in report["results"] if row["sources"])
    for language in EXTENSIONS:
        results = [row for row in report["results"] if row["language"] == language]
        assert any(
            metric.get("measure") == "physical lines" for row in results for metric in row["rows"]
        )
        assert any(metric.get("cyclomatic") == 1 for row in results for metric in row["rows"])


@pytest.mark.parametrize("operation", ["read", "write"])
@pytest.mark.parametrize("directory", ["tools", "docs", ".github"])
def test_quality_target_refuses_symlink_escape(tmp_path, operation, directory):
    root = tmp_path / "product"
    outside = tmp_path / "outside"
    root.mkdir()
    outside.mkdir()
    (root / directory).symlink_to(outside, target_is_directory=True)
    target = LocalQualityTarget(root=root)
    with pytest.raises(SupportCollision, match="outside product"):
        if operation == "read":
            target.read(f"{directory}/generated")
        else:
            target.write(f"{directory}/generated", b"generated support")
    assert list(outside.iterdir()) == []
