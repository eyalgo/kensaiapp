"""Tests for onboarding/doctor.sh and the Brewfile beside it that it is paired with.

The doctor is run for real, as a subprocess, through an absolute interpreter and a link in a scratch
clone, so the child's PATH is controlled on its own: a stub's body uses builtins only, and an empty
PATH does not disable the fixtures. No assertion depends on a real tool's installed version
(CP-916), and no test links a tool the host carries (CP-928): every tool on the doctor's PATH is a
stub this file writes, the set of them is the doctor's own inventory read by sourcing it, and the
floors are read from there too, never copied into a table here.
"""
from __future__ import annotations

import os
import re
import shlex
import stat
import subprocess
from pathlib import Path

import pytest

BASH = "/bin/bash"
DOCTOR = Path(__file__).resolve().parent / "doctor.sh"
USAGE = "doctor: usage: onboarding/doctor.sh [--help]\n"
SCRATCH_HOME_VARIABLE = "DOCTOR_TEST_SCRATCH_HOME"
SCRATCH_BROWSERS_VARIABLE = "DOCTOR_TEST_SCRATCH_BROWSERS"
SCRATCH_DOCTOR_VARIABLE = "DOCTOR_TEST_SCRATCH_DOCTOR"
BROWSER_PRESENT = "chromium: present"
BROWSER_MISSING = (
    "chromium: missing (run once, inside a .behave folder: uv run --locked playwright install chromium)"
)
HEADLESS_BUILD = "chromium_headless_shell-1"
DEFAULT = object()
FLOOR_ROW = re.compile(r"^([a-z][a-z-]*): (\d+(?:\.\d+)+)$")
GROUPS = ("required", "product", "optional")
HEADINGS = {
    "required": "Required:",
    "product": "Needed by the product:",
    "optional": "Optional:",
}
VERDICT_READY = "Verdict: ready \u2014 the required tools are present."
VERDICT_NOT_READY = "Verdict: not ready \u2014 a required tool is missing or too old."
EXPECTED_ORDER = (
    "uv", "git", "claude", "codex", "podman", "tart", "chromium",
    "osv-scanner", "semgrep", "gitleaks", "node",
)
# The minimum versions CP-918 leaves unchanged. The four new floors are the re-measure's, and are
# read from the doctor like every other number a test needs.
UNCHANGED_FLOORS = {
    "uv": "0.4.16", "git": "2.31.0", "claude": "2.1.169", "podman": "4.1.0", "tart": "2.27.0",
}
BEHAVE_CARD = "# Project card\n\n**Behave:** behave\n"
NONE_CARD = "# Project card\n\n**Behave:** none \u2014 a reason\n"

# Each tool's own first version line, as the tool prints it (change_spec.md § Verified Claims; the
# four newest are the forms `remeasure.md` records).
NATIVE_FIRST_LINE = {
    "uv": "uv {v} (3fdfdc7d4 2026-05-12 aarch64-apple-darwin)",
    "git": "git version {v} (Apple Git-157)",
    "podman": "podman version {v}",
    "tart": "{v}",
    "claude": "{v} (Claude Code)",
    "codex": "codex-cli {v}",
    "osv-scanner": "osv-scanner version: {v}",
    "semgrep": "{v}",
    "gitleaks": "gitleaks version {v}",
    "node": "v{v}",
}

HELP_TEMPLATE = """\
usage: onboarding/doctor.sh [--help]

Checks whether this machine has the tools kensaiapp runs on, in three groups, each tool at its minimum version.
Required: uv, git, and a coding-agent command, claude (Claude Code) or codex (Codex); one of the two is enough.
Needed by the product: podman and tart; and chromium, the browser a product's behaviour scenarios open, listed only when a project in this clone has behaviour scenarios.
Optional: osv-scanner, semgrep and gitleaks, the security step's scanners. \
Node is needed to run kensaiapp's tests and any JavaScript or TypeScript product's tests.
Prints each group's name, then one line per tool: present, missing or too old; chromium reads present or missing.
Ends with a verdict line: ready, or not ready when a required tool is missing or too old.
A tool is checked where your PATH finds it first, so a tool outside your PATH is reported missing.
Nothing is installed, upgraded or changed.
Exits 0 when the required tools are present, 1 when a required tool is missing or too old, and 2 for any argument other than --help.

Minimum versions:
{rows}
"""


def read_inventory() -> tuple[list[str], list[str]]:
    """The doctor's own `DOCTOR_INVENTORY` entries and `DOCTOR_AGENT_COMMANDS`, by sourcing it.

    Sourcing defines the arrays and runs nothing, so this reads no tool and no clone. It is the one
    source of every label, group, floor and the order they come in.
    """
    script = (
        'source "$1"; printf "%s\\n" "${DOCTOR_INVENTORY[@]}"; echo "--";'
        ' printf "%s\\n" "${DOCTOR_AGENT_COMMANDS[@]}"'
    )
    result = subprocess.run(
        [BASH, "-c", script, "caller", str(DOCTOR)],
        env={"PATH": "/nonexistent"}, capture_output=True, text=True, check=False,
    )
    assert (result.returncode, result.stderr) == (0, ""), result.stderr
    inventory, _, agents = result.stdout.partition("--\n")
    return (
        [line for line in inventory.splitlines() if line],
        [line for line in agents.splitlines() if line],
    )


def inventory() -> list[tuple[str, str, str]]:
    """Every inventory entry as `(group, label, floor)`; a malformed entry fails the caller."""
    entries = []
    for entry in read_inventory()[0]:
        fields = entry.split(" ")
        assert len(fields) == 3 and all(fields), f"not '<group> <label> <floor>': {entry!r}"
        entries.append((fields[0], fields[1], fields[2]))
    return entries


def _labels_with_a_floor() -> list[str]:
    """Collection-time labels. The label is an entry's second-to-last field and its floor the last,
    so a doctor whose entries are malformed still collects, and the tests that read it fail."""
    labels = []
    for entry in read_inventory()[0]:
        fields = entry.split(" ")
        if len(fields) >= 2 and fields[-1] != "none":
            labels.append(fields[-2])
    return labels


