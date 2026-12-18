"""Gate characterization cases: test_gate_suite_copies_1."""

from __future__ import annotations

import copy
import glob
import os
import shutil
import signal
from pathlib import Path, PurePosixPath
from unittest.mock import create_autospec
import pytest
import gate_suite
import shlex
import subprocess

from testing.test_gate_suite_copies_support import (
    _git,
)

from testing.test_gate_suite_execution_support import (
    CARD_COMMAND,
    CLEAN,
    COPY,
    DASH,
    Harness,
    SCRATCH,
    TOKEN_PATH,
    WORKTREE,
    _unreachable,
    guest_raw,
    packed,
)

from testing.test_gate_suite_findings_support import (
    CORE,
    FakeGuestJob,
    GUEST,
    PACKET_DIR,
    RUST_FOLDER,
    ci_readable,
    raw_input,
)


def _guest_steps(harness: Harness) -> list[str]:
    """Every guest process's shell text (probes, the copy, the suite) in the order they ran."""
    return [entry[2][-1] for entry in harness.events.log
            if entry[0] == "process" and entry[2][:2] == ["tart", "exec"] and len(entry[2]) >= 6]

def _suite_text() -> str:
    return f"cd {shlex.quote(SCRATCH)} && {CARD_COMMAND}"

def test_the_checkout_is_streamed_from_the_host_onto_the_guests_own_disk_before_the_suite():
    harness = Harness()
    harness.run(raw=guest_raw())
    assert harness.processes.pipes == [(
        packed(WORKTREE), ["tart", "exec", "-i", "swift-guest", "sh", "-c", COPY], WORKTREE)]
    steps = _guest_steps(harness)
    assert steps.index("command -v python3") < steps.index(COPY) < steps.index(_suite_text())
    # The suite's folder is under none of the guest's shares: nothing it builds crosses virtiofs.
    [(argv, _cwd)] = harness.processes.issued
    folder = shlex.split(argv[-1])[1]
    assert not any(folder.startswith(share["guest"]) for share in GUEST["shares"])

@pytest.mark.parametrize("suite_status", [0, 3])
def test_the_copy_is_removed_after_the_suite_whatever_it_returned(suite_status):
    harness = Harness()
    harness.processes.suite = gate_suite.Completed(suite_status, "", "")
    result = harness.run(raw=guest_raw())
    assert result.status == suite_status and result.suite_issued
    steps = _guest_steps(harness)
    assert steps[-1] == CLEAN and steps.index(CLEAN) > steps.index(_suite_text())
    assert harness.events.log.index(("lock", "release")) > max(
        i for i, entry in enumerate(harness.events.log) if entry[0] == "process")

def test_the_copy_is_removed_and_the_token_too_when_the_suite_raises():
    harness = Harness()
    harness.processes.suite_error = RuntimeError("runner died")
    with pytest.raises(RuntimeError):
        harness.run(raw=guest_raw())
    assert _guest_steps(harness)[-1] == CLEAN
    assert harness.files.removed == [TOKEN_PATH]

def test_only_the_build_folder_beside_each_tracked_manifest_is_left_out_of_the_copy():
    harness = Harness()
    harness.files.tracked = ["Cargo.toml", "ka reader/Package.swift", "src/target/main.rs",
                             "lib/.build/notes.md", "deep/Cargo.toml.bak", "we[i]rd/Package.swift"]
    harness.run(raw=guest_raw())
    [(producer, _consumer, _cwd)] = harness.processes.pipes
    # Anchored at the checkout's root: a source folder or a file of the same name elsewhere,
    # and a build folder no manifest owns, are copied.
    assert producer == packed(WORKTREE, "^./target", "^./ka reader/.build",
                              "^./we\\[i]rd/.build")

def test_a_checkout_with_no_manifest_is_copied_whole():
    harness = Harness()
    harness.run(raw=guest_raw())
    assert harness.processes.pipes[0][0] == packed(WORKTREE)

LINKED_GIT_DIR = Path("/work/instance/.git/worktrees/key1")

COMMON_GIT_DIR = Path("/work/instance/.git")

