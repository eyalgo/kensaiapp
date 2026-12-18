"""The scenes, launches and checks the start-of-run list's two test files share.

The integration cases are `tests/integration/test_start_checks.py` and the end-to-end ones
`tests/e2e/test_start_checks_end_to_end.py`.
"""

from __future__ import annotations

import os
import re
import shutil
import subprocess
from dataclasses import dataclass
from pathlib import Path


_TOOLS_DIR = Path(__file__).resolve().parents[1]
_CORE_DIR = _TOOLS_DIR.parent
_PIN_RUN_SH = _TOOLS_DIR / "pin_run.sh"
_STARTER_DIR = _CORE_DIR / "templates" / "behave-starter"
_GITHOOKS_DIR = _CORE_DIR / "githooks"

# The identity every commit a case makes is given. Without it git builds one from the machine's host
# name, and on a Linux machine whose host name has no domain it refuses the commit instead.
_GIT_IDENTITY = {
    "GIT_AUTHOR_NAME": "t",
    "GIT_AUTHOR_EMAIL": "t@example.com",
    "GIT_COMMITTER_NAME": "t",
    "GIT_COMMITTER_EMAIL": "t@example.com",
}

# The recording installer: one line per call holding the arguments it was given, and the status
# `INSTALLER_STATUS` names (0 when it names none).
_WRAPPER = """#!/usr/bin/env bash
set -euo pipefail
source "${PIN_RUN_SH}"
record_installer() {
  echo "$*" >> "${INSTALLER_LOG}"
  return "${INSTALLER_STATUS:-0}"
}
"$@"
"""
_RECORDING_INSTALLER = "record_installer"
_FOLDER = ".behave"

# The tool, the builder and the modules they import, which a core carries when the real installer
# runs from it.
_TOOL_MODULES = (
    "check_vendor_neutrality",
    "development_path",
    "empty_home",
    "gate_suite",
    "install_behave_starter",
    "pin",
    "record_declarations",
    "skill_path",
)
# The files of the `kensai` package those modules import.
_PACKAGE_MODULES = (
    "kensai/__init__.py",
    "kensai/domain/__init__.py",
    "kensai/entrypoints/__init__.py",
    "kensai/entrypoints/commit_builder/__init__.py",
    "kensai/entrypoints/commit_builder/arg_parser.py",
    "kensai/entrypoints/commit_builder/arg_parser_attribution.py",
    "kensai/entrypoints/commit_builder/arg_parser_commit.py",
    "kensai/entrypoints/commit_builder/body_file.py",
    "kensai/entrypoints/commit_builder/commit_builder.py",
    "kensai/entrypoints/commit_builder/commit_builder_commit.py",
    "kensai/entrypoints/commit_builder/effort_levels.py",
    "kensai/entrypoints/commit_builder/program_path.py",
    "kensai/domain/commit_builder/__init__.py",
    "kensai/domain/commit_builder/advance_op.py",
    "kensai/domain/commit_builder/body_file_text.py",
    "kensai/domain/commit_builder/branch_marker_guard.py",
    "kensai/domain/commit_builder/branch_observer.py",
    "kensai/domain/commit_builder/branch_reads.py",
    "kensai/domain/commit_builder/changelog_contract.py",
    "kensai/domain/commit_builder/commit_report.py",
    "kensai/domain/commit_builder/copy_check.py",
    "kensai/domain/commit_builder/copy_declaration.py",
    "kensai/domain/commit_builder/directional_check.py",
    "kensai/domain/commit_builder/directional_line.py",
    "kensai/domain/commit_builder/git_relay.py",
    "kensai/domain/commit_builder/kensaiapp_paths.py",
    "kensai/domain/commit_builder/marker_at_ref.py",
    "kensai/domain/commit_builder/marker_bump.py",
    "kensai/domain/commit_builder/marker_location.py",
    "kensai/domain/commit_builder/marker_observer.py",
    "kensai/domain/commit_builder/marker_report.py",
    "kensai/domain/commit_builder/merge_op.py",
    "kensai/domain/commit_builder/merge_text.py",
    "kensai/domain/commit_builder/message_format.py",
    "kensai/domain/commit_builder/moved_file_renames.py",
    "kensai/domain/commit_builder/moved_files.py",
    "kensai/domain/commit_builder/own_paths_commit.py",
    "kensai/domain/commit_builder/prompt_version.py",
    "kensai/domain/commit_builder/ref_reads.py",
    "kensai/domain/commit_builder/refused_put_back_text.py",
    "kensai/domain/commit_builder/role_tables.py",
    "kensai/domain/commit_builder/skill_version.py",
    "kensai/domain/commit_builder/version_note.py",
    "kensai/domain/commit_builder/version_patterns.py",
    "kensai/domain/commit_builder/version_source.py",
    "kensai/domain/commit_builder/workflow_version.py",
    "kensai/domain/gate_environment_decision.py",
    "kensai/domain/gate_environment_types.py",
    "kensai/domain/language_registry.py",
    "kensai/domain/name_status.py",
    "kensai/domain/porcelain_code.py",
    "kensai/ports/__init__.py",
    "kensai/ports/filesystem.py",
    "kensai/ports/git.py",
    "kensai/ports/git_merging.py",
    "kensai/ports/marker_files.py",
    "kensai/ports/neutrality_check.py",
    "kensai/ports/pinned_source.py",
    "kensai/ports/process_runner.py",
    "kensai/ports/referent_tree.py",
    "kensai/ports/skill_folders.py",
    "kensai/ports/terminal.py",
    "kensai/adapters/__init__.py",
    "kensai/adapters/filesystem.py",
    "kensai/adapters/git.py",
    "kensai/adapters/git_changes.py",
    "kensai/adapters/git_process.py",
    "kensai/adapters/git_text.py",
    "kensai/adapters/marker_files.py",
    "kensai/adapters/neutrality_check.py",
    "kensai/adapters/pinned_source.py",
    "kensai/adapters/process_runner.py",
    "kensai/adapters/referent_tree.py",
    "kensai/adapters/skill_folders.py",
    "kensai/adapters/terminal.py",
)

