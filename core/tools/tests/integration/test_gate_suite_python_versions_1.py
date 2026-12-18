"""Gate characterization cases: test_gate_suite_python_versions_1."""

from __future__ import annotations

from pathlib import Path
import pytest
import gate_suite
from gate_suite import EnvironmentKind
import shlex

from testing.test_gate_suite_execution_support import (
    DASH,
    Harness,
    WORKTREE,
    card_text,
)

from testing.test_gate_suite_findings_support import (
    CI_FILE,
    CORE,
    PACKET_DIR,
    PACKET_TEXT,
    ci_readable,
    raw_input,
)

from testing.test_gate_suite_matrices_support import (
    CELL_TAGS,
    MATRIX_CI_TEXT,
    PYTHON_3_9,
    PY_FOLDERS,
    PY_VERSIONS,
    VERSION_REPORTS,
    event_indexes,
    guest_passed,
    installed_all,
    mixed_harness,
    mixed_raw,
    node_version,
    py_report,
    python_packet,
    python_version,
    run_python_cells,
    version_refusal,
    versioned_harness,
)

from testing.test_gate_suite_resources_support import (
    CLOSING,
    GUEST_NAME,
)


def python_refusal(version: str, folders=PY_FOLDERS, row_folder: str | None = None) -> str:
    where = f"in {row_folder}, " if row_folder else ""
    return (f"gate_suite: the macOS guest {GUEST_NAME} has no python3 at version {version}, the "
            f"version the product's CI states for python, {where}on the guest's PATH or in any "
            f"of these folders: {', '.join(folders)}.\n{CLOSING}\n")

def version_probes(harness: Harness) -> list[list[str]]:
    return [p for p in harness.processes.probes if p[-1].endswith(" --version")]

def test_python_packet_metadata_is_optional_and_section_scoped():
    tool = gate_suite.GuestTool
    # An old packet, and a three-argument descriptor, keep their meaning: no extra folders.
    old = PACKET_TEXT["python"]
    assert gate_suite.guest_tool("python", old) == tool("python", "python3", None)
    assert gate_suite.guest_tool("python", old).version_folders == ()
    assert tool("python", "python3", None) == tool("python", "python3", None, ())

    # The line is read after the table, before it, and beside a table row naming a folder.
    wanted = tool("python", "python3", None, PY_FOLDERS)
    assert gate_suite.guest_tool("python", python_packet()) == wanted
    assert gate_suite.guest_tool("python", python_packet(line_before_table=True)) == wanted
    assert gate_suite.guest_tool("python", python_packet(row_folder="/usr/local/bin")) == tool(
        "python", "python3", "/usr/local/bin", PY_FOLDERS)

    # Only the guest section's line counts, and only absolute folders in backticks.
    assert gate_suite.guest_tool("python", python_packet(line_after_section=True)) == tool(
        "python", "python3", None)
    elsewhere = ("**Versioned Python folders:** `/elsewhere/bin`\n\n" + old)
    assert gate_suite.guest_tool("python", elsewhere) == tool("python", "python3", None)
    assert gate_suite.guest_tool("python", python_packet(("/opt/py 3.12/bin", "relative/bin",
                                                          "/opt/it's/bin"))).version_folders == (
        "/opt/py 3.12/bin", "/opt/it's/bin")
    assert gate_suite.guest_tool("python", python_packet(())).version_folders == ()

    # A packet with no table has no guest default, whatever else it says.
    only_line = "## In the macOS guest\n\n**Versioned Python folders:** `/opt/py/bin`\n"
    assert gate_suite.guest_tool("python", only_line) is None