GIT_COPY = shlex.quote(f"{SCRATCH}/.git")

def _shared_git_data(common: Path, *own_state: str) -> list[str]:
    return ["tar", "-C", str(common), "--no-mac-metadata",
            *(arg for path in ("worktrees", *own_state) for arg in ("--exclude", f"^./{path}")),
            "-cf", "-", "."]

def test_a_linked_worktree_is_copied_with_a_git_folder_that_resolves_in_the_guest():
    harness = Harness()
    harness.files.linked = (LINKED_GIT_DIR, COMMON_GIT_DIR)
    harness.run(raw=guest_raw())
    into = ["tart", "exec", "-i", "swift-guest", "sh", "-c"]
    # The pointer file stays behind; the shared data goes in first, the worktree's own state
    # (its HEAD, its index) over it, and neither file that names a host path.
    assert harness.processes.pipes == [
        (packed(WORKTREE, "^./.git"), [*into, COPY], WORKTREE),
        (_shared_git_data(COMMON_GIT_DIR, *gate_suite.MAIN_CHECKOUT_STATE),
         [*into, f"mkdir {GIT_COPY} && tar -C {GIT_COPY} -xf -"], WORKTREE),
        (["tar", "-C", str(LINKED_GIT_DIR), "--no-mac-metadata", "--exclude", "^./commondir",
          "--exclude", "^./gitdir", "-cf", "-", "."],
         [*into, f"tar -C {GIT_COPY} -xf -"], WORKTREE)]
    steps = _guest_steps(harness)
    assert steps.index(f"tar -C {GIT_COPY} -xf -") < steps.index(_suite_text())

def test_a_pointer_to_a_repository_of_its_own_carries_its_data_and_no_worktree_state():
    harness = Harness()
    harness.files.linked = (COMMON_GIT_DIR, COMMON_GIT_DIR)
    harness.run(raw=guest_raw())
    assert [producer for producer, _consumer, _cwd in harness.processes.pipes] == [
        packed(WORKTREE, "^./.git"), _shared_git_data(COMMON_GIT_DIR)]

def test_git_data_that_fails_to_copy_is_the_environments_failure_and_no_suite_is_issued():
    harness = Harness()
    harness.files.linked = (LINKED_GIT_DIR, COMMON_GIT_DIR)
    results = iter([gate_suite.Completed(0, "", ""),
                    gate_suite.Completed(1, "", "tar: No space left on device\n")])
    harness.processes.pipe = lambda producer, consumer, *, cwd: (
        harness.processes.pipes.append((producer, consumer, cwd)) or next(results))
    result = harness.run(raw=guest_raw())
    assert result.status == gate_suite.REFUSAL_STATUS and harness.processes.issued == []
    _unreachable(harness, stderr_fragment=(
        f"gate_suite: the git data of this run's checkout, {COMMON_GIT_DIR}, could not be copied "
        f"onto the macOS guest swift-guest's own disk, where its suite builds."))
    assert len(harness.processes.pipes) == 2
    assert _guest_steps(harness)[-1] == CLEAN

def _repository_with_a_worktree(tmp_path: Path) -> tuple[Path, Path]:
    main = tmp_path / "product"
    main.mkdir()
    _git("init", "-q", "-b", "main", cwd=main)
    (main / "checks").mkdir()
    (main / "checks" / "gate.sh").write_text("echo gate\n")
    _git("add", ".", cwd=main)
    _git("-c", "user.name=t", "-c", "user.email=t@t", "commit", "-qm", "first", cwd=main)
    worktree = main / ".worktrees" / "key1"
    _git("worktree", "add", "-q", "-b", "key1", str(worktree), cwd=main)
    return main, worktree

def test_the_real_files_name_a_linked_worktrees_git_data_and_nothing_for_a_git_folder(tmp_path):
    main, worktree = _repository_with_a_worktree(tmp_path)
    files = gate_suite._RealFiles()
    git_dir, common_dir = files.linked_git_dirs(worktree)
    assert (git_dir.resolve(), common_dir.resolve()) == (
        (main / ".git" / "worktrees" / "key1").resolve(), (main / ".git").resolve())
    assert files.linked_git_dirs(main) is None
    assert files.linked_git_dirs(tmp_path) is None

