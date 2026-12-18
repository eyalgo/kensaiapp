"""Contract tests for `companion-self-answer/launcher.sh` (rebuilt v2).

**v1 is deleted (`b68d56de`) and is not the model.** It addressed a bare `<target>` — a
`REFERENCE_ROOT/../<target>` guess that could not reach a satellite living elsewhere, could not
take `<satellite>/<project>` addressing, and could not be told which companion to answer at all
(its prompt was fixed at "scoped to the target"). This suite proves none of that comes back.

**The model was the product document launchers', `product-fdr`'s first.** This launcher takes `<project> <document>`, resolves
the project card exactly as every `product-*` sibling does (`Product path:`, stripped through its
trailing HTML comment, external-vs-internal `--add-dir`), and resolves `<document>` against the
`docs/` **directory entry** — matched case-insensitively, used at the case the FILE carries, and
the companion taken beside it. Never a path, never an instance, never a `case` arm naming a
document. The case is read rather than composed because six of the seven documents are upper-case
on disk and the FDR alone is lower, so no casing rule fits all seven and any that tried would
need the list this launcher may not hold.

**The one designed part, kept from v1 because it was never the defect: seat resolution.** The
seat is read at launch time from the companion the run will answer — never mapped from a table —
in this order: read the companion's `re-run \\`<skill>\\`` line, read that skill's own launcher's
`--agent` value (bare-identity folder first, then the fixed prompt-literal grep). Two fallbacks,
neither a halt: no seat derivable, or a seat whose agent file is not on disk — both launch a
seatless session. The run's model is the producing skill's own (`intelligence/<provider>.md`),
never a fallback of this launcher's.

Two env overrides beyond the usual watcher/notifier pair, kept from v1 for the same reason:
`LAUNCH_COMPANION_SELF_ANSWER_LAUNCHERS_DIR` / `_AGENT_GROUPS_DIR` stand in for `<CORE>/launchers/`
and the groups directory `skills/`, so seat resolution is proven on a fixture tree, never on
whatever this repo happens to hold that day.

Isolation: the real script at its real location, an independent `tmp_path` tree standing in for a
whole instance.
"""


from __future__ import annotations
import ast
import json
import os
import re
import shlex
import shutil
import subprocess
import time
from pathlib import Path
import pytest
import test_support_instance_root
from test_support_python3_stub import python3_calls_outside_uv, python3_that_only_fails
import launcher_telemetry_test_support as support
from provenance_test_support import (
    assert_provenance_stamped,
    telemetry_pairs,
)
from test_skill_launcher_telemetry import install_telemetry_command
from kensaiapp_launchers_conftest import (
    _PRINT_RUN_HEAD,
    assert_launch_recorded_its_identity,
    _granted_dirs,
    _plugin_skills,
    _prompt_of,
    _provider_argv,
    _without_session_id,
)

from test_companion_self_answer_shared_helpers_3 import (
    REFUSING_READER_STUB,
    _ABSENT_WAIT,
    run,
)
from test_companion_self_answer_document_homes import (
    _launched_prompt,
)
from test_companion_self_answer_shared_helpers_2 import (
    _prompt_in,
    _run_entries,
    _seat_fixture,
)



# --- the runs of one launch go one after another, live — and the caller hears once -----------
#   A multi-group launch hands its commands to one detached sequence runner. These cases drive the
#   real launcher, the real sequence runner and (where the callback is the subject) the real
#   watcher, with a provider stub that records when each run started and ended, and can be held
#   alive until the case releases it.

