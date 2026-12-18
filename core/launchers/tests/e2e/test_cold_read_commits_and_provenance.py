"""Contract tests for the `cold-read` launcher: the concurrent-commit hazard, the fan-out's
identity check, the run's provenance and its launch over the real helper.
"""

from __future__ import annotations

import os
import subprocess
import time
from pathlib import Path

import pytest

from test_support_python3_stub import python3_calls_outside_uv, python3_that_only_fails

import launcher_telemetry_test_support as support
from provenance_test_support import assert_provenance_stamped
from test_skill_launcher_telemetry import install_telemetry_command

from test_cold_read_support import (
    CAFFEINATE_HOLDING_STUB,
    _COMMIT_BUILDER,
    _SCRIPT,
    _launch_two_file,
    _pid_alive,
    _read_when_present,
    _wait_until,
    run,
)


# =====================================================================================
# Task 4 — the concurrent-commit hazard, proven and pinned
#
# No launcher involved: these tests invoke the real commit_builder.py against a throwaway git repo,
# proving the collision the retry rule (Task 2) exists to answer and pinning why retrying is the
# correct response and --take-index is never one.
# =====================================================================================


def _no_pin_git_env():
    """`os.environ`, minus every `GIT_CONFIG_*` variable.

    A pinned session (`pin_run.sh`'s `pin_enter`) exports `GIT_CONFIG_COUNT` /
    `GIT_CONFIG_KEY_n=core.hooksPath`, pointed at the PIN's own githooks — which outranks this
    throwaway repo's own permissive `commit-msg` hook when the test process ITSELF runs inside a
    pin (this suite's own process does, whenever it is launched from a pinned session). Task 4's
    git subprocesses need the repo's own hook, set up by the `repo` fixture below, never the
    pin's — so every `GIT_CONFIG_*` variable is stripped from their environment. Measured
    2026-09-23: `test_a_retry_succeeds_once_the_other_writer_commits` fails, in a pinned session,
    on its plain `git commit -m 'b lands'` (`commit-msg: missing required trailer(s): Role:,
    Surface:` — the PIN's own hook, not this fixture's `exit 0` one) and passes once these
    variables are cleared."""
    return {k: v for k, v in os.environ.items() if not k.startswith("GIT_CONFIG")}


@pytest.fixture
def repo(tmp_path):
    """A throwaway git repo with a commit-msg hook that accepts any message (this pins the
    STAGED-SET collision, not the trailer format the real repo's hook separately enforces)."""
    r = tmp_path / "repo"
    r.mkdir()
    env = _no_pin_git_env()
    subprocess.run(["git", "init", "-q"], cwd=r, check=True, env=env)
    subprocess.run(["git", "config", "user.email", "test@example.com"], cwd=r, check=True, env=env)
    subprocess.run(["git", "config", "user.name", "Test"], cwd=r, check=True, env=env)
    hooks = r / ".git" / "hooks"
    hook = hooks / "commit-msg"
    hook.write_text("#!/usr/bin/env bash\nexit 0\n")
    hook.chmod(0o755)
    return r


def _builder(repo, *args):
    return subprocess.run(
        [
            "python3", str(_COMMIT_BUILDER), "--repo", str(repo), "commit",
            "--actor", "kensaiapp-auditor",
            "--directional", "Shukuba: test-station — progress: pinning the collision",
            "--subject", "test commit",
            "--surface", "Claude Code",
            "--co-authored-by", "Claude <noreply@anthropic.com>",
            *args,
        ],
        cwd=str(repo), capture_output=True, text=True,
    )


def _tree_files(repo, ref="HEAD"):
    result = subprocess.run(
        ["git", "show", "--stat", "--format=", ref], cwd=str(repo),
        capture_output=True, text=True, check=True, env=_no_pin_git_env(),
    )
    return result.stdout


def test_the_collision_is_real(repo):
    (repo / "a.md").write_text("a\n")
    (repo / "b.md").write_text("b\n")
    subprocess.run(["git", "add", "b.md"], cwd=str(repo), check=True, env=_no_pin_git_env())   # staged OUTSIDE the builder

    result = _builder(repo, "--add", "a.md")

    assert result.returncode == 1
    assert "refusing to commit" in result.stderr
    assert "b.md" in result.stderr


