"""Tests for onboarding/setup.sh, the script that checks a Mac and a clone, asks, and sets up.

Two kinds of test live here, beside the few that read tracked files, the providers example, the
Brewfile and the launchers (layer 2).
Layer 1 sources the script in a bash wrapper and calls one function: a
sourced script defines functions and variables and runs nothing, so a function can be asked one
question with nothing else in the way. Layer 5 runs the real script as `/bin/bash <path>` in a
scratch clone, every program it starts a stub this file writes, every answer passed on standard
input, so a run always ends and nothing here reads the machine it runs on.

A test asserts a fact (a tool, a project, a file, a version, a stream, an exit status, an argv in a
stub's log, a file's bytes), never a sentence: the script's words come from `change_text.md`, and
their bar is held when they are written and reviewed, not here (CP-956). The one exception is a
stop that only its own words tell apart from another stop: its first line is asserted.
"""
from __future__ import annotations

import os
import re
import shlex
import shutil
import stat
import subprocess
import tomllib
from dataclasses import dataclass
from pathlib import Path

import pytest

BASH = "/bin/bash"
SETUP = Path(__file__).resolve().parent / "setup.sh"
DOCTOR = Path(__file__).resolve().parent / "doctor.sh"
FUNCTION_DEFINITION = re.compile(r"^([A-Za-z_][A-Za-z0-9_]*)\(\) \{", re.MULTILINE)


def bash_array(name: str, values: tuple[str, ...]) -> str:
    """A bash statement assigning `values` to the array `name`, each value quoted."""
    return f"{name}=({' '.join(shlex.quote(value) for value in values)})"


def sourced(
    body: str,
    *args: str,
    env: dict[str, str] | None = None,
    cwd: Path | None = None,
    answers: str = "",
) -> subprocess.CompletedProcess[str]:
    """Run `body` in a bash that has sourced the real script, which is `$1`; `args` follow as `$2`...

    Sourcing runs no program, so the environment holds a `PATH` that names no folder: a function
    that started a program by its own name would fail here, and a test hands in what it needs.
    """
    environment = {"PATH": "/nonexistent", **(env or {})}
    return subprocess.run(
        [BASH, "-c", f'source "$1"\n{body}', "caller", str(SETUP), *args],
        env=environment,
        cwd=str(cwd) if cwd else None,
        input=answers,
        timeout=60,
        capture_output=True,
        text=True,
        check=False,
    )


def function_names(path: Path) -> set[str]:
    """Every function a shell file defines at the left margin as `name() {`."""
    return set(FUNCTION_DEFINITION.findall(path.read_text()))


# --- the scratch clone every layer-5 run happens in ---------------------------------------------

BREWFILE = Path(__file__).resolve().parent / "Brewfile"
PROVIDERS_EXAMPLE = Path(__file__).resolve().parent.parent / ".providers.toml.example"
USAGE_STREAM_WORD = "usage"
# The heading of the unattended ending's list of what the run did not install or add.
LEFT_OUT_HEADING = "Not installed or added by this unattended run:"
# The argument that starts the unattended form, and the whole command every line that names the
# form gives (CP-968, CP-969).
UNATTENDED = "--unattended"
UNATTENDED_COMMAND = f"/bin/bash onboarding/setup.sh {UNATTENDED}"
# Each tool's own first version line, as the tool prints it (the doctor reads the first dotted
# number on it).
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


@dataclass(frozen=True)
class Scratch:
    """One test's world: a clone, a home, a Homebrew prefix, a stub folder and a folder of logs."""

    root: Path
    home: Path
    prefix: Path
    bin: Path
    browsers: Path
    logs: Path


def make_scratch(tmp_path: Path) -> Scratch:
    """A clone that links the real script and doctor, and holds copies of the two files it reads."""
    root = tmp_path / "clone"
    (root / "onboarding").mkdir(parents=True)
    (root / "onboarding" / "setup.sh").symlink_to(SETUP)
    (root / "onboarding" / "doctor.sh").symlink_to(DOCTOR)
    shutil.copy(BREWFILE, root / "onboarding" / "Brewfile")
    shutil.copy(PROVIDERS_EXAMPLE, root / ".providers.toml.example")
    (root / ".git").mkdir()
    (root / "core" / "githooks").mkdir(parents=True)
    scratch = Scratch(
        root=root,
        home=tmp_path / "home",
        prefix=tmp_path / "prefix",
        bin=tmp_path / "bin",
        browsers=tmp_path / "browsers",
        logs=tmp_path / "logs",
    )
    for folder in (scratch.home, scratch.bin, scratch.browsers, scratch.logs):
        folder.mkdir()
    return scratch