SEAT_STUB = """#!/usr/bin/env python3
import json, os, sys, time
record_dir = os.environ.get("SEAT_RECORD_DIR")
if not record_dir:
    sys.exit(0)
argv = sys.argv[1:]
seat = argv[argv.index("--agent") + 1] if "--agent" in argv else "seatless"
path = os.path.join(record_dir, seat + ".json")
record = {"argv": argv, "pid": os.getpid(), "start": time.time(), "end": None}


def save():
    with open(path + ".tmp", "w") as fh:
        json.dump(record, fh)
    os.replace(path + ".tmp", path)


save()
time.sleep(0.3)
failing = seat in os.environ.get("SEAT_STUB_FAIL", "").split(",")
if not failing:
    print(json.dumps({"type": "result", "subtype": "success", "is_error": False,
                      "result": "ok"}), flush=True)
if seat == os.environ.get("SEAT_STUB_HOLD"):
    release = os.environ["SEAT_STUB_RELEASE_FILE"]
    deadline = time.time() + 120
    while not os.path.exists(release) and time.time() < deadline:
        time.sleep(0.05)
record["end"] = time.time()
save()
sys.exit(1 if failing else 0)
"""

COUNTING_WATCHER_STUB = """import json, os, sys
with open(os.environ["WATCHER_COUNT_LOG"], "a") as fh:
    fh.write(json.dumps(sys.argv[1:]) + "\\n")
"""

_THREE_SEATS = [("1.1", None, False), ("1.2", "cpo", False), ("2.1", "cdo", False)]


def _seat_stub(run, **env):
    """Replace the fixture's provider stub with one that records each run, and return the
    directory it records into (one `<seat>.json` per run: argv, pid, start, end)."""
    records = run.root / "seat_records"
    records.mkdir()
    claude = run.root / "bin" / "claude"
    claude.unlink()
    claude.write_text(SEAT_STUB)
    claude.chmod(0o755)
    run.env["SEAT_RECORD_DIR"] = str(records)
    run.env.update(env)
    return records


def _records(records):
    return {p.stem: json.loads(p.read_text()) for p in records.glob("*.json")}


def _wait_for(predicate):
    # Every caller waits for something that will happen, so there is no deadline of this file's
    # own — the suite's per-test timeout bounds it.
    while True:
        value = predicate()
        if value:
            return value
        time.sleep(0.05)


def _all_ended(records, count):
    found = _records(records)
    return found if len(found) == count and all(r["end"] for r in found.values()) else None


def _record_pid(stdout):
    return next(json.loads(line) for line in stdout.splitlines() if line.startswith("{"))["pid"]


def _hook(run):
    """A completion hook that appends `<provider>:<outcome>` per call, for the real watcher."""
    run.env.pop("LAUNCH_COMPANION_SELF_ANSWER_WATCHER")
    calls = run.root / "hook-calls"
    run.env["TEST_HOOK_RESULT"] = str(calls)
    hook = run.root / "completion-hook"
    hook.write_text(
        '#!/bin/sh\n'
        'printf "%s:%s\\n" "$KENSAIAPP_AGENT_PROVIDER" "$1" >> "$TEST_HOOK_RESULT"\n')
    hook.chmod(0o755)
    run.env["DETACH_WATCHER_ON_COMPLETE"] = str(hook)
    return calls


def _calls(path):
    return path.read_text().splitlines() if path.exists() else []


def test_live_groups_do_not_overlap_after_earlier_failure(run):
    _seat_fixture(run, _THREE_SEATS)
    release = run.root / "release"
    records = _seat_stub(run, SEAT_STUB_FAIL="cto", SEAT_STUB_HOLD="cto",
                         SEAT_STUB_RELEASE_FILE=str(release))

    result = run("example-product", "fdr")

    assert result.returncode == 0, result.stderr
    assert _wait_for(lambda: "cto" in _records(records)), "run 1 never started"
    assert set(_records(records)) == {"cto"} and _records(records)["cto"]["end"] is None, (
        "the launcher did not return while run 1 was still going")
    release.touch()
    done = _wait_for(lambda: _all_ended(records, 3))
    assert done, _records(records)
    ordered = sorted(done.items(), key=lambda item: item[1]["start"])
    assert [seat for seat, _ in ordered] == ["cto", "cpo", "cdo"]
    for (_, earlier), (_, later) in zip(ordered, ordered[1:]):
        assert earlier["end"] <= later["start"]


