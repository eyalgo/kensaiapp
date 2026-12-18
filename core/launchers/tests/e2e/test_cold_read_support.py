"""The stubs, paths, helpers and `run` fixture the `test_cold_read_*.py` files share."""

from __future__ import annotations

import json
import os
import re
import subprocess
import time
from pathlib import Path

import pytest

import launcher_telemetry_test_support as support


_SCRIPT = Path(__file__).resolve().parents[2] / "cold-read" / "launcher.sh"
# The delivered provider file: the tracked template at the instance root, copied into the instance
# a case runs for. No suite leans on a live `.providers.toml`, which is untracked.
_PROVIDER_EXAMPLE = Path(__file__).resolve().parents[4] / ".providers.toml.example"
_COMMIT_BUILDER = (Path(__file__).resolve().parents[3] / "tools"
                  / "kensai/entrypoints/commit_builder/commit_builder.py")

CLAUDE_STUB = """#!/usr/bin/env bash
# Records the argv of EACH invocation to its own file under $CLAUDE_ARGV_DIR (the launcher fires
# several sequential `claude --bg` calls, one per reader) and forks a detached sleeper before
# returning — the way the real CLI returns fast under --bg while the actual agent keeps running —
# so a test can prove the launcher does not block waiting on it. Each invocation's argv is written
# NUL-separated (not newline-separated) — a prompt argument is a multi-paragraph string carrying its
# own embedded newlines, so a newline-joined log would be ambiguous about where one argv token ends
# and the next begins.
n=$(ls "$CLAUDE_ARGV_DIR" 2>/dev/null | wc -l | tr -d ' ')
printf '%s\\0' "$@" > "$CLAUDE_ARGV_DIR/call-$n.argv"
[ -n "${SEQ_LOG:-}" ] && echo "claude" >> "$SEQ_LOG"
# The launch line the real CLI prints, ANSI-wrapped exactly as it wraps it even when stdout is
# not a TTY, and carrying a DISTINCT id per call — this launcher fans out, and an id that were
# the same for every reader would let a broken handover pass.
printf '\\033[2m  \\342\\216\\277  backgrounded \\302\\267 \\033[0mbg-id-%s\\033[0m\\n' "$n"
# The run it leaves behind lasts 2s — or, when $CLAUDE_RUN_RELEASE names a file, until that file
# exists (capped at 60s so a test that never releases leaves nothing behind for long). The release
# form lets a test prove the launcher does not wait on a run without timing it.
if [ -n "${CLAUDE_RUN_RELEASE:-}" ]; then
  ( i=0; while [ ! -e "$CLAUDE_RUN_RELEASE" ] && [ "$i" -lt 1200 ]; do sleep 0.05; i=$((i + 1)); done ) &
else
  ( sleep 2 ) &
fi
exit 0
"""

