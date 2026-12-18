"""Gate characterization cases: test_gate_suite_packets_1."""

from __future__ import annotations

import dataclasses
import re
import pytest
import gate_suite
from gate_suite import Refused, RefusalCase

from testing.test_gate_suite_execution_support import (
    DASH,
    Harness,
)

from testing.test_gate_suite_findings_support import (
    CI_FILE,
    CORE,
    FakeFiles,
    PACKET_DIR,
    PRODUCT,
    ci_readable,
    container,
    raw_input,
    request_from,
    resolve,
    source,
)

from testing.test_gate_suite_packets_support import (
    _SHIPPED_PACKETS,
)


_REGISTRY_REFERENCE = r"(?:docker\.io|quay\.io|ghcr\.io|mcr\.microsoft\.com)/[a-z0-9._/-]+"

_PROVISIONING_HEADING = "## Provisioning"

_EXAMPLE_MARKERS = ("for example", "such as", "e.g.")

_FENCE = "```"

_VERSION = re.compile(r"\d+(?:\.\d+)*")

_SHIPPED_LANGUAGES = ("python", "rust", "javascript", "typescript", "shell", "swift")

@dataclasses.dataclass(frozen=True)
class PacketImage:
    """The image a shipped packet names and the whole packet line that names it. Both are `None`
    when the packet names none, which a plan gives its candidate as no `image`."""

    reference: str | None
    line: str | None

def _shipped_text(language: str) -> str:
    return (_SHIPPED_PACKETS / language / "environment.md").read_text(encoding="utf-8")

def _provisioning_prose(text: str):
    """The lines of `## Provisioning` that are ordinary prose, outside any fenced block."""
    in_provisioning = False
    in_fence = False
    for line in text.splitlines():
        if line.lstrip().startswith(_FENCE):
            in_fence = not in_fence
        elif not in_fence and line.startswith("## "):
            in_provisioning = line.strip() == _PROVISIONING_HEADING
        elif in_provisioning and not in_fence:
            yield line

def read_packet_image(text: str) -> PacketImage:
    """The first registry reference in the packet's provisioning prose that is not an example."""
    for line in _provisioning_prose(text):
        found = re.search(_REGISTRY_REFERENCE, line)
        if found and not any(marker in line.lower() for marker in _EXAMPLE_MARKERS):
            return PacketImage(found.group(0), line.strip())
    return PacketImage(None, None)

def shipped_ci_text(runner: str) -> str:
    return ("jobs:\n  test:\n"
            f"    runs-on: {runner}\n"
            "    steps:\n"
            '      - python-version: "3.12"\n'
            "      - node-version: 22\n")

def ci_line(ci_text: str, fragment: str) -> str:
    return next(line.strip() for line in ci_text.splitlines() if fragment in line)

def shipped_files(ci_text: str) -> FakeFiles:
    """The product's CI and the shipped registry and packets, read from the checkout under test."""
    files = {PRODUCT / CI_FILE: ci_text,
             CORE / PACKET_DIR / "README.md": (_SHIPPED_PACKETS / "README.md").read_text("utf-8")}
    for language in _SHIPPED_LANGUAGES:
        files[CORE / PACKET_DIR / language / "environment.md"] = _shipped_text(language)
    return FakeFiles(files, tracked=["src/app.py"])

def shipped_candidate(language: str, ci_text: str, tag_fragment: str) -> dict:
    """The candidate a plan builds: the packet's image with the packet line as its source, and the
    tag CI states on `tag_fragment`'s line with that line as its source. A packet that names no
    image gives a candidate with no image; a CI line stating no version gives no tag."""
    packet = read_packet_image(_shipped_text(language))
    found = {"language": language}
    if packet.reference is None:
        return found
    found["image"] = packet.reference
    found["image_source"] = source(f"{PACKET_DIR}/{language}/environment.md", packet.line,
                                   root="core")
    tag_line = ci_line(ci_text, tag_fragment)
    tag = _VERSION.search(tag_line)
    if tag:
        found["tag"] = tag.group(0)
        found["tag_source"] = source(CI_FILE, tag_line)
    return found

def resolve_shipped(ci_text: str, candidates: list[dict], declared: list[str]):
    ci = {"finding": "readable", "runners": [
        {"platform": "linux", "source": source(anchor=ci_line(ci_text, "runs-on:"))}]}
    raw = raw_input(ci=ci, candidates=candidates, declared=declared)
    return request_from(raw, shipped_files(ci_text)), resolve(raw, files=shipped_files(ci_text))

_PACKET_IMAGE_REFERENCES = [
    pytest.param("python", "docker.io/library/python", id="python"),
    pytest.param("rust", "docker.io/library/rust", id="rust"),
    pytest.param("javascript", "docker.io/library/node", id="javascript"),
    pytest.param("typescript", "docker.io/library/node", id="typescript"),
    pytest.param("shell", "docker.io/library/ubuntu", id="shell"),
]

