"""Contract tests for the `cold-read` launcher: the launch of every reader, the per-reader watchers
and keep-awake.
"""

from __future__ import annotations

import itertools
import time
from pathlib import Path

from path_test_support import path_without_caffeinate as _path_without_caffeinate

from test_cold_read_support import (
    CAFFEINATE_HOLDING_STUB,
    CAFFEINATE_RECORDING_STUB,
    PS_STUB,
    _SCRIPT,
    _counted_calls,
    _header_version,
    _launch_two_file,
    _pid_alive,
    _read_when_present,
    _two_file_dry_run,
    _wait_until,
    run,
)


def test_seam_prompt_allows_evidence_reading_and_naming_an_owner(run):
    """The reading-scope line is drawn in EVERY prompt, not only the per-file ones. Two of its
    parts are inverted for the seam reader (one file under judgment; the counterpart closed for
    content) because its subject is the relationship, not a file — but the evidence-reading
    allowance is not one of them. The lens's "name the owner, or you have no finding" binds every
    kensaiapp-auditor finding, and a seam finding ("this file assumes a rule only that file
    states") IS an ownership claim: unstated, the seam reader either cannot file it or has to
    guess whether opening the owner is allowed."""
    _, blocks = _two_file_dry_run(run)
    seam_block = blocks[2]
    assert "as evidence" in seam_block.lower()
    assert "name the owner" in seam_block.lower()


def test_seam_prompt_asks_for_the_resolution_table(run):
    """"Report what you opened" is what makes the reading-scope line auditable rather than
    assumed — and the seam reader, holding the whole substance set, is the one most able to drift
    into simply reading everything. Every prompt asks for the table."""
    _, blocks = _two_file_dry_run(run)
    assert "resolution table" in blocks[2]


def test_seam_prompt_carries_all_three_prohibitions(run):
    """The narrowness is the load-bearing part: no inventory, no re-ranking of what a single-file
    reader would have found alone, and the both-files test."""
    _, blocks = _two_file_dry_run(run)
    seam_block = blocks[2]
    assert "not inventory" in seam_block.lower()
    assert "re-rank" in seam_block.lower()
    assert "BOTH files" in seam_block


def test_retry_rule_says_what_to_do_after_the_last_attempt(run):
    """A bounded retry with no stated terminal action is unbounded in practice — the reader
    invents one. Report the last refusal verbatim, and stop."""
    _, blocks = _two_file_dry_run(run)
    for block in blocks:
        assert "verbatim" in block.lower()
        assert "identical" in block.lower()


def test_all_n_plus_one_runs_are_launched_and_none_blocks_another(run):
    # Every run the fake claude leaves behind holds until this test releases it, so a launcher that
    # waited on one would never return: the fixture's own timeout fails the test. Nothing here is
    # timed, so a loaded machine cannot fail a launcher that does not block.
    release = run.root / "claude_run_release"
    run.env["CLAUDE_RUN_RELEASE"] = str(release)
    try:
        result = _launch_two_file(run)
    finally:
        release.touch()

    assert result.returncode == 0, result.stderr
    calls = run.claude_calls()
    assert len(calls) == 3   # 2 per-file + 1 seam
    for argv in calls:
        assert "--bg" in argv
        assert "--agent" in argv and argv[argv.index("--agent") + 1] == "kensaiapp-auditor"
        assert "--permission-mode" in argv and argv[argv.index("--permission-mode") + 1] == "auto"


def test_cold_read_every_reader_carries_the_delivery(run):
    """Task 17: each reader's claude argv is built through the one adapter, inside the loop —
    every one of the N+1 readers carries the pin's six delivery flags, not just the first."""
    result = _launch_two_file(run)
    assert result.returncode == 0, result.stderr
    calls = run.claude_calls()
    assert len(calls) == 3   # 2 per-file readers + 1 seam reader
    for argv in calls:
        assert argv[argv.index("--agent") + 1] == "kensaiapp-auditor"
        assert argv[argv.index("--setting-sources") + 1] == "user"
        assert "--plugin-dir" in argv
        assert "--agents" in argv
        assert "--model" not in argv