WATCHER_STUB = """import sys, os
# Stands in for watch_agent.py. Every invocation's argv is logged to its own NUL-separated file (the
# --list-ids pre-launch snapshot AND each of the N+1 per-reader spawns) so a test can both count and
# distinguish them; --list-ids also prints the fixed pre-launch id set the launcher's snapshot reads.
log_dir = os.environ["WATCHER_ARGV_DIR"]
# Claim the filename ATOMICALLY. The launcher spawns these concurrently, so counting the directory
# and then opening `call-{n}` lets every concurrent spawn read the same n and write the same path —
# the later ones silently overwrite the earlier, and the recorded count comes up short by however
# many collided. That is not a slow write a reader can wait out; the file never existed separately.
# O_CREAT|O_EXCL makes the claim indivisible: exactly one process wins each n, the losers retry.
# Keep the claim and publish the .argv hard link only after writing, so a count-based reader
# cannot observe a claimed but empty record.
n = 0
while True:
    try:
        claim = os.path.join(log_dir, f"call-{n}.claim")
        fd = os.open(claim, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
        break
    except FileExistsError:
        n += 1
with os.fdopen(fd, "wb") as fh:
    fh.write(b"\\0".join(a.encode("utf-8") for a in sys.argv[1:]))
os.link(claim, os.path.join(log_dir, f"call-{n}.argv"))
seq = os.environ.get("SEQ_LOG")
if seq:
    with open(seq, "a") as fh:
        fh.write("watcher-list-ids\\n" if "--list-ids" in sys.argv else "watcher-spawn\\n")
if "--list-ids" in sys.argv:
    print("pre1,pre2")
else:
    print("watcher-stub: stdout line")
    print("watcher-stub: stderr line", file=sys.stderr)
    # Opt-in, bounded delay before this stub exits — unset (the default) preserves every existing
    # test's instantly-terminal watcher; the keep-awake timing tests set it to get a real, short
    # window during which a real caffeinate stub can be observed still holding.
    # Opt-in hold for a case that asserts keep-awake PRESENCE with no timed window: the watcher's
    # exit is what releases caffeinate, so it must not exit before the caffeinate stub has recorded.
    # It holds until that record exists or the case's teardown creates WATCHER_STUB_RELEASE — no
    # clock ends it, so a caffeinate that starts late cannot outlast it.
    hold_until = os.environ.get("WATCHER_STUB_HOLD_UNTIL")
    release = os.environ.get("WATCHER_STUB_RELEASE")
    if hold_until and release:
        import time
        while not os.path.exists(release):
            if os.path.exists(hold_until) and open(hold_until).read().strip():
                break
            time.sleep(0.05)
    delay = os.environ.get("WATCHER_STUB_SLEEP_SECONDS")
    if delay:
        import time
        # Opt-in readiness gate: hold until caffeinate has written its pid, so the window opens on
        # that event, not on a clock. A caffeinate stub can start after a fixed delay has already
        # run out — under load its first exec queues behind every other first exec on the machine
        # (see `warm_executables` in `core/launchers/conftest.py`) — and the poller then kills it
        # before it is ever seen.
        hold_until = os.environ.get("WATCHER_STUB_HOLD_UNTIL")
        if hold_until:
            deadline = time.monotonic() + 30
            while time.monotonic() < deadline and not (
                os.path.exists(hold_until) and open(hold_until).read().strip()
            ):
                time.sleep(0.05)
        time.sleep(float(delay))
"""

NOTIFIER_STUB = """#!/usr/bin/env bash
printf '%s\\n' "$@" >> "$NOTIFIER_ARGV_LOG"
"""

# Records its own pid (so a test can check whether THAT pid is still alive later) and then holds
# forever until killed — standing in for `caffeinate -i -s`, which does the same until released.
CAFFEINATE_HOLDING_STUB = """#!/usr/bin/env bash
echo "$$" > "$CAFFEINATE_PID_LOG"
printf '%s\\n' "$@" >> "$CAFFEINATE_ARGV_LOG"
exec sleep 999999
"""

# Answers ONLY the `-o lstart= -p <pid>` shape the launcher's keep-awake identity check uses.
# Scripted via $PS_ANSWERS_FILE (one answer per line, consumed in call order — the last line
# repeats once exhausted). "GONE" means "no such process": exit 1, no output. Every entry in the
# fan-out shares this one global answer sequence — the recycled-pid test does not need per-reader
# timing, only that every pid in the set stops matching its captured start time.
# Records the argv of each invocation to $CAFFEINATE_ARGV_LOG and exits — one fixed body, so the
# same warm file serves every case; each case points the variable at its own log.
CAFFEINATE_RECORDING_STUB = """#!/usr/bin/env bash
echo "$@" >> "$CAFFEINATE_ARGV_LOG"
exit 0
"""