class FakeTarPipe:
    """The processes seam's `pipe` for the copy of a checkout, with no process started: the host's
    `tar` that packs and the guest's shell that unpacks are read, and the files they name are
    copied in Python. So the copy follows from what `_copy_to_guest_disk` asked for, and GNU
    `tar`, which refuses the macOS-only `--no-mac-metadata`, never runs.

    What it reads is a closed set, and anything else fails the test naming it: a fake that left
    an argument unread would build the copy without it, and a change to what the code asks for
    would pass unnoticed. The guest's leftover-stop (the text before the last `;`) is recorded and
    not acted on: it stops processes an earlier copy left, and the local guest has none."""

    def __init__(self) -> None:
        self.pipes: list[tuple[list[str], list[str], str]] = []

    def pipe(self, producer: list[str], consumer: list[str], *,
             cwd: str) -> gate_suite.Completed:
        self.pipes.append((producer, consumer, cwd))
        folder, excluded = self._read_producer(producer, cwd)
        if len(consumer) != 3 or consumer[:2] != ["sh", "-c"]:
            self._unread("consumer", consumer)
        for step in consumer[2].rsplit(";", 1)[-1].split("&&"):
            failure = self._run_step(shlex.split(step), folder, excluded)
            if failure is not None:
                return gate_suite.Completed(1, "", failure)
        return gate_suite.Completed(0, "", "")

    @staticmethod
    def _unread(what: str, text: object) -> None:
        raise AssertionError(f"FakeTarPipe does not read this {what}: {text!r}")

    def _read_producer(self, producer: list[str],
                       cwd: str) -> tuple[Path, list[PurePosixPath]]:
        """The folder `tar` packs and the paths below it that it leaves out."""
        if producer[:1] != ["tar"] or producer[-3:] != ["-cf", "-", "."]:
            self._unread("producer", producer)
        arguments = producer[1:-3]
        folder = None
        excluded = []
        position = 0
        while position < len(arguments):
            argument = arguments[position]
            if argument == "-C" and folder is None and position + 1 < len(arguments):
                folder = Path(cwd) / arguments[position + 1]
                position += 2
            elif argument == "--no-mac-metadata":
                position += 1
            elif argument == "--exclude" and position + 1 < len(arguments):
                excluded.append(self._excluded_path(arguments[position + 1]))
                position += 2
            else:
                self._unread("producer argument", argument)
        if folder is None:
            self._unread("producer, which names no folder", producer)
        return folder, excluded

    def _excluded_path(self, pattern: str) -> PurePosixPath:
        """The path an anchored `^./` pattern names, with `build_output`'s `\\` escapes undone."""
        if not pattern.startswith("^./"):
            self._unread("exclude pattern, which is not anchored with `^./`", pattern)
        path = ""
        characters = iter(pattern[len("^./"):])
        for character in characters:
            if character == "\\":
                character = next(characters, None)
                if character is None:
                    self._unread("exclude pattern, which ends in a lone `\\`", pattern)
            elif character in "*?[":
                self._unread("exclude pattern, which holds an unescaped glob character", pattern)
            path += character
        return PurePosixPath(path)

    def _run_step(self, step: list[str], folder: Path,
                  excluded: list[PurePosixPath]) -> str | None:
        """One step of the guest's `&&` chain: None when it succeeded, else its one-line error."""
        if len(step) == 3 and step[:2] == ["rm", "-rf"]:
            for match in glob.glob(step[2]):
                if Path(match).is_dir() and not Path(match).is_symlink():
                    shutil.rmtree(match)
                else:
                    os.unlink(match)
            return None
        if len(step) == 2 and step[0] == "mkdir":
            try:
                Path(step[1]).mkdir()
            except OSError as error:
                return f"mkdir: {step[1]}: {error.strerror}"
            return None
        if step[:2] == ["tar", "-C"] and len(step) == 5 and step[3:] == ["-xf", "-"]:
            if not Path(step[2]).is_dir():
                return f"tar: {step[2]}: Cannot chdir: No such file or directory"
            shutil.copytree(folder, step[2], symlinks=True, dirs_exist_ok=True,
                            ignore=self._leaving_out(folder, excluded))
            return None
        return self._unread("guest step", step)

    @staticmethod
    def _leaving_out(folder: Path, excluded: list[PurePosixPath]):
        """The `ignore` of `copytree`: a name whose path below `folder` is an excluded one is
        dropped, and with it everything below it, because `copytree` does not enter it."""
        def ignore(directory: str, names: list[str]) -> list[str]:
            below = PurePosixPath(Path(directory).relative_to(folder).as_posix())
            return [name for name in names if below / name in excluded]
        return ignore