def test_python_candidates_do_not_extend_other_language_lookups():
    line = "**Versioned Python folders:** `/opt/not-node/bin`\n\n"
    text = PACKET_TEXT["javascript"].replace("## Next", line + "## Next")
    assert gate_suite.guest_tool("javascript", text) == gate_suite.GuestTool(
        "javascript", "node", None)

    harness = mixed_harness(reports={"node": gate_suite.Completed(0, "v20.1.0\n", "")},
                            linux_cells=1)
    harness.files.files[CORE / PACKET_DIR / "javascript" / "environment.md"] = text
    raw = mixed_raw(languages=("javascript",), versions=("22",),
                    candidates=[node_version("javascript", "22")])
    assert harness.run(raw=raw).status == gate_suite.REFUSAL_STATUS
    assert harness.err.getvalue() == version_refusal("node", "22", "javascript")
    assert [p[-1] for p in version_probes(harness)] == ["node --version"]

@pytest.mark.parametrize("version", PY_VERSIONS)
def test_each_installed_python_runs_its_macos_cell(version):
    # CP-810, CP-813, CP-821: the guest's own python3 is 3.9.6; the cell's Python is elsewhere.
    harness = versioned_harness(installed=installed_all(), card=card_text("python3 --version"))
    result = run_python_cells(harness, (version,))

    folder = PY_FOLDERS[PY_VERSIONS.index(version)]
    assert result.status == 0 and result.suite_issued and len(harness.processes.issued) == 2
    assert harness.processes.suite_pythons == [f"{folder}/python3"]
    assert f"Python {version}.2\n" in harness.out.getvalue()
    assert "Python 3.9.6" not in harness.out.getvalue()
    assert guest_passed(version) in harness.out.getvalue()

def test_the_guests_own_python_is_still_eligible():
    # The ordinary lookup stays a candidate: a guest whose python3 reports the version runs it
    # there, with no folder put ahead of its PATH.
    harness = versioned_harness(installed=installed_all(), ordinary=py_report("3.12"),
                                card=card_text("python3 --version"))
    assert run_python_cells(harness, ("3.12",)).status == 0
    assert harness.processes.suite_pythons == ["python3"]
    guest_suite = next(argv for argv, _ in harness.processes.issued if argv[0] == "tart")
    assert "export PATH" not in guest_suite[-1]

def test_unheld_python_refuses_before_every_suite():
    # CP-811, CP-821: the guest holds 3.11 and not the newest, 3.12; the container cells and the
    # older version it holds do not rescue the gate.
    harness = versioned_harness(installed={PY_FOLDERS[0]: py_report("3.11")}, linux_cells=2)
    result = run_python_cells(harness, ("3.11", "3.12"))

    assert result.status == gate_suite.REFUSAL_STATUS and not result.suite_issued
    assert harness.processes.issued == []
    assert harness.err.getvalue() == python_refusal("3.12")
    assert not any(line.startswith("gate_suite: the run in")
                   for line in harness.out.getvalue().splitlines())

def test_only_the_newest_version_is_looked_for_and_named_when_unheld():
    # CP-811: the guest runs at the newest version, so that is the one named when it is unheld;
    # older versions the CI states are never looked for, and a folder reporting another version
    # does not stand in for it. A folder that reports the newest one is found among the others.
    held = {PY_FOLDERS[0]: py_report("3.9"), PY_FOLDERS[3]: py_report("3.12")}
    harness = versioned_harness(installed={PY_FOLDERS[0]: py_report("3.9")}, linux_cells=3)
    run_python_cells(harness, ("3.12", "3.10", "3.8"))
    assert harness.err.getvalue() == python_refusal("3.12")
    assert harness.processes.issued == []

    harness = versioned_harness(installed=held, linux_cells=3)
    assert run_python_cells(harness, ("3.12", "3.10", "3.8")).status == 0
    assert harness.processes.suite_pythons == [f"{PY_FOLDERS[3]}/python3"]

    harness = versioned_harness(installed={}, linux_cells=3)
    run_python_cells(harness, ("3.12", "3.10", "3.8"))
    assert harness.err.getvalue() == python_refusal("3.12")
    assert harness.processes.issued == []

