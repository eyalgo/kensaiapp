"""Tests for the start-of-run list in `pin_run.sh`: the integration cases.

Tests for the start-of-run list in `pin_run.sh` — `pin_start_checks` and its Behave check.

Layer 1 (unit): a bash wrapper sources the real `pin_run.sh` under `set -euo pipefail` and calls one
function. The installer the check is handed is a recording shell function the wrapper defines, so
a case sees what the check asked the install to do and nothing is installed. The core, the
instance root, the card, the product and the home it is given are folders under `tmp_path`, and the
core holds a copy of `core/templates/behave-starter/`. The environment each subprocess gets is built
here from `PATH`, plus a `HOME` and a `KENSAIAPP_PINS_HOME` under `tmp_path` and a fixed git identity,
so nothing reads or writes the real home and no commit takes its author from the machine. Project
names are scratch words.

Layer 5 (end to end): the real installer, the real tool and the real commit builder run in scratch
git repositories whose hooks are the real `core/githooks`; the core of such a case also holds the
tool, the builder and the runner they go through (`with_real_tooling`).

Every case that runs the list goes through `run_check`, which asserts every `project.md` under the
scratch root holds the bytes it held before the call (CP-1221), so no case carries that assertion
by hand.

The four case tests named in the change's request keep their names: the seal selects them by name at
the commit the change was cut from.

The end-to-end cases are in `tests/e2e/test_start_checks_end_to_end.py`, and the helpers both
files share in `testing/start_checks_scenes.py`.
"""

from __future__ import annotations

import os
import re
import shutil
import subprocess
from pathlib import Path

import pytest

from testing.instance_root_probe import ProbeFiles, takes_instance_root
from testing.launcher_scripts import launcher_script, launcher_scripts
from testing.start_checks_scenes import (
    Scene,
    _CORE_DIR,
    _DEFINITION_LAUNCHERS,
    _FOLDER,
    _INSTANCE_ROOT_FLAG,
    _PIN_RUN_SH,
    _STOP_MESSAGE_LINES,
    _UNDECIDED_TEMPLATE_LINE,
    assert_silent_pass,
    installer_log,
    make_product,
    make_scene,
    names,
    run_check,
    run_wrapper,
    snapshot,
    words_outside_paths,
    write_card,
)


# The card's Behave line. It is written here, in each test file, rather than in
# `testing/start_checks_scenes.py`: the chain's tests hold the label to the files that may read it,
# and a test file is one of them.
def behave_line(value: str) -> str:
    return f"**Behave:** {value}"


_LAUNCHERS_DIR = _CORE_DIR / "launchers"
_INHERITING_LAUNCHERS = ("companion-self-answer", "product-skeleton")


def installer_calls(scene: Scene) -> list[str]:
    log = installer_log(scene)
    return log.read_text().splitlines() if log.exists() else []


def assert_stopped_naming_the_architecture_run(result, project: str) -> None:
    assert result.returncode == 1
    assert result.stdout == ""
    # The card's path holds the project too, so the name is looked for outside every path.
    assert names(words_outside_paths(result.stderr), project)
    assert "product-architecture" in result.stderr
    assert len(result.stderr.splitlines()) == _STOP_MESSAGE_LINES


def expected_call(scene: Scene, launcher: str, project: str, product: Path) -> str:
    """The one call the check makes to the installer it is handed."""
    return (
        f"{scene.core} --starter {scene.core}/templates/behave-starter "
        f"--into {product}/{_FOLDER} --project {project} --launch {launcher}"
    )