def test_agent_ids_are_snapshotted_once_before_the_first_launch(run):
    result = _launch_two_file(run)
    assert result.returncode == 0
    watcher_calls = run.watcher_calls(expected=4)   # 1 --list-ids + 3 detached spawns
    list_id_calls = [c for c in watcher_calls if "--list-ids" in c]
    # the stub answers --list-ids the same way every time it is asked; the launcher must ask ONCE,
    # before any claude invocation, and hand every watcher the same exclusion set
    assert len(list_id_calls) == 1


def test_one_watcher_per_run_each_with_its_own_name_label_and_log(run):
    result = _launch_two_file(run)
    assert result.returncode == 0
    spawns = [c for c in run.watcher_calls(expected=4) if "--list-ids" not in c]
    assert len(spawns) == 3

    names = {c[c.index("--name") + 1] for c in spawns}
    assert len(names) == 3   # each --name equals its own (distinct) prompt

    labels = [c[c.index("--label") + 1] for c in spawns]
    assert len(set(labels)) == 3
    assert any("skill.md" in label.lower() or "SKILL.md" in label for label in labels)
    assert any("rich.md" in label for label in labels)
    assert any("seam" in label.lower() for label in labels)

    logs = sorted((run.root / "system" / "logs").glob("watch-cold-read-product-uxd-*.log"))
    assert len(logs) == 3
    for log in logs:
        assert "product-uxd" in log.name


def test_each_readers_watcher_gets_its_own_readers_id(run):
    """The case the whole handover turns on. Every reader launches under one `--cwd` and shares
    one pre-launch `--exclude-ids` snapshot, so nothing but the id tells them apart — and a
    handover that gave all three watchers the first reader's id would be worse than none: two
    watchers would then report on, and `claude stop`, somebody else's run."""
    result = _launch_two_file(run)
    assert result.returncode == 0
    spawns = [c for c in run.watcher_calls(expected=4) if "--list-ids" not in c]
    assert len(spawns) == 3

    ids = [c[c.index("--agent-id") + 1] for c in spawns]
    assert sorted(ids) == ["bg-id-0", "bg-id-1", "bg-id-2"], (
        f"the three watchers were not handed the three launched ids: {ids}"
    )

    # ...and each id sits on the watcher whose reader printed it. The stub emits `bg-id-<n>` on
    # its n-th call and the launcher launches in prompt order, so the id must track the label.
    labels = [c[c.index("--label") + 1] for c in spawns]
    paired = dict(zip(ids, labels))
    assert len(set(paired.values())) == 3, f"two watchers share a subject: {paired}"


def test_a_launch_that_prints_no_id_still_runs_every_watcher(run):
    """The fallback, at the fan-out. A `claude` whose launch line cannot be read leaves every
    watcher on `--name` plus the candidate set — exactly today's behaviour — and the launcher
    must not fail, warn, or skip a watcher over it."""
    run.stub(
        "claude",
        "#!/usr/bin/env bash\n"
        'n=$(ls "$CLAUDE_ARGV_DIR" 2>/dev/null | wc -l | tr -d " ")\n'
        "printf '%s\\0' \"$@\" > \"$CLAUDE_ARGV_DIR/call-$n.argv\"\n"
        "( sleep 2 ) &\nexit 0\n",
    )
    result = _launch_two_file(run)

    assert result.returncode == 0
    spawns = [c for c in run.watcher_calls(expected=4) if "--list-ids" not in c]
    assert len(spawns) == 3
    for argv in spawns:
        assert "--agent-id" not in argv
        assert "--name" in argv


