"""Gate characterization cases: test_gate_suite_installs_1."""

from __future__ import annotations

from pathlib import Path
import pytest
import gate_suite
from gate_suite import EnvironmentKind
import shlex
import subprocess

from testing.test_gate_suite_checks_support import (
    CLOSING_LINE,
)

from testing.test_gate_suite_execution_support import (
    CARD_COMMAND,
    DASH,
    Harness,
    SCRATCH,
    TOKEN,
    TOKEN_PATH,
    WORKTREE,
    container_raw,
    guest_raw,
    mac_raw,
)

from testing.test_gate_suite_findings_support import (
    CORE,
    PACKET_DIR,
    RUST_FOLDER,
    ci_readable,
    raw_input,
)

from testing.test_gate_suite_installs_support import (
    SUITE_127,
    cell_harness,
    composed,
    run_cells,
    stating_no_install,
    with_dependencies,
    with_installs,
)

from testing.test_gate_suite_matrices_support import (
    PY_FOLDERS,
    guest_passed,
)

from testing.test_gate_suite_resources_support import (
    GUEST_NAME,
)


CONTAINER_WHERE = "node:22, arm64"

NODE_ENV_LINE = f"Environment: container {DASH} {CONTAINER_WHERE}"

GUEST_ENV_LINE = f"Environment: macos-guest {DASH} swift-guest"

RUN_IN_GUEST = "the macOS guest swift-guest"

NODE_RAW = {"languages": ("javascript", "typescript")}

def node_harness(card: str | None = None) -> Harness:
    harness = Harness(card=card)
    with_installs(harness, "javascript", container="`i-js`")
    with_installs(harness, "typescript", container="`i-ts`")
    return harness

def test_container_runs_installs_then_dependencies_then_the_suite():
    harness = node_harness(with_dependencies())
    harness.run(raw=container_raw(**NODE_RAW))
    [(argv, _cwd)] = harness.processes.issued
    assert argv[-3:-1] == ["sh", "-c"] and len(argv) == 11
    assert argv[-1] == (
        "{ { i-js\n} || { echo 'tok123 install javascript' >&2; exit 97; }\n"
        "{ i-ts\n} || { echo 'tok123 install typescript' >&2; exit 97; }\n"
        "{ dep\n} || { echo 'tok123 dependencies' >&2; exit 97; }\n"
        f"{CARD_COMMAND}\n}}")

def test_guest_runs_installs_then_dependencies_then_the_suite():
    harness = Harness(card=with_dependencies())
    with_installs(harness, "rust", guest="`i-rust && export A=1`")
    with_installs(harness, "swift", guest="`i-swift`")
    harness.run(raw=raw_input(ci=ci_readable("macos"), languages=("rust", "swift")))
    [(argv, _cwd)] = harness.processes.issued
    assert argv == ["tart", "exec", "swift-guest", "sh", "-c",
                    f'export PATH={RUST_FOLDER}:"$PATH" && cd {shlex.quote(SCRATCH)} && '
                    "{ { i-rust && export A=1\n} || "
                    "{ echo 'tok123 install rust' >&2; exit 97; }\n"
                    "{ i-swift\n} || { echo 'tok123 install swift' >&2; exit 97; }\n"
                    "{ dep\n} || { echo 'tok123 dependencies' >&2; exit 97; }\n"
                    f"{CARD_COMMAND}\n}}"]

def test_identical_install_commands_run_once():
    harness = Harness()
    with_installs(harness, "javascript", container="`same`")
    with_installs(harness, "typescript", container="`same`")
    harness.run(raw=container_raw(**NODE_RAW))
    [(argv, _cwd)] = harness.processes.issued
    assert argv[-1] == composed(("install javascript", "same"))

def test_stated_none_installs_and_none_dependencies_issue_the_card_command_exactly():
    harness = Harness(card=with_dependencies("none"))
    path = Path(CORE) / PACKET_DIR / "python" / "environment.md"
    packet = harness.files.files[path]
    installs = gate_suite.language_install("python", packet)
    assert installs.container is gate_suite.NO_INSTALL and installs.guest is gate_suite.NO_INSTALL
    assert gate_suite.read_card_dependencies(harness.files.files[
        Path(WORKTREE) / "system/projects/demo/project.md"]) is None
    harness.run(raw=container_raw())
    assert harness.processes.issued == [(["podman", "run", "--rm", "-v", f"{WORKTREE}:/work",
                                          "-w", "/work", "python:3.12", "sh", "-c",
                                          CARD_COMMAND], WORKTREE)]
    guest = Harness(card=with_dependencies("none"))
    guest.run(raw=guest_raw())
    assert guest.processes.issued[0][0][-1] == f"cd {shlex.quote(SCRATCH)} && {CARD_COMMAND}"