@pytest.mark.parametrize("report", [
    None,
    gate_suite.Completed(1, "Python 3.12.2\n", ""),
    gate_suite.Completed(0, "", ""),
    gate_suite.Completed(0, "Python 3.13.1\n", ""),
    gate_suite.Completed(0, "Python 3.9.6 (headers for 3.12.2)\n", ""),
], ids=["absent-or-not-executable", "nonzero", "empty", "wrong-version", "misleading-number"])
def test_only_an_executable_own_report_can_select_a_candidate(report):
    # CP-814: a folder named for 3.12 is not a 3.12; only its python3's own report is.
    folder = "/opt/python-3.12/bin"
    held = {} if report is None else {folder: report}
    harness = versioned_harness(installed=held, folders=(folder,))
    result = run_python_cells(harness, ("3.12",))

    assert result.status == gate_suite.REFUSAL_STATUS and harness.processes.issued == []
    assert harness.err.getvalue() == python_refusal("3.12", (folder,))
    # The candidate is run by its own location, so a python3 on PATH cannot answer for it.
    quoted = shlex.quote(f"{folder}/python3")
    assert ["tart", "exec", GUEST_NAME, "sh", "-c",
            f"test -x {quoted} && {quoted} --version"] in harness.processes.probes

def test_versioned_python_works_without_ordinary_path_python():
    # CP-810: the guest need not resolve any python3 for a candidate to satisfy the cell.
    harness = versioned_harness(installed=installed_all(), ordinary=None,
                                card=card_text("python3 --version"))
    result = run_python_cells(harness, ("3.12",))
    assert result.status == 0, harness.err.getvalue()
    assert harness.processes.suite_pythons == [f"{PY_FOLDERS[1]}/python3"]

    harness = versioned_harness(installed=installed_all(), ordinary=None)
    result = run_python_cells(harness, ("3.10",))
    assert result.status == gate_suite.REFUSAL_STATUS
    # The refusal is the version's, with the guest's own failing lookup reported beneath it.
    message, closing = python_refusal("3.10").rsplit(CLOSING, 1)[0], CLOSING
    assert harness.err.getvalue() == (
        f"{message}The check that failed reported: sh: python3: not found\n{closing}\n")

def test_a_gate_with_no_versioned_folders_still_needs_the_guests_python():
    harness = versioned_harness(installed=installed_all(), ordinary=None, folders=())
    run_python_cells(harness, ("3.12",))
    assert harness.err.getvalue().startswith(
        f"gate_suite: the macOS guest {GUEST_NAME} has no python3, the tool python's gates run "
        "with, on the guest's PATH.")

def check_host(harness: Harness):
    return harness.host, gate_suite.Guest(GUEST_NAME, ())

def test_python_reports_are_cached_by_lookup_location():
    descriptor = gate_suite.GuestTool("python", "python3", None, PY_FOLDERS)
    held = {PY_FOLDERS[0]: py_report("3.11"), PY_FOLDERS[1]: py_report("3.12")}
    harness = versioned_harness(installed=held, ordinary=PYTHON_3_9)
    host, guest = check_host(harness)

    # Locations keep their own reports, and a duplicated version changes nothing.
    chosen = gate_suite._check_guest_versions(host, guest, (descriptor,),
                                              ("3.11", "3.12", "3.11"))
    assert set(chosen) == {"3.11", "3.12"}
    assert [t.folder for tools in chosen.values() for t in tools] == [
        PY_FOLDERS[0], PY_FOLDERS[1]]
    asked = [p[-1] for p in version_probes(harness)]
    assert len(asked) == len(set(asked)) == 3

    # Compatible requested versions reuse one location's report.
    harness = versioned_harness(installed=held, ordinary=None)
    host, guest = check_host(harness)
    gate_suite._check_guest_versions(host, guest, (descriptor,), ("3", "3.11"))
    folder_probes = [p for p in version_probes(harness) if PY_FOLDERS[0] in p[-1]]
    assert len(folder_probes) == 1

    # An empty list probes nothing.
    harness = versioned_harness(installed=held)
    host, guest = check_host(harness)
    assert gate_suite._check_guest_versions(host, guest, (descriptor,), ()) == {}
    assert harness.processes.probes == []