def test_the_launch_output_is_still_echoed_through_to_the_caller(run):
    """Capturing the launch output must not swallow it. `claude --bg` prints the attach and stop
    hints the caller needs, and a launcher that reads the id off them and keeps them is a
    launcher whose output silently got shorter."""
    result = _launch_two_file(run)

    assert result.returncode == 0
    assert result.stdout.count("backgrounded") == 3, result.stdout


def test_every_watcher_uses_the_generic_reporter_never_coldread(run):
    result = _launch_two_file(run)
    assert result.returncode == 0
    spawns = [c for c in run.watcher_calls(expected=4) if "--list-ids" not in c]
    for argv in spawns:
        assert "--reporter" in argv
        assert argv[argv.index("--reporter") + 1] == "generic"
        assert "--artifact-path" not in argv
        assert "--product-path" not in argv
        assert "--outcome" not in argv


def test_no_notifier_means_no_watcher_but_the_launch_still_succeeds(run):
    run.no_notifier()
    result = _launch_two_file(run)
    assert result.returncode == 0
    assert len(run.claude_calls()) == 3
    # the pre-launch --list-ids snapshot still fires (every sibling launcher takes it
    # unconditionally); what must be absent is any actual per-reader watcher SPAWN
    spawns = [c for c in run.watcher_calls(expected=1) if "--list-ids" not in c]
    assert spawns == []
    assert "completion watch skipped" in result.stdout


def test_a_non_executable_notifier_is_treated_as_absent(run):
    non_exec = run.root / "not_executable.sh"
    non_exec.write_text("#!/usr/bin/env bash\nexit 0\n")   # deliberately NOT chmod +x
    run.env["LAUNCH_COLD_READ_NOTIFIER"] = str(non_exec)
    result = _launch_two_file(run)
    assert result.returncode == 0
    spawns = [c for c in run.watcher_calls(expected=1) if "--list-ids" not in c]
    assert spawns == []
    assert "completion watch skipped" in result.stdout


def _wait_for_lines(path, count, timeout=5.0):
    """True once `path` holds at least `count` lines.

    The keep-awake bind is **detached**, so it lands after the launcher has already returned.
    Polling is how a test observes a process whose timing it does not control — the shape
    `core/launchers/tests/e2e/test_launch_eval_fix.py` already uses for the watcher's first
    line. A flat `time.sleep` here passed when this file ran alone and lost inside a loaded
    `core/launchers` run: there the stub's first exec queues behind every other first exec on the
    machine, which `warm_executables` (`core/launchers/conftest.py`) takes out of the window, and
    the wait that is left is only for the detach itself.
    """
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if path.exists() and len(path.read_text().splitlines()) >= count:
            return True
        time.sleep(0.05)
    return False


def test_keep_awake_binds_exactly_one_caffeinate_to_the_whole_fan_out(run, tmp_path):
    caffeinate_log = tmp_path / "caffeinate_calls.log"
    run.stub("caffeinate", CAFFEINATE_RECORDING_STUB)
    run.env["CAFFEINATE_ARGV_LOG"] = str(caffeinate_log)
    run.hold_watcher_until(caffeinate_log)

    result = _launch_two_file(run, extra_args=("--keep-awake",))
    assert result.returncode == 0
    assert _wait_for_lines(caffeinate_log, 1), (
        "keep-awake was asked for and caffeinate was never invoked within the wait"
    )
    # Then settle, so a SECOND bind would have landed by the time the count is read — the
    # "exactly one" half of this assertion is what the whole fan-out sharing one hold means.
    time.sleep(0.3)
    lines = caffeinate_log.read_text().splitlines()
    assert len(lines) == 1, f"expected exactly one caffeinate invocation, got: {lines}"


def test_no_keep_awake_means_no_caffeinate(run, tmp_path):
    caffeinate_log = tmp_path / "caffeinate_calls.log"
    run.stub("caffeinate", CAFFEINATE_RECORDING_STUB)
    run.env["CAFFEINATE_ARGV_LOG"] = str(caffeinate_log)

    result = _launch_two_file(run)
    assert result.returncode == 0
    time.sleep(0.3)
    assert not caffeinate_log.exists()