class TestTheFourCases:
    def test_case_no_behave_line_halts_naming_the_architecture_run(self, tmp_path):
        scene = make_scene(tmp_path)
        write_card(scene.instance, "demo", [])
        make_product(scene.product(), {"README.md": "mine\n"})
        product_before = snapshot(scene.product())

        result = run_check(scene, "walk", "demo")

        assert_stopped_naming_the_architecture_run(result, "demo")
        assert "no **Behave:** line" in result.stderr
        assert snapshot(scene.product()) == product_before

    def test_case_template_undecided_line_halts_naming_the_architecture_run(self, tmp_path):
        scene = make_scene(tmp_path)
        write_card(
            scene.instance,
            "demo",
            [behave_line(f"{_UNDECIDED_TEMPLATE_LINE}  <!-- whether the product needs Behave -->")],
        )
        make_product(scene.product(), {"README.md": "mine\n"})
        product_before = snapshot(scene.product())

        result = run_check(scene, "walk", "demo")

        assert_stopped_naming_the_architecture_run(result, "demo")
        assert f'"{_UNDECIDED_TEMPLATE_LINE}"' in result.stderr
        assert "no **Behave:** line" not in result.stderr
        assert snapshot(scene.product()) == product_before

    def test_case_behave_installs_the_starter_and_keeps_an_existing_file(self, tmp_path):
        scene = make_scene(tmp_path)
        write_card(scene.instance, "demo", [behave_line("behave")])
        make_product(
            scene.product(),
            {"README.md": "the product's own readme\n", "src/code.py": "x\n"},
        )
        product_before = snapshot(scene.product())

        result = run_check(scene, "walk", "demo")

        assert_silent_pass(result)
        assert installer_calls(scene) == [expected_call(scene, "walk", "demo", scene.product())]
        assert snapshot(scene.product()) == product_before

    def test_case_none_with_a_reason_passes_and_writes_nothing(self, tmp_path):
        scene = make_scene(tmp_path)
        write_card(scene.instance, "demo", [behave_line("none — a test card")])
        make_product(scene.product(), {"README.md": "mine\n", "src/code.py": "x\n"})
        product_before = snapshot(scene.product())

        result = run_check(scene, "walk", "demo")

        assert_silent_pass(result)
        assert snapshot(scene.product()) == product_before


class TestWhatCountsAsAMadeCall:
    @pytest.mark.parametrize(
        "behave_lines",
        [
            pytest.param([behave_line("none — <reason>")], id="literal-reason-placeholder"),
            pytest.param([behave_line("none")], id="bare-none"),
            pytest.param(["**Behave:**"], id="empty-value"),
            pytest.param([behave_line("yes")], id="yes"),
            pytest.param([behave_line("none —    ")], id="dash-then-only-blanks"),
            pytest.param([behave_line("none - x")], id="ascii-hyphen"),
            pytest.param(
                [behave_line("behave"), behave_line("none — x")], id="two-lines"
            ),
        ],
    )
    def test_undecided_values_halt(self, tmp_path, behave_lines):
        scene = make_scene(tmp_path)
        write_card(scene.instance, "demo", behave_lines)
        make_product(scene.product(), {"README.md": "mine\n"})
        product_before = snapshot(scene.product())

        result = run_check(scene, "walk", "demo")

        assert_stopped_naming_the_architecture_run(result, "demo")
        assert snapshot(scene.product()) == product_before

    def test_two_behave_lines_say_how_many(self, tmp_path):
        scene = make_scene(tmp_path)
        write_card(scene.instance, "demo", [behave_line("behave"), behave_line("none — x")])
        make_product(scene.product())

        result = run_check(scene, "walk", "demo")

        assert result.returncode == 1
        # Outside the paths: a scratch folder's own name can hold a standalone 2.
        assert names(words_outside_paths(result.stderr), "2")

    def test_value_stops_at_the_inline_comment(self, tmp_path):
        scene = make_scene(tmp_path)
        write_card(scene.instance, "demo", [behave_line("behave   <!-- note -->")])
        make_product(scene.product())

        result = run_check(scene, "walk", "demo")

        assert result.returncode == 0, result.stderr
        assert installer_calls(scene) == [expected_call(scene, "walk", "demo", scene.product())]