def test_the_guest_cell_uses_its_selected_python_without_rediscovery():
    # CP-813, design T6: four Pythons are held; the one guest cell runs the newest, the same card
    # command, and no other held Python is reached.
    for platforms in (("linux", "macos"), ("macos", "linux")):
        harness = versioned_harness(installed=installed_all(), linux_cells=4,
                                    card=card_text("python3 --version"))
        result = run_python_cells(harness, PY_VERSIONS, *platforms)

        assert result.status == 0, harness.err.getvalue()
        assert harness.processes.suite_pythons == [f"{PY_FOLDERS[-1]}/python3"]
        guest_cells = [cell for cell in result.cells if cell.target.kind
                       is EnvironmentKind.MACOS_GUEST]
        assert [cell.stdout for cell in guest_cells] == [f"Python {PY_VERSIONS[-1]}.2\n"]
        suites = [argv[-1] for argv, _ in harness.processes.issued if argv[0] == "tart"]
        assert len(suites) == 1
        assert f"PATH={PY_FOLDERS[-1]}:" in suites[0]
        assert not any(other in suites[0] for other in PY_FOLDERS[:-1])
        # Nothing is looked for again once the first suite is issued.
        first_issue = min(event_indexes(harness, "process", "issue"))
        late = [i for i in event_indexes(harness, "process", "probe")
                if i > first_issue and harness.events.log[i][2][-1].endswith(" --version")]
        assert late == []

def test_every_version_check_precedes_submission_inside_guest_lock():
    # CP-812, design T6/T9: all discovery lies in the first guest hold, ahead of every suite, and
    # asks questions only.
    harness = versioned_harness(installed=installed_all(), linux_cells=4)
    assert run_python_cells(harness, PY_VERSIONS).status == 0

    log = harness.events.log
    first = (next(i for i, e in enumerate(log) if e == ("lock", "acquire")),
             next(i for i, e in enumerate(log) if e == ("lock", "release")))
    asked = [i for i in event_indexes(harness, "process", "probe")
             if log[i][2][-1].endswith(" --version")]
    assert asked and all(first[0] < i < first[1] for i in asked)
    assert max(asked) < min(event_indexes(harness, "process", "issue"))
    for argv in harness.processes.probes:
        assert argv[0] in ("podman", "tart") and argv[1] in ("info", "list", "exec")
        command = argv[-1] if argv[1] == "exec" else ""
        assert not any(word in command for word in ("brew", "install", "link", " ln "))

def test_python_candidate_folders_are_shell_data():
    folder = "/opt/py 3.12/it's;&|$(touch gone)/bin"
    command = "python3 --version && echo 'python3' ; python3 -c 'print(1)'"
    harness = versioned_harness(installed={folder: py_report("3.12")}, folders=(folder,),
                                card=card_text(command))
    harness.processes.reports[f"{folder}/python3"] = py_report("3.12")
    assert run_python_cells(harness, ("3.12",)).status == 0

    quoted = shlex.quote(f"{folder}/python3")
    assert ["tart", "exec", GUEST_NAME, "sh", "-c",
            f"test -x {quoted} && {quoted} --version"] in harness.processes.probes
    suite = next(argv for argv, _ in harness.processes.issued if argv[0] == "tart")
    tokens = shlex.split(suite[-1])
    assert tokens[:2] == ["export", f"PATH={folder}:$PATH"]
    assert suite[-1].endswith(f" && {command}")
    assert harness.processes.suite_pythons == [f"{folder}/python3"]