def test_keep_awake_without_a_notifier_notes_it_and_exits_zero(run):
    run.no_notifier()
    result = _launch_two_file(run, extra_args=("--keep-awake",))
    assert result.returncode == 0
    assert "keep-awake needs a completion watcher" in result.stdout


def test_keep_awake_releases_once_every_reader_actually_ends(run):
    """Behaviours 2 and 4: the fan-out's one caffeinate holds while any reader is genuinely still
    running, and releases once every one of them has actually exited — proven against real
    processes (all three readers' watchers held briefly by WATCHER_STUB_SLEEP_SECONDS, and a
    caffeinate stub that holds until killed), no faked `ps`."""
    # The launcher does real work (git, three python3 watcher startups, prompt-building) before it
    # ever reaches the keep-awake block, and that overhead varies with machine load — measured up
    # to ~0.8s on this machine. The watcher's own held-alive window has to outlast it comfortably,
    # or caffeinate can start after every watcher has already exited and never be observed holding.
    run.env["WATCHER_STUB_SLEEP_SECONDS"] = "2.0"
    run.env["LAUNCH_COLD_READ_KEEPAWAKE_POLL_SECONDS"] = "0.3"

    caffeinate_pid_log = run.root / "caffeinate_pid.log"
    caffeinate_argv_log = run.root / "caffeinate_argv.log"
    run.stub("caffeinate", CAFFEINATE_HOLDING_STUB)
    run.env["CAFFEINATE_PID_LOG"] = str(caffeinate_pid_log)
    run.env["CAFFEINATE_ARGV_LOG"] = str(caffeinate_argv_log)
    run.env["WATCHER_STUB_HOLD_UNTIL"] = str(caffeinate_pid_log)

    result = _launch_two_file(run, extra_args=("--keep-awake",))
    assert result.returncode == 0, result.stderr

    caff_pid = _read_when_present(caffeinate_pid_log)
    assert caff_pid, "caffeinate never started"
    assert _pid_alive(caff_pid), "caffeinate should still be holding while readers are running"

    argv = caffeinate_argv_log.read_text() if caffeinate_argv_log.exists() else ""
    assert "-w" not in argv.split(), (
        f"caffeinate should no longer be bound with a bare -w <pid>; argv was: {argv!r}"
    )

    assert _wait_until(lambda: not _pid_alive(caff_pid), timeout=15.0), (
        "keep-awake never released after every reader actually ended"
    )


