"""Tests for the start-of-run list in `pin_run.sh`: the end-to-end cases, the real installer and
the hook seen through the real launchers.

The module docstring of `tests/integration/test_start_checks.py` describes both layers, and
`testing/start_checks_scenes.py` holds the helpers both files share.
"""

from __future__ import annotations

import shutil
import subprocess
from pathlib import Path

import pytest

import pin
from testing.launcher_scripts import launcher_script
from testing.pin_run_scenes import (
    _LOCKED_PYTHON_SH,
    _REPO_ROOT,
    _ROOT_LOCK_FILES,
    _hosts_python_version,
    _init_pin_run_host,
)

from testing.start_checks_scenes import (
    Launch,
    Scene,
    _CORE_DIR,
    _DEFINITION_LAUNCHERS,
    _FOLDER,
    _GITHOOKS_DIR,
    _INSTANCE_ROOT_FLAG,
    _NAMED_STUB,
    _STARTER_DIR,
    _STOP_MESSAGE_LINES,
    _STUB_LAUNCHERS,
    _TOOLS_DIR,
    _TOOL_MODULES,
    _UNDECIDED_TEMPLATE_LINE,
    _copy_package_modules,
    _launch_environment,
    assert_silent_pass,
    card_bytes,
    make_product,
    make_scene,
    names,
    run_check,
    snapshot,
    words_outside_paths,
    write_card,
)


# The card's Behave line. It is written here, in each test file, rather than in
# `testing/start_checks_scenes.py`: the chain's tests hold the label to the files that may read it,
# and a test file is one of them.
def behave_line(value: str) -> str:
    return f"**Behave:** {value}"


_REAL_INSTALLER = "_pin_install_behave_starter"


def with_real_tooling(scene: Scene) -> Scene:
    """Give the scene's core the tool, the builder and the runner the real installer goes
    through, and its instance root the files that runner reads."""
    tools = scene.core / "tools"
    tools.mkdir(parents=True, exist_ok=True)
    for name in _TOOL_MODULES:
        shutil.copy2(_TOOLS_DIR / f"{name}.py", tools / f"{name}.py")
    _copy_package_modules(tools)
    shutil.copy2(_LOCKED_PYTHON_SH, tools / "locked_python.sh")
    for name in _ROOT_LOCK_FILES:
        shutil.copy2(_REPO_ROOT / name, scene.root / name)
    (scene.root / ".python-version").write_text(_hosts_python_version())
    return scene


def git(folder: Path, *args: str) -> str:
    return subprocess.run(
        ["git", "-C", str(folder), "-c", "user.name=t", "-c", "user.email=t@example.com",
         "-c", "commit.gpgsign=false", *args],
        capture_output=True, text=True, check=True,
    ).stdout


def make_repository(folder: Path, *, hooks: Path = _GITHOOKS_DIR) -> Path:
    """A git repository on `main` with one commit, whose hooks are `hooks`."""
    make_product(folder, {"README.md": "mine\n"})
    git(folder, "init", "-q", "-b", "main")
    git(folder, "add", "README.md")
    git(folder, "commit", "-q", "-m", "seed")
    git(folder, "config", "core.hooksPath", str(hooks))
    return folder


def refusing_hooks(root: Path) -> Path:
    hooks = root / "refusing-hooks"
    hooks.mkdir()
    hook = hooks / "commit-msg"
    hook.write_text("#!/bin/sh\necho 'the scratch hook refuses every message' >&2\nexit 1\n")
    hook.chmod(0o755)
    return hooks


def staged_names(folder: Path) -> set[str]:
    return set(git(folder, "diff", "--cached", "--name-only").split())


def starter_files() -> dict[str, bytes]:
    return {
        path.relative_to(_STARTER_DIR).as_posix(): path.read_bytes()
        for path in sorted(_STARTER_DIR.rglob("*"))
        if path.is_file()
    }


def worktree_files(product: Path) -> dict[str, tuple]:
    """What the product holds, `.git` apart."""
    return {k: v for k, v in snapshot(product).items() if not k.startswith(".git")}