def test_selection_is_local_to_each_gate_invocation():
    harness = versioned_harness(installed={PY_FOLDERS[1]: py_report("3.12")})
    assert run_python_cells(harness, ("3.12",)).status == 0
    assert harness.processes.suite_pythons == [f"{PY_FOLDERS[1]}/python3"]

    # The guest changed between the calls: the earlier selection is not reused.
    harness.processes.reports.pop(f"{PY_FOLDERS[1]}/python3")
    harness.processes.reports[f"{PY_FOLDERS[2]}/python3"] = py_report("3.13")
    issued = len(harness.processes.issued)
    assert run_python_cells(harness, ("3.12",)).status == gate_suite.REFUSAL_STATUS
    assert len(harness.processes.issued) == issued
    assert harness.err.getvalue().endswith(python_refusal("3.12"))
    assert run_python_cells(harness, ("3.13",)).status == 0
    assert harness.processes.suite_pythons[-1] == f"{PY_FOLDERS[2]}/python3"

def test_accepted_and_refused_checks_preserve_guest_inventory():
    # CP-812, design T9: a check, passed or refused, asks and changes nothing.
    harness = versioned_harness(installed=installed_all(), linux_cells=1)
    before = dict(harness.processes.reports)
    assert run_python_cells(harness, ("3.12",)).status == 0
    assert run_python_cells(harness, ("3.10",)).status == gate_suite.REFUSAL_STATUS
    # A read after the refusal sees what a read before it did.
    assert run_python_cells(harness, ("3.13",)).status == 0
    assert harness.processes.reports == before
    for argv in [*harness.processes.probes, *(a for a, _ in harness.processes.issued)]:
        if argv[:2] == ["tart", "exec"]:
            assert not any(word in argv[-1] for word in ("brew", "install", " link", " ln "))
        else:
            assert argv[0] != "tart" or argv[1] in ("list", "exec")

@pytest.mark.parametrize("language, version, out, err, status, accepted",
                         [row for row in VERSION_REPORTS if row[0] == "python"])
def test_a_candidates_report_is_judged_as_the_guests_python_is(language, version, out, err,
                                                               status, accepted):
    # CP-814: the verdicts of VERSION_REPORTS hold for a Python found in a packet folder.
    folder = PY_FOLDERS[1]
    harness = versioned_harness(installed={folder: gate_suite.Completed(status, out, err)})
    result = run_python_cells(harness, (version,))
    assert (result.status == 0) is accepted
    assert bool(harness.processes.issued) is accepted
    if not accepted:
        assert harness.err.getvalue() == python_refusal(version)

def test_a_table_row_folder_is_named_in_the_refusal_beside_the_extra_folders():
    harness = versioned_harness(installed={}, row_folder="/usr/local/py/bin")
    run_python_cells(harness, ("3.12",))
    assert harness.err.getvalue() == python_refusal("3.12", row_folder="/usr/local/py/bin")

def test_a_one_guest_gate_never_searches_the_versioned_folders():
    # CP-815, CP-818 and design §3 A: with the packet's versioned line present, a gate whose CI
    # runs on macOS only "makes no version check and never searches the four folders" — today's
    # readiness lookup, no version probe, no folder ahead of the suite's PATH, today's lines.
    harness = Harness()
    harness.files.files[Path(WORKTREE) / CI_FILE] = MATRIX_CI_TEXT
    harness.files.files[CORE / PACKET_DIR / "python" / "environment.md"] = python_packet()
    result = harness.run(raw=raw_input(
        ci=ci_readable("macos"), candidates=[python_version(v) for v in CELL_TAGS]))

    assert result.status == 0 and result.cells == ()
    assert harness.out.getvalue() == f"Environment: macos-guest {DASH} {GUEST_NAME}\nsuite out\n"
    assert not any(p[-1].endswith(" --version") for p in harness.processes.probes)
    assert ["tart", "exec", GUEST_NAME, "sh", "-c", "command -v python3"] in (
        harness.processes.probes)
    asked = [*(p[-1] for p in harness.processes.probes),
             *(argv[-1] for argv, _ in harness.processes.issued)]
    assert not any(folder in text for text in asked for folder in PY_FOLDERS)
    assert len(harness.processes.issued) == 1