def test_a_recycled_watcher_pid_does_not_keep_the_fan_out_awake(run):
    """Behaviour 3, the defect this plan exists to fix: a `kill -0`-style check can't tell a
    genuinely-running reader from an unrelated process that inherited its exited watcher's pid
    number — it just answers true either way. Script every pid in the fan-out to look exactly
    like that (same number, a different start time) and prove the fan-out's keep-awake releases
    rather than looping forever the way a bare `kill -0` poll would."""
    run.env["LAUNCH_COLD_READ_KEEPAWAKE_POLL_SECONDS"] = "0.3"

    caffeinate_pid_log = run.root / "caffeinate_pid.log"
    run.stub("caffeinate", CAFFEINATE_HOLDING_STUB)
    run.env["CAFFEINATE_PID_LOG"] = str(caffeinate_pid_log)
    run.env["CAFFEINATE_ARGV_LOG"] = str(run.root / "caffeinate_argv.log")

    run.stub("ps", PS_STUB)
    # The three captures are served by the readiness gate and consume no line here, so this
    # sequence is the POLLS alone, three per round (one per reader, in a fixed order). Round 1
    # answers "START" for all three — every watcher still itself — and round 2 answers "OTHER"
    # for all three: a live process at each number, with a different start time. The gate holds
    # the sequence until caffeinate has written its pid (see PS_STUB).
    (run.root / "ps_answers.txt").write_text("START\nSTART\nSTART\nOTHER\nOTHER\nOTHER\n")
    run.env["PS_READY_FILE"] = str(caffeinate_pid_log)
    run.env["PS_ANSWERS_FILE"] = str(run.root / "ps_answers.txt")
    run.env["PS_CALL_COUNT_FILE"] = str(run.root / "ps_call_count.txt")
    run.env["PS_ARGV_LOG"] = str(run.root / "ps_argv.log")

    result = _launch_two_file(run, extra_args=("--keep-awake",))
    assert result.returncode == 0, result.stderr

    caff_pid = _read_when_present(caffeinate_pid_log)
    assert caff_pid, "caffeinate never started"

    assert _wait_until(lambda: not _pid_alive(caff_pid), timeout=8.0), (
        "the fan-out's keep-awake is still holding after every watched pid was answered by an "
        "unrelated process"
    )

    ps_argv_log = run.root / "ps_argv.log"
    assert _read_when_present(ps_argv_log) is not None, "the identity check never consulted ps"
    first_call = ps_argv_log.read_text().splitlines()[0].split()
    assert "-o" in first_call and "lstart=" in first_call and "-p" in first_call, (
        f"expected a `ps -o lstart= -p <pid>` identity check, got: {first_call}"
    )


def test_one_reader_still_running_keeps_the_whole_fan_out_awake(run):
    """Behaviour 2, at the case that discriminates: the hold is for the fan-out, so ANY single
    reader still running has to keep it. A poller that released on the first finished reader would
    pass `test_keep_awake_releases_once_every_reader_actually_ends` (they all end there) and strand
    the last reader on a sleeping Mac — the exact failure --keep-awake exists to prevent.

    The fan-out spawns three watchers and the poller walks them in a fixed order, so a call-order
    `ps` can script "the first two are gone, the third is still itself" and hold it for five rounds
    before letting the third go too."""
    run.env["LAUNCH_COLD_READ_KEEPAWAKE_POLL_SECONDS"] = "0.5"

    caffeinate_pid_log = run.root / "caffeinate_pid.log"
    run.stub("caffeinate", CAFFEINATE_HOLDING_STUB)
    run.env["CAFFEINATE_PID_LOG"] = str(caffeinate_pid_log)
    run.env["CAFFEINATE_ARGV_LOG"] = str(run.root / "caffeinate_argv.log")

    run.stub("ps", PS_STUB)
    # The three captures are served by the readiness gate and consume no line here, so this is the
    # POLLS alone: five rounds in which the first two readers' pids are gone and only the third
    # still answers as itself, then one round where none does — the last line repeats once
    # exhausted, so "gone" is where this settles.
    answers = ["GONE", "GONE", "START"] * 5 + ["GONE", "GONE", "GONE"]
    (run.root / "ps_answers.txt").write_text("\n".join(answers) + "\n")
    call_count = run.root / "ps_call_count.txt"
    run.env["PS_READY_FILE"] = str(caffeinate_pid_log)
    run.env["PS_ANSWERS_FILE"] = str(run.root / "ps_answers.txt")
    run.env["PS_CALL_COUNT_FILE"] = str(call_count)
    run.env["PS_ARGV_LOG"] = str(run.root / "ps_argv.log")

    result = _launch_two_file(run, extra_args=("--keep-awake",))
    assert result.returncode == 0, result.stderr

    caff_pid = _read_when_present(caffeinate_pid_log)
    assert caff_pid, "caffeinate never started"

    # three full poll rounds: two readers observed gone, three times over, while the third ran on
    assert _wait_until(lambda: _counted_calls(call_count) >= 9, timeout=10.0), (
        "the poller never completed three rounds over the fan-out"
    )
    assert _pid_alive(caff_pid), (
        "the keep-awake released while a reader was still running — two finished readers ended the "
        "hold for all three"
    )

    assert _wait_until(lambda: not _pid_alive(caff_pid), timeout=10.0), (
        "the keep-awake never released once the last reader ended too"
    )