def real_scene(tmp_path: Path, *, hooks: Path = _GITHOOKS_DIR) -> Scene:
    """A scene whose product is a git repository on `main` and whose core holds the real tool."""
    scene = with_real_tooling(make_scene(tmp_path))
    write_card(scene.instance, "demo", [behave_line("behave")])
    make_repository(scene.product(), hooks=hooks)
    return scene


def run_real(scene: Scene):
    return run_check(scene, "walk", "demo", installer=_REAL_INSTALLER)


class TestTheRealInstall:
    def test_installs_the_folder_byte_identical_and_adds_exactly_one_new_commit_on_main(
        self, tmp_path
    ):
        scene = real_scene(tmp_path)
        product = scene.product()
        before = git(product, "rev-parse", "HEAD").strip()

        result = run_real(scene)

        assert result.returncode == 0, result.stderr
        assert result.stdout == ""
        for relative, content in starter_files().items():
            assert (product / _FOLDER / relative).read_bytes() == content
        assert git(product, "rev-list", "--count", f"{before}..HEAD").strip() == "1"
        assert git(product, "rev-parse", "HEAD~1").strip() == before
        changed = set(git(product, "diff", "--name-only", "HEAD~1", "HEAD").split())
        assert changed == {f"{_FOLDER}/{relative}" for relative in starter_files()}
        message = git(product, "log", "-1", "--format=%B")
        assert "Role: Product" in message
        assert "Surface: behave-check" in message
        assert "Co-Authored-By:" not in message
        assert git(product, "branch", "--show-current").strip() == "main"

    def test_the_install_line_names_project_product_folder_main_and_the_short_id(self, tmp_path):
        scene = real_scene(tmp_path)
        product = scene.product()

        result = run_real(scene)

        (line,) = result.stderr.splitlines()
        assert line.startswith("walk:")
        short_id = git(product, "rev-parse", "--short", "HEAD").strip()
        for fact in ("demo", str(product), _FOLDER, "main", short_id):
            assert fact in line

    def test_a_path_staged_beforehand_stays_staged_and_is_in_no_commit(self, tmp_path):
        scene = real_scene(tmp_path)
        product = scene.product()
        (product / "other.txt").write_text("other\n")
        git(product, "add", "other.txt")

        result = run_real(scene)

        assert result.returncode == 0, result.stderr
        assert staged_names(product) == {"other.txt"}
        assert "other.txt" not in git(product, "diff", "--name-only", "HEAD~1", "HEAD").split()

    # CP-1242: the one line names the launch, the project, the product folder and the reason.
    # The refusing hook's reason is its own words, read from the builder's captured output.
    _CANNOT_LAND_REASON = {
        "not-a-repository": "no git work tree",
        "feature-x": "feature-x checked out",
        "detached-head": "detached HEAD",
    }

    @pytest.mark.parametrize("reason", ["not-a-repository", "feature-x", "detached-head"])
    def test_product_is_left_as_found_where_no_commit_can_land(self, tmp_path, reason):
        if reason == "not-a-repository":
            scene = with_real_tooling(make_scene(tmp_path))
            write_card(scene.instance, "demo", [behave_line("behave")])
            make_product(scene.product(), {"README.md": "mine\n"})
        else:
            scene = real_scene(tmp_path)
            if reason == "feature-x":
                git(scene.product(), "checkout", "-q", "-b", "feature-x")
            else:
                git(scene.product(), "checkout", "-q", "--detach")
        product = scene.product()
        files_before = worktree_files(product)
        in_repository = reason != "not-a-repository"
        tip_before = git(product, "rev-parse", "HEAD").strip() if in_repository else None
        staged_before = staged_names(product) if in_repository else None

        result = run_real(scene)

        assert result.returncode == 0, result.stderr
        (line,) = result.stderr.splitlines()
        assert line.startswith("walk:")
        assert names(words_outside_paths(line), "demo")
        for fact in (str(product), self._CANNOT_LAND_REASON[reason]):
            assert fact in line, fact
        assert not (product / _FOLDER).exists()
        assert worktree_files(product) == files_before
        if in_repository:
            assert git(product, "rev-parse", "HEAD").strip() == tip_before
            assert staged_names(product) == staged_before

    def test_a_refused_commit_is_undone_and_stops_the_launch_quoting_the_refusal(self, tmp_path):
        scene = real_scene(tmp_path, hooks=refusing_hooks(tmp_path))
        product = scene.product()
        files_before = worktree_files(product)
        tip_before = git(product, "rev-parse", "HEAD").strip()

        result = run_real(scene)

        assert result.returncode == 1
        assert result.stdout == ""
        (line,) = result.stderr.splitlines()
        assert line.startswith("walk:")
        assert "the scratch hook refuses every message" in line
        assert not (product / _FOLDER).exists()
        assert worktree_files(product) == files_before
        assert git(product, "rev-parse", "HEAD").strip() == tip_before
        assert staged_names(product) == set()

    def test_second_launch_after_install_passes_silently(self, tmp_path):
        scene = real_scene(tmp_path)
        assert run_real(scene).returncode == 0
        # What a scenario run leaves in the folder, which the starter's own .gitignore ignores.
        (scene.product() / _FOLDER / ".venv").mkdir()
        (scene.product() / _FOLDER / ".venv" / "pyvenv.cfg").write_text("x\n")
        product_after_install = worktree_files(scene.product())

        second = run_real(scene)

        assert_silent_pass(second)
        assert worktree_files(scene.product()) == product_after_install

    @pytest.mark.parametrize("held", ["untracked", "ignored"])
    def test_a_held_path_in_an_existing_folder_stops_the_launch_naming_it(self, tmp_path, held):
        scene = real_scene(tmp_path)
        product = scene.product()
        assert run_real(scene).returncode == 0
        if held == "ignored":
            (product / ".gitignore").write_text("*.log\n")
            git(product, "add", ".gitignore")
            git(product, "commit", "-q", "--no-verify", "-m", "ignore logs")
            name = f"{_FOLDER}/run.log"
        else:
            name = f"{_FOLDER}/features/mine.feature"
        (product / name).write_text("mine\n")
        files_before = worktree_files(product)
        tip_before = git(product, "rev-parse", "HEAD").strip()

        result = run_real(scene)
        dry_run = run_check(scene, "walk", "demo", "--dry-run", installer=_REAL_INSTALLER)

        assert result.returncode == 1
        assert result.stdout == ""
        (line,) = result.stderr.splitlines()
        assert line.startswith("walk:")
        assert f"{name} ({held})" in line
        assert worktree_files(product) == files_before
        assert git(product, "rev-parse", "HEAD").strip() == tip_before
        assert (dry_run.returncode, dry_run.stderr) == (1, result.stderr)


