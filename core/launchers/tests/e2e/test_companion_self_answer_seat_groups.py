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
    _ABSENT_WAIT,
    _CORE_DIR,
    _telemetry_command,
    run,
)
from test_companion_self_answer_shared_helpers_2 import (
    _MAIN_UNTAGGED_DRY_RUN_HEAD,
    _PROVIDERS,
    _agent_of,
    _effort_levels,
    _items_text,
    _models,
    _one_run_dry,
    _prompt_in,
    _run_entries,
    _seat_fixture,
)
from test_companion_self_answer_document_homes import (
    _launched_prompt,
)



def test_untagged_dry_run_matches_main_output(run):
    _telemetry_command(run)
    product = run.project("example-product")
    run.document(product, "fdr")
    (product / "docs" / "fdr_open_issues.md").write_text(
        _items_text([("1.1", None, False), ("1.2", None, False)]))
    run.skill_launcher("product-fdr", agent="principal-pm")
    run.agent_file("principal-pm")

    result = run("example-product", "fdr", "--dry-run")

    assert result.returncode == 0, result.stderr
    out = result.stdout.replace(str(run.root), "<ROOT>")
    pin = re.search(r"^Pin: (.*) \(inherited\)$", out, flags=re.M)[1]
    out = out.replace(pin, "<PIN>")
    out = re.sub(r"--session-id \S+", "--session-id <SESSION>", out)
    out = re.sub(r"instances/[0-9a-f]+/", "instances/<HASH>/", out)
    out = re.sub(r"settings-[0-9a-f]{16}\.json", "settings-<DIGEST>.json", out)
    head, agents, tail = out.partition(" --agents '")
    assert head == _MAIN_UNTAGGED_DRY_RUN_HEAD, out
    assert agents and tail.endswith("}}' --add-dir=<PIN>\n"), tail[-80:]
    assert "Answer only these items" not in out and "Run 1 of" not in out


def test_seat_groups_keep_first_item_order_and_only_their_items(run):
    _seat_fixture(run, [("1.1", None, False), ("1.2", "cpo", False), ("2.1", "cdo", False),
                        ("2.2", "cpo", False)])

    result = run("example-product", "fdr", "--dry-run")

    assert result.returncode == 0, result.stderr
    entries = _run_entries(result.stdout)
    assert [(e["index"], e["of"], e["seat"], e["items"]) for e in entries] == [
        (1, 3, "cto", ["1.1"]), (2, 3, "cpo", ["1.2", "2.2"]), (3, 3, "cdo", ["2.1"])]
    assert [_agent_of(e["argv"]) for e in entries] == ["cto", "cpo", "cdo"]
    assert [e["reason"] != "" for e in entries] == [True, True, True]
    for entry in entries:
        assert f"Answer only these items: {', '.join(entry['items'])}." in _prompt_in(entry["argv"])
    assert run.launched_argv(wait=_ABSENT_WAIT) == []


def test_unknown_tag_keeps_item_and_names_unavailable_seat(run):
    _seat_fixture(run, [("1.1", None, False), ("1.2", "cfo", False)])

    result = run("example-product", "fdr", "--dry-run")

    assert result.returncode == 0, result.stderr
    entries = _run_entries(result.stdout)
    assert [(e["seat"], e["items"]) for e in entries] == [("cto", ["1.1"]), ("seatless", ["1.2"])]
    seatless = entries[1]["argv"]
    assert _agent_of(seatless) is None
    assert "Answer only these items: 1.2." in _prompt_in(seatless)
    assert "'cfo' seat" in _prompt_in(seatless)
    assert "'cfo'" not in _prompt_in(entries[0]["argv"])


def test_a_launch_whose_every_item_names_an_unavailable_seat_runs_seatless_and_says_so(run):
    companion = _seat_fixture(run, [("1.1", "cfo", False), ("1.2", "cfo", False)])

    result, argv = _one_run_dry(run)

    assert _agent_of(argv) is None
    prompt = _prompt_in(argv)
    assert prompt.startswith(f"invoke the companion-self-answer skill for the companion at "
                             f"{companion}.")
    assert "'cfo' seat" in prompt and prompt.count("'cfo' seat") == 1
    assert "Answer only these items" not in prompt


def test_tag_case_uses_agent_file_spelling(run):
    _seat_fixture(run, [("1.1", "CPO", False)])

    result, argv = _one_run_dry(run)

    assert _agent_of(argv) == "cpo"


def test_posture_free_tag_is_answered_seatless(run):
    _seat_fixture(run, [("1.1", None, False), ("1.2", "delegate", False)])
    run.write_agent("delegate", "# delegate\n")   # an agent file and no loader

    result = run("example-product", "fdr", "--dry-run")

    assert result.returncode == 0, result.stderr
    entries = _run_entries(result.stdout)
    assert [(e["seat"], e["items"]) for e in entries] == [("cto", ["1.1"]), ("seatless", ["1.2"])]
    assert _agent_of(entries[1]["argv"]) is None
    assert "delegate" not in _prompt_in(entries[1]["argv"])