def test_the_refusal_is_identifiable_by_the_reader(repo):
    (repo / "a.md").write_text("a\n")
    (repo / "b.md").write_text("b\n")
    subprocess.run(["git", "add", "b.md"], cwd=str(repo), check=True, env=_no_pin_git_env())

    result = _builder(repo, "--add", "a.md")

    assert "another session" in result.stderr


def test_a_retry_succeeds_once_the_other_writer_commits(repo):
    """The retry rule's core claim: once whatever was staged and undeclared clears, the IDENTICAL
    original command, unmodified, succeeds.

    A's refused `--add a.md` makes no commit and unstages a.md, so only b.md, the other writer's
    path, is left staged. The other writer's commit is modelled directly, as `git commit -- b.md`,
    and it clears b.md. A's identical original command then succeeds, and its commit changes a.md
    and not b.md.
    """
    (repo / "a.md").write_text("a\n")
    (repo / "b.md").write_text("b\n")
    subprocess.run(["git", "add", "b.md"], cwd=str(repo), check=True, env=_no_pin_git_env())   # "another session" mid-write

    first = _builder(repo, "--add", "a.md")
    assert first.returncode == 1   # refused: b.md is staged and undeclared, and the refused call unstages a.md

    # the other writer's own commit lands and clears b.md
    subprocess.run(
        ["git", "commit", "-m", "b lands", "--", "b.md"], cwd=str(repo), check=True,
        env=_no_pin_git_env(),
    )

    # the IDENTICAL original command, re-run unchanged
    retry = _builder(repo, "--add", "a.md")
    assert retry.returncode == 0, retry.stderr
    tree = _tree_files(repo)
    assert "a.md" in tree
    assert "b.md" not in tree


def test_disjoint_declared_sets_never_contaminate_a_commit(repo):
    (repo / "a.md").write_text("a\n")
    first = _builder(repo, "--add", "a.md")
    assert first.returncode == 0
    first_tree = _tree_files(repo)
    assert "a.md" in first_tree

    (repo / "b.md").write_text("b\n")
    second = _builder(repo, "--add", "b.md")
    assert second.returncode == 0
    second_tree = _tree_files(repo)
    assert "b.md" in second_tree
    assert "a.md" not in second_tree


def test_take_index_would_have_contaminated_it_forbidden_path_pinned(repo):
    """Pins a FORBIDDEN path as an executable fact, not a sanctioned usage: --take-index sweeps
    another session's staged report into this commit, which is exactly why the fixed prompt (Task 2)
    never passes it."""
    (repo / "a.md").write_text("a\n")
    (repo / "b.md").write_text("b\n")
    subprocess.run(["git", "add", "b.md"], cwd=str(repo), check=True, env=_no_pin_git_env())

    result = _builder(repo, "--add", "a.md", "--take-index")

    assert result.returncode == 0
    tree = _tree_files(repo)
    assert "a.md" in tree
    assert "b.md" in tree   # the contamination --take-index exists to demonstrate, never to use


# =====================================================================================
# The seam: the fan-out's identity check and the watchers' own identification
#
# The keep-awake tests above prove the fan-out poller releases on IDENTITY rather than on a pid
# number, against a stub watcher. They therefore say nothing about the processes whose lifetimes
# the whole mechanism is keyed to: the real `watch_agent.py`, one per reader, which is what every
# entry in `watcher_pids` is.
#
# Those processes have their own way of ending early. Each identifies the run it watches, gives up
# after `--appear-seconds` if it cannot, and exits — and a keep-awake keyed to them exactly, as
# the tests above now make it, follows them down. So the plan's overall goal ("neither launcher's
# --keep-awake can outlive the run it was started for") has a second half no test above reaches:
# it must not UNDER-live it either. `system/projects/tools/journey/nemawashi/
# 2026-08-22_the-watcher-cannot-find-its-own-agent.md` measured that half at ~90 seconds and asked
# for exactly this check: "whichever lands second should re-check the first's claim end to end."
#
# The fan-out is where that question has a different answer from the retired ad-hoc-flow's, and the reason is
# structural rather than incidental: every reader is launched under the SAME `--cwd` and handed
# the SAME `--exclude-ids` snapshot, so the three of them are indistinguishable to any rule that
# does not use the name. See `test_a_retitled_fan_out_...` below.
#
# These run the REAL watcher against a fake `claude`, with the watcher's own time knobs scaled
# down. What is faked is Claude Code; what is under test is everything this instance wrote.
# =====================================================================================