def _named_host(root: Path) -> Path:
    """A throwaway host whose stub launchers carry real launchers' names and source the real
    `pin_run.sh`; its core holds the Behave starter, so a pin of it does too."""
    _init_pin_run_host(root)
    shutil.copytree(_STARTER_DIR, root / "core" / "templates" / "behave-starter")
    _copy_package_modules(root / "core" / "tools")
    for name in _TOOL_MODULES:
        target = root / "core" / "tools" / f"{name}.py"
        if not target.exists():
            shutil.copy2(_TOOLS_DIR / f"{name}.py", target)
    for name, entry in _STUB_LAUNCHERS.items():
        folder = root / "core" / "launchers" / name
        folder.mkdir(parents=True)
        launcher = folder / "launcher.sh"
        launcher.write_text(_NAMED_STUB.replace("__ENTER__", entry))
        launcher.chmod(0o755)
    return root


def launch(tmp_path: Path, launcher: Path, *launch_args: str, nested: str = "") -> Launch:
    record = tmp_path / "record.txt"
    instance = tmp_path / "instance"
    instance.mkdir(exist_ok=True)
    cards_before = card_bytes(tmp_path)
    result = subprocess.run(
        ["bash", str(launcher), *launch_args],
        cwd=str(instance),
        capture_output=True,
        text=True,
        env=_launch_environment(tmp_path, record, STUB_NESTED=nested),
    )
    assert card_bytes(tmp_path) == cards_before
    started = record.read_text().splitlines() if record.exists() else []
    return Launch(result=result, started=started)