def test_without_caffeinate_on_path_the_fan_out_still_launches_and_says_it_skipped(run):
    """Behaviour 5: caffeinate is macOS-only. On a machine without it the launcher must still fan
    the readers out and report the skip — the identity-keyed liveness test must not have made the
    keep-awake a precondition of launching."""
    run.env["PATH"] = _path_without_caffeinate(run.env, run.root / "path-without-caffeinate")

    result = _launch_two_file(run, extra_args=("--keep-awake",))

    assert result.returncode == 0, result.stderr
    assert "caffeinate not found" in result.stdout and "skipped" in result.stdout, (
        f"the skip was not reported. stdout: {result.stdout!r}"
    )
    assert "Keep-awake:" not in result.stdout, "claimed a hold it could not take"


def test_the_launcher_neither_uses_nor_documents_a_pid_blind_liveness_test(run):
    """Behaviour 6, read off the launcher's own source. `kill -0` and a bare `caffeinate -w <pid>`
    are the same blindness at two depths, and both had to go; the header has to tell the next reader
    what liveness keys on now, because a header still describing the old poll is a wrong answer to
    the only question a reader opens it with."""
    source = _SCRIPT.read_text()
    # comment lines are excluded on purpose: the header EXPLAINS the `kill -0` it replaced, and a
    # check that cannot tell an explanation from an invocation would forbid recording the reason.
    body = "\n".join(
        line for line in source.splitlines() if not line.lstrip().startswith("#")
    )

    assert "kill -0" not in body, (
        "the fan-out's liveness test still uses `kill -0`, which answers true for a reissued pid"
    )
    caffeinate_calls = [line for line in body.splitlines() if "caffeinate -i -s" in line]
    assert caffeinate_calls, "the launcher no longer invokes caffeinate at all"
    for line in caffeinate_calls:
        assert " -w " not in line, f"a bare-pid caffeinate wait survives: {line.strip()!r}"

    header = "\n".join(
        line for line in itertools.takewhile(
            lambda l: l.startswith("#") or not l.strip(), source.splitlines()
        )
    )
    assert "start time" in header.lower(), (
        "the header does not say what the fan-out's liveness test keys on now"
    )
    assert _header_version(source) > (1, 1, 2), (
        "the pid-blind poll shipped at 1.1.2 — the identity-keyed liveness test has to ship past it"
    )


def test_nothing_is_created_before_the_guards_pass(run):
    run.skill("product-uxd")
    result = run("product-uxd", "--project", "ghost-project")
    assert result.returncode == 1
    assert not (run.root / "system" / "projects" / "ghost-project").exists()
    assert run.claude_calls() == []
    assert run.watcher_calls() == []
    assert not (run.root / "system" / "logs").exists()


def test_launch_exits_zero_and_names_where_to_watch(run):
    result = _launch_two_file(run)
    assert result.returncode == 0
    assert "claude agents" in result.stdout
    assert "claude agents --json --all" in result.stdout


def test_the_id_snapshot_happens_before_the_first_claude_launch(run):
    """Not just "once" — once BEFORE any launch. Taken after, the newest run sits inside its own
    exclusion set and its watcher matches a stale one instead. Only a shared, ordered log across
    both stubs can prove the ordering; the per-stub argv dirs cannot."""
    result = _launch_two_file(run)
    assert result.returncode == 0
    sequence = run.call_sequence()
    assert "watcher-list-ids" in sequence
    assert sequence.count("watcher-list-ids") == 1
    assert sequence.index("watcher-list-ids") < sequence.index("claude")