_REAL_WATCHER = Path(__file__).resolve().parents[3] / "tools" / "watch_agent.py"

# Runs the REAL watch_agent.py, with two of its own flags appended. Both only scale TIME — the
# 90-second appear window and the 30-second watch poll become fractions of a second, so the
# give-up path this seam is about can be reached inside a test instead of a minute and a half.
# Nothing about how a run is IDENTIFIED is touched, which is the only thing being measured here.
# `execv` keeps the pid the launcher captured, and with it the start time the keep-awake's
# identity check pairs against — a subprocess would not.
SEAM_WATCHER_WRAPPER = """import os, sys
os.execv(sys.executable, [
    sys.executable, os.environ["SEAM_REAL_WATCHER"], *sys.argv[1:],
    "--appear-seconds", os.environ["SEAM_APPEAR_SECONDS"],
    "--poll-seconds", os.environ["SEAM_POLL_SECONDS"],
])
"""

# A fake `claude` modelling the one Claude Code behaviour this seam turns on: a background agent
# listed under an AI-generated title the launcher never passed, from the first moment it appears.
# `$SEAM_AGENT_NAME` is what the list reports every agent as — an AI title for the retitle case,
# or the literal "PROMPT", which echoes each launch's own prompt back and is the control where the
# name still matches. `$SEAM_STATE_FILE` holds their state, so the TEST decides when the runs end
# rather than a clock the machine's load can outrun.
SEAM_CLAUDE_STUB = r"""#!/usr/bin/env bash
case "$1" in
  --bg)
    n=$(( $(cat "$SEAM_AGENT_COUNT_FILE" 2>/dev/null || echo 0) + 1 ))
    echo "$n" > "$SEAM_AGENT_COUNT_FILE"
    printf '%s\0' "$@" > "$CLAUDE_ARGV_DIR/call-$(( n - 1 )).argv"
    if [ "${SEAM_AGENT_NAME:-}" = "PROMPT" ]; then
      printf '%s\0' "$2" >> "$SEAM_AGENT_NAMES_FILE"
    else
      printf '%s\0' "${SEAM_AGENT_NAME:-user intent extraction task}" >> "$SEAM_AGENT_NAMES_FILE"
    fi
    # Whether the launch line is READABLE is the knob, not whether the CLI prints one. Off is
    # the fallback's own precondition — the launcher's capture came back empty, so its watchers
    # run on the name and the candidate set, which is what every seam test below was written
    # against. On, the launcher captures `seam-<n>` and hands each watcher its own reader.
    [ -n "${SEAM_EMIT_ID:-}" ] && printf '\033[2m  backgrounded \302\267 \033[0mseam-%s\033[0m\n' "$n"
    ;;
  agents)
    # The names file is NUL-separated, not newline-separated: a cold-read prompt is a
    # multi-paragraph string carrying its own newlines, so only NUL can say where one ends.
    # python builds the whole list — it is the only thing here that can be trusted to JSON-escape
    # such a string.
    python3 -c '
import json, os, sys
count = int(open(os.environ["SEAM_AGENT_COUNT_FILE"]).read().strip() or 0) if os.path.exists(os.environ["SEAM_AGENT_COUNT_FILE"]) else 0
state = open(os.environ["SEAM_STATE_FILE"]).read().strip() if os.path.exists(os.environ["SEAM_STATE_FILE"]) else "running"
names = []
if os.path.exists(os.environ["SEAM_AGENT_NAMES_FILE"]):
    raw = open(os.environ["SEAM_AGENT_NAMES_FILE"], "rb").read().split(b"\0")
    names = [p.decode("utf-8") for p in raw if p != b""]
out = [
    {"id": f"seam-{i+1}", "kind": "background", "cwd": os.environ["SEAM_AGENT_CWD"],
     "state": state or "running", "startedAt": i + 1,
     "sessionId": f"sess-seam-{i+1}", "name": names[i] if i < len(names) else "?"}
    for i in range(count)
]
sys.stdout.write(json.dumps(out))
'
    ;;
  stop)
    echo "$2" >> "$SEAM_STOP_LOG"
    ;;
esac
exit 0
"""