def _pinned_launcher(tmp_path: Path, name: str) -> Path:
    """The stub launcher `name` inside a pin of a throwaway host, so a launch through it decides
    its pin by rule 1 and makes no second one."""
    host = _named_host(tmp_path / "host")
    pins_home = tmp_path / "pins"
    pins_home.mkdir()
    made = pin.make(host, pins_home)
    return made.core / "launchers" / name / "launcher.sh"


def _prepare_instance(tmp_path: Path, behave_lines: list[str], project: str = "p") -> Path:
    instance = tmp_path / "instance"
    write_card(instance, project, behave_lines)
    return make_product(instance / "prod")


class TestTheHook:
    def test_launch_over_an_undecided_card_stops_before_the_agent_starts(self, tmp_path):
        stub = _pinned_launcher(tmp_path, "walk")
        _prepare_instance(tmp_path, [])

        run = launch(tmp_path, stub, "p")

        assert run.result.returncode != 0
        assert "product-architecture" in run.result.stderr
        assert run.started == []

    def test_launch_over_a_made_call_card_starts_without_output(self, tmp_path):
        stub = _pinned_launcher(tmp_path, "walk")
        _prepare_instance(tmp_path, [behave_line("none — a test card")])

        run = launch(tmp_path, stub, "p")

        assert run.result.returncode == 0, run.result.stderr
        assert run.started == ["walk p"]
        assert "Behave" not in run.result.stderr + run.result.stdout

    def test_the_list_runs_once_across_the_reexec(self, tmp_path):
        host = _named_host(tmp_path / "host")
        (tmp_path / "pins").mkdir()
        product = make_repository(_prepare_instance(tmp_path, [behave_line("behave")]))

        run = launch(tmp_path, host / "core" / "launchers" / "walk" / "launcher.sh", "p")

        assert run.result.returncode == 0, run.result.stderr
        assert run.started == ["walk p"]
        assert [line for line in run.result.stderr.splitlines() if str(product) in line] != []
        assert len([line for line in run.result.stderr.splitlines() if str(product) in line]) == 1
        assert (product / _FOLDER).is_dir()
        assert git(product, "log", "-1", "--format=%s").startswith("behave-check:")

    def test_dry_run_without_a_pin_runs_the_list_on_the_early_return(self, tmp_path):
        host = _named_host(tmp_path / "host")
        (tmp_path / "pins").mkdir()
        walk = host / "core" / "launchers" / "walk" / "launcher.sh"
        product = _prepare_instance(tmp_path, [behave_line("behave")])
        product_before = snapshot(product)

        would = launch(tmp_path, walk, "p", "--dry-run")
        write_card(tmp_path / "instance", "undecided", [])
        stopped = launch(tmp_path, walk, "undecided", "--dry-run")

        assert would.result.returncode == 0, would.result.stderr
        assert len([line for line in would.result.stderr.splitlines() if str(product) in line]) == 1
        assert snapshot(product) == product_before
        assert stopped.result.returncode != 0
        assert "product-architecture" in stopped.result.stderr

    def test_the_renewing_entry_runs_the_list(self, tmp_path):
        stub = _pinned_launcher(tmp_path, "build-idea")
        _prepare_instance(tmp_path, [])

        run = launch(tmp_path, stub, "p")

        assert run.result.returncode != 0
        assert "product-architecture" in run.result.stderr
        assert run.started == []

    def test_stop_is_not_stopped_by_the_list(self, tmp_path):
        stub = _pinned_launcher(tmp_path, "walk")
        _prepare_instance(tmp_path, [])

        run = launch(tmp_path, stub, "p", "--stop")

        assert run.result.returncode == 0, run.result.stderr
        assert run.started == ["walk p --stop"]

    def test_a_definition_launch_passes_its_exemption_to_the_two_launches_it_starts(self, tmp_path):
        stub = _pinned_launcher(tmp_path, "product-card")
        _prepare_instance(tmp_path, [])

        run = launch(
            tmp_path,
            stub,
            "p",
            nested="product-skeleton p\ncompanion-self-answer p FDR\nwalk p",
        )

        assert run.result.returncode == 0, run.result.stderr
        assert run.started == [
            "product-card p",
            "product-skeleton p",
            "companion-self-answer p FDR",
            "nested walk p stopped with 1",
        ]
        assert "product-architecture" in run.result.stderr
        assert len(run.result.stderr.splitlines()) == _STOP_MESSAGE_LINES

    @pytest.mark.parametrize(
        "behave_lines",
        [[behave_line(_UNDECIDED_TEMPLATE_LINE)], []],
        ids=["template-undecided-line", "no-behave-line"],
    )
    @pytest.mark.parametrize(
        "launch_args",
        [
            pytest.param(["--keep-awake", "p"], id="keep-awake-first"),
            pytest.param(["--dry-run", "p"], id="dry-run-first"),
            pytest.param(["--keep-awake", "--dry-run", "p"], id="two-flags-first"),
        ],
    )
    def test_a_flag_first_product_card_launch_hands_its_exemption_to_the_two_launches_it_starts(
        self, tmp_path, launch_args, behave_lines
    ):
        # CP-1249, CP-1251, CP-1256: CP-1256 names the template's undecided line as the card.
        stub = _pinned_launcher(tmp_path, "product-card")
        _prepare_instance(tmp_path, behave_lines)

        run = launch(
            tmp_path,
            stub,
            *launch_args,
            nested="product-skeleton p\ncompanion-self-answer p FDR",
        )

        assert run.result.returncode == 0, run.result.stderr
        assert run.started == [
            f"product-card {' '.join(launch_args)}",
            "product-skeleton p",
            "companion-self-answer p FDR",
        ]
        assert "product-architecture" not in run.result.stderr

    def test_a_project_first_product_card_launch_keeps_its_exemption(self, tmp_path):
        # CP-1252: the order that already worked is unchanged.
        stub = _pinned_launcher(tmp_path, "product-card")
        _prepare_instance(tmp_path, [])

        run = launch(
            tmp_path,
            stub,
            "p",
            "--keep-awake",
            nested="product-skeleton p\ncompanion-self-answer p FDR",
        )

        assert run.result.returncode == 0, run.result.stderr
        assert run.started == [
            "product-card p --keep-awake",
            "product-skeleton p",
            "companion-self-answer p FDR",
        ]
        assert "product-architecture" not in run.result.stderr

    def test_the_exemption_under_a_flag_first_launch_does_not_reach_a_walk(self, tmp_path):
        # CP-1253: the exemption still covers only the two launchers.
        stub = _pinned_launcher(tmp_path, "product-card")
        _prepare_instance(tmp_path, [])

        run = launch(tmp_path, stub, "--keep-awake", "p", nested="walk p")

        assert run.result.returncode == 0, run.result.stderr
        assert run.started == ["product-card --keep-awake p", "nested walk p stopped with 1"]
        assert "product-architecture" in run.result.stderr
        assert len(run.result.stderr.splitlines()) == _STOP_MESSAGE_LINES

    def test_the_exemption_under_a_flag_first_launch_covers_only_its_own_project(self, tmp_path):
        # CP-1253: a nested launch for another project over an undecided card is still stopped.
        stub = _pinned_launcher(tmp_path, "product-card")
        _prepare_instance(tmp_path, [])
        write_card(tmp_path / "instance", "q", [])

        run = launch(
            tmp_path,
            stub,
            "--keep-awake",
            "p",
            nested="companion-self-answer q FDR\nproduct-skeleton q",
        )

        assert run.result.returncode == 0, run.result.stderr
        assert run.started == [
            "product-card --keep-awake p",
            "nested companion-self-answer q FDR stopped with 1",
            "nested product-skeleton q stopped with 1",
        ]

    def test_a_flag_first_launch_with_an_instance_root_hands_its_exemption_on(self, tmp_path):
        # CP-1249: the `--instance-root` pair and a flag both stand before the project.
        stub = _pinned_launcher(tmp_path, "product-card")
        write_card(tmp_path / "instance" / "other", "p", [])

        run = launch(
            tmp_path,
            stub,
            _INSTANCE_ROOT_FLAG,
            "other",
            "--keep-awake",
            "p",
            nested=(
                f"product-skeleton {_INSTANCE_ROOT_FLAG} other p\n"
                f"companion-self-answer {_INSTANCE_ROOT_FLAG} other p FDR"
            ),
        )

        assert run.result.returncode == 0, run.result.stderr
        assert run.started == [
            "product-card --instance-root other --keep-awake p",
            "product-skeleton --instance-root other p",
            "companion-self-answer --instance-root other p FDR",
        ]
        assert "product-architecture" not in run.result.stderr


