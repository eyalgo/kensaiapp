"""Gate characterization cases: test_gate_suite_execution_1."""

from __future__ import annotations

from pathlib import Path
import pytest
import gate_suite
from gate_suite import Architecture, EnvironmentKind, Resolved
import json
import shlex

from testing.test_gate_suite_execution_support import (
    DASH,
    Harness,
    MAPPED,
    PRODUCT_WORKTREE,
    SCRATCH,
    TOKEN,
    TOKEN_PATH,
    WORKTREE,
    _guest_outcomes,
    _unreachable,
    card_text,
    container_raw,
    guest_raw,
    mac_raw,
)

from testing.test_gate_suite_findings_support import (
    CI_FILE,
    source,
)


NASTY_COMMANDS = [
    "python3 -m pytest core/tools/ -q && echo done",
    'pytest -k "a b" -q',
    "pytest -k 'it''s' -q",
    "echo $(whoami) `id` ; pytest",
    "pytest 'dir with spaces/' && echo 'it\"s'",
]

@pytest.mark.parametrize("command", NASTY_COMMANDS)
def test_each_environment_receives_unchanged_card_shell_text(command):
    mac = Harness(card=card_text(command))
    mac.run(raw=mac_raw())
    assert mac.processes.issued == [(["sh", "-c", command], WORKTREE)]

    box = Harness(card=card_text(command))
    box.run(raw=container_raw())
    assert box.processes.issued == [(["podman", "run", "--rm", "-v", f"{WORKTREE}:/work", "-w",
                                      "/work", "python:3.12", "sh", "-c", command], WORKTREE)]

    guest = Harness(card=card_text(command))
    guest.run(raw=guest_raw())
    [(argv, cwd)] = guest.processes.issued
    assert argv[:5] == ["tart", "exec", "swift-guest", "sh", "-c"] and len(argv) == 6
    assert argv[5] == f"cd {shlex.quote(SCRATCH)} && {command}"
    assert cwd == WORKTREE

def test_a_command_with_a_newline_crosses_every_argv_boundary_as_one_argument():
    command = "pytest -q\nexport A='b c' && pytest"
    resolved = Resolved(kind=EnvironmentKind.CONTAINER, image="python", tag="3.12",
                        architecture=Architecture.ARM64, owners_mac_cause=None)
    assert gate_suite.mac_argv(command) == ["sh", "-c", command]
    assert gate_suite.container_argv(resolved, command, WORKTREE)[-1] == command
    guest = gate_suite.Guest("g", ())
    assert gate_suite.guest_argv(guest, command, MAPPED)[-1] == (
        f"cd {shlex.quote(MAPPED)} && {command}")

def test_an_amd64_container_adds_the_architecture_before_the_image():
    harness = Harness()
    harness.run(raw=container_raw(amd64={"source": source(anchor="runs-on: ubuntu-latest")}))
    [(argv, _cwd)] = harness.processes.issued
    assert argv[:9] == ["podman", "run", "--rm", "-v", f"{WORKTREE}:/work", "-w", "/work",
                        "--arch", "amd64"]
    assert argv[9] == "python:3.12"

def test_the_card_command_loses_its_markup_and_comment_and_nothing_else():
    harness = Harness(card="**Test command:** `python3 -m pytest 'a b' -q`   <!-- why -->\n")
    harness.run(raw=mac_raw())
    assert harness.processes.issued[0][0] == ["sh", "-c", "python3 -m pytest 'a b' -q"]

@pytest.mark.parametrize("kind", ["relative", "fixed"])
def test_path_topologies_execute_product_checkout(kind):
    harness = Harness(kind=kind)
    seen = []
    original = harness.files.read_text

    def spy(path):
        seen.append(path)
        return original(path)

    harness.files.read_text = spy
    harness.run(raw=container_raw())
    [(argv, cwd)] = harness.processes.issued
    # Product facts come from the product checkout, and the suite runs there too: an external
    # product's tests are not in the instance worktree.
    expected_root = PRODUCT_WORKTREE if kind == "fixed" else WORKTREE
    assert cwd == expected_root and f"{expected_root}:/work" in argv
    assert Path(expected_root) / CI_FILE in seen
    assert not any(str(path).startswith(PRODUCT_WORKTREE) for path in seen) or kind == "fixed"

def test_readiness_failure_issues_no_suite_guest_not_running():
    harness = Harness()
    harness.processes.when("tart", "list", result=gate_suite.Completed(
        0, json.dumps([{"Name": "swift-guest", "State": "stopped"}]), ""))
    status = harness.run(raw=guest_raw()).status
    assert status != 0
    _unreachable(harness, stderr_fragment="gate_suite: the macOS guest swift-guest is not running.")

def test_readiness_failure_issues_no_suite_guest_missing():
    harness = Harness()
    harness.processes.when("tart", "list", result=gate_suite.Completed(0, "[]", ""))
    assert harness.run(raw=guest_raw()).status != 0
    _unreachable(harness, stderr_fragment="the macOS guest swift-guest is not running.")

def test_readiness_failure_guest_does_not_answer():
    harness = Harness()
    harness.processes.when("tart", "exec", "swift-guest", "true",
                           result=gate_suite.Completed(1, "", "no route\n\n"))
    assert harness.run(raw=guest_raw()).status != 0
    _unreachable(harness, stderr_fragment="the macOS guest swift-guest cannot be reached through "
                                          "tart exec.")
    assert "The check that failed reported: no route\n" in harness.err.getvalue()