def _seam_setup(run, *, agent_name="user intent extraction task",
                appear_seconds="2.0", poll_seconds="0.25", keepawake_poll="0.3",
                emit_id=False):
    """Wire the launcher to the REAL watcher and a fake `claude`, and hand back the state file.

    `agent_name` is what Claude Code reports every launched agent as: an AI title (the default —
    the retitle this seam is about) or the literal "PROMPT", the control where the name matches.

    `emit_id` is whether the fake CLI's launch line is readable. Off — the default every test
    below this was written against — models a launcher whose capture came back empty, which is
    the fallback's own precondition and the state the whole fleet was in before the id was handed
    over. On, each reader prints its own `seam-<n>` and the launcher captures it.
    """
    root = run.root

    wrapper = root / "seam_watcher.py"
    wrapper.write_text(SEAM_WATCHER_WRAPPER)
    run.env["LAUNCH_COLD_READ_WATCHER"] = str(wrapper)
    run.env["SEAM_REAL_WATCHER"] = str(_REAL_WATCHER)
    run.env["SEAM_APPEAR_SECONDS"] = appear_seconds
    run.env["SEAM_POLL_SECONDS"] = poll_seconds
    run.env["LAUNCH_COLD_READ_KEEPAWAKE_POLL_SECONDS"] = keepawake_poll

    run.stub("claude", SEAM_CLAUDE_STUB)
    run.env["SEAM_AGENT_NAME"] = agent_name
    run.env["SEAM_AGENT_CWD"] = str(root)
    run.env["SEAM_AGENT_COUNT_FILE"] = str(root / "seam_agent_count")
    run.env["SEAM_AGENT_NAMES_FILE"] = str(root / "seam_agent_names")
    run.env["SEAM_STATE_FILE"] = str(root / "seam_agent_state")
    run.env["SEAM_STOP_LOG"] = str(root / "seam_stops.log")
    if emit_id:
        run.env["SEAM_EMIT_ID"] = "1"
    else:
        run.env.pop("SEAM_EMIT_ID", None)

    run.stub("caffeinate", CAFFEINATE_HOLDING_STUB)
    run.env["CAFFEINATE_PID_LOG"] = str(root / "seam_caffeinate_pid.log")
    run.env["CAFFEINATE_ARGV_LOG"] = str(root / "seam_caffeinate_argv.log")

    return root / "seam_agent_state"


def _seam_notifications(run):
    log = Path(run.env["NOTIFIER_ARGV_LOG"])
    return log.read_text() if log.exists() else ""


# This test carried `@pytest.mark.xfail(strict=True)` from 2026-08-22 until the same day, when the
# shukuba `the-keep-awake-outlives-a-blind-watcher` landed the fix it was waiting for. The marker's
# own reason said `strict=True` was there so that the day the fix arrived, pytest would turn the
# unexpected pass into a failure and force the marker out rather than let it outlive its cause. It
# did exactly that — the run reported `XPASS(strict)` — and this is the removal it was asking for.
#
# What changed is not in this file. `watch_agent.py` no longer exits at the appear window when it
# cannot identify its run: with candidates present it holds, watches the set, and reports at the
# real end. All three readers here are still unidentifiable — they share one `--cwd` and one
# `--exclude-ids` snapshot, and that is untouched — so this is the blind path passing, not the
# blindness going away.
def test_a_retitled_fan_out_does_not_release_the_keep_awake_at_the_appear_window(run):
    """The under-live half of the plan's overall goal, at the case the fan-out produces.

    Every reader is listed under an AI title from the moment it appears — what Claude Code now
    does inside the appear window. If the readers' watchers cannot identify their runs they all
    exit there, and the one caffeinate keyed to the whole set of them goes down with them, ~90s
    into a fan-out of any length. So: past the appear deadline, with every reader still going,
    caffeinate must still be holding, and nothing may have claimed a run "may not have started".

    This is the fan-out's own case, not a re-run of the retired ad-hoc-flow's: all three readers launch under
    ONE `--cwd` and share ONE pre-launch `--exclude-ids` snapshot, so they are three candidates
    that only a name can tell apart."""
    state_file = _seam_setup(run, appear_seconds="2.0")

    result = _launch_two_file(run, extra_args=("--keep-awake",))
    assert result.returncode == 0, result.stderr

    caff_pid = _read_when_present(run.root / "seam_caffeinate_pid.log")
    assert caff_pid, "caffeinate never started"

    # Every watcher is spawned before the launcher returns, so their appear deadlines have
    # certainly passed by now — and a watcher that gave up exited one keep-awake poll ago.
    time.sleep(float(run.env["SEAM_APPEAR_SECONDS"]) + 1.5)

    assert "may not have started" not in _seam_notifications(run), (
        f"a watcher abandoned a reader that was working. sent: {_seam_notifications(run)!r}"
    )
    assert _pid_alive(caff_pid), (
        "the fan-out's keep-awake released while every reader was still going — the watchers it "
        "is keyed to gave up on retitled agents and took the hold down with them"
    )

    state_file.write_text("done")
    assert _wait_until(lambda: not _pid_alive(caff_pid), timeout=15.0), (
        "the keep-awake never released once every reader reached a terminal state"
    )