def test_tagged_and_untagged_same_seat_merge_into_one_run(run):
    companion = _seat_fixture(run, [("1.1", "cto", False), ("1.2", None, False)])

    result, argv = _one_run_dry(run)

    assert _agent_of(argv) == "cto"
    assert _prompt_in(argv) == _launched_prompt(companion)


def test_single_tagged_group_uses_that_seat_and_original_prompt(run):
    companion = _seat_fixture(run, [("1.1", "cpo", False), ("1.2", "cpo", False)])

    result, argv = _one_run_dry(run)

    assert _agent_of(argv) == "cpo"
    assert _prompt_in(argv) == _launched_prompt(companion)
    assert "Seat:      cpo" in result.stdout


def test_absent_or_fully_answered_companion_uses_original_launch(run):
    # An absent companion is one run, as before.
    product = run.project("example-product")
    run.document(product, "fdr")
    absent, argv = _one_run_dry(run)
    assert "Companion: absent" in absent.stdout
    assert "Seat:      none derivable" in absent.stdout
    assert _agent_of(argv) is None


def test_answered_tagged_items_never_create_a_group(run):
    companion = _seat_fixture(run, [("1.1", "cpo", True), ("1.2", None, False)])

    result, argv = _one_run_dry(run)

    assert _agent_of(argv) == "cto"
    assert _prompt_in(argv) == _launched_prompt(companion)


def test_a_fully_answered_companion_launches_once_under_the_producer(run):
    companion = _seat_fixture(run, [("1.1", "cpo", True), ("1.2", "cdo", True)])

    result, argv = _one_run_dry(run)

    assert _agent_of(argv) == "cto"
    assert _prompt_in(argv) == _launched_prompt(companion)


@pytest.mark.parametrize("provider", _PROVIDERS)
def test_every_seat_uses_one_provider_producer_model_and_high_effort(run, provider):
    _seat_fixture(run, [("1.1", None, False), ("1.2", "cpo", False), ("2.1", "cdo", False)])

    result = run("example-product", "fdr", "--provider", provider, "--dry-run")

    assert result.returncode == 0, result.stderr
    entries = _run_entries(result.stdout)
    assert [e["seat"] for e in entries] == ["cto", "cpo", "cdo"]
    for entry in entries:
        assert _models(entry["argv"]) == ["claude-m-1"]
        assert _effort_levels(entry["argv"], provider) == ["high"]
        prompt = entry["argv"][-1] if provider != "claude" else _prompt_in(entry["argv"])
        assert f"Answer only these items: {', '.join(entry['items'])}." in prompt
        if provider == "claude":
            assert _agent_of(entry["argv"]) == entry["seat"]
        elif provider == "codex":
            assert f"Take the {entry['seat']} seat" in prompt
            assert "--skill-name" in entry["argv"]  # the skill the run is granted
        else:
            assert f"You are running as the {entry['seat']} agent" in prompt


@pytest.mark.parametrize("flag, variable, expected", [
    (["--provider", "codex"], "gemini", "codex"),
    ([], "gemini", "gemini"),
])
def test_multi_run_provider_precedence_is_flag_then_environment(run, flag, variable, expected):
    _seat_fixture(run, [("1.1", None, False), ("1.2", "cpo", False)])
    run.env["KENSAIAPP_AGENT_PROVIDER"] = variable

    result = run("example-product", "fdr", *flag, "--dry-run")

    assert result.returncode == 0, result.stderr
    entries = _run_entries(result.stdout)
    assert len(entries) == 2
    expected_heads = {"codex": ("codex", "codex-skill"), "gemini": ("agy",)}[expected]
    assert [e["argv"][0] in expected_heads for e in entries] == [True, True]


def test_multi_group_dry_run_starts_nothing(run):
    _seat_fixture(run, [("1.1", None, False), ("1.2", "cpo", False)])

    result = run("example-product", "fdr", "--dry-run")

    assert result.returncode == 0, result.stderr
    assert [e["seat"] for e in _run_entries(result.stdout)] == ["cto", "cpo"]
    assert run.launched_argv(wait=_ABSENT_WAIT) == []
    assert not (run.root / "system" / "logs").exists(), "a dry run wrote a plan or a log"


def test_item_list_prompt_matches_skill_input_literal(run):
    skill = (_CORE_DIR.parent / "skills" / "companion" / ".claude" / "skills" / "companion-self-answer" / "SKILL.md")
    quoted = re.search(r"^> `(Answer only these items: <n>, <n>\.)`$", skill.read_text(),
                       flags=re.M)
    assert quoted, "the skill quotes its item-list sentence in § Input"
    companion = _seat_fixture(run, [("1.1", None, False), ("1.2", "cpo", False),
                                    ("2.1", "cdo", False), ("2.2", "cpo", False)])

    result = run("example-product", "fdr", "--dry-run")

    entries = _run_entries(result.stdout)
    cpo = next(e for e in entries if e["seat"] == "cpo")
    sentence = quoted[1].replace("<n>, <n>", ", ".join(cpo["items"]))
    base = f"invoke the companion-self-answer skill for the companion at {companion}."
    assert _prompt_in(cpo["argv"]) == _launched_prompt(companion).replace(
        base, f"{base} {sentence}")