class TestTheInstall:
    def test_a_non_zero_installer_status_is_the_checks_status(self, tmp_path):
        scene = make_scene(tmp_path)
        write_card(scene.instance, "demo", [behave_line("behave")])
        make_product(scene.product())

        result = run_check(scene, "walk", "demo", installer_status=3)

        assert result.returncode == 3
        assert len(installer_calls(scene)) == 1

    def test_empty_product_receives_the_starter_through_the_installer(self, tmp_path):
        scene = make_scene(tmp_path)
        write_card(scene.instance, "demo", [behave_line("behave")])
        make_product(scene.product())

        result = run_check(scene, "walk", "demo")

        assert_silent_pass(result)
        assert installer_calls(scene) == [expected_call(scene, "walk", "demo", scene.product())]

    @pytest.mark.parametrize("kind", ["home-prefix", "relative", "absolute"])
    def test_product_path_with_home_prefix_installs_under_the_handed_home(self, tmp_path, kind):
        scene = make_scene(tmp_path)
        written, folder = {
            "home-prefix": ("~/handed", scene.home / "handed"),
            "relative": ("handed", scene.instance / "handed"),
            "absolute": (str(tmp_path / "elsewhere"), tmp_path / "elsewhere"),
        }[kind]
        write_card(scene.instance, "demo", [behave_line("behave")], product_path=written)
        make_product(folder)

        result = run_check(scene, "walk", "demo")

        assert result.returncode == 0, result.stderr
        assert installer_calls(scene) == [expected_call(scene, "walk", "demo", folder)]

    # An existing `.behave` is handed to the installer too, which stops the launch on a path in it
    # the product's work tree holds uncommitted or ignores, and otherwise leaves it as it is.
    @pytest.mark.parametrize("setup", ["a-folder", "a-file", "a-link", "a-dangling-link"])
    def test_existing_setup_is_handed_to_the_installer(self, tmp_path, setup):
        scene = make_scene(tmp_path)
        write_card(scene.instance, "demo", [behave_line("behave")])
        make_product(scene.product(), {"README.md": "mine\n"})
        present = scene.product() / _FOLDER
        if setup == "a-folder":
            present.mkdir()
        elif setup == "a-file":
            present.write_text("not a folder\n")
        elif setup == "a-link":
            (scene.product() / "elsewhere").mkdir()
            os.symlink("elsewhere", present)
        else:
            os.symlink("nowhere", present)
        product_before = snapshot(scene.product())

        result = run_check(scene, "walk", "demo")

        assert_silent_pass(result)
        assert installer_calls(scene) == [expected_call(scene, "walk", "demo", scene.product())]
        assert snapshot(scene.product()) == product_before

    def test_existing_setup_under_dry_run_is_handed_to_the_installer_and_takes_its_status(
        self, tmp_path
    ):
        scene = make_scene(tmp_path)
        write_card(scene.instance, "demo", [behave_line("behave")])
        make_product(scene.product(), {f"{_FOLDER}/README.md": "mine\n"})

        result = run_check(scene, "walk", "demo", "--dry-run", installer_status=1)

        assert result.returncode == 1
        assert installer_calls(scene) == [expected_call(scene, "walk", "demo", scene.product())]

    def test_a_root_features_does_not_decide(self, tmp_path):
        scene = make_scene(tmp_path)
        write_card(scene.instance, "demo", [behave_line("behave")])
        make_product(scene.product(), {"features/mine.feature": "Feature: mine\n"})

        result = run_check(scene, "walk", "demo")

        assert_silent_pass(result)
        assert installer_calls(scene) == [expected_call(scene, "walk", "demo", scene.product())]

    @pytest.mark.parametrize(
        "product_path", ["ghost", None], ids=["folder-missing", "card-names-no-folder"]
    )
    # CP-1220: "Every other case is as stated above", so a dry run says the same one line.
    @pytest.mark.parametrize(
        "launch_args", [("demo",), ("demo", "--dry-run")], ids=["launch", "dry-run"]
    )
    def test_missing_product_folder_installs_nothing(self, tmp_path, product_path, launch_args):
        scene = make_scene(tmp_path)
        write_card(scene.instance, "demo", [behave_line("behave")], product_path=product_path)
        instance_before = snapshot(scene.instance)

        result = run_check(scene, "walk", *launch_args)

        assert result.returncode == 0, result.stderr
        assert len(result.stderr.splitlines()) == 1
        assert installer_calls(scene) == []
        assert snapshot(scene.instance) == instance_before
        assert not (scene.instance / "ghost").exists()

    def test_dry_run_calls_no_installer_and_says_it_would_install_and_commit_on_main(
        self, tmp_path
    ):
        scene = make_scene(tmp_path)
        write_card(scene.instance, "demo", [behave_line("behave")])
        write_card(scene.instance, "undecided", [], product_path="prod")
        make_product(scene.product(), {"README.md": "mine\n"})
        product_before = snapshot(scene.product())

        would = run_check(scene, "walk", "demo", "--dry-run")
        stopped = run_check(scene, "walk", "undecided", "--dry-run")

        assert would.returncode == 0, would.stderr
        assert len(would.stderr.splitlines()) == 1
        assert names(words_outside_paths(would.stderr), "demo")
        assert _FOLDER in would.stderr
        assert "commit it on main" in would.stderr
        assert installer_calls(scene) == []
        assert snapshot(scene.product()) == product_before
        assert_stopped_naming_the_architecture_run(stopped, "undecided")

    def test_missing_starter_in_the_core_halts_naming_the_folder(self, tmp_path):
        scene = make_scene(tmp_path)
        shutil.rmtree(scene.core / "templates" / "behave-starter")
        write_card(scene.instance, "demo", [behave_line("behave")])
        make_product(scene.product(), {"README.md": "mine\n"})
        product_before = snapshot(scene.product())

        result = run_check(scene, "walk", "demo")

        assert result.returncode == 1
        assert str(scene.core / "templates" / "behave-starter") in result.stderr
        assert installer_calls(scene) == []
        assert snapshot(scene.product()) == product_before