def make_stub(scratch: Scratch, label: str, *, version: str | None = None, extra: str = "",
              exit_code: int = 0, directory: Path | None = None) -> Path:
    """An executable of builtins only that logs its argv and working directory, answers `--version`
    with the first line `version` gives, then runs `extra`, then exits with `exit_code`."""
    folder = directory or scratch.bin
    folder.mkdir(parents=True, exist_ok=True)
    log = shlex.quote(str(scratch.logs / f"{label}.log"))
    cwd_log = shlex.quote(str(scratch.logs / f"{label}.cwd"))
    order = shlex.quote(str(scratch.logs / "order.txt"))
    lines = ["#!/bin/bash", f'echo "$*" >> {log}', f'echo "$PWD" >> {cwd_log}',
             f'echo {shlex.quote(label)}" $*" >> {order}']
    if version is not None:
        line = NATIVE_FIRST_LINE.get(label, "{v}").format(v=version)
        lines.append(f'if [ "$1" = "--version" ]; then printf \'%s\\n\' {shlex.quote(line)}; exit 0; fi')
    if extra:
        lines.append(extra)
    lines.append(f"exit {exit_code}")
    path = folder / label
    path.write_text("\n".join(lines) + "\n")
    path.chmod(path.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
    return path


def inventory() -> list[tuple[str, str, str]]:
    """The doctor's inventory as `(group, label, floor)`, read by sourcing the script, which sources
    the doctor. The set, the order and every floor are the doctor's own."""
    result = sourced('printf "%s\\n" "${DOCTOR_INVENTORY[@]}"')
    assert (result.returncode, result.stderr) == (0, ""), result.stderr
    entries = []
    for line in result.stdout.splitlines():
        group, label, floor = line.split(" ")
        entries.append((group, label, floor))
    return entries


def floor_of(label: str) -> str:
    return {name: floor for _, name, floor in inventory()}[label]


def below(floor: str) -> str:
    """A version one step below `floor`: the last nonzero group decremented."""
    groups = [int(group) for group in floor.split(".")]
    index = max(i for i, group in enumerate(groups) if group > 0)
    groups[index] -= 1
    return ".".join(str(group) for group in groups)


def standard_stubs(scratch: Scratch, *, omit: tuple[str, ...] = (),
                   versions: dict[str, str] | None = None) -> None:
    """A stub for every tool in the inventory that has a floor, at that floor, less `omit`, with
    `versions` overriding a tool's version; plus `brew` and `curl`, which the inventory does not name."""
    for _, label, floor in inventory():
        if floor == "none" or label in omit:
            continue
        make_stub(scratch, label, version=(versions or {}).get(label, floor))
    for label in ("brew", "curl"):
        if label not in omit:
            make_stub(scratch, label)


def run_setup(
    scratch: Scratch,
    answers: str = "",
    *,
    args: tuple[str, ...] = (),
    cwd: Path | None = None,
    script: Path | None = None,
    ostype: str = "darwin24",
    hosttype: str = "arm64",
    shell: str = "/bin/zsh",
    path: str | None = None,
    extra_env: dict[str, str] | None = None,
    closed: bool = False,
) -> subprocess.CompletedProcess[str]:
    """Run the real script, as `/bin/bash <link in the scratch clone>`, with `answers` on standard
    input, so the input always ends. Nothing of the host is in the environment.

    `closed` runs it with standard input closed, which `input=` cannot give: a pipe is always open
    and empty. A bash that closes descriptor 0 and then `exec`s the script hands the script a closed
    one, and no `preexec_fn` is needed (CP-973, CP-983)."""
    environment = {
        "PATH": str(scratch.bin) if path is None else path,
        "HOME": str(scratch.home),
        "SHELL": shell,
        "OSTYPE": ostype,
        "HOSTTYPE": hosttype,
        "SETUP_HOMEBREW_PREFIX": str(scratch.prefix),
        "PLAYWRIGHT_BROWSERS_PATH": str(scratch.browsers),
        **(extra_env or {}),
    }
    command = [BASH, str(script or scratch.root / "onboarding" / "setup.sh"), *args]
    if closed:
        command = [BASH, "-c", f'exec <&-; exec {BASH} "$0" "$@"', *command[1:]]
    return subprocess.run(
        command,
        env=environment,
        cwd=str(cwd or scratch.root),
        input=None if closed else answers,
        capture_output=True,
        text=True,
        check=False,
    )


def snapshot(*roots: Path) -> dict[str, str | bytes | None]:
    """Every file's bytes, every link's target and every folder under `roots`, by path."""
    state: dict[str, str | bytes | None] = {}
    for root in roots:
        for folder, folders, files in os.walk(root):
            for name in folders + files:
                path = Path(folder) / name
                if path.is_symlink():
                    state[str(path)] = f"-> {os.readlink(path)}"
                elif path.is_dir():
                    state[str(path)] = None
                else:
                    state[str(path)] = path.read_bytes()
    return state


def cues() -> tuple[str, str]:
    """The two answer cues the script prints at the end of a question, read from the script."""
    result = sourced('printf "%s\\n%s\\n" "$SETUP_CUE_YES_NO" "$SETUP_CUE_CHOICE"')
    assert result.returncode == 0, result.stderr
    yes_no, choice = result.stdout.splitlines()
    assert yes_no and choice and yes_no != choice
    return yes_no, choice


def question_count(output: str) -> int:
    """How many questions a run asked: the answer cues in its standard output."""
    return sum(output.count(cue) for cue in cues())


def logs_of(scratch: Scratch) -> list[str]:
    """The names of the stubs that ran."""
    return sorted(path.name for path in scratch.logs.glob("*.log"))


HEADINGS = ("Required:", "Needed by the product:", "Optional:")
BEHAVE_CARD = "# Project card\n\n**Behave:** behave\n"
NONE_CARD = "# Project card\n\n**Behave:** none \u2014 a reason\n"
MCP_GET_ABSENT = 'if [ "$1" = "mcp" ] && [ "$2" = "get" ]; then exit 1; fi'
HOOKS_SWITCH_FAILED = "Setup stopped: the commit hooks could not be switched on."


def labels() -> tuple[str, str]:
    """The labels of the two lines the script adds under Optional, read from the script."""
    result = sourced('printf "%s\\n%s\\n" "$SETUP_JOURNEY_LABEL" "$SETUP_TELEMETRY_LABEL"')
    assert result.returncode == 0, result.stderr
    journey, telemetry = result.stdout.splitlines()
    assert journey and telemetry and journey != telemetry
    return journey, telemetry


def write_card(scratch: Scratch, project: str, text: str) -> None:
    card = scratch.root / "system" / "projects" / project / "project.md"
    card.parent.mkdir(parents=True, exist_ok=True)
    card.write_text(text)


def edit_doctor(scratch: Scratch, old: str, new: str) -> None:
    """Replace the link to the real doctor with a copy that has `old` replaced by `new`."""
    link = scratch.root / "onboarding" / "doctor.sh"
    text = link.read_text()
    assert old in text
    link.unlink()
    link.write_text(text.replace(old, new, 1))


def run_doctor(scratch: Scratch) -> subprocess.CompletedProcess[str]:
    """The doctor of the same scratch clone, with the same environment the script is given."""
    environment = {
        "PATH": str(scratch.bin),
        "HOME": str(scratch.home),
        "PLAYWRIGHT_BROWSERS_PATH": str(scratch.browsers),
        "OSTYPE": "darwin24",
    }
    return subprocess.run(
        [BASH, str(scratch.root / "onboarding" / "doctor.sh")],
        env=environment, cwd=str(scratch.root), capture_output=True, text=True, check=False,
    )


def report_region(output: str) -> list[str]:
    """The script's report: everything after its opening line up to its last added line."""
    _, telemetry = labels()
    lines = output.splitlines()
    last = max(i for i, line in enumerate(lines) if line.startswith(f"{telemetry}:"))
    return lines[1 : last + 1]


class TestFrameAndEndings:
    """The file's frame, and the three endings (CP-932, CP-960 to CP-963)."""

    @staticmethod
    def ending(
        tmp_path: Path,
        *,
        changed: tuple[str, ...] = (),
        kept: tuple[str, ...] = (),
        declined: tuple[str, ...] = (),
        not_asked: tuple[str, ...] = (),
        stop: tuple[str, str] | None = None,
        agent: str = "claude",
        skills: tuple[str, ...] = (),
        recorder: Path | None = None,
        unattended: bool = False,
        left_out: tuple[str, ...] = (),
    ) -> subprocess.CompletedProcess[str]:
        """Call the ending over a state the test sets; its status is on standard error."""
        clone = tmp_path / "clone"
        clone.mkdir(parents=True, exist_ok=True)
        for skill in skills:
            (clone / "skills" / "owner" / ".claude" / "skills" / skill).mkdir(parents=True)
        statements = [
            f"SETUP_ROOT={shlex.quote(str(clone))}",
            f"SETUP_AGENT_COMMAND={shlex.quote(agent)}",
            bash_array("SETUP_CHANGED", changed),
            bash_array("SETUP_KEPT", kept),
            bash_array("SETUP_DECLINED", declined),
            bash_array("SETUP_NOT_ASKED", not_asked),
            bash_array("SETUP_LEFT_OUT", left_out),
            f"SETUP_UNATTENDED={int(unattended)}",
        ]
        if recorder is not None:
            statements.append(
                f"SETUP_CLAUDE=rec_claude SETUP_CODEX=rec_codex"
                f"\nrec_claude() {{ echo claude >> {shlex.quote(str(recorder))}; }}"
                f"\nrec_codex() {{ echo codex >> {shlex.quote(str(recorder))}; }}"
            )
        if stop is not None:
            message, following = stop
            statements += [
                "SETUP_STOPPED=1",
                f"SETUP_STOP_MESSAGE={shlex.quote(message)}",
                f"SETUP_STOP_NEXT={shlex.quote(following)}",
                "SETUP_STOP_AFTER_REPORT=1",
            ]
        statements.append('setup_ending; echo "STATUS $?" >&2')
        return sourced("\n".join(statements), cwd=tmp_path)

    @staticmethod
    def last_line(result: subprocess.CompletedProcess[str]) -> str:
        return [line for line in result.stdout.splitlines() if line.strip()][-1]

    def test_setup_script_is_executable_and_names_no_gh(self) -> None:
        text = SETUP.read_text()

        assert os.access(SETUP, os.X_OK)
        assert re.search(r"\bgh\b", text, re.IGNORECASE) is None

    def test_sourcing_prints_nothing_and_runs_no_program(self, tmp_path: Path) -> None:
        log = tmp_path / "ran.log"
        names = ("SETUP_GIT", "SETUP_UV", "SETUP_CLAUDE", "SETUP_CODEX", "SETUP_CURL")
        definitions = "\n".join(
            f"{name}=rec_{index}; rec_{index}() {{ echo {name} >> {shlex.quote(str(log))}; }}"
            for index, name in enumerate(names)
        )

        result = subprocess.run(
            [BASH, "-c", f'{definitions}\nsource "$1"', "caller", str(SETUP)],
            env={"PATH": "/nonexistent"},
            cwd=str(tmp_path),
            capture_output=True,
            text=True,
            check=False,
        )

        assert (result.returncode, result.stdout, result.stderr) == (0, "", "")
        assert not log.exists()

    def test_every_function_it_defines_is_prefixed(self) -> None:
        mine = function_names(SETUP)
        doctors = function_names(DOCTOR)

        assert mine
        assert all(name.startswith(("setup_", "_setup_")) for name in mine)
        assert mine.isdisjoint(doctors)

    def test_ending_set_up_exits_0_and_last_line_names_the_next_step(self, tmp_path: Path) -> None:
        result = self.ending(tmp_path)

        assert result.stderr == "STATUS 0\n"
        last = self.last_line(result)
        assert "claude" in last and str(tmp_path / "clone") in last

    def test_ending_declined_names_each_part_declined_and_that_running_again_adds_it(
        self, tmp_path: Path
    ) -> None:
        result = self.ending(tmp_path, declined=("Podman declined part", "The telemetry package"))

        assert result.stderr == "STATUS 0\n"
        assert "- Podman declined part" in result.stdout.splitlines()
        assert "- The telemetry package" in result.stdout.splitlines()
        assert "again" in result.stdout
        assert "claude" in self.last_line(result)

    def test_ending_stopped_exits_1_and_the_last_line_says_to_run_again(
        self, tmp_path: Path
    ) -> None:
        following = "Next: fix it, then run /bin/bash onboarding/setup.sh again."

        result = self.ending(tmp_path, stop=("Setup stopped: the reason a test gave.", following))

        assert result.stderr == "STATUS 1\n"
        assert "Setup stopped: the reason a test gave." in result.stdout
        assert self.last_line(result) == following

    def test_ending_names_each_item_not_asked_about_with_what_it_is_for(
        self, tmp_path: Path
    ) -> None:
        item = "Podman, which runs a product's checks in a Linux container: no project yet."

        result = self.ending(tmp_path, not_asked=(item,))

        assert f"- {item}" in result.stdout.splitlines()

    def test_ending_lists_what_was_changed_and_what_was_kept(self, tmp_path: Path) -> None:
        result = self.ending(
            tmp_path, changed=("Installed uv", "Upgraded git"), kept=("The providers file",)
        )

        lines = result.stdout.splitlines()
        assert "- Installed uv" in lines and "- Upgraded git" in lines
        assert "- The providers file" in lines
        assert lines.index("- The providers file") > lines.index("- Upgraded git")

    def test_ending_names_the_agent_present_and_each_experience_skill_found_on_disk(
        self, tmp_path: Path
    ) -> None:
        result = self.ending(tmp_path, skills=("experience-x", "experience-y"))

        assert "experience-x" in result.stdout and "experience-y" in result.stdout
        assert "Claude Code" in result.stdout

        more = self.ending(tmp_path / "more", skills=("experience-x", "experience-y", "experience-z"))
        assert "experience-z" in more.stdout

        codex = self.ending(tmp_path / "codex", agent="codex", skills=("experience-x",))
        assert "Codex" in codex.stdout and "Claude Code" not in codex.stdout
        assert " codex " in self.last_line(codex)

    def test_ending_runs_no_experience_skill_and_starts_no_agent_run(self, tmp_path: Path) -> None:
        log = tmp_path / "agents.log"
        stopped = ("Setup stopped: a reason.", "Next: run /bin/bash onboarding/setup.sh again.")

        for index, variant in enumerate(
            ({}, {"declined": ("Something",)}, {"stop": stopped}), start=1
        ):
            self.ending(tmp_path / f"run-{index}", skills=("experience-x",), recorder=log, **variant)

        assert not log.exists()

    def test_stopped_outranks_declined_and_declined_outranks_set_up(self) -> None:
        body = (
            'SETUP_DECLINED=(); SETUP_STOPPED=0; setup_ending_kind\n'
            'SETUP_DECLINED=(a); setup_ending_kind\n'
            'SETUP_STOPPED=1; setup_ending_kind'
        )

        result = sourced(body)

        assert result.stdout.splitlines() == ["set_up", "declined", "stopped"]

    def test_the_unattended_form_not_stopped_ends_in_the_unattended_kind(self) -> None:
        body = (
            'SETUP_UNATTENDED=1; setup_ending_kind\n'
            'SETUP_UNATTENDED=0; setup_ending_kind\n'
            'SETUP_DECLINED=(a); setup_ending_kind'
        )

        result = sourced(body)

        assert result.stdout.splitlines() == ["unattended", "set_up", "declined"]

    def test_stopped_outranks_the_unattended_kind(self) -> None:
        result = sourced("SETUP_UNATTENDED=1; SETUP_STOPPED=1; setup_ending_kind")

        assert result.stdout.splitlines() == ["stopped"]

    def test_the_left_out_block_prints_only_when_the_list_is_not_empty(
        self, tmp_path: Path
    ) -> None:
        listed = self.ending(
            tmp_path / "listed", unattended=True, not_asked=("A part not asked",),
            left_out=("First left out", "Second left out"),
        )
        empty = self.ending(tmp_path / "empty", unattended=True)

        text = listed.stdout
        listed_entries = block(text, LEFT_OUT_HEADING).strip().splitlines()
        assert listed_entries == ["- First left out", "- Second left out"]
        lines = text.splitlines()
        assert lines.index("- A part not asked") < lines.index(LEFT_OUT_HEADING)
        assert lines.index("- Second left out") < len(lines) - 1
        assert lines[-1].startswith("Next:")
        assert LEFT_OUT_HEADING not in empty.stdout

    def test_the_unattended_ending_names_what_it_changed_or_that_it_changed_nothing_and_what_it_kept(
        self, tmp_path: Path
    ) -> None:
        nothing_line = sourced("_setup_print_changes").stdout.strip()

        nothing = self.ending(tmp_path / "nothing", unattended=True, kept=("A kept part",))
        some = self.ending(tmp_path / "some", unattended=True, changed=("A change made",))

        assert nothing_line in nothing.stdout.splitlines()
        assert "- A kept part" in nothing.stdout.splitlines()
        assert "- A change made" in some.stdout.splitlines()
        assert nothing_line not in some.stdout.splitlines()

    def test_the_unattended_ending_prints_no_block_of_parts_said_no_to(
        self, tmp_path: Path
    ) -> None:
        result = self.ending(tmp_path, unattended=True)

        assert result.stderr == "STATUS 0\n"
        assert "You said no to:" not in result.stdout

    def test_the_unattended_ending_ends_in_the_next_step_line(self, tmp_path: Path) -> None:
        result = self.ending(tmp_path, unattended=True, left_out=("A part left out",))

        assert result.stderr == "STATUS 0\n"
        assert self.last_line(result).startswith("Next:")
        plain = self.ending(tmp_path / "plain")
        assert result.stdout.splitlines()[0] != plain.stdout.splitlines()[0]


class TestStartChecks:
    """The three checks that come before anything is printed or asked (CP-934, CP-935, CP-936)."""

    @pytest.mark.parametrize(
        "args",
        [
            (UNATTENDED, UNATTENDED),
            ("-u",),
            (f"{UNATTENDED}=yes",),
            ("x",),
            ("one", "two", "three"),
        ],
    )
    def test_any_argument_but_the_one_prints_usage_on_stderr_and_exits_2(
        self, tmp_path: Path, args: tuple[str, ...]
    ) -> None:
        scratch = make_scratch(tmp_path)
        standard_stubs(scratch)

        result = run_setup(scratch, "y\ny\n", args=args)

        assert result.returncode == 2
        assert USAGE_STREAM_WORD in result.stderr and UNATTENDED in result.stderr
        assert result.stdout == ""
        assert logs_of(scratch) == []

    @pytest.mark.parametrize("variable", ["UNATTENDED", "SETUP_UNATTENDED"])
    def test_neither_environment_variable_starts_the_unattended_form(
        self, tmp_path: Path, variable: str
    ) -> None:
        scratch = make_scratch(tmp_path)
        standard_stubs(scratch)
        _, choice_cue = cues()

        result = run_setup(scratch, "", extra_env={variable: "1"})

        assert choice_cue in result.stdout

    def test_unattended_on_a_system_that_is_neither_a_mac_nor_linux_stops_changing_nothing(
        self, tmp_path: Path
    ) -> None:
        scratch = make_scratch(tmp_path)
        standard_stubs(scratch)
        before = snapshot(scratch.root, scratch.home)

        result = run_setup(scratch, "y\n", args=(UNATTENDED,), ostype="msys")

        assert result.returncode == 1
        assert snapshot(scratch.root, scratch.home) == before
        assert logs_of(scratch) == []
        assert question_count(result.stdout) == 0
        assert [line for line in result.stdout.splitlines() if line.strip()][-1].startswith("Next:")

    def test_a_system_that_is_not_a_mac_stops_with_the_unattended_form_named(
        self, tmp_path: Path
    ) -> None:
        scratch = make_scratch(tmp_path)
        standard_stubs(scratch)

        result = run_setup(scratch, "y\n", ostype="linux-gnu")

        assert result.returncode == 1
        lines = [line for line in result.stdout.splitlines() if line.strip()]
        assert len(lines) >= 2 and lines[-1].startswith("Next:")
        assert UNATTENDED_COMMAND in result.stdout
        assert question_count(result.stdout) == 0
        assert logs_of(scratch) == []

    def test_unattended_outside_the_clones_root_names_the_root_and_the_form(
        self, tmp_path: Path
    ) -> None:
        scratch = make_scratch(tmp_path)
        standard_stubs(scratch)
        before = snapshot(scratch.root, scratch.home)

        result = run_setup(scratch, "y\n", args=(UNATTENDED,), cwd=scratch.root / "onboarding")

        assert result.returncode == 1
        assert str(scratch.root.resolve()) in result.stdout
        last = [line for line in result.stdout.splitlines() if line.strip()][-1]
        assert last.startswith("Next:") and UNATTENDED_COMMAND in last
        assert snapshot(scratch.root, scratch.home) == before
        assert logs_of(scratch) == []

    def test_the_unattended_form_checks_the_system_before_the_root(self, tmp_path: Path) -> None:
        scratch = make_scratch(tmp_path)
        standard_stubs(scratch)

        wrong_root = run_setup(
            scratch, args=(UNATTENDED,), ostype="msys", cwd=scratch.root / "onboarding"
        )
        right_root = run_setup(scratch, args=(UNATTENDED,), ostype="msys")

        assert wrong_root.returncode == 1
        assert str(scratch.root.resolve()) not in wrong_root.stdout
        assert wrong_root.stdout == right_root.stdout

    def test_a_working_directory_that_is_not_the_clone_root_names_the_root(
        self, tmp_path: Path
    ) -> None:
        scratch = make_scratch(tmp_path)
        standard_stubs(scratch)

        result = run_setup(scratch, "y\n", cwd=scratch.root / "onboarding")

        assert result.returncode == 1
        assert str(scratch.root.resolve()) in result.stdout
        assert result.stdout.splitlines()[-1].startswith("Next:")
        assert question_count(result.stdout) == 0
        assert logs_of(scratch) == []

    def test_the_clone_root_is_compared_by_physical_path(self, tmp_path: Path) -> None:
        scratch = make_scratch(tmp_path)
        standard_stubs(scratch)
        link = tmp_path / "linked-clone"
        link.symlink_to(scratch.root)

        script = link / "onboarding" / "setup.sh"
        result = run_setup(scratch, "4\nn\n3\nn\n", cwd=link, script=script)

        assert (result.returncode, result.stderr) == (0, "")

    def test_the_checks_run_in_the_order_argument_then_system_then_root(
        self, tmp_path: Path
    ) -> None:
        scratch = make_scratch(tmp_path)
        standard_stubs(scratch)
        wrong = scratch.root / "onboarding"

        argument_first = run_setup(scratch, args=("x",), ostype="linux-gnu", cwd=wrong)
        system_second = run_setup(scratch, ostype="linux-gnu", cwd=wrong)
        system_alone = run_setup(scratch, ostype="linux-gnu")

        assert argument_first.returncode == 2
        assert system_second.returncode == 1
        assert str(scratch.root.resolve()) not in system_second.stdout
        assert system_second.stdout == system_alone.stdout

    def test_a_stopped_start_check_changes_nothing(self, tmp_path: Path) -> None:
        scratch = make_scratch(tmp_path)
        standard_stubs(scratch)
        before = snapshot(scratch.root, scratch.home)

        run_setup(scratch, "y\ny\n", args=("x",))
        run_setup(scratch, "y\ny\n", ostype="linux-gnu")
        run_setup(scratch, "y\ny\n", cwd=scratch.root / "onboarding")
        run_setup(scratch, "y\ny\n", args=(UNATTENDED,), ostype="msys")
        run_setup(scratch, "y\ny\n", args=(UNATTENDED,), cwd=scratch.root / "onboarding")
        run_setup(scratch, "y\ny\n", args=(UNATTENDED, UNATTENDED))

        assert snapshot(scratch.root, scratch.home) == before
        assert logs_of(scratch) == []


class TestAnswers:
    """The two functions that print a question and read its answer (CP-956, CP-958)."""

    @staticmethod
    def yes_no(answers: str, *, question: str = "Go on?") -> subprocess.CompletedProcess[str]:
        return sourced(
            f'setup_ask_yes_no {shlex.quote(question)}; echo "RET $?" >&2', answers=answers
        )

    @staticmethod
    def choice(answers: str, *, count: int = 3) -> subprocess.CompletedProcess[str]:
        choices = " ".join(shlex.quote(f"choice {index}") for index in range(1, count))
        return sourced(
            f'setup_ask_choice "Which?" {choices} "No"; echo "CHOICE $setup_choice" >&2',
            answers=answers,
        )

    @pytest.mark.parametrize("answer", ["y", "Y", "yes", "YES", "Yes", "yEs"])
    def test_y_and_yes_in_any_case_are_a_yes(self, answer: str) -> None:
        assert self.yes_no(f"{answer}\n").stderr == "RET 0\n"

    @pytest.mark.parametrize("answer", ["", "n", "no", "maybe", "yes please", " ", "yy", "ye"])
    def test_every_other_answer_is_a_no(self, answer: str) -> None:
        assert self.yes_no(f"{answer}\n").stderr == "RET 1\n"

    @pytest.mark.parametrize("number", ["1", "2", "3"])
    def test_a_named_choice_takes_its_number(self, number: str) -> None:
        result = self.choice(f"{number}\n")

        assert result.stderr == f"CHOICE {number}\n"
        assert "3) No" in result.stdout.splitlines()

    def test_a_named_choice_asks_again_when_the_answer_is_none_of_them(self) -> None:
        yes_no_cue, choice_cue = cues()

        result = self.choice("maybe\n0\n9\n2\n")

        assert result.stderr == "CHOICE 2\n"
        assert result.stdout.count(choice_cue) == 4
        assert yes_no_cue not in result.stdout

    def test_input_ending_answers_the_question_being_asked_with_no_one_to_answer(self) -> None:
        yes_no = sourced(
            'setup_ask_yes_no "Go on?"; echo "RET $? STOP $SETUP_STOPPED" >&2', answers=""
        )
        choice = sourced(
            'setup_ask_choice "Which?" a b No; '
            'echo "RET $? CHOICE $setup_choice STOP $SETUP_STOPPED" >&2',
            answers="",
        )

        assert yes_no.stderr == "RET 2 STOP 1\n"
        assert choice.stderr == "RET 2 CHOICE 3 STOP 1\n"

    def test_a_last_line_with_no_newline_is_still_an_answer(self) -> None:
        assert self.yes_no("y").stderr == "RET 0\n"
        assert self.choice("2").stderr == "CHOICE 2\n"

    def test_input_ending_in_an_ask_again_loop_returns_no_one_to_answer_and_does_not_loop(
        self,
    ) -> None:
        _, choice_cue = cues()
        body = 'setup_ask_choice "Which?" a b No; echo "RET $?" >&2'

        asked_again = sourced(body, answers="maybe\n")
        last_line = sourced(body, answers="maybe")

        assert asked_again.stderr == "RET 2\n"
        assert asked_again.stdout.count(choice_cue) == 2
        assert last_line.stderr == "RET 2\n"
        assert last_line.stdout.count(choice_cue) == 1

    def test_after_input_ends_no_question_is_printed_or_read(self) -> None:
        body = (
            'setup_ask_yes_no "First?"; echo "ONE $?" >&2\n'
            'setup_ask_yes_no "Second?"; echo "TWO $?" >&2\n'
            'setup_ask_choice "Third?" "a" "b" "No"; echo "THREE $?" >&2'
        )

        result = sourced(body, answers="")

        assert "First?" in result.stdout
        assert "Second?" not in result.stdout and "Third?" not in result.stdout
        assert result.stderr == "ONE 2\nTWO 2\nTHREE 2\n"

    def test_each_question_ends_in_the_cue_of_its_kind(self) -> None:
        yes_no_cue, choice_cue = cues()

        asked_yes_no = self.yes_no("y\n")
        asked_choice = self.choice("1\n")

        assert asked_yes_no.stdout.rstrip(" \n").endswith(yes_no_cue)
        assert choice_cue not in asked_yes_no.stdout
        last = [line for line in asked_choice.stdout.splitlines() if line.strip()][-1]
        assert last.startswith(choice_cue)
        assert yes_no_cue not in asked_choice.stdout


class TestReport:
    """The opening line and the report, before any question (CP-937 to CP-940)."""

    @staticmethod
    def stubbed(tmp_path: Path, **kwargs: object) -> Scratch:
        scratch = make_scratch(tmp_path)
        standard_stubs(scratch, **kwargs)  # type: ignore[arg-type]
        for agent in ("claude", "codex"):
            if (scratch.bin / agent).exists():
                make_stub(scratch, agent, version=floor_of(agent), extra=MCP_GET_ABSENT)
        return scratch

    def test_the_opening_line_comes_before_the_report(self, tmp_path: Path) -> None:
        scratch = self.stubbed(tmp_path)

        lines = run_setup(scratch).stdout.splitlines()

        assert lines[0] and lines[0] not in HEADINGS
        assert lines[1] == "Required:"

    def test_the_headings_come_in_the_doctors_order_and_are_exactly_three(
        self, tmp_path: Path
    ) -> None:
        scratch = self.stubbed(tmp_path)

        region = report_region(run_setup(scratch).stdout)

        headings = [line for line in region if line.endswith(":")]
        assert headings == list(HEADINGS)

    def test_each_tool_line_equals_the_doctors_line_for_the_same_clone(self, tmp_path: Path) -> None:
        claude_floor = floor_of("claude")
        scratch = self.stubbed(tmp_path, versions={"claude": below(claude_floor)})
        make_stub(scratch, "claude", version=below(claude_floor), extra=MCP_GET_ABSENT)
        journey, telemetry = labels()

        region = report_region(run_setup(scratch).stdout)

        added = [line for line in region if line.startswith((f"{journey}:", f"{telemetry}:"))]
        assert len(added) == 2
        doctors = [
            line for line in run_doctor(scratch).stdout.splitlines() if not line.startswith("Verdict:")
        ]
        assert [line for line in region if line not in added] == doctors
        too_old = next(line for line in region if line.startswith("claude:"))
        assert below(claude_floor) in too_old and claude_floor in too_old

    def test_a_tool_added_to_the_inventory_shows_in_its_group_with_the_script_unchanged(
        self, tmp_path: Path
    ) -> None:
        scratch = self.stubbed(tmp_path)
        edit_doctor(scratch, '  "optional gitleaks 8.19.0"\n', '  "optional gitleaks 8.19.0"\n  "optional newtool 1.0.0"\n')
        make_stub(scratch, "newtool", version="1.0.0")

        region = report_region(run_setup(scratch).stdout)

        assert "newtool: present (1.0.0)" in region
        assert region.index("newtool: present (1.0.0)") > region.index("Optional:")
        assert (scratch.root / "onboarding" / "setup.sh").resolve() == SETUP

    def test_a_tool_moved_to_another_group_in_the_doctor_shows_in_that_group(
        self, tmp_path: Path
    ) -> None:
        scratch = self.stubbed(tmp_path)
        edit_doctor(scratch, '"product podman 4.1.0"', '"required podman 4.1.0"')

        region = report_region(run_setup(scratch).stdout)

        podman = region.index(f"podman: present ({floor_of('podman')})")
        assert region.index("Required:") < podman < region.index("Needed by the product:")

    def test_no_browser_line_for_a_clone_with_no_behave_card_and_one_for_a_clone_with_one(
        self, tmp_path: Path
    ) -> None:
        with_card = self.stubbed(tmp_path / "with")
        write_card(with_card, "demo", BEHAVE_CARD)
        without_card = self.stubbed(tmp_path / "without")
        write_card(without_card, "demo", NONE_CARD)

        shown = report_region(run_setup(with_card).stdout)
        absent = report_region(run_setup(without_card).stdout)

        doctors = run_doctor(with_card).stdout.splitlines()
        browser = next(line for line in doctors if line.startswith("chromium:"))
        assert browser in shown
        assert not any(line.startswith("chromium:") for line in absent)

    def test_a_gh_executable_on_path_gives_no_gh_line_and_no_fourth_group(
        self, tmp_path: Path
    ) -> None:
        scratch = self.stubbed(tmp_path)
        make_stub(scratch, "gh", version="9.9.9")

        region = report_region(run_setup(scratch).stdout)

        assert not any(line.startswith("gh") for line in region)
        assert [line for line in region if line.endswith(":")] == list(HEADINGS)

    def test_optional_holds_a_journey_server_line_and_a_telemetry_line_both_missing(
        self, tmp_path: Path
    ) -> None:
        scratch = self.stubbed(tmp_path)
        journey, telemetry = labels()

        region = report_region(run_setup(scratch).stdout)

        assert region[-2:] == [f"{journey}: missing", f"{telemetry}: missing"]
        assert region[-3].startswith("node:")

    def test_the_journey_server_reads_present_when_either_agent_has_it(self, tmp_path: Path) -> None:
        journey, _ = labels()
        both_present = 'if [ "$1" = "mcp" ] && [ "$2" = "get" ]; then exit 0; fi'

        claude = self.stubbed(tmp_path / "claude", omit=("codex",))
        make_stub(claude, "claude", version=floor_of("claude"), extra=both_present)
        codex = self.stubbed(tmp_path / "codex", omit=("claude",))
        make_stub(codex, "codex", version=floor_of("codex"), extra=both_present)

        assert f"{journey}: present" in report_region(run_setup(claude).stdout)
        assert f"{journey}: present" in report_region(run_setup(codex).stdout)
        entries = (codex.logs / "codex.log").read_text().splitlines()
        cwds = (codex.logs / "codex.cwd").read_text().splitlines()
        asked = [cwd for entry, cwd in zip(entries, cwds) if entry == "mcp get kensaiapp"]
        assert asked and all(os.path.realpath(cwd) == str(codex.root.resolve()) for cwd in asked)

    def test_an_agent_command_that_is_not_present_is_not_asked(self, tmp_path: Path) -> None:
        scratch = self.stubbed(tmp_path, omit=("claude",))

        run_setup(scratch)

        assert not (scratch.logs / "claude.log").exists()
        assert "mcp get kensaiapp" in (scratch.logs / "codex.log").read_text().splitlines()

    def test_the_telemetry_package_reads_present_when_its_dist_info_is_in_the_home_venv(
        self, tmp_path: Path
    ) -> None:
        _, telemetry = labels()
        scratch = self.stubbed(tmp_path)
        packages = scratch.home / ".kensaiapp" / "venv" / "lib" / "python3.14" / "site-packages"
        (packages / "other_package-1.0.dist-info").mkdir(parents=True)

        assert f"{telemetry}: missing" in report_region(run_setup(scratch).stdout)

        (packages / "ka_telemetry-0.3.0.dist-info").mkdir()
        assert f"{telemetry}: present" in report_region(run_setup(scratch).stdout)

    def test_the_optional_heading_is_printed_by_the_script_only_when_the_doctor_printed_none(
        self, tmp_path: Path
    ) -> None:
        journey, _ = labels()
        scratch = self.stubbed(tmp_path)
        text = DOCTOR.read_text()
        optional = [line for line in text.splitlines() if line.startswith('  "optional ')]
        assert len(optional) == 4
        for line in optional:
            edit_doctor(scratch, line + "\n", "")

        region = report_region(run_setup(scratch).stdout)

        assert region.count("Optional:") == 1
        assert region[region.index("Optional:") + 1] == f"{journey}: missing"

    def test_a_missing_required_tool_does_not_stop_the_report(self, tmp_path: Path) -> None:
        scratch = self.stubbed(tmp_path, omit=("uv",))

        result = run_setup(scratch)

        region = report_region(result.stdout)
        assert "uv: missing" in region
        assert [line for line in region if line.endswith(":")] == list(HEADINGS)
        assert result.stdout.splitlines()[-1].startswith("Next:")

    def test_the_verdict_line_is_not_printed(self, tmp_path: Path) -> None:
        scratch = self.stubbed(tmp_path)

        assert not any(line.startswith("Verdict:") for line in run_setup(scratch).stdout.splitlines())


def after_report(output: str) -> str:
    """Everything the script printed after its report: the stage questions, then the ending."""
    _, telemetry = labels()
    lines = output.splitlines()
    last = max(i for i, line in enumerate(lines) if line.startswith(f"{telemetry}:"))
    return "\n".join(lines[last + 1 :])


def product_and_optional_labels() -> tuple[str, ...]:
    """Every inventory tool outside the required group that has a floor (the browser has none)."""
    return tuple(label for group, label, floor in inventory() if group != "required" and floor != "none")


def make_brew(
    scratch: Scratch,
    *,
    installs: dict[str, tuple[str, str]] | None = None,
    fail: tuple[str, ...] = (),
    extra: str = "",
    place: Path | None = None,
    target: Path | None = None,
) -> None:
    """A `brew` stub on the stub PATH. `brew install <package>` puts the stub of `installs[package]`
    (a label and a version) into the stub folder, as a copy made by an absolute `cp`; a package in
    `fail` exits 1 first. Every call is logged like any stub's. The stub is written in `place` and
    puts what it installs in `target`; both default to the stub PATH folder."""
    spare = scratch.logs.parent / "spare"
    target = target or scratch.bin
    lines = list(extra.splitlines())
    for package in fail:
        lines.append(f'[ "$1" = install ] && [ "$2" = {shlex.quote(package)} ] && exit 1')
    for package, (label, version) in (installs or {}).items():
        make_stub(scratch, label, version=version, directory=spare,
                  extra=MCP_GET_ABSENT if label in ("claude", "codex") else "")
        lines.append(
            f'if [ "$1" = install ] && [ "$2" = {shlex.quote(package)} ]; then '
            f"/bin/cp {shlex.quote(str(spare / label))} {shlex.quote(str(target / label))}; fi"
        )
    make_stub(scratch, "brew", extra="\n".join(lines), directory=place)


def log_lines(scratch: Scratch, label: str) -> list[str]:
    path = scratch.logs / f"{label}.log"
    return path.read_text().splitlines() if path.exists() else []


def log_lines_of(scratch: Scratch, name: str) -> list[str]:
    """The lines of a stub's other log, `<label>.cwd`: the folder each call ran in."""
    path = scratch.logs / name
    return path.read_text().splitlines() if path.exists() else []


class TestRequiredTools:
    """The required tools and the stop (CP-941, CP-942, CP-946, CP-958 in part). Every test here puts
    `brew` on the stub PATH itself, so the shell finds it and no shell-line question is asked."""

    @staticmethod
    def stubbed(tmp_path: Path, **kwargs: object) -> Scratch:
        return TestReport.stubbed(tmp_path, **kwargs)

    def test_uv_missing_gives_one_question_and_no_other_before_it(self, tmp_path: Path) -> None:
        scratch = self.stubbed(tmp_path, omit=("uv", *product_and_optional_labels()))

        result = run_setup(scratch, "n\n")

        assert question_count(result.stdout) == 1
        assert "uv" in after_report(result.stdout).split("\n\n")[0]

    def test_a_yes_installs_uv_with_brew_and_the_run_goes_on(self, tmp_path: Path) -> None:
        scratch = self.stubbed(tmp_path, omit=("uv",))
        make_brew(scratch, installs={"uv": ("uv", floor_of("uv"))})

        result = run_setup(scratch, "y\n4\nn\n3\nn\n")

        assert log_lines(scratch, "brew") == ["install uv"]
        assert result.returncode == 0
        assert "uv" in after_report(result.stdout)
        assert (scratch.bin / "uv").exists()

    def test_each_missing_required_tool_is_its_own_question_in_inventory_order(
        self, tmp_path: Path
    ) -> None:
        scratch = self.stubbed(tmp_path, omit=("uv", "git"))
        make_brew(scratch, installs={"uv": ("uv", floor_of("uv")), "git": ("git", floor_of("git"))})

        result = run_setup(scratch, "y\ny\n")

        text = after_report(result.stdout)
        assert text.index("uv") < text.index("git")
        assert log_lines(scratch, "brew") == ["install uv", "install git"]

    @staticmethod
    def walk(
        labels: tuple[str, ...], states: tuple[str, ...], *, action_status: int = 0
    ) -> tuple[int, str]:
        """`setup_required_tools` over a survey of required tools, with a shell function
        recording each target it is handed as the action, which returns `action_status`. Returns
        the walk's status and the targets, in order."""
        blanks = ("",) * len(labels)
        body = "\n".join([
            bash_array("SETUP_TOOL_LABELS", labels),
            bash_array("SETUP_TOOL_GROUPS", ("required",) * len(labels)),
            bash_array("SETUP_TOOL_STATES", states),
            bash_array("SETUP_TOOL_VERSIONS", blanks),
            bash_array("SETUP_TOOL_MINIMUMS", blanks),
            "handed=()",
            f'record() {{ handed+=("$1"); return {action_status}; }}',
            "setup_required_tools record; status=$?",
            'echo "status=$status"',
            'echo "handed=${handed[*]-}"',
        ])
        result = sourced(body)
        assert result.returncode == 0, result.stderr
        status, handed = result.stdout.splitlines()
        return int(status.removeprefix("status=")), handed.removeprefix("handed=")

    def test_each_required_gap_is_handed_to_the_action_once(self) -> None:
        status, handed = self.walk(("uv", "git", "claude"), ("missing", "too_old", "present"))

        assert (status, handed) == (0, "uv git")

    def test_the_agent_gap_is_handed_over_once_as_claude(self) -> None:
        neither = self.walk(("claude", "codex"), ("missing", "missing"))
        too_old_and_missing = self.walk(("claude", "codex"), ("too_old", "missing"))
        one_present = self.walk(("claude", "codex"), ("missing", "present"))

        assert neither == (0, "claude")
        assert too_old_and_missing == (0, "claude")
        assert one_present == (0, "")

    def test_the_walk_collects_every_gap_when_the_action_returns_0(self) -> None:
        assert self.walk(("uv", "git"), ("missing", "missing")) == (0, "uv git")

    def test_the_walk_stops_at_the_first_action_that_returns_1(self) -> None:
        assert self.walk(("uv", "git"), ("missing", "missing"), action_status=1) == (1, "uv")

    def test_neither_agent_present_offers_claude_code_and_never_codex(self, tmp_path: Path) -> None:
        scratch = self.stubbed(tmp_path, omit=("claude", "codex"))
        make_brew(scratch, installs={"claude-code": ("claude", floor_of("claude"))})

        result = run_setup(scratch, "y\n")

        assert log_lines(scratch, "brew") == ["install claude-code"]
        text = after_report(result.stdout)
        assert "Claude Code" in text
        assert "Install Codex" not in text and "Upgrade Codex" not in text

    def test_claude_too_old_offers_an_upgrade_naming_the_version_found_and_the_minimum(
        self, tmp_path: Path
    ) -> None:
        floor = floor_of("claude")
        scratch = self.stubbed(tmp_path, omit=("codex",))
        make_stub(scratch, "claude", version=below(floor), extra=MCP_GET_ABSENT)
        make_brew(scratch, installs={"claude-code": ("claude", floor)})

        result = run_setup(scratch, "y\n")

        text = after_report(result.stdout)
        assert below(floor) in text and floor in text
        assert log_lines(scratch, "brew") == ["install claude-code"]

    def test_codex_alone_is_enough_and_no_agent_question_is_asked(self, tmp_path: Path) -> None:
        scratch = self.stubbed(tmp_path, omit=("claude",))
        make_brew(scratch)

        result = run_setup(scratch, "y\n")

        text = after_report(result.stdout)
        assert "Install Claude Code" not in text and "Upgrade Claude Code" not in text
        assert log_lines(scratch, "brew") == []

    def test_git_too_old_offers_an_upgrade_and_a_yes_runs_brew_install_git(
        self, tmp_path: Path
    ) -> None:
        floor = floor_of("git")
        scratch = self.stubbed(tmp_path, versions={"git": below(floor)})
        make_brew(scratch, installs={"git": ("git", floor)})

        result = run_setup(scratch, "y\n")

        text = after_report(result.stdout)
        assert below(floor) in text and floor in text
        assert log_lines(scratch, "brew") == ["install git"]

    def test_a_no_to_a_required_tool_stops_and_asks_nothing_further(self, tmp_path: Path) -> None:
        scratch = self.stubbed(tmp_path, omit=("uv",))
        make_brew(scratch, installs={"uv": ("uv", floor_of("uv"))})
        before = snapshot(scratch.root, scratch.home)

        result = run_setup(scratch, "n\nn\nn\n")

        assert result.returncode == 1
        assert question_count(result.stdout) == 1
        assert "uv" in after_report(result.stdout)
        assert "again" in after_report(result.stdout)
        assert log_lines(scratch, "brew") == []
        assert snapshot(scratch.root, scratch.home) == before
        assert result.stdout.splitlines()[-1].startswith("Next:")

    def test_input_ending_at_the_first_question_with_uv_missing_stops(self, tmp_path: Path) -> None:
        scratch = self.stubbed(tmp_path, omit=("uv",))
        make_brew(scratch, installs={"uv": ("uv", floor_of("uv"))})
        before = snapshot(scratch.root, scratch.home)

        result = run_setup(scratch, "")

        assert result.returncode == 1
        assert question_count(result.stdout) == 1
        assert log_lines(scratch, "brew") == []
        assert snapshot(scratch.root, scratch.home) == before
        assert result.stdout.splitlines()[-1].startswith("Next:")

    def test_a_failing_install_says_which_change_failed_keeps_earlier_ones_and_stops(
        self, tmp_path: Path
    ) -> None:
        # The inventory asks for uv before git, so the install that fails is git's: uv's lands first
        # and stays, which is the case the instruction's test names (an earlier change kept).
        scratch = self.stubbed(tmp_path, omit=("uv", "git"))
        make_brew(scratch, installs={"uv": ("uv", floor_of("uv"))}, fail=("git",))

        result = run_setup(scratch, "y\ny\n")

        text = after_report(result.stdout)
        assert result.returncode == 1
        assert (scratch.bin / "uv").exists()
        assert "Installed uv" in text
        assert "git" in text.split("Changed by this run:")[0]
        assert "again" in text
        assert result.stdout.splitlines()[-1].startswith("Next:")

    def test_an_install_that_leaves_the_tool_missing_or_too_old_is_a_failed_change(
        self, tmp_path: Path
    ) -> None:
        missing = self.stubbed(tmp_path / "missing", omit=("uv",))
        make_brew(missing)
        old = self.stubbed(tmp_path / "old", versions={"git": below(floor_of("git"))})
        make_brew(old, installs={"git": ("git", below(floor_of("git")))})

        for scratch, label in ((missing, "uv"), (old, "git")):
            result = run_setup(scratch, "y\n")

            assert result.returncode == 1
            assert log_lines(scratch, "brew") == [f"install {label}"]
            assert result.stdout.splitlines()[-1].startswith("Next:")

    def test_a_collaborator_cannot_read_the_scripts_answers(self, tmp_path: Path) -> None:
        scratch = self.stubbed(tmp_path, omit=("uv", "git"))
        reads = scratch.logs / "brew.read"
        make_brew(
            scratch,
            installs={"uv": ("uv", floor_of("uv")), "git": ("git", floor_of("git"))},
            extra=f'IFS= read -r got; echo "got:$got" >> {shlex.quote(str(reads))}',
        )

        run_setup(scratch, "y\ny\n")

        assert reads.read_text().splitlines() == ["got:", "got:"]
        assert log_lines(scratch, "brew") == ["install uv", "install git"]

    def test_the_install_name_comes_from_the_brewfile(self, tmp_path: Path) -> None:
        # Layer 2: it checks the tracked Brewfile, through a copy in the test's own folder.
        brewfile = tmp_path / "Brewfile"
        shutil.copy(BREWFILE, brewfile)
        names = {}
        for label in ("claude", "uv", "tart", "semgrep"):
            result = sourced('setup_brew_package "$2" "$3"; echo "$setup_package"', str(brewfile), label)
            assert (result.returncode, result.stderr) == (0, ""), result.stderr
            names[label] = result.stdout.strip()
        assert names == {
            "claude": "claude-code",
            "uv": "uv",
            "tart": "cirruslabs/cli/tart",
            "semgrep": "semgrep",
        }


def make_curl(scratch: Scratch, installer: str | None, *, exit_code: int = 0) -> None:
    """A `curl` stub that prints `installer` as Homebrew's installer text."""
    extra = f"printf '%s\\n' {shlex.quote(installer)}" if installer is not None else ""
    make_stub(scratch, "curl", extra=extra, exit_code=exit_code)


def make_installer(
    scratch: Scratch, *, installs: dict[str, tuple[str, str]] | None = None, extra: str = ""
) -> str:
    """The text of an installer that makes `<prefix>/bin/brew`, a `brew` stub that installs into
    `<prefix>/bin`, after running `extra`. It uses absolute programs: the stub PATH holds stubs only."""
    spare = scratch.logs.parent / "homebrew"
    spare.mkdir(exist_ok=True)
    bin_folder = scratch.prefix / "bin"
    make_brew(scratch, installs=installs, place=spare, target=bin_folder)
    log = scratch.logs / "installer.log"
    return "\n".join(
        [
            f"echo ran >> {shlex.quote(str(log))}",
            extra,
            f"/bin/mkdir -p {shlex.quote(str(bin_folder))}",
            f"/bin/cp {shlex.quote(str(spare / 'brew'))} {shlex.quote(str(bin_folder / 'brew'))}",
        ]
    )


def shell_line(scratch: Scratch) -> str:
    """The line that lets a new shell find Homebrew, as the script writes it."""
    return 'eval "$(' + str(scratch.prefix) + '/bin/brew shellenv)"'


class TestHomebrew:
    """Homebrew's own cases under the required-tools stage (CP-933, CP-943, CP-944, CP-945)."""

    @staticmethod
    def without_brew(tmp_path: Path, *omit: str) -> Scratch:
        """A clone whose required tools are present except those in `omit`, and no Homebrew."""
        return TestReport.stubbed(tmp_path, omit=("brew", "curl", *omit))

    def test_the_default_prefix_follows_the_host_type(self) -> None:
        got = {}
        for hosttype, override in (("arm64", ""), ("aarch64", ""), ("x86_64", ""), ("i386", ""),
                                   ("arm64", "/somewhere/else")):
            result = sourced('setup_homebrew_prefix "$2" "$3"; echo "$setup_prefix"', hosttype, override)
            assert (result.returncode, result.stderr) == (0, ""), result.stderr
            got[(hosttype, override)] = result.stdout.strip()
        assert got == {
            ("arm64", ""): "/opt/homebrew",
            ("aarch64", ""): "/opt/homebrew",
            ("x86_64", ""): "/usr/local",
            ("i386", ""): "/usr/local",
            ("arm64", "/somewhere/else"): "/somewhere/else",
        }

    def test_yes_to_uv_with_homebrew_missing_asks_before_installing_homebrew(
        self, tmp_path: Path
    ) -> None:
        scratch = self.without_brew(tmp_path, "uv")
        make_curl(scratch, make_installer(scratch))

        result = run_setup(scratch, "y\nn\n")

        assert "Homebrew" in after_report(result.stdout)
        assert log_lines(scratch, "curl") == []

    def test_no_to_homebrew_stops_naming_homebrew_and_uv_with_nothing_installed(
        self, tmp_path: Path
    ) -> None:
        scratch = self.without_brew(tmp_path, "uv")
        make_curl(scratch, make_installer(scratch))
        before = snapshot(scratch.root, scratch.home, scratch.prefix)

        result = run_setup(scratch, "y\nn\n")

        text = after_report(result.stdout)
        assert result.returncode == 1
        assert "Homebrew" in text and "uv" in text
        assert log_lines(scratch, "curl") == [] and log_lines(scratch, "brew") == []
        assert snapshot(scratch.root, scratch.home, scratch.prefix) == before
        assert result.stdout.splitlines()[-1].startswith("Next:")

    def test_the_installer_is_fetched_from_the_homebrew_address_and_run_through_bash(
        self, tmp_path: Path
    ) -> None:
        scratch = self.without_brew(tmp_path, "uv")
        make_curl(scratch, make_installer(scratch))

        run_setup(scratch, "y\ny\n")

        assert log_lines(scratch, "curl") == [
            "-fsSL https://raw.githubusercontent.com/Homebrew/install/HEAD/install.sh"
        ]
        assert log_lines(scratch, "installer") == ["ran"]
        assert (scratch.prefix / "bin" / "brew").exists()

    def test_the_installer_reads_the_scripts_own_standard_input(self, tmp_path: Path) -> None:
        scratch = self.without_brew(tmp_path, "uv")
        reads = scratch.logs / "installer.read"
        make_curl(scratch, make_installer(
            scratch, extra=f'IFS= read -r got; echo "got:$got" >> {shlex.quote(str(reads))}'))

        run_setup(scratch, "y\ny\nsecret\n")

        assert reads.read_text().splitlines() == ["got:secret"]

    def test_a_failed_download_is_a_failed_change(self, tmp_path: Path) -> None:
        scratch = self.without_brew(tmp_path, "uv")
        make_curl(scratch, None, exit_code=22)

        result = run_setup(scratch, "y\ny\n")

        assert result.returncode == 1
        assert log_lines(scratch, "installer") == []
        assert result.stdout.splitlines()[-1].startswith("Next:")

    def test_an_installer_that_leaves_no_brew_at_the_prefix_is_a_failed_change(
        self, tmp_path: Path
    ) -> None:
        scratch = self.without_brew(tmp_path, "uv")
        make_curl(scratch, f"echo ran >> {shlex.quote(str(scratch.logs / 'installer.log'))}")

        result = run_setup(scratch, "y\ny\n")

        assert result.returncode == 1
        assert log_lines(scratch, "installer") == ["ran"]
        assert not (scratch.prefix / "bin" / "brew").exists()
        assert result.stdout.splitlines()[-1].startswith("Next:")

    def test_after_installing_homebrew_the_next_install_runs_through_it(self, tmp_path: Path) -> None:
        scratch = self.without_brew(tmp_path, "uv")
        make_curl(scratch, make_installer(scratch, installs={"uv": ("uv", floor_of("uv"))}))

        result = run_setup(scratch, "y\ny\nn\n4\nn\n3\nn\n")

        assert result.returncode == 0
        assert log_lines(scratch, "brew") == ["install uv"]
        assert (scratch.prefix / "bin" / "uv").exists()
        assert not re.search(r"^\s*eval\b", SETUP.read_text(), re.MULTILINE)

    def test_yes_to_the_shell_line_appends_it_to_zprofile_for_zsh_and_to_bash_profile_for_bash(
        self, tmp_path: Path
    ) -> None:
        for shell, profile in (("/bin/zsh", ".zprofile"), ("/bin/bash", ".bash_profile")):
            scratch = self.without_brew(tmp_path / profile[1:], "uv")
            make_curl(scratch, make_installer(scratch, installs={"uv": ("uv", floor_of("uv"))}))

            run_setup(scratch, "y\ny\ny\n", shell=shell)

            assert (scratch.home / profile).read_text().splitlines()[-1] == shell_line(scratch)
            assert not any("shellenv" in entry for entry in log_lines(scratch, "brew"))

    def test_the_shell_line_goes_on_a_line_of_its_own_after_a_profile_with_no_final_newline(
        self, tmp_path: Path
    ) -> None:
        # The line is added as a line the shell runs (CP-944), never joined to the person's last one.
        scratch = self.without_brew(tmp_path, "uv")
        make_curl(scratch, make_installer(scratch, installs={"uv": ("uv", floor_of("uv"))}))
        (scratch.home / ".zprofile").write_text("export EDITOR=vi")

        result = run_setup(scratch, "y\ny\ny\n4\nn\n3\nn\n")

        assert result.returncode == 0, result.stdout
        assert (scratch.home / ".zprofile").read_text() == f"export EDITOR=vi\n{shell_line(scratch)}\n"

    def test_no_to_the_shell_line_says_the_next_shell_will_not_find_the_tools_and_prints_the_line(
        self, tmp_path: Path
    ) -> None:
        scratch = self.without_brew(tmp_path, "uv")
        make_curl(scratch, make_installer(scratch, installs={"uv": ("uv", floor_of("uv"))}))
        before = snapshot(scratch.home)

        result = run_setup(scratch, "y\ny\nn\n4\nn\n3\nn\n")

        assert result.returncode == 0
        assert shell_line(scratch) in result.stdout.splitlines()
        assert snapshot(scratch.home) == before
        assert result.stdout.count("brew shellenv") == 2

    def test_a_shell_that_is_neither_zsh_nor_bash_is_told_the_line_and_asked_nothing(
        self, tmp_path: Path
    ) -> None:
        scratch = self.without_brew(tmp_path, "uv")
        make_curl(scratch, make_installer(scratch, installs={"uv": ("uv", floor_of("uv"))}))
        before = snapshot(scratch.home)

        result = run_setup(scratch, "y\ny\n4\nn\n3\nn\n", shell="/usr/bin/fish")

        assert result.returncode == 0
        assert result.stdout.count("brew shellenv") == 1
        assert snapshot(scratch.home) == before
        declined = sourced(
            'SETUP_SHELL=/usr/bin/fish SETUP_PREFIX=/p SETUP_HOME=/h SETUP_START_PATH=/nonexistent\n'
            'setup_shell_line_once >/dev/null; echo "${#SETUP_DECLINED[@]}"'
        )
        assert declined.stdout.strip() == "0", declined.stderr

    def test_the_shell_line_is_not_asked_when_the_shell_already_finds_brew_or_the_file_has_the_line(
        self, tmp_path: Path
    ) -> None:
        on_path = TestReport.stubbed(tmp_path / "on_path", omit=("uv",))
        make_brew(on_path, installs={"uv": ("uv", floor_of("uv"))})
        at_prefix = TestReport.stubbed(tmp_path / "at_prefix", omit=("uv", "brew"))
        make_brew(at_prefix, installs={"uv": ("uv", floor_of("uv"))},
                  place=at_prefix.prefix / "bin", target=at_prefix.prefix / "bin")
        (at_prefix.home / ".zprofile").write_text(shell_line(at_prefix) + "\n")

        for scratch in (on_path, at_prefix):
            before = snapshot(scratch.home)

            result = run_setup(scratch, "y\ny\n")

            assert "brew shellenv" not in result.stdout
            assert snapshot(scratch.home) == before

    def test_a_homebrew_found_at_its_prefix_but_not_on_path_asks_the_shell_line_once(
        self, tmp_path: Path
    ) -> None:
        scratch = TestReport.stubbed(tmp_path, omit=("uv", "git", "brew"))
        make_brew(scratch, installs={"uv": ("uv", floor_of("uv")), "git": ("git", floor_of("git"))},
                  place=scratch.prefix / "bin", target=scratch.prefix / "bin")

        result = run_setup(scratch, "y\ny\ny\n")

        assert log_lines(scratch, "brew") == ["install uv", "install git"]
        assert result.stdout.count("brew shellenv") == 1
        assert (scratch.home / ".zprofile").read_text().count("brew shellenv") == 1

    def test_intel_with_no_homebrew_and_uv_missing_stops_naming_homebrew_cannot_be_installed_and_uv(
        self, tmp_path: Path
    ) -> None:
        for hosttype in ("x86_64", "i386"):
            scratch = self.without_brew(tmp_path / hosttype, "uv")
            make_curl(scratch, make_installer(scratch))
            before = snapshot(scratch.root, scratch.home, scratch.prefix)

            result = run_setup(scratch, "y\ny\n", hosttype=hosttype)

            assert result.returncode == 1
            assert "uv" in after_report(result.stdout)
            assert question_count(after_report(result.stdout)) == 0
            assert log_lines(scratch, "curl") == []
            assert snapshot(scratch.root, scratch.home, scratch.prefix) == before
            assert result.stdout.splitlines()[-1].startswith("Next:")

    def test_a_restricted_path_run_reports_offers_uv_then_homebrew_and_fails_for_no_tool(
        self, tmp_path: Path
    ) -> None:
        scratch = make_scratch(tmp_path)
        make_stub(scratch, "git", version=floor_of("git"))
        make_stub(scratch, "claude", version=floor_of("claude"), extra=MCP_GET_ABSENT)
        make_curl(scratch, make_installer(scratch))

        result = run_setup(scratch, "y\nn\n")

        text = after_report(result.stdout)
        assert text.index("uv") < text.index("Homebrew")
        assert log_lines(scratch, "curl") == []
        assert "not found" not in result.stdout + result.stderr
        assert result.stderr == ""
        assert result.returncode == 1


MCP_GET_PRESENT = 'if [ "$1" = "mcp" ] && [ "$2" = "get" ]; then exit 0; fi'


def settled(tmp_path: Path, **kwargs: object) -> Scratch:
    """A clone with every tool present, the journey server registered and the telemetry package
    installed, so no stage that comes after the clone's own settings asks a question."""
    scratch = TestReport.stubbed(tmp_path, **kwargs)
    for agent in ("claude", "codex"):
        if (scratch.bin / agent).exists():
            make_stub(scratch, agent, version=floor_of(agent), extra=MCP_GET_PRESENT)
    (scratch.home / ".kensaiapp/venv/lib/python3.14/site-packages/ka_telemetry-0.3.0.dist-info").mkdir(
        parents=True)
    return scratch


def toml_entries(text: str) -> dict[str, object]:
    """Every entry of a TOML text as `table.key -> value`."""
    flat: dict[str, object] = {}
    for name, value in tomllib.loads(text).items():
        if isinstance(value, dict):
            for key, inner in value.items():
                flat[f"{name}.{key}"] = inner
        else:
            flat[name] = value
    return flat


CLAUDE_ONLY_HEADING = "# Entries that run only on Claude:"
CLAUDE_ONLY_ITEM = "#   - "


def claude_only_names(text: str) -> list[str] | None:
    """The names the example's statement of its Claude-only entries lists, in its order, or None
    when the text does not hold exactly one heading. The oracle for the script's own reader."""
    lines = text.split("\n")
    headings = [index for index, line in enumerate(lines) if line == CLAUDE_ONLY_HEADING]
    if len(headings) != 1:
        return None
    names = []
    for line in lines[headings[0] + 1:]:
        if not line.startswith(CLAUDE_ONLY_ITEM):
            break
        names.append(line[len(CLAUDE_ONLY_ITEM):])
    return names


def read_claude_only(text: str) -> subprocess.CompletedProcess[str]:
    """The script's own reader over `text`: its status, then the names it set, as it set them."""
    return sourced('status=0; setup_claude_only_entries "$2" || status=$?; '
                   'echo "status=$status"; printf "%s" "${setup_claude_only-}"', text)


class TestClaudeOnlyReader:
    """The reader of the example's statement of its Claude-only entries (CP-989, CP-990)."""

    def test_the_reader_names_the_items_after_the_heading_in_order(self) -> None:
        text = f'# intro\n{CLAUDE_ONLY_HEADING}\n#   - t.b\n#   - t."a b"\n#\n[t]\n'

        result = read_claude_only(text)

        assert (result.stdout, result.stderr) == ('status=0\nt.b\nt."a b"', "")

    def test_the_reader_reads_a_heading_with_no_items_as_naming_nothing(self) -> None:
        for text in (f"{CLAUDE_ONLY_HEADING}\n#\n[t]\n", CLAUDE_ONLY_HEADING):
            assert read_claude_only(text).stdout == "status=0\n", text

    def test_the_readers_items_end_at_the_first_line_that_is_not_an_item(self) -> None:
        text = f"{CLAUDE_ONLY_HEADING}\n#   - t.a\n#\n#   - t.b\n"

        assert read_claude_only(text).stdout == "status=0\nt.a"

    def test_the_reader_reads_an_item_that_ends_the_text_with_no_newline(self) -> None:
        text = f"{CLAUDE_ONLY_HEADING}\n#   - t.a\n#   - t.b"

        assert read_claude_only(text).stdout == "status=0\nt.a\nt.b"

    def test_the_reader_finds_no_statement_without_a_heading(self) -> None:
        for text in ("", "#   - t.a\n[t]\n", f"{CLAUDE_ONLY_HEADING} \n#   - t.a\n",
                     f"x{CLAUDE_ONLY_HEADING}\n"):
            assert read_claude_only(text).stdout == "status=1\n", repr(text)

    def test_the_reader_finds_no_statement_with_two_headings(self) -> None:
        text = f"{CLAUDE_ONLY_HEADING}\n#   - t.a\n#\n{CLAUDE_ONLY_HEADING}\n#   - t.b\n"

        assert read_claude_only(text).stdout.splitlines()[0] == "status=1"


def rewritten(text: str, provider: str, *names: str) -> str:
    """What the script's rewrite makes of `text` for `provider`, handed `names` as the entries that
    stay on Claude."""
    result = sourced('setup_providers_text "$2" "$3" "$4"; printf "%s" "$setup_providers_text"',
                     text, provider, "\n".join(names))
    assert (result.returncode, result.stderr) == (0, ""), result.stderr
    return result.stdout


class TestProvidersRewrite:
    """The per-entry rewrite: which entry stays on Claude (CP-987, CP-988, CP-989)."""

    def test_the_rewrite_keeps_a_named_entry_on_claude_and_puts_every_other_on_the_provider(
        self,
    ) -> None:
        text = '[one]\nk = "claude"\na = "claude"  # keep this\n[two]\nk = "claude"\n'

        assert rewritten(text, "codex", "one.k") == (
            '[one]\nk = "claude"\na = "codex"  # keep this\n[two]\nk = "codex"\n')

    def test_the_rewrite_puts_a_named_entry_on_claude_whatever_it_read(self) -> None:
        assert rewritten('[t]\na = "ollama"\n', "codex", "t.a") == '[t]\na = "claude"\n'

    def test_the_rewrite_matches_a_quoted_key_by_its_dotted_spelling(self) -> None:
        text = '[t]\n"a b" = "claude"\n"c d" = "claude"\n'

        assert rewritten(text, "codex", 't."a b"') == '[t]\n"a b" = "claude"\n"c d" = "codex"\n'

    def test_the_rewrite_names_an_entry_before_any_table_by_its_key_alone(self) -> None:
        text = 'a = "claude"\n[t]\na = "claude"\n'

        assert rewritten(text, "codex", "a") == 'a = "claude"\n[t]\na = "codex"\n'

    def test_the_rewrite_reads_a_pattern_character_in_a_key_literally(self) -> None:
        text = '[t]\n"abc" = "claude"\n"a?c" = "claude"\n"a*" = "claude"\n'

        assert rewritten(text, "codex", 't."abc"') == (
            '[t]\n"abc" = "claude"\n"a?c" = "codex"\n"a*" = "codex"\n')

    def test_a_name_that_designates_no_entry_changes_nothing(self) -> None:
        text = '[t]\nreal = "claude"\nab = "claude"\nlonger-key = "claude"\n'

        written = rewritten(
            text, "codex", "t.absent", "t.a*", "t.a?", "t.[a]b", "t.longer", "t.real")

        assert written == '[t]\nreal = "claude"\nab = "codex"\nlonger-key = "codex"\n'


def with_statement(text: str, names: list[str] | None) -> str:
    """`text` with its one statement of Claude-only entries listing `names`, or, for None, with the
    heading and its item lines taken out."""
    listed = claude_only_names(text)
    assert listed is not None
    lines = text.split("\n")
    start = lines.index(CLAUDE_ONLY_HEADING)
    statement = [] if names is None else [
        CLAUDE_ONLY_HEADING, *(CLAUDE_ONLY_ITEM + name for name in names)]
    lines[start : start + 1 + len(listed)] = statement
    return "\n".join(lines)


def assert_codex_split(text: str, written: str) -> None:
    """Assert `written` holds `text`'s entries, those its statement names on claude, the rest on
    codex."""
    entries, result = toml_entries(text), toml_entries(written)
    names = claude_only_names(text)
    assert names is not None and entries and result.keys() == entries.keys()
    assert result == {name: "claude" if name in names else "codex" for name in entries}


def codex_run(tmp_path: Path, example: str) -> tuple[Scratch, subprocess.CompletedProcess[str]]:
    """A settled clone whose example reads `example`, its providers question answered with Codex."""
    scratch = settled(tmp_path)
    (scratch.root / ".providers.toml.example").write_text(example)
    return scratch, run_setup(scratch, "2\nn\n")


def file_terms_in(words: str) -> list[str]:
    """The providers file's own spellings found in `words`: an entry's dotted name, a table header,
    or a provider value as a whole word."""
    example = tomllib.loads(PROVIDERS_EXAMPLE.read_text())
    spellings = [*toml_entries(PROVIDERS_EXAMPLE.read_text()), *(f"[{table}]" for table in example)]
    found = [spelling for spelling in spellings if spelling in words]
    return found + re.findall(r"\b(?:claude|codex)\b", words)


class TestProvidersFile:
    """The providers file question, and the write that never overwrites (CP-953, CP-955)."""

    def test_the_tracked_example_states_its_claude_only_entries_once(self) -> None:
        text = PROVIDERS_EXAMPLE.read_text()
        repository = PROVIDERS_EXAMPLE.parent

        names = claude_only_names(text)

        assert names
        entries = toml_entries(text)
        assert [name for name in names if name not in entries] == []
        assert [name for name in names if text.count(name) != 1] == []
        lines = text.split("\n")
        table = lines.index("[launchers]")
        above = []
        while lines[table - 1 - len(above)].startswith("#"):
            above.append(lines[table - 1 - len(above)])
        assert above
        keys = [name.split(".", 1)[1] for name in names]
        assert [key for key in keys if key in "\n".join(above)] == []
        scripts = [
            *((path.parent.name, path) for path in repository.glob("core/launchers/*/launcher.sh")),
            *((path.stem, path) for path in repository.glob("core/tools/*.sh")),
        ]
        claude_only = {
            f"launchers.{name}" for name, path in scripts if "--accept claude" in path.read_text()}
        assert set(names) == claude_only
        assert set(entries.values()) == {"claude"}

    def test_the_example_choice_writes_a_byte_for_byte_copy(self, tmp_path: Path) -> None:
        scratch = settled(tmp_path)

        run_setup(scratch, "3\n")

        written = (scratch.root / ".providers.toml").read_bytes()
        assert written == PROVIDERS_EXAMPLE.read_bytes()

    def test_codex_keeps_the_entries_the_example_states_on_claude(self, tmp_path: Path) -> None:
        scratch = settled(tmp_path)

        run_setup(scratch, "2\n")

        written = (scratch.root / ".providers.toml").read_text()
        example = PROVIDERS_EXAMPLE.read_text()
        assert claude_only_names(example)
        assert_codex_split(example, written)
        assert written.count("\n") == example.count("\n")

    def test_codex_follows_the_list_the_example_states(self, tmp_path: Path) -> None:
        fixture = with_statement(PROVIDERS_EXAMPLE.read_text(), ["launchers.skill"])

        scratch, _ = codex_run(tmp_path, fixture)

        written = toml_entries((scratch.root / ".providers.toml").read_text())
        assert written.pop("launchers.skill") == "claude"
        assert written["launchers.cold-read"] == "codex" and set(written.values()) == {"codex"}

    def test_a_stated_name_the_example_does_not_hold_adds_no_entry(self, tmp_path: Path) -> None:
        text = PROVIDERS_EXAMPLE.read_text()
        names = claude_only_names(text)
        assert names
        fixture = with_statement(text, ["launchers.not-there", *names])

        scratch, _ = codex_run(tmp_path, fixture)

        assert_codex_split(fixture, (scratch.root / ".providers.toml").read_text())

    def test_codex_with_no_statement_stops_and_writes_nothing(self, tmp_path: Path) -> None:
        scratch = settled(tmp_path)
        example = scratch.root / ".providers.toml.example"
        example.write_text(with_statement(PROVIDERS_EXAMPLE.read_text(), None))
        before = snapshot(scratch.root)
        failed_change = sourced('_setup_stop_failed x; printf "%s" "$SETUP_STOP_NEXT"').stdout

        result = run_setup(scratch, "2\n")

        assert result.returncode == 1
        assert not (scratch.root / ".providers.toml").exists()
        assert snapshot(scratch.root) == before
        stop = [line for line in result.stdout.splitlines() if line.startswith("Setup stopped:")]
        assert len(stop) == 1 and ".providers.toml was not written" in stop[0]
        last = result.stdout.splitlines()[-1]
        assert ".providers.toml.example" in last and "/bin/bash onboarding/setup.sh" in last
        assert failed_change and last != failed_change

    def test_codex_with_an_example_that_cannot_be_read_keeps_the_failed_change_stop(
        self, tmp_path: Path
    ) -> None:
        # The statement is read from the example's text, so an example that cannot be read is
        # today's failed change, not the stop for an example that holds no statement.
        scratch = settled(tmp_path)
        (scratch.root / ".providers.toml.example").unlink()
        before = snapshot(scratch.root)
        failed_change = sourced('_setup_stop_failed x; printf "%s" "$SETUP_STOP_NEXT"').stdout

        result = run_setup(scratch, "2\n")

        assert result.returncode == 1
        assert not (scratch.root / ".providers.toml").exists()
        assert snapshot(scratch.root) == before
        assert "Setup stopped: .providers.toml could not be written." in result.stdout
        assert "Setup stopped: .providers.toml was not written." not in result.stdout
        assert failed_change and result.stdout.splitlines()[-1] == failed_change

    def test_codex_follows_a_changed_statement_in_a_copy_of_the_tracked_example(
        self, tmp_path: Path
    ) -> None:
        text = PROVIDERS_EXAMPLE.read_text()
        names = claude_only_names(text)
        assert names and len(names) > 1
        changed = with_statement(text, names[1:])
        assert claude_only_names(changed) == names[1:]

        scratch, _ = codex_run(tmp_path / "changed", changed)
        removed, stopped = codex_run(tmp_path / "removed", with_statement(text, None))

        written = (scratch.root / ".providers.toml").read_text()
        assert toml_entries(written)[names[0]] == "codex"
        assert_codex_split(changed, written)
        assert stopped.returncode == 1 and not (removed.root / ".providers.toml").exists()

    def test_codex_with_a_statement_naming_no_entry_writes_codex_everywhere(
        self, tmp_path: Path
    ) -> None:
        fixture = with_statement(PROVIDERS_EXAMPLE.read_text(), [])
        assert claude_only_names(fixture) == []

        scratch, _ = codex_run(tmp_path, fixture)

        written = toml_entries((scratch.root / ".providers.toml").read_text())
        assert written.keys() == toml_entries(fixture).keys()
        assert set(written.values()) == {"codex"}

    # One setup run per answer, each its own test: four runs in one test passed the suite's one
    # time limit under the full suite's load (the close of 2026-12-03_the-setup-and-the-doctor-offer-node).
    @pytest.mark.parametrize(("name", "answers", "args"), [
        ("claude", "1\nn\n", ()),
        ("copy", "3\nn\n", ()),
        ("no", "4\nn\n", ()),
        ("unattended", "", (UNATTENDED,)),
    ])
    def test_only_the_codex_answer_needs_the_statement(
        self, tmp_path: Path, name: str, answers: str, args: tuple[str, ...]
    ) -> None:
        fixture = with_statement(PROVIDERS_EXAMPLE.read_text(), None)
        scratch = settled(tmp_path)
        (scratch.root / ".providers.toml.example").write_text(fixture)

        result = run_setup(scratch, answers, args=args)

        assert result.returncode == 0
        written = scratch.root / ".providers.toml"
        if name == "claude":
            assert set(toml_entries(written.read_text()).values()) == {"claude"}
        elif name == "no":
            assert not written.exists()
        else:
            assert written.read_bytes() == fixture.encode()

    def test_the_providers_question_and_codex_option_speak_of_the_coding_agents_in_plain_words(
        self, tmp_path: Path
    ) -> None:
        scratch = settled(tmp_path)

        result = run_setup(scratch, "4\nn\n")

        lines = result.stdout.split(cues()[1], 1)[0].splitlines()
        first = max(i for i, line in enumerate(lines) if line.startswith("1) "))
        lead_in, question = lines[first - 2 : first]
        option = lines[first + 1].removeprefix("2) ")
        assert lead_in and question and option != lines[first + 1]
        words = "\n".join((lead_in, question, option))
        assert file_terms_in(words) == []
        assert "Claude Code" in words and "Codex" in words
        assert "Claude Code" in option and "Codex" in option and not re.search(r"\d", option)
        assert "Codex for every step" not in words

    def test_the_codex_change_line_names_both_coding_agents(self, tmp_path: Path) -> None:
        scratch = settled(tmp_path)

        result = run_setup(scratch, "2\nn\n")

        ending = after_report(result.stdout).splitlines()
        changes = []
        for line in ending[ending.index("Changed by this run:") + 1 :]:
            if not line.startswith("- "):
                break
            changes.append(line.removeprefix("- "))
        named = [line for line in changes if ".providers.toml" in line]
        assert len(named) == 1
        line = named[0]
        assert "Claude Code" in line and "Codex" in line
        assert file_terms_in(line) == [] and not re.search(r"\d", line)
        assert "Codex for every step" not in line

    def test_claude_code_sets_every_entry_to_claude(self, tmp_path: Path) -> None:
        scratch = settled(tmp_path)

        run_setup(scratch, "1\n")

        written = toml_entries((scratch.root / ".providers.toml").read_text())
        assert written and set(written.values()) == {"claude"}

    def test_only_entry_lines_are_rewritten_and_comments_and_tables_are_kept(self, tmp_path: Path) -> None:
        entry = re.compile(r'^(?![#\[])(?P<key>[^=]+ = )"(?P<value>[^"]*)"(?P<rest>.*)$')
        # Layer 2: it checks the tracked example, through a copy in the test's own folder.
        example = tmp_path / ".providers.toml.example"
        shutil.copy(PROVIDERS_EXAMPLE, example)
        result = sourced(
            'setup_read_file "$2"; setup_claude_only_entries "$setup_file_text"; '
            'setup_providers_text "$setup_file_text" codex "$setup_claude_only"; '
            'printf "%s" "$setup_providers_text"',
            str(example),
        )
        assert (result.returncode, result.stderr) == (0, ""), result.stderr
        before = PROVIDERS_EXAMPLE.read_text().split("\n")
        after = result.stdout.split("\n")
        assert len(before) == len(after)
        claude_only = claude_only_names(PROVIDERS_EXAMPLE.read_text())
        assert claude_only
        table, changed = "", 0
        for old, new in zip(before, after):
            if old.startswith("["):
                table = old.strip("[]")
            match = entry.match(old)
            if match:
                name = f'{table}.{match["key"].removesuffix(" = ")}'
                provider = "claude" if name in claude_only else "codex"
                assert new == f'{match["key"]}"{provider}"{match["rest"]}'
                changed += new != old
            else:
                assert new == old
        assert changed > 0
        text = sourced(
            "setup_providers_text 'a = \"claude\"  # keep this\n[t]\n# b = \"claude\"\n' codex; "
            'printf "%s" "$setup_providers_text"'
        )
        assert text.stdout == 'a = "codex"  # keep this\n[t]\n# b = "claude"\n'

    def test_an_invalid_answer_is_asked_again(self, tmp_path: Path) -> None:
        scratch = settled(tmp_path)

        result = run_setup(scratch, "maybe\n2\n")

        assert result.stdout.count(cues()[1]) == 2
        written = (scratch.root / ".providers.toml").read_text()
        assert_codex_split(PROVIDERS_EXAMPLE.read_text(), written)

    def test_no_writes_nothing_and_counts_as_declined(self, tmp_path: Path) -> None:
        scratch = settled(tmp_path)
        before = snapshot(scratch.root)

        result = run_setup(scratch, "4\nn\n")

        assert result.returncode == 0
        assert snapshot(scratch.root) == before
        assert ".providers.toml" in result.stdout.split(cues()[1], 1)[1]

    def test_a_providers_file_already_there_is_not_asked_about_and_is_named_as_kept(
        self, tmp_path: Path
    ) -> None:
        scratch = settled(tmp_path)
        (scratch.root / ".providers.toml").write_bytes(b'[steps]\nroute = "codex"\n')

        result = run_setup(scratch, "1\n")

        assert result.stdout.count(cues()[1]) == 0
        assert (scratch.root / ".providers.toml").read_bytes() == b'[steps]\nroute = "codex"\n'
        assert ".providers.toml" in after_report(result.stdout)

    def test_the_write_refuses_a_file_that_already_exists(self, tmp_path: Path) -> None:
        target = tmp_path / ".providers.toml"
        target.write_bytes(b"mine\n")

        result = sourced('setup_write_file "$2" "new text"; echo "status=$?"', str(target))

        assert result.stdout.strip() == "status=1"
        assert target.read_bytes() == b"mine\n"

    def test_a_refused_write_is_a_failed_change(self, tmp_path: Path) -> None:
        clone = tmp_path / "clone"
        (clone / "onboarding").mkdir(parents=True)
        shutil.copy(PROVIDERS_EXAMPLE, clone / ".providers.toml.example")
        # The question stands for the moment between the check and the write: the file appears in it.
        body = (
            f'SETUP_ROOT={shlex.quote(str(clone))}\n'
            f'setup_ask_choice() {{ printf "theirs\\n" > "$SETUP_ROOT/.providers.toml"; setup_choice=2; }}\n'
            'setup_providers_file; echo "status=$? stopped=$SETUP_STOPPED"; '
            'printf "%s" "$SETUP_STOP_NEXT"'
        )
        failed_change = sourced('_setup_stop_failed x; printf "%s" "$SETUP_STOP_NEXT"').stdout

        result = sourced(body)

        assert result.stdout.splitlines()[-2:] == ["status=1 stopped=1", failed_change]
        assert (clone / ".providers.toml").read_text() == "theirs\n"

    def test_the_providers_question_comes_after_the_required_tools(self, tmp_path: Path) -> None:
        scratch = settled(tmp_path, omit=("uv",))
        make_brew(scratch, installs={"uv": ("uv", floor_of("uv"))})

        result = run_setup(scratch, "y\n2\n")

        yes_no, choice = cues()
        assert result.stdout.index(yes_no) < result.stdout.index(choice)
        assert (scratch.root / ".providers.toml").exists()


def make_git(scratch: Scratch, *, get_value: str | None = None, set_fails: bool = False) -> None:
    """A `git` stub whose `-C <root> config --get core.hooksPath` reads the first line of
    `<root>/.git/config` (or answers `get_value`, as a global setting would), and whose
    `-C <root> config --local core.hooksPath V` writes V there, or with `set_fails` exits 1."""
    get = f"echo {shlex.quote(get_value)}; exit 0" if get_value else (
        'if [ -f "$2/.git/config" ]; then IFS= read -r value < "$2/.git/config"; '
        '[ -n "$value" ] && echo "$value" && exit 0; fi; exit 1'
    )
    write = "exit 1" if set_fails else 'echo "$6" > "$2/.git/config"; exit 0'
    extra = (
        'if [ "$1" = "-C" ] && [ "$3" = "config" ]; then\n'
        f'  if [ "$4" = "--get" ]; then {get}; fi\n'
        f'  if [ "$4" = "--local" ]; then {write}; fi\n'
        "fi"
    )
    make_stub(scratch, "git", version=floor_of("git"), extra=extra)


def without_root(text: str, scratch: Scratch) -> str:
    """`text` less the clone's path, which holds the test's name and so may hold a word under test."""
    return text.replace(str(scratch.root.resolve()), "").replace(str(scratch.root), "")


class TestCommitHooks:
    """The commit-hooks question (CP-954, CP-955)."""

    @staticmethod
    def ready(tmp_path: Path, **kwargs: object) -> Scratch:
        """A settled clone with a providers file, so the hooks question is the first one asked."""
        scratch = settled(tmp_path)
        (scratch.root / ".providers.toml").write_text('[steps]\nroute = "claude"\n')
        make_git(scratch, **kwargs)  # type: ignore[arg-type]
        return scratch

    def test_unset_with_no_own_hooks_asks_and_a_yes_sets_the_clones_hooks_path(
        self, tmp_path: Path
    ) -> None:
        scratch = self.ready(tmp_path)

        result = run_setup(scratch, "y\n")

        root = str(scratch.root.resolve())
        assert result.returncode == 0
        assert any(
            entry.endswith(f"config --local core.hooksPath {root}/core/githooks")
            for entry in log_lines(scratch, "git")
        )
        written = (scratch.root / ".git" / "config").read_text().strip()
        assert os.path.realpath(written) == f"{root}/core/githooks"

    def test_a_no_leaves_the_git_settings_unchanged_and_counts_as_declined(
        self, tmp_path: Path
    ) -> None:
        scratch = self.ready(tmp_path)
        before = snapshot(scratch.root)

        result = run_setup(scratch, "n\n")

        assert result.returncode == 0
        assert snapshot(scratch.root) == before
        assert not any("--local" in entry for entry in log_lines(scratch, "git"))
        assert "hooks" in without_root(result.stdout.split(cues()[0], 1)[1], scratch)

    def test_a_setting_already_set_is_not_asked_about_and_is_named_as_kept(
        self, tmp_path: Path
    ) -> None:
        local = self.ready(tmp_path / "local")
        (local.root / ".git" / "config").write_text("/somewhere/hooks\n")
        global_ = self.ready(tmp_path / "global", get_value="/global/hooks")

        for scratch in (local, global_):
            before = snapshot(scratch.root)

            result = run_setup(scratch, "y\n")

            assert question_count(result.stdout) == 0
            assert snapshot(scratch.root) == before
            assert "hooks" in without_root(after_report(result.stdout), scratch)

    def test_the_clones_own_hooks_are_kept_and_the_words_say_why(self, tmp_path: Path) -> None:
        scratch = self.ready(tmp_path)
        (scratch.root / ".git" / "hooks").mkdir()
        (scratch.root / ".git" / "hooks" / "pre-commit").write_text("#!/bin/sh\n")

        result = run_setup(scratch, "y\n")

        assert question_count(result.stdout) == 0
        assert not (scratch.root / ".git" / "config").exists()
        assert "hooks" in without_root(after_report(result.stdout), scratch)

    def test_a_sample_hook_is_not_a_hook_of_the_clones_own(self, tmp_path: Path) -> None:
        scratch = self.ready(tmp_path)
        (scratch.root / ".git" / "hooks").mkdir()
        (scratch.root / ".git" / "hooks" / "pre-commit.sample").write_text("#!/bin/sh\n")

        result = run_setup(scratch, "n\n")

        assert result.stdout.count(cues()[0]) == 1

    def test_a_clone_whose_git_is_a_file_is_not_asked_and_the_hooks_are_named_as_not_asked_about(
        self, tmp_path: Path
    ) -> None:
        scratch = self.ready(tmp_path)
        (scratch.root / ".git").rmdir()
        (scratch.root / ".git").write_text("gitdir: /elsewhere/.git/worktrees/clone\n")

        result = run_setup(scratch, "y\n")

        assert question_count(result.stdout) == 0
        assert not any("--local" in entry for entry in log_lines(scratch, "git"))
        assert "hooks" in without_root(after_report(result.stdout), scratch)

    def test_a_switch_that_fails_stops_the_run_before_any_later_step(self, tmp_path):
        scratch = fresh_clone(tmp_path)
        (scratch.root / ".providers.toml").write_text('[steps]\nroute = "claude"\n')
        make_git(scratch, set_fails=True)
        before = snapshot(scratch.root, scratch.home)

        # Yes to the hooks, then a yes for each later question, so a run that went on would ask them
        # and make their changes: the journey server for this clone only, in both agents, and the
        # telemetry package. The shell's own trace shows whether a later stage started at all.
        result = run_setup(scratch, "y\n1\n3\ny\n", extra_env={"SHELLOPTS": "xtrace", "PS4": "+ "})

        trace = result.stderr.splitlines()
        stop = next(n for n, line in enumerate(trace) if line.startswith("+ _setup_stop_failed"))
        assert result.returncode == 1
        assert HOOKS_SWITCH_FAILED in result.stdout.splitlines()
        assert any("config --local core.hooksPath" in entry for entry in log_lines(scratch, "git"))
        assert not [line for line in trace[stop:] if re.match(STAGE_START, line)]
        assert question_count(result.stdout) == 1
        assert block(result.stdout, "Changed by this run:") == ""
        assert not [call for agent in ("claude", "codex") for call in calls(scratch, agent)
                    if call.startswith("mcp add")]
        assert calls(scratch, "uv") == []
        assert snapshot(scratch.root, scratch.home) == before

    def test_the_hooks_question_comes_after_the_providers_question(self, tmp_path: Path) -> None:
        scratch = self.ready(tmp_path)
        (scratch.root / ".providers.toml").unlink()

        result = run_setup(scratch, "3\ny\n")

        yes_no, choice = cues()
        assert result.stdout.index(choice) < result.stdout.index(yes_no)
        assert (scratch.root / ".git" / "config").exists()


def project_world(
    tmp_path: Path,
    *,
    nfdr: str | None,
    product_path: str = "products/alpha",
    project: str = "alpha",
    behave: str = "none",
) -> Path:
    """A clone root holding one project card, and, when `nfdr` is given, that project's nfdr."""
    root = tmp_path / "clone"
    card = root / "system" / "projects" / project / "project.md"
    card.parent.mkdir(parents=True)
    card.write_text(f"# Card\n\n**Product path:** {product_path}   <!-- where -->\n**Behave:** {behave}\n")
    if nfdr is not None:
        record = root / product_path / "docs" / "nfdr.md"
        record.parent.mkdir(parents=True)
        record.write_text(nfdr)
    return root


def checks_run(root: Path, project: str = "alpha") -> str:
    """Where the project's checks run, as the reader names it: podman, tart, neither or unknown."""
    result = sourced(f'setup_checks_run {shlex.quote(str(root))} {shlex.quote(project)}; echo "$setup_checks"')
    assert (result.returncode, result.stderr) == (0, ""), result.stderr
    return result.stdout.strip()


def section_eight(body: str, *, heading: str = "## 8. Environment") -> str:
    return f"# Non-functional design\n\n## 7. Seven\n\ntext\n\n{heading}\n\n{body}\n\n## 9. Nine\n\ntext\n"


class TestChecksReader:
    """Which of Podman, Tart or neither a project's checks need, and the card reader (CP-947, CP-948)."""

    def test_container_means_podman(self, tmp_path: Path) -> None:
        root = project_world(tmp_path, nfdr=section_eight("The gate runs in `environment: container`."))

        assert checks_run(root) == "podman"

    def test_macos_guest_means_tart(self, tmp_path: Path) -> None:
        root = project_world(tmp_path, nfdr=section_eight("`environment: macos-guest`"))

        assert checks_run(root) == "tart"

    @pytest.mark.parametrize("value", ["owners-mac", "neither"])
    def test_owners_mac_and_neither_mean_neither(self, tmp_path: Path, value: str) -> None:
        root = project_world(tmp_path, nfdr=section_eight(f"`environment: {value}`"))

        assert checks_run(root) == "neither"

    def test_no_nfdr_file_means_cannot_tell(self, tmp_path: Path) -> None:
        assert checks_run(project_world(tmp_path, nfdr=None)) == "unknown"

    def test_an_absolute_product_path_means_cannot_tell(self, tmp_path: Path) -> None:
        elsewhere = tmp_path / "elsewhere"
        (elsewhere / "docs").mkdir(parents=True)
        (elsewhere / "docs" / "nfdr.md").write_text(section_eight("`environment: container`"))
        root = project_world(tmp_path, nfdr=None, product_path=str(elsewhere))

        assert checks_run(root) == "unknown"

    def test_a_section_with_no_span_means_cannot_tell(self, tmp_path: Path) -> None:
        root = project_world(tmp_path, nfdr=section_eight("Nothing is written down here."))

        assert checks_run(root) == "unknown"

    def test_two_different_values_mean_cannot_tell(self, tmp_path: Path) -> None:
        root = project_world(
            tmp_path, nfdr=section_eight("`environment: container` and `environment: macos-guest`"))

        assert checks_run(root) == "unknown"

    def test_the_same_value_twice_is_one_value(self, tmp_path: Path) -> None:
        root = project_world(
            tmp_path, nfdr=section_eight("`environment: container`\n\nagain `environment: container`"))

        assert checks_run(root) == "podman"

    def test_an_unknown_value_means_cannot_tell(self, tmp_path: Path) -> None:
        root = project_world(tmp_path, nfdr=section_eight("`environment: wsl`"))

        assert checks_run(root) == "unknown"

    @pytest.mark.parametrize("fence", ["```", "~~~"])
    def test_a_span_inside_a_fenced_block_is_skipped(self, tmp_path: Path, fence: str) -> None:
        root = project_world(
            tmp_path, nfdr=section_eight(f"{fence}\n`environment: container`\n{fence}"))

        assert checks_run(root) == "unknown"

    def test_a_span_under_another_section_is_not_read(self, tmp_path: Path) -> None:
        elsewhere = (
            "## 7. Seven\n\n`environment: container`\n\n## 8. Eight\n\nnothing\n\n"
            "## 9. Nine\n\n`environment: container`\n"
        )
        assert checks_run(project_world(tmp_path / "other", nfdr=elsewhere)) == "unknown"
        deeper = "## 8. Eight\n\n### 8.1 Detail\n\n`environment: macos-guest`\n\n## 9. Nine\n"
        assert checks_run(project_world(tmp_path / "deeper", nfdr=deeper)) == "tart"
        same_level = "## 8. Eight\n\nnothing\n\n## Appendix\n\n`environment: container`\n"
        assert checks_run(project_world(tmp_path / "same", nfdr=same_level)) == "unknown"
        higher = "## 8. Eight\n\nnothing\n\n# Part two\n\n`environment: container`\n"
        assert checks_run(project_world(tmp_path / "higher", nfdr=higher)) == "unknown"

    @pytest.mark.parametrize("heading", ["### 8. Environment", "# 8 Environment", "## 8. Environment"])
    def test_the_section_is_found_at_any_heading_level(self, tmp_path: Path, heading: str) -> None:
        nfdr = f"{heading}\n\n`environment: container`\n"

        assert checks_run(project_world(tmp_path, nfdr=nfdr)) == "podman"

    def test_a_card_value_is_cut_at_the_comment_and_trimmed(self, tmp_path: Path) -> None:
        card = tmp_path / "project.md"
        card.write_text(
            "**Behave:**  behave   <!-- x -->\n**Behave:** other\n**Type:** software\n")
        none_card = tmp_path / "none.md"
        none_card.write_text("**Behave:** none \u2014 a reason\n")

        def value(path: Path, field: str) -> str:
            result = sourced(
                f'setup_card_value {shlex.quote(str(path))} {shlex.quote(field)} && echo "[$setup_value]"')
            return result.stdout.strip()

        assert value(card, "**Behave:**") == "[behave]"
        assert value(none_card, "**Behave:**") == "[none \u2014 a reason]"
        assert value(card, "**Type:**") == "[software]"
        assert value(card, "**Missing:**") == ""

    def test_a_project_is_named_by_its_folder(self, tmp_path: Path) -> None:
        root = tmp_path / "clone"
        projects = root / "system" / "projects"
        for name in ("alpha", "beta"):
            (projects / name).mkdir(parents=True)
            (projects / name / "project.md").write_text("# Card\n")
        (projects / "no-card").mkdir()
        (projects / "dir-card" / "project.md").mkdir(parents=True)
        locked = projects / "locked"
        locked.mkdir()
        (locked / "project.md").write_text("# Card\n")
        (locked / "project.md").chmod(0)
        readable = os.access(locked / "project.md", os.R_OK)  # a superuser reads it whatever its mode
        try:
            result = sourced(
                f'setup_projects {shlex.quote(str(root))}; printf "%s\\n" "${{setup_project_names[@]}}"')
        finally:
            (locked / "project.md").chmod(0o644)

        names = result.stdout.split()
        assert result.returncode == 0
        assert names[:2] == ["alpha", "beta"]
        assert "no-card" not in names and "dir-card" not in names
        assert ("locked" in names) == readable


def quiet(scratch: Scratch) -> Scratch:
    """The clone's own settings answered, so the first question a run asks comes from a later stage:
    a providers file is there and the commit-hooks setting is set."""
    (scratch.root / ".providers.toml").write_text('[steps]\nroute = "claude"\n')
    make_git(scratch, get_value="/hooks")
    return scratch


def no_brew_clone(tmp_path: Path, *omit: str) -> Scratch:
    """A clone with every tool but `omit` present and no Homebrew, whose journey server is registered and
    whose telemetry package is installed, and whose own settings are answered."""
    scratch = TestHomebrew.without_brew(tmp_path, *omit)
    make_agents(scratch, registered=("claude", "codex"))
    (scratch.home / ".kensaiapp/venv/lib/python3.14/site-packages/ka_telemetry-0.3.0.dist-info").mkdir(
        parents=True)
    return quiet(scratch)


def add_project(
    scratch: Scratch,
    name: str,
    *,
    environment: str | None = None,
    behave: str = "none",
    product_path: str | None = None,
    behave_folder: bool = False,
) -> None:
    """A project card, and its nfdr when `environment` is given (`None` writes no nfdr file)."""
    path = product_path or f"products/{name}"
    write_card(scratch, name, f"# Card\n\n**Product path:** {path}\n**Behave:** {behave}\n")
    if environment is not None:
        record = scratch.root / path / "docs" / "nfdr.md"
        record.parent.mkdir(parents=True, exist_ok=True)
        record.write_text(f"## 8. Environment\n\n`environment: {environment}`\n")
    if behave_folder:
        (scratch.root / path / ".behave").mkdir(parents=True, exist_ok=True)


def product_clone(tmp_path: Path, *omit: str, versions: dict[str, str] | None = None) -> Scratch:
    """A settled clone with its own settings answered and every tool but `omit` present."""
    scratch = settled(tmp_path, omit=omit, versions=versions)
    return quiet(scratch)


def brew_installing(scratch: Scratch, *labels: str) -> None:
    """A `brew` that puts the stub of each label, at its floor, on the stub PATH when asked to install
    it; Tart installs under its full name."""
    names = {"tart": "cirruslabs/cli/tart", "claude": "claude-code"}
    make_brew(scratch, installs={names.get(label, label): (label, floor_of(label)) for label in labels})


class TestProductTools:
    """The tools the product needs (CP-947 to CP-949, CP-959). Every required tool is present, `brew`
    is on the stub PATH, and the clone's own settings are answered, so the first question is the stage's."""

    def test_a_container_project_gets_one_podman_question_naming_it_and_no_tart_question(
        self, tmp_path: Path
    ) -> None:
        scratch = product_clone(tmp_path, "podman")
        add_project(scratch, "alpha", environment="container")

        result = run_setup(scratch, "n\n")

        text = after_report(result.stdout)
        assert question_count(text) == 1
        assert "alpha" in text.split(cues()[0])[0]
        assert "Podman" in text.split(cues()[0])[0]
        assert "Tart" not in text.split(cues()[0])[0]

    def test_a_macos_guest_project_gets_a_tart_question(self, tmp_path: Path) -> None:
        scratch = product_clone(tmp_path, "tart")
        add_project(scratch, "alpha", environment="macos-guest")

        result = run_setup(scratch, "n\n")

        text = after_report(result.stdout)
        assert question_count(text) == 1
        assert "Tart" in text.split(cues()[0])[0]
        assert "Podman" not in text.split(cues()[0])[0]

    def test_a_project_whose_checks_run_in_neither_is_asked_about_neither(self, tmp_path: Path) -> None:
        scratch = product_clone(tmp_path, "podman", "tart")
        add_project(scratch, "alpha", environment="neither")
        add_project(scratch, "beta", environment="owners-mac")

        result = run_setup(scratch, "y\ny\n")

        text = after_report(result.stdout)
        assert result.returncode == 0
        assert question_count(text) == 0
        assert "Podman" in text and "Tart" in text
        assert log_lines(scratch, "brew") == []

    def test_a_behave_card_with_its_folder_and_the_browser_missing_asks_once_naming_the_project(
        self, tmp_path: Path
    ) -> None:
        scratch = product_clone(tmp_path)
        add_project(scratch, "alpha", behave="behave", environment="neither", behave_folder=True)
        make_stub(
            scratch, "uv", version=floor_of("uv"),
            extra=f'/bin/mkdir -p {shlex.quote(str(scratch.browsers))}/chromium_headless_shell-1',
        )

        result = run_setup(scratch, "y\n")

        text = after_report(result.stdout)
        assert question_count(text) == 1 and "alpha" in text
        calls = log_lines(scratch, "uv")
        assert "run --locked playwright install chromium" in calls
        folder = scratch.root / "products" / "alpha" / ".behave"
        ran_in = log_lines_of(scratch, "uv.cwd")[calls.index("run --locked playwright install chromium")]
        assert os.path.realpath(ran_in) == os.path.realpath(folder)
        assert log_lines(scratch, "brew") == []
        assert result.returncode == 0

    def test_a_behave_card_without_its_folder_is_not_asked_and_the_closing_words_say_the_install_waits(
        self, tmp_path: Path
    ) -> None:
        scratch = product_clone(tmp_path)
        add_project(scratch, "alpha", behave="behave", environment="neither")

        result = run_setup(scratch, "y\n")

        text = after_report(result.stdout)
        assert question_count(text) == 0
        assert "Chromium" in text and "alpha" in text
        assert "run --locked playwright install chromium" not in log_lines(scratch, "uv")

    def test_the_browser_is_asked_about_only_when_the_doctor_gave_it_a_line_that_reads_missing(
        self, tmp_path: Path
    ) -> None:
        present = product_clone(tmp_path / "present")
        add_project(present, "alpha", behave="behave", environment="neither", behave_folder=True)
        (present.browsers / "chromium_headless_shell-1").mkdir()
        absent = product_clone(tmp_path / "absent")
        add_project(absent, "alpha", behave="none", environment="neither", behave_folder=True)

        assert question_count(after_report(run_setup(present, "y\n").stdout)) == 0
        assert question_count(after_report(run_setup(absent, "y\n").stdout)) == 0
        assert "Chromium" not in after_report(run_setup(absent, "y\n").stdout)

    def test_a_yes_to_podman_runs_brew_install_podman_and_tart_uses_its_full_name(
        self, tmp_path: Path
    ) -> None:
        scratch = product_clone(tmp_path, "podman", "tart")
        brew_installing(scratch, "podman", "tart")
        add_project(scratch, "alpha", environment="container")
        add_project(scratch, "beta", environment="macos-guest")

        result = run_setup(scratch, "y\ny\n")

        assert log_lines(scratch, "brew") == ["install podman", "install cirruslabs/cli/tart"]
        assert result.returncode == 0

    def test_podman_too_old_for_a_container_project_asks_to_upgrade_naming_both_versions(
        self, tmp_path: Path
    ) -> None:
        old = below(floor_of("podman"))
        scratch = product_clone(tmp_path, versions={"podman": old})
        add_project(scratch, "alpha", environment="container")

        result = run_setup(scratch, "n\n")

        text = after_report(result.stdout).split(cues()[0])[0]
        assert old in text and floor_of("podman") in text and "Podman" in text

    def test_a_podman_that_is_present_is_not_asked_about(self, tmp_path: Path) -> None:
        scratch = product_clone(tmp_path)
        add_project(scratch, "alpha", environment="container")

        result = run_setup(scratch, "y\n")

        assert question_count(after_report(result.stdout)) == 0

    def test_no_project_tells_that_podman_and_tart_may_be_needed_and_asks_for_neither(
        self, tmp_path: Path
    ) -> None:
        scratch = product_clone(tmp_path, "podman", "tart")

        result = run_setup(scratch, "y\ny\n")

        text = after_report(result.stdout)
        assert question_count(text) == 0
        assert text.count("Podman") >= 2 and text.count("Tart") >= 2
        assert result.returncode == 0

    @pytest.mark.parametrize("how", ["no-nfdr", "absolute", "outside-the-four"])
    def test_a_project_with_no_recorded_fact_is_told_cannot_tell_naming_the_project(
        self, tmp_path: Path, how: str
    ) -> None:
        scratch = product_clone(tmp_path, "podman", "tart")
        if how == "no-nfdr":
            add_project(scratch, "alpha")
        elif how == "absolute":
            elsewhere = tmp_path / "elsewhere"
            (elsewhere / "docs").mkdir(parents=True)
            (elsewhere / "docs" / "nfdr.md").write_text("## 8. E\n\n`environment: container`\n")
            add_project(scratch, "alpha", product_path=str(elsewhere))
        else:
            add_project(scratch, "alpha", environment="wsl")

        result = run_setup(scratch, "y\ny\n")

        text = after_report(result.stdout)
        assert question_count(text) == 0
        assert "alpha" in text and "Podman" in text and "Tart" in text
        assert log_lines(scratch, "brew") == []

    def test_a_product_group_tool_the_doctor_gains_is_not_asked_about_and_is_named(
        self, tmp_path: Path
    ) -> None:
        scratch = product_clone(tmp_path)
        edit_doctor(scratch, '  "product chromium none"', '  "product chromium none"\n  "product widget 1.0.0"')
        add_project(scratch, "alpha", environment="container")

        result = run_setup(scratch, "y\ny\n")

        text = after_report(result.stdout)
        assert question_count(text) == 0
        assert "widget" in text
        assert log_lines(scratch, "brew") == []

    def test_declining_a_product_tool_is_declined_and_the_run_goes_on(self, tmp_path: Path) -> None:
        scratch = product_clone(tmp_path, "podman", "tart")
        add_project(scratch, "alpha", environment="container")
        add_project(scratch, "beta", environment="macos-guest")

        result = run_setup(scratch, "n\nn\n")

        text = after_report(result.stdout)
        assert question_count(text) == 2
        assert result.returncode == 0
        assert log_lines(scratch, "brew") == []
        declined = text.split("You said no to:")[1]
        assert "Podman" in declined and "Tart" in declined

    def test_with_homebrew_missing_a_no_to_homebrew_leaves_the_tool_uninstalled_and_goes_on(
        self, tmp_path: Path
    ) -> None:
        scratch = no_brew_clone(tmp_path, "podman", "tart")
        make_curl(scratch, make_installer(scratch))
        add_project(scratch, "alpha", environment="container")
        add_project(scratch, "beta", environment="macos-guest")

        result = run_setup(scratch, "y\nn\nn\n")

        text = after_report(result.stdout)
        assert question_count(text) == 3
        assert log_lines(scratch, "curl") == []
        assert not (scratch.bin / "podman").exists()
        assert result.returncode == 0
        assert "Podman" in text.split("You said no to:")[1]

    def test_on_an_intel_mac_with_no_homebrew_no_homebrew_tool_is_offered(self, tmp_path: Path) -> None:
        scratch = no_brew_clone(tmp_path, "podman")
        add_project(scratch, "alpha", environment="container")

        result = run_setup(scratch, "y\ny\n", hosttype="x86_64")

        text = after_report(result.stdout)
        assert question_count(text) == 0
        assert "Podman" in text
        assert result.returncode == 0


NODE_PURPOSE = (
    "Node is missing. It is needed to run kensaiapp's tests and any JavaScript or TypeScript "
    "product's tests."
)


class TestScanners:
    """The optional tools of the doctor's list, offered one at a time (CP-950, CP-959). Every required
    tool is present, `brew` is on the stub PATH, no project needs a product tool, and the clone's own
    settings are answered."""

    def test_each_missing_scanner_is_its_own_question_in_inventory_order(self, tmp_path: Path) -> None:
        scratch = product_clone(tmp_path, "semgrep", "gitleaks")

        result = run_setup(scratch, "n\nn\n")

        text = after_report(result.stdout)
        assert question_count(text) == 2
        first, second = text.split(cues()[0])[:2]
        assert "semgrep" in first and "gitleaks" not in first
        assert "gitleaks" in second
        assert "osv-scanner" not in text

    def test_a_yes_installs_the_scanner_with_brew_by_its_label(self, tmp_path: Path) -> None:
        scratch = product_clone(tmp_path, "semgrep")
        brew_installing(scratch, "semgrep")

        result = run_setup(scratch, "y\n")

        assert log_lines(scratch, "brew") == ["install semgrep"]
        assert (scratch.bin / "semgrep").exists()
        assert result.returncode == 0

    def test_a_present_scanner_is_never_offered(self, tmp_path: Path) -> None:
        result = run_setup(product_clone(tmp_path), "y\ny\ny\n")

        assert question_count(after_report(result.stdout)) == 0

    def test_a_too_old_scanner_is_not_asked_and_is_named_with_why(self, tmp_path: Path) -> None:
        old = below(floor_of("gitleaks"))
        scratch = product_clone(tmp_path, versions={"gitleaks": old})

        result = run_setup(scratch, "y\n")

        text = after_report(result.stdout)
        assert question_count(text) == 0
        assert "gitleaks" in text and old in text and floor_of("gitleaks") in text
        assert log_lines(scratch, "brew") == []

    def test_a_no_to_every_scanner_finishes_the_setup_declined_with_exit_0(self, tmp_path: Path) -> None:
        scratch = product_clone(tmp_path, "osv-scanner", "semgrep", "gitleaks")

        result = run_setup(scratch, "n\nn\nn\n")

        text = after_report(result.stdout)
        assert result.returncode == 0
        assert question_count(text) == 3
        declined = text.split("You said no to:")[1]
        assert all(name in declined for name in ("osv-scanner", "semgrep", "gitleaks"))
        assert log_lines(scratch, "brew") == []

    def test_a_missing_node_is_asked_after_the_scanners_with_what_it_is_for(
        self, tmp_path: Path
    ) -> None:
        scratch = product_clone(tmp_path, "gitleaks", "node")

        result = run_setup(scratch, "n\nn\n")

        text = after_report(result.stdout)
        assert question_count(text) == 2
        first, second = text.split(cues()[0])[:2]
        assert "gitleaks" in first and "Node" not in first
        assert second.rstrip().endswith("Install Node with Homebrew?")
        before_question = second.split("Install Node with Homebrew?")[0]
        assert NODE_PURPOSE in before_question.splitlines()
        assert "The setup is complete without it." in before_question.splitlines()
        assert "journey" not in (first + second).lower()

    def test_a_present_node_is_never_asked_about(self, tmp_path: Path) -> None:
        result = run_setup(product_clone(tmp_path), "y\ny\n")

        text = after_report(result.stdout)
        assert question_count(text) == 0
        assert "Node" not in text

    @pytest.mark.parametrize("version", ["22.7.0", "24.0.0"])
    def test_a_yes_installs_node_with_brew_install_node(self, tmp_path, version):
        scratch = product_clone(tmp_path, "node")
        make_brew(scratch, installs={"node": ("node", version)})

        result = run_setup(scratch, "y\n")

        changed = block(after_report(result.stdout), "Changed by this run:").splitlines()
        assert log_lines(scratch, "brew") == ["install node"]
        assert "- Installed Node" in changed
        assert result.returncode == 0

    @pytest.mark.parametrize("version", [None, "22.6.0"], ids=["missing", "too-old"])
    def test_node_is_not_reported_installed_until_it_meets_the_minimum(self, tmp_path, version):
        scratch = product_clone(tmp_path, "node")
        installs = {} if version is None else {"node": ("node", version)}
        make_brew(scratch, installs=installs)

        result = run_setup(scratch, "y\n")

        text = after_report(result.stdout)
        assert log_lines(scratch, "brew") == ["install node"]
        assert "- Installed Node" not in text.splitlines()
        assert result.returncode == 1
        assert "Node" in text
        assert result.stdout.splitlines()[-1].startswith("Next:")

    def test_a_no_to_node_finishes_the_setup_with_exit_0(self, tmp_path: Path) -> None:
        scratch = journey_clone(tmp_path, "node")

        # Node: no; the journey server, with both agent commands present: the third choice, no
        result = run_setup(scratch, "n\n3\n")

        text = after_report(result.stdout)
        assert question_count(text) == 2
        after_node = text.split("Install Node with Homebrew?")[1]
        assert "journey" in after_node.split("You said no to:")[0].lower()
        assert "- Node" in block(text, "You said no to:").splitlines()
        assert log_lines(scratch, "brew") == []
        assert result.returncode == 0

    def test_a_too_old_node_is_not_asked_and_is_named_with_brew_upgrade_node(
        self, tmp_path: Path
    ) -> None:
        old = below(floor_of("node"))
        scratch = product_clone(tmp_path, versions={"node": old})

        result = run_setup(scratch, "y\n")

        text = after_report(result.stdout)
        assert question_count(text) == 0
        assert (
            f"- Node {old}, older than 22.7.0: the script offers only optional tools that are "
            "missing. To upgrade it: brew upgrade node"
        ) in block(text, "Not asked about:").splitlines()
        assert log_lines(scratch, "brew") == []
        assert result.returncode == 0

    def test_no_output_line_names_a_notifier(self, tmp_path: Path) -> None:
        for number, answers in enumerate(("n\nn\nn\n", "y\ny\ny\n", "")):
            scratch = product_clone(tmp_path / str(number), "osv-scanner", "semgrep", "gitleaks")
            brew_installing(scratch, "osv-scanner", "semgrep", "gitleaks")

            result = run_setup(scratch, answers)

            assert "notif" not in (result.stdout + result.stderr).lower()

    def test_yes_to_semgrep_with_homebrew_missing_and_no_to_homebrew_goes_on_to_the_next_question(
        self, tmp_path: Path
    ) -> None:
        scratch = no_brew_clone(tmp_path, "semgrep", "gitleaks")
        make_curl(scratch, make_installer(scratch))

        result = run_setup(scratch, "y\nn\nn\n")

        text = after_report(result.stdout)
        assert question_count(text) == 3
        assert log_lines(scratch, "curl") == []
        assert not (scratch.bin / "semgrep").exists()
        assert text.index("gitleaks") > text.index("Homebrew")
        assert result.returncode == 0

    def test_homebrew_said_no_to_for_two_tools_is_named_once_among_the_parts_declined(
        self, tmp_path: Path
    ) -> None:
        # The declined ending names each part declined (CP-960); Homebrew is one part, however often
        # the run asked about it.
        scratch = no_brew_clone(tmp_path, "semgrep", "gitleaks")
        make_curl(scratch, make_installer(scratch))

        result = run_setup(scratch, "y\nn\ny\nn\n")

        declined = block(after_report(result.stdout), "You said no to:").splitlines()
        assert declined.count("- Homebrew") == 1, declined
        assert "- semgrep" in declined and "- gitleaks" in declined
        assert log_lines(scratch, "curl") == []
        assert result.returncode == 0

    def test_on_an_intel_mac_with_no_homebrew_no_scanner_is_offered_and_each_is_named(
        self, tmp_path: Path
    ) -> None:
        scratch = no_brew_clone(tmp_path, "osv-scanner", "semgrep", "gitleaks")

        result = run_setup(scratch, "y\ny\ny\n", hosttype="x86_64")

        text = after_report(result.stdout)
        assert question_count(text) == 0
        assert all(name in text for name in ("osv-scanner", "semgrep", "gitleaks"))
        assert result.returncode == 0


def make_agents(
    scratch: Scratch,
    *,
    present: tuple[str, ...] = ("claude", "codex"),
    registered: tuple[str, ...] = (),
    failing: tuple[str, ...] = (),
) -> None:
    """The `claude` and `codex` stubs, or none of an agent not in `present`. `mcp get` answers from a
    marker file a prior `mcp add` wrote (made at the start for an agent in `registered`); `mcp add` of an
    agent in `failing` exits 1."""
    for agent in ("claude", "codex"):
        if agent not in present:
            (scratch.bin / agent).unlink(missing_ok=True)
            continue
        marker = shlex.quote(str(scratch.logs / f"{agent}.marker"))
        if agent in registered:
            (scratch.logs / f"{agent}.marker").write_text("registered\n")
        add = "exit 1" if agent in failing else f"echo added > {marker}; exit 0"
        extra = (
            f'if [ "$1" = mcp ] && [ "$2" = get ]; then [ -f {marker} ] && exit 0; exit 1; fi\n'
            f'if [ "$1" = mcp ] && [ "$2" = add ]; then {add}; fi'
        )
        make_stub(scratch, agent, version=floor_of(agent), extra=extra)


def journey_clone(tmp_path: Path, *omit: str, **agents: tuple[str, ...]) -> Scratch:
    """A clone with every tool but `omit` present, its own settings answered, and the agent stubs of
    `make_agents(**agents)`: so the journey-server question is the last one asked."""
    scratch = product_clone(tmp_path, *omit)
    make_agents(scratch, **agents)
    return scratch


def add_line(scratch: Scratch, *, every_session: bool, agent: str = "claude") -> str:
    """The argv of an `mcp add` the way the script runs it for the journey server."""
    root = os.path.realpath(scratch.root)
    if not every_session:
        return "mcp add kensaiapp -- core/tools/locked_python.sh core/mcp/kensaiapp_server.py"
    scope = "--scope user " if agent == "claude" else ""
    return (
        f"mcp add {scope}kensaiapp -- {root}/core/tools/locked_python.sh {root}/core/mcp/kensaiapp_server.py"
    )


class TestJourneyServer:
    """The journey-server offer, after the optional tools (CP-951, CP-955, CP-963)."""

    def test_only_claude_code_present_yes_every_session_runs_the_user_scope_add_and_offers_no_codex(
        self, tmp_path: Path
    ) -> None:
        scratch = journey_clone(tmp_path, "codex", present=("claude",))

        result = run_setup(scratch, "2\n")

        assert add_line(scratch, every_session=True) in log_lines(scratch, "claude")
        # The server's own description names both agents; no choice and no question offers Codex.
        offered = [
            line for line in after_report(result.stdout).splitlines()
            if re.match(r"\d\)", line) or line.endswith("?")
        ]
        assert offered and not any("Codex" in line for line in offered)
        assert question_count(after_report(result.stdout)) == 1
        assert result.returncode == 0

    def test_this_clone_runs_the_relative_add_at_the_clone_root(self, tmp_path: Path) -> None:
        scratch = journey_clone(tmp_path, "codex", present=("claude",))

        run_setup(scratch, "1\n")

        calls = log_lines(scratch, "claude")
        line = add_line(scratch, every_session=False)
        assert line in calls
        ran_in = log_lines_of(scratch, "claude.cwd")[calls.index(line)]
        assert os.path.realpath(ran_in) == os.path.realpath(scratch.root)

    def test_codex_alone_every_session_runs_codexs_absolute_add(self, tmp_path: Path) -> None:
        scratch = journey_clone(tmp_path, "claude", present=("codex",))

        result = run_setup(scratch, "2\n")

        assert add_line(scratch, every_session=True, agent="codex") in log_lines(scratch, "codex")
        assert question_count(after_report(result.stdout)) == 1

    @pytest.mark.parametrize(
        ("which", "claude_adds", "codex_adds"),
        [("3", True, True), ("1", True, False), ("2", False, True), ("4", False, False)],
    )
    def test_both_present_asks_which_and_both_runs_both(
        self, tmp_path: Path, which: str, claude_adds: bool, codex_adds: bool
    ) -> None:
        scratch = journey_clone(tmp_path)
        line = add_line(scratch, every_session=False)

        result = run_setup(scratch, f"1\n{which}\n")

        assert question_count(after_report(result.stdout)) == 2
        assert (line in log_lines(scratch, "claude")) is claude_adds
        assert (line in log_lines(scratch, "codex")) is codex_adds
        assert result.returncode == 0
        declined = "You said no to:" in after_report(result.stdout)
        assert declined is (not claude_adds and not codex_adds)

    @pytest.mark.parametrize("registered", ["claude", "codex"])
    def test_a_server_registered_for_either_agent_is_not_asked_about_and_is_named_as_kept(
        self, tmp_path: Path, registered: str
    ) -> None:
        scratch = journey_clone(tmp_path, registered=(registered,))

        result = run_setup(scratch, "1\n1\n")

        text = after_report(result.stdout)
        assert question_count(text) == 0
        assert "journey server" in text.lower()
        assert not any(" add " in f" {line} " for agent in ("claude", "codex") for line in log_lines(scratch, agent))

    def test_a_no_to_the_scope_question_changes_nothing_and_is_declined(self, tmp_path: Path) -> None:
        scratch = journey_clone(tmp_path)

        result = run_setup(scratch, "3\n")

        text = after_report(result.stdout)
        assert question_count(text) == 1
        assert not any(" add " in f" {line} " for agent in ("claude", "codex") for line in log_lines(scratch, agent))
        assert "journey server" in text.split("You said no to:")[1].lower()
        assert result.returncode == 0

    def test_an_invalid_scope_answer_is_asked_again(self, tmp_path: Path) -> None:
        scratch = journey_clone(tmp_path, "codex", present=("claude",))

        result = run_setup(scratch, "maybe\n2\n")

        assert question_count(after_report(result.stdout)) == 2
        assert add_line(scratch, every_session=True) in log_lines(scratch, "claude")

    def test_a_failing_add_is_a_failed_change(self, tmp_path: Path) -> None:
        scratch = journey_clone(tmp_path, "codex", "semgrep", present=("claude",), failing=("claude",))
        brew_installing(scratch, "semgrep")

        result = run_setup(scratch, "y\n2\n")

        text = after_report(result.stdout)
        assert result.returncode == 1
        assert "semgrep" in text and log_lines(scratch, "brew") == ["install semgrep"]
        assert "journey server" in text.lower() and "Claude Code" in text
        assert "resume" in text.lower()
        assert result.stdout.splitlines()[-1].startswith("Next:")

    def test_no_agent_is_started_by_the_presence_check_or_the_add(self, tmp_path: Path) -> None:
        scratch = journey_clone(tmp_path)

        run_setup(scratch, "2\n3\n")

        for agent in ("claude", "codex"):
            calls = log_lines(scratch, agent)
            assert calls and all(
                call.startswith(("--version", "mcp get", "mcp add")) for call in calls
            ), calls


# What the `uv` stub does for the telemetry package: `uv venv <folder>` makes the interpreter file and
# the packages folder, and `uv pip install --python <python> <package>` makes the package's dist-info
# folder, so the next survey reads the package as present. Builtins and absolute paths only.
UV_VENV_STUB = (
    'if [ "$1" = venv ]; then /bin/mkdir -p "$2/bin" "$2/lib/python3.14/site-packages"; : > "$2/bin/python"; fi\n'
    'if [ "$1" = pip ] && [ "$2" = install ]; then '
    '/bin/mkdir -p "${4%/bin/python}/lib/python3.14/site-packages/ka_telemetry-0.3.0.dist-info"; fi'
)
AGENT_CALLS = ("--version", "mcp get", "mcp add")


def telemetry_clone(tmp_path: Path, *omit: str, **agents: tuple[str, ...]) -> Scratch:
    """A clone with every tool but `omit` present, its own settings answered, the journey server
    registered (unless `agents` says otherwise) and the telemetry package not installed, with a `uv`
    stub that builds a venv and installs into it: so the telemetry question is the last one asked."""
    scratch = product_clone(tmp_path, *omit)
    agents.setdefault("registered", ("claude", "codex"))
    make_agents(scratch, **agents)
    shutil.rmtree(scratch.home / ".kensaiapp")
    if "uv" not in omit:
        make_stub(scratch, "uv", version=floor_of("uv"), extra=UV_VENV_STUB)
    return scratch


def fresh_clone(tmp_path: Path, *omit: str, **agents: tuple[str, ...]) -> Scratch:
    """A clone that has had nothing done: no providers file, no hooks setting, no journey server, no
    telemetry package, and every tool but `omit` present."""
    scratch = settled(tmp_path, omit=omit)
    agents.setdefault("registered", ())
    make_agents(scratch, **agents)
    shutil.rmtree(scratch.home / ".kensaiapp")
    make_git(scratch)
    if "uv" not in omit:
        make_stub(scratch, "uv", version=floor_of("uv"), extra=UV_VENV_STUB)
    return scratch


def block(text: str, heading: str) -> str:
    """The lines after `heading` up to the next blank line, or "" when the heading is not there."""
    return text.split(heading, 1)[1].split("\n\n", 1)[0] if heading in text else ""


def calls(scratch: Scratch, label: str) -> list[str]:
    """What a stub was called with, less the `--version` calls the doctor makes."""
    return [line for line in log_lines(scratch, label) if line != "--version"]


# --- the twelve places that ask a question (CP-983) ----------------------------------------------
# Each builder makes a clone in which one place's question is the first the input cannot answer, and
# returns it with the answers that reach that question: every question before it is answered yes, or
# with the first choice, so no earlier answer is a no.


def _site_shell_line(tmp_path: Path) -> tuple[Scratch, str]:
    scratch = TestHomebrew.without_brew(tmp_path, "uv")
    make_curl(scratch, make_installer(scratch, installs={"uv": ("uv", floor_of("uv"))}))
    return scratch, "y\ny\n"


def _site_brew_ready(tmp_path: Path) -> tuple[Scratch, str]:
    scratch = TestHomebrew.without_brew(tmp_path, "uv")
    make_curl(scratch, make_installer(scratch))
    return scratch, "y\n"


def _site_offer_required(tmp_path: Path) -> tuple[Scratch, str]:
    scratch = TestReport.stubbed(tmp_path, omit=("uv",))
    make_brew(scratch, installs={"uv": ("uv", floor_of("uv"))})
    return scratch, ""


def _site_providers_file(tmp_path: Path) -> tuple[Scratch, str]:
    return settled(tmp_path), ""


def _site_commit_hooks(tmp_path: Path) -> tuple[Scratch, str]:
    return TestCommitHooks.ready(tmp_path), ""


def _site_offer_checks_tool(tmp_path: Path) -> tuple[Scratch, str]:
    scratch = product_clone(tmp_path, "podman")
    add_project(scratch, "alpha", environment="container")
    return scratch, ""


def _site_offer_browser(tmp_path: Path) -> tuple[Scratch, str]:
    scratch = product_clone(tmp_path)
    add_project(scratch, "alpha", behave="behave", environment="neither", behave_folder=True)
    return scratch, ""


def _site_optional_tools(tmp_path: Path) -> tuple[Scratch, str]:
    return telemetry_clone(tmp_path, "semgrep"), ""


def _site_journey_server_scope_of_both(tmp_path: Path) -> tuple[Scratch, str]:
    return journey_clone(tmp_path), ""


def _site_journey_server_scope_of_one(tmp_path: Path) -> tuple[Scratch, str]:
    return journey_clone(tmp_path, present=("claude",)), ""


def _site_journey_server_which_agent(tmp_path: Path) -> tuple[Scratch, str]:
    return journey_clone(tmp_path), "1\n"


def _site_telemetry_package(tmp_path: Path) -> tuple[Scratch, str]:
    return telemetry_clone(tmp_path), ""


# A line of the trace that starts one of the walk's stages.
STAGE_START = re.compile(
    r"\+ (setup_required_tools|setup_providers_file|setup_commit_hooks|setup_product_tools"
    r"|setup_optional_tools|setup_journey_server|setup_telemetry_package)( |$)"
)

QUESTION_SITES = {
    "setup_shell_line_once": _site_shell_line,
    "_setup_brew_ready": _site_brew_ready,
    "_setup_offer_required": _site_offer_required,
    "setup_providers_file": _site_providers_file,
    "setup_commit_hooks": _site_commit_hooks,
    "_setup_offer_checks_tool": _site_offer_checks_tool,
    "_setup_offer_browser": _site_offer_browser,
    "setup_optional_tools": _site_optional_tools,
    "setup_journey_server-both_agents": _site_journey_server_scope_of_both,
    "setup_journey_server-one_agent": _site_journey_server_scope_of_one,
    "setup_journey_server-which_agent": _site_journey_server_which_agent,
    "setup_telemetry_package": _site_telemetry_package,
}


class TestTelemetryAndWholeRun:
    """The telemetry offer, the last question of the walk, and the run read as a whole (CP-952, CP-957 to
    CP-964)."""

    def test_yes_to_telemetry_installs_the_pinned_package_into_the_home_venv(self, tmp_path: Path) -> None:
        scratch = telemetry_clone(tmp_path)

        result = run_setup(scratch, "y\n")

        venv = f"{scratch.home}/.kensaiapp/venv"
        assert calls(scratch, "uv") == [f"venv {venv}", f"pip install --python {venv}/bin/python ka-telemetry==0.3.0"]
        text = after_report(result.stdout)
        assert question_count(text) == 1
        question = text.split(cues()[0])[0].lower()
        assert "context cap" in question and "home folder" in question and ".kensaiapp/venv" in question
        assert "ka-telemetry" in block(text, "Changed by this run:")
        assert (result.returncode, result.stderr) == (0, "")

    def test_an_existing_venv_is_kept_and_installed_into(self, tmp_path: Path) -> None:
        scratch = telemetry_clone(tmp_path)
        python = scratch.home / ".kensaiapp/venv/bin/python"
        python.parent.mkdir(parents=True)
        python.write_text("")

        result = run_setup(scratch, "y\n")

        venv = f"{scratch.home}/.kensaiapp/venv"
        assert calls(scratch, "uv") == [f"pip install --python {venv}/bin/python ka-telemetry==0.3.0"]
        assert python.exists() and result.returncode == 0

    def test_a_package_already_installed_is_not_asked_about_and_is_named_as_kept(self, tmp_path: Path) -> None:
        scratch = telemetry_clone(tmp_path)
        (scratch.home / ".kensaiapp/venv/lib/python3.14/site-packages/ka_telemetry-0.3.0.dist-info").mkdir(
            parents=True)

        result = run_setup(scratch, "y\ny\n")

        text = after_report(result.stdout)
        assert question_count(text) == 0
        assert "telemetry" in block(text, "Kept as it was:").lower()
        assert not any(line.startswith(("venv", "pip")) for line in calls(scratch, "uv"))
        assert result.returncode == 0

    def test_a_no_to_telemetry_finishes_the_setup_declined(self, tmp_path: Path) -> None:
        scratch = telemetry_clone(tmp_path)

        result = run_setup(scratch, "n\n")

        text = after_report(result.stdout)
        assert question_count(text) == 1
        assert "telemetry" in block(text, "You said no to:").lower()
        assert calls(scratch, "uv") == []
        assert result.returncode == 0

    @pytest.mark.parametrize("failing", ["venv", "pip"])
    def test_a_failing_install_is_a_failed_change_that_resumes_on_a_rerun(
        self, tmp_path: Path, failing: str
    ) -> None:
        scratch = telemetry_clone(tmp_path)
        make_stub(scratch, "uv", version=floor_of("uv"), extra=f'if [ "$1" = {failing} ]; then exit 1; fi')

        result = run_setup(scratch, "y\n")

        text = after_report(result.stdout)
        assert "telemetry" in text.lower() and "resume" in text.lower()
        assert result.stdout.splitlines()[-1].startswith("Next:")
        assert result.returncode == 1

    def test_the_questions_come_in_the_contracts_order(self, tmp_path: Path) -> None:
        scratch = fresh_clone(tmp_path, "uv", "podman", "semgrep")
        add_project(scratch, "alpha", environment="container")
        spare = scratch.logs.parent / "spare"
        make_brew(scratch, installs={name: (name, floor_of(name)) for name in ("uv", "podman", "semgrep")})
        make_stub(scratch, "uv", version=floor_of("uv"), extra=UV_VENV_STUB, directory=spare)

        # uv, providers (2: Codex), hooks, Podman, semgrep, journey (2: every session; 1: Claude Code), telemetry
        result = run_setup(scratch, "y\n2\ny\ny\ny\n2\n1\ny\n")

        assert question_count(after_report(result.stdout)) == 8
        prefixes = ["brew install uv", "git -C", "brew install podman", "brew install semgrep",
                    "claude mcp add --scope user", "uv venv", "uv pip install"]
        effects = [
            line for line in (scratch.logs / "order.txt").read_text().splitlines()
            if line.startswith(("brew install", "claude mcp add", "uv venv", "uv pip install"))
            or (line.startswith("git -C") and " config --local " in line)
        ]
        assert len(effects) == len(prefixes) and all(e.startswith(p) for e, p in zip(effects, prefixes))
        assert '"codex"' in (scratch.root / ".providers.toml").read_text()
        assert (result.returncode, result.stderr) == (0, "")

    def test_answered_no_to_every_question_leaves_the_clone_byte_identical(self, tmp_path: Path) -> None:
        scratch = fresh_clone(tmp_path)
        before = snapshot(scratch.root, scratch.home)

        # providers (4: no), hooks, journey (3: no), telemetry
        result = run_setup(scratch, "4\nn\n3\nn\n")

        assert question_count(after_report(result.stdout)) == 4
        assert snapshot(scratch.root, scratch.home) == before
        assert not (scratch.root / ".git" / "config").exists()
        assert not (scratch.logs / "brew.log").exists()
        assert calls(scratch, "uv") == []
        assert all(call.startswith(AGENT_CALLS[1:]) for agent in ("claude", "codex") for call in calls(scratch, agent))
        assert not any(" --local " in call for call in calls(scratch, "git"))
        declined = block(after_report(result.stdout), "You said no to:").lower()
        assert all(part in declined for part in ("providers file", "commit hooks", "journey server", "telemetry"))
        assert (result.returncode, result.stderr) == (0, "")

    def test_input_ending_at_a_later_question_stops_the_run(self, tmp_path: Path) -> None:
        scratch = fresh_clone(tmp_path)
        before = snapshot(scratch.root, scratch.home)

        result = run_setup(scratch, "")

        text = after_report(result.stdout)
        asked = [line for line in text.splitlines() if any(cue in line for cue in cues())]
        assert asked and len(asked) == len(set(asked)) and question_count(text) == 1
        assert snapshot(scratch.root, scratch.home) == before
        assert UNATTENDED_COMMAND in result.stdout
        assert (result.returncode, result.stderr) == (1, "")

    def test_once_input_ends_no_later_question_prints_its_lead_in(self, tmp_path: Path) -> None:
        # Once the input has ended no question is printed (CP-958), and a question is everything that
        # leads into its prompt: what it changes, what that does, and why. The run is stopped there,
        # so no later part is led into at all; a later part is named only as a list line.
        scratch = fresh_clone(tmp_path, "semgrep")

        result = run_setup(scratch, "")

        text = after_report(result.stdout)
        assert question_count(text) == 1
        for part in ("semgrep", "commit hooks", "journey server"):
            named = [line for line in text.splitlines() if part in line.lower()]
            assert all(line.startswith("- ") for line in named), (part, named)
        assert "ka-telemetry" not in text
        assert UNATTENDED_COMMAND in result.stdout
        assert (result.returncode, result.stderr) == (1, "")

    def test_a_no_to_an_optional_offer_still_finishes_the_setup(self, tmp_path: Path) -> None:
        scratch = telemetry_clone(tmp_path, "osv-scanner", "semgrep", "gitleaks", registered=())

        result = run_setup(scratch, "n\nn\nn\n3\nn\n")

        text = after_report(result.stdout)
        assert question_count(text) == 5
        declined = block(text, "You said no to:")
        assert all(name in declined for name in ("osv-scanner", "semgrep", "gitleaks"))
        assert "journey server" in declined.lower() and "telemetry" in declined.lower()
        assert (result.returncode, result.stderr) == (0, "")

    def test_each_of_the_three_endings_ends_with_the_next_step_line(self, tmp_path: Path) -> None:
        command = sourced('echo "$SETUP_SCRIPT_COMMAND"').stdout.strip()
        settled_clone = settled(tmp_path / "a")
        (settled_clone.root / ".providers.toml").write_text('[steps]\nroute = "claude"\n')
        make_git(settled_clone, get_value="/hooks")
        set_up = run_setup(settled_clone)
        declined = run_setup(fresh_clone(tmp_path / "b"), "4\nn\n3\nn\n")
        stopped = run_setup(telemetry_clone(tmp_path / "c", "uv"), "n\n")

        last = {name: r.stdout.splitlines()[-1] for name, r in
                (("set_up", set_up), ("declined", declined), ("stopped", stopped))}
        assert all(line.strip() for line in last.values())
        assert [r.returncode for r in (set_up, declined, stopped)] == [0, 0, 1]
        assert last["stopped"] not in (last["set_up"], last["declined"])
        assert command in last["stopped"]

    def test_no_project_podman_and_tart_missing_yes_to_every_question_ends_set_up_naming_them(
        self, tmp_path: Path
    ) -> None:
        scratch = fresh_clone(tmp_path, "podman", "tart")

        # providers (1: Claude Code), hooks, journey (1: this clone; 3: both), telemetry
        result = run_setup(scratch, "1\ny\n1\n3\ny\n")

        text = after_report(result.stdout)
        assert "You said no to:" not in text and (result.returncode, result.stderr) == (0, "")
        assert any(call.startswith("pip install") for call in calls(scratch, "uv"))
        not_asked = block(text, "Not asked about:")
        assert "Podman" in not_asked and "Tart" in not_asked
        assert "container" in not_asked and "virtual machine" in not_asked
        assert result.stdout.splitlines()[-1].startswith("Next:")

    def test_set_up_names_claude_code_at_the_clone_and_each_experience_skill_on_disk(
        self, tmp_path: Path
    ) -> None:
        for name, omit, agent_words in (("both", (), ("Claude Code", "claude")), ("codex", ("claude",), ("Codex", "codex"))):
            scratch = settled(tmp_path / name, omit=omit)
            for skill in ("a/.claude/skills/experience-x", "b/.claude/skills/experience-y"):
                (scratch.root / "skills" / skill).mkdir(parents=True)
            (scratch.root / ".providers.toml").write_text('[steps]\nroute = "claude"\n')
            make_git(scratch, get_value="/hooks")

            result = run_setup(scratch)

            lines = result.stdout.splitlines()
            skills_line = next(line for line in lines if "experience-x" in line)
            assert "experience-y" in skills_line and agent_words[0] in skills_line
            assert lines[-1].startswith("Next:") and agent_words[1] in lines[-1]
            assert str(scratch.root.resolve()) in lines[-1]
            if name == "codex":
                assert "claude" not in without_root(lines[-1], scratch).lower() and "Claude Code" not in skills_line
            assert result.returncode == 0

    def test_no_experience_skill_and_no_agent_run_is_started(self, tmp_path: Path) -> None:
        runs = (
            (fresh_clone(tmp_path / "a"), "1\ny\n3\ny\n"),
            (fresh_clone(tmp_path / "b"), "4\nn\n3\nn\n"),
            (fresh_clone(tmp_path / "c"), ""),
            (telemetry_clone(tmp_path / "d"), "y\n"),
        )
        for scratch, answers in runs:
            run_setup(scratch, answers)
            for agent in ("claude", "codex"):
                assert all(call.startswith(AGENT_CALLS[1:]) for call in calls(scratch, agent)), calls(scratch, agent)

    def test_a_second_run_on_a_clone_the_first_left_set_up_asks_nothing_and_changes_nothing(
        self, tmp_path: Path
    ) -> None:
        scratch = fresh_clone(tmp_path, "podman", "tart")
        first = run_setup(scratch, "1\ny\n1\n3\ny\n")
        assert first.returncode == 0
        before = snapshot(scratch.root, scratch.home)

        second = run_setup(scratch, "y\ny\ny\ny\ny\n")

        text = after_report(second.stdout)
        assert question_count(text) == 0 and snapshot(scratch.root, scratch.home) == before
        assert "You said no to:" not in text and block(text, "Kept as it was:")
        assert "Changed by this run:" not in text
        not_asked = block(text, "Not asked about:")
        assert "Podman" in not_asked and "Tart" in not_asked
        assert (second.returncode, second.stderr) == (0, "")

    def test_an_interactive_run_with_an_answer_for_every_question_is_as_it_was(
        self, tmp_path: Path
    ) -> None:
        scratch = fresh_clone(tmp_path)
        # providers (1: Claude Code), hooks, journey (1: this clone; 3: both), telemetry
        answers = "1\ny\n1\n3\ny\n"

        result = run_setup(scratch, answers)

        assert (result.returncode, result.stderr) == (0, "")
        assert question_count(result.stdout) == answers.count("\n")
        # No ended-input stop: that stop is what names the unattended form.
        assert UNATTENDED_COMMAND not in result.stdout
        assert result.stdout.splitlines()[-1].startswith("Next:")
        entries = toml_entries((scratch.root / ".providers.toml").read_text())
        assert set(entries.values()) == {"claude"}
        hooks = f"-C {scratch.root.resolve()} config --local core.hooksPath"
        assert f"{hooks} {scratch.root.resolve()}/core/githooks" in log_lines(scratch, "git")
        added = "mcp add kensaiapp -- core/tools/locked_python.sh core/mcp/kensaiapp_server.py"
        for agent in ("claude", "codex"):
            assert [call for call in calls(scratch, agent) if call.startswith("mcp add")] == [added]
        venv = f"{scratch.home}/.kensaiapp/venv"
        assert calls(scratch, "uv") == [
            f"venv {venv}", f"pip install --python {venv}/bin/python ka-telemetry==0.3.0"
        ]
        assert "brew.log" not in logs_of(scratch)
        changed = block(result.stdout, "Changed by this run:")
        for part in (".providers.toml", "commit hooks", "Claude Code", "Codex", "ka-telemetry"):
            assert part in changed
        assert "You said no to:" not in result.stdout

    def test_a_declined_clone_still_asks_again_for_what_it_declined(self, tmp_path: Path) -> None:
        scratch = telemetry_clone(tmp_path, "osv-scanner", "semgrep", "gitleaks")
        (scratch.home / ".kensaiapp/venv/lib/python3.14/site-packages/ka_telemetry-0.3.0.dist-info").mkdir(
            parents=True)

        first = run_setup(scratch, "n\nn\nn\n")
        second = run_setup(scratch, "n\nn\nn\n")

        for result in (first, second):
            text = after_report(result.stdout)
            assert question_count(text) == 3
            assert all(name in block(text, "You said no to:") for name in ("osv-scanner", "semgrep", "gitleaks"))
            assert result.returncode == 0

    def test_an_ended_input_stops_the_run_at_the_providers_question_and_names_the_unattended_form(
        self, tmp_path: Path
    ) -> None:
        scratch = settled(tmp_path)
        before = snapshot(scratch.root, scratch.home)

        for closed in (False, True):
            result = run_setup(scratch, "", closed=closed)

            assert question_count(result.stdout) == 1
            assert snapshot(scratch.root, scratch.home) == before
            assert UNATTENDED_COMMAND in result.stdout
            assert result.stdout.splitlines()[-1].startswith("Next:")
            assert (result.returncode, result.stderr) == (1, "")

    def test_an_earlier_change_is_kept_when_the_input_ends_at_the_next_question(
        self, tmp_path: Path
    ) -> None:
        scratch = settled(tmp_path, omit=("uv",))
        make_brew(scratch, installs={"uv": ("uv", floor_of("uv"))})

        result = run_setup(scratch, "y\n")

        text = after_report(result.stdout)
        assert log_lines(scratch, "brew") == ["install uv"] and (scratch.bin / "uv").exists()
        assert "uv" in block(text, "Changed by this run:")
        # The question the input ended at is printed, so two cues stand: uv's, answered, and the
        # next.
        assert question_count(text) == 2
        assert UNATTENDED_COMMAND in result.stdout
        assert (result.returncode, result.stderr) == (1, "")

    def test_an_ended_input_at_a_question_inside_an_install_stops_the_run(
        self, tmp_path: Path
    ) -> None:
        scratch = quiet(settled(tmp_path, omit=("semgrep", "brew", "curl")))
        make_curl(scratch, make_installer(scratch))

        result = run_setup(scratch, "y\n")

        assert question_count(after_report(result.stdout)) == 2
        assert "curl.log" not in logs_of(scratch) and "brew.log" not in logs_of(scratch)
        assert UNATTENDED_COMMAND in result.stdout
        assert (result.returncode, result.stderr) == (1, "")

    def test_an_answer_that_is_none_of_the_choices_then_an_ended_input_stops_the_run(
        self, tmp_path: Path
    ) -> None:
        scratch = settled(tmp_path)

        result = run_setup(scratch, "maybe\n")

        assert result.stdout.count(cues()[1]) == 2
        assert UNATTENDED_COMMAND in result.stdout
        assert not (scratch.root / ".providers.toml").exists()
        assert (result.returncode, result.stderr) == (1, "")

    def test_a_last_line_with_no_newline_answers_the_last_question(self, tmp_path: Path) -> None:
        scratch = settled(tmp_path)
        make_git(scratch, get_value="/hooks")

        result = run_setup(scratch, "1")

        entries = toml_entries((scratch.root / ".providers.toml").read_text())
        assert set(entries.values()) == {"claude"}
        assert (result.returncode, result.stderr) == (0, "")

    def test_a_yes_no_question_reached_after_the_input_ended_stops_the_run(self, tmp_path):
        scratch = TestCommitHooks.ready(tmp_path)
        (scratch.root / ".providers.toml").unlink()
        before = snapshot(scratch.root, scratch.home)

        # The last line, with no newline, says no to the providers file and ends the input at that
        # read, so the commit-hooks question is reached with the input already ended.
        result = run_setup(scratch, "4")

        assert (result.returncode, result.stderr) == (1, "")
        assert UNATTENDED_COMMAND in result.stdout
        assert question_count(result.stdout) == 1
        assert snapshot(scratch.root, scratch.home) == before

    def test_a_numbered_choice_reached_after_the_input_ended_stops_the_run(self, tmp_path):
        scratch = settled(tmp_path, omit=("uv",))
        make_brew(scratch, installs={"uv": ("uv", floor_of("uv"))})

        # The last line, with no newline, says yes to uv and ends the input at that read, so the
        # providers choice is reached with the input already ended.
        result = run_setup(scratch, "y")

        assert log_lines(scratch, "brew") == ["install uv"]
        assert (result.returncode, result.stderr) == (1, "")
        assert UNATTENDED_COMMAND in result.stdout
        assert question_count(result.stdout) == 1
        assert not (scratch.root / ".providers.toml").exists()

    @pytest.mark.parametrize("site", list(QUESTION_SITES))
    def test_an_ended_input_stops_the_run_at_each_of_the_twelve_question_sites(
        self, tmp_path: Path, site: str
    ) -> None:
        scratch, answers = QUESTION_SITES[site](tmp_path)

        # The stopped ending prints no list but the changes, so a site that kept its no branch would
        # add its entry and show nothing. The shell's own trace shows every entry added to a list:
        # none may follow the stop, and no later stage may start.
        result = run_setup(scratch, answers, extra_env={"SHELLOPTS": "xtrace", "PS4": "+ "})

        text = after_report(result.stdout)
        trace = result.stderr.splitlines()
        stop = next(
            n for n, line in enumerate(trace) if line.startswith("+ _setup_no_one_to_answer")
        )
        after_stop = [line for line in trace[stop:] if line.startswith("+ ")]
        assert result.returncode == 1
        assert not [line for line in after_stop if re.match(r"\+ SETUP_[A-Z_]+\+=", line)]
        assert not [line for line in after_stop if re.match(STAGE_START, line)]
        # The answered questions, and the one the input ended at: none after it.
        assert question_count(text) == answers.count("\n") + 1
        assert UNATTENDED_COMMAND in result.stdout
        assert result.stdout.splitlines()[-1].startswith("Next:")


class TestUnattendedForm:
    """The unattended form, run as the real script (CP-970, CP-973 to CP-976, CP-985)."""

    @staticmethod
    def run(scratch: Scratch, **kwargs: object) -> subprocess.CompletedProcess[str]:
        return run_setup(scratch, args=(UNATTENDED,), **kwargs)  # type: ignore[arg-type]

    @staticmethod
    def last_line(result: subprocess.CompletedProcess[str]) -> str:
        return result.stdout.splitlines()[-1]

    def stop_lines(self, result: subprocess.CompletedProcess[str]) -> str:
        """What the script printed after its report, for a run that ended stopped."""
        assert (result.returncode, result.stderr) == (1, "")
        assert self.last_line(result).startswith("Next:")
        assert UNATTENDED_COMMAND in self.last_line(result)
        return after_report(result.stdout)

    # "On Linux it needs no Homebrew, whatever the processor" (CP-970): Intel and ARM both.
    @pytest.mark.parametrize("hosttype", ["x86_64", "aarch64"])
    def test_the_unattended_form_runs_on_linux_with_no_homebrew(
        self, tmp_path: Path, hosttype: str
    ) -> None:
        scratch = TestReport.stubbed(tmp_path, omit=("brew",))

        result = self.run(scratch, ostype="linux-gnu", hosttype=hosttype)

        assert (result.returncode, result.stderr) == (0, "")
        assert "brew.log" not in logs_of(scratch)
        # No Homebrew line and no question (the spec's Examples row for CP-970).
        assert "Homebrew" not in result.stdout
        assert question_count(result.stdout) == 0

    def test_the_report_equals_the_interactive_forms_report_for_the_same_clone(
        self, tmp_path: Path
    ) -> None:
        scratch = TestReport.stubbed(tmp_path)

        unattended = self.run(scratch)
        interactive = run_setup(scratch)

        assert report_region(unattended.stdout) == report_region(interactive.stdout)
        opening = unattended.stdout.splitlines()[0]
        assert opening and opening not in HEADINGS
        assert opening != interactive.stdout.splitlines()[0]
        assert unattended.stdout.splitlines()[1] == "Required:"

    def test_a_missing_required_tool_stops_after_the_report_and_names_it(
        self, tmp_path: Path
    ) -> None:
        scratch = TestReport.stubbed(tmp_path, omit=("uv",))
        before = snapshot(scratch.root, scratch.home)

        result = self.run(scratch)

        assert "- uv: missing" in self.stop_lines(result).splitlines()
        assert not {"brew.log", "curl.log"} & set(logs_of(scratch))
        assert snapshot(scratch.root, scratch.home) == before

    def test_neither_agent_command_stops_and_names_both(self, tmp_path: Path) -> None:
        scratch = TestReport.stubbed(tmp_path, omit=("claude", "codex"))

        text = self.stop_lines(self.run(scratch))

        gaps = [line for line in text.splitlines() if line.startswith("- ")]
        assert len(gaps) == 1 and "Claude Code" in gaps[0] and "Codex" in gaps[0]

    def test_one_agent_command_is_enough(self, tmp_path: Path) -> None:
        scratch = TestReport.stubbed(tmp_path, omit=("codex",))

        result = self.run(scratch)

        assert (result.returncode, result.stderr) == (0, "")

    def test_a_required_tool_below_its_floor_or_with_an_unreadable_version_counts_as_missing(
        self, tmp_path: Path
    ) -> None:
        old = below(floor_of("git"))
        too_old = TestReport.stubbed(tmp_path / "old", versions={"git": old})
        unreadable = TestReport.stubbed(tmp_path / "unreadable")
        make_stub(unreadable, "git", extra='if [ "$1" = "--version" ]; then echo "git"; exit 0; fi')

        old_text = self.stop_lines(self.run(too_old))
        unreadable_text = self.stop_lines(self.run(unreadable))

        floor = floor_of("git")
        assert f"- git: too old ({old}, needs {floor} or later)" in old_text.splitlines()
        assert (
            f"- git: too old (version unreadable, needs {floor} or later)"
            in unreadable_text.splitlines()
        )

    def test_every_gap_is_named_in_one_stop(self, tmp_path: Path) -> None:
        old = below(floor_of("git"))
        scratch = TestReport.stubbed(tmp_path, omit=("uv",), versions={"git": old})

        text = self.stop_lines(self.run(scratch))

        gaps = [line for line in text.splitlines() if line.startswith("- ")]
        assert [gap.split(":", 1)[0] for gap in gaps] == ["- uv", "- git"]

    def test_a_tool_added_to_the_doctors_required_group_stops_the_form_and_one_added_to_optional_does_not(
        self, tmp_path: Path
    ) -> None:
        required = TestReport.stubbed(tmp_path / "required")
        edit_doctor(required, '  "product podman 4.1.0"\n',
                    '  "required newtool 1.0.0"\n  "product podman 4.1.0"\n')
        optional = TestReport.stubbed(tmp_path / "optional")
        edit_doctor(optional, '  "optional gitleaks 8.19.0"\n',
                    '  "optional gitleaks 8.19.0"\n  "optional newtool 1.0.0"\n')

        stopped = self.run(required)
        passed = self.run(optional)

        assert "- newtool: missing" in self.stop_lines(stopped).splitlines()
        assert (passed.returncode, passed.stderr) == (0, "")

    def test_the_unattended_form_asks_nothing(self, tmp_path: Path) -> None:
        scratch = TestReport.stubbed(tmp_path)

        result = self.run(scratch)

        assert not [cue for cue in cues() if cue in result.stdout]
        assert question_count(result.stdout) == 0

    def test_with_no_providers_file_it_writes_the_example_as_it_is(self, tmp_path: Path) -> None:
        scratch = TestReport.stubbed(tmp_path)
        # An example with a comment and no final newline: a copy that rewrote or re-ended it
        # differs.
        example = PROVIDERS_EXAMPLE.read_bytes() + b"# the last line, with no newline"
        (scratch.root / ".providers.toml.example").write_bytes(example)

        result = self.run(scratch)

        assert (result.returncode, result.stderr) == (0, "")
        assert (scratch.root / ".providers.toml").read_bytes() == example
        assert ".providers.toml" in block(result.stdout, "Changed by this run:")

    @pytest.mark.parametrize("held", ["a codex file", "a dangling link"])
    def test_a_providers_file_is_kept_byte_identical(self, tmp_path: Path, held: str) -> None:
        scratch = TestReport.stubbed(tmp_path)
        providers = scratch.root / ".providers.toml"
        if held == "a dangling link":
            providers.symlink_to(tmp_path / "nowhere")
        else:
            providers.write_text(PROVIDERS_EXAMPLE.read_text().replace('"claude"', '"codex"'))
        before = snapshot(scratch.root)

        result = self.run(scratch)

        assert (result.returncode, result.stderr) == (0, "")
        assert snapshot(scratch.root)[str(providers)] == before[str(providers)]
        assert not (tmp_path / "nowhere").exists()
        assert ".providers.toml" in block(result.stdout, "Kept as it was:")
        assert ".providers.toml" not in block(result.stdout, "Changed by this run:")

    def test_a_providers_file_that_cannot_be_written_stops_the_run_and_names_it(
        self, tmp_path: Path
    ) -> None:
        if os.geteuid() == 0:
            pytest.skip("root writes into a folder whatever its mode")
        scratch = TestReport.stubbed(tmp_path)
        mode = scratch.root.stat().st_mode
        scratch.root.chmod(0o555)
        try:
            result = self.run(scratch)
        finally:
            scratch.root.chmod(mode)

        assert ".providers.toml" in self.stop_lines(result)
        assert not (scratch.root / ".providers.toml").exists()

    def test_an_example_that_cannot_be_read_stops_the_run_and_writes_nothing(
        self, tmp_path: Path
    ) -> None:
        scratch = TestReport.stubbed(tmp_path)
        (scratch.root / ".providers.toml.example").unlink()
        before = snapshot(scratch.root, scratch.home)

        result = self.run(scratch)

        assert ".providers.toml" in self.stop_lines(result)
        assert snapshot(scratch.root, scratch.home) == before
        assert not any("--local" in line for line in log_lines(scratch, "git"))

    def test_the_hooks_setting_is_pointed_at_the_clones_githooks_when_off(
        self, tmp_path: Path
    ) -> None:
        scratch = TestReport.stubbed(tmp_path)
        make_git(scratch)

        result = self.run(scratch)

        assert (result.returncode, result.stderr) == (0, "")
        root = str(scratch.root.resolve())
        assert any(
            entry.endswith(f"config --local core.hooksPath {root}/core/githooks")
            for entry in log_lines(scratch, "git")
        )
        assert "hooks" in block(result.stdout, "Changed by this run:")

    def test_a_hooks_setting_already_set_is_kept(self, tmp_path: Path) -> None:
        scratch = TestReport.stubbed(tmp_path)
        make_git(scratch, get_value="/somewhere/hooks")

        result = self.run(scratch)

        assert (result.returncode, result.stderr) == (0, "")
        assert not any("--local" in line for line in log_lines(scratch, "git"))
        assert "hooks" in block(result.stdout, "Kept as it was:")
        assert "hooks" not in block(result.stdout, "Changed by this run:")

    def test_the_clones_own_hooks_are_kept_and_the_setting_stays_unset(
        self, tmp_path: Path
    ) -> None:
        scratch = TestReport.stubbed(tmp_path)
        make_git(scratch)
        (scratch.root / ".git" / "hooks").mkdir()
        (scratch.root / ".git" / "hooks" / "pre-commit").write_text("#!/bin/sh\n")

        result = self.run(scratch)

        assert (result.returncode, result.stderr) == (0, "")
        assert not any("--local" in line for line in log_lines(scratch, "git"))
        assert not (scratch.root / ".git" / "config").exists()
        assert ".git/hooks" in block(result.stdout, "Kept as it was:")

    def test_a_linked_worktree_gets_no_setting_and_the_hooks_are_named_as_not_switched_on_there(
        self, tmp_path: Path
    ) -> None:
        scratch = TestReport.stubbed(tmp_path)
        make_git(scratch)
        (scratch.root / ".git").rmdir()
        (scratch.root / ".git").write_text("gitdir: /elsewhere/.git/worktrees/clone\n")

        result = self.run(scratch)

        assert (result.returncode, result.stderr) == (0, "")
        assert not any("--local" in line for line in log_lines(scratch, "git"))
        assert "hooks" in block(result.stdout, LEFT_OUT_HEADING)
        # Nothing is asked in this form, so nothing is named as not asked about.
        assert "Not asked about:" not in result.stdout

    def test_a_clone_with_no_git_folder_records_nothing_about_hooks(self, tmp_path: Path) -> None:
        scratch = TestReport.stubbed(tmp_path)
        make_git(scratch)
        (scratch.root / ".git").rmdir()

        result = self.run(scratch)

        assert (result.returncode, result.stderr) == (0, "")
        assert not any("--local" in line for line in log_lines(scratch, "git"))
        assert "hooks" not in without_root(after_report(result.stdout), scratch)

    def test_a_failed_hooks_setting_stops_the_run_and_keeps_the_earlier_change(
        self, tmp_path: Path
    ) -> None:
        scratch = TestReport.stubbed(tmp_path)
        make_stub(scratch, "git", version=floor_of("git"),
                  extra='if [ "$1" = "-C" ] && [ "$4" = "--local" ]; then exit 128; fi')

        result = self.run(scratch)

        assert "hooks" in without_root(self.stop_lines(result), scratch)
        assert (scratch.root / ".providers.toml").read_bytes() == PROVIDERS_EXAMPLE.read_bytes()
        changed = block(result.stdout, "Changed by this run:")
        assert ".providers.toml" in changed and "hooks" not in changed

    def test_a_registered_journey_server_and_an_installed_telemetry_package_are_kept(
        self, tmp_path: Path
    ) -> None:
        scratch = settled(tmp_path)
        before = snapshot(scratch.home)

        result = self.run(scratch)

        assert (result.returncode, result.stderr) == (0, "")
        kept = block(result.stdout, "Kept as it was:")
        assert "journey server" in kept and "Claude Code" in kept
        assert "telemetry package" in kept
        for agent in ("claude", "codex"):
            assert all(call.startswith("mcp get") for call in calls(scratch, agent))
        assert calls(scratch, "uv") == [] and calls(scratch, "brew") == []
        assert snapshot(scratch.home) == before

    def test_a_missing_tool_a_missing_journey_server_and_a_missing_package_are_named_as_left_out_and_the_run_passes(
        self, tmp_path: Path
    ) -> None:
        floor = floor_of("semgrep")
        old = below(floor)
        scratch = TestReport.stubbed(
            tmp_path, omit=("podman", "gitleaks"), versions={"semgrep": old}
        )
        add_project(scratch, "alpha", environment="container")

        result = self.run(scratch)

        assert (result.returncode, result.stderr) == (0, "")
        assert block(result.stdout, LEFT_OUT_HEADING).strip().splitlines() == [
            "- Podman: missing",
            f"- semgrep: too old ({old}, needs {floor} or later)",
            "- gitleaks: missing",
            "- The journey server: missing",
            "- The telemetry package: missing",
        ]
        assert "You said no to:" not in result.stdout

    def test_a_missing_or_too_old_node_is_left_out_and_the_form_finishes(
        self, tmp_path: Path
    ) -> None:
        floor = floor_of("node")
        old = below(floor)
        missing = TestReport.stubbed(tmp_path / "missing", omit=("node",))
        too_old = TestReport.stubbed(tmp_path / "too-old", versions={"node": old})

        for scratch, line in (
            (missing, "- Node: missing"),
            (too_old, f"- Node: too old ({old}, needs {floor} or later)"),
        ):
            result = self.run(scratch)

            assert (result.returncode, result.stderr) == (0, "")
            assert line in block(result.stdout, LEFT_OUT_HEADING).splitlines()
            assert log_lines(scratch, "brew") == []

    def test_chromium_is_not_named_when_the_doctor_gives_it_no_line(self, tmp_path: Path) -> None:
        # One tool is missing, so the left-out list is there to be read.
        scratch = TestReport.stubbed(tmp_path, omit=("gitleaks",))
        write_card(scratch, "alpha", NONE_CARD)

        result = self.run(scratch)

        assert (result.returncode, result.stderr) == (0, "")
        assert "- gitleaks: missing" in block(result.stdout, LEFT_OUT_HEADING).splitlines()
        assert "chromium" not in without_root(result.stdout, scratch).lower()

    def test_a_missing_chromium_the_doctor_gives_a_line_is_named_as_left_out(
        self, tmp_path: Path
    ) -> None:
        scratch = TestReport.stubbed(tmp_path)
        write_card(scratch, "alpha", BEHAVE_CARD)

        result = self.run(scratch)

        assert (result.returncode, result.stderr) == (0, "")
        assert "- Chromium: missing" in block(result.stdout, LEFT_OUT_HEADING).splitlines()

    def test_a_tool_that_is_present_is_not_named_as_left_out(self, tmp_path: Path) -> None:
        result = self.run(settled(tmp_path))

        assert (result.returncode, result.stderr) == (0, "")
        assert LEFT_OUT_HEADING not in result.stdout

    def test_a_failed_hooks_setting_takes_no_later_step(self, tmp_path: Path) -> None:
        # The stopped ending prints no list but the changes, so the shell's own trace is what shows
        # whether a later step ran and added to a list (CP-981).
        scratch = TestReport.stubbed(tmp_path, omit=("gitleaks",))
        make_stub(scratch, "git", version=floor_of("git"),
                  extra='if [ "$1" = "-C" ] && [ "$4" = "--local" ]; then exit 128; fi')

        result = self.run(scratch, extra_env={"SHELLOPTS": "xtrace", "PS4": "+ "})

        trace = result.stderr.splitlines()
        stop = next(n for n, line in enumerate(trace) if line.startswith("+ _setup_stop_failed"))
        assert result.returncode == 1
        assert not [line for line in trace[stop:] if re.match(r"\+ SETUP_[A-Z_]+\+=", line)]

    def test_a_set_up_clone_is_left_byte_identical_and_the_form_exits_0(
        self, tmp_path: Path
    ) -> None:
        scratch = product_clone(tmp_path)
        before = snapshot(scratch.root, scratch.home)

        result = self.run(scratch)

        assert (result.returncode, result.stderr) == (0, "")
        assert question_count(result.stdout) == 0
        assert snapshot(scratch.root, scratch.home) == before
        assert not any("--local" in line for line in log_lines(scratch, "git"))
        kept = block(result.stdout, "Kept as it was:")
        for part in (".providers.toml", "commit hooks setting", "journey server",
                     "telemetry package"):
            assert part in kept
        assert "Changed by this run:" not in result.stdout
        # `--version` and `mcp get` are all an agent is asked: no agent run, so no experience skill.
        for agent in ("claude", "codex"):
            asked = log_lines(scratch, agent)
            assert asked and all(call.startswith(("--version", "mcp get")) for call in asked), asked

    @pytest.mark.parametrize("held", ["a set-up clone", "a fresh clone"])
    def test_closed_empty_and_filled_input_give_the_same_run(
        self, tmp_path: Path, held: str
    ) -> None:
        fresh = held == "a fresh clone"
        scratch = fresh_clone(tmp_path) if fresh else product_clone(tmp_path)
        runs = []

        for input_given in ({"closed": True}, {"answers": ""}, {"answers": "y\n1\ny\n"}):
            result = self.run(scratch, **input_given)
            runs.append((result.returncode, result.stdout, result.stderr,
                         snapshot(scratch.root, scratch.home)))
            if fresh:
                # The same clone again, as it was, so the three runs can be compared whole.
                (scratch.root / ".providers.toml").unlink()
                (scratch.root / ".git" / "config").unlink()

        assert (runs[0][0], runs[0][2]) == (0, "")
        assert runs[1] == runs[0] and runs[2] == runs[0]

    @pytest.mark.parametrize(
        ("omit", "status"),
        [(("uv", "semgrep", "podman"), 1), (("semgrep", "podman"), 0)],
        ids=["a required tool missing", "every required tool present"],
    )
    def test_the_unattended_form_installs_nothing(
        self, tmp_path: Path, omit: tuple[str, ...], status: int
    ) -> None:
        scratch = fresh_clone(tmp_path, *omit)
        # A project that needs Podman and a browser, so the interactive form would offer each.
        add_project(scratch, "alpha", environment="container", behave="behave",
                    behave_folder=True)
        before = snapshot(scratch.home)

        result = self.run(scratch)

        assert (result.returncode, result.stderr) == (status, "")
        assert not {"brew.log", "curl.log"} & set(logs_of(scratch))
        # `uv venv`, `uv pip install` and the browser install all go through uv.
        assert calls(scratch, "uv") == []
        for agent in ("claude", "codex"):
            assert not [call for call in calls(scratch, agent) if call.startswith("mcp add")]
        assert snapshot(scratch.home) == before

    def test_a_second_unattended_run_changes_nothing_and_names_both_parts_as_kept(
        self, tmp_path: Path
    ) -> None:
        scratch = fresh_clone(tmp_path)

        first = self.run(scratch)
        assert (first.returncode, first.stderr) == (0, "")
        changed = block(first.stdout, "Changed by this run:")
        assert ".providers.toml" in changed and "hooks" in changed
        before = snapshot(scratch.root, scratch.home)
        (scratch.logs / "git.log").unlink()

        second = self.run(scratch)

        assert (second.returncode, second.stderr) == (0, "")
        assert snapshot(scratch.root, scratch.home) == before
        assert not any("--local" in line for line in log_lines(scratch, "git"))
        kept = block(second.stdout, "Kept as it was:")
        assert ".providers.toml" in kept and "commit hooks setting" in kept
        assert "Changed by this run:" not in second.stdout

    @pytest.mark.parametrize(
        "ending",
        ["the end", "an unsupported system", "outside the clone's root",
         "a missing required tool", "a failed change"],
    )
    def test_each_unattended_ending_ends_in_the_next_step_line(
        self, tmp_path: Path, ending: str
    ) -> None:
        omit = ("uv",) if ending == "a missing required tool" else ()
        scratch = TestReport.stubbed(tmp_path, omit=omit)
        arranged: dict[str, object] = {}
        if ending == "an unsupported system":
            arranged = {"ostype": "msys"}
        elif ending == "outside the clone's root":
            arranged = {"cwd": scratch.root / "onboarding"}
        elif ending == "a failed change":
            make_stub(scratch, "git", version=floor_of("git"),
                      extra='if [ "$1" = "-C" ] && [ "$4" = "--local" ]; then exit 128; fi')

        result = self.run(scratch, **arranged)

        assert (result.returncode, result.stderr) == (0 if ending == "the end" else 1, "")
        assert self.last_line(result).startswith("Next:")
        # Each case reached its own ending: a start check starts nothing, the required-tool stop
        # writes nothing, and the end and the failed change come after the providers file.
        before_the_survey = ending in ("an unsupported system", "outside the clone's root")
        assert (logs_of(scratch) == []) is before_the_survey
        assert (scratch.root / ".providers.toml").exists() is (
            ending in ("the end", "a failed change")
        )

    def test_the_unattended_form_passes_with_its_standard_input_closed_against_a_stand_in_clone(
        self, tmp_path: Path
    ) -> None:
        # The required tools and nothing else: no tool of another group, no Homebrew, no download.
        scratch = TestReport.stubbed(
            tmp_path, omit=(*product_and_optional_labels(), "brew", "curl")
        )

        result = self.run(scratch, closed=True)

        assert (result.returncode, result.stderr) == (0, "")
        assert (scratch.root / ".providers.toml").read_bytes() == PROVIDERS_EXAMPLE.read_bytes()
        assert self.last_line(result).startswith("Next:")


@pytest.fixture(autouse=True)
def _no_ambient_bash_options(monkeypatch: pytest.MonkeyPatch) -> None:
    """A bash that inherits `BASH_ENV` would run a file this suite did not write."""
    monkeypatch.delenv("BASH_ENV", raising=False)