def _real_launch(tmp_path: Path, name: str, *launch_args: str) -> subprocess.CompletedProcess:
    """A real launcher from this core, run as it is from a scratch instance. `--dry-run` is
    among the arguments the caller gives, so no agent is launched and no pin is made."""
    instance = tmp_path / "instance"
    instance.mkdir(exist_ok=True)
    (tmp_path / "pins").mkdir(exist_ok=True)
    cards_before = card_bytes(instance)
    result = subprocess.run(
        ["bash", str(launcher_script(_CORE_DIR, name)), *launch_args],
        cwd=str(instance),
        capture_output=True,
        text=True,
        env=_launch_environment(tmp_path, tmp_path / "record.txt"),
    )
    assert card_bytes(instance) == cards_before
    return result


class TestTheRealLaunchers:
    @pytest.mark.parametrize("launcher", _DEFINITION_LAUNCHERS)
    @pytest.mark.parametrize(
        "behave_lines", [[], [behave_line("behave")]], ids=["undecided", "behave"]
    )
    def test_the_real_definition_launchers_are_not_stopped(self, tmp_path, launcher, behave_lines):
        product = _prepare_instance(tmp_path, behave_lines)
        before = snapshot(tmp_path / "instance")

        result = _real_launch(tmp_path, launcher, "p", "--dry-run")

        assert "has not made its Behave call" not in result.stderr
        assert "Behave starter" not in result.stderr
        assert snapshot(tmp_path / "instance") == before
        assert not (product / _FOLDER).exists()

    def test_the_real_product_skeleton_stops_before_writing(self, tmp_path):
        product = _prepare_instance(tmp_path, [])
        before = snapshot(product)

        result = _real_launch(tmp_path, "product-skeleton", "p", "--dry-run")

        assert result.returncode != 0
        assert "product-architecture" in result.stderr
        assert snapshot(product) == before

    def test_real_launchers_without_a_project_or_a_card_keep_their_own_handling(self, tmp_path):
        _prepare_instance(tmp_path, [])

        # No argument at all: with `--dry-run` the launcher would read that flag as the project.
        no_argument = _real_launch(tmp_path, "change")
        no_card = _real_launch(tmp_path, "change", "ghost", "--dry-run")
        cold_read = _real_launch(tmp_path, "cold-read", "some-skill", "--project", "p", "--dry-run")

        assert no_argument.returncode != 0
        assert "usage:" in no_argument.stderr
        assert "product-architecture" not in no_argument.stderr
        assert no_card.returncode != 0
        assert "ghost" in no_card.stderr
        assert "product-architecture" not in no_card.stderr
        assert cold_read.returncode != 0
        assert "product-architecture" in cold_read.stderr