class TestWhichLaunchesAreChecked:
    @pytest.mark.parametrize("launcher", _DEFINITION_LAUNCHERS)
    @pytest.mark.parametrize(
        "behave_lines", [[], [behave_line("behave")]], ids=["undecided", "behave"]
    )
    def test_definition_launchers_are_never_checked(self, tmp_path, launcher, behave_lines):
        scene = make_scene(tmp_path)
        write_card(scene.instance, "demo", behave_lines)
        make_product(scene.product(), {"README.md": "mine\n"})
        before = snapshot(scene.root)

        result = run_check(scene, launcher, "demo")

        assert_silent_pass(result)
        assert snapshot(scene.root) == before

    @pytest.mark.parametrize(
        ("launcher", "launch_args"),
        [
            pytest.param("skill", ["development-specs", "demo"], id="skill"),
            pytest.param("change", [], id="change-without-an-argument"),
            pytest.param("an-unknown-launcher", ["demo"], id="unknown-launcher"),
            pytest.param("change", ["ghost"], id="change-with-no-card"),
            pytest.param("walk", ["demo", "--stop"], id="stop"),
            pytest.param("walk", ["../demo"], id="dotted-project"),
            pytest.param("walk", ["a/b"], id="slashed-project"),
            pytest.param(
                "walk", [_INSTANCE_ROOT_FLAG, "elsewhere", "demo"], id="walk-takes-no-root-flag"
            ),
        ],
    )
    def test_launches_that_are_not_checked_pass_silently(self, tmp_path, launcher, launch_args):
        scene = make_scene(tmp_path)
        undecided = []
        write_card(scene.instance, "demo", undecided)
        write_card(scene.instance, "../demo", undecided, product_path=None)
        write_card(scene.instance, "a/b", undecided, product_path=None)
        write_card(scene.instance / "elsewhere", "demo", undecided)
        make_product(scene.product(), {"README.md": "mine\n"})
        before = snapshot(scene.root)

        result = run_check(scene, launcher, *launch_args)

        assert_silent_pass(result)
        assert snapshot(scene.root) == before

    def test_launches_that_name_a_project_are_checked(self, tmp_path):
        scene = make_scene(tmp_path)
        write_card(scene.instance, "demo", [], product_path=None)

        cold_read = run_check(scene, "cold-read", "some-skill", "--project", "demo")

        assert_stopped_naming_the_architecture_run(cold_read, "demo")

    @pytest.mark.parametrize(
        ("launcher", "launch_args"),
        [
            pytest.param("companion-self-answer", ["demo", "FDR"], id="companion-self-answer"),
            pytest.param("product-skeleton", ["demo"], id="product-skeleton"),
        ],
    )
    @pytest.mark.parametrize("root_form", ["absolute", "relative-to-cwd"])
    def test_instance_root_flag_moves_where_the_card_is_read(
        self, tmp_path, launcher, launch_args, root_form
    ):
        scene = make_scene(tmp_path)
        other = scene.instance / "other"
        write_card(scene.instance, "demo", [behave_line("none — in the cwd")])
        write_card(other, "demo", [], product_path=None)
        given = str(other) if root_form == "absolute" else "other"

        result = run_check(scene, launcher, _INSTANCE_ROOT_FLAG, given, *launch_args)

        assert_stopped_naming_the_architecture_run(result, "demo")

    def test_cold_read_reads_the_project_its_launcher_reads(self, tmp_path):
        # CP-1212: "the card the launcher itself reads". cold-read's own parse takes every
        # `--project <value>` pair in turn, so a repeated flag leaves the last value standing.
        scene = make_scene(tmp_path)
        write_card(scene.instance, "made", [behave_line("none — a test card")], product_path=None)
        write_card(scene.instance, "undecided", [], product_path=None)

        last_undecided = run_check(
            scene, "cold-read", "some-skill", "--project", "made", "--project", "undecided"
        )
        last_made = run_check(
            scene, "cold-read", "some-skill", "--project", "undecided", "--project", "made"
        )

        assert_stopped_naming_the_architecture_run(last_undecided, "undecided")
        assert_silent_pass(last_made)

    def test_the_list_reads_cwd_and_home_only_from_its_arguments(self, tmp_path):
        # Sub-job A: it "reads the environment only through these arguments". The process runs
        # somewhere else, under a HOME of its own, and each of those holds what a misreading
        # would act on: an undecided card in the process's folder, a product under its HOME.
        scene = make_scene(tmp_path)
        write_card(scene.instance, "demo", [behave_line("behave")], product_path="~/handed")
        handed = make_product(scene.home / "handed")
        process_dir = tmp_path / "process-cwd"
        write_card(process_dir, "demo", [], product_path=None)
        env_home = tmp_path / "process-home"
        env_product = make_product(env_home / "handed")

        result = run_check(scene, "walk", "demo", process_cwd=process_dir, env_home=env_home)

        assert result.returncode == 0, result.stderr
        assert installer_calls(scene) == [expected_call(scene, "walk", "demo", handed)]
        assert snapshot(env_product) == {}

    def test_inherited_definition_exemption_covers_only_two_launchers(self, tmp_path):
        scene = make_scene(tmp_path)
        write_card(scene.instance, "demo", [], product_path=None)

        answer = run_check(scene, "companion-self-answer", "demo", "FDR", definition_project="demo")
        skeleton = run_check(scene, "product-skeleton", "demo", definition_project="demo")
        walk = run_check(scene, "walk", "demo", definition_project="demo")
        other_project = run_check(
            scene, "companion-self-answer", "demo", "FDR", definition_project="another"
        )

        assert_silent_pass(answer)
        assert_silent_pass(skeleton)
        assert_stopped_naming_the_architecture_run(walk, "demo")
        assert_stopped_naming_the_architecture_run(other_project, "demo")

    @pytest.mark.parametrize(
        "launch_args",
        [
            pytest.param(["--keep-awake", "p"], id="keep-awake-first"),
            pytest.param(["--dry-run", "p"], id="dry-run-first"),
            pytest.param(["--keep-awake", "--dry-run", "p"], id="two-flags-first"),
            pytest.param(["--dry-run", "--dry-run", "p"], id="repeated-flag-first"),
            pytest.param([_INSTANCE_ROOT_FLAG, "other", "--keep-awake", "p"], id="root-then-flag"),
            pytest.param(["", "p"], id="empty-word-first"),
            pytest.param(["p"], id="project-only"),
            pytest.param(["p", "--keep-awake"], id="project-then-keep-awake"),
            pytest.param(["p", "--dry-run"], id="project-then-dry-run"),
        ],
    )
    def test_product_card_project_is_read_past_any_flag(self, tmp_path, launch_args):
        # CP-1249, CP-1252: the launcher's one bare word names the project wherever it stands.
        scene = make_scene(tmp_path)

        result = run_wrapper(scene, "_pin_launch_project", "product-card", *launch_args)

        assert result.returncode == 0, result.stderr
        assert result.stdout == "p\n"

    @pytest.mark.parametrize(
        "launch_args",
        [
            pytest.param([], id="no-arguments"),
            pytest.param(["--keep-awake", "--dry-run"], id="flags-only"),
            pytest.param(["", "--dry-run"], id="empty-word-and-flag"),
        ],
    )
    def test_a_product_card_launch_with_no_bare_word_names_no_project(self, tmp_path, launch_args):
        # The arm returns nothing when no word is left, so the launcher's own refusal stands.
        scene = make_scene(tmp_path)

        result = run_wrapper(scene, "_pin_launch_project", "product-card", *launch_args)

        assert result.returncode == 0, result.stderr
        assert result.stdout == ""

    @pytest.mark.parametrize("launcher", ["walk", "change"])
    def test_other_launchers_still_name_no_project_past_a_flag(self, tmp_path, launcher):
        # CP-1254: the other first-positional launchers keep their lookup.
        scene = make_scene(tmp_path)

        result = run_wrapper(scene, "_pin_launch_project", launcher, "--dry-run", "p")

        assert result.returncode == 0, result.stderr
        assert result.stdout == ""

    @pytest.mark.parametrize(
        "behave_lines", [[], [behave_line("behave")]], ids=["undecided", "behave"]
    )
    def test_a_product_card_launch_is_never_stopped_in_any_flag_order(self, tmp_path, behave_lines):
        # CP-1251: the launcher is a definition launcher, whatever its argument order.
        scene = make_scene(tmp_path)
        write_card(scene.instance, "demo", behave_lines, product_path=None)
        before = snapshot(scene.root)

        result = run_check(scene, "product-card", "--keep-awake", "demo")

        assert_silent_pass(result)
        assert snapshot(scene.root) == before

    @pytest.mark.parametrize("launcher", ["walk", "change"])
    def test_walk_and_change_on_their_own_are_still_stopped_over_an_undecided_card(
        self, tmp_path, launcher
    ):
        # CP-1253: outside a definition launch, the exemption reaches neither.
        scene = make_scene(tmp_path)
        write_card(scene.instance, "demo", [behave_line(_UNDECIDED_TEMPLATE_LINE)])

        result = run_check(scene, launcher, "demo")

        assert_stopped_naming_the_architecture_run(result, "demo")