@pytest.mark.parametrize("scripted", [
    gate_suite.Completed(1, "", "No such file\n"),
])
def test_readiness_failure_guest_cannot_see_this_checkout(scripted):
    harness = Harness()
    harness.processes.when("tart", "exec", "swift-guest", "sh", "-c", result=scripted)
    assert harness.run(raw=guest_raw()).status != 0
    _unreachable(harness, stderr_fragment=f"the macOS guest swift-guest cannot see this run's "
                                          f"checkout, {WORKTREE}.")
    assert harness.processes.probes[-1][-1].count(f".gate_suite_token_{TOKEN}") == 1
    # The token is looked for at the run's own folder inside the guest, never at a share's root.
    assert harness.processes.probes[-1] == [
        "tart", "exec", "swift-guest", "sh", "-c",
        f"test -f {shlex.quote(MAPPED + '/.gate_suite_token_' + TOKEN)}"]

def test_readiness_failure_tart_missing():
    harness = Harness()
    harness.processes.when("tart", result=gate_suite.ExecutableMissing("tart"))
    assert harness.run(raw=guest_raw()).status != 0
    _unreachable(harness, stderr_fragment="gate_suite: tart was not found on PATH, so the macOS "
                                          "guest cannot be reached.")
    assert "The check that failed reported" not in harness.err.getvalue()

def test_readiness_failure_podman_stopped_unavailable_and_missing():
    stopped = Harness()
    stopped.processes.when("podman", "info", result=gate_suite.Completed(1, "", "boom\n"))
    stopped.processes.when("podman", "machine", result=gate_suite.Completed(0, "stopped\n", ""))
    assert stopped.run(raw=container_raw()).status != 0
    _unreachable(stopped, stderr_fragment="gate_suite: the Podman machine is not running.")

    other = Harness()
    other.processes.when("podman", "info", result=gate_suite.Completed(125, "", "weird\n"))
    other.processes.when("podman", "machine", result=gate_suite.Completed(0, "running\n", ""))
    assert other.run(raw=container_raw()).status != 0
    _unreachable(other, stderr_fragment="gate_suite: Podman cannot be reached.")
    assert "The check that failed reported: weird" in other.err.getvalue()

    missing = Harness()
    missing.processes.when("podman", result=gate_suite.ExecutableMissing("podman"))
    assert missing.run(raw=container_raw()).status != 0
    _unreachable(missing, stderr_fragment="gate_suite: podman was not found on PATH.")

def test_a_run_given_no_guest_is_unreachable_not_a_fallback():
    harness = Harness(guest=None)
    result = harness.run(raw=guest_raw())
    assert result.status != 0 and harness.processes.issued == []
    assert harness.first_line == f"Environment: macos-guest {DASH} {gate_suite.NO_GUEST}"
    assert gate_suite.NO_GUEST_LINE in harness.err.getvalue()
    assert harness.processes.probes == []

def test_readiness_failure_keeps_resolved_declaration():
    harness = Harness()
    harness.processes.when("podman", "info", result=gate_suite.Completed(1, "", "x\n"))
    harness.run(raw=container_raw())
    assert harness.first_line == f"Environment: container {DASH} python:3.12, arm64"

def test_no_fallback_or_provisioning_call_ever_happens():
    harness = Harness()
    harness.processes.when("tart", "exec", "swift-guest", "true",
                           result=gate_suite.Completed(1, "", ""))
    harness.run(raw=guest_raw())
    forbidden = {"clone", "run", "start", "pull", "init", "create"}
    for argv in harness.processes.probes:
        assert not (forbidden & set(argv[1:3])), argv
    assert harness.processes.issued == []

def test_every_guest_process_in_every_outcome_is_a_tart_list_or_a_tart_exec():
    for name, harness in _guest_outcomes().items():
        seen = [*harness.processes.probes, *(argv for argv, _cwd in harness.processes.issued),
                *(consumer for _producer, consumer, _cwd in harness.processes.pipes)]
        for argv in seen:
            assert argv[:2] in (["tart", "list"], ["tart", "exec"]), (name, argv)

@pytest.mark.parametrize("outcome", ["success", "probe-fails", "suite-fails", "execution-error"])
def test_guest_identity_token_is_removed_on_every_outcome(outcome):
    harness = Harness()
    unrelated = Path(WORKTREE) / "keep.txt"
    harness.files.files[unrelated] = "keep"
    if outcome == "probe-fails":
        harness.processes.when("tart", "exec", "swift-guest", "sh", "-c",
                               result=gate_suite.Completed(1, "", ""))
    if outcome == "suite-fails":
        harness.processes.suite = gate_suite.Completed(3, "", "bad\n")
    if outcome == "execution-error":
        harness.processes.suite_error = RuntimeError("runner died")
        with pytest.raises(RuntimeError):
            harness.run(raw=guest_raw())
    else:
        harness.run(raw=guest_raw())
    assert harness.files.written == [TOKEN_PATH]
    assert harness.files.removed == [TOKEN_PATH]
    assert TOKEN_PATH not in harness.files.files
    assert harness.files.files[unrelated] == "keep"

def test_the_token_is_written_before_the_probe_and_the_other_environments_write_none():
    harness = Harness()
    harness.run(raw=guest_raw())
    order = [entry[1] for entry in harness.events.log if entry[0] in ("files", "process")]
    assert order.index("write") < max(i for i, step in enumerate(order) if step == "probe")
    assert order.index("remove") > order.index("issue")
    for raw in (container_raw(), mac_raw()):
        other = Harness()
        other.run(raw=raw)
        assert other.files.written == []
