"""Shared helpers for test_setup.py: the sourced-function caller (layer 1) and the scratch clone,
stubs and runners every layer-5 run of onboarding/setup.sh happens in. It holds no test.
"""
from __future__ import annotations

import os
import re
import shlex
import shutil
import stat
import subprocess
from dataclasses import dataclass
from pathlib import Path

# The telemetry package version the setup script installs.
TELEMETRY_VERSION = "0.4.1"
BASH = "/bin/bash"
SETUP = Path(__file__).resolve().parent / "setup.sh"
DOCTOR = Path(__file__).resolve().parent / "doctor.sh"
SETUP_TELEMETRY = Path(__file__).resolve().parent / "setup_telemetry.sh"
SETUP_TOOL_OFFERS = Path(__file__).resolve().parent / "setup_tool_offers.sh"
DOCTOR_BROWSER = Path(__file__).resolve().parent / "doctor_browser.sh"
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
    """A clone that links the real script, its parts and the doctor's, and holds copies of the two files it reads."""
    root = tmp_path / "clone"
    (root / "onboarding").mkdir(parents=True)
    (root / "onboarding" / "setup.sh").symlink_to(SETUP)
    (root / "onboarding" / "doctor.sh").symlink_to(DOCTOR)
    (root / "onboarding" / "setup_telemetry.sh").symlink_to(SETUP_TELEMETRY)
    (root / "onboarding" / "setup_tool_offers.sh").symlink_to(SETUP_TOOL_OFFERS)
    (root / "onboarding" / "doctor_browser.sh").symlink_to(DOCTOR_BROWSER)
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


HEADINGS = (
    "Required:", "Needed by the product:", "Needed by the code-quality step:", "Optional:",
)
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


# --- clones a later stage asks first in -----------------------------------------------------------

def stubbed_clone(tmp_path: Path, **kwargs: object) -> Scratch:
    """A scratch clone with every inventory tool stubbed at its floor, less `omit`, and each agent
    command present answering that the journey server is not registered."""
    scratch = make_scratch(tmp_path)
    standard_stubs(scratch, **kwargs)  # type: ignore[arg-type]
    for agent in ("claude", "codex"):
        if (scratch.bin / agent).exists():
            make_stub(scratch, agent, version=floor_of(agent), extra=MCP_GET_ABSENT)
    return scratch


MCP_GET_PRESENT = 'if [ "$1" = "mcp" ] && [ "$2" = "get" ]; then exit 0; fi'


def after_report(output: str) -> str:
    """Everything the script printed after its report: the stage questions, then the ending."""
    _, telemetry = labels()
    lines = output.splitlines()
    last = max(i for i, line in enumerate(lines) if line.startswith(f"{telemetry}:"))
    return "\n".join(lines[last + 1 :])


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


def settled(tmp_path: Path, **kwargs: object) -> Scratch:
    """A clone with every tool present, the journey server registered and the telemetry package
    installed, so no stage that comes after the clone's own settings asks a question."""
    scratch = stubbed_clone(tmp_path, **kwargs)
    for agent in ("claude", "codex"):
        if (scratch.bin / agent).exists():
            make_stub(scratch, agent, version=floor_of(agent), extra=MCP_GET_PRESENT)
    (scratch.home / f".kensaiapp/venv/lib/python3.14/site-packages/ka_telemetry-{TELEMETRY_VERSION}.dist-info").mkdir(
        parents=True)
    return scratch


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


def quiet(scratch: Scratch) -> Scratch:
    """The clone's own settings answered, so the first question a run asks comes from a later stage:
    a providers file is there and the commit-hooks setting is set."""
    (scratch.root / ".providers.toml").write_text('[steps]\nroute = "claude"\n')
    make_git(scratch, get_value="/hooks")
    return scratch


def product_clone(tmp_path: Path, *omit: str, versions: dict[str, str] | None = None) -> Scratch:
    """A settled clone with its own settings answered and every tool but `omit` present."""
    scratch = settled(tmp_path, omit=omit, versions=versions)
    return quiet(scratch)


def brew_installing(scratch: Scratch, *labels: str) -> None:
    """A `brew` that puts the stub of each label, at its floor, on the stub PATH when asked to install
    it; Tart installs under its full name."""
    names = {"tart": "cirruslabs/cli/tart", "claude": "claude-code"}
    make_brew(scratch, installs={names.get(label, label): (label, floor_of(label)) for label in labels})
