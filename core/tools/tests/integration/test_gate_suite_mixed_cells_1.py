"""Gate characterization cases: test_gate_suite_mixed_cells_1."""

from __future__ import annotations

from pathlib import Path
import pytest
import gate_suite

from testing.test_gate_suite_execution_support import (
    DASH,
    WORKTREE,
    with_guest,
)

from testing.test_gate_suite_findings_support import (
    RUST_FOLDER,
    candidate,
)

from testing.test_gate_suite_matrices_support import (
    GUEST_LINES,
    GUEST_VERSION,
    LINUX_LINES,
    MISSING_PYTHON,
    MIXED_CI_TEXT,
    VERSION_REPORTS,
    guest_passed,
    mixed_harness,
    mixed_raw,
    mixed_run,
    node_version,
    passed_line,
    python_version,
    version_refusal,
)

from testing.test_gate_suite_resources_support import (
    CLOSING,
    GUEST_NAME,
)


def stopped_before_any_suite(harness: Harness, result, message: str) -> None:
    assert result.status == gate_suite.REFUSAL_STATUS and not result.suite_issued
    assert harness.processes.issued == []
    assert harness.out.getvalue() == "\n".join([*LINUX_LINES, *GUEST_LINES]) + "\n"
    assert harness.err.getvalue().count(message) == 1
    assert harness.err.getvalue().endswith(f"{CLOSING}\n")

def test_mixed_declarations_precede_every_effect():
    # CP-792, CP-793, design T6: three distinct lines, in cell order, before anything else happens.
    for platforms, expected in ((("linux", "macos"), [*LINUX_LINES, *GUEST_LINES]),
                                (("macos", "linux"), [*GUEST_LINES, *LINUX_LINES])):
        harness = mixed_harness()
        mixed_run(harness, *platforms)
        assert len(set(expected)) == 3
        assert harness.out.getvalue().splitlines()[:3] == expected
        declared = [index for index, event in enumerate(harness.events.log)
                    if event[:2] == ("stdout", "write") and event[2].startswith("Environment:")]
        other = [index for index, event in enumerate(harness.events.log)
                 if event[0] in ("process", "workspace", "lock", "files")
                 or event[:2] == ("stderr", "write")
                 or (event[:2] == ("stdout", "write") and not event[2].startswith("Environment:"))]
        assert len(declared) == 3 and max(declared) < min(other)

    # A run given no guest still declares its versioned guest line before the reason it stops.
    harness = with_guest(mixed_harness(), None)
    result = mixed_run(harness)
    no_guest = [f"Environment: macos-guest {DASH} {gate_suite.NO_GUEST}, toolchain {GUEST_VERSION}"]
    assert harness.out.getvalue() == "\n".join([*LINUX_LINES, *no_guest]) + "\n"
    assert result.status == gate_suite.REFUSAL_STATUS and harness.processes.issued == []
    assert harness.err.getvalue() == (
        f"{gate_suite.NO_GUEST_LINE}\n{CLOSING}\n")

def test_mixed_preflight_refuses_before_any_suite():
    # CP-794, design T7: each failing check stops the whole gate, is said once, and prints no
    # result.
    harness = mixed_harness()
    harness.processes.when("podman", "info", result=gate_suite.ExecutableMissing("podman"))
    stopped_before_any_suite(harness, mixed_run(harness),
                             "gate_suite: podman was not found on PATH.")
    assert not [p for p in harness.processes.probes if p[0] == "tart"]

    unshared = {"name": GUEST_NAME, "shares": [{"host": "/elsewhere", "guest": "/Volumes/x"}]}
    harness = with_guest(mixed_harness(), unshared)
    result = mixed_run(harness)
    stopped_before_any_suite(harness, result, "is under none of the shares the macOS guest")
    assert harness.processes.probes == [["podman", "info"]]

    harness = mixed_harness()
    harness.processes.when("tart", "list", result=gate_suite.Completed(0, "[]", ""))
    stopped_before_any_suite(harness, mixed_run(harness),
                             f"gate_suite: the macOS guest {GUEST_NAME} is not running.")

    harness = mixed_harness()
    harness.processes.fail_when(lambda argv: argv[-1:] == ["true"],
                                gate_suite.Completed(1, "", "no answer\n"))
    stopped_before_any_suite(
        harness, mixed_run(harness),
        f"gate_suite: the macOS guest {GUEST_NAME} cannot be reached through tart exec.")

    harness = mixed_harness()
    harness.processes.fail_when(lambda argv: argv[-1].startswith("test -f "),
                                gate_suite.Completed(1, "", ""))
    stopped_before_any_suite(
        harness, mixed_run(harness),
        f"gate_suite: the macOS guest {GUEST_NAME} cannot see this run's checkout, {WORKTREE}.")
    # The token that proves the share is written in the original checkout, never a container copy.
    assert harness.files.written == [Path(WORKTREE) / f".gate_suite_token_tok1"]
    assert harness.workspaces.sources == [WORKTREE, WORKTREE]

    harness = mixed_harness()
    harness.processes.fail_when(lambda argv: "command -v python3" in argv[-1], MISSING_PYTHON)
    stopped_before_any_suite(
        harness, mixed_run(harness),
        f"gate_suite: the macOS guest {GUEST_NAME} has no python3, the tool python's gates run "
        "with, on the guest's PATH.")

    # A later tool is looked for before any suite, though the earlier one was found.
    harness = mixed_harness(ci_text=MIXED_CI_TEXT)
    seen = []
    harness.processes.fail_when(
        lambda argv: "command -v node" in argv[-1] and not seen.append(argv) and len(seen) == 2,
        gate_suite.Completed(1, "", ""))
    raw = mixed_raw(languages=("javascript", "typescript"), versions=("22",),
                    candidates=[node_version("javascript", "22"),
                                node_version("typescript", "22")])
    result = harness.run(raw=raw)
    assert len(seen) == 2 and result.status == gate_suite.REFUSAL_STATUS
    assert harness.processes.issued == []
    assert "has no node, the tool typescript's gates run with" in harness.err.getvalue()