LABELS_WITH_A_FLOOR = _labels_with_a_floor()


def make_stub(
    directory: Path,
    label: str,
    *,
    stdout: tuple[str, ...] = (),
    stderr: tuple[str, ...] = (),
    exit_code: int = 0,
    record: Path | None = None,
    shebang: str = "#!/bin/bash",
) -> Path:
    """An executable answering `--version` with builtins only, so an empty PATH cannot break it."""
    directory.mkdir(parents=True, exist_ok=True)
    lines = [shebang]
    if record is not None:
        lines.append(f'echo "$#:$*" >> {shlex.quote(str(record))}')
    for text in stdout:
        lines.append(f"printf '%s\\n' {shlex.quote(text)}")
    for text in stderr:
        lines.append(f"printf '%s\\n' {shlex.quote(text)} >&2")
    lines.append(f"exit {exit_code}")
    path = directory / label
    path.write_text("\n".join(lines) + "\n")
    path.chmod(path.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
    return path


def make_clone(root: Path, files: dict[str, str | None]) -> Path:
    """A scratch clone: the real doctor linked at `onboarding/doctor.sh`, and `files` laid out under
    it, a string being a file's text and None an empty folder. Returns the link the doctor runs
    by."""
    (root / "onboarding").mkdir(parents=True)
    link = root / "onboarding" / "doctor.sh"
    link.symlink_to(DOCTOR)
    for relative, content in files.items():
        target = root / relative
        if content is None:
            target.mkdir(parents=True)
        else:
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(content)
    return link


def run_doctor(
    *args: str, path: str, cwd: Path | None = None, browsers=DEFAULT, doctor=DEFAULT, **extra: str
) -> subprocess.CompletedProcess[str]:
    """Run the doctor through a link in a scratch clone, so its clone-root lookup lands there.

    `doctor` is the link to run: by default the autouse clone with one `behave` card. `browsers` is
    the doctor's PLAYWRIGHT_BROWSERS_PATH: by default a scratch folder holding a headless Chromium
    build; None sets none."""
    environment = {"PATH": path, "HOME": os.environ[SCRATCH_HOME_VARIABLE], **extra}
    if browsers is DEFAULT:
        browsers = os.environ[SCRATCH_BROWSERS_VARIABLE]
    if browsers is not None:
        environment["PLAYWRIGHT_BROWSERS_PATH"] = str(browsers)
    if doctor is DEFAULT:
        doctor = os.environ[SCRATCH_DOCTOR_VARIABLE]
    return subprocess.run(
        [BASH, str(doctor), *args],
        env=environment,
        cwd=str(cwd) if cwd else None,
        capture_output=True,
        text=True,
        check=False,
    )


@pytest.fixture(autouse=True)
def scratch_home(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """A home and a browser folder of this test's own, so no report reads the machine's."""
    home = tmp_path / "scratch-home"
    home.mkdir()
    monkeypatch.setenv(SCRATCH_HOME_VARIABLE, str(home))
    browsers = tmp_path / "scratch-browsers"
    (browsers / HEADLESS_BUILD).mkdir(parents=True)
    monkeypatch.setenv(SCRATCH_BROWSERS_VARIABLE, str(browsers))


@pytest.fixture(autouse=True)
def scratch_clone(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """The clone a report-mode run belongs to: one card reading `behave`, so no run reads this
    repository's own cards. A test that needs other cards builds its own clone."""
    link = make_clone(tmp_path / "scratch-clone", {"system/projects/demo/project.md": BEHAVE_CARD})
    monkeypatch.setenv(SCRATCH_DOCTOR_VARIABLE, str(link))


@pytest.fixture
def floors() -> dict[str, str]:
    """`{label: floor}` for every inventory tool that has one, in the doctor's order."""
    return {label: floor for _, label, floor in inventory() if floor != "none"}


def first_line(label: str, version: str) -> str:
    return NATIVE_FIRST_LINE[label].format(v=version)


def stubs_at(directory: Path, versions: dict[str, str], record_dir: Path | None = None) -> None:
    for label, version in versions.items():
        record = record_dir / f"{label}.log" if record_dir else None
        make_stub(directory, label, stdout=(first_line(label, version),), record=record)


def lower_than(floor: str) -> str:
    """A version one step below `floor`: the last nonzero group decremented."""
    groups = [int(group) for group in floor.split(".")]
    index = max(i for i, group in enumerate(groups) if group > 0)
    groups[index] -= 1
    return ".".join(str(group) for group in groups)


def present(label: str, version: str) -> str:
    return f"{label}: present ({version})"


def too_old(label: str, version: str, floor: str) -> str:
    return f"{label}: too old ({version}, needs {floor} or later)"


def unreadable(label: str, floor: str) -> str:
    return f"{label}: too old (version unreadable, needs {floor} or later)"


def at_floor(floors: dict[str, str]) -> dict[str, str]:
    """The expected tool line of every tool that is present at its floor."""
    return {label: present(label, floor) for label, floor in floors.items()}


def report(
    lines: dict[str, str], browser: str | None = BROWSER_PRESENT, ready: bool = True
) -> list[str]:
    """The whole expected stdout: each group's heading, its tools' lines in the doctor's order, the
    browser line when `browser` is given, and the verdict. Order and groups are the doctor's own."""
    expected: list[str] = []
    current = None
    for group, label, _ in inventory():
        if group != current:
            expected.append(HEADINGS[group])
            current = group
        if label == "chromium":
            if browser is not None:
                expected.append(browser)
        else:
            expected.append(lines[label])
    expected.append(VERDICT_READY if ready else VERDICT_NOT_READY)
    return expected


def exit_for(label: str) -> int:
    """The exit status when `label` alone is not present: only uv and git are always required."""
    return 1 if label in ("uv", "git") else 0


# --- the inventory ----------------------------------------------------------------------------


def test_every_inventory_tool_has_one_group() -> None:
    entries = inventory()
    agent_commands = read_inventory()[1]

    labels = [label for _, label, _ in entries]
    assert tuple(labels) == EXPECTED_ORDER
    assert len(set(labels)) == len(labels)
    assert {group for group, _, _ in entries} <= set(GROUPS)
    groups_in_order = [group for index, (group, _, _) in enumerate(entries)
                       if index == 0 or entries[index - 1][0] != group]
    assert groups_in_order == list(GROUPS)
    assert [label for _, label, floor in entries if floor == "none"] == ["chromium"]
    assert [entry for entry in read_inventory()[0] if entry.endswith(" none")] == [
        "product chromium none"
    ]
    product = [label for group, label, _ in entries if group == "product"]
    assert product[-1] == "chromium"
    required = {label for group, label, _ in entries if group == "required"}
    assert agent_commands == ["claude", "codex"]
    assert set(agent_commands) <= required


# --- the report -------------------------------------------------------------------------------


def test_all_tools_at_floor_are_present_in_order(tmp_path: Path, floors: dict[str, str]) -> None:
    bin_dir = tmp_path / "bin"
    stubs_at(bin_dir, floors)
    elsewhere = tmp_path / "unrelated"
    elsewhere.mkdir()
    expected = report(at_floor(floors))

    assert expected[0] == "Required:"
    assert expected[-1] == VERDICT_READY
    for cwd in (None, elsewhere):
        result = run_doctor(path=str(bin_dir), cwd=cwd)
        assert result.stdout.splitlines() == expected
        assert result.returncode == 0
        assert result.stderr == ""


NO_BROWSER_CLONES = {
    "every-card-none": {
        "system/projects/a/project.md": NONE_CARD,
        "system/projects/b/project.md": NONE_CARD,
    },
    "unmade-call": {
        "system/projects/a/project.md": "**Behave:** behave | none \u2014 a reason\n",
        "system/projects/b/project.md": NONE_CARD,
        "system/projects/c/project.md": NONE_CARD,
    },
    "empty-value": {"system/projects/a/project.md": "**Behave:**\n"},
    "no-behave-line": {"system/projects/a/project.md": "# Card\n\n**Manages:** none\n"},
    "no-projects-folder": {},
    "projects-folder-without-a-card": {"system/projects/a": None},
    "a-card-that-is-a-folder": {"system/projects/a/project.md": None},
}


@pytest.mark.parametrize("files", NO_BROWSER_CLONES.values(), ids=NO_BROWSER_CLONES.keys())
def test_no_browser_line_when_no_project_needs_one(
    tmp_path: Path, floors: dict[str, str], files: dict[str, str | None]
) -> None:
    bin_dir = tmp_path / "bin"
    stubs_at(bin_dir, floors)
    clone = make_clone(tmp_path / "clone", files)

    result = run_doctor(path=str(bin_dir), doctor=clone, browsers=tmp_path / "nowhere")

    lines = result.stdout.splitlines()
    assert lines == report(at_floor(floors), browser=None)
    assert not any(line.startswith("chromium") for line in lines)
    product = lines[lines.index(HEADINGS["product"]) + 1:lines.index(HEADINGS["optional"])]
    assert [line.split(":")[0] for line in product] == ["podman", "tart"]
    assert result.returncode == 0
    assert result.stderr == ""


BROWSER_CARDS = {
    "one-behave-card-among-none-cards": {
        "system/projects/a/project.md": NONE_CARD,
        "system/projects/b/project.md": BEHAVE_CARD,
        "system/projects/c/project.md": NONE_CARD,
    },
    "comment-after-the-value": {
        "system/projects/a/project.md": "**Behave:** behave   <!-- the call -->\n",
    },
    "value-padded-with-spaces": {"system/projects/a/project.md": "**Behave:**   behave   \n"},
    "value-padded-with-tabs": {"system/projects/a/project.md": "**Behave:**\tbehave\t\n"},
    # A card whose last line is the Behave line, with no newline after it, still reads `behave`.
    "no-newline-after-the-value": {"system/projects/a/project.md": "# Card\n\n**Behave:** behave"},
}


@pytest.mark.parametrize("files", BROWSER_CARDS.values(), ids=BROWSER_CARDS.keys())
def test_browser_line_when_any_project_needs_one(
    tmp_path: Path, floors: dict[str, str], files: dict[str, str | None]
) -> None:
    bin_dir = tmp_path / "bin"
    stubs_at(bin_dir, floors)
    clone = make_clone(tmp_path / "clone", files)

    result = run_doctor(path=str(bin_dir), doctor=clone)

    lines = result.stdout.splitlines()
    assert lines == report(at_floor(floors))
    assert lines[lines.index(HEADINGS["optional"]) - 1] == BROWSER_PRESENT
    assert result.returncode == 0


FIRST_LINE_CARDS = {
    "first-line-none-second-behave": "**Behave:** none \u2014 a reason\n**Behave:** behave\n",
    "marker-inside-a-sentence": "Set **Behave:** behave when scenarios open a browser.\n",
}


@pytest.mark.parametrize("card", FIRST_LINE_CARDS.values(), ids=FIRST_LINE_CARDS.keys())
def test_the_first_behave_line_of_a_card_decides(
    tmp_path: Path, floors: dict[str, str], card: str
) -> None:
    bin_dir = tmp_path / "bin"
    stubs_at(bin_dir, floors)
    clone = make_clone(tmp_path / "clone", {"system/projects/a/project.md": card})

    result = run_doctor(path=str(bin_dir), doctor=clone)

    assert result.stdout.splitlines() == report(at_floor(floors), browser=None)


# CP-921 reads the cards of the clone that holds the doctor being run, whatever the working
# directory. The doctor is most often started by a relative path (`/bin/bash onboarding/doctor.sh`
# from the clone's root), so each case runs it by a relative path from a different folder.
RELATIVE_RUNS = {
    "from-the-clone-root": ("clone", "onboarding/doctor.sh"),
    "from-the-doctors-folder": ("clone/onboarding", "doctor.sh"),
    "from-a-sibling-folder": ("sibling", "../clone/onboarding/doctor.sh"),
}


@pytest.mark.parametrize(
    ("card", "browser"),
    [(BEHAVE_CARD, BROWSER_PRESENT), (NONE_CARD, None)],
    ids=["behave-card", "none-card"],
)
@pytest.mark.parametrize("run", RELATIVE_RUNS.values(), ids=RELATIVE_RUNS.keys())
def test_a_relative_doctor_path_reads_the_cards_of_its_own_clone(
    tmp_path: Path,
    floors: dict[str, str],
    run: tuple[str, str],
    card: str,
    browser: str | None,
) -> None:
    bin_dir = tmp_path / "bin"
    stubs_at(bin_dir, floors)
    make_clone(tmp_path / "clone", {"system/projects/a/project.md": card})
    (tmp_path / "sibling").mkdir()
    folder, doctor = run

    result = run_doctor(path=str(bin_dir), cwd=tmp_path / folder, doctor=doctor)

    assert result.stdout.splitlines() == report(at_floor(floors), browser=browser)
    assert (result.returncode, result.stderr) == (0, "")


def test_a_browser_folder_without_a_headless_build_is_missing_and_still_ready(
    tmp_path: Path, floors: dict[str, str]
) -> None:
    bin_dir = tmp_path / "bin"
    stubs_at(bin_dir, floors)
    browsers = tmp_path / "browsers"
    (browsers / "chromium-1").mkdir(parents=True)
    (browsers / "ffmpeg-1").mkdir()

    result = run_doctor(path=str(bin_dir), browsers=browsers)

    lines = result.stdout.splitlines()
    assert lines == report(at_floor(floors), browser=BROWSER_MISSING)
    assert lines[-1] == VERDICT_READY
    assert result.returncode == 0
    assert result.stderr == ""


def test_a_browser_folder_that_does_not_exist_is_missing(tmp_path: Path) -> None:
    empty = tmp_path / "empty"
    empty.mkdir()

    result = run_doctor(path=str(empty), browsers=tmp_path / "nowhere")

    lines = result.stdout.splitlines()
    assert BROWSER_MISSING in lines
    assert lines[-1] == VERDICT_NOT_READY
    assert result.returncode == 1


@pytest.mark.parametrize("removed", LABELS_WITH_A_FLOOR)
def test_removed_tool_is_missing_in_its_group(
    tmp_path: Path, floors: dict[str, str], removed: str
) -> None:
    bin_dir = tmp_path / "bin"
    stubs_at(bin_dir, {label: floor for label, floor in floors.items() if label != removed})

    result = run_doctor(path=str(bin_dir))

    lines = at_floor(floors)
    lines[removed] = f"{removed}: missing"
    code = exit_for(removed)
    assert result.stdout.splitlines() == report(lines, ready=code == 0)
    assert result.returncode == code
    assert result.stderr == ""


@pytest.mark.parametrize(
    ("claude", "codex", "code"),
    [
        ("missing", "missing", 1),
        ("too-old", "missing", 1),
        ("missing", "too-old", 1),
        ("too-old", "too-old", 1),
        # CP-922: a tool whose version is unreadable is not present, so it does not meet the pair.
        ("unreadable", "missing", 1),
        ("missing", "unreadable", 1),
        ("unreadable", "present", 0),
        ("too-old", "present", 0),
        ("missing", "present", 0),
        ("present", "missing", 0),
    ],
)
def test_the_coding_agent_requirement(
    tmp_path: Path, floors: dict[str, str], claude: str, codex: str, code: int
) -> None:
    bin_dir = tmp_path / "bin"
    versions = {label: floor for label, floor in floors.items() if label not in ("claude", "codex")}
    lines = at_floor(floors)
    for label, state in (("claude", claude), ("codex", codex)):
        if state == "present":
            versions[label] = floors[label]
        elif state == "too-old":
            versions[label] = lower_than(floors[label])
            lines[label] = too_old(label, versions[label], floors[label])
        elif state == "unreadable":
            make_stub(bin_dir, label, stdout=(label,))
            lines[label] = unreadable(label, floors[label])
        else:
            lines[label] = f"{label}: missing"
    stubs_at(bin_dir, versions)

    result = run_doctor(path=str(bin_dir))

    assert result.stdout.splitlines() == report(lines, ready=code == 0)
    assert result.returncode == code


def test_only_product_and_optional_tools_missing_is_ready(
    tmp_path: Path, floors: dict[str, str]
) -> None:
    bin_dir = tmp_path / "bin"
    required = {label for group, label, _ in inventory() if group == "required"}
    stubs_at(bin_dir, {label: floor for label, floor in floors.items() if label in required})

    result = run_doctor(path=str(bin_dir))

    lines = at_floor(floors)
    for label in floors:
        if label not in required:
            lines[label] = f"{label}: missing"
    assert result.stdout.splitlines() == report(lines)
    assert result.returncode == 0
    assert result.stderr == ""


@pytest.mark.parametrize("old", LABELS_WITH_A_FLOOR)
def test_each_tool_below_floor_is_too_old(tmp_path: Path, floors: dict[str, str], old: str) -> None:
    bin_dir = tmp_path / "bin"
    versions = dict(floors)
    versions[old] = lower_than(floors[old])
    stubs_at(bin_dir, versions)

    result = run_doctor(path=str(bin_dir))

    lines = at_floor(floors)
    lines[old] = too_old(old, versions[old], floors[old])
    code = exit_for(old)
    assert result.stdout.splitlines() == report(lines, ready=code == 0)
    assert result.returncode == code
    assert result.stderr == ""


def test_git_zero_one_zero_is_too_old(tmp_path: Path, floors: dict[str, str]) -> None:
    bin_dir = tmp_path / "bin"
    stubs_at(bin_dir, floors)
    make_stub(bin_dir, "git", stdout=("git version 0.1.0 (Apple Git-1)",))

    result = run_doctor(path=str(bin_dir))

    assert too_old("git", "0.1.0", floors["git"]) in result.stdout.splitlines()
    assert result.returncode == 1


# --- version parsing --------------------------------------------------------------------------

BIG = "99.01.002"


@pytest.mark.parametrize("label", LABELS_WITH_A_FLOOR)
def test_first_dotted_number_on_first_stdout_line_decides_native_forms(
    tmp_path: Path, label: str
) -> None:
    bin_dir = tmp_path / "bin"
    make_stub(bin_dir, label, stdout=(first_line(label, BIG), "more 1.0.0"))

    result = run_doctor(path=str(bin_dir))

    assert present(label, BIG) in result.stdout.splitlines()


@pytest.mark.parametrize(
    ("stdout", "stderr", "shown"),
    [
        (("tool 99.1.0 build 98.2.0",), (), "99.1.0"),
        (("tool 99.5.5", "88.0.0"), (), "99.5.5"),
        (("v3 (2026-10-23) 99.2.1",), (), "99.2.1"),
        (("tool 99.3.3",), ("tool 1.0.0",), "99.3.3"),
        (("99.1.311 (Claude Code)",), (), "99.1.311"),
    ],
    ids=["two-numbers", "later-line", "date-before-version", "ignore-stderr", "unprefixed"],
)
def test_first_dotted_number_on_first_stdout_line_decides(
    tmp_path: Path, stdout: tuple[str, ...], stderr: tuple[str, ...], shown: str
) -> None:
    bin_dir = tmp_path / "bin"
    make_stub(bin_dir, "podman", stdout=stdout, stderr=stderr)

    result = run_doctor(path=str(bin_dir))

    assert present("podman", shown) in result.stdout.splitlines()


UNREADABLE_MODES = {
    "exit-1-with-number": dict(stdout=("tool 99.0.0",), exit_code=1),
    "bad-interpreter": dict(stdout=("tool 99.0.0",), shebang="#!/nonexistent/interpreter"),
    "no-number": dict(stdout=("tart",)),
    "no-output": dict(),
    "empty-first-line": dict(stdout=("", "tool 99.0.0")),
    "stderr-only": dict(stderr=("tool 99.0.0",)),
}


@pytest.mark.parametrize("mode", UNREADABLE_MODES)
@pytest.mark.parametrize("label", LABELS_WITH_A_FLOOR)
def test_unreadable_version_does_not_stop_later_reports(
    tmp_path: Path, floors: dict[str, str], label: str, mode: str
) -> None:
    bin_dir = tmp_path / "bin"
    stubs_at(bin_dir, floors)
    make_stub(bin_dir, label, **UNREADABLE_MODES[mode])

    result = run_doctor(path=str(bin_dir))

    lines = at_floor(floors)
    lines[label] = unreadable(label, floors[label])
    code = exit_for(label)
    assert result.stdout.splitlines() == report(lines, ready=code == 0)
    assert result.returncode == code
    assert result.stderr == ""


def test_valid_stdout_decides_and_probe_noise_stays_out_of_the_report(
    tmp_path: Path, floors: dict[str, str]
) -> None:
    bin_dir = tmp_path / "bin"
    stubs_at(bin_dir, floors)
    make_stub(
        bin_dir, "podman",
        stdout=(first_line("podman", floors["podman"]),),
        stderr=("warning: noisy 1.0.0", "error: diagnostics"),
    )

    result = run_doctor(path=str(bin_dir))

    assert result.stdout.splitlines() == report(at_floor(floors))
    assert result.returncode == 0
    assert result.stderr == ""


def test_empty_tool_directory_needs_no_uv_python_or_bash_on_path(
    tmp_path: Path, floors: dict[str, str]
) -> None:
    empty = tmp_path / "empty"
    empty.mkdir()

    result = run_doctor(path=str(empty))

    assert result.stdout.splitlines() == report(
        {label: f"{label}: missing" for label in floors}, ready=False
    )
    assert result.returncode == 1
    assert result.stderr == ""


# --- the browser's folder -----------------------------------------------------------------------


def clone_root_of(argument: str) -> str:
    """`clone_root` as `_clone_root_of` sets it, from the argument alone, under an empty PATH."""
    result = subprocess.run(
        [BASH, "-c", 'source "$1"; _clone_root_of "$2"; printf "%s" "$clone_root"',
         "caller", str(DOCTOR), argument],
        env={"PATH": "/nonexistent"}, capture_output=True, text=True, check=False,
    )
    assert (result.returncode, result.stderr) == (0, "")
    return result.stdout


def test_clone_root_is_the_folder_above_the_doctors_folder_unresolved_for_a_link(
    tmp_path: Path,
) -> None:
    link = make_clone(tmp_path / "linked-clone", {})

    assert clone_root_of(str(link)) == str(tmp_path / "linked-clone")


@pytest.mark.parametrize(
    ("argument", "expected"),
    [
        ("/some/clone/onboarding/doctor.sh", "/some/clone"),
        ("onboarding/doctor.sh", "."),
        ("doctor.sh", ".."),
    ],
    ids=["absolute", "relative-from-the-clone-root", "bare-name"],
)
def test_clone_root_is_the_folder_above_the_doctors_folder(argument: str, expected: str) -> None:
    assert clone_root_of(argument) == expected


@pytest.mark.parametrize(
    ("ostype", "home_folder", "xdg"),
    [
        ("darwin25", "Library/Caches/ms-playwright", ""),
        ("linux-gnu", ".cache/ms-playwright", ""),
        ("linux-gnu", "xdg/ms-playwright", "xdg"),
    ],
    ids=["macos", "linux", "linux-xdg"],
)
def test_without_a_browsers_path_chromium_is_looked_for_in_playwrights_default_folder(
    tmp_path: Path, ostype: str, home_folder: str, xdg: str
) -> None:
    home = tmp_path / "home"
    home.mkdir()
    empty = tmp_path / "empty"
    empty.mkdir()
    cache = str(home / xdg) if xdg else ""
    script = (
        'source "$1"; _browsers_folder "" "$2" "$3" "$4"; _report_browser "$browsers"'
    )

    def run() -> subprocess.CompletedProcess[str]:
        return subprocess.run(
            [BASH, "-c", script, "caller", str(DOCTOR), ostype, str(home), cache],
            env={"PATH": str(empty)}, capture_output=True, text=True, check=False,
        )

    before = run()
    (home / home_folder / HEADLESS_BUILD).mkdir(parents=True)
    after = run()

    assert (before.stdout, before.returncode) == (BROWSER_MISSING + "\n", 1)
    assert (after.stdout, after.returncode) == (BROWSER_PRESENT + "\n", 0)


def test_a_browsers_path_override_wins_over_the_default_folder(tmp_path: Path) -> None:
    home, override = tmp_path / "home", tmp_path / "override"
    (home / "Library/Caches/ms-playwright" / HEADLESS_BUILD).mkdir(parents=True)
    override.mkdir()
    script = 'source "$1"; _browsers_folder "$2" darwin25 "$3" ""; _report_browser "$browsers"'

    result = subprocess.run(
        [BASH, "-c", script, "caller", str(DOCTOR), str(override), str(home)],
        env={"PATH": "/nonexistent"}, capture_output=True, text=True, check=False,
    )

    assert (result.stdout, result.returncode) == (BROWSER_MISSING + "\n", 1)


# --- --help -------------------------------------------------------------------------------------


def test_help_exposes_ten_ordered_valid_floors_without_probes(
    tmp_path: Path, floors: dict[str, str]
) -> None:
    bin_dir, records = tmp_path / "bin", tmp_path / "records"
    records.mkdir()
    stubs_at(bin_dir, floors, record_dir=records)
    with_a_card = make_clone(tmp_path / "with-card", {"system/projects/a/project.md": BEHAVE_CARD})
    without = make_clone(tmp_path / "without-card", {"system/projects/a/project.md": NONE_CARD})

    results = [
        run_doctor("--help", path=str(bin_dir), doctor=link) for link in (with_a_card, without)
    ]

    rows = [f"{label}: {floor}" for label, floor in floors.items()]
    for result in results:
        assert [line for line in result.stdout.splitlines() if FLOOR_ROW.match(line)] == rows
        assert result.stdout == HELP_TEMPLATE.format(rows="\n".join(rows))
        assert (result.returncode, result.stderr) == (0, "")
    assert results[0].stdout == results[1].stdout
    assert len(rows) == 10
    assert rows[-1] == "node: 22.7.0"
    assert not any(row.startswith(("chromium", "gh")) for row in rows)
    assert {label: floors[label] for label in UNCHANGED_FLOORS} == UNCHANGED_FLOORS
    assert list(records.iterdir()) == []


def test_help_with_an_empty_tool_directory_prints_the_same_text(
    tmp_path: Path, floors: dict[str, str]
) -> None:
    empty = tmp_path / "empty"
    empty.mkdir()

    result = run_doctor("--help", path=str(empty))

    rows = "\n".join(f"{label}: {floor}" for label, floor in floors.items())
    assert (result.stdout, result.returncode, result.stderr) == (
        HELP_TEMPLATE.format(rows=rows), 0, ""
    )


def test_report_runs_only_found_tools_with_version_argument(
    tmp_path: Path, floors: dict[str, str]
) -> None:
    bin_dir, records = tmp_path / "bin", tmp_path / "records"
    records.mkdir()
    stubs_at(bin_dir, floors, record_dir=records)
    for sentinel in ("brew", "docker", "python", "sentinel"):
        make_stub(bin_dir, sentinel, stdout=("x 1.0.0",), record=records / f"{sentinel}.log")
    fixture_bytes = {p: p.read_bytes() for p in bin_dir.iterdir()}

    result = run_doctor(path=str(bin_dir))

    assert result.returncode == 0
    for label in floors:
        assert (records / f"{label}.log").read_text() == "1:--version\n"
    for sentinel in ("brew", "docker", "python", "sentinel"):
        assert not (records / f"{sentinel}.log").exists()
    assert {p: p.read_bytes() for p in bin_dir.iterdir()} == fixture_bytes
    assert sorted(p.name for p in records.iterdir()) == sorted(f"{label}.log" for label in floors)


@pytest.mark.parametrize(
    "arguments",
    [
        ["--frobnicate"],
        ["positional"],
        ["--help", "--help"],
        ["--help", "extra"],
        ["extra", "--help"],
        [""],
    ],
    ids=[
        "unknown-flag", "positional", "help-twice", "help-plus-argument",
        "argument-then-help", "empty",
    ],
)
def test_invalid_argument_vectors_print_only_usage_to_stderr(
    tmp_path: Path, floors: dict[str, str], arguments: list[str]
) -> None:
    bin_dir, records = tmp_path / "bin", tmp_path / "records"
    records.mkdir()
    stubs_at(bin_dir, floors, record_dir=records)

    result = run_doctor(*arguments, path=str(bin_dir))

    assert result.returncode == 2
    assert result.stdout == ""
    assert result.stderr == USAGE
    assert list(records.iterdir()) == []


def test_sourcing_defines_comparator_without_output_or_probes(
    tmp_path: Path, floors: dict[str, str]
) -> None:
    bin_dir, records = tmp_path / "bin", tmp_path / "records"
    records.mkdir()
    stubs_at(bin_dir, floors, record_dir=records)

    sourced = subprocess.run(
        [BASH, "-c", 'source "$1"', "caller", str(DOCTOR)],
        env={"PATH": str(bin_dir)}, capture_output=True, text=True, check=False,
    )

    assert (sourced.returncode, sourced.stdout, sourced.stderr) == (0, "", "")
    assert list(records.iterdir()) == []
    assert version_at_least("2.0", "2.0") == 0
    assert version_at_least("2.1", "2.0") == 0
    assert version_at_least("1.9", "2.0") == 1


# --- version comparison -----------------------------------------------------------------------

WIDE = "99999999999999999999999999999999"
WIDER = "99999999999999999999999999999998"

# (a, b, relation): "equal" means a == b; "greater" means a > b.
COMPARISONS = [
    ("2.10.0", "2.9.0", "greater"),
    ("2.41", "2.41.0", "equal"),
    ("2.9.0", "2.9.0", "equal"),
    ("01.02", "1.2", "equal"),
    ("08.09", "8.9", "equal"),
    ("2.0009", "2.9", "equal"),
    ("1.010", "1.9", "greater"),
    ("1.10", "1.009", "greater"),
    ("2.9.1", "2.9.0", "greater"),
    ("2.10.0", "2.9.9", "greater"),
    ("3.0.0", "2.99.99", "greater"),
    ("2.41.0.1", "2.41", "greater"),
    ("2.41.0.0.0", "2.41", "equal"),
    ("2.41.0.0.1", "2.41.0.0", "greater"),
    (f"{WIDE}.0", f"{WIDER}.9", "greater"),
    (f"1.{WIDE}", f"1.{WIDE}", "equal"),
    ("1.100", "1.99", "greater"),
]


def version_at_least(version: str, floor: str) -> int:
    result = subprocess.run(
        [BASH, "-c", 'source "$1"; _version_at_least "$2" "$3"',
         "caller", str(DOCTOR), version, floor],
        env={"PATH": "/nonexistent"},
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.stdout == "" and result.stderr == ""
    return result.returncode


@pytest.mark.parametrize(("a", "b", "relation"), COMPARISONS)
def test_version_comparison_is_numeric_and_zero_padded(a: str, b: str, relation: str) -> None:
    assert version_at_least(a, b) == 0
    assert version_at_least(b, a) == (0 if relation == "equal" else 1)


# --- PATH discovery ---------------------------------------------------------------------------


def test_first_executable_path_entry_is_the_only_copy_queried(
    tmp_path: Path, floors: dict[str, str]
) -> None:
    first, later = tmp_path / "first", tmp_path / "later"
    below = lower_than(floors["git"])
    first_log, later_log = tmp_path / "first.log", tmp_path / "later.log"
    make_stub(first, "git", stdout=(first_line("git", below),), record=first_log)
    make_stub(later, "git", stdout=(first_line("git", floors["git"]),), record=later_log)

    result = run_doctor(path=f"{first}:{later}")

    assert too_old("git", below, floors["git"]) in result.stdout.splitlines()
    assert first_log.read_text() == "1:--version\n"
    assert not later_log.exists()


def test_failed_first_executable_does_not_fall_through_to_a_later_copy(
    tmp_path: Path, floors: dict[str, str]
) -> None:
    first, later = tmp_path / "first", tmp_path / "later"
    later_log = tmp_path / "later.log"
    make_stub(first, "git", stdout=("git version 99.0.0",), exit_code=1)
    make_stub(later, "git", stdout=(first_line("git", floors["git"]),), record=later_log)

    result = run_doctor(path=f"{first}:{later}")

    assert unreadable("git", floors["git"]) in result.stdout.splitlines()
    assert not later_log.exists()


def _scenario_non_executable_file(root: Path, floors: dict[str, str]) -> tuple[str, Path | None]:
    (root / "a").mkdir()
    (root / "a" / "git").write_text("#!/bin/bash\necho 'git version 1.0.0'\n")
    (root / "a" / "git").chmod(0o644)
    make_stub(root / "b", "git", stdout=(first_line("git", BIG),))
    return f"{root / 'a'}:{root / 'b'}", None


def _scenario_directory_named_git(root: Path, floors: dict[str, str]) -> tuple[str, Path | None]:
    (root / "a" / "git").mkdir(parents=True)
    make_stub(root / "b", "git", stdout=(first_line("git", BIG),))
    return f"{root / 'a'}:{root / 'b'}", None


def _scenario_symlinked_executable(root: Path, floors: dict[str, str]) -> tuple[str, Path | None]:
    real = make_stub(root / "real", "actual-git", stdout=(first_line("git", BIG),))
    (root / "a").mkdir()
    (root / "a" / "git").symlink_to(real)
    return str(root / "a"), None


def _scenario_directory_with_spaces(root: Path, floors: dict[str, str]) -> tuple[str, Path | None]:
    make_stub(root / "my bin dir", "git", stdout=(first_line("git", BIG),))
    return str(root / "my bin dir"), None


def _empty_component_scenario(template: str):
    def build(root: Path, floors: dict[str, str]) -> tuple[str, Path | None]:
        cwd = root / "cwd"
        make_stub(cwd, "git", stdout=(first_line("git", BIG),))
        one, two = root / "one", root / "two"
        one.mkdir()
        two.mkdir()
        return template.format(one=one, two=two), cwd

    return build


PATH_SCENARIOS = {
    "earlier-non-executable-file": _scenario_non_executable_file,
    "earlier-directory-named-git": _scenario_directory_named_git,
    "symlinked-executable": _scenario_symlinked_executable,
    "directory-with-spaces": _scenario_directory_with_spaces,
    "empty-component-at-start": _empty_component_scenario(":{one}"),
    "empty-component-in-middle": _empty_component_scenario("{one}::{two}"),
    "empty-component-at-end": _empty_component_scenario("{one}:"),
}


@pytest.mark.parametrize("scenario", PATH_SCENARIOS)
def test_path_discovery_preserves_file_and_directory_semantics(
    tmp_path: Path, floors: dict[str, str], scenario: str
) -> None:
    path, cwd = PATH_SCENARIOS[scenario](tmp_path, floors)

    result = run_doctor(path=path, cwd=cwd)

    assert present("git", BIG) in result.stdout.splitlines()


def test_current_directory_is_searched_only_through_an_empty_component(
    tmp_path: Path, floors: dict[str, str]
) -> None:
    cwd, only = tmp_path / "cwd", tmp_path / "only"
    make_stub(cwd, "git", stdout=(first_line("git", BIG),))
    only.mkdir()

    result = run_doctor(path=str(only), cwd=cwd)

    assert "git: missing" in result.stdout.splitlines()


# --- house markers (added beyond the instruction) -----------------------------------------------


def test_doctor_script_carries_the_house_shell_markers() -> None:
    text = DOCTOR.read_text()
    lines = text.splitlines()
    assert lines[0] == "#!/usr/bin/env bash"
    assert os.access(DOCTOR, os.X_OK)
    assert re.search(r"^# Version: \d+\.\d+\.\d+", text, re.MULTILINE)
    parse = subprocess.run([BASH, "-n", str(DOCTOR)], capture_output=True, text=True, check=False)
    assert (parse.returncode, parse.stderr) == (0, "")


# --- the paired Homebrew inventory (CP-913, CP-915, CP-925, CP-926) ------------------------------

BREWFILE = Path(__file__).resolve().parent / "Brewfile"
HOMEBREW_NAME_OF = {"claude": "claude-code"}
DECLARATION = re.compile(r'^(?P<kind>[a-z_]+) "(?P<name>[^"\s]+)"$')
INSTALL_KINDS = ("brew", "cask")
INTENDED_MANIFEST = """\
tap "cirruslabs/cli"
brew "uv"
brew "git"
brew "podman"
brew "cirruslabs/cli/tart"
cask "claude-code"
"""


def doctor_pairs() -> list[tuple[str, str]]:
    """The doctor's `(label, group)` pairs, sourced from the doctor and never copied here."""
    return [(label, group) for group, label, _ in inventory()]


def inventory_problems(brewfile: str, pairs: list[tuple[str, str]]) -> list[str]:
    """Every way the Brewfile and the doctor's inventory fail to pair; empty means paired.

    Parses only the literal grammar the Brewfile uses: blank lines, `#` comments, and
    `tap|brew|cask "name"`. Anything else is reported by its line rather than ignored. Every install
    pairs with a required or product label by its last `/` component, `claude` as `claude-code`;
    every such label but `codex` and `chromium` is installed exactly once; no optional label is.
    """
    problems: list[str] = []
    taps: list[str] = []
    installs: list[tuple[str, str]] = []
    for raw in brewfile.splitlines():
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        match = DECLARATION.match(line)
        if match is None or match["kind"] not in (*INSTALL_KINDS, "tap"):
            problems.append(f"unsupported declaration: {line}")
        elif match["kind"] == "tap":
            taps.append(match["name"])
        else:
            installs.append((match["kind"], match["name"]))

    labels = [label for label, _ in pairs]
    for label in sorted({label for label in labels if labels.count(label) > 1}):
        problems.append(f"{label}: repeated in the doctor's inventory")
    installable = {
        HOMEBREW_NAME_OF.get(label, label): label
        for label, group in pairs if group in ("required", "product")
    }
    optional = {label for label, group in pairs if group == "optional"}
    seen: dict[str, int] = {}
    for _, name in installs:
        final = name.rsplit("/", 1)[-1]
        seen[final] = seen.get(final, 0) + 1
        if final in optional:
            problems.append(f"{name}: installed, but {final} is an optional tool")
        elif final not in installable:
            problems.append(f"{name}: in the Brewfile, but no doctor tool pairs with it")
    for final, count in seen.items():
        if count > 1:
            problems.append(f"{final}: installed {count} times in the Brewfile")
    for final, label in installable.items():
        if label not in ("codex", "chromium") and final not in seen:
            problems.append(f"{label}: in the doctor's inventory, but {final} is not installed")

    needed = {name.rsplit("/", 1)[0] for _, name in installs if name.count("/") == 2}
    for tap in taps:
        if tap not in needed:
            problems.append(f"tap {tap}: no install entry names it")
    for tap in sorted(needed - set(taps)):
        problems.append(f"tap {tap}: an install entry names it, but it is not declared")
    return problems


def test_gh_is_named_nowhere_in_the_doctor_or_the_install_list() -> None:
    for path in (DOCTOR, BREWFILE):
        assert re.search(r"\bgh\b", path.read_text(), re.IGNORECASE) is None, path.name


def test_brewfile_beside_the_doctor_matches_real_doctor_inventory() -> None:
    assert BREWFILE.is_file(), f"{BREWFILE} does not exist"

    assert inventory_problems(BREWFILE.read_text(), doctor_pairs()) == []


@pytest.mark.parametrize(
    ("manifest", "without", "also", "named"),
    [
        (INTENDED_MANIFEST + 'brew "semgrep"\n', None, None, "semgrep"),
        (INTENDED_MANIFEST + 'brew "gh"\n', None, None, "gh"),
        (INTENDED_MANIFEST.replace('brew "podman"\n', ""), None, None, "podman"),
        (INTENDED_MANIFEST + 'brew "git"\n', None, None, "git"),
        (INTENDED_MANIFEST + 'tap "homebrew/core"\n', None, None, "homebrew/core"),
        (INTENDED_MANIFEST.replace('tap "cirruslabs/cli"\n', ""), None, None, "cirruslabs/cli"),
        (INTENDED_MANIFEST + 'mas "Xcode", id: 497799835\n', None, None,
         'mas "Xcode", id: 497799835'),
        (INTENDED_MANIFEST + 'vscode "ms-python.python"\n', None, None,
         'vscode "ms-python.python"'),
        (INTENDED_MANIFEST + 'cask_args appdir: "~/Applications"\n', None, None,
         'cask_args appdir: "~/Applications"'),
        (INTENDED_MANIFEST, "tart", None, "tart"),
        (INTENDED_MANIFEST, None, ("gh", "product"), "gh"),
    ],
    ids=[
        "an-optional-tool-installed", "gh-installed", "missing-install", "repeated-install",
        "unrelated-tap", "missing-required-tap", "mas-line", "vscode-line", "cask-args-line",
        "doctor-lacks-tart", "doctor-lists-gh",
    ],
)
def test_inventory_check_rejects_unpaired_or_repeated_entries(
    manifest: str, without: str | None, also: tuple[str, str] | None, named: str
) -> None:
    pairs = [pair for pair in doctor_pairs() if pair[0] != without]
    if also:
        pairs.append(also)

    problems = inventory_problems(manifest, pairs)

    assert problems != []
    assert any(named in problem for problem in problems), problems


def test_inventory_check_accepts_required_tap_and_claude_pairing() -> None:
    assert inventory_problems(INTENDED_MANIFEST, doctor_pairs()) == []
    commented = "# the tools\n\n" + INTENDED_MANIFEST
    assert inventory_problems(commented, doctor_pairs()) == []