def _usage_project_argument(launcher_source: str) -> str:
    """What a launcher's own `usage` text says about a project: `first`, `flag` or `none`."""
    found = re.search(
        r"usage: (?:<CORE>/(?:[\w-]+/)+launcher\.sh|launch-[\w-]+)(?: ([^\n\"]*))?",
        launcher_source,
    )
    assert found, "a launcher states no usage line the table can be held to"
    arguments = (found.group(1) or "").split()
    if "--project <project>" in (found.group(1) or ""):
        return "flag"
    if arguments and arguments[0] == "<project>":
        return "first"
    return "none"


def _project_table_mismatches(
    scene: Scene, launcher_sources: list[Path], core_dir: Path, scratch: Path
) -> list[str]:
    """Where the start-of-run list's tables disagree with the launchers `launcher_sources`, which
    sit in `core_dir`: on the project a launch names, and on taking `--instance-root`."""
    mismatches: list[str] = []

    for source in launcher_sources:
        name = source.parent.name
        text = source.read_text()
        first = run_wrapper(scene, "_pin_launch_project", name, "probeproject").stdout.strip()
        flagged = run_wrapper(
            scene, "_pin_launch_project", name, "a-skill", "--project", "probeproject"
        ).stdout.strip()
        read = (
            "first"
            if first == "probeproject"
            else "flag"
            if flagged == "probeproject"
            else "none"
        )
        if read != _usage_project_argument(text):
            usage = _usage_project_argument(text)
            mismatches.append(f"{name}: the list reads {read}; its usage says {usage}")

        root = run_wrapper(
            scene,
            "_pin_launch_instance_root",
            name,
            "/probe/cwd",
            _INSTANCE_ROOT_FLAG,
            "/probe/other",
            "probeproject",
        ).stdout.strip()
        takes_root_flag = takes_instance_root(
            source, core_dir, scratch / name, run=subprocess.run, files=ProbeFiles()
        )
        if root != ("/probe/other" if takes_root_flag else "/probe/cwd"):
            mismatches.append(
                f"{name}: root {root!r}; its launch takes the flag: {takes_root_flag}"
            )

    return mismatches