def test_watcher_is_started_once_for_sequence_completion(run):
    _seat_fixture(run, _THREE_SEATS)
    _seat_stub(run)
    counting = run.root / "counting_watcher.py"
    counting.write_text(COUNTING_WATCHER_STUB)
    run.env["LAUNCH_COMPANION_SELF_ANSWER_WATCHER"] = str(counting)
    log = run.root / "watcher_calls.log"
    run.env["WATCHER_COUNT_LOG"] = str(log)

    result = run("example-product", "fdr")

    assert result.returncode == 0, result.stderr
    assert _wait_for(lambda: log.exists() and log.read_text())
    time.sleep(1.0)
    calls = [json.loads(line) for line in log.read_text().splitlines()]
    assert len(calls) == 1
    argv = calls[0]
    assert argv[argv.index("--pid") + 1] == str(_record_pid(result.stdout))
    watched = argv[argv.index("--log") + 1]
    assert watched.startswith(str(run.root / "system" / "logs")) and watched.endswith(
        "-completion.jsonl"), watched
    assert argv[argv.index("--reporter") + 1] == "companion-self-answer"


def test_completion_callback_waits_for_last_process_exit(run):
    _seat_fixture(run, _THREE_SEATS)
    release = run.root / "release"
    records = _seat_stub(run, SEAT_STUB_HOLD="cdo", SEAT_STUB_RELEASE_FILE=str(release))
    calls = _hook(run)

    result = run("example-product", "fdr")

    assert result.returncode == 0, result.stderr
    # The last run has written its terminal event and is held alive; the two before it ended.
    assert _wait_for(lambda: "cdo" in _records(records)), _records(records)
    assert all(_records(records)[seat]["end"] for seat in ("cto", "cpo"))
    time.sleep(8.0)   # longer than the watcher's own poll interval
    assert _calls(calls) == [], "the callback fired while the last run's process was alive"
    release.touch()
    assert _wait_for(lambda: _calls(calls)), "the callback never fired after the last run ended"
    time.sleep(2.0)
    assert _calls(calls) == ["claude:completed"]


def test_final_failed_run_still_has_one_post_sequence_callback(run):
    _seat_fixture(run, _THREE_SEATS)
    records = _seat_stub(run, SEAT_STUB_FAIL="cdo")
    calls = _hook(run)

    result = run("example-product", "fdr")

    assert result.returncode == 0, result.stderr
    assert _wait_for(lambda: _all_ended(records, 3))
    assert _wait_for(lambda: _calls(calls)), "no callback after the sequence ended"
    time.sleep(2.0)
    assert _calls(calls) == ["claude:failed"]


def test_keep_awake_covers_whole_sequence(run):
    _seat_fixture(run, _THREE_SEATS)
    _seat_stub(run)
    run.hold_watcher_until_kept_awake()

    result = run("example-product", "fdr", "--keep-awake")

    assert result.returncode == 0, result.stderr
    assert run.caffeinate_calls() == 1
    time.sleep(1.0)
    assert run.caffeinate_calls() == 1, "keep-awake was bound once per run, not once per watcher"
    watcher = run.watcher_argv()
    assert watcher[watcher.index("--pid") + 1] == str(_record_pid(result.stdout))


def test_identity_records_sequence_run_and_single_watcher(run):
    _seat_fixture(run, _THREE_SEATS)
    release = run.root / "release"
    records = _seat_stub(run, SEAT_STUB_HOLD="cto", SEAT_STUB_RELEASE_FILE=str(release))
    identity_file = run.root / "launch.identity.json"
    run.env["DETACHED_RUN_IDENTITY_FILE"] = str(identity_file)
    try:
        result = run("example-product", "fdr")

        assert result.returncode == 0, result.stderr
        assert_launch_recorded_its_identity(result.stdout, identity_file)
        assert _wait_for(lambda: "cto" in _records(records))
        provider_pid = _records(records)["cto"]["pid"]
        sequence_pid = _record_pid(result.stdout)
        assert provider_pid != sequence_pid

        os.kill(sequence_pid, 15)   # the stop a walk sends its recorded run

        def provider_gone():
            try:
                os.kill(provider_pid, 0)
            except ProcessLookupError:
                return True
            return False
        assert _wait_for(provider_gone), "a stop did not reach the active provider run"
        time.sleep(3.0)
        assert set(_records(records)) == {"cto"}, "a stopped sequence started a successor"
    finally:
        release.touch()