def test_git_ls_files_in_the_copy_of_a_linked_worktree_exits_0(tmp_path):
    """The finding's case end to end, with the tar streams answered by the fake and real git: the
    guest is this host, its `tart exec -i` prefix dropped and its scratch folder moved under the
    test's own folder."""
    _main, worktree = _repository_with_a_worktree(tmp_path)
    (worktree / "checks" / "new.sh").write_text("echo new\n")
    _git("add", "checks/new.sh", cwd=worktree)
    guest_disk = tmp_path / "guest" / "kensaiapp-gate-suite-"
    guest_disk.parent.mkdir()
    tar_pipe = FakeTarPipe()

    class LocalGuest:
        def pipe(self, producer, consumer, *, cwd):
            assert consumer[:4] == ["tart", "exec", "-i", "g"]
            text = consumer[-1].replace(gate_suite.GUEST_SCRATCH_PREFIX, str(guest_disk))
            return tar_pipe.pipe(producer, ["sh", "-c", text], cwd=cwd)

    pools = create_autospec(gate_suite.ThreadPools, spec_set=True, instance=True)
    host = gate_suite.Host(files=gate_suite._RealFiles(), contract=None, processes=LocalGuest(),
                           new_token=None, core_root=CORE, guest_lock=None,
                           guest_job=FakeGuestJob(), pools=pools)
    gate_suite._copy_to_guest_disk(host, gate_suite.Guest("g", ()), str(worktree),
                                   f"{gate_suite.GUEST_SCRATCH_PREFIX}t")
    assert pools.mock_calls == []
    copy = Path(f"{guest_disk}t")
    assert (copy / ".git").is_dir()
    listed = subprocess.run(["git", "-C", str(copy), "ls-files", "checks"],
                            capture_output=True, text=True)
    assert (listed.returncode, listed.stdout) == (0, "checks/gate.sh\nchecks/new.sh\n")
    assert _git("-C", str(copy), "branch", "--show-current", cwd=tmp_path) == "key1\n"
    assert _git("-C", str(copy), "status", "--porcelain", cwd=tmp_path) == "A  checks/new.sh\n"

def test_the_main_checkouts_own_state_does_not_reach_a_worktrees_copy(tmp_path):
    main, worktree = _repository_with_a_worktree(tmp_path)
    (main / "staged-in-main").write_text("x\n")
    _git("add", "staged-in-main", cwd=main)
    _git("update-ref", "refs/bisect/bad", "HEAD", cwd=main)
    # A worktree with no index of its own: the main checkout's must not stand in for it.
    (Path(_git("rev-parse", "--git-dir", cwd=worktree).strip()) / "index").unlink()
    guest_disk = tmp_path / "guest" / "kensaiapp-gate-suite-"
    guest_disk.parent.mkdir()
    tar_pipe = FakeTarPipe()

    class LocalGuest:
        def pipe(self, producer, consumer, *, cwd):
            text = consumer[-1].replace(gate_suite.GUEST_SCRATCH_PREFIX, str(guest_disk))
            return tar_pipe.pipe(producer, ["sh", "-c", text], cwd=cwd)

    pools = create_autospec(gate_suite.ThreadPools, spec_set=True, instance=True)
    host = gate_suite.Host(files=gate_suite._RealFiles(), contract=None, processes=LocalGuest(),
                           new_token=None, core_root=CORE, guest_lock=None,
                           guest_job=FakeGuestJob(), pools=pools)
    gate_suite._copy_to_guest_disk(host, gate_suite.Guest("g", ()), str(worktree),
                                   f"{gate_suite.GUEST_SCRATCH_PREFIX}t")
    assert pools.mock_calls == []
    copy = Path(f"{guest_disk}t")
    assert "staged-in-main" not in _git("-C", str(copy), "ls-files", cwd=tmp_path)
    assert "refs/bisect" not in _git("-C", str(copy), "for-each-ref", cwd=tmp_path)
    assert _git("-C", str(copy), "branch", "--show-current", cwd=tmp_path) == "key1\n"