def test_an_installs_export_reaches_the_test_command():
    text = gate_suite.compose_shell([("python", "export FROM_INSTALL=reached")], None,
                                    'printf "%s" "$FROM_INSTALL"', "tok")
    done = subprocess.run(["/bin/sh", "-c", text], capture_output=True, text=True)
    assert (done.returncode, done.stdout) == (0, "reached")

def test_a_failing_install_stops_the_shell_before_the_test_command_and_names_its_stage():
    text = gate_suite.compose_shell([("python", "echo installing && false")], "dep",
                                    "echo suite ran", "tok")
    done = subprocess.run(["/bin/sh", "-c", text], capture_output=True, text=True)
    assert done.returncode == gate_suite.STAGE_STATUS
    assert done.stdout == "installing\n" and done.stderr == "tok install python\n"

def test_nothing_added_leaves_the_test_command_exactly():
    assert gate_suite.compose_shell([], None, CARD_COMMAND, "tok") == CARD_COMMAND

def test_owners_mac_runs_no_install_and_no_dependencies():
    harness = Harness(card=with_dependencies())
    with_installs(harness, "python", container="`i-py`", guest="`g-py`")
    harness.run(raw=mac_raw())
    assert harness.processes.issued == [(gate_suite.mac_argv(CARD_COMMAND), WORKTREE)]
    assert gate_suite.mac_argv(CARD_COMMAND) == ["sh", "-c", CARD_COMMAND]

def test_owners_mac_exit_127_stays_the_suites_status():
    harness = Harness()
    harness.processes.suite = SUITE_127
    result = harness.run(raw=mac_raw())
    assert result.status == 127
    assert harness.out.getvalue() == f"Environment: owners-mac {DASH} no CI\nsuite out\n"
    assert harness.err.getvalue() == "sh: 1: pytest: not found\n"

def test_packet_stating_no_container_install_is_not_ready_and_issues_nothing():
    harness = Harness()
    stating_no_install(harness, "python", "Container")
    result = harness.run(raw=container_raw())
    where = "python:3.12, arm64"
    assert harness.processes.issued == [] and not result.suite_issued
    assert harness.processes.probes == [["podman", "info"]]
    assert harness.out.getvalue() == (
        f"Environment: container {DASH} {where}\n"
        f"Environment: not-ready {DASH} {where} {DASH} "
        "the python packet states no container install\n")
    assert harness.err.getvalue() == (
        f"gate_suite: the environment was not ready for the suite in {where}, because the "
        f"python packet states no container install.\n{CLOSING_LINE}\n")
    assert result.status == 1
    assert result.environment_lines == tuple(harness.out.getvalue().splitlines())

def test_packet_stating_no_guest_install_is_not_ready_after_the_guest_checks():
    harness = Harness()
    stating_no_install(harness, "python", "Guest")
    result = harness.run(raw=guest_raw())
    assert harness.processes.issued == [] and harness.processes.pipes == []
    assert any(p[:2] == ["tart", "list"] for p in harness.processes.probes)
    assert TOKEN_PATH in harness.files.written and TOKEN_PATH in harness.files.removed
    assert harness.out.getvalue() == (
        f"{GUEST_ENV_LINE}\nEnvironment: not-ready {DASH} swift-guest {DASH} "
        "the python packet states no guest install\n")
    assert harness.err.getvalue() == (
        f"gate_suite: the environment was not ready for the suite in {RUN_IN_GUEST}, because "
        f"the python packet states no guest install.\n{CLOSING_LINE}\n")
    assert result.status == 1 and not result.suite_issued

def test_failed_install_is_not_ready_not_a_red_suite():
    harness = node_harness(with_dependencies())
    harness.processes.suite = gate_suite.Completed(
        5, "installing\n", f"boom\n{TOKEN} install javascript\n")
    result = harness.run(raw=container_raw(**NODE_RAW))
    assert result.status == 1 and result.suite_issued
    assert result.not_ready == gate_suite.NotReady(
        gate_suite.NotReadyCause.INSTALL_FAILED, EnvironmentKind.CONTAINER, "javascript")
    assert harness.out.getvalue() == (
        f"{NODE_ENV_LINE}\nEnvironment: not-ready {DASH} {CONTAINER_WHERE} {DASH} "
        "the javascript container install failed\n")
    assert harness.err.getvalue() == (
        "installing\nboom\n"
        f"gate_suite: the environment was not ready for the suite in {CONTAINER_WHERE}, because "
        f"the javascript container install failed.\n{CLOSING_LINE}\n")