# A launcher that takes the leading pair through a parse of its own, under a name the start-of-run
# table does not hold, with a usage line that names no project.
_UNLISTED_FLAG_TAKER = """#!/usr/bin/env bash
# usage: <CORE>/launchers/unlisted/launcher.sh [--instance-root <dir>] <skill>
set -euo pipefail
CORE_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
source "$CORE_DIR/tools/pin_run.sh"
pin_enter "$CORE_DIR" "${BASH_SOURCE[0]}" "$@" || exit $?
case "${1:-}" in
  --instance-root)
    cd "$2"
    shift 2
    ;;
esac
"""


class TestTheProjectTableMatchesTheLaunchers:
    def test_the_project_table_matches_every_launchers_own_usage(self, tmp_path):
        scene = make_scene(tmp_path)
        launcher_sources = launcher_scripts(_CORE_DIR)
        assert launcher_script(_CORE_DIR, "product-skeleton") in launcher_sources

        mismatches = _project_table_mismatches(
            scene, launcher_sources, _CORE_DIR, tmp_path / "probes"
        )

        assert mismatches == []

    def test_a_flag_taking_launcher_left_out_of_the_table_is_a_mismatch(self, tmp_path):
        scene = make_scene(tmp_path)
        core = tmp_path / "scratch-core"
        (core / "tools").mkdir(parents=True)
        shutil.copy2(_PIN_RUN_SH, core / "tools" / "pin_run.sh")
        parser = Path("kensai/domain/pin_arguments.sh")
        (core / "tools" / parser).parent.mkdir(parents=True)
        shutil.copy2(_CORE_DIR / "tools" / parser, core / "tools" / parser)
        launcher = core / "launchers" / "unlisted" / "launcher.sh"
        launcher.parent.mkdir(parents=True)
        launcher.write_text(_UNLISTED_FLAG_TAKER)

        mismatches = _project_table_mismatches(scene, [launcher], core, tmp_path / "probes")

        (mismatch,) = mismatches
        assert mismatch.startswith("unlisted: root ")

    def test_every_exempted_or_inheriting_name_is_a_launcher_on_disk(self):
        for name in (*_DEFINITION_LAUNCHERS, *_INHERITING_LAUNCHERS):
            assert launcher_script(_CORE_DIR, name).is_file(), name