def test_a_copy_that_fails_is_the_environments_failure_and_no_suite_is_issued():
    harness = Harness()
    harness.processes.pipe_result = gate_suite.Completed(1, "", "tar: Write error\n")
    result = harness.run(raw=guest_raw())
    assert result.status == gate_suite.REFUSAL_STATUS and not result.suite_issued
    _unreachable(harness, stderr_fragment=(
        f"gate_suite: this run's checkout, {WORKTREE}, could not be copied onto the macOS guest "
        f"swift-guest's own disk, where its suite builds."))
    assert "The check that failed reported: tar: Write error" in harness.err.getvalue()
    # A copy that stopped part-way may have left files: they are removed all the same.
    assert _guest_steps(harness)[-1] == CLEAN
    assert harness.files.removed == [TOKEN_PATH]

def test_a_host_with_no_tar_cannot_copy_and_issues_no_suite():
    harness = Harness()
    harness.processes.pipe_result = gate_suite.ExecutableMissing("tar")
    result = harness.run(raw=guest_raw())
    assert result.status == gate_suite.REFUSAL_STATUS and harness.processes.issued == []
    _unreachable(harness, stderr_fragment=(
        "gate_suite: tar was not found on PATH, so this run's checkout cannot be copied onto "
        "the macOS guest swift-guest's own disk."))

def test_a_check_that_fails_before_the_copy_makes_no_copy_and_removes_none():
    harness = Harness()
    harness.processes.when("tart", "exec", "swift-guest", "sh", "-c",
                           result=gate_suite.Completed(1, "", ""))
    harness.run(raw=guest_raw())
    assert harness.processes.pipes == [] and CLEAN not in _guest_steps(harness)

def test_a_cleanup_that_fails_leaves_the_suites_status_alone_and_says_so():
    harness = Harness()
    harness.processes.when("tart", "exec", "swift-guest", "sh", "-c", CLEAN,
                           result=gate_suite.Completed(1, "", "busy\n"))
    result = harness.run(raw=guest_raw())
    assert result.status == 0 and result.suite_issued
    assert (f"gate_suite: the copy of this run's checkout at {SCRATCH} in the macOS guest "
            f"swift-guest could not be removed.") in harness.err.getvalue()

@pytest.mark.parametrize("raised", [OSError("EPERM"), KeyboardInterrupt()])
def test_a_cleanup_that_raises_still_removes_the_token(raised):
    harness = Harness()
    harness.processes.when("tart", "exec", "swift-guest", "sh", "-c", CLEAN, result=raised)
    with pytest.raises(type(raised)):
        harness.run(raw=guest_raw())
    assert harness.files.removed == [TOKEN_PATH] and TOKEN_PATH not in harness.files.files

@pytest.mark.parametrize(("producer", "consumer", "status"), [
    (0, 0, 0),
    (0, 5, 5),
    (4, 0, 4),
    (4, 5, 4),
    (-signal.SIGPIPE, 5, 5),
    (-signal.SIGPIPE, 0, -signal.SIGPIPE),
])
def test_a_pipes_status_is_the_producers_failure_unless_the_consumer_broke_the_pipe(
        producer, consumer, status):
    assert gate_suite.pipe_status(producer, consumer) == status