PS_STUB = """#!/usr/bin/env bash
# The scripted sequence does not begin until $PS_READY_FILE has content. Every call before
# that answers $PS_PRE_READY_ANSWER ("START" — the watched process is itself) and does not
# advance the counter, so the capture the launcher takes before caffeinate exists is served
# without consuming a line of the poll sequence.
#
# It is a readiness gate, not a widened window, and the difference is the whole point. This
# sequence exists to script the moment a watched pid stops matching — which is the moment the
# poller kills caffeinate. Scheduling that by call ordinal races caffeinate's OWN fork+exec:
# under load the kill can land before the stub has written its pid, and the test then fails as
# "caffeinate never started", having proved nothing about identity. Widening the ordinal was
# tried (2d352d00, one confirmed-alive cycle at 0.05s -> two at 0.3s) and still lost 10 runs
# out of 10 at ten-way concurrency. A fork+exec under load has no upper bound to widen past;
# gating on the event removes the clock from the question instead.
if [ -n "${PS_READY_FILE:-}" ] && [ ! -s "$PS_READY_FILE" ]; then
  echo "$*" >> "$PS_ARGV_LOG"
  printf '%s\n' "${PS_PRE_READY_ANSWER:-START}"
  exit 0
fi
n=$(( $(cat "$PS_CALL_COUNT_FILE" 2>/dev/null || echo 0) + 1 ))
echo "$n" > "$PS_CALL_COUNT_FILE"
echo "$*" >> "$PS_ARGV_LOG"
total=$(wc -l < "$PS_ANSWERS_FILE" | tr -d ' ')
idx="$n"
[ "$idx" -gt "$total" ] && idx="$total"
ans="$(sed -n "${idx}p" "$PS_ANSWERS_FILE")"
if [ "$ans" = "GONE" ]; then
  exit 1
fi
printf '%s\\n' "$ans"
"""