def test_the_fan_out_keep_awake_holds_past_the_appear_window_while_the_names_still_match(run):
    """The control for the test above, and the thing that makes its failure attributable.

    Same wiring, same timings, one difference: every reader is listed under the prompt it was
    launched with, so `--name` still identifies it. If THIS holds and the retitled case does not,
    the difference is the retitle and nothing about the harness."""
    state_file = _seam_setup(run, agent_name="PROMPT", appear_seconds="2.0")

    result = _launch_two_file(run, extra_args=("--keep-awake",))
    assert result.returncode == 0, result.stderr

    caff_pid = _read_when_present(run.root / "seam_caffeinate_pid.log")
    assert caff_pid, "caffeinate never started"

    time.sleep(float(run.env["SEAM_APPEAR_SECONDS"]) + 1.5)

    assert "may not have started" not in _seam_notifications(run), (
        f"a watcher abandoned a name-matching reader. sent: {_seam_notifications(run)!r}"
    )
    assert _pid_alive(caff_pid), (
        "the fan-out's keep-awake released past the appear window even though every reader was "
        "still name-matchable and still running"
    )

    state_file.write_text("done")
    assert _wait_until(lambda: not _pid_alive(caff_pid), timeout=15.0), (
        "the keep-awake never released once every reader reached a terminal state"
    )


def test_a_retitled_fan_out_that_hands_its_ids_over_identifies_every_reader(run):
    """The blindness itself, gone — not survived.

    The two tests above prove the fan-out SURVIVES being unidentifiable: the keep-awake holds and
    nothing claims a run never started. This one asks the question they cannot. With the launch
    line readable, each reader's watcher is handed that reader's own id, so `find_agent_id`'s
    first rule answers and the name — the thing Claude Code rewrote here — is never consulted.

    `claude stop` is the observable difference, and it is the right one: a watcher that
    identified its run stops it, and a blind watch deliberately stops nothing ("a watcher with no
    id it is entitled to is not entitled to stop anything either", `watch_agent.py` § THE BLIND
    WATCH). So three distinct ids in the stop log is three watchers that each knew which run was
    theirs — a handover that gave them all one id could not produce it."""
    state_file = _seam_setup(run, appear_seconds="2.0", emit_id=True)

    result = _launch_two_file(run, extra_args=("--keep-awake",))
    assert result.returncode == 0, result.stderr

    caff_pid = _read_when_present(run.root / "seam_caffeinate_pid.log")
    assert caff_pid, "caffeinate never started"

    state_file.write_text("done")
    assert _wait_until(lambda: not _pid_alive(caff_pid), timeout=20.0), (
        "the keep-awake never released once every reader reached a terminal state"
    )

    stops = Path(run.env["SEAM_STOP_LOG"])
    assert _wait_until(
        lambda: stops.exists() and len(set(stops.read_text().split())) == 3, timeout=20.0
    ), (
        "the three watchers did not each stop their own reader; stop log: "
        f"{stops.read_text() if stops.exists() else '(absent)'!r}"
    )
    assert set(stops.read_text().split()) == {"seam-1", "seam-2", "seam-3"}
    assert "may not have started" not in _seam_notifications(run), (
        f"a watcher abandoned a reader it had been handed the id for: {_seam_notifications(run)!r}"
    )