# A stop message is one message of five lines (change_text.md, "The lines a launch prints").
_STOP_MESSAGE_LINES = 5
_UNDECIDED_TEMPLATE_LINE = "behave | none — <reason>"
_DEFINITION_LAUNCHERS = ("product-card", "product-docs", "prd-and-finish-line")
_INSTANCE_ROOT_FLAG = "--instance-root"


@dataclass(frozen=True)
class Scene:
    """The scratch folders one case runs in."""

    root: Path
    core: Path
    instance: Path
    home: Path
    wrapper: Path

    def product(self, name: str = "prod") -> Path:
        return self.instance / name


def make_scene(root: Path) -> Scene:
    core = root / "core"
    (core / "templates").mkdir(parents=True)
    shutil.copytree(_STARTER_DIR, core / "templates" / "behave-starter")
    instance = root / "instance"
    instance.mkdir()
    home = root / "home"
    home.mkdir()
    wrapper = root / "wrapper.sh"
    wrapper.write_text(_WRAPPER)
    return Scene(root=root, core=core, instance=instance, home=home, wrapper=wrapper)


def write_card(
    instance: Path,
    project: str,
    behave_lines: list[str],
    product_path: str | None = "prod",
) -> Path:
    card = instance / "system" / "projects" / project / "project.md"
    card.parent.mkdir(parents=True, exist_ok=True)
    lines = [f"# Project Context — {project}", ""]
    if product_path is not None:
        lines.append(f"**Product path:** {product_path}   <!-- where the product lives -->")
    lines.extend(behave_lines)
    card.write_text("\n".join(lines) + "\n")
    return card


def make_product(folder: Path, files: dict[str, str] | None = None) -> Path:
    folder.mkdir(parents=True, exist_ok=True)
    for relative, text in (files or {}).items():
        target = folder / relative
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(text)
    return folder


def snapshot(root: Path) -> dict[str, tuple]:
    """Every path under `root` with what it holds: bytes for a file, the target for a link."""
    found: dict[str, tuple] = {}
    if not root.is_dir():
        return found
    for path in sorted(root.rglob("*")):
        relative = path.relative_to(root).as_posix()
        if path.is_symlink():
            found[relative] = ("link", os.readlink(path))
        elif path.is_dir():
            found[relative] = ("dir",)
        else:
            found[relative] = ("file", path.read_bytes())
    return found


def card_bytes(root: Path) -> dict[Path, bytes]:
    return {card: card.read_bytes() for card in sorted(root.rglob("project.md"))}


def installer_log(scene: Scene) -> Path:
    return scene.root / "installer.log"


def _environment(
    scene: Scene, env_home: Path | None = None, installer_status: int = 0
) -> dict[str, str]:
    return {
        "PATH": os.environ["PATH"],
        "HOME": str(env_home or scene.home),
        "KENSAIAPP_PINS_HOME": str(scene.root / "pins"),
        "PIN_RUN_SH": str(_PIN_RUN_SH),
        "INSTALLER_LOG": str(installer_log(scene)),
        "INSTALLER_STATUS": str(installer_status),
        **_GIT_IDENTITY,
    }