def test_the_real_pipe_feeds_the_producers_output_to_the_consumer_and_reports_either_failure(
        tmp_path):
    pipe = gate_suite._RealProcesses().pipe
    done = pipe(["printf", "a b"], ["sh", "-c", "cat; echo x >&2"], cwd=str(tmp_path))
    assert (done.status, done.stdout, done.stderr) == (0, "a b", "x\n")
    assert pipe(["sh", "-c", "echo bad >&2; exit 4"], ["cat"], cwd=str(tmp_path)).status == 4
    # `yes` never stops writing, so a consumer that exits without reading always ends it by
    # SIGPIPE — the case a short producer like `printf` hits only when it loses the race.
    assert pipe(["yes"], ["sh", "-c", "exit 5"], cwd=str(tmp_path)).status == 5
    assert pipe(["yes"], ["true"], cwd=str(tmp_path)).status == -signal.SIGPIPE
    # bsdtar ends a message with no newline: the two programs' messages stay on their own lines.
    joined = pipe(["sh", "-c", "printf 'tar: Write error' >&2"],
                  ["sh", "-c", "cat >/dev/null; printf 'mkdir: exists' >&2"], cwd=str(tmp_path))
    assert joined.stderr.splitlines() == ["tar: Write error", "mkdir: exists"]
    with pytest.raises(gate_suite.ExecutableMissing):
        pipe(["no-such-tool-xyz"], ["cat"], cwd=str(tmp_path))
    with pytest.raises(gate_suite.ExecutableMissing):
        pipe(["printf", "a"], ["no-such-tool-xyz"], cwd=str(tmp_path))

RUST_PATH = f"export PATH={shlex.quote(RUST_FOLDER)}:\"$PATH\""

def test_each_languages_tool_is_probed_in_the_guest_after_the_share_and_before_the_suite():
    harness = Harness()
    harness.run(raw=raw_input(ci=ci_readable("macos"), languages=("rust", "swift")))
    tool_probes = [argv for argv in harness.processes.probes if "command -v" in argv[-1]]
    assert tool_probes == [
        ["tart", "exec", "swift-guest", "sh", "-c", f"{RUST_PATH} && command -v cargo"],
        ["tart", "exec", "swift-guest", "sh", "-c", "command -v swift"],
    ]
    order = [entry[2][-1] for entry in harness.events.log if entry[0] == "process"]
    share = next(i for i, step in enumerate(order) if step.startswith("test -f"))
    assert share < order.index(f"{RUST_PATH} && command -v cargo")
    assert len(harness.processes.issued) == 1

def test_a_tool_the_guest_lacks_is_a_refusal_and_no_suite_is_issued():
    harness = Harness()
    harness.processes.when("tart", "exec", "swift-guest", "sh", "-c",
                           f"{RUST_PATH} && command -v cargo",
                           result=gate_suite.Completed(1, "", ""))
    result = harness.run(raw=raw_input(ci=ci_readable("macos"), languages=("rust",)))
    assert result.status == gate_suite.REFUSAL_STATUS and not result.suite_issued
    assert harness.processes.issued == []
    _unreachable(harness, stderr_fragment=(
        f"gate_suite: the macOS guest swift-guest has no cargo, the tool rust's gates run with, "
        f"in {RUST_FOLDER} or on the guest's PATH."))
    assert harness.files.removed == [TOKEN_PATH]

def test_the_suite_runs_with_each_named_folder_on_the_guests_path():
    harness = Harness()
    harness.run(raw=raw_input(ci=ci_readable("macos"), languages=("rust", "swift")))
    [(argv, _cwd)] = harness.processes.issued
    assert argv[-1] == f"{RUST_PATH} && cd {shlex.quote(SCRATCH)} && {CARD_COMMAND}"

def test_a_guest_refusal_for_a_language_with_no_guest_tool_starts_no_guest_process():
    harness = Harness()
    harness.files.files[CORE / PACKET_DIR / "rust" / "environment.md"] = "no table\n"
    result = harness.run(raw=raw_input(ci=ci_readable("macos"), languages=("rust",)))
    assert result.status == gate_suite.REFUSAL_STATUS
    assert harness.first_line == (
        f"Environment: unresolved {DASH} the product's CI runs on macOS, no macOS guest toolchain "
        f"is named for rust, and the product's decision files record no override")
    assert harness.processes.probes == [] and harness.processes.issued == []