def test_failed_guest_install_is_not_ready_whatever_the_process_status():
    harness = Harness()
    with_installs(harness, "python", guest="`g-py`")
    harness.processes.suite = gate_suite.Completed(0, "", f"{TOKEN} install python\n")
    result = harness.run(raw=guest_raw())
    assert result.status == 1
    assert f"Environment: not-ready {DASH} swift-guest {DASH} the python guest install failed\n" \
        in harness.out.getvalue()
    assert harness.err.getvalue().endswith(
        f"because the python guest install failed.\n{CLOSING_LINE}\n")

def test_failed_dependencies_command_is_not_ready():
    harness = node_harness(with_dependencies())
    harness.processes.suite = gate_suite.Completed(1, "", f"npm ERR\n{TOKEN} dependencies\n")
    result = harness.run(raw=container_raw(**NODE_RAW))
    assert result.status == 1
    assert harness.out.getvalue().endswith(
        f"Environment: not-ready {DASH} {CONTAINER_WHERE} {DASH} "
        "the card's dependencies command failed\n")
    assert harness.err.getvalue() == (
        "npm ERR\n"
        f"gate_suite: the environment was not ready for the suite in {CONTAINER_WHERE}, because "
        f"the card's dependencies command failed.\n{CLOSING_LINE}\n")

@pytest.mark.parametrize("where", ["container", "guest"])
def test_exit_127_from_the_suite_is_not_ready(where):
    harness = Harness()
    harness.processes.suite = SUITE_127
    result = harness.run(raw=container_raw() if where == "container" else guest_raw())
    environment = ("python:3.12, arm64" if where == "container" else "swift-guest")
    kind = "container" if where == "container" else "macos-guest"
    run_in = environment if where == "container" else RUN_IN_GUEST
    assert harness.out.getvalue() == (
        f"Environment: {kind} {DASH} {environment}\n"
        f"Environment: not-ready {DASH} {environment} {DASH} "
        "the test command exited 127, the status the shell gives a command it cannot find\n"
        "suite out\n")
    assert harness.err.getvalue() == (
        "sh: 1: pytest: not found\n"
        f"gate_suite: the environment was not ready for the suite in {run_in}, because the "
        "test command exited 127, the status the shell gives a command it cannot find.\n")
    assert CLOSING_LINE not in harness.err.getvalue()
    assert result.status == 1 and result.suite_issued

def test_a_stage_line_with_another_runs_token_is_not_read():
    harness = node_harness()
    harness.processes.suite = gate_suite.Completed(2, "suite out\n", "other install python\n")
    result = harness.run(raw=container_raw(**NODE_RAW))
    assert result.status == 2
    assert harness.out.getvalue() == f"{NODE_ENV_LINE}\nsuite out\n"
    assert harness.err.getvalue() == "other install python\n"

NEITHER = "neither passed nor failed, because the environment was not ready."

def guest_argvs(harness: Harness) -> list[list[str]]:
    return [argv for argv, _cwd in harness.processes.issued if argv[0] == "tart"]

def test_every_container_cell_runs_the_container_install():
    harness = cell_harness(container="`c-py`", guest="`g-py`", dependencies="dep")
    run_cells(harness)
    podman = [argv for argv, _cwd in harness.processes.issued if argv[0] == "podman"]
    assert len(podman) == 2
    for argv in podman:
        assert argv[-1] == composed(("install python", "c-py"), ("dependencies", "dep"))

def test_the_guest_cell_of_a_mixed_matrix_runs_the_guest_install():
    harness = cell_harness(container="`c-py`", guest="`g-py`", dependencies="dep")
    run_cells(harness)
    shell = composed(("install python", "g-py"), ("dependencies", "dep"))
    assert [argv[-1] for argv in guest_argvs(harness)] == [
        f'export PATH={shlex.quote(folder)}:"$PATH" && cd {shlex.quote(SCRATCH)} && {shell}'
        for folder in PY_FOLDERS[1:2]]

def test_not_ready_container_cell_is_declared_after_the_environment_lines():
    harness = cell_harness(container="`c-py`", results={
        "python:3.11": gate_suite.Completed(1, "installing\n", f"{TOKEN} install python\n")})
    result = run_cells(harness)
    lines = harness.out.getvalue().splitlines()
    assert lines[:3] == [f"Environment: container {DASH} python:3.11, arm64",
                         f"Environment: container {DASH} python:3.12, arm64",
                         f"Environment: macos-guest {DASH} {GUEST_NAME}, toolchain 3.12"]
    assert lines[3] == (f"Environment: not-ready {DASH} python:3.11, arm64 {DASH} "
                        "the python container install failed")
    assert lines[4] == "installing"
    assert f"gate_suite: the run in python:3.11, arm64 {NEITHER}" in lines
    assert result.environment_lines[3] == lines[3]