def test_the_guest_version_is_checked_for_the_newest_before_submission():
    # CP-805, design T8: a guest at Python 3.9.6 cannot run the guest cell, at the newest version
    # (3.12), and nothing runs.
    harness = mixed_harness(reports={"python3": gate_suite.Completed(0, "Python 3.9.6\n", "")})
    result = mixed_run(harness, versions=("3.11", "3.12"))
    assert result.status == gate_suite.REFUSAL_STATUS and not result.suite_issued
    assert harness.processes.issued == []
    assert harness.err.getvalue() == version_refusal("python3", "3.12", "python")
    assert not any(line.startswith("gate_suite: the run in") for line in
                   harness.out.getvalue().splitlines())

    # 3.11.9 holds the older 3.11 but not the newest, 3.12, which is found before any suite starts.
    harness = mixed_harness()
    result = mixed_run(harness, versions=("3.11", "3.12"))
    assert harness.processes.issued == [] and result.status == gate_suite.REFUSAL_STATUS
    assert harness.err.getvalue() == version_refusal("python3", "3.12", "python")

    # A guest whose tool reports the one version runs the cell, and exits 0.
    harness = mixed_harness(linux_cells=1)
    result = mixed_run(harness, versions=("3.11",))
    assert result.status == 0 and result.suite_issued and len(harness.processes.issued) == 2
    assert harness.out.getvalue().splitlines()[-2:] == [
        passed_line("python:3.11, arm64"), guest_passed("3.11")]

@pytest.mark.parametrize("language, version, out, err, status, accepted", VERSION_REPORTS)
def test_guest_version_matching_compares_textual_components(language, version, out, err, status,
                                                            accepted):
    # Design T8: the CI's dot-separated parts begin the tool's, compared as text, and the report
    # is the tool's own version line, not any number written elsewhere in it.
    tool = "python3" if language == "python" else "node"
    candidates = ([python_version(version)] if language == "python"
                  else [node_version("javascript", version)])
    harness = mixed_harness(reports={tool: gate_suite.Completed(status, out, err)},
                            linux_cells=1)
    result = harness.run(raw=mixed_raw(languages=(language,), versions=(version,),
                                       candidates=candidates))
    assert (result.status == 0) is accepted
    assert bool(harness.processes.issued) is accepted
    if not accepted:
        assert harness.err.getvalue() == version_refusal(tool, version, language)

def test_every_tool_must_report_every_guest_cell_version():
    harness = mixed_harness(reports={"node": gate_suite.Completed(0, "v22.3.0\n", "")},
                            linux_cells=1)
    raw = mixed_raw(languages=("javascript", "typescript"), versions=("22",),
                    candidates=[node_version("javascript", "22"), node_version("typescript", "22")])
    assert harness.run(raw=raw).status == 0

    harness = mixed_harness(reports={"node": gate_suite.Completed(0, "v20.1.0\n", "")},
                            linux_cells=1)
    assert harness.run(raw=raw).status == gate_suite.REFUSAL_STATUS
    assert harness.err.getvalue() == version_refusal("node", "22", "javascript")

def test_version_probes_use_the_packets_folders_and_never_install_or_switch():
    # A packet that names a folder: the tool is probed with that folder first on its PATH, and the
    # refusal names the folder.
    harness = mixed_harness(reports={"cargo": gate_suite.Completed(0, "cargo 1.84.0\n", "")},
                            linux_cells=1)
    result = harness.run(raw=mixed_raw(languages=("rust",), versions=("1.85.0",),
                                       candidates=[candidate("rust")]))
    probe = next(p for p in harness.processes.probes if p[-1].endswith(" --version"))
    assert probe == ["tart", "exec", GUEST_NAME, "sh", "-c",
                     f"export PATH={RUST_FOLDER}:\"$PATH\" && cargo --version"]
    assert result.status == gate_suite.REFUSAL_STATUS
    assert harness.err.getvalue() == version_refusal(
        "cargo", "1.85.0", "rust", f"in {RUST_FOLDER} or on the guest's PATH")

    # Shell's CI version is a distribution release, which bash does not report: refused, with
    # nothing installed, started or switched.
    harness = mixed_harness(reports={"bash": gate_suite.Completed(
        0, "GNU bash, version 5.2.15(1)-release\n", "")}, linux_cells=1)
    result = harness.run(raw=mixed_raw(languages=("shell",), versions=("24.04",),
                                       candidates=[candidate("shell")]))
    assert result.status == gate_suite.REFUSAL_STATUS and harness.processes.issued == []
    assert harness.err.getvalue() == version_refusal("bash", "24.04", "shell")
    assert all(p[0] in ("podman", "tart") and p[1] in ("info", "list", "exec")
               for p in harness.processes.probes)