def test_dry_run_states_the_arm_it_would_run_under(run, tmp_path):
    """`a-launcher-tags-its-own-run` — a dry run that hides the instrument is a dry run that
    lies. With a runnable telemetry command and a published endpoint file present,
    `run_telemetry` prints the arm it derived (this launcher's own directory name) once, before
    the per-reader dry-run loop, even though nothing is actually spawned."""
    endpoint_file = tmp_path / "real-instrument-endpoint"
    endpoint_file.write_text("http://127.0.0.1:9/v1\n")
    run.env["INSTRUMENT_RUN_ENDPOINT_FILE"] = str(endpoint_file)
    install_telemetry_command(tmp_path / "home", run.env)
    run.skill("product-uxd")
    run.project("demo-product")

    result = run("product-uxd", "--project", "demo-product", "--dry-run")

    assert result.returncode == 0, result.stderr
    assert "kensai.arm=cold-read" in result.stdout
    assert "--settings" in result.stdout, "a dry run that hides the settings hides what a backgrounded run needs"


# --- the run's provenance (CP-221, CP-227, CP-229, CP-230) -------------------------------------


def test_the_run_telemetry_call_carries_the_four_provenance_keys():
    support.assert_run_telemetry_call_carries_provenance(_SCRIPT)


def _dry_run_with_endpoint(run, tmp_path):
    endpoint_file = tmp_path / "real-instrument-endpoint"
    endpoint_file.write_text("http://127.0.0.1:9/v1\n")
    run.env["INSTRUMENT_RUN_ENDPOINT_FILE"] = str(endpoint_file)
    install_telemetry_command(tmp_path / "home", run.env)
    run.project("demo-product")
    result = run("product-uxd", "--project", "demo-product", "--dry-run")
    assert result.returncode == 0, result.stderr
    return result


def test_the_telemetry_line_stamps_provider_claude_and_source_default_with_no_model_or_effort(
    run, tmp_path
):
    """cold-read hands its readers no model, so the stamp says `default` and names none; the pairs
    it stamped before this change come first and keep their values (CP-227)."""
    run.skill("product-uxd")
    result = _dry_run_with_endpoint(run, tmp_path)
    assert "kensai.skill=product-uxd,kensai.project=demo-product" in result.stdout
    assert_provenance_stamped(
        result.stdout, provider="claude", source="default", after=("skill", "project")
    )


def test_a_skill_with_an_intelligence_folder_is_still_default_and_the_argv_carries_no_model(
    run, tmp_path
):
    """The audited skill is the run's subject, not its seat: its own intelligence is never read,
    so a declared model and effort reach neither the readers' argv nor the stamp (CP-221)."""
    skill_dir = run.skill("product-uxd")
    (skill_dir / "intelligence").mkdir()
    (skill_dir / "intelligence" / "claude.md").write_text(
        "**Model:** claude-opus-5-5\n**Effort:** high\n"
    )
    result = _dry_run_with_endpoint(run, tmp_path)
    assert_provenance_stamped(result.stdout, provider="claude", source="default")
    assert "claude-opus-5-5" not in result.stdout
    assert "--model" not in result.stdout and "--effort" not in result.stdout


# --- the launcher's launch, observed over the real helper (CP-685, CP-688, CP-759) -------------

_READ_ARGV = ("product-uxd", "--project", "demo-product", "--dry-run")


def _card_product(project_dir):
    """The product a project's card names: the basename of the first path on its `**Product
    path:**` line, the way the card is read — taken from the card the fixture wrote, never from
    what the launch printed."""
    line = next(
        line
        for line in (project_dir / "project.md").read_text().splitlines()
        if line.startswith("**Product path:**")
    )
    return os.path.basename(line.removeprefix("**Product path:**").split()[0])