def _copy_package_modules(tools: Path) -> None:
    for relative in _PACKAGE_MODULES:
        (tools / relative).parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(_TOOLS_DIR / relative, tools / relative)


def run_wrapper(
    scene: Scene,
    *command: str,
    cwd: Path | None = None,
    env_home: Path | None = None,
    installer_status: int = 0,
):
    return subprocess.run(
        ["bash", str(scene.wrapper), *command],
        cwd=str(cwd or scene.instance),
        capture_output=True,
        text=True,
        env=_environment(scene, env_home, installer_status),
    )


def run_check(
    scene: Scene,
    launcher: str,
    *launch_args: str,
    definition_project: str = "",
    cwd: Path | None = None,
    process_cwd: Path | None = None,
    env_home: Path | None = None,
    installer: str = _RECORDING_INSTALLER,
    installer_status: int = 0,
):
    """Call `pin_start_checks` as a launch would, and assert no card changed (CP-1221).

    `installer` is the function the list is handed to run the install: the recording one by
    default, `_REAL_INSTALLER` for a case that installs for real.

    `cwd` is the working directory handed to the list as its argument, and the process runs there
    too unless `process_cwd` moves it; `env_home` likewise moves the process's own `HOME` away
    from the home the list is handed. Both exist so a case can tell the list's arguments apart
    from the environment it runs in."""
    working_dir = cwd or scene.instance
    cards_before = card_bytes(scene.root)
    result = run_wrapper(
        scene,
        "pin_start_checks",
        str(scene.core),
        launcher,
        str(working_dir),
        str(scene.home),
        definition_project,
        installer,
        *launch_args,
        cwd=process_cwd or working_dir,
        env_home=env_home,
        installer_status=installer_status,
    )
    assert card_bytes(scene.root) == cards_before
    return result


def words_outside_paths(stderr: str) -> str:
    """The stderr text with every path-shaped token removed, so a fact a message must state in
    its own words is not found inside the card's or the product's path instead."""
    return " ".join(token for token in stderr.split() if "/" not in token)


def names(text: str, word: str) -> bool:
    return re.search(rf"(?<![\w-]){re.escape(word)}(?![\w-])", text) is not None


def assert_silent_pass(result) -> None:
    assert result.returncode == 0, result.stderr
    assert result.stdout == ""
    assert result.stderr == ""


# --- the hook, seen through launchers (layer 5) ---

# A stub launcher named after a real one: it enters the pin, records that it started, and then
# runs the nested launches `STUB_NESTED` lists, one `<launcher> <arguments>` per line, recording
# the status of any that stops.
_NAMED_STUB = """#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd -P)"
SCRIPT_PATH="${SCRIPT_DIR}/$(basename "${BASH_SOURCE[0]}")"
CORE_DIR="$(cd "${SCRIPT_DIR}/../.." && pwd -P)"

source "${CORE_DIR}/tools/pin_run.sh"
__ENTER__ "${CORE_DIR}" "${SCRIPT_PATH}" "$@" || exit $?

echo "$(basename "${SCRIPT_DIR}") $*" >> "${STUB_RECORD}"

# The nested launches get no list of their own, or each would start the list again.
nested_lines="${STUB_NESTED:-}"
unset STUB_NESTED

while IFS= read -r nested; do
  [ -n "${nested}" ] || continue
  # Word splitting is the point: a nested line is a launcher name and its arguments.
  bash "${CORE_DIR}/launchers/${nested%% *}/launcher.sh" ${nested#* } \
    || echo "nested ${nested} stopped with $?" >> "${STUB_RECORD}"
done <<< "${nested_lines}"
"""

_STUB_LAUNCHERS = {
    "walk": "pin_enter",
    "build-idea": "pin_enter_renewing",
    "product-card": "pin_enter",
    "product-skeleton": "pin_enter",
    "companion-self-answer": "pin_enter",
}


@dataclass(frozen=True)
class Launch:
    result: subprocess.CompletedProcess
    started: list[str]


def _launch_environment(tmp_path: Path, record: Path, **extra: str) -> dict[str, str]:
    return {
        "PATH": os.environ["PATH"],
        "HOME": str(tmp_path),
        "KENSAIAPP_PINS_HOME": str(tmp_path / "pins"),
        "STUB_RECORD": str(record),
        **_GIT_IDENTITY,
        **extra,
    }