def test_each_watcher_name_is_its_own_readers_prompt(run):
    """A --name that is not verbatim the prompt its reader was launched with matches nothing and
    pings never. Distinctness alone does not catch that; equality does.

    Since watch_agent 1.8.0 the name is a PREFERENCE rather than the handle — but the fallback it
    was demoted in favour of is "exactly one candidate under this --cwd that was not in the
    pre-launch snapshot", and a fan-out puts three there at once. So the demotion does not reach
    this launcher: for a cold-read reader the name is still the only thing that can identify it,
    and this equality is what the identification rests on."""
    result = _launch_two_file(run)
    assert result.returncode == 0
    launched_prompts = {argv[argv.index("--bg") + 1] for argv in run.claude_calls()}
    spawns = [c for c in run.watcher_calls(expected=4) if "--list-ids" not in c]
    watcher_names = {c[c.index("--name") + 1] for c in spawns}
    assert watcher_names == launched_prompts


def test_the_starting_version_never_reaches_a_launched_command(run):
    """Reported to the terminal, never passed into a run — a version handed to a reader is a
    suspicion handed to a reader."""
    run.skill(
        "product-uxd",
        substance=[
            ".claude/skills/product-uxd/SKILL.md",
            "skills/cdo/.claude/skills/product-uxd/prompts/rich.md",
        ],
        version_lines={".claude/skills/product-uxd/SKILL.md": "9.9.9"},
    )
    run.project("demo-product", stations=["2026-08-01_uxd-prompt-and-skill.md"])
    result = run("product-uxd", "--project", "demo-product")
    assert result.returncode == 0
    assert "9.9.9" in result.stdout
    for argv in run.claude_calls():
        for token in argv:
            assert "9.9.9" not in token


def test_a_real_launch_creates_the_output_directory(run):
    """The readers are told to write into it; nothing else creates it."""
    result = _launch_two_file(run)
    assert result.returncode == 0
    out = run.root / "system" / "projects" / "demo-product" / "docs" / "product-uxd-coldread"
    assert out.is_dir()


def test_a_dry_run_creates_no_output_directory(run):
    """A dry run that materializes a directory has a side effect, which is the one thing "dry"
    promises not to have."""
    run.skill("product-uxd")
    run.project("demo-product")
    result = run("product-uxd", "--project", "demo-product", "--dry-run")
    assert result.returncode == 0
    out = run.root / "system" / "projects" / "demo-product" / "docs" / "product-uxd-coldread"
    assert not out.exists()


def test_keep_awake_without_a_notifier_spawns_no_caffeinate(run, tmp_path):
    caffeinate_log = tmp_path / "caffeinate_calls.log"
    run.stub("caffeinate", CAFFEINATE_RECORDING_STUB)
    run.env["CAFFEINATE_ARGV_LOG"] = str(caffeinate_log)
    run.no_notifier()

    result = _launch_two_file(run, extra_args=("--keep-awake",))
    assert result.returncode == 0
    time.sleep(0.3)
    assert not caffeinate_log.exists()


def test_watcher_is_found_at_its_resolved_home_when_the_env_override_is_unset(run):
    """The relocation test every sibling suite carries: this launcher sits at
    `<CORE>/launchers/cold-read/`, a sibling of `<CORE>/tools/`, so its default watcher path must be
    `$CORE_DIR/tools/watch_agent.py` — the real one, resolved from this folder's own location, not a fixed number of parent steps. With `LAUNCH_COLD_READ_WATCHER` unset
    and a real notifier present, the launcher must still find and spawn every watcher."""
    run.default_watcher()
    # a real watch_agent.py must exist at the real CORE_DIR-resolved path for this test to prove
    # the walk against a real file, not just against another stub
    real_watcher = Path(__file__).resolve().parents[3] / "tools" / "watch_agent.py"
    assert real_watcher.is_file()

    result = _launch_two_file(run)
    assert result.returncode == 0
    assert "completion watch skipped" not in result.stdout
    logs = list((run.root / "system" / "logs").glob("watch-cold-read-product-uxd-*.log"))
    assert len(logs) == 3