def test_any_refused_group_command_prevents_entire_launch(run):
    _seat_fixture(run, _THREE_SEATS)
    records = _seat_stub(run)
    # The launcher's Python goes through the runner, which runs `uv`: the refusal sits on `uv`,
    # whose arguments end with the command the runner was given.
    shim = run.root / "bin" / "uv"
    shim.write_text(
        "#!/bin/sh\n"
        'case " $* " in *" --agent cdo "*) case " $* " in *" --dry-run "*) '
        'echo "refused cdo" >&2; exit 7 ;; esac ;; esac\n'
        f'exec {shlex.quote(shutil.which("uv"))} "$@"\n')
    shim.chmod(0o755)

    result = run("example-product", "fdr")

    assert result.returncode != 0
    assert "nothing launched" in result.stderr
    assert _records(records) == {}
    assert not (run.root / "system" / "logs").exists(), "a refused launch wrote a plan or a log"
    assert run.watcher_argv(wait=_ABSENT_WAIT) == []


def test_reader_failure_reports_grouping_skipped_and_launches_once(run):
    _seat_fixture(run, _THREE_SEATS)
    refusing_reader = run.root / "refusing_companion_items.py"
    refusing_reader.write_text(REFUSING_READER_STUB)
    run.env["LAUNCH_COMPANION_SELF_ANSWER_COMPANION_ITEMS"] = str(refusing_reader)

    result = run("example-product", "fdr")
    argv = run.launched_argv()

    assert result.returncode == 0, result.stderr
    assert result.stdout.count("Grouping:  skipped") == 1, result.stdout
    assert "Sequence log" not in result.stdout and "Answer only these items" not in " ".join(argv)
    assert argv != []


def test_seatless_causes_merge_without_losing_items_or_explanations(run):
    _seat_fixture(run, [("1.1", None, False), ("1.2", "cfo", False), ("1.3", "cfo", False),
                        ("2.1", "delegate", False), ("2.2", "other", False),
                        ("3.1", "cpo", False)],
                  producer="ghost", agents=("cpo",))
    run.agent_path("ghost").unlink()   # the producer's seat has no agent file
    run.write_agent("delegate", "# delegate\n")   # an agent file and no loader

    result = run("example-product", "fdr", "--dry-run")

    assert result.returncode == 0, result.stderr
    entries = _run_entries(result.stdout)
    assert [(e["seat"], e["items"]) for e in entries] == [
        ("seatless", ["1.1", "1.2", "1.3", "2.1", "2.2"]), ("cpo", ["3.1"])]
    prompt = _prompt_in(entries[0]["argv"])
    for named in ("ghost", "cfo", "other"):
        assert prompt.count(f"'{named}' seat") == 1, prompt
    assert "delegate" not in prompt
    assert "'cfo'" not in _prompt_in(entries[1]["argv"])


def test_plan_preserves_prompt_paths_and_item_lists_as_argv(run):
    companion = _seat_fixture(run, [("1.1", None, False), ("1.2", "cpo", False)],
                              product_path="products/it's \"odd\" $dir `x`")
    records = _seat_stub(run)

    result = run("example-product", "fdr")

    assert result.returncode == 0, result.stderr
    done = _wait_for(lambda: _all_ended(records, 2))
    assert done, _records(records)
    base = f"invoke the companion-self-answer skill for the companion at {companion}."
    prompts = {seat: next(a for a in record["argv"] if a.startswith("invoke the companion"))
               for seat, record in done.items()}
    launched = _launched_prompt(companion)   # today's prompt as the adapter hands it to a run
    assert prompts == {
        "cto": launched.replace(base, f"{base} Answer only these items: 1.1."),
        "cpo": launched.replace(base, f"{base} Answer only these items: 1.2."),
    }