def test_not_ready_guest_cell_names_its_toolchain():
    harness = cell_harness(guest="`g-py`", results={
        "guest-0": gate_suite.Completed(0, "", f"{TOKEN} install python\n")})
    run_cells(harness)
    lines = harness.out.getvalue().splitlines()
    assert lines[3] == (f"Environment: not-ready {DASH} {GUEST_NAME}, toolchain 3.12 {DASH} "
                        "the python guest install failed")
    assert (f"gate_suite: the run in the macOS guest {GUEST_NAME}, toolchain 3.12 {NEITHER}"
            in lines)

def test_not_ready_cell_counts_as_status_1_and_others_stand():
    harness = cell_harness(container="`c-py`", results={
        "python:3.12": gate_suite.Completed(0, "", f"{TOKEN} dependencies\n")})
    result = run_cells(harness)
    assert [cell.status for cell in result.cells] == [0, 1, 0]
    assert result.status == 1
    lines = harness.out.getvalue().splitlines()
    assert "gate_suite: the run in python:3.11, arm64 passed." in lines
    assert f"gate_suite: the run in python:3.12, arm64 {NEITHER}" in lines
    assert guest_passed("3.12") in lines
    assert lines[3] == (f"Environment: not-ready {DASH} python:3.12, arm64 {DASH} "
                        "the card's dependencies command failed")

def test_exit_127_in_one_cell_is_that_cells_not_ready():
    harness = cell_harness(results={
        "python:3.11": gate_suite.Completed(2, "failed\n", ""),
        "python:3.12": gate_suite.Completed(127, "", "sh: pytest: not found\n")})
    result = run_cells(harness)
    assert result.status == 2
    assert [cell.status for cell in result.cells] == [2, 1, 0]
    assert result.cells[1].not_ready == gate_suite.NotReady(
        gate_suite.NotReadyCause.TEST_TOOL_NOT_FOUND, EnvironmentKind.CONTAINER)
    assert (f"Environment: not-ready {DASH} python:3.12, arm64 {DASH} the test command exited "
            "127, the status the shell gives a command it cannot find"
            in harness.out.getvalue().splitlines())

def test_packet_stating_no_install_skips_only_that_kind_of_cell():
    harness = cell_harness(container="`c-py`")
    path = Path(CORE) / PACKET_DIR / "python" / "environment.md"
    harness.files.files[path] = harness.files.files[path].replace("**Guest install:** none\n", "")
    result = run_cells(harness)
    assert guest_argvs(harness) == []
    assert len([a for a, _ in harness.processes.issued if a[0] == "podman"]) == 2
    lines = harness.out.getvalue().splitlines()
    assert lines[3:4] == [
        f"Environment: not-ready {DASH} {GUEST_NAME}, toolchain 3.12 {DASH} "
        "the python packet states no guest install"]
    assert [cell.status for cell in result.cells] == [0, 0, 1] and result.status == 1
    assert [cell.target.kind for cell in result.cells if cell.not_ready] == [
        EnvironmentKind.MACOS_GUEST]

def test_packet_stating_no_container_install_skips_only_the_container_cells():
    # CP-837 and CP-840 for the other kind: a packet with no `**Container install:**` line issues
    # no container cell, each is not ready, and the guest cell still runs and stands.
    harness = cell_harness(guest="`g-py`")
    path = Path(CORE) / PACKET_DIR / "python" / "environment.md"
    harness.files.files[path] = harness.files.files[path].replace(
        "**Container install:** none\n", "")
    result = run_cells(harness)
    assert [a for a, _ in harness.processes.issued if a[0] == "podman"] == []
    assert len(guest_argvs(harness)) == 1
    lines = harness.out.getvalue().splitlines()
    assert lines[3:5] == [
        f"Environment: not-ready {DASH} python:3.11, arm64 {DASH} "
        "the python packet states no container install",
        f"Environment: not-ready {DASH} python:3.12, arm64 {DASH} "
        "the python packet states no container install"]
    assert f"gate_suite: the run in python:3.11, arm64 {NEITHER}" in lines
    assert f"gate_suite: the run in python:3.12, arm64 {NEITHER}" in lines
    assert guest_passed("3.12") in lines
    assert [cell.status for cell in result.cells] == [1, 1, 0] and result.status == 1
    assert result.environment_lines[3:] == tuple(lines[3:5])