@pytest.mark.parametrize("cap", [None, "250000"], ids=["cap-absent", "cap-250000"])
@pytest.mark.parametrize("endpoint", ["valid", "absent"])
def test_cold_read_helper_observation_matches_case_inputs(run, tmp_path, endpoint, cap):
    """CP-685, CP-688, CP-759: the launcher itself, run once over the real helper and the real
    package, prints the lines, exports the six variables and hands its readers the settings its
    own inputs call for: the arm it runs under, the skill and project it was given, the product
    that project's card names, and the provider it resolved with no model or effort."""
    package = support.recorded_package(tmp_path / "package")
    run.skill("product-uxd")
    run.project("demo-product")
    endpoint_file = tmp_path / "published-endpoint"
    cause = support.publish_endpoint(endpoint_file, endpoint)
    launcher = support.scratch_core(tmp_path / "scratch", _SCRIPT)
    helper = launcher.parents[2] / "tools" / "run_telemetry.sh"
    env = support.telemetry_environment(
        run.env, home=package.home, endpoint_file=endpoint_file, cap=cap, command=package.command
    )

    observation = support.run_launcher(
        launcher, _READ_ARGV, cwd=tmp_path, env=env, observation_dir=tmp_path / "observed"
    )

    if endpoint == "valid":
        support.assert_instrumented_observation(
            observation,
            pairs=[
                ("arm", "cold-read"),
                ("run_id", None),
                ("skill", "product-uxd"),
                ("project", "demo-product"),
                ("product", _card_product(tmp_path / "system" / "projects" / "demo-product")),
                ("provider", "claude"),
                ("source", "default"),
            ],
            helper=helper,
            cap=cap,
        )
    else:
        assert observation.status == 0, observation.stderr
        assert Path(observation.helper_source).resolve() == helper.resolve()
        assert observation.telemetry_lines == [f"          ({cause} — run uninstrumented)"]
        support.assert_uninstrumented(observation, cap=cap)


@pytest.mark.parametrize("combination", support.ORDINARY_COMBINATIONS)
def test_cold_read_ordinary_launch_discovers_source_host_setting(run, tmp_path, combination):
    """CP-692: a launch whose environment names no command is instrumented from its source host's
    setting, whether the launcher runs from a core or a pin of it, for the host or for an
    instance that binds that core."""
    package = support.recorded_package(tmp_path / "package")
    run.skill("product-uxd")
    run.project("demo-product")
    endpoint_file = tmp_path / "published-endpoint"
    support.publish_endpoint(endpoint_file)
    launch = support.ordinary_launch(tmp_path, _SCRIPT, tmp_path, combination, package.command)
    env = support.telemetry_environment(run.env, home=package.home, endpoint_file=endpoint_file)

    observation = support.run_launcher(
        launch.launcher, _READ_ARGV, cwd=launch.instance, env=env,
        observation_dir=tmp_path / "observed",
    )

    support.assert_ordinary_launch_is_instrumented(observation, environment=env)


@pytest.mark.parametrize("cap", [None, "250000"], ids=["cap-absent", "cap-250000"])
@pytest.mark.parametrize("kind", support.FAILURE_KINDS)
def test_cold_read_telemetry_failures_preserve_launch(run, tmp_path, kind, cap):
    """CP-687, CP-693, CP-694: whatever is wrong with the command or the endpoint, the launch is
    not failed by it — it prints the one cause on stdout and hands its readers the cap alone."""
    run.skill("product-uxd")
    run.project("demo-product")
    scenario = support.failure_scenario(
        kind, run.env, home=tmp_path / "failure-home", endpoint_file=tmp_path / "endpoint", cap=cap
    )
    host = tmp_path / "host"
    host.mkdir()
    launcher = support.scratch_core(host, _SCRIPT)
    if scenario.host_setting is not None:
        support.write_host_setting(host, scenario.host_setting)

    observation = support.run_launcher(
        launcher, _READ_ARGV, cwd=tmp_path, env=scenario.environment,
        observation_dir=tmp_path / "observed",
    )

    support.assert_failure_scenario(observation, scenario, cap=cap)




def test_cold_read_runs_no_python3(run, tmp_path):
    run.skill("single", substance=[".claude/skills/single/SKILL.md"])
    run.project("solo-project", stations=["2026-08-01_a-station.md"])
    path, marker = python3_that_only_fails(tmp_path, run.env["PATH"])
    run.env["PATH"] = path

    result = run("single", "--project", "solo-project")

    assert result.returncode == 0, result.stderr
    assert len(run.claude_calls()) == 1
    assert python3_calls_outside_uv(marker) == []