def _pid_alive(pid_text):
    try:
        os.kill(int(pid_text), 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    return True


def _wait_until(predicate, timeout=5.0, interval=0.05):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if predicate():
            return True
        time.sleep(interval)
    return predicate()


def _header_version(text):
    """The launcher's live version, as a tuple. A launcher header carries its versions newest-first,
    so the topmost `# Version:` line is the current one."""
    match = re.search(r"^# Version: (\d+)\.(\d+)\.(\d+)", text, re.M)
    assert match, "the launcher header carries no `# Version:` line"
    return tuple(int(group) for group in match.groups())


def _counted_calls(path):
    """The stub `ps`'s running call count, read tolerantly — the stub rewrites the file on every
    call, so a read can land mid-write and see a partial or empty value."""
    try:
        return int(path.read_text().strip())
    except (OSError, ValueError):
        return 0


def _read_when_present(path, timeout=5.0, interval=0.05):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if path.exists():
            text = path.read_text().strip()
            if text:
                return text
        time.sleep(interval)
    return None


@pytest.fixture
def run(tmp_path, warm_executables):
    """`run(*cli_args) -> CompletedProcess`, invoking the real launcher with `tmp_path` as cwd.

    Helpers hang off the callable — see each one's docstring below. The tree starts empty; each
    test builds only the pieces its case needs via `run.skill(...)` / `run.project(...)`.
    """
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    warm_executables.link(bin_dir / "claude", CLAUDE_STUB)

    watcher_stub = tmp_path / "watch_agent_stub.py"
    watcher_stub.write_text(WATCHER_STUB)

    notifier_stub = warm_executables.link(tmp_path / "notify_stub.sh", NOTIFIER_STUB)
    watcher_release = tmp_path / "watcher_release"

    claude_argv_dir = tmp_path / "claude_argv"
    claude_argv_dir.mkdir()
    watcher_argv_dir = tmp_path / "watcher_argv"
    watcher_argv_dir.mkdir()
    notifier_log = tmp_path / "notifier_argv.log"
    seq_log = tmp_path / "call_sequence.log"

    env = dict(os.environ)
    env["PATH"] = f"{bin_dir}{os.pathsep}{env['PATH']}"
    # Points at a path nothing occupies, so this fixture never reads this machine's real
    # published telemetry endpoint (`a-launcher-tags-its-own-run`) — a launcher's own suite
    # is isolated from real machine state exactly like the watcher and the notifier above.
    env["INSTRUMENT_RUN_ENDPOINT_FILE"] = str(tmp_path / "no-instrument-endpoint")
    # Explicitly unconfigured: absent would let the source host's own setting answer, and a case
    # that is not about the telemetry command must not depend on this machine's package.
    env[support.COMMAND_VARIABLE] = ""
    env["CLAUDE_ARGV_DIR"] = str(claude_argv_dir)
    env["WATCHER_ARGV_DIR"] = str(watcher_argv_dir)
    env["NOTIFIER_ARGV_LOG"] = str(notifier_log)
    env["SEQ_LOG"] = str(seq_log)
    env["WATCHER_STUB_RELEASE"] = str(watcher_release)
    env["LAUNCH_COLD_READ_WATCHER"] = str(watcher_stub)
    env["LAUNCH_COLD_READ_NOTIFIER"] = str(notifier_stub)
    # Pinned to the instance root by default, so every case that never calls `run.skills_root(...)`
    # keeps today's meaning: the skills root and the instance are the same directory, exactly as
    # they were before the skills root existed as a separate concept.
    env["LAUNCH_COLD_READ_SKILLS_ROOT"] = str(tmp_path)
    env.pop("KENSAIAPP_NOTIFIER", None)
    # The instance's own provider file: an unforced launch reads it at the instance root.
    (tmp_path / ".providers.toml").write_text(_PROVIDER_EXAMPLE.read_text(encoding="utf-8"))
    env["HOME"] = str(tmp_path / "home")
    (tmp_path / "home").mkdir()

    # No deadline of its own: the launch is waited on until it exits, and the suite's one hang
    # limit (core/pytest.ini) is the only bound. A 30s limit here failed four cases under a loaded
    # full-suite run while the launcher was still working.
    def _run(*cli_args):
        return subprocess.run(
            [str(_SCRIPT), *cli_args],
            cwd=str(tmp_path),
            capture_output=True,
            text=True,
            env=env,
        )

    def _skill(name, substance=None, manifest=True, version_lines=None, root=None):
        """Write `.claude/skills/<name>/` under `root` (default: `tmp_path`, the instance).
        `substance` is a list of repo-relative paths for `stack.json` (default: just the skill's
        own SKILL.md — a single-entry manifest). `version_lines` maps a substance path to the
        `version:` string its frontmatter should carry (default: "1.0.0" for every entry not
        named). `root` lets a case build the skill under a skills root apart from the instance."""
        base = root if root is not None else tmp_path
        skill_dir = base / ".claude" / "skills" / name
        skill_dir.mkdir(parents=True, exist_ok=True)
        version_lines = version_lines or {}
        skill_md = skill_dir / "SKILL.md"
        skill_ver = version_lines.get(f".claude/skills/{name}/SKILL.md", "1.0.0")
        skill_md.write_text(f"---\nname: {name}\nmetadata:\n  version: \"{skill_ver}\"\n---\n# skill\n")
        substance = substance if substance is not None else [f".claude/skills/{name}/SKILL.md"]
        for path in substance:
            if path == f".claude/skills/{name}/SKILL.md":
                continue
            p = base / path
            p.parent.mkdir(parents=True, exist_ok=True)
            ver = version_lines.get(path, "1.0.0")
            p.write_text(f'version: "{ver}"\n\n# prompt\n')
        if manifest:
            (skill_dir / "stack.json").write_text(
                json.dumps({"version": 1, "substance": substance})
            )
        return skill_dir

    def _grouped_skill(name, group="g", substance=None, manifest=True, version_lines=None, root=None):
        """Same as `_skill`, but built only under the grouped layout —
        `skills/<group>/.claude/skills/<name>` — with no flat `.claude/skills/` at all. Substance
        entries default to the skill's own grouped-repo-relative SKILL.md, matching manifest.py's
        literal-path containment check (a substance path is repo-relative to `root` regardless of
        which layout the skill physically sits under). `root` lets a case build the skill under a
        skills root apart from the instance (default: `tmp_path`)."""
        base = root if root is not None else tmp_path
        skill_dir = base / "skills" / group / ".claude" / "skills" / name
        skill_dir.mkdir(parents=True, exist_ok=True)
        version_lines = version_lines or {}
        skill_rel = f"skills/{group}/.claude/skills/{name}/SKILL.md"
        skill_md = skill_dir / "SKILL.md"
        skill_ver = version_lines.get(skill_rel, "1.0.0")
        skill_md.write_text(f"---\nname: {name}\nmetadata:\n  version: \"{skill_ver}\"\n---\n# skill\n")
        substance = substance if substance is not None else [skill_rel]
        for path in substance:
            if path == skill_rel:
                continue
            p = base / path
            p.parent.mkdir(parents=True, exist_ok=True)
            ver = version_lines.get(path, "1.0.0")
            p.write_text(f'version: "{ver}"\n\n# prompt\n')
        if manifest:
            (skill_dir / "stack.json").write_text(
                json.dumps({"version": 1, "substance": substance})
            )
        return skill_dir

    def _bare_grouped_skill(name, group="g"):
        d = tmp_path / "skills" / group / ".claude" / "skills" / name
        d.mkdir(parents=True, exist_ok=True)
        return d

    def _project(name, stations=None):
        """Write `system/projects/<name>/project.md` + its shukuba folder. `stations` is a list of
        station-file basenames (e.g. `["2026-08-01_uxd-prompt-and-skill.md"]`); default: one."""
        project_dir = tmp_path / "system" / "projects" / name
        project_dir.mkdir(parents=True, exist_ok=True)
        (project_dir / "project.md").write_text(f"# {name}\n\n**Product path:** .\n**Behave:** none — a test card\n")
        shukuba = project_dir / "journey" / "shukuba"
        shukuba.mkdir(parents=True, exist_ok=True)
        (shukuba / "README.md").write_text("# readme\n")
        if stations is None:
            stations = ["2026-08-01_a-station.md"]
        for s in stations:
            (shukuba / s).write_text(f"# station\n\nSlug: {s}\n")
        (shukuba / "trail").mkdir(exist_ok=True)
        (shukuba / "parked").mkdir(exist_ok=True)
        return project_dir

    def _argv_from_nul_file(path):
        """One call's argv, decoded from the stub's NUL-separated log (never `.splitlines()` — a
        prompt argv token carries its own embedded newlines, so only a NUL delimiter is unambiguous)."""
        raw = path.read_bytes()
        parts = raw.split(b"\0")
        if parts and parts[-1] == b"":
            parts = parts[:-1]
        return [p.decode("utf-8") for p in parts]

    def _claude_calls():
        """Each `claude` invocation's argv, in call order."""
        files = sorted(claude_argv_dir.glob("call-*.argv"), key=lambda p: int(p.stem.split("-")[1]))
        return [_argv_from_nul_file(f) for f in files]

    def _watcher_calls(expected=None):
        """Each `watch_agent.py` invocation's argv, in call order.

        `expected` is the TOTAL number of recorded calls to wait for — the one synchronous
        `--list-ids` snapshot plus one file per detached spawn. So a three-reader run expects 4.

        It matters because the launcher detaches its watchers and deliberately never waits for
        them (pinned by `test_all_n_plus_one_runs_are_launched_and_none_blocks_another`). A poll
        that stops at the first file hands back a set that is still filling, and a caller
        asserting on three of them fails whenever the machine is loaded enough for the other two
        to lag — which is most of a full-suite run and almost none of a single-test run.

        Left as `None`, it keeps the wait-for-any behaviour, which is what a caller asserting the
        list is EMPTY wants: absence cannot be observed early, so those callers wait out the full
        timeout. On timeout the partial list is returned rather than `[]`, so a failure reports
        what actually landed.
        """
        # Two budgets, because the two modes pay for them differently. Waiting for a COUNT returns
        # the instant the count is met, so a generous budget is free on the happy path and only
        # lengthens a genuine failure — and it has to cover N detached python interpreters starting
        # under load, which 3s does not (measured: under four concurrent runs of this file, 2 of 3
        # spawns landed inside 3s and the assertion saw `2 == 3`). Waiting for ABSENCE can never
        # return early, so its budget is paid in full on every one of those calls and stays short.
        attempts = 400 if expected is not None else 60   # 20s vs 3s, at 0.05s each
        files = []
        for _ in range(attempts):
            files = sorted(watcher_argv_dir.glob("call-*.argv"), key=lambda p: int(p.stem.split("-")[1]))
            enough = len(files) >= expected if expected is not None else bool(files)
            if enough:
                return [_argv_from_nul_file(f) for f in files]
            time.sleep(0.05)
        return [_argv_from_nul_file(f) for f in files]

    def _stub(name, body):
        """Put the warm stub for `body` in this case's `bin/` as `name`, replacing what is there
        (the fixture's own `claude`) rather than writing through it into the shared file."""
        destination = bin_dir / name
        destination.unlink(missing_ok=True)
        return warm_executables.link(destination, body)

    def _hold_watcher_until(record):
        """Keep every watcher stub alive until `record` has content, or this case ends."""
        env["WATCHER_STUB_HOLD_UNTIL"] = str(record)

    def _no_notifier():
        env["LAUNCH_COLD_READ_NOTIFIER"] = str(tmp_path / "nope" / "missing.sh")

    def _default_watcher():
        env.pop("LAUNCH_COLD_READ_WATCHER", None)

    def _other_root():
        """A directory apart from `tmp_path`'s own `.claude/skills` / `skills/` layout — for a
        case that builds a skill under a skills root distinct from the instance. Nested under
        `tmp_path` for cleanup, but never a path the launcher's own instance-relative resolution
        (`.claude/skills`, `skills/*`) would ever reach on its own."""
        d = tmp_path / "elsewhere"
        d.mkdir(exist_ok=True)
        return d

    def _skills_root(path):
        env["LAUNCH_COLD_READ_SKILLS_ROOT"] = str(path)

    def _default_skills_root():
        env.pop("LAUNCH_COLD_READ_SKILLS_ROOT", None)

    def _call_sequence():
        """Both stubs append one token per invocation to a single shared log, so a test can assert
        the ORDER of events across them (the per-stub argv dirs cannot: they are separate files)."""
        return seq_log.read_text().splitlines() if seq_log.exists() else []

    _run.root = tmp_path
    _run.call_sequence = _call_sequence
    _run.skill = _skill
    _run.grouped_skill = _grouped_skill
    _run.bare_grouped_skill = _bare_grouped_skill
    _run.project = _project
    _run.claude_calls = _claude_calls
    _run.watcher_calls = _watcher_calls
    _run.no_notifier = _no_notifier
    _run.default_watcher = _default_watcher
    _run.other_root = _other_root
    _run.skills_root = _skills_root
    _run.default_skills_root = _default_skills_root
    _run.env = env
    _run.stub = _stub
    _run.hold_watcher_until = _hold_watcher_until
    yield _run
    watcher_release.touch()


# =====================================================================================
# Task 2 — the three fixed prompts
#
# Content assertions read --dry-run's stdout, which prints each prompt's text RAW (not shell-`%q`
# escaped, unlike the single-line prompts of sibling launchers) — these prompts are long structured
# documents, not a copy-paste one-liner, so raw display is what "prints every command in full" means
# here and is what makes a plain substring assertion meaningful. Each test isolates one reader's
# block by splitting on the "----- [" markers the dry-run output uses between runs.
# =====================================================================================


def _dry_run_blocks(stdout):
    """dry-run stdout, split into one block of text per planned run (in order)."""
    parts = stdout.split("----- [")[1:]
    return ["----- [" + p for p in parts]


def _two_file_dry_run(run, skill="product-uxd"):
    run.skill(
        skill,
        substance=[
            f".claude/skills/{skill}/SKILL.md",
            "skills/cdo/.claude/skills/product-uxd/prompts/rich.md",
        ],
    )
    run.project("demo-product", stations=["2026-08-01_uxd-prompt-and-skill.md"])
    result = run(skill, "--project", "demo-product", "--dry-run")
    assert result.returncode == 0, result.stderr
    return result, _dry_run_blocks(result.stdout)


# =====================================================================================
# Task 3 — launch, the per-reader watchers, and keep-awake
# =====================================================================================


def _launch_two_file(run, skill="product-uxd", extra_args=()):
    run.skill(
        skill,
        substance=[
            f".claude/skills/{skill}/SKILL.md",
            "skills/cdo/.claude/skills/product-uxd/prompts/rich.md",
        ],
    )
    run.project("demo-product", stations=["2026-08-01_uxd-prompt-and-skill.md"])
    result = run(skill, "--project", "demo-product", *extra_args)
    return result