@pytest.mark.parametrize("language,reference", _PACKET_IMAGE_REFERENCES)
def test_shipped_container_packet_names_one_untagged_provisioning_image(language, reference):
    text = _shipped_text(language)
    # Exactly one reference in the whole file: one distinct image, written once.
    assert re.findall(_REGISTRY_REFERENCE, text) == [reference]
    [image_line] = [line for line in text.splitlines() if re.search(_REGISTRY_REFERENCE, line)]
    # It sits in ordinary provisioning prose, not in a fenced block or an example.
    assert read_packet_image(text) == PacketImage(reference, image_line.strip())
    # No tag and no digest follows it, anywhere in the file.
    assert not re.search(_REGISTRY_REFERENCE + "[:@]", text)

def test_the_packet_reader_names_no_image_where_the_provisioning_prose_holds_none():
    reference = "docker.io/library/python"
    outside_section = f"## Default\n\nThe image is `{reference}`.\n\n## Provisioning\n\nNone.\n"
    fenced = f"## Provisioning\n\n```sh\npodman pull {reference}\n```\n"
    example = f"## Provisioning\n\nFor example, `{reference}` would do.\n"
    for text in ("", outside_section, fenced, example):
        assert read_packet_image(text) == PacketImage(None, None)
    prose = f"## Provisioning\n\nStart from the image, `{reference}`, tagged by CI.\n\n## Next\n"
    assert read_packet_image(prose) == PacketImage(
        reference, f"Start from the image, `{reference}`, tagged by CI.")

def test_shipped_python_ci_version_resolves_container():
    ci_text = shipped_ci_text("ubuntu-24.04")
    request, result = resolve_shipped(
        ci_text, [shipped_candidate("python", ci_text, "python-version")], ["python"])
    # Every quoted source — the packet line and the CI line — is a line the file really holds.
    assert request.candidates[0].failed == ()
    assert result == container("docker.io/library/python", "3.12")
    assert gate_suite.environment_line(result, None) == (
        f"Environment: container {DASH} docker.io/library/python:3.12, arm64")

_SHIPPED_TAG_EVIDENCE = (("python", "python-version"), ("javascript", "node-version"),
                         ("shell", "runs-on:"))

_SHIPPED_CONFLICT_LISTING = (
    "The container images the product's languages call for: docker.io/library/python:3.12 for "
    "python, docker.io/library/node:22 for javascript, docker.io/library/ubuntu:24.04 for shell.")

def shipped_candidates(ci_text: str) -> list[dict]:
    return [shipped_candidate(language, ci_text, fragment)
            for language, fragment in _SHIPPED_TAG_EVIDENCE]

def test_shipped_python_javascript_shell_report_conflicting_images():
    ci_text = shipped_ci_text("ubuntu-24.04")
    request, result = resolve_shipped(ci_text, shipped_candidates(ci_text),
                                      ["python", "javascript", "shell"])
    assert isinstance(result, Refused)
    assert result.case is RefusalCase.CONFLICTING_IMAGES
    assert [candidate.failed for candidate in request.candidates] == [(), (), ()]
    assert result.failed_sources == ()
    assert result.candidate_images == (
        ("docker.io/library/python", "3.12", "python"),
        ("docker.io/library/node", "22", "javascript"),
        ("docker.io/library/ubuntu", "24.04", "shell"))
    assert _SHIPPED_CONFLICT_LISTING in gate_suite.refusal_lines(result)

def test_shipped_ubuntu_latest_requires_a_release():
    ci_text = shipped_ci_text("ubuntu-latest")
    _request, result = resolve_shipped(ci_text, shipped_candidates(ci_text),
                                       ["python", "javascript", "shell"])
    assert isinstance(result, Refused)
    assert result.case is RefusalCase.UNDETERMINED_VERSION
    assert result.image == "docker.io/library/ubuntu"
    assert gate_suite.refusal_case_text(result) == (
        "the version to tag docker.io/library/ubuntu with cannot be determined")

def test_shipped_non_ubuntu_shell_has_no_container_default():
    ci_text = shipped_ci_text("debian-12")
    # Shell's packet names no image for a CI that runs another distribution, so a plan reading it
    # gives that candidate none. The packet's prose is held by review; this models its result.
    candidates = [shipped_candidate("python", ci_text, "python-version"),
                  shipped_candidate("javascript", ci_text, "node-version"),
                  {"language": "shell"}]
    _request, result = resolve_shipped(ci_text, candidates, ["python", "javascript", "shell"])
    assert isinstance(result, Refused)
    assert result.case is RefusalCase.NO_CONTAINER_DEFAULT
    assert result.languages_without_default == ("shell",)

def test_only_the_languages_the_card_declares_are_probed_in_the_guest():
    # A Swift-only card never asks the guest for cargo, though Rust's packet names it.
    harness = Harness()
    harness.run(raw=raw_input(ci=ci_readable("macos"), languages=(), declared=["Swift"]))
    tool_probes = [argv[-1] for argv in harness.processes.probes if "command -v" in argv[-1]]
    assert tool_probes == ["command -v swift"]
    [(argv, _cwd)] = harness.processes.issued
    assert "cargo" not in argv[-1]
