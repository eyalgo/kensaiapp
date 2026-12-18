"""The change chain's suite — driven through the ports it is given, never around them.

WHY THIS FILE LOOKS LIKE THIS
    `chain_development.py` decides a pipeline step is done by what is on disk, never by a
    message a run returns — a `claude --bg` run returns none. So every test here scripts a disk
    (an in-memory tree and an in-memory git) and asserts what the engine read off it, or the
    exact ordered `argv` the injected process port received. Nothing here monkeypatches the
    module under test; `core/tools/test_chain.py` states why that is the only honest shape.
"""

from __future__ import annotations

import ast
import contextlib
import argparse
import io
import json
import os
import re
import shlex
import tomllib
from collections.abc import Iterable
from pathlib import Path
from unittest.mock import call, create_autospec

import pytest

import behave_run
import chain
import chain_development as cd
import completion_shim
import create_change_worktree
import development_path
import gate_suite
from instance_test_support import scratch_instance
import product_checkout
from testing.test_gate_suite_execution_support import CARD_COMMAND, Harness, card_text
import providers
import seed_route
import skill_path
import walk_stop
from kensai.domain import close_suite
from test_providers import (COPY_COMMAND, DELIVERED_TEXT, EXAMPLE_FILE, ProviderText, edited_text,
                            provider_files)


# --- the fakes: one per port the engine is given ------------------------------------------


class FakeFiles:
    """An in-memory tree. `files` maps an absolute path to its text; a directory exists when
    something lives under it."""

    def __init__(self, files: dict[str, str] | None = None):
        self.files = {os.path.normpath(path): text for path, text in (files or {}).items()}
        self.executable: set[str] = set()

    def is_file(self, path: str) -> bool:
        return os.path.normpath(path) in self.files

    def is_dir(self, path: str) -> bool:
        prefix = os.path.normpath(path).rstrip("/") + "/"
        return any(key.startswith(prefix) for key in self.files)

    def list_dir(self, path: str) -> list[str]:
        prefix = os.path.normpath(path).rstrip("/") + "/"
        return sorted({key[len(prefix):].split("/", 1)[0]
                       for key in self.files if key.startswith(prefix)})

    def read_text(self, path: str) -> str | None:
        return self.files.get(os.path.normpath(path))

    def write_text(self, path: str, text: str) -> None:
        self.files[os.path.normpath(path)] = text

    def make_dirs(self, path: str) -> None:
        pass

    def remove(self, path: str) -> None:
        self.files.pop(os.path.normpath(path), None)

    def make_executable(self, path: str) -> None:
        self.executable.add(os.path.normpath(path))

    def replace(self, source: str, destination: str) -> None:
        self.files[os.path.normpath(destination)] = self.files.pop(os.path.normpath(source))

    def real_path(self, path: str) -> str:
        """An in-memory tree holds no links, so a path resolves to itself."""
        return os.path.normpath(path)


class FakeGit:
    """Branches as data: `commits[branch]` is the `(sha, subject)` list a `main..branch` range
    holds, `paths[branch]` the set of paths that branch carries, and `bodies[sha]` the full
    commit body for one sha — a sha with none recorded reads as `""`, `commit_body`'s own
    absence answer. `times[sha]` is one commit's author time, and a sha with none recorded reads
    as `None`, `author_time`'s own. `repos[repo][branch]` is the same list for one repository by
    path, for the external-product case where the instance repo and the product repo hold
    different commits; a repo with no entry there reads `commits`."""

    def __init__(self, commits: dict | None = None, paths: dict | None = None,
                 bodies: dict | None = None, repos: dict | None = None,
                 times: dict | None = None, shukuba_keys: Iterable[str] = (),
                 tips: dict | None = None, toplevels: dict | None = None,
                 branches: dict | None = None, statuses: dict | None = None,
                 merge_bases: dict | None = None, shown: dict | None = None,
                 changes: dict | None = None, ancestors: Iterable[tuple[str, str]] = (),
                 touches: dict | None = None):
        # `tips[repo][branch]` is the commit a branch points at in one repository; a branch with
        # none reads as `None`, `branch_tip`'s own absence answer. A test seeds it, and a removal
        # applied to the fake world pops it.
        self.tips = {repo: dict(per_branch) for repo, per_branch in (tips or {}).items()}
        # The carry's three questions, each seeded by a test and `None` where it was not:
        # `toplevels[path]` is a path's repository, `branches[repo]` the branch it has out
        # (`None` seeds a detached HEAD), and `statuses[(repo, path)]` the porcelain lines for one
        # path. A world that seeds none of them carries nothing.
        self.toplevels = dict(toplevels or {})
        self.branches = dict(branches or {})
        self.statuses = {key: list(lines) if lines is not None else None
                         for key, lines in (statuses or {}).items()}
        self.repos = {repo: {branch: list(entries) for branch, entries in per_branch.items()}
                      for repo, per_branch in (repos or {}).items()}
        self.commits = {branch: list(entries) for branch, entries in (commits or {}).items()}
        self.paths = {branch: set(entries) for branch, entries in (paths or {}).items()}
        self.bodies = dict(bodies or {})
        self.times = dict(times or {})
        self.touched: dict[tuple[str, str], str] = {}
        # The four reads the red verdict asks: `merge_bases[(branch, base)]` is where a branch
        # leaves a base, `shown[(ref, path)]` a file's text at a ref, `changes[sha]` the paths one
        # commit changes, and `ancestors` the `(older, newer)` pairs that are ancestors. Each reads
        # as its absence value where the test filled nothing.
        self.merge_bases = dict(merge_bases or {})
        self.shown = dict(shown or {})
        self.changes = {sha: list(paths) for sha, paths in (changes or {}).items()}
        self.ancestors = set(ancestors)
        # `touches[sha]` is what `touched_paths` answers for one commit; a sha with none seeded
        # touches nothing, and a seeded `None` stands for git failing.
        self.touches = dict(touches or {})
        # `shukuba_keys` are the units whose landed commits carry a `Shukuba:` trailer; every
        # question asked is recorded as `(repo, key)`. An unconfigured unit has none.
        self.shukuba_keys = set(shukuba_keys)
        self.shukuba_calls: list[tuple[str, str]] = []

    def commits_ahead(self, repo: str, base: str, branch: str) -> list[tuple[str, str]]:
        """`base..branch`, newest first, as git answers it: `main` gives the whole list, a base
        that is one of the branch's own commits ends the range there, and any other base names
        no commit, so the range is empty, as the real adapter's failed `git log` gives."""
        held = list(self.repos[repo].get(branch, [])) if repo in self.repos \
            else list(self.commits.get(branch, []))
        shas = [sha for sha, _subject in held]
        if base in shas:
            return held[:shas.index(base)]
        return held if base == "main" else []

    def branch_has_path(self, repo: str, branch: str, path: str) -> bool:
        return path in self.paths.get(branch, set())

    def commit_body(self, repo: str, sha: str) -> str:
        return self.bodies.get(sha, "")

    def author_time(self, repo: str, sha: str) -> int | None:
        return self.times.get(sha)

    def last_commit_touching(self, repo: str, branch: str, path: str) -> str | None:
        return self.touched.get((branch, path))

    def branch_tip(self, repo: str, branch: str) -> str | None:
        return self.tips.get(repo, {}).get(branch)

    def merge_base(self, repo: str, a: str, b: str) -> str | None:
        return self.merge_bases.get((b, a))

    def show(self, repo: str, ref: str, path: str) -> str | None:
        return self.shown.get((ref, path))

    def changed_paths(self, repo: str, sha: str) -> list[str]:
        return list(self.changes.get(sha, []))

    def touched_paths(self, repo: str, sha: str) -> list[str] | None:
        paths = self.touches.get(sha, [])
        return None if paths is None else list(paths)

    def is_ancestor(self, repo: str, older: str, newer: str) -> bool:
        return (older, newer) in self.ancestors

    def toplevel(self, path: str) -> str | None:
        return self.toplevels.get(path)

    def current_branch(self, repo: str) -> str | None:
        return self.branches.get(repo)

    def path_status(self, repo: str, path: str) -> list[str] | None:
        lines = self.statuses.get((repo, path))
        return list(lines) if lines is not None else None

    def unit_has_shukuba(self, repo: str, key: str) -> bool:
        self.shukuba_calls.append((repo, key))
        return key in self.shukuba_keys


class FakeBehave:
    """The throwaway Behave run as data: `table[(base, red)]` is the `(base report, red report)`
    pair for a base commit and a red key — a commit's sha for an `Overlay.commit`, `"tree"` for an
    `Overlay.tree` and `None` for no red run. Every call is recorded as `(base, red key)`."""

    def __init__(self, table: dict | None = None):
        self.table = dict(table or {})
        self.calls: list[tuple[str, str | None]] = []
        self.arguments: list[dict] = []

    def base_and_red(self, *, repo, base, folder, red, environ):
        key = None if red is None else (
            red.where if red == behave_run.Overlay.commit(red.where) else "tree")
        self.calls.append((base, key))
        self.arguments.append({"repo": repo, "folder": folder, "environ": environ})
        base_report, red_report = self.table[(base, key)]
        return base_report, (None if red is None or base_report.unavailable else red_report)


# --- the world ------------------------------------------------------------------------------


INSTANCE = "/instance"
INSTANCE_PROVIDER_FILE = providers.instance_file(INSTANCE)
PROJECT = "tracker"
KEY = "2026-09-15_add-due-dates"
TOBIISHI = f"{INSTANCE}/system/projects/{PROJECT}/journey/tobiishi"
SHUKUBA = f"{INSTANCE}/system/projects/{PROJECT}/journey/shukuba"
WORKTREE = f"{INSTANCE}/.worktrees/{KEY}"
CHANGE_REL = f"system/projects/{PROJECT}/journey/tobiishi/{KEY}"
BRANCH_CHANGE = f"{WORKTREE}/{CHANGE_REL}"
MARKER = ("a1b2c3", f"developer: {KEY} — implementation complete")
# The report `changelog-line` commits on the change branch: its committed presence is that step.
CHANGELOG_REPORT_PATH = f"{CHANGE_REL}/changelog-report.md"
# The closing marker's body, after
# `.claude/skills/development-implementation/prompts/closing_commit.md` § *The closing commit*,
# so a landed "implementation" step reads as the language-resolved case unless
# a test overrides `git.bodies[MARKER[0]]` itself.
# The environment line a closing marker and a passing report each carry (CP-628).
ENVIRONMENT_LINE = "Environment: owners-mac — no CI"
MARKER_BODY = ("Suite: green\n\nLanguage resolution:\n- python — declared in project.md\n\n"
               f"{ENVIRONMENT_LINE}\n")
# A report declaring a pass, and the environment of the run its verdict rests on.
PASSING_REPORT = f"Integrity: pass\n\n{ENVIRONMENT_LINE}\n"
# A security report declaring a pass. It carries no environment: none is read off it.
PASSING_SECURITY_REPORT = "Security: clean\n"
PRODUCERS = ("development-specs", "development-design", "development-plan",
             "development-implementation")

# The header line `development-design` stamps, and the whole design a walk needs to pass the
# content step without a launch. Every fixture that lands a design carries it, so a walk that is
# not about the content step makes the launches it made before the step existed.
# The plan line `development-design` stamps beside it: the plan step runs on `yes` and is passed on
# `no`, so a fixture that walks a full-lane change past the plan carries a `yes`.
PLAN_YES = "**Needs a plan:** yes — the build is ordered across several parts\n"
PLAN_NO = "**Needs a plan:** no — the design names the one function and its test\n"
NO_TEXT_DESIGN = ("# Change Design\n\n**Behaviour:** changing\n**Publishes text:** no\n"
                  + PLAN_YES)
TEXT_DESIGN = ("# Change Design\n\n**Behaviour:** changing\n"
               "**Publishes text:** yes — the glossary page\n" + PLAN_YES)
NO_PLAN_NO_TEXT_DESIGN = ("# Change Design\n\n**Behaviour:** changing\n"
                          "**Publishes text:** no\n" + PLAN_NO)

_REPO = Path(__file__).resolve().parents[2]


def layout(key: str = KEY) -> cd.ChangeLayout:
    return cd.ChangeLayout(instance_root=INSTANCE, project=PROJECT, key=key)


def reader(files=None, git=None) -> cd.DiskReader:
    return cd.DiskReader(files=FakeFiles(files), git=git or FakeGit())


def step(step_id: str) -> cd.Step:
    return next(entry for entry in cd.CHANGE_STEPS if entry.id == step_id)


def walk_step(step_id: str) -> cd.Step:
    return next(entry for entry in cd.WALK_STEPS if entry.id == step_id)


def keyless() -> cd.ChangeLayout:
    """The layout a walk holds before `tobiishi-open` has run — every key-derived path is
    nonsense, and the two journey steps must be answerable without touching one."""
    return cd.ChangeLayout(instance_root=INSTANCE, project=PROJECT, key="")


def audit_paths() -> set[str]:
    return {f"{CHANGE_REL}/flow_findings/{skill}.md" for skill in PRODUCERS}


def test_open_change_keys_skips_tobiishi_drop_even_with_a_change_request():
    files = {
        f"{TOBIISHI}/drop/change_request.md": "a dropped unit's request",
        f"{TOBIISHI}/drop/2026-09-01_dropped/change_request.md": "a dropped unit",
        f"{TOBIISHI}/{KEY}/change_request.md": "the open unit",
    }

    assert reader(files).open_change_keys(INSTANCE, PROJECT) == [KEY]


def audited_git(skills=PRODUCERS, marker=True) -> FakeGit:
    paths = {f"{KEY}__audit-{skill}": {f"{CHANGE_REL}/flow_findings/{skill}.md"}
             for skill in skills}
    bodies = {MARKER[0]: MARKER_BODY} if marker else {}
    return FakeGit(commits={KEY: [MARKER]} if marker else {}, paths=paths, bodies=bodies)


# --- the step table -------------------------------------------------------------------------


def test_the_steps_walk_the_pipeline_in_the_workflows_order():
    assert [entry.id for entry in cd.CHANGE_STEPS] == [
        "specs",
        "spec-review",
        "spec-fold",
        "red-behaviour",
        "design",
        "plan",
        "content",
        "implementation",
        "changelog",
        "code-integrity",
        "code-quality",
        "security",
        "audit",
        "seal",
    ]


def test_the_new_steps_are_the_review_and_the_fold_run_by_the_product_owner():
    """CP-1678: the two steps after `specs`. The review is a fresh run of `change-blind-review`
    and the fold is `development-specs` again; both take the key and both gate."""
    ids = [entry.id for entry in cd.CHANGE_STEPS]
    review, fold = step("spec-review"), step("spec-fold")

    assert ids.index("spec-review") == ids.index("specs") + 1
    assert ids.index("spec-fold") == ids.index("red-behaviour") - 1
    assert (review.skill, review.role, review.takes_key, review.gates) == (
        "change-blind-review", "product-owner", True, True)
    assert (fold.skill, fold.role, fold.takes_key, fold.gates) == (
        "development-specs", "product-owner", True, True)
    assert (review.evidence, fold.evidence) == (cd.Evidence.SPEC_REVIEWED,
                                                cd.Evidence.SPEC_FOLDED)


def test_providers_steps_holds_one_content_entry_and_the_rest_unchanged():
    """CP-433: the delivered file carries one `content` entry naming a provider the file
    accepts, and every other step keeps the value it had; QA's step is one of them, and the
    spec's review and fold (CP-1692) are two more, both `claude`."""
    steps = tomllib.loads(EXAMPLE_FILE.read_text(encoding="utf-8"))["steps"]

    assert steps.pop("content") in {"claude", "codex", "gemini"}
    assert steps.pop("red-behaviour") == "claude"
    assert steps == {"route": "claude", "route-review": "claude", "route-fix": "claude",
                     "station": "claude", "open": "claude", "specs": "claude",
                     "spec-review": "claude", "spec-fold": "claude", "design": "claude",
                     "plan": "claude", "implementation": "claude", "changelog": "claude",
                     "code-integrity": "claude", "security": "claude", "audit": "claude",
                     "seal": "claude", "refine": "claude"}


def test_every_step_names_a_skill_that_declares_an_unattended_launch():
    """The chain starts each step through `core/launchers/skill/launcher.sh`, which refuses a
    skill with no `launcher.md` — so a step naming one is a walk that dies at that step. The skill
    is found the way that launcher finds it, flat or grouped (`core/tools/skill_path.py`)."""
    for entry in cd.CHANGE_STEPS:
        if entry.kind is cd.StepKind.PROGRAM:
            continue
        resolved = skill_path.resolve_skill_dir(_REPO, entry.skill)
        assert resolved.status == skill_path.FOUND, entry.skill
        assert (resolved.path / "launcher.md").is_file(), entry.skill


def test_only_specs_is_launched_without_the_change_key():
    """development-specs finds the active change itself; every later launcher.md takes the key."""
    assert [entry.id for entry in cd.CHANGE_STEPS if not entry.takes_key] == ["specs"]


def test_the_audit_fans_out_over_the_producer_steps_and_never_gates():
    audit = step("audit")

    assert audit.fans_out_over == PRODUCERS[:3] + ("development-content",) + PRODUCERS[3:]
    assert audit.gates is False
    assert all(entry.gates for entry in cd.CHANGE_STEPS if entry.id != "audit")


def test_every_step_declares_its_responsible_role():
    """Each `Step` carries the agent role responsible for it — the value
    `run_telemetry.sh` stamps as `kensai.role` on every launch (CP-1)."""
    assert {
        entry.id: entry.role for entry in cd.CHANGE_STEPS if entry.kind is cd.StepKind.AGENT
    } == {
        "specs": "product-owner",
        "spec-review": "product-owner",
        "spec-fold": "product-owner",
        "red-behaviour": "qa",
        "design": "architect",
        "plan": "tech-lead",
        "content": "content-editor",
        "implementation": "developer",
        "changelog": "content-editor",
        "code-integrity": "senior-engineer",
        "security": "senior-engineer",
        "audit": "kensaiapp-auditor",
        "seal": "pm",
    }


# --- the walk chain's two extra steps -------------------------------------------------------


def test_the_change_steps_are_the_two_journey_moves_ahead_of_the_pipeline_and_the_refine_after():
    """`walk` walks the same pipeline `change` does, entered five steps earlier — the route's
    re-cut, its blind review and the re-cut that folds it, the station the change reaches, then the
    change request itself — and re-reads the route once the seal lands."""
    assert [entry.id for entry in cd.WALK_STEPS] == [
        "route",
        "route-review",
        "route-fix",
        "station",
        "open",
        "specs",
        "spec-review",
        "spec-fold",
        "red-behaviour",
        "design",
        "plan",
        "content",
        "implementation",
        "changelog",
        "code-integrity",
        "code-quality",
        "security",
        "audit",
        "seal",
        "refine",
    ]
    assert cd.WALK_STEPS[5:-1] == cd.CHANGE_STEPS


def test_the_refine_step_runs_as_the_pm_and_takes_the_sealed_units_key():
    """`skills/pm/.claude/skills/shukuba-refine/launcher.md` declares `**Agent:** pm` and
    `**Arguments:** <project> [<unit-key>]` — the walk always names the unit it just sealed."""
    refine = walk_step("refine")

    assert (refine.skill, refine.role, refine.takes_key, refine.gates) == (
        "shukuba-refine", "pm", True, True)


def test_the_two_journey_steps_run_as_the_pm_and_take_no_key():
    """Neither has a key to take — `station` runs before one exists and `open` is what
    creates it. `skills/pm/.claude/skills/{shukuba-open,tobiishi-open}/launcher.md` both
    declare `**Arguments:** <project>`."""
    assert {entry.id: (entry.skill, entry.role, entry.takes_key)
            for entry in cd.WALK_STEPS[3:5]} == {
        "station": ("shukuba-open", "pm", False),
        "open": ("tobiishi-open", "pm", False),
    }


def test_every_change_step_names_a_skill_that_declares_an_unattended_launch():
    """The same contract the development steps are held to, over the two new ones."""
    for entry in cd.WALK_STEPS:
        if entry.kind is cd.StepKind.PROGRAM:
            continue
        resolved = skill_path.resolve_skill_dir(_REPO, entry.skill)
        assert resolved.status == skill_path.FOUND, entry.skill
        assert (resolved.path / "launcher.md").is_file(), entry.skill


# --- a step's role is held to the agent its launcher declares ---------------------------------

_AGENT_LABEL = "**Agent:**"
_COMMENT_OPENER = "<!--"


# `field Agent` of `core/launchers/skill/launcher.sh` restated in Python rather than called: no
# Python reader of a `launcher.md` field exists, and sharing one with the launcher would mean
# changing the launcher. So the rule lives twice, and the cases below hold this copy to the
# first's stated behaviour — not to its code.
def _launcher_agent(launcher_text: str) -> str | None:
    """The agent the unattended launcher would start a run under, or `None` when the launcher
    declares none: the first line that *begins* with the label, without the label and the
    whitespace after it, a trailing `<!-- … -->` and trailing whitespace."""
    for line in launcher_text.splitlines():
        if line.startswith(_AGENT_LABEL):
            return line[len(_AGENT_LABEL):].partition(_COMMENT_OPENER)[0].strip()
    return None


def _why_a_step_is_not_held(root: Path, entry: cd.Step) -> str | None:
    """What stops `entry`'s role being held to its launcher under `root`, or `None` when the
    launcher is found and its agent is exactly `entry.role`. A step that cannot be compared is
    answered with the reason, never skipped."""
    resolved = skill_path.resolve_skill_dir(root, entry.skill)
    if resolved.status != skill_path.FOUND:
        return f"its skill directory is {resolved.status} under {root}"
    launcher = resolved.path / "launcher.md"
    if not launcher.is_file():
        return f"{launcher} does not exist"
    agent = _launcher_agent(launcher.read_text(encoding="utf-8"))
    if agent is None:
        return f"{launcher} has no line beginning {_AGENT_LABEL}"
    if agent != entry.role:
        return f"{launcher} launches it as {agent!r}, and the step's role is {entry.role!r}"
    return None


def _steps_not_held_to_their_launcher(root: Path, steps: Iterable[cd.Step]) -> list[str]:
    """One finding per step of `steps` whose role is not held to its launcher under `root`, each
    leading with the step's skill name. Every step is walked before anything is returned. The
    only place a launcher is opened and the only place the comparison is made — it carries no
    list of expected agents or roles, so it holds whatever steps and tree it is handed."""
    findings = []
    for entry in steps:
        problem = _why_a_step_is_not_held(root, entry)
        if problem is not None:
            findings.append(f"{entry.skill}: {problem}")
    return findings


def _launcher_declaring(agent_lines: str) -> str:
    """A `launcher.md` body carrying `agent_lines` where the real ones carry their `**Agent:**`
    line, with the other two fields the launcher reads present either way."""
    return ("# unattended launch\n\n"
            f"{agent_lines}"
            "**Arguments:** <project>\n"
            "**Prompt:** invoke the skill for the {project} project.\n")


def _skill_dir(root: Path, skill: str, group: str | None = None) -> Path:
    """One skill directory under `root`, in either shape `skill_path` resolves: flat when no
    `group` is named, grouped under `skills/<group>/` when one is."""
    base = root if group is None else root / "skills" / group
    directory = base / ".claude" / "skills" / skill
    directory.mkdir(parents=True)
    return directory


def _write_launcher(root: Path, skill: str, agent_lines: str, group: str | None = None) -> None:
    (_skill_dir(root, skill, group) / "launcher.md").write_text(
        _launcher_declaring(agent_lines), encoding="utf-8")


def _step_run_as(skill: str, role: str) -> cd.Step:
    return cd.Step(skill, skill, role, cd.Evidence.CHANGE_FILE)


def test_a_launcher_agent_that_differs_from_the_step_role_is_named(tmp_path):
    """CP-235, CP-236: the launcher starts the run as one agent and the step is stamped as
    another — the case nothing caught before this check."""
    _write_launcher(tmp_path, "shukuba-open", "**Agent:** architect\n", group="pm")

    findings = _steps_not_held_to_their_launcher(tmp_path, [_step_run_as("shukuba-open", "pm")])

    assert len(findings) == 1
    assert "shukuba-open" in findings[0]


def test_a_launcher_and_step_changed_together_still_agree(tmp_path):
    """CP-237: the agent is read off the launcher, never off a table the check carries — so the
    real skill name under a role the real step does not have is held, with the check unedited."""
    _write_launcher(tmp_path, "shukuba-open", "**Agent:** architect\n", group="pm")

    assert _steps_not_held_to_their_launcher(
        tmp_path, [_step_run_as("shukuba-open", "architect")]) == []


def test_the_flat_development_audit_launcher_is_held_too(tmp_path):
    """CP-238: the one step whose launcher sits flat under `.claude/skills/` is compared the same
    as the grouped nine."""
    _write_launcher(tmp_path, "development-audit", "**Agent:** pm\n")

    findings = _steps_not_held_to_their_launcher(
        tmp_path, [_step_run_as("development-audit", "kensaiapp-auditor")])

    assert len(findings) == 1
    assert "development-audit" in findings[0]


def test_a_launcher_with_no_agent_line_is_a_finding_not_a_skip(tmp_path):
    """CP-239: a launcher with its other fields present and no `**Agent:**` line cannot be
    compared, and a step that cannot be compared is not a step that was held."""
    _write_launcher(tmp_path, "tobiishi-seal", "", group="pm")

    findings = _steps_not_held_to_their_launcher(tmp_path, [_step_run_as("tobiishi-seal", "pm")])

    assert len(findings) == 1
    assert "tobiishi-seal" in findings[0]


def _no_directory_for_the_skill(root: Path) -> None:
    _write_launcher(root, "shukuba-open", "**Agent:** pm\n", group="pm")


def _two_grouped_directories_for_the_skill(root: Path) -> None:
    _write_launcher(root, "shukuba-refine", "**Agent:** pm\n", group="pm")
    _write_launcher(root, "shukuba-refine", "**Agent:** pm\n", group="scrum-master")


def _a_directory_holding_no_launcher(root: Path) -> None:
    (_skill_dir(root, "shukuba-refine", group="pm") / "SKILL.md").write_text(
        "# shukuba-refine\n", encoding="utf-8")


@pytest.mark.parametrize("lay_out_the_tree", [
    _no_directory_for_the_skill,
    _two_grouped_directories_for_the_skill,
    _a_directory_holding_no_launcher,
], ids=["no-directory", "two-grouped-directories", "directory-without-launcher"])
def test_a_launcher_that_cannot_be_found_is_a_finding(tmp_path, lay_out_the_tree):
    """CP-239: each way `core/launchers/skill/launcher.sh` would fail to find the launcher is a
    finding naming the step — never an exception that escapes without the skill's name."""
    lay_out_the_tree(tmp_path)

    findings = _steps_not_held_to_their_launcher(tmp_path, [_step_run_as("shukuba-refine", "pm")])

    assert len(findings) == 1
    assert "shukuba-refine" in findings[0]


@pytest.mark.parametrize("agent_lines, held", [
    ("**Agent:** pm   <!-- note -->\n", True),
    ("**Agent:** pm<!-- note -->\n", True),
    ("**Agent:**pm\n", True),
    ("**Agent:** \t pm \t \n", True),
    ("**Agent:** pm\n**Agent:** architect\n", True),
    ("The launcher reads the **Agent:** architect line.\n**Agent:** pm\n", True),
    ("**Agent:**\n", False),
    ("**Agent:**   <!-- pm -->\n", False),
    ("**Agent:**\n**Agent:** pm\n", False),
    ("  **Agent:** pm\n", False),
], ids=["trailing-comment", "comment-flush-against-the-agent", "no-space-after-the-label",
        "whitespace-either-side", "first-of-two-lines-wins", "mid-line-mention-ahead",
        "nothing-after-the-label", "only-a-comment-after-the-label",
        "empty-first-line-still-wins", "indented-label-is-not-the-line"])
def test_the_agent_is_what_the_launcher_would_take_from_the_line(tmp_path, agent_lines, held):
    """CP-235's *the launcher's agent*: `field Agent` of `core/launchers/skill/launcher.sh` —
    the first line that begins with the label, without the label, the whitespace after it, a
    trailing `<!-- … -->` and trailing whitespace. A raw-line comparison would go red on a
    comment the launcher ignores; an empty agent equals no role, so it is a disagreement."""
    _write_launcher(tmp_path, "shukuba-open", agent_lines, group="pm")

    findings = _steps_not_held_to_their_launcher(tmp_path, [_step_run_as("shukuba-open", "pm")])

    assert (findings == []) is held, findings


def test_everything_after_a_comment_opens_is_dropped_even_past_its_close(tmp_path):
    """*The launcher's agent* again: the launcher drops from `<!--` to the end of the line, not
    only the comment — so text after a closed comment is no part of the agent it starts."""
    _write_launcher(
        tmp_path, "shukuba-open", "**Agent:** pm <!-- note --> architect\n", group="pm")

    assert _steps_not_held_to_their_launcher(tmp_path, [_step_run_as("shukuba-open", "pm")]) == []


@pytest.mark.parametrize("agent, role", [
    ("PM", "pm"),
    ("principal-pm", "pm"),
    ("pm", "principal-pm"),
    ("pm-lead", "pm"),
    ("tech lead", "tech-lead"),
], ids=["case-differs", "agent-ends-with-the-role", "role-ends-with-the-agent",
        "agent-begins-with-the-role", "space-for-a-hyphen"])
def test_the_agent_and_the_role_are_compared_as_exact_strings(tmp_path, agent, role):
    """CP-235: the two are equal or the check fails. A near match — another case, or one name
    inside the other, as `pm` is inside `principal-pm` — is a different agent: a disagreement."""
    _write_launcher(tmp_path, "shukuba-open", f"**Agent:** {agent}\n", group="pm")

    findings = _steps_not_held_to_their_launcher(tmp_path, [_step_run_as("shukuba-open", role)])

    assert len(findings) == 1
    assert findings[0].startswith("shukuba-open:")


def test_every_disagreement_is_reported_not_only_the_first(tmp_path):
    """Every step is walked before anything is reported, and each finding leads with its step's
    skill name — so one red run names all of what disagrees, in the order the steps were given."""
    _write_launcher(tmp_path, "shukuba-open", "**Agent:** architect\n", group="pm")
    _write_launcher(tmp_path, "tobiishi-open", "**Agent:** pm\n", group="pm")
    _write_launcher(tmp_path, "tobiishi-seal", "**Agent:** developer\n", group="pm")

    findings = _steps_not_held_to_their_launcher(tmp_path, [
        _step_run_as("shukuba-open", "pm"),
        _step_run_as("tobiishi-open", "pm"),
        _step_run_as("tobiishi-seal", "pm"),
    ])

    assert [finding.split(":")[0] for finding in findings] == ["shukuba-open", "tobiishi-seal"]


def test_every_chain_step_runs_as_the_agent_its_launcher_declares():
    """CP-235, CP-238: `Step.role` is what the chain stamps as `kensai.role`, and the launcher's
    `**Agent:**` line is what the run really starts under — two statements of one fact, compared
    here over this tree. The domain is every table the engine holds (`cd.STEP_TABLES`), so a
    step or a table added later is held the day it lands, with nothing here edited."""
    steps = [
        entry
        for table in cd.STEP_TABLES.values()
        for entry in table
        if entry.kind is cd.StepKind.AGENT
    ]

    findings = _steps_not_held_to_their_launcher(_REPO, steps)

    assert steps, "cd.STEP_TABLES holds no step — the check compared nothing"
    assert not findings, "\n".join(findings)


# --- the two journey steps are answered off the disk with no key ------------------------------


def test_a_station_file_at_the_shukuba_root_is_the_station_step_landing():
    """One `<date>_<slug>.md` at the root, which is the whole of what `shukuba-open` leaves
    (`skills/pm/.claude/skills/shukuba-open/SKILL.md` Step 3a)."""
    disk = reader({f"{SHUKUBA}/2026-09-17_the-chain-walks-a-station.md": "station"})

    assert disk.is_done(keyless(), walk_step("station"))


def test_the_readme_the_parked_and_the_trail_are_not_an_open_station():
    """`project-stamp` writes the README, and the other two are where a station goes when it
    is parked or reached — a walk that read any of them as an open station would skip the one
    step that opens one."""
    disk = reader({
        f"{SHUKUBA}/README.md": "the stamped readme",
        f"{SHUKUBA}/parked/2026-09-01_paused.md": "parked",
        f"{SHUKUBA}/trail/2026-09-02_reached.md": "reached",
    })

    assert not disk.is_done(keyless(), walk_step("station"))


def test_open_stations_lists_every_station_at_the_root_and_nothing_else():
    """A root holds one station; one holding two is a state a caller must see, not have picked
    for it — `open_station` answers whether one is open, this answers which."""
    disk = reader({
        f"{SHUKUBA}/README.md": "the stamped readme",
        f"{SHUKUBA}/2026-09-19_second.md": "station",
        f"{SHUKUBA}/2026-09-18_first.md": "station",
        f"{SHUKUBA}/trail/2026-09-02_reached.md": "reached",
    })

    assert disk.open_stations(INSTANCE, PROJECT) == ["2026-09-18_first.md", "2026-09-19_second.md"]


def test_the_change_step_lands_when_a_change_request_is_on_disk_with_no_key_in_hand():
    """`CHANGE_OPEN` is read exactly as `discover_key` reads it, so the step that creates the
    key is answered before the walk has one."""
    open_change = reader({f"{TOBIISHI}/{KEY}/change_request.md": "req"})
    sealed_only = reader({f"{TOBIISHI}/trail/2026-09-01_old/change_request.md": "sealed"})

    assert open_change.is_done(keyless(), walk_step("open"))
    assert not sealed_only.is_done(keyless(), walk_step("open"))


@pytest.mark.parametrize("files, entry", [
    ({}, "station"),
    ({f"{SHUKUBA}/2026-09-17_a-station.md": "station"}, "open"),
    ({f"{SHUKUBA}/2026-09-17_a-station.md": "station",
      f"{TOBIISHI}/{KEY}/change_request.md": "req"}, "specs"),
])
def test_a_walk_launcher_walk_enters_at_the_first_journey_step_with_nothing_on_disk(files, entry):
    """The same derivation `change` makes, over the longer table: no matter what is
    already there, a start works out where to continue from."""
    assert reader(files).entry_step(keyless(), cd.WALK_STEPS, program_done=True).id == entry


def test_a_walk_launcher_walk_past_the_two_journey_steps_enters_where_the_development_walk_would():
    """Once a station and a change request exist, the two tables agree step for step — which
    is what makes `walk` a superset of `change` rather than a rival."""
    files, git = _through("plan")
    files[f"{SHUKUBA}/2026-09-17_a-station.md"] = "station"
    disk = reader(files, git)

    assert disk.entry_step(layout(), cd.WALK_STEPS, program_done=True).id == "implementation"
    assert disk.entry_step(layout(), cd.CHANGE_STEPS, program_done=True).id == "implementation"


# --- the change's layout ----------------------------------------------------------------------


def test_the_layout_derives_every_path_from_the_key_alone():
    change = layout()

    assert change.worktree == WORKTREE
    assert change.branch_change_folder == BRANCH_CHANGE
    assert change.main_change_folder == f"{TOBIISHI}/{KEY}"
    assert change.trail_folder == f"{TOBIISHI}/trail/{KEY}"
    assert change.findings_path("development-plan") == f"{CHANGE_REL}/flow_findings/development-plan.md"
    assert change.audit_branch("development-plan") == f"{KEY}__audit-development-plan"


# --- discovering the change -------------------------------------------------------------------


def test_the_one_folder_holding_a_change_request_is_the_key():
    disk = reader({f"{TOBIISHI}/{KEY}/change_request.md": "req"})

    assert disk.discover_key(INSTANCE, PROJECT) == KEY


def test_the_trail_and_a_folder_without_a_change_request_are_not_changes():
    disk = reader({
        f"{TOBIISHI}/{KEY}/change_request.md": "req",
        f"{TOBIISHI}/trail/2026-09-01_old/change_request.md": "sealed",
        f"{TOBIISHI}/2026-09-02_notes/scratch.md": "not a change",
        f"{TOBIISHI}/README.md": "readme",
    })

    assert disk.discover_key(INSTANCE, PROJECT) == KEY


def test_no_active_change_is_refused_naming_where_it_looked():
    disk = reader({f"{TOBIISHI}/trail/2026-09-01_old/change_request.md": "sealed"})

    with pytest.raises(cd.ChainRefused, match="no active change"):
        disk.discover_key(INSTANCE, PROJECT)


def test_two_active_changes_are_refused_naming_both():
    disk = reader({
        f"{TOBIISHI}/{KEY}/change_request.md": "one",
        f"{TOBIISHI}/2026-09-16_other/change_request.md": "two",
    })

    with pytest.raises(cd.ChainRefused) as refused:
        disk.discover_key(INSTANCE, PROJECT)
    assert KEY in str(refused.value) and "2026-09-16_other" in str(refused.value)


# --- what counts as done, per step --------------------------------------------------------------


@pytest.mark.parametrize("step_id, artifact", [
    ("specs", "change_spec.md"),
    ("design", "change_design.md"),
    ("plan", "tl_instruction.md"),
    ("code-integrity", "code-integrity-report.md"),
])
def test_a_folder_step_is_done_when_its_artifact_is_on_the_change_branch(step_id, artifact):
    assert reader({f"{BRANCH_CHANGE}/{artifact}": "x"}).is_done(layout(), step(step_id))


@pytest.mark.parametrize("step_id, artifact", [
    ("specs", "change_spec.md"),
    ("code-integrity", "code-integrity-report.md"),
])
def test_an_artifact_only_on_main_is_not_the_step_being_done(step_id, artifact):
    """Every step writes on the branch in `.worktrees/<key>`; a file of the same name on the
    main checkout is some other state, never this step's output."""
    assert not reader({f"{TOBIISHI}/{KEY}/{artifact}": "x"}).is_done(layout(), step(step_id))


def test_implementation_is_done_when_its_closing_marker_is_on_the_branch():
    git = FakeGit(commits={KEY: [("0ff1ce", "task 3 — green"), MARKER]})

    disk = reader(git=git)

    assert disk.is_done(layout(), step("implementation"))
    assert disk.marker_commit(layout()) == "a1b2c3"


def test_implementation_without_the_marker_is_not_done():
    git = FakeGit(commits={KEY: [("0ff1ce", "task 3 — green")]})

    disk = reader(git=git)

    assert not disk.is_done(layout(), step("implementation"))
    assert disk.marker_commit(layout()) is None


def test_another_changes_marker_on_the_branch_is_not_this_changes_marker():
    """A branch rebuilt onto a base can carry another change's closing marker ahead of `main` —
    `2026-09-22_a-run-keeps-the-version-it-started-on` carried two of
    `2026-09-21_codex-assigned-model-attribution`'s and was walked into code-integrity after a
    pause. Only a subject naming this change's key closes it."""
    other = ("0babe1", "2026-09-21_other-change — implementation complete (suite re-run green)")
    git = FakeGit(commits={KEY: [("0ff1ce", "task 3 — green"), other]})

    disk = reader(git=git)

    assert not disk.is_done(layout(), step("implementation"))
    assert disk.marker_commit(layout()) is None


def test_another_changes_marker_does_not_hide_this_changes_pause():
    other = ("0babe1", "developer: 2026-09-21_other-change — implementation complete")
    pause = ("0cafe1", f"developer: {KEY} — implementation paused after task 7")
    git = FakeGit(commits={KEY: [other, pause]})

    assert reader(git=git).paused_after(layout(), PRODUCT) == 7


def test_another_changes_pause_is_not_this_changes_pause():
    pause = ("0cafe1", "developer: 2026-09-21_other-change — implementation paused after task 7")
    git = FakeGit(commits={KEY: [pause]})

    assert reader(git=git).paused_after(layout(), PRODUCT) is None


def test_an_audit_is_done_when_its_own_branch_carries_its_findings_file():
    disk = reader(git=audited_git(skills=("development-design",)))

    assert disk.audit_done(layout(), "development-design")
    assert not disk.audit_done(layout(), "development-plan")


def test_the_audit_step_is_done_only_when_all_four_findings_are_on_their_branches():
    assert reader(git=audited_git()).is_done(layout(), step("audit"))
    assert not reader(git=audited_git(skills=PRODUCERS[:3])).is_done(layout(), step("audit"))


def test_the_seal_is_done_when_the_change_sits_in_the_trail_on_main():
    sealed = reader({f"{TOBIISHI}/trail/{KEY}/change_request.md": "sealed"})

    assert sealed.is_done(layout(), step("seal"))
    assert not reader().is_done(layout(), step("seal"))


# --- where a walk enters ----------------------------------------------------------------------


# The card every disk past a step holds on `main`: a product with no suite, so the close passes
# its suite part with no run. A test about the close writes its own card over it.
CARD_ON_MAIN = f"{INSTANCE}/system/projects/{PROJECT}/project.md"
SUITELESS_CARD = "# Project Context\n\n**Test command:** none\n"


def _through(step_id: str) -> tuple[dict, FakeGit]:
    """The disk as it stands once every step up to and including `step_id` has landed."""
    order = [entry.id for entry in cd.CHANGE_STEPS]
    landed = set(order[:order.index(step_id) + 1]) if step_id else set()
    files = {f"{TOBIISHI}/{KEY}/change_request.md": "req", CARD_ON_MAIN: SUITELESS_CARD}
    for landed_id, artifact in (("specs", "change_spec.md"), ("design", "change_design.md"),
                                ("plan", "tl_instruction.md"),
                                ("code-integrity", "code-integrity-report.md"),
                                ("security", "security-report.md")):
        if landed_id in landed:
            content = {"code-integrity": PASSING_REPORT, "security": PASSING_SECURITY_REPORT,
                       "design": NO_TEXT_DESIGN}.get(landed_id, "x")
            files[f"{BRANCH_CHANGE}/{artifact}"] = content
    git = audited_git(skills=PRODUCERS if "audit" in landed else (),
                      marker="implementation" in landed)
    if "changelog" in landed:
        git.paths.setdefault(KEY, set()).add(CHANGELOG_REPORT_PATH)
    if "spec-review" in landed:
        _commit_a_review_that_found_none(files, git)
    return files, git


def _commit_a_review_that_found_none(files, git) -> None:
    """The review `spec-review` leaves on the branch: it describes the spec as it stands, found
    nothing, and is committed — so `spec-review` has landed and `spec-fold` owes nothing."""
    spec = files[f"{BRANCH_CHANGE}/change_spec.md"] if isinstance(files, dict) else (
        files.read_text(f"{BRANCH_CHANGE}/change_spec.md"))
    review = f"{BRANCH_CHANGE}/spec-review.md"
    review_text = _review_of(spec)
    if isinstance(files, dict):
        files[review] = review_text
    else:
        files.write_text(review, review_text)
    git.paths.setdefault(KEY, set()).add(f"{CHANGE_REL}/spec-review.md")


@pytest.mark.parametrize("landed_through, entry", [
    (None, "specs"),
    ("specs", "spec-review"),
    ("spec-fold", "design"),
    ("design", "plan"),
    ("plan", "implementation"),
    ("implementation", "changelog"),
    ("changelog", "code-integrity"),
    ("code-integrity", "security"),
    ("security", "audit"),
    ("audit", "seal"),
])
def test_the_entry_step_is_the_first_whose_evidence_is_missing(landed_through, entry):
    files, git = _through(landed_through)

    assert reader(files, git).entry_step(layout(), cd.CHANGE_STEPS, program_done=True).id == entry


def test_a_sealed_change_has_no_entry_step():
    files, git = _through("audit")
    files[f"{TOBIISHI}/trail/{KEY}/change_request.md"] = "sealed"

    assert reader(files, git).entry_step(layout(), cd.CHANGE_STEPS, program_done=True) is None


# --- the spec's owed move: the review and the fold -----------------------------------------------

_SPEC = "# Change Spec\n\n**Date:** 2026-11-20\n\n## Rules\n\n- **CP-1:** a rule\n"
_SPEC_FILE = f"{BRANCH_CHANGE}/change_spec.md"
_REVIEW_FILE = f"{BRANCH_CHANGE}/spec-review.md"
_REVIEW_REL = f"{CHANGE_REL}/spec-review.md"
_REVIEW_STEP = cd.Step("spec-review", "change-blind-review", "product-owner",
                       cd.Evidence.SPEC_REVIEWED, "spec-review.md")
_FOLD_STEP = cd.Step("spec-fold", "development-specs", "product-owner", cd.Evidence.SPEC_FOLDED,
                     "change_spec.md")


def _with_the_spec_steps() -> tuple[cd.Step, ...]:
    """`CHANGE_STEPS` with the review and the fold directly after `specs`."""
    rest = [entry for entry in cd.CHANGE_STEPS if entry.id not in ("spec-review", "spec-fold")]
    return (rest[0], _REVIEW_STEP, _FOLD_STEP, *rest[1:])


def _review_of(spec: str, findings: str = "none") -> str:
    return (f"# Spec review\n\n**Spec digest:** {seed_route.document_digest(spec)}\n"
            f"**Findings:** {findings}\n")


def _spec_disk(*, spec: str | None = _SPEC, review: str | None = None,
               committed: bool = False) -> tuple[dict, FakeGit]:
    """A branch holding the spec and, when given, its review, committed or only on disk."""
    files = {f"{TOBIISHI}/{KEY}/change_request.md": "req"}
    if spec is not None:
        files[_SPEC_FILE] = spec
    if review is not None:
        files[_REVIEW_FILE] = review
    return files, FakeGit(paths={KEY: {_REVIEW_REL}} if committed else None)


def _folded(review: str, spec: str = _SPEC) -> str:
    """The spec after a fold run: edited, and marked folded against `review`."""
    return seed_route.mark_folded(spec + "\n- a fix the fold made\n", review, found=spec)


def test_the_specs_owed_move_is_read_from_the_branch_folder():
    assert reader(*_spec_disk()).spec_owed(layout()) is seed_route.SpecMove.REVIEW
    assert reader(*_spec_disk(review=_review_of(_SPEC, "2"))).spec_owed(
        layout()) is seed_route.SpecMove.FOLD
    assert reader(*_spec_disk(review=_review_of(_SPEC, "none"))).spec_owed(layout()) is None


def test_a_branch_with_no_spec_reads_as_the_review_owed():
    files, git = _spec_disk(spec=None, review=_review_of(_SPEC))

    assert reader(files, git).spec_owed(layout()) is seed_route.SpecMove.REVIEW


def test_spec_review_is_done_only_with_the_review_committed():
    review = _review_of(_SPEC, "2")

    assert not reader(*_spec_disk(review=review)).is_done(layout(), _REVIEW_STEP)
    assert reader(*_spec_disk(review=review, committed=True)).is_done(layout(), _REVIEW_STEP)
    assert not reader(*_spec_disk(committed=True)).is_done(layout(), _REVIEW_STEP)
    other = _review_of("another spec\n", "none")
    assert not reader(*_spec_disk(review=other, committed=True)).is_done(layout(), _REVIEW_STEP)


def test_spec_review_is_done_for_a_folded_spec_whatever_its_reviews_commit_state():
    review = _review_of(_SPEC, "2")
    files, git = _spec_disk(spec=_folded(review), review=review)

    assert reader(files, git).is_done(layout(), _REVIEW_STEP)


def test_spec_fold_is_done_only_when_nothing_is_owed():
    review = _review_of(_SPEC, "2")

    assert not reader(*_spec_disk(review=review, committed=True)).is_done(layout(), _FOLD_STEP)
    assert not reader(*_spec_disk()).is_done(layout(), _FOLD_STEP)
    assert reader(*_spec_disk(spec=_folded(review), review=review)).is_done(layout(), _FOLD_STEP)
    for none in ("none", "0"):
        assert reader(*_spec_disk(review=_review_of(_SPEC, none))).is_done(layout(), _FOLD_STEP)


def test_the_four_pass_lines_name_what_was_read():
    review = _review_of(_SPEC, "2")
    named = f"**Review folded:** {seed_route.review_hash(review)}"
    folded = reader(*_spec_disk(spec=_folded(review), review=review))
    described = reader(*_spec_disk(review=review, committed=True))

    assert folded.spec_pass_line(layout(), _REVIEW_STEP) == f"spec-review passed — {named}"
    assert described.spec_pass_line(layout(), _REVIEW_STEP) == (
        "spec-review passed — spec-review.md describes change_spec.md")
    assert folded.spec_pass_line(layout(), _FOLD_STEP) == f"spec-fold passed — {named}"
    for none in ("none", "0"):
        found_none = reader(*_spec_disk(review=_review_of(_SPEC, none), committed=True))
        assert found_none.spec_pass_line(layout(), _FOLD_STEP) == (
            "spec-fold passed — **Findings:** none")


def test_the_entry_is_the_spec_review_when_the_branch_holds_only_the_spec():
    entry = reader(*_spec_disk()).entry_step(layout(), _with_the_spec_steps(), program_done=True)

    assert entry.id == "spec-review"


def test_the_entry_is_the_spec_fold_when_only_the_fold_is_owed():
    files, git = _spec_disk(review=_review_of(_SPEC, "2"), committed=True)

    assert (
        reader(files, git).entry_step(layout(), _with_the_spec_steps(), program_done=True).id
        == "spec-fold"
    )


def test_the_entry_skips_both_steps_after_a_committed_review_that_found_none():
    files, git = _spec_disk(review=_review_of(_SPEC, "none"), committed=True)

    assert (
        reader(files, git).entry_step(layout(), _with_the_spec_steps(), program_done=True).id
        == "design"
    )


def _past_the_spec(later: str) -> tuple[dict, FakeGit]:
    """A branch holding the spec, no review, and the evidence a later step's run left."""
    files, git = _spec_disk()
    paths = git.paths.setdefault(KEY, set())
    if later == "qa-record":
        paths.add(f"{CHANGE_REL}/qa_record.md")
    elif later in ("design", "plan", "content", "integrity", "security"):
        artifact = {"design": "change_design.md", "plan": "tl_instruction.md",
                    "content": "change_text.md", "integrity": "code-integrity-report.md",
                    "security": "security-report.md"}[later]
        files[f"{BRANCH_CHANGE}/{artifact}"] = "x"
    elif later == "marker":
        audited = audited_git(skills=())
        git.commits, git.bodies = audited.commits, audited.bodies
    elif later == "changelog":
        paths.add(CHANGELOG_REPORT_PATH)
    elif later == "audit":
        git.paths.update(audited_git().paths)
    elif later == "sealed":
        files[f"{TOBIISHI}/trail/{KEY}/change_request.md"] = "sealed"
    return files, git


@pytest.mark.parametrize("later", ["qa-record", "design", "plan", "content", "marker", "changelog",
                                   "integrity", "security", "audit", "sealed"])
def test_a_change_already_past_the_two_steps_is_not_entered_at_either(later):
    files, git = _past_the_spec(later)

    entry = reader(files, git).entry_step(layout(), _with_the_spec_steps(), program_done=True)

    assert entry is None or entry.id not in ("spec-review", "spec-fold")


def test_a_stub_spec_from_ad_hoc_plan_is_never_reviewed():
    files, git = _spec_disk(spec="# Change Spec\n\n**Planned by:** ad-hoc-plan\n")
    files[f"{BRANCH_CHANGE}/change_design.md"] = "# Change Design\n\n**Planned by:** ad-hoc-plan\n"
    files[f"{BRANCH_CHANGE}/tl_instruction.md"] = "plan"
    without = tuple(entry for entry in _with_the_spec_steps()
                    if entry.id not in ("spec-review", "spec-fold"))

    entry = reader(files, git).entry_step(layout(), _with_the_spec_steps(), program_done=True)

    assert entry == reader(files, git).entry_step(layout(), without, program_done=True)
    assert entry.id not in ("spec-review", "spec-fold")


def test_a_passed_step_is_not_evidence_of_a_later_run():
    disk = reader(*_spec_disk())
    qa = step("red-behaviour")

    assert disk.is_done(layout(), qa)  # the card is not behave, so the walk passes QA's step
    assert not disk.evidence_on_disk(layout(), qa)
    assert disk.entry_step(layout(), _with_the_spec_steps(), program_done=True).id == "spec-review"


def test_a_change_past_the_two_steps_is_not_entered_at_the_fold_it_owes():
    """CP-1688, "even where CP-1682 answers that a move is owed": the fold is owed — a committed
    review of the spec as it stands, with findings, and no mark — but the design's run already
    left `change_design.md`, so the walk enters at neither of the spec's steps."""
    files, git = _spec_disk(review=_review_of(_SPEC, "2"), committed=True)
    files[f"{BRANCH_CHANGE}/change_design.md"] = NO_TEXT_DESIGN
    disk = reader(files, git)

    assert disk.spec_owed(layout()) is seed_route.SpecMove.FOLD
    assert disk.entry_step(layout(), _with_the_spec_steps(), program_done=True).id == "plan"


def test_a_branch_with_the_spec_and_the_design_and_no_review_is_entered_at_the_plan():
    """The spec's Example for CP-1688: `change_spec.md` and `change_design.md`, no review →
    entry `plan`, neither new step."""
    files, git = _spec_disk()
    files[f"{BRANCH_CHANGE}/change_design.md"] = NO_TEXT_DESIGN

    assert (
        reader(files, git).entry_step(layout(), _with_the_spec_steps(), program_done=True).id
        == "plan"
    )


@pytest.mark.parametrize("none", ["none", "0"])
def test_a_committed_review_that_found_none_passes_the_review_with_the_describes_line(none):
    """CP-1685: the `spec-review` pass line for a review on disk that describes the spec covers
    CP-1682 case 4 (no findings) as well as case 5."""
    disk = reader(*_spec_disk(review=_review_of(_SPEC, none), committed=True))

    assert disk.is_done(layout(), _REVIEW_STEP)
    assert disk.spec_pass_line(layout(), _REVIEW_STEP) == (
        "spec-review passed — spec-review.md describes change_spec.md")


def test_each_spec_step_names_what_its_run_failed_to_leave():
    assert cd._missing(layout(), _REVIEW_STEP) == (
        f"spec-review.md committed on {KEY} in the change folder — its **Spec digest:** line is "
        "change_spec.md's digest")
    assert cd._missing(layout(), _FOLD_STEP) == (
        f"**Review folded:** line in change_spec.md on {KEY} naming the review on disk — "
        "written by development-specs's fold run")


# --- where a halt left its report ---------------------------------------------------------------


BRANCH_TRAIL = f"{WORKTREE}/system/projects/{PROJECT}/journey/tobiishi/trail/{KEY}"


@pytest.mark.parametrize("where", [
    f"{BRANCH_CHANGE}/halt_report.md",
    f"{BRANCH_TRAIL}/halt_report.md",
    f"{TOBIISHI}/{KEY}/halt_report.md",
    f"{TOBIISHI}/halt_report.md",
    f"{INSTANCE}/halt_report.md",
])
def test_a_halt_report_is_found_wherever_a_step_is_allowed_to_leave_it(where):
    """The branch's change folder for a step inside the worktree, and on the branch's
    `trail/<key>/` for a seal halt written after its folder move; the three pre-worktree homes
    development-specs names, deepest first."""
    assert reader({where: "halted"}).halt_report(layout()) == where


def test_a_seal_halt_after_the_move_is_named_not_reported_as_a_missing_trail():
    """Cold read 2026-09-29, D5: a two-repo seal that merged the product and then failed the
    instance merge writes its report into the moved folder on the branch. The owner reads that
    report — `instance-merge-after-product`, the product merge already landed — not "no trail/"."""
    walk = Walk(through="audit")
    report = f"{BRANCH_TRAIL}/halt_report.md"
    walk.files.write_text(report, "instance-merge-after-product")

    walk.advance("seal")

    assert walk.state["ended"] == "halted"
    assert report in walk.state["ended_reason"]
    assert "no trail/" not in walk.state["ended_reason"]


def test_a_pre_move_seal_report_wins_over_the_moved_folders():
    disk = reader({f"{BRANCH_CHANGE}/halt_report.md": "now",
                   f"{BRANCH_TRAIL}/halt_report.md": "earlier"})

    assert disk.halt_report(layout()) == f"{BRANCH_CHANGE}/halt_report.md"


def test_the_branch_report_wins_over_one_left_on_main():
    disk = reader({f"{BRANCH_CHANGE}/halt_report.md": "now",
                   f"{TOBIISHI}/{KEY}/halt_report.md": "earlier"})

    assert disk.halt_report(layout()) == f"{BRANCH_CHANGE}/halt_report.md"


def test_no_halt_report_anywhere_is_none():
    assert reader().halt_report(layout()) is None


# --- the ports a walk launches through ----------------------------------------------------------


class FakeProcesses:
    """Records every launch. `codes` scripts the exit status each successive call returns;
    `on_run` lets a test look at the world at the moment a launch happens."""

    def __init__(self, codes: list[int] | None = None, on_run=None):
        self.calls: list[dict] = []
        self.codes = list(codes or [])
        self.on_run = on_run

    def run(self, argv, *, cwd=None, env=None, capture=False, timeout=None) -> int:
        self.calls.append({"argv": list(argv), "cwd": cwd, "env": dict(env or {})})
        if self.on_run:
            self.on_run(list(argv))
        return self.codes.pop(0) if self.codes else 0

    @property
    def launched(self) -> list[list[str]]:
        return [call["argv"] for call in self.calls]


class FakeNotifier:
    def __init__(self):
        self.messages: list[str] = []

    def send(self, message: str) -> bool:
        self.messages.append(message)
        return True


class FakeWalkLog:
    """Records every line appended to a chain log, with the path it went to."""

    def __init__(self):
        self.lines: list[tuple[str, str]] = []

    def append(self, path: str, line: str) -> None:
        self.lines.append((path, line))


class FakeIdSource:
    def new_id(self) -> str:
        return "walk-1"


class FakeLock:
    """Records every hold, and whether one was open when something else happened."""

    def __init__(self):
        self.holds: list[str] = []
        self.held = False

    def hold(self, path: str):
        lock = self

        class _Held:
            def __enter__(self):
                lock.holds.append(path)
                lock.held = True

            def __exit__(self, *exc):
                lock.held = False
                return False

        return _Held()


class FakeCheckout:
    """The product checkout's port. `readings` scripts what each successive `entries` call
    answers (a list of porcelain lines, or `None` for a checkout it cannot read); once they are
    spent every call answers `[]`, a checkout that never changes. `read` records the path of
    every call, which is how a test names what the engine looked at."""

    def __init__(self, *readings):
        self.readings = list(readings)
        self.read: list[str] = []

    def entries(self, path: str):
        self.read.append(path)
        return self.readings.pop(0) if self.readings else []


class FakeProcessTable:
    """The process port a stop reaches through: `starts` maps a pid to the start time `ps` would
    read for it, and `stopped` records every `stop_group` in order. Stopping a pid ends it."""

    def __init__(self, starts: dict[int, str] | None = None):
        self.starts = dict(starts or {})
        self.stopped: list[int] = []

    def start_time(self, pid: int) -> str | None:
        return self.starts.get(pid)

    def started_at(self, pid: int) -> str | None:
        return None

    def stop_group(self, pid: int) -> None:
        self.stopped.append(pid)
        self.starts.pop(pid, None)


RESOLVING = gate_suite.CheckResult(gate_suite.CheckAnswer.RESOLVES, "owners-mac: no CI", 0)
OWING = gate_suite.CheckResult(
    gate_suite.CheckAnswer.OWES_DECISION,
    "the product's CI runs on Linux, no container default exists for python, and the "
    "product's decision files record no override", 1)
UNRESOLVED = gate_suite.CheckResult(
    gate_suite.CheckAnswer.DOES_NOT_RESOLVE,
    "the runner cannot be read from the product's CI configuration", 1)


class FakeEnvironmentCheck:
    """The environment check's port. `outcomes` scripts each successive `check`: a
    `CheckResult` is returned and an exception raised; once they are spent every call resolves.
    `calls` records the change and core directory of every call."""

    def __init__(self, *outcomes):
        self.outcomes = list(outcomes)
        self.calls: list[tuple] = []

    def check(self, change, core_dir):
        self.calls.append((change, core_dir))
        outcome = self.outcomes.pop(0) if self.outcomes else RESOLVING
        if isinstance(outcome, Exception):
            raise outcome
        return outcome


class FakeWorktrees:
    """The change worktree port's fake (`ChangeWorktrees`). It holds the branches and worktrees it
    has made, in memory, and answers as the real adapter does: both there is ready and changes
    nothing, a branch without its worktree is not ready, and nothing there is made and ready.
    `outcome` scripts one answer for every `ensure`; `calls` records each change asked about."""

    def __init__(self, *, outcome=None, branches=(), worktrees=()):
        self.outcome = outcome
        self.branches = set(branches)
        self.worktrees = set(worktrees)
        self.calls: list = []
        self.made: list[str] = []

    def ensure(self, change):
        self.calls.append(change)
        if self.outcome is not None:
            return self.outcome
        has_branch, has_worktree = change.key in self.branches, change.key in self.worktrees
        if has_branch != has_worktree:
            return cd.WorktreeOutcome(False, f"half-made: branch {change.key} is "
                                             f"{'there' if has_branch else 'missing'} and its "
                                             f"worktree is {'missing' if has_branch else 'there'}")
        if not has_branch:
            self.branches.add(change.key)
            self.worktrees.add(change.key)
            self.made.append(change.key)
        return cd.WorktreeOutcome(True, "")


CORE = "/core"
PRODUCT = "/product"
LOGS = f"{INSTANCE}/system/logs"
STATE = f"{LOGS}/chain-change-{PROJECT}-state.json"
ENGINE = "/pinned/chain_development.py"
SKILL_LAUNCHER = f"{CORE}/launchers/skill/launcher.sh"


SUITE_COMMAND = "pytest tests/"
SUITE_ENVIRONMENT = ("Environment: owners-mac — no CI",)


def suite_run(status: int = 0, *, issued: bool = True, lines: tuple = SUITE_ENVIRONMENT,
              first_error: str = "") -> "close_suite.SuiteRun":
    return close_suite.SuiteRun(issued=issued, status=status, environment_lines=lines,
                       first_error_line=first_error, command=SUITE_COMMAND)


def fake_whole_suite():
    """The close's whole-suite port, answering a green run unless a test scripts another."""
    port = create_autospec(cd.WholeSuite, spec_set=True, instance=True)
    port.run.return_value = suite_run()
    return port


def fake_quality():
    from kensai.ports.quality_step import QualityStep, QualityStepResult
    port = create_autospec(QualityStep, spec_set=True, instance=True)
    port.valid.return_value = True
    port.run.return_value = QualityStepResult(True, "fingerprint", "report", "summary", "complete")
    return port


def passing_branch(repo, branch):
    return []


def engine_arguments(files: FakeFiles, *, git=None, processes=None, notifier=None, lock=None,
                     environ=None, log=None, steps=None, provider_port=None, process_table=None,
                     checkout=None, environment_check=None, behave=None, places=None,
                     worktrees=None, whole_suite=None, quality=None, branch_check=None) -> dict:
    """Every collaborator the engine is handed, each a fake. `places` is the path tool's `qa`
    target for a change; none is the fixed `qa_places()`."""
    return dict(
        store=cd.StateStore(files, STATE),
        reader=cd.DiskReader(files=files, git=git or FakeGit()),
        files=files,
        exact_files=files,
        processes=processes or FakeProcesses(),
        notifier=notifier or FakeNotifier(),
        lock=lock or FakeLock(),
        log=log or FakeWalkLog(),
        id_source=FakeIdSource(),
        environ={"PATH": "/usr/bin"} if environ is None else environ,
        engine_path=ENGINE,
        steps=cd.CHANGE_STEPS if steps is None else steps,
        providers=provider_files(port=provider_port),
        process_table=FakeProcessTable() if process_table is None else process_table,
        checkout=checkout or FakeCheckout(),
        environment_check=environment_check or FakeEnvironmentCheck(),
        behave=behave or FakeBehave(),
        whole_suite=fake_whole_suite() if whole_suite is None else whole_suite,
        qa_places=places or (lambda change: qa_places()),
        qa_asks=cd.QaAskStore(files, LOGS),
        architect_asks=cd.ArchitectAskStore(files, LOGS),
        worktrees=worktrees or FakeWorktrees(),
        quality=fake_quality() if quality is None else quality,
        branch_check=branch_check or passing_branch,
    )


def build(files: FakeFiles, **arguments):
    return cd.DevelopmentChain(**engine_arguments(files, **arguments))


def start(engine, product_path: str = PRODUCT, **kwargs):
    return engine.start(instance_root=INSTANCE, product_path=product_path, project=PROJECT,
                        core_dir=CORE, shim_dir=LOGS, **kwargs)


def identity_file(run: str, chain: str = "change") -> str:
    """Where the engine tells a launch to record itself: beside that run's shim."""
    return walk_stop.identity_path(f"{LOGS}/chain-{chain}-{PROJECT}-{run}.sh")


def fresh_change() -> dict:
    return {f"{TOBIISHI}/{KEY}/change_request.md": "req", CARD_ON_MAIN: SUITELESS_CARD}


def saved(files: FakeFiles) -> dict:
    import json
    return json.loads(files.files[STATE])


# --- starting a walk ----------------------------------------------------------------------------


def test_a_fresh_change_starts_at_specs_with_only_the_project():
    processes = FakeProcesses()

    start(build(FakeFiles(fresh_change()), processes=processes))

    assert processes.launched == [[SKILL_LAUNCHER, "development-specs", PROJECT]]
    assert processes.calls[0]["cwd"] == INSTANCE


def test_the_walk_enters_where_the_disk_says_and_passes_the_key():
    files, git = _through("plan")
    processes = FakeProcesses()

    start(build(FakeFiles(files), git=git, processes=processes))

    assert processes.launched == [[SKILL_LAUNCHER, "development-implementation", PROJECT, KEY]]


def test_keep_awake_is_handed_to_the_launcher_last():
    processes = FakeProcesses()

    start(build(FakeFiles(fresh_change()), processes=processes), keep_awake=True)

    assert processes.launched[0][-1] == "--keep-awake"


def test_the_launch_environment_points_the_watcher_at_this_runs_shim():
    processes = FakeProcesses()

    start(build(
        FakeFiles(fresh_change()),
        processes=processes,
        environ={"PATH": "/usr/bin", "KENSAIAPP_AGENT_PROVIDER": "codex"},
    ))

    env = processes.calls[0]["env"]
    assert env["DETACH_WATCHER_ON_COMPLETE"] == f"{LOGS}/chain-change-{PROJECT}-specs.sh"
    assert env["INSTRUMENT_RUN_CHAIN"] == "change"
    assert env["INSTRUMENT_RUN_WALK_ID"] == "walk-1"
    assert env["PATH"] == "/usr/bin"


# --- the provider: forced for the walk, else the provider file's entry, else a refusal ----------


# CP-275: the provider each step has as delivered — every step on claude, the owner's call of
# 2026-10-16.
DELIVERED_STEP_PROVIDERS = {step.id: "claude" for step in cd.WALK_STEPS}


def _launch_provider(processes: "FakeProcesses", index: int = 0) -> str:
    return processes.calls[index]["env"]["KENSAIAPP_AGENT_PROVIDER"]


# A picked seed at the seedbed root, as its cutter proposed it and as each route move leaves it,
# and the seed's blind review (`seed_route`'s marks).
ROUTE_SEED = f"{INSTANCE}/system/projects/{PROJECT}/journey/nemawashi/2026-11-19_a-picked-seed.md"
ROUTE_REVIEW = (f"{INSTANCE}/system/projects/{PROJECT}/docs/stations-blind-review/"
                "2026-11-19_a-picked-seed_review.md")
PROPOSED_SEED = "# seed\n\n## Stations — dynamic checklist\n\n- [ ] first — a bar\n"
CUT_SEED = cd.seed_route.mark(PROPOSED_SEED, cd.datetime(2026, 11, 19).date())
_DIGEST = f"**Route digest:** {cd.seed_route.route_digest(CUT_SEED)}\n"
REVIEW_WITH_FINDINGS = (f"# Blind review: the route of 2026-11-19_a-picked-seed\n\n{_DIGEST}"
                        "**Findings:** 2\n")
REVIEW_WITH_NONE = REVIEW_WITH_FINDINGS.replace("**Findings:** 2", "**Findings:** none")
# Folded against the review with findings, which the fold names by its hash.
FOLDED_SEED = cd.seed_route.mark(PROPOSED_SEED, cd.datetime(2026, 11, 19).date(),
                                 folded=cd.seed_route.review_hash(REVIEW_WITH_FINDINGS))
# A review of the route as it stood before a re-cut changed its stations.
STALE_REVIEW = REVIEW_WITH_NONE.replace(cd.seed_route.route_digest(CUT_SEED), "0123456789abcdef")


def _entering_at(step_id: str, steps: tuple) -> tuple[dict, "FakeGit"]:
    """A disk from which a start over `steps` enters at `step_id`."""
    if step_id == "route":
        return {ROUTE_SEED: PROPOSED_SEED}, FakeGit()
    if step_id == "route-review":
        return {ROUTE_SEED: CUT_SEED}, FakeGit()
    if step_id == "route-fix":
        return {ROUTE_SEED: CUT_SEED, ROUTE_REVIEW: REVIEW_WITH_FINDINGS}, FakeGit()
    if step_id == "station":
        return {}, FakeGit()
    if step_id == "open":
        return {STATION: "station"}, FakeGit()
    if step_id == "refine":
        return just_sealed(), FakeGit()
    order = [entry.id for entry in cd.CHANGE_STEPS]
    previous = order[order.index(step_id) - 1] if order.index(step_id) else None
    disk, git = _through(previous)
    if step_id == "spec-fold":
        # The review landed and raised findings, so the fold is the step the disk owes.
        spec = disk[f"{BRANCH_CHANGE}/change_spec.md"]
        disk[f"{BRANCH_CHANGE}/spec-review.md"] = _review_of(spec, "2")
    if step_id == "content":
        disk[f"{BRANCH_CHANGE}/change_design.md"] = TEXT_DESIGN
    if step_id == "red-behaviour":
        disk[CARD_PATH] = BEHAVE_CARD
        disk[NFDR_PATH] = WAY_IN_NFDR
        disk[f"{BRANCH_CHANGE}/change_spec.md"] = QA_CHANGING_SPEC
        _commit_a_review_that_found_none(disk, git)
    if steps is cd.WALK_STEPS:
        disk[STATION] = "station"
    return disk, git


def _started_at(step_id: str, steps: tuple, **build_arguments) -> "FakeProcesses":
    disk, git = _entering_at(step_id, steps)
    processes = FakeProcesses()
    start(build(FakeFiles(disk), git=git, processes=processes, steps=steps, **build_arguments))
    return processes


@pytest.mark.parametrize(
    "step_id", [step.id for step in cd.WALK_STEPS if step.kind is cd.StepKind.AGENT]
)
def test_every_step_launches_on_its_cp275_provider_in_both_tables(step_id):
    """CP-290(a): one assertion per step, over every table that holds it — a step both walks run
    has one entry, which governs it in both."""
    tables = [steps for steps in (cd.CHANGE_STEPS, cd.WALK_STEPS)
              if step_id in {step.id for step in steps}]
    for steps in tables:
        processes = _started_at(step_id, steps)
        skill = next(step.skill for step in steps if step.id == step_id)

        assert {argv[1] for argv in processes.launched} == {skill}
        assert {call["env"]["KENSAIAPP_AGENT_PROVIDER"] for call in processes.calls} == {
            DELIVERED_STEP_PROVIDERS[step_id]}


def _own_steps(steps: tuple) -> list[tuple[str, tuple]]:
    return [(step.id, steps) for step in steps if step.kind is cd.StepKind.AGENT]


@pytest.mark.parametrize("step_id, steps", [
    *_own_steps(cd.CHANGE_STEPS),
    *[(step.id, cd.WALK_STEPS) for step in cd.WALK_STEPS
      if step.id not in {entry.id for entry in cd.CHANGE_STEPS}],
])
def test_a_copy_lacking_an_own_step_refuses_describe_and_start_naming_it(step_id, steps):
    """CP-290(b), CP-281: refused before anything is written or launched, whichever step the
    walk would enter at."""
    lacking = edited_text({f"steps.{step_id}": None})
    disk = fresh_change() if steps is cd.CHANGE_STEPS else {}
    files, processes = FakeFiles(disk), FakeProcesses()
    engine = build(files, processes=processes, steps=steps, provider_port=ProviderText(lacking))

    with pytest.raises(cd.ChainRefused, match=f"steps\\.{step_id} is missing"):
        describe(engine)
    with pytest.raises(cd.ChainRefused, match=f"steps\\.{step_id} is missing"):
        start(engine)

    assert STATE not in files.files
    assert processes.calls == []


def test_a_development_walk_does_not_check_station_change_or_refine():
    """The change walk's own members are its own table's steps (design §4 D): the walk
    launcher's three journey steps are not a change walk's to refuse over."""
    lacking = edited_text({"steps.station": None, "steps.open": None, "steps.refine": None})
    processes = FakeProcesses()

    start(build(FakeFiles(fresh_change()), processes=processes,
                provider_port=ProviderText(lacking)))

    assert processes.launched == [[SKILL_LAUNCHER, "development-specs", PROJECT]]


def test_a_bad_value_and_a_missing_file_refuse_a_start():
    """CP-282 (Ex 14, 15)."""
    grok = build(FakeFiles(fresh_change()),
                 provider_port=ProviderText(edited_text({"steps.audit": "grok"})))
    with pytest.raises(cd.ChainRefused, match=r"steps\.audit names 'grok'"):
        start(grok)

    files, processes = FakeFiles({}), FakeProcesses()
    missing = build(files, processes=processes, steps=cd.WALK_STEPS,
                    provider_port=ProviderText(None))
    with pytest.raises(cd.ChainRefused, match=re.escape(INSTANCE_PROVIDER_FILE)):
        start(missing)
    assert STATE not in files.files
    assert processes.calls == []


@pytest.mark.parametrize("forced", ["codex", "claude"])
def test_a_forced_walk_never_reads_the_file(forced):
    """CP-290(c), CP-285: the force goes on every launch, and nothing about the file — a missing
    entry, another provider, or no file at all — refuses the walk or moves a launch."""
    lacking = edited_text({"steps.specs": None, "steps.code-integrity": "gemini"})
    for port in (ProviderText(lacking), ProviderText(None)):
        engine = build(FakeFiles(fresh_change()), provider_port=port)
        plan = engine.describe(instance_root=INSTANCE, project=PROJECT, forced_provider=forced)
        assert dict(plan.providers) == {
            step.id: forced for step in cd.CHANGE_STEPS if step.kind is cd.StepKind.AGENT
        }

        processes = FakeProcesses()
        start(build(FakeFiles(fresh_change()), processes=processes, provider_port=port),
              forced_provider=forced)
        assert _launch_provider(processes) == forced
        assert port.reads == 0

    walk = Walk(through="changelog", forced_provider=forced,
                provider_port=ProviderText(None))
    land(walk.files, walk.git, "code-integrity")
    walk.advance("code-integrity")
    land(walk.files, walk.git, "security")
    walk.advance("security")
    assert {call["env"]["KENSAIAPP_AGENT_PROVIDER"] for call in walk.processes.calls} == {forced}
    assert len(walk.processes.calls) == 6


def test_the_describe_plan_of_an_unforced_walk_carries_each_steps_provider_in_table_order():
    """CP-287: the plan carries `(step, provider)` for every step of the walk's table, in order."""
    plan = build(FakeFiles({}), steps=cd.WALK_STEPS).describe(instance_root=INSTANCE,
                                                                project=PROJECT)

    assert plan.providers == tuple((step.id, DELIVERED_STEP_PROVIDERS[step.id])
                                   for step in cd.WALK_STEPS if step.kind is cd.StepKind.AGENT)


def test_an_engine_built_by_build_chain_resolves_every_step_at_the_instance_root(tmp_path):
    """CP-290(d), CP-483: the composition root hands the engine a port that answers for the
    instance root asked, so the file at that root is the one every step is resolved from."""
    instance = _instance_with_one_change(tmp_path)

    for steps in (cd.CHANGE_STEPS, cd.WALK_STEPS):
        engine = cd.build_chain(str(tmp_path / "state.json"), notifier_command="",
                                engine_path="/e", steps=steps)
        resolved = engine.providers.at(str(instance)).resolve(
            [providers.step(step.id) for step in steps if step.kind is cd.StepKind.AGENT])
        assert {member.key: value for member, value in resolved.items()} == {
            step.id: DELIVERED_STEP_PROVIDERS[step.id] for step in steps
            if step.kind is cd.StepKind.AGENT}


def test_the_composition_root_reads_any_instance_root(tmp_path):
    """CP-483, CP-484: the port answers `<root>/.providers.toml` for any root, and none of them
    sits under the engine's own directory."""
    engine_directory = Path(cd.__file__).resolve().parent

    for steps in (cd.CHANGE_STEPS, cd.WALK_STEPS):
        engine = cd.build_chain(str(tmp_path / "state.json"), notifier_command="",
                                engine_path="/e", steps=steps)
        for root in (tmp_path / "one", tmp_path / "two"):
            answered = engine.providers.at(str(root)).path
            assert answered == providers.instance_file(str(root))
            assert engine_directory not in Path(answered).parents


def test_describe_reads_the_instance_file_at_its_root():
    """CP-483: the plan's providers come from `<instance_root>/.providers.toml` and nowhere else."""
    class PathsRead(ProviderText):
        paths: list[str] = []

        def read_text(self, path):
            self.paths.append(path)
            return super().read_text(path)

    port = PathsRead()

    describe(build(FakeFiles({}), steps=cd.WALK_STEPS, provider_port=port))

    assert set(port.paths) == {INSTANCE_PROVIDER_FILE}


def test_describe_and_start_without_the_file_are_refused_naming_the_copy_command(
        tmp_path, capsys):
    """CP-486, main-level: an instance holding only the example is refused by both, naming the
    path and the command, and no state is written."""
    instance = _instance_with_one_change(tmp_path)
    (instance / ".providers.toml").rename(instance / ".providers.toml.example")
    state = instance / "system" / "logs" / "state.json"
    base = ["--instance-root", str(instance), "--project", PROJECT]

    assert cd.main(["--describe", str(state), *base]) == 3
    described = capsys.readouterr().err
    assert cd.main(["--start", str(state), *base, "--product-path", str(tmp_path / "product"),
                    "--core-dir", str(tmp_path / "no-core"), "--shim-dir", str(state.parent)]) == 3
    started = capsys.readouterr().err

    for refusal in (described, started):
        assert str(instance / ".providers.toml") in refusal
        assert COPY_COMMAND in refusal
    assert not state.exists()


def test_a_forced_start_without_the_file_starts(tmp_path):
    """CP-487: the same instance with `--provider codex` starts; the file is not read."""
    instance = _instance_with_one_change(tmp_path)
    (instance / ".providers.toml").unlink()
    state = instance / "system" / "logs" / "state.json"

    code = cd.main(["--start", str(state), "--instance-root", str(instance),
                    "--product-path", str(tmp_path / "product"), "--project", PROJECT,
                    "--core-dir", str(tmp_path / "no-core"), "--shim-dir", str(state.parent),
                    "--provider", "codex"])

    assert code == 0
    assert json.loads(state.read_text())["forced_provider"] == "codex"


def test_a_step_launch_reads_the_instance_file_as_edited_after_the_start():
    """CP-484: a step's provider follows an edit made after the start."""
    walk = Walk(through="spec-fold")
    walk.provider_port.text = edited_text({"steps.plan": "claude"})
    land(walk.files, walk.git, "design")

    walk.advance("design")

    assert walk.skills_launched[-1] == "development-plan"
    assert _launch_provider(walk.processes, -1) == "claude"


def test_a_step_launch_halts_when_the_instance_file_is_gone():
    """CP-486: removed after the start, the file halts the walk at the step, naming the copy
    command, and nothing is launched."""
    walk = Walk(through="spec-fold")
    launched = len(walk.processes.calls)
    walk.provider_port.text = None
    land(walk.files, walk.git, "design")

    walk.advance("design")

    assert len(walk.processes.calls) == launched
    assert walk.state["ended"] == "halted"
    assert COPY_COMMAND in walk.state["ended_reason"]
    assert walk.state["pending"] == {}


def test_a_copy_sets_design_and_audit_independently():
    """CP-276, CP-274 (Ex 4 and 6, the development half)."""
    copy = edited_text({"steps.design": "codex", "steps.audit": "gemini"})

    design = _started_at("design", cd.CHANGE_STEPS, provider_port=ProviderText(copy))
    audits = _started_at("audit", cd.CHANGE_STEPS, provider_port=ProviderText(copy))
    seal = _started_at("seal", cd.CHANGE_STEPS, provider_port=ProviderText(copy))

    assert _launch_provider(design) == "codex"
    assert len(audits.calls) == 4
    assert {call["env"]["KENSAIAPP_AGENT_PROVIDER"] for call in audits.calls} == {"gemini"}
    assert _launch_provider(seal) == "claude"


def test_an_entry_removed_before_a_launch_halts_the_walk_naming_it():
    """CP-283 (Ex 16): each launch reads the file as it stands; a launch whose entry has gone is
    not made, and the walk stops saying which entry."""
    walk = Walk(through="spec-fold")
    launched = len(walk.processes.calls)
    walk.provider_port.text = edited_text({"steps.plan": None})
    land(walk.files, walk.git, "design")

    walk.advance("design")

    assert len(walk.processes.calls) == launched
    assert walk.state["ended"] == "halted"
    assert "steps.plan" in walk.state["ended_reason"]
    assert walk.state["pending"] == {}
    assert "steps.plan" in walk.notifier.messages[-1]


def test_a_valid_edit_is_taken_at_the_next_launch():
    """CP-283 (Ex 17): `seal` set to codex after the walk started puts seal on codex."""
    walk = Walk(through="security")
    walk.provider_port.text = edited_text({"steps.seal": "codex"})
    for audited in step("audit").fans_out_over:
        land(walk.files, walk.git, "audit", audited)
        walk.advance(f"audit-{audited}")

    assert walk.skills_launched[-1] == "tobiishi-seal"
    assert _launch_provider(walk.processes, -1) == "codex"


def test_an_audit_fan_out_reads_once():
    """Design §4 D: the four audit runs of one fan-out take one read, so a refusal cannot fall
    between two of them — here the file changes after that read, and no run sees the change."""
    walk = Walk(through="changelog")
    land(walk.files, walk.git, "code-integrity")
    walk.advance("code-integrity")
    land(walk.files, walk.git, "security")
    before, reads = len(walk.processes.calls), walk.provider_port.reads
    walk.provider_port.then = [edited_text({"steps.audit": "gemini"})]

    walk.advance("security")

    audits = walk.processes.calls[before:]
    assert len(audits) == 4
    assert {call["env"]["KENSAIAPP_AGENT_PROVIDER"] for call in audits} == {"claude"}
    assert walk.provider_port.reads == reads + 1


@pytest.mark.parametrize("text, named", [
    (edited_text({"steps.plan": "grok"}), ["steps.plan", "'grok'"]),
    (None, [INSTANCE_PROVIDER_FILE]),
    ("[steps", [INSTANCE_PROVIDER_FILE]),
])
def test_a_provider_file_becoming_invalid_halts_before_the_next_step(text, named):
    """CP-283: invalid values, lost files and invalid TOML stop the next launch by name."""
    walk = Walk(through="spec-fold")
    launched = len(walk.processes.calls)
    walk.provider_port.text = text
    land(walk.files, walk.git, "design")

    walk.advance("design")

    assert len(walk.processes.calls) == launched
    assert walk.state["ended"] == "halted"
    assert walk.state["pending"] == {}
    assert all(part in walk.state["ended_reason"] for part in named)
    assert all(part in walk.notifier.messages[-1] for part in named)


@pytest.mark.parametrize("forced", ["claude", "codex", "gemini"])
@pytest.mark.parametrize(
    "step_id", [step.id for step in cd.WALK_STEPS if step.kind is cd.StepKind.AGENT]
)
def test_every_step_can_be_forced_without_a_provider_file(step_id, forced):
    """CP-285 and CP-290(c): the force covers every member, including all fan-out runs."""
    disk, git = _entering_at(step_id, cd.WALK_STEPS)
    port, processes = ProviderText(None), FakeProcesses()
    engine = build(FakeFiles(disk), git=git, processes=processes, steps=cd.WALK_STEPS,
                   provider_port=port)

    start(engine, forced_provider=forced)

    assert processes.calls
    assert {call["env"]["KENSAIAPP_AGENT_PROVIDER"] for call in processes.calls} == {forced}
    assert port.reads == 0


def test_an_environment_provider_never_reaches_a_launch():
    """CP-284: the engine's environment is the previous run's, so the variable it holds is never
    this step's provider."""
    processes = FakeProcesses()

    start(build(FakeFiles(fresh_change()), processes=processes,
                environ={"PATH": "/usr/bin", "KENSAIAPP_AGENT_PROVIDER": "gemini"}))

    assert _launch_provider(processes) == "claude"


def test_a_step_the_file_moves_is_launched_on_it_and_a_force_beats_it():
    copy = ProviderText(edited_text({"steps.specs": "codex"}))
    own, forced = FakeProcesses(), FakeProcesses()

    start(build(FakeFiles(fresh_change()), processes=own, provider_port=copy))
    start(build(FakeFiles(fresh_change()), processes=forced, provider_port=copy),
          forced_provider="gemini")

    assert _launch_provider(own) == "codex"
    assert _launch_provider(forced) == "gemini"


def test_a_forced_provider_is_kept_on_the_state_and_reaches_a_later_step():
    walk = Walk(through="plan", forced_provider="codex")
    land(walk.files, walk.git, "implementation")

    build(walk.files, git=walk.git, processes=walk.processes, notifier=walk.notifier,
          lock=walk.lock, environ={"PATH": "/usr/bin"}).advance("implementation", "completed")

    assert saved(walk.files)["forced_provider"] == "codex"
    assert _launch_provider(walk.processes, -1) == "codex"


def test_a_state_written_before_the_force_existed_loads_unforced():
    state = cd.WalkState(instance_root=INSTANCE, product_path=PRODUCT, project=PROJECT,
                         core_dir=CORE, shim_dir=LOGS, engine_path=ENGINE, key=KEY,
                         walk_id="walk-1", product_docs=f"{PRODUCT}/docs",
                         forced_provider="codex")

    assert cd.WalkState.from_json(state.to_json()).forced_provider == "codex"

    older = state.to_json()
    del older["forced_provider"]
    assert cd.WalkState.from_json(older).forced_provider == ""


def test_main_records_the_forced_provider_from_the_cli(tmp_path):
    code, state = _start_through_main(tmp_path, "--provider", "codex")

    assert code == 0
    assert json.loads(state.read_text())["forced_provider"] == "codex"


def test_main_records_no_force_when_none_is_given(tmp_path):
    code, state = _start_through_main(tmp_path)

    assert code == 0
    assert json.loads(state.read_text())["forced_provider"] == ""


def test_main_refuses_a_provider_it_does_not_know(tmp_path, capsys):
    with pytest.raises(SystemExit) as refused:
        _start_through_main(tmp_path, "--provider", "grok")

    assert refused.value.code != 0
    assert "--provider" in capsys.readouterr().err


# --- direct identity: every launch carries its role, an audit its producer target -------------


def test_a_producer_launch_carries_role_without_audit_target():
    """A representative producer launch (implementation, entered once plan has landed) carries
    its own direct role and no audit target; the existing chain and walk values are unaffected
    (CP-1, CP-2, CP-4, CP-5)."""
    files, git = _through("plan")
    processes = FakeProcesses()

    start(build(FakeFiles(files), git=git, processes=processes))

    env = processes.calls[0]["env"]
    assert env["INSTRUMENT_RUN_ROLE"] == "developer"
    assert "INSTRUMENT_RUN_AUDIT_TARGET" not in env
    assert env["INSTRUMENT_RUN_CHAIN"] == "change"
    assert env["INSTRUMENT_RUN_WALK_ID"] == "walk-1"


def test_each_audit_launch_carries_auditor_role_and_its_producer_target():
    """The four audit fan-out launches all carry the auditor role and each its own direct
    producer target (CP-1, CP-3, CP-4)."""
    files, git = _through("security")
    processes = FakeProcesses()

    start(build(FakeFiles(files), git=git, processes=processes))

    envs_by_target = {call["argv"][-1]: call["env"] for call in processes.calls}
    assert set(envs_by_target) == set(PRODUCERS)
    for producer, env in envs_by_target.items():
        assert env["INSTRUMENT_RUN_ROLE"] == "kensaiapp-auditor"
        assert env["INSTRUMENT_RUN_AUDIT_TARGET"] == producer


def test_code_integrity_and_seal_carry_their_roles():
    """The two non-producer, non-audit pipeline runs carry their own role and no audit target —
    completing the every-launch contract (CP-1, CP-4)."""
    files, git = _through("changelog")
    processes = FakeProcesses()
    start(build(FakeFiles(files), git=git, processes=processes))
    code_integrity_env = processes.calls[0]["env"]
    assert code_integrity_env["INSTRUMENT_RUN_ROLE"] == "senior-engineer"
    assert "INSTRUMENT_RUN_AUDIT_TARGET" not in code_integrity_env

    files, git = _through("security")
    processes = FakeProcesses(codes=[1, 1, 1, 1, 0])
    start(build(FakeFiles(files), git=git, processes=processes))
    assert processes.launched[-1] == [SKILL_LAUNCHER, "tobiishi-seal", PROJECT, KEY]
    seal_env = processes.calls[-1]["env"]
    assert seal_env["INSTRUMENT_RUN_ROLE"] == "pm"
    assert "INSTRUMENT_RUN_AUDIT_TARGET" not in seal_env


def test_launch_argv_is_unchanged_by_telemetry_identity():
    """Identity is not added as a positional argument — the launcher's argv keeps its existing
    skill/project/key/optional-audited shape (CP-2, CP-4)."""
    processes = FakeProcesses()
    start(build(FakeFiles(fresh_change()), processes=processes))
    assert processes.launched == [[SKILL_LAUNCHER, "development-specs", PROJECT]]

    files, git = _through("security")
    processes = FakeProcesses()
    start(build(FakeFiles(files), git=git, processes=processes))
    assert processes.launched == [
        [SKILL_LAUNCHER, "development-audit", PROJECT, KEY, skill] for skill in PRODUCERS]


@pytest.mark.parametrize("landed_through, skill, role", [
    (None, "development-specs", "product-owner"),
    ("specs", "change-blind-review", "product-owner"),
    ("spec-fold", "development-design", "architect"),
    ("design", "development-plan", "tech-lead"),
])
def test_every_other_producer_launch_carries_its_role_without_audit_target(
        landed_through, skill, role):
    """Integrity review — the spec's first example ("A `development-specs` run in a chain walk:
    its records carry `kensai.role=product-owner` and no `kensai.audit_target`") and the rest of
    CP-1's every-launch contract: the three producers the representative-launch test does not
    reach, each on its own launch environment (CP-1, CP-4)."""
    files, git = _through(landed_through)
    processes = FakeProcesses()

    start(build(FakeFiles(files), git=git, processes=processes))

    assert processes.launched[0][1] == skill
    env = processes.calls[0]["env"]
    assert env["INSTRUMENT_RUN_ROLE"] == role
    assert "INSTRUMENT_RUN_AUDIT_TARGET" not in env


def test_an_audit_target_the_engine_inherited_never_reaches_a_non_audit_launch():
    """Integrity review — CP-4, "A non-audit run carries no `kensai.audit_target`". The seal is
    launched by the `--advance` the last audit's shim fires, and that process inherits the audit
    launch's own environment: `_launch_run` hands it to the launcher, `watch_agent.py`
    `run_on_complete_hook` runs the shim with no `env=`, the shim `nohup`s the engine, and
    `build_chain` reads `os.environ`. So the engine's environ holds that audit's
    `INSTRUMENT_RUN_AUDIT_TARGET`, and the seal must not pass it on — the same leak
    `test_chain.py` pins for an inherited walk key."""
    walk = Walk(through="security")
    for skill in PRODUCERS[:3]:
        land(walk.files, walk.git, "audit", skill)
        walk.advance(f"audit-{skill}")
    last = PRODUCERS[3]
    land(walk.files, walk.git, "audit", last)
    inherited = {"PATH": "/usr/bin", "INSTRUMENT_RUN_CHAIN": "change",
                 "INSTRUMENT_RUN_WALK_ID": "walk-1", "INSTRUMENT_RUN_ROLE": "kensaiapp-auditor",
                 "INSTRUMENT_RUN_AUDIT_TARGET": last}

    build(walk.files, git=walk.git, processes=walk.processes, notifier=walk.notifier,
          lock=walk.lock, environ=inherited).advance(f"audit-{last}", "completed")

    assert walk.processes.launched[-1] == [SKILL_LAUNCHER, "tobiishi-seal", PROJECT, KEY]
    seal_env = walk.processes.calls[-1]["env"]
    assert seal_env["INSTRUMENT_RUN_ROLE"] == "pm"
    assert "INSTRUMENT_RUN_AUDIT_TARGET" not in seal_env


def test_the_pending_run_is_on_disk_before_its_launcher_runs():
    """A crash between the save and the launch leaves a file the next call can act on; the
    reverse order leaves a run nobody is waiting for."""
    files = FakeFiles(fresh_change())
    seen = []
    processes = FakeProcesses(on_run=lambda argv: seen.append(saved(files)["pending"]))

    start(build(files, processes=processes))

    assert seen == [{"specs": {"step": "specs", "audited": None,
                               "identity": identity_file("specs"), "checkout_before": []}}]


def test_the_shim_detaches_the_engine_so_the_hooks_timeout_cannot_cut_a_fan_out_short():
    """`watch_agent.py` runs the hook under `timeout=60` with its output captured. After
    code-integrity one advance launches four audits, so the engine must outlive that bound —
    and its output must not ride the captured pipe, or `subprocess.run` waits on it anyway."""
    files = FakeFiles(fresh_change())

    start(build(files))

    shim = f"{LOGS}/chain-change-{PROJECT}-specs.sh"
    text = files.files[shim]
    assert shim in files.executable
    assert f"nohup /pinned/locked_python.sh {ENGINE} --advance {STATE} specs \"$1\"" in text
    assert "</dev/null" in text
    assert f">>{LOGS}/chain-change-{PROJECT}.log 2>&1 &" in text


def test_the_development_shim_is_the_owners_rendering():
    files = FakeFiles(fresh_change())

    start(build(files))

    assert files.files[f"{LOGS}/chain-change-{PROJECT}-specs.sh"] == completion_shim.shim_text(
        ENGINE, ("--advance", STATE, "specs"), f"{LOGS}/chain-change-{PROJECT}.log")


def test_the_development_shim_preserves_its_pre_extraction_bytes():
    files = FakeFiles(fresh_change())

    start(build(files))

    assert files.files[f"{LOGS}/chain-change-{PROJECT}-specs.sh"] == (
        "#!/usr/bin/env bash\n"
        "set -euo pipefail\n"
        f'nohup /pinned/locked_python.sh {ENGINE} --advance {STATE} specs "$1" </dev/null '
        f">>{LOGS}/chain-change-{PROJECT}.log 2>&1 &\n"
    )


def test_the_walk_records_the_key_the_product_docs_and_the_walk_id():
    files = FakeFiles(fresh_change())

    start(build(files))

    state = saved(files)
    assert state["key"] == KEY
    assert state["product_docs"] == f"{PRODUCT}/docs"
    assert state["walk_id"] == "walk-1"
    assert state["ended"] is None


def test_starting_announces_the_change_and_the_step_it_enters_at_once():
    notifier = FakeNotifier()

    start(build(FakeFiles(fresh_change()), notifier=notifier))

    assert len(notifier.messages) == 1
    assert KEY in notifier.messages[0] and "specs" in notifier.messages[0]


def test_starting_marks_the_walk_in_the_chain_log():
    """The shims append every later advance to the same log, and one project's walks follow each
    other there — so without this line one walk's last advance reads as the next walk's first."""
    log = FakeWalkLog()

    start(build(FakeFiles(fresh_change()), log=log), started_at="2026-09-17T08:10:38+00:00")

    assert log.lines == [(f"{LOGS}/chain-change-{PROJECT}.log",
                          f"chain_development: started walk=walk-1 change={KEY} entry=specs "
                          f"at=2026-09-17T08:10:38+00:00")]


def test_the_start_line_names_the_step_the_walk_enters_at():
    files, git = _through("plan")
    log = FakeWalkLog()

    start(build(FakeFiles(files), git=git, log=log))

    assert " entry=implementation " in log.lines[0][1]


def test_a_refused_start_writes_nothing_to_the_chain_log():
    files = FakeFiles(fresh_change())
    start(build(files))
    log = FakeWalkLog()

    with pytest.raises(cd.ChainAlreadyWalking):
        start(build(files, log=log))

    assert log.lines == []


def test_the_walk_log_appends_a_line_and_keeps_what_was_there(tmp_path):
    path = tmp_path / "logs" / "chain.log"

    cd.WalkLog().append(str(path), "one")
    cd.WalkLog().append(str(path), "two")

    assert path.read_text() == "one\ntwo\n"


def test_starting_holds_the_state_lock():
    lock = FakeLock()

    start(build(FakeFiles(fresh_change()), lock=lock))

    assert lock.holds == [STATE]


def test_a_launcher_that_exits_non_zero_stops_the_walk_with_one_message():
    files = FakeFiles(fresh_change())
    notifier = FakeNotifier()

    start(build(files, processes=FakeProcesses(codes=[3]), notifier=notifier))

    state = saved(files)
    assert state["ended"] == "halted"
    assert "launcher exited 3" in state["ended_reason"]
    assert state["pending"] == {}
    assert len(notifier.messages) == 2
    assert "stopped at specs" in notifier.messages[1]


def test_a_live_walk_on_the_same_project_is_never_overwritten():
    files = FakeFiles(fresh_change())
    start(build(files))
    processes = FakeProcesses()

    with pytest.raises(cd.ChainAlreadyWalking):
        start(build(files, processes=processes))
    assert processes.launched == []


def test_an_ended_walk_does_not_block_a_new_one():
    files = FakeFiles(fresh_change())
    start(build(files, processes=FakeProcesses(codes=[1])))
    processes = FakeProcesses()

    start(build(files, processes=processes))

    assert processes.launched == [[SKILL_LAUNCHER, "development-specs", PROJECT]]


def test_no_active_change_refuses_before_writing_or_launching_anything():
    files = FakeFiles()
    processes = FakeProcesses()

    with pytest.raises(cd.ChainRefused):
        start(build(files, processes=processes))
    assert processes.launched == []
    assert STATE not in files.files


# --- the audit fan-out, entered at start ----------------------------------------------------


def test_after_code_integrity_all_four_audits_launch_one_per_producer_step():
    files, git = _through("security")
    processes = FakeProcesses()
    engine_files = FakeFiles(files)

    start(build(engine_files, git=git, processes=processes))

    assert processes.launched == [
        [SKILL_LAUNCHER, "development-audit", PROJECT, KEY, skill] for skill in PRODUCERS]
    assert set(saved(engine_files)["pending"]) == {f"audit-{skill}" for skill in PRODUCERS}


def test_an_audit_launcher_failing_is_recorded_and_never_halts():
    files, git = _through("security")
    engine_files = FakeFiles(files)

    start(build(engine_files, git=git, processes=FakeProcesses(codes=[0, 5, 0, 0])))

    state = saved(engine_files)
    assert state["ended"] is None
    assert len(state["pending"]) == 3
    assert state["audits"]["development-design"] == "launcher exited 5"


def test_when_every_audit_launcher_fails_the_seal_still_starts():
    files, git = _through("security")
    processes = FakeProcesses(codes=[1, 1, 1, 1, 0])

    start(build(FakeFiles(files), git=git, processes=processes))

    assert processes.launched[-1] == [SKILL_LAUNCHER, "tobiishi-seal", PROJECT, KEY]


# --- describing a start without making one ------------------------------------------------------
#
# What `--dry-run` asks. The answer is only worth having if it is the answer `start` would act on,
# so both read one set of checks — and a describe that wrote, launched, locked or spoke would be a
# start by another name.


def describe(engine):
    return engine.describe(instance_root=INSTANCE, project=PROJECT)


@pytest.mark.parametrize("landed_through, entry", [
    (None, "specs"),
    ("specs", "spec-review"),
    ("spec-fold", "design"),
    ("plan", "implementation"),
    ("code-integrity", "security"),
    ("security", "audit"),
    ("audit", "seal"),
])
def test_describe_names_the_change_and_the_step_a_start_would_enter_at(landed_through, entry):
    files, git = _through(landed_through)

    plan = describe(build(FakeFiles(files), git=git))

    assert plan.key == KEY
    assert plan.entry == entry


@pytest.mark.parametrize("landed_through", [None, "plan", "code-integrity", "audit"])
def test_describe_and_start_agree_on_where_the_walk_enters(landed_through):
    files, git = _through(landed_through)
    processes = FakeProcesses()

    planned = describe(build(FakeFiles(files), git=git))
    start(build(FakeFiles(files), git=git, processes=processes))

    entered = next(entry for entry in cd.CHANGE_STEPS if entry.skill == processes.launched[0][1])
    assert entered.id == planned.entry


def test_describe_refuses_when_there_is_no_active_change():
    with pytest.raises(cd.ChainRefused, match="no active change"):
        describe(build(FakeFiles()))


def test_describe_refuses_two_active_changes():
    files = FakeFiles({f"{TOBIISHI}/{KEY}/change_request.md": "one",
                       f"{TOBIISHI}/2026-09-16_other/change_request.md": "two"})

    with pytest.raises(cd.ChainRefused, match="more than one active change"):
        describe(build(files))


def test_describe_refuses_a_change_that_is_already_sealed():
    files, git = _through("audit")
    files[f"{TOBIISHI}/trail/{KEY}/change_request.md"] = "sealed"

    with pytest.raises(cd.ChainRefused, match="already sealed"):
        describe(build(FakeFiles(files), git=git))


def test_describe_refuses_while_a_walk_is_live_and_so_does_start():
    files = FakeFiles(fresh_change())
    start(build(files))

    with pytest.raises(cd.ChainAlreadyWalking):
        describe(build(files))
    with pytest.raises(cd.ChainAlreadyWalking):
        start(build(files))


def test_describe_writes_launches_locks_and_says_nothing():
    files = FakeFiles(fresh_change())
    before = dict(files.files)
    processes, notifier, lock, log = FakeProcesses(), FakeNotifier(), FakeLock(), FakeWalkLog()

    describe(build(files, processes=processes, notifier=notifier, lock=lock, log=log))

    assert files.files == before
    assert log.lines == []
    assert files.executable == set()
    assert processes.calls == []
    assert notifier.messages == []
    assert lock.holds == []


# --- advancing on a run's end -------------------------------------------------------------------


def land(files: FakeFiles, git: FakeGit, step_id: str, audited: str | None = None,
         reviewed: bool = True) -> None:
    """Put on the disk exactly what that step leaves when it succeeds. A landed `specs` is, by
    default, a spec already reviewed: the committed review that found nothing is there too, so
    the walk passes the review and the fold with no launch and the test's subject lies past them.
    `reviewed=False` leaves the spec alone, owing its review."""
    artifacts = {"specs": "change_spec.md", "design": "change_design.md",
                 "plan": "tl_instruction.md", "content": "change_text.md",
                 "code-integrity": "code-integrity-report.md",
                 "security": "security-report.md"}
    if step_id in artifacts:
        content = {"code-integrity": PASSING_REPORT, "security": PASSING_SECURITY_REPORT,
                   "design": NO_TEXT_DESIGN}.get(step_id, "x")
        files.write_text(f"{BRANCH_CHANGE}/{artifacts[step_id]}", content)
        if step_id == "specs" and reviewed:
            _commit_a_review_that_found_none(files, git)
    elif step_id == "spec-review":
        _commit_a_review_that_found_none(files, git)
    elif step_id == "spec-fold":
        pass  # a review that found none leaves nothing to fold: the step has landed already
    elif step_id == "implementation":
        git.commits.setdefault(KEY, []).append(MARKER)
        git.bodies[MARKER[0]] = MARKER_BODY
    elif step_id == "changelog":
        git.paths.setdefault(KEY, set()).add(CHANGELOG_REPORT_PATH)
    elif step_id == "audit":
        git.paths.setdefault(f"{KEY}__audit-{audited}", set()).add(
            f"{CHANGE_REL}/flow_findings/{audited}.md")
    elif step_id == "seal":
        files.write_text(f"{TOBIISHI}/trail/{KEY}/change_request.md", "sealed")


class Walk:
    """One engine over one scripted disk, started at whatever step the disk says."""

    # The table the engine walks; `None` is the change table. A class default, because
    # some walks are assembled without `__init__`.
    steps = None
    # The provider file's port; `None` is a fresh copy of the delivered file.
    provider_port = None
    # The process port every engine of this walk is handed; `None` is a fresh one per engine.
    table = None
    # The product checkout's port every engine of this walk reads; `None` is a checkout that never
    # changes.
    checkout = None
    # The environment check's port every engine of this walk asks; `None` is one that resolves.
    environment_check = None
    # The environment every engine of this walk inherits; `None` is the file's own minimal one.
    environ = None
    # The throwaway Behave every engine of this walk is handed; `None` is a fresh one per engine.
    behave = None
    # What the path tool refuses with when a test sets it; `None` answers the fixed `qa_places()`.
    places_error: Exception | None = None

    def __init__(self, through: str | None = None, codes=None, product_path: str = PRODUCT,
                 steps=None, provider_port=None, table=None, checkout=None,
                 environment_check=None, environ=None, before_start=None, **start_arguments):
        disk, git = _through(through)
        self.files = FakeFiles(disk)
        self.git = git
        self.processes = FakeProcesses(codes=codes)
        self.notifier = FakeNotifier()
        self.lock = FakeLock()
        self.steps = steps
        self.table = table or FakeProcessTable()
        self.checkout = checkout or FakeCheckout()
        self.environment_check = environment_check or FakeEnvironmentCheck()
        self.environ = environ
        self.behave = FakeBehave()
        # The provider file every engine of this walk reads; a test edits its `text` mid-walk.
        self.provider_port = provider_port or ProviderText()
        if before_start is not None:
            before_start(self)
        start(self.engine(), product_path=product_path, **start_arguments)

    def engine(self):
        return build(self.files, git=self.git, processes=self.processes, notifier=self.notifier,
                     lock=self.lock, steps=self.steps, provider_port=self.provider_port,
                     process_table=self.table, checkout=self.checkout,
                     environment_check=self.environment_check, environ=self.environ,
                     behave=self.behave, places=self._places, worktrees=self.worktrees,
                     whole_suite=self.whole_suite)

    def _places(self, change):
        """The path tool's answer, counted: a walk whose card does not say `behave` asks none."""
        self.__dict__.setdefault("places_asked", []).append(change.key)
        if self.places_error is not None:
            raise self.places_error
        return qa_places()

    @property
    def worktrees(self) -> FakeWorktrees:
        """The change worktree port every engine of this walk is handed, one per walk — made on
        first use, because some walks are assembled without `__init__`."""
        return self.__dict__.setdefault("_worktrees", FakeWorktrees())

    @property
    def whole_suite(self):
        """The whole-suite port every engine of this walk is handed, one per walk — made on first
        use, as the worktree port is."""
        if "_whole_suite" not in self.__dict__:
            self.__dict__["_whole_suite"] = fake_whole_suite()
        return self.__dict__["_whole_suite"]

    @property
    def places_calls(self) -> list[str]:
        return self.__dict__.get("places_asked", [])

    def advance(self, run: str, outcome: str = "completed"):
        return self.engine().advance(run, outcome)

    @property
    def state(self) -> dict:
        return saved(self.files)

    @property
    def skills_launched(self) -> list[str]:
        return [argv[1] for argv in self.processes.launched]


def test_a_landed_artifact_launches_the_next_step_with_the_key():
    walk = Walk()
    land(walk.files, walk.git, "specs", reviewed=False)

    result = walk.advance("specs")

    assert result.acted is True
    assert walk.processes.launched[-1] == [SKILL_LAUNCHER, "change-blind-review", PROJECT, KEY]
    assert walk.state["pending"] == {"spec-review": {
        "step": "spec-review", "audited": None, "identity": identity_file("spec-review"),
        "checkout_before": []}}


def test_a_spec_that_owes_nothing_walks_on_to_the_design_with_the_key():
    walk = Walk()
    land(walk.files, walk.git, "specs")

    walk.advance("specs")

    assert walk.processes.launched[-1] == [SKILL_LAUNCHER, "development-design", PROJECT, KEY]
    assert walk.state["pending"] == {"design": {"step": "design", "audited": None,
                                                "identity": identity_file("design"),
                                                "checkout_before": []}}


def test_produced_nothing_is_read_as_a_finished_run_and_the_disk_decides():
    """The watcher says PRODUCED_NOTHING when the instance root's HEAD did not move — and every
    step commits inside `.worktrees/<key>`, so a step that did its whole job can read that way."""
    walk = Walk()
    land(walk.files, walk.git, "specs")

    walk.advance("specs", "produced_nothing")

    assert walk.skills_launched[-1] == "development-design"


@pytest.mark.parametrize("outcome", ["timeout", "vanished", "appear_error", "something-new"])
def test_a_run_that_did_not_finish_stops_the_walk_whatever_is_on_disk(outcome):
    walk = Walk()
    land(walk.files, walk.git, "specs")

    walk.advance("specs", outcome)

    assert walk.state["ended"] == "halted"
    assert f"the run ended {outcome}" in walk.state["ended_reason"]
    assert walk.skills_launched == ["development-specs"]


def test_a_finished_run_with_no_artifact_and_no_report_stops_naming_what_is_missing():
    walk = Walk()

    walk.advance("specs")

    assert walk.state["ended"] == "halted"
    assert "no change_spec.md" in walk.state["ended_reason"]


def test_a_finished_run_that_left_a_halt_report_stops_pointing_at_it():
    walk = Walk()
    report = f"{TOBIISHI}/{KEY}/halt_report.md"
    walk.files.write_text(report, "fdr-conflict")

    walk.advance("specs")

    assert walk.state["ended"] == "halted"
    assert report in walk.state["ended_reason"]
    assert report in walk.notifier.messages[-1]


def test_the_artifact_wins_over_a_halt_report_an_earlier_run_left_behind():
    """A pre-worktree halt report stays on main after the owner fixes the change and starts
    again; reading it first would stop every later walk at a step that has since succeeded."""
    walk = Walk()
    walk.files.write_text(f"{TOBIISHI}/{KEY}/halt_report.md", "an earlier halt")
    land(walk.files, walk.git, "specs")

    walk.advance("specs")

    assert walk.state["ended"] is None
    assert walk.skills_launched[-1] == "development-design"


CARD = f"{INSTANCE}/system/projects/{PROJECT}/project.md"
BRANCH_CARD = f"{WORKTREE}/system/projects/{PROJECT}/project.md"
_NO_SUITE_MARKER = ("Suite: none\n\nLanguage resolution:\n- none — no language on the card\n\n"
                    "Environment: none — no suite\n")


def test_a_marker_with_no_language_resolution_halts_the_walk():
    """CP-3: the marker's body declares `Suite: green` and carries no `Language resolution:`
    line — checked after the suite, so a green suite does not mask a missing language read."""
    walk = Walk(through="plan")
    land(walk.files, walk.git, "implementation")
    walk.git.bodies[MARKER[0]] = "Suite: green\n"

    walk.advance("implementation")

    assert "stopped at implementation: missing-language" in walk.state["ended_reason"]


# --- a relaunch refuses on a bad verdict it would walk past (skipped-step verdict reads) ------


def _bad_verdict_cases() -> list[tuple[object, str]]:
    """One mutator per CP-13/14/15 case, paired with the halt reason `describe`/`start` must
    name for it. Each mutates a world already landed through `audit`, so every later step's
    own evidence is on disk and only the named verdict is bad."""

    def missing_language(files, git):
        git.bodies[MARKER[0]] = "no declared line here\n"

    def integrity_stopped(files, git):
        files[f"{BRANCH_CHANGE}/code-integrity-report.md"] = "Integrity: stopped\n"

    def missing_integrity(files, git):
        files[f"{BRANCH_CHANGE}/code-integrity-report.md"] = "no such line here\n"

    return [
        (missing_language, "stopped at implementation: missing-language"),
        (integrity_stopped, "stopped at code-integrity: integrity-stopped"),
        (missing_integrity, "stopped at code-integrity: missing-integrity"),
    ]


_BAD_VERDICT_CASES = _bad_verdict_cases()
_BAD_VERDICT_IDS = ["missing-language", "integrity-stopped", "missing-integrity"]


def _bad_verdict_world(make_bad):
    """A world through `audit` with one verdict made bad by `make_bad`."""
    files, git = _through("audit")
    make_bad(files, git)
    return files, git


@pytest.mark.parametrize("make_bad, reason", _BAD_VERDICT_CASES, ids=_BAD_VERDICT_IDS)
def test_a_relaunch_refuses_on_a_bad_verdict_it_would_walk_past(make_bad, reason):
    """CP-13, CP-14: a world landed through `audit` — so every later step's evidence is on
    disk — with one verdict made bad. `start` refuses before writing, launching or messaging
    anything, and the file tree is exactly what it was before."""
    files, git = _bad_verdict_world(make_bad)
    disk = FakeFiles(files)
    before = dict(disk.files)
    processes, notifier = FakeProcesses(), FakeNotifier()

    with pytest.raises(cd.ChainRefused, match=reason):
        start(build(disk, git=git, processes=processes, notifier=notifier))

    assert disk.files == before
    assert processes.calls == []
    assert notifier.messages == []


def test_the_earliest_bad_verdict_is_the_one_a_refusal_names():
    """CP-15: both the marker and the report declare bad verdicts — the refusal names the
    earlier step in pipeline order, never the later one."""
    files, git = _through("audit")
    git.bodies[MARKER[0]] = "no declared line here\n"
    files[f"{BRANCH_CHANGE}/code-integrity-report.md"] = "Integrity: stopped\n"

    with pytest.raises(cd.ChainRefused,
                       match="stopped at implementation: missing-language") as excinfo:
        start(build(FakeFiles(files), git=git))

    assert "code-integrity" not in str(excinfo.value)


# Integrity review (development-code-integrity): the request's own scenario — "a walk relaunched
# on a branch that already carries a bad verdict should halt on it again" — where the walk really
# halted, so its state file is on disk and the next step's evidence is not: a red marker today
# enters at `code-integrity`, a stopped report at `audit` (change_request.md).
_HALTED_WALKS = [
    ("plan", "implementation", "no declared line here\n", "missing-language"),
    ("changelog", "code-integrity", "Integrity: stopped\n", "integrity-stopped"),
    ("changelog", "code-integrity", "no verdict here\n", "missing-integrity"),
]


@pytest.mark.parametrize("through, halted_at, declared, reason", _HALTED_WALKS,
                         ids=[case[3] for case in _HALTED_WALKS])
def test_a_walk_halted_on_a_bad_verdict_refuses_its_relaunch_and_keeps_its_state(
        through, halted_at, declared, reason):
    """CP-13, CP-14, Locked Answer Gap 1: the walk halts on the verdict at its step's end; the
    relaunch refuses with the same `stopped at <step>: <reason>`, launches nothing, sends
    nothing, and leaves the halted walk's own state file exactly as it was."""
    walk = Walk(through=through)
    land(walk.files, walk.git, halted_at)
    if halted_at == "implementation":
        walk.git.bodies[MARKER[0]] = declared
    else:
        walk.files.write_text(f"{BRANCH_CHANGE}/code-integrity-report.md", declared)
    walk.advance(halted_at)
    expected = f"stopped at {halted_at}: {reason}"
    assert walk.state["ended"] == "halted" and expected in walk.state["ended_reason"]
    state_before = walk.files.files[STATE]
    launched, messages = list(walk.processes.launched), list(walk.notifier.messages)

    with pytest.raises(cd.ChainRefused, match=expected):
        start(walk.engine())
    with pytest.raises(cd.ChainRefused, match=expected):
        describe(walk.engine())

    assert walk.files.files[STATE] == state_before
    assert walk.processes.launched == launched
    assert walk.notifier.messages == messages


def test_implementation_with_no_marker_stops_after_one_recovery_naming_the_marker():
    walk = Walk(through="plan")

    walk.advance("implementation")
    walk.advance("implementation-recovery")

    assert walk.state["ended"] == "halted"
    assert "closing marker" in walk.state["ended_reason"]


def test_a_second_delivery_of_the_same_end_does_nothing():
    walk = Walk()
    land(walk.files, walk.git, "specs")
    walk.advance("specs")

    result = walk.advance("specs")

    assert result.acted is False
    assert walk.skills_launched == ["development-specs", "development-design"]


def test_an_end_arriving_after_the_walk_ended_is_counted_and_ignored():
    walk = Walk()
    walk.advance("specs", "timeout")

    result = walk.advance("specs")

    assert result.acted is False
    assert walk.state["reentries"] == 1
    assert len(walk.notifier.messages) == 2


def test_advancing_holds_the_state_lock():
    walk = Walk()
    land(walk.files, walk.git, "specs")
    walk.lock.holds.clear()

    walk.advance("specs")

    assert walk.lock.holds == [STATE]


def test_code_integrity_landing_fans_out_the_four_audits():
    walk = Walk(through="changelog")
    land(walk.files, walk.git, "code-integrity")
    walk.advance("code-integrity")
    land(walk.files, walk.git, "security")

    walk.advance("security")

    assert walk.skills_launched[-4:] == ["development-audit"] * 4
    assert set(walk.state["pending"]) == {f"audit-{skill}" for skill in PRODUCERS}


def test_a_declared_stop_halts_the_walk_at_code_integrity():
    """CP-8: the report declares `Integrity: stopped` — the walk halts before the audits fan
    out."""
    walk = Walk(through="changelog")
    walk.files.write_text(f"{BRANCH_CHANGE}/code-integrity-report.md", "Integrity: stopped\n")

    walk.advance("code-integrity")

    assert "stopped at code-integrity: integrity-stopped" in walk.state["ended_reason"]
    assert "development-audit" not in walk.skills_launched
    assert "tobiishi-seal" not in walk.skills_launched


@pytest.mark.parametrize("body", [
    "no such line here\n",
    "Integrity:\n",
    "Integrity: Pass\n",
    "Integrity: passed\n",
])
def test_a_verdict_the_chain_cannot_read_halts_as_missing(body):
    """CP-9: a report with no `Integrity:` line, one whose line declares no value, and a value
    that is neither exactly `pass` nor `stopped` — every one of these was declared by nobody
    and halts the same way, never raising on the typo."""
    walk = Walk(through="changelog")
    walk.files.write_text(f"{BRANCH_CHANGE}/code-integrity-report.md", body)

    walk.advance("code-integrity")

    assert "stopped at code-integrity: missing-integrity" in walk.state["ended_reason"]
    assert "development-audit" not in walk.skills_launched


def test_the_first_integrity_line_is_the_declaration():
    """CP-11: the report's top line declares `Integrity: stopped`; a later line beginning
    `Integrity: pass` does not overrule it — the first declared line wins, the same rule the
    closing marker's own scan already applies."""
    walk = Walk(through="changelog")
    walk.files.write_text(f"{BRANCH_CHANGE}/code-integrity-report.md",
                          "Integrity: stopped\n\nnotes\nIntegrity: pass\n")

    walk.advance("code-integrity")

    assert "stopped at code-integrity: integrity-stopped" in walk.state["ended_reason"]


def test_a_later_quoted_stop_does_not_overrule_a_declared_pass():
    """CP-11, the other direction: the report declares `Integrity: pass` and later quotes an
    earlier run's `Integrity: stopped` — the quote is not the declaration, so the audits fan out.
    A reader that halts on any `stopped` line anywhere passes the case above and fails this one."""
    walk = Walk(through="changelog")
    walk.files.write_text(f"{BRANCH_CHANGE}/code-integrity-report.md",
                          f"{PASSING_REPORT}\nthe earlier run declared\nIntegrity: stopped\n")

    walk.advance("code-integrity")
    land(walk.files, walk.git, "security")
    walk.advance("security")

    assert walk.state["ended"] is None
    assert walk.skills_launched[-4:] == ["development-audit"] * 4


@pytest.mark.parametrize("body", [
    "**Integrity: pass**\n",
    "`Integrity: pass`\n",
    "*Integrity: pass*\n",
    "__Integrity: pass__\n",
], ids=["bold", "code", "italic", "underscores"])
def test_a_verdict_dressed_in_markdown_still_declares_itself(body):
    """A verdict the writer emphasised is still the verdict. The report is markdown and its
    author is a model writing prose, so `**Integrity: pass**` is the natural way to put a line
    that the skill itself only ever shows inside backticks — and it cost a real walk: a
    `walk`, 2026-09-17, whose green suite and passing report halted
    `missing-integrity`. The value is read past the wrapper, never the wrapper past the value."""
    walk = Walk(through="changelog")
    walk.files.write_text(f"{BRANCH_CHANGE}/code-integrity-report.md",
                          f"{body}\n{ENVIRONMENT_LINE}\n")

    walk.advance("code-integrity")
    land(walk.files, walk.git, "security")
    walk.advance("security")

    assert walk.state["ended"] is None
    assert walk.skills_launched[-4:] == ["development-audit"] * 4


def test_emphasis_does_not_turn_a_stop_into_a_pass():
    """The other direction of the rule above: reading past the wrapper reads the STOP too. A
    normaliser that dropped the line instead of undressing it would pass the case above by
    halting nothing and fail here by halting `missing-integrity` rather than on the stop."""
    walk = Walk(through="changelog")
    walk.files.write_text(f"{BRANCH_CHANGE}/code-integrity-report.md", "**Integrity: stopped**\n")

    walk.advance("code-integrity")

    assert "stopped at code-integrity: integrity-stopped" in walk.state["ended_reason"]
    assert "development-audit" not in walk.skills_launched


def test_a_dressed_marker_declares_its_suite_and_language_too():
    """One parser, two bodies — so the closing marker's own lines read past the same wrappers.
    The developer writes that body by hand and nothing stops them bolding it either."""
    walk = Walk(through="plan")
    land(walk.files, walk.git, "implementation")
    walk.git.bodies[MARKER[0]] = ("**Suite: green**\n\n**Language resolution:**\n- python\n\n"
                                  f"**{ENVIRONMENT_LINE}**\n")

    walk.advance("implementation")

    assert walk.state["ended"] is None
    assert walk.skills_launched[-1] == "changelog-line"


def test_a_labelled_language_heading_declares_the_language():
    """A close after pauses that carries each pause's record under its own label still declares
    the block — a satellite's close halted as missing-language on 2026-10-01 with both present."""
    walk = Walk(through="plan")
    land(walk.files, walk.git, "implementation")
    walk.git.bodies[MARKER[0]] = ("Suite: green\n\n"
                                  "Language resolution (tasks 1 to 3, from f6f9135):\n- python\n\n"
                                  "Language resolution (tasks 4 to 6, from 790cde6):\n- python\n"
                                  f"\n{ENVIRONMENT_LINE}\n")

    walk.advance("implementation")

    assert walk.state["ended"] is None
    assert walk.skills_launched[-1] == "changelog-line"


def test_a_language_mention_without_its_colon_is_not_the_declaration():
    """The label is the only thing allowed between the words and the colon, so a sentence in the
    notes that names the block still reads as no block."""
    walk = Walk(through="plan")
    land(walk.files, walk.git, "implementation")
    walk.git.bodies[MARKER[0]] = ("Suite: green\n\n"
                                  "Language resolution was carried from the pauses\n")

    walk.advance("implementation")

    assert "stopped at implementation: missing-language" in walk.state["ended_reason"]


def test_the_two_senior_engineer_reports_alone_declare_a_prefix():
    """The prefix lives on `Step`, set only on the code-integrity and security entries — not a
    branch on `step.id` inside `_settle`."""
    assert step("code-integrity").declared_prefix == cd._INTEGRITY_PREFIX
    assert step("security").declared_prefix == cd._SECURITY_PREFIX
    assert all(entry.declared_prefix == "" for entry in cd.CHANGE_STEPS
               if entry.id not in {"code-integrity", "security"})


def _skill_section(text: str, heading: str) -> str:
    """The text of the section headed `heading`, cut at the next `## ` heading — so a match
    anywhere else in the file does not count."""
    start = text.index(heading) + len(heading)
    rest = text[start:]
    end = rest.find("\n## ")
    return rest if end == -1 else rest[:end]


def test_the_integrity_skill_declares_the_verdict_the_chain_reads():
    """CP-12: the skill's § *Always write the `code-integrity-report`* carries the chain's own
    prefix with both verdict words, and its § *When to STOP* says a STOP still writes
    `Integrity: stopped` — each read within its own section, so the form has one owner and the
    two files cannot drift apart."""
    text = (_REPO / "skills" / "senior-engineer" / ".claude" / "skills" / "development-code-integrity" / "SKILL.md").read_text(
        encoding="utf-8")

    report_section = _skill_section(text, "## Always write the `code-integrity-report`")
    assert f"{cd._INTEGRITY_PREFIX} pass" in report_section
    assert f"{cd._INTEGRITY_PREFIX} stopped" in report_section

    stop_section = _skill_section(text, "## When to STOP")
    assert f"{cd._INTEGRITY_PREFIX} stopped" in stop_section


def test_the_seal_waits_until_every_audit_run_has_ended():
    walk = Walk(through="security")
    for skill in PRODUCERS[:3]:
        land(walk.files, walk.git, "audit", skill)
        walk.advance(f"audit-{skill}")

    assert "tobiishi-seal" not in walk.skills_launched

    land(walk.files, walk.git, "audit", PRODUCERS[3])
    walk.advance(f"audit-{PRODUCERS[3]}")

    assert walk.processes.launched[-1] == [SKILL_LAUNCHER, "tobiishi-seal", PROJECT, KEY]


def test_an_audit_that_failed_or_wrote_nothing_is_recorded_and_never_stops_the_walk():
    walk = Walk(through="security")
    land(walk.files, walk.git, "audit", "development-specs")
    walk.advance("audit-development-specs")
    walk.advance("audit-development-design")                 # ended, no findings file
    walk.advance("audit-development-plan", "timeout")
    land(walk.files, walk.git, "audit", "development-implementation")
    walk.advance("audit-development-implementation", "produced_nothing")

    assert walk.state["ended"] is None
    assert walk.state["audits"] == {
        "development-specs": "findings recorded",
        "development-design": "no findings file",
        "development-plan": "the run ended timeout",
        "development-implementation": "findings recorded",
    }
    assert walk.skills_launched[-1] == "tobiishi-seal"


def test_the_seal_landing_ends_the_walk_sealed():
    walk = Walk(through="audit")
    land(walk.files, walk.git, "seal")

    walk.advance("seal")

    assert walk.state["ended"] == "sealed"
    assert walk.state["pending"] == {}
    assert f"sealed {KEY}" in walk.notifier.messages[-1]


def test_a_seal_that_did_not_reach_the_trail_stops_the_walk():
    walk = Walk(through="audit")

    walk.advance("seal")

    assert walk.state["ended"] == "halted"
    assert f"trail/{KEY}" in walk.state["ended_reason"]


def test_a_whole_walk_runs_every_step_in_order_and_speaks_exactly_twice():
    """Start to sealed through the engine alone — the level `core/tools/test_chain.py`'s header
    names as the one its predecessor was missing."""
    walk = Walk()
    for step_id in ("specs", "design", "plan", "implementation", "changelog",
                    "code-integrity", "security"):
        land(walk.files, walk.git, step_id)
        walk.advance(step_id)
    for skill in PRODUCERS:
        land(walk.files, walk.git, "audit", skill)
        walk.advance(f"audit-{skill}")
    land(walk.files, walk.git, "seal")
    walk.advance("seal")

    assert walk.skills_launched == [
        "development-specs", "development-design", "development-plan",
        "development-implementation", "changelog-line", "development-code-integrity",
        "development-security", "development-audit", "development-audit", "development-audit",
        "development-audit", "tobiishi-seal"]
    assert walk.state["ended"] == "sealed"
    assert len(walk.notifier.messages) == 2
    assert f"sealed {KEY} (marker " in walk.notifier.messages[-1]


# --- the real ports, against a real repository and a real file --------------------------------


import json
import subprocess
import sys


def _git(repo: Path, *args: str) -> str:
    """No host hook and no host identity reaches the scratch repository."""
    return subprocess.run(
        ["git", "-C", str(repo), "-c", "core.hooksPath=/dev/null", "-c", "user.name=t",
         "-c", "user.email=t@example.invalid", *args],
        check=True, capture_output=True, text=True).stdout.strip()


@pytest.fixture
def repo(tmp_path):
    root = tmp_path / "instance"
    root.mkdir()
    _git(root, "init", "-q", "-b", "main")
    _git(root, "commit", "-q", "--allow-empty", "-m", "root")
    _git(root, "checkout", "-q", "-b", KEY)
    (root / "code.py").write_text("x = 1\n")
    _git(root, "add", "code.py")
    _git(root, "commit", "-q", "-m", "task 1 — green")
    _git(root, "commit", "-q", "--allow-empty", "-m", MARKER[1], "-m", MARKER_BODY)
    _git(root, "checkout", "-q", "main")
    return root


def test_the_real_git_lists_only_the_commits_the_branch_carries_past_main(repo):
    ahead = cd.Git().commits_ahead(str(repo), "main", KEY)

    assert [subject for _, subject in ahead] == [MARKER[1], "task 1 — green"]
    assert all(len(sha) == 40 for sha, _ in ahead)


class _CommitsAheadContract:
    """The git port's `commits_ahead`, stated once and run against the real adapter and against
    `FakeGit` (`testing_doctrine.md` § A fake is verified against its port's contract). The re-run
    of QA's step counts its red from a base the branch holds, the tip at the ask, so the fake was
    taught to end a range there; these are that behaviour's cases. Not collected itself: its name
    does not start with `Test`."""

    def port(self, repo: Path) -> tuple[object, str]:
        """The port, and the repository to ask it about."""
        raise NotImplementedError

    def test_main_gives_every_commit_the_branch_carries_newest_first(self, repo):
        git, where = self.port(repo)

        ahead = git.commits_ahead(where, "main", KEY)

        assert [subject for _sha, subject in ahead] == [MARKER[1], "task 1 — green"]

    def test_a_base_the_branch_holds_ends_the_range_after_it(self, repo):
        git, where = self.port(repo)
        newest, older = git.commits_ahead(where, "main", KEY)

        assert git.commits_ahead(where, older[0], KEY) == [newest]
        assert git.commits_ahead(where, newest[0], KEY) == []

    def test_a_base_that_names_no_commit_gives_nothing(self, repo):
        git, where = self.port(repo)

        assert git.commits_ahead(where, "0" * 40, KEY) == []


class TestTheRealGitKeepsTheCommitsAheadContract(_CommitsAheadContract):
    def port(self, repo: Path) -> tuple[object, str]:
        return cd.Git(), str(repo)


class TestFakeGitKeepsTheCommitsAheadContract(_CommitsAheadContract):
    def port(self, repo: Path) -> tuple[object, str]:
        branch = [("b" * 40, MARKER[1]), ("a" * 40, "task 1 — green")]
        return FakeGit(repos={str(repo): {KEY: branch}}), str(repo)


def test_the_real_reader_finds_an_external_products_landed_task_in_its_own_repo(tmp_path):
    """Two real repositories: the instance's `<key>` branch carries only pipeline commits, the
    product's carries the per-task commits. The failure resume reads the product's (D1)."""
    from chain import Files

    instance, product = tmp_path / "instance", tmp_path / "product"
    for root in (instance, product):
        root.mkdir()
        _git(root, "init", "-q", "-b", "main")
        _git(root, "commit", "-q", "--allow-empty", "-m", "root")
        _git(root, "branch", KEY)
    _git(instance, "commit", "-q", "--allow-empty", "-m", "plan: tl_instruction")
    _git(product, "checkout", "-q", KEY)
    for subject in ("developer: task 1 x — red", "developer: task 1 x — green",
                    "developer: task 2 y — red", "developer: task 2 y — green",
                    "developer: task 3 z — red"):
        _git(product, "commit", "-q", "--allow-empty", "-m", subject)
    _git(product, "checkout", "-q", "main")
    reader = cd.DiskReader(files=Files(), git=cd.Git())
    change = cd.ChangeLayout(str(instance), PROJECT, KEY)

    assert reader.resumable_task(change, str(product)) == 2
    assert reader.resumable_task(change, str(instance / "product")) is None


def test_the_real_git_answers_no_commits_for_a_branch_that_does_not_exist(repo):
    assert cd.Git().commits_ahead(str(repo), "main", "2026-01-01_never") == []


def test_the_real_git_reads_a_path_off_a_branch_without_checking_it_out(repo):
    git = cd.Git()

    assert git.branch_has_path(str(repo), KEY, "code.py")
    assert not git.branch_has_path(str(repo), "main", "code.py")
    assert not git.branch_has_path(str(repo), "2026-01-01_never", "code.py")


def test_the_real_git_reads_a_commit_body(repo):
    sha = _git(repo, "rev-parse", KEY)

    body = cd.Git().commit_body(str(repo), sha)
    assert body.splitlines()[0] == MARKER[1]
    assert "Suite: green" in body
    assert cd.Git().commit_body(str(repo), "0" * 40) == ""


def test_the_real_git_reads_a_commit_author_time(repo):
    """Author time, never committer time: a commit dated to 1_000_000_000 by `--date` keeps its
    committer time at now, so reading `%ct` instead would miss by decades."""
    _git(repo, "commit", "-q", "--allow-empty", "--date=@1000000000", "-m", "dated")
    dated = _git(repo, "rev-parse", "HEAD")

    assert isinstance(cd.Git().author_time(str(repo), _git(repo, "rev-parse", KEY)), int)
    assert cd.Git().author_time(str(repo), dated) == 1_000_000_000
    assert cd.Git().author_time(str(repo), "0" * 40) is None


def test_the_fake_git_reads_a_recorded_author_time_and_none_for_an_unrecorded_sha():
    git = FakeGit(times={"0cafe1": 100})

    assert git.author_time(INSTANCE, "0cafe1") == 100
    assert git.author_time(INSTANCE, "0ff1ce") is None


def test_the_real_disk_reader_reads_the_marker_off_a_real_branch(repo):
    """The real ports wired to the real reader — the marker found off a real branch the way the
    seal does, and its declared language read off its real body."""
    from chain import Files

    reader = cd.DiskReader(files=Files(), git=cd.Git())
    change = cd.ChangeLayout(str(repo), PROJECT, KEY)

    assert reader.is_done(change, step("implementation"))
    assert reader.language_resolved(change)


@pytest.mark.parametrize("verdict", ["pass", "stopped"])
def test_the_real_files_port_reads_the_declared_integrity_verdict(tmp_path, verdict):
    """`DiskReader` with the real `Files()` reads the declared verdict — a pass, and the STOP's
    own form the request asks to see read off disk — from a report written at
    `ChangeLayout(str(tmp_path), PROJECT, KEY).branch_change_folder`."""
    from chain import Files

    change = cd.ChangeLayout(str(tmp_path), PROJECT, KEY)
    report_path = os.path.join(change.branch_change_folder, "code-integrity-report.md")
    os.makedirs(os.path.dirname(report_path), exist_ok=True)
    Path(report_path).write_text(f"# Code integrity report\n\nIntegrity: {verdict}\n")

    reader = cd.DiskReader(files=Files(), git=cd.Git())

    assert reader.declared_verdict(change, step("code-integrity")) == verdict


def test_the_real_lock_is_exclusive_while_held(tmp_path):
    import fcntl

    state = tmp_path / "logs" / "state.json"
    with cd.FileLock().hold(str(state)):
        handle = os.open(f"{state}.lock", os.O_RDWR)
        try:
            with pytest.raises(BlockingIOError):
                fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
        finally:
            os.close(handle)

    handle = os.open(f"{state}.lock", os.O_RDWR)
    try:
        fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
    finally:
        os.close(handle)


# --- the command line ---------------------------------------------------------------------------


@pytest.fixture
def notifier_log(tmp_path):
    """A notifier that records its one argument, so a refusal reaching the owner is observable
    without any real channel being touched."""
    log = tmp_path / "notified.log"
    script = tmp_path / "notify.sh"
    script.write_text(f"#!/usr/bin/env bash\nprintf '%s\\n' \"$1\" >> {log}\n")
    script.chmod(0o755)
    return script, log


def test_start_and_advance_together_is_a_usage_error(capsys):
    assert cd.main(["--start", "/s", "--advance", "/s", "specs", "completed"]) == 2
    assert "mutually exclusive" in capsys.readouterr().err


def test_no_entry_point_at_all_is_a_usage_error_naming_all_three(capsys):
    assert cd.main([]) == 2
    err = capsys.readouterr().err
    assert "--start" in err and "--advance" in err and "--describe" in err


def test_start_names_every_required_flag_it_was_not_given(capsys):
    assert cd.main(["--start", "/s", "--project", PROJECT]) == 2
    err = capsys.readouterr().err
    for flag in ("--instance-root", "--product-path", "--core-dir", "--shim-dir"):
        assert flag in err


def test_start_with_no_active_change_refuses_to_stderr_and_the_owner(tmp_path, capsys,
                                                                     notifier_log):
    script, log = notifier_log
    instance = tmp_path / "instance"
    (instance / "system" / "projects" / PROJECT / "journey" / "tobiishi").mkdir(parents=True)
    state = instance / "system" / "logs" / "state.json"

    code = cd.main(["--start", str(state), "--instance-root", str(instance),
                    "--product-path", str(tmp_path / "product"), "--project", PROJECT,
                    "--core-dir", str(tmp_path / "core"), "--shim-dir", str(state.parent),
                    "--notifier", str(script)])

    assert code == 3
    err = capsys.readouterr().err
    assert "no active change" in err and "Traceback" not in err
    assert "no active change" in log.read_text()
    assert not state.exists()


def test_advance_with_no_state_file_refuses_without_a_traceback(tmp_path, capsys):
    code = cd.main(["--advance", str(tmp_path / "missing.json"), "specs", "completed"])

    assert code == 3
    err = capsys.readouterr().err
    assert "no change chain state" in err and "Traceback" not in err


def _state_file(tmp_path, **overrides) -> Path:
    instance = tmp_path / "instance"
    instance.mkdir(exist_ok=True)
    state = cd.WalkState(instance_root=str(instance), product_path=str(tmp_path / "product"),
                         project=PROJECT, core_dir=str(tmp_path / "core"),
                         shim_dir=str(tmp_path / "logs"), engine_path="/pinned", key=KEY,
                         walk_id="walk-1", product_docs=str(tmp_path / "product" / "docs"))
    for name, value in overrides.items():
        setattr(state, name, value)
    path = tmp_path / "logs" / "state.json"
    path.parent.mkdir(exist_ok=True)
    path.write_text(json.dumps(state.to_json()))
    return path


def test_advance_on_an_ended_walk_is_counted_through_the_real_composition(tmp_path, capsys):
    path = _state_file(tmp_path, ended="halted")

    assert cd.main(["--advance", str(path), "specs", "completed"]) == 0

    assert json.loads(path.read_text())["reentries"] == 1


def test_advance_on_a_run_that_timed_out_halts_through_the_real_composition(tmp_path,
                                                                          notifier_log):
    """Every real port wired by `build_chain`, on a path that launches nothing."""
    script, log = notifier_log
    path = _state_file(tmp_path, notifier=str(script),
                       pending={"specs": {"step": "specs", "audited": None}})

    assert cd.main(["--advance", str(path), "specs", "timeout"]) == 0

    state = json.loads(path.read_text())
    assert state["ended"] == "halted"
    assert "stopped at specs: the run ended timeout" in log.read_text()


# --- --describe: what the launcher's dry run asks ----------------------------------------------


def _with_a_provider_file(instance: Path) -> Path:
    """`instance` holding its own `.providers.toml` — the delivered text, unless a case already
    wrote its own. An unforced walk reads it at the instance root and nowhere else (CP-483)."""
    instance.mkdir(parents=True, exist_ok=True)
    if not (instance / ".providers.toml").exists():
        (instance / ".providers.toml").write_text(DELIVERED_TEXT, encoding="utf-8")
    return instance


def _instance_with_one_change(tmp_path) -> Path:
    instance = tmp_path / "instance"
    change = instance / "system" / "projects" / PROJECT / "journey" / "tobiishi" / KEY
    change.mkdir(parents=True)
    (change / "change_request.md").write_text("req\n")
    return _with_a_provider_file(instance)


@pytest.mark.parametrize("other", [["--start", "/s"], ["--advance", "/s", "specs", "completed"]])
def test_describe_with_another_entry_point_is_a_usage_error(other, capsys):
    assert cd.main(["--describe", "/s", *other]) == 2
    assert "mutually exclusive" in capsys.readouterr().err


def test_describe_names_every_required_flag_it_was_not_given(capsys):
    assert cd.main(["--describe", "/s"]) == 2
    err = capsys.readouterr().err
    assert "--instance-root" in err and "--project" in err


def test_describe_prints_the_change_and_the_entry_step_and_writes_no_state(tmp_path, capsys):
    instance = _instance_with_one_change(tmp_path)
    state = instance / "system" / "logs" / "chain-change-state.json"

    code = cd.main(["--describe", str(state), "--instance-root", str(instance),
                    "--project", PROJECT])

    assert code == 0
    assert capsys.readouterr().out.splitlines()[:2] == [f"key={KEY}", "entry=specs"]
    assert not state.exists()
    assert not (instance / "system" / "logs").exists()


def test_describe_with_no_active_change_refuses_to_stderr_without_a_traceback(tmp_path, capsys):
    instance = tmp_path / "instance"
    (instance / "system" / "projects" / PROJECT / "journey" / "tobiishi").mkdir(parents=True)

    code = cd.main(["--describe", str(tmp_path / "state.json"), "--instance-root", str(instance),
                    "--project", PROJECT])

    assert code == 3
    captured = capsys.readouterr()
    assert "no active change" in captured.err and "Traceback" not in captured.err
    assert captured.out == ""


def test_describe_refusing_a_live_walk_never_messages_the_owner(tmp_path, capsys, notifier_log):
    """The state names a notifier, as a real walk's does; `--start` and `--advance` would send a
    refusal to it. A dry run is the owner asking a question, so the answer goes to their terminal
    and nowhere else."""
    script, log = notifier_log
    path = _state_file(tmp_path, notifier=str(script),
                       pending={"specs": {"step": "specs", "audited": None}})

    code = cd.main(["--describe", str(path), "--instance-root", str(tmp_path / "instance"),
                    "--project", PROJECT])

    assert code == 3
    assert "still walking" in capsys.readouterr().err
    assert not log.exists()


# --- development-code-integrity, 2026-09-15: tests derived from the plan and the contracts ------
#
# Each test below is written from the approved plan
# (`~/.claude/plans/plan-something-like-development-frolicking-crystal.md`) or from a contract the
# engine relies on, quoting the literal it checks — never from `chain_development.py`'s own paths.


def test_the_sealed_message_reads_the_way_the_plan_states_it():
    """Plan § Design, One terminal writer: `<instance> · <p> · change chain — sealed <key>`."""
    walk = Walk(through="audit")
    land(walk.files, walk.git, "seal")

    walk.advance("seal")

    assert walk.notifier.messages[-1].startswith(
        f"instance · {PROJECT} · change chain — sealed {KEY}")


def test_the_stopped_message_reads_the_way_the_plan_states_it():
    """Plan § Design, One terminal writer: the same headline, then
    `— stopped at <step>: <reason>`."""
    walk = Walk()

    walk.advance("specs", "timeout")

    assert walk.notifier.messages[-1].startswith(
        f"instance · {PROJECT} · change chain — stopped at specs: ")


def test_a_walk_that_halted_on_a_missing_artifact_is_re_entered_at_that_step():
    """Plan § Verification 4: the chain stops with one message naming the step, and a re-run of
    the launcher picks up from that step."""
    walk = Walk(through="spec-fold")
    walk.advance("design")                                      # the run ended, no change_design.md
    assert walk.state["ended"] == "halted"
    assert [message for message in walk.notifier.messages if "stopped at" in message] == [
        walk.notifier.messages[-1]]
    assert "stopped at design" in walk.notifier.messages[-1]

    start(walk.engine())

    assert walk.processes.launched[-1] == [SKILL_LAUNCHER, "development-design", PROJECT, KEY]
    assert walk.state["ended"] is None


def test_every_argv_the_engine_builds_is_accepted_by_the_real_skill_launcher(tmp_path):
    """Plan § Launching a step: `core/launchers/skill/launcher.sh <skill> <args> [--keep-awake]`.
    The engine's argv is run, dry, through the real launcher against this repository's real
    `launcher.md` files — so an argument count or shape a launcher.md does not declare is refused
    here, not on the first real walk."""
    walk = Walk()
    for step_id in ("specs", "design", "plan", "implementation", "changelog",
                    "code-integrity", "security"):
        land(walk.files, walk.git, step_id)
        walk.advance(step_id)
    for skill in PRODUCERS:
        land(walk.files, walk.git, "audit", skill)
        walk.advance(f"audit-{skill}")

    env = dict(os.environ)
    env["INSTRUMENT_RUN_ENDPOINT_FILE"] = str(tmp_path / "no-instrument-endpoint")
    env["HOME"] = str(tmp_path)
    env.pop("LAUNCH_SKILL_NOTIFIER", None)
    real_launcher = _REPO / "core" / "launchers" / "skill" / "launcher.sh"
    real_project = "example-product"
    instance = scratch_instance(tmp_path, real_project)
    assert len(walk.processes.launched) == 12
    for argv in walk.processes.launched:
        assert argv[0] == SKILL_LAUNCHER and argv[2] == PROJECT
        real = [str(real_launcher), argv[1], real_project, *argv[3:], "--keep-awake",
                "--provider", "claude", "--dry-run"]   # forced: this suite holds no instance file

        result = subprocess.run(real, cwd=str(instance), capture_output=True, text=True, env=env)

        assert result.returncode == 0, (argv, result.stderr)
        assert "DRY RUN" in result.stdout
        assert f"Argument:  <project> {real_project}" in result.stdout, argv
        if argv[1] != "development-specs":
            assert f"Argument:  <key> {KEY}" in result.stdout, argv
        if argv[1] == "development-audit":
            assert f"Argument:  <step> {argv[4]}" in result.stdout, argv


# The stub every real-port test below starts steps through: it records the launcher argv it was
# given, and — when `STUB_DESIGN_RELEASE` names a file — holds development-design until that file
# exists, or for `_STUB_HOLD_CAP` seconds at most, so a test can see whether the hook waited on it.
_STUB_HOLD_CAP = 30
_SKILL_LAUNCHER_STUB = """#!/usr/bin/env bash
printf '%s\\n' "$*" >> "$(dirname "$0")/calls.log"
if [ "$1" = development-design ] && [ -n "${STUB_DESIGN_RELEASE:-}" ]; then
  for _ in $(seq $((HOLD_CAP * 20))); do [ -e "$STUB_DESIGN_RELEASE" ] && break; sleep 0.05; done
fi
exit 0
""".replace("HOLD_CAP", str(_STUB_HOLD_CAP))

_REAL_ENGINE = str(Path(cd.__file__).resolve())


def _stub_core(root: Path) -> Path:
    launcher = root / "launchers" / "skill" / "launcher.sh"
    launcher.parent.mkdir(parents=True)
    launcher.write_text(_SKILL_LAUNCHER_STUB)
    launcher.chmod(0o755)
    return root


def _calls(core: Path) -> list[str]:
    log = core / "launchers" / "skill" / "calls.log"
    return log.read_text().splitlines() if log.exists() else []


def _wait_for(predicate, seconds: float = 20.0) -> bool:
    import time

    deadline = time.monotonic() + seconds
    while time.monotonic() < deadline:
        if predicate():
            return True
        time.sleep(0.1)
    return predicate()


def test_the_shim_fired_by_the_real_watcher_hook_returns_at_once_and_advances_the_walk(
        tmp_path, monkeypatch):
    """Plan § Launching a step: the shim is what `DETACH_WATCHER_ON_COMPLETE` names, and
    `watch_agent.py` `run_on_complete_hook` runs it as `[hook, outcome]` with output captured and
    `timeout=60`, from the watcher's own working directory. Driven here through that real function,
    from a different cwd, with spaces in every path: the hook returns while the next step's launcher
    is still running, and the detached engine still launches that step and writes its log."""
    import time

    import watch_agent

    instance = tmp_path / "an instance"
    core = _stub_core(tmp_path / "a core")
    logs = instance / "system" / "logs"
    state_path = logs / f"chain-change-{PROJECT}-state.json"
    request = instance / "system" / "projects" / PROJECT / "journey" / "tobiishi" / KEY
    request.mkdir(parents=True)
    (request / "change_request.md").write_text("req")
    _with_a_provider_file(instance)
    release = tmp_path / "release design"
    monkeypatch.setenv("STUB_DESIGN_RELEASE", str(release))

    chain = cd.build_chain(str(state_path), notifier_command="", engine_path=_REAL_ENGINE)
    chain.start(instance_root=str(instance), product_path=str(tmp_path / "product"),
                project=PROJECT, core_dir=str(core), shim_dir=str(logs))
    shim = logs / f"chain-change-{PROJECT}-specs.sh"
    assert os.access(shim, os.X_OK)

    # development-specs' contract: change_spec.md on the branch, in `<repo>/.worktrees/<key>`.
    spec = (instance / ".worktrees" / KEY / "system" / "projects" / PROJECT / "journey"
            / "tobiishi" / KEY)
    spec.mkdir(parents=True)
    # The spec is already folded against its review, so the walk passes the review and the fold
    # with no launch and the next launch is the design.
    review = _review_of("spec", "2")
    (spec / "spec-review.md").write_text(review)
    (spec / "change_spec.md").write_text(seed_route.mark_folded("spec fixed", review, found="spec"))
    elsewhere = tmp_path / "watcher cwd"
    elsewhere.mkdir()
    monkeypatch.chdir(elsewhere)

    began = time.monotonic()
    ran = watch_agent.run_on_complete_hook(str(shim), watch_agent.HookOutcome.COMPLETED,
                                           run=subprocess.run)
    elapsed = time.monotonic() - began

    # The design launcher is held until `release` exists, and nothing writes it before the hook
    # returns — so a hook that waited on the engine waits out the stub's whole cap. The bound is
    # that cap less a margin, not a guess at how fast a process starts: the first exec of a
    # freshly written script alone has measured over 3s under a full parallel suite.
    assert ran is True
    assert elapsed < _STUB_HOLD_CAP - 10, (
        f"the hook waited {elapsed:.1f}s on the engine it should have detached")
    release.write_text("")
    assert _wait_for(lambda: "launched design" in json.loads(state_path.read_text())["history"])
    assert any(line.startswith("development-design ") for line in _calls(core))
    assert (logs / f"chain-change-{PROJECT}.log").read_text().startswith(
        "chain_development: started walk=")


def test_four_audit_ends_arriving_together_release_exactly_one_seal(tmp_path):
    """Plan § Launching a step / `--advance`: the four audits run in parallel and the seal starts
    only once all four have stopped; the `flock` on `<state>.lock` is what makes that hold when
    four real engine processes wake at the same moment. Each end is then delivered a second time,
    which must launch nothing."""
    instance = _with_a_provider_file(tmp_path / "instance")
    core = _stub_core(tmp_path / "core")
    logs = tmp_path / "logs"
    state = cd.WalkState(instance_root=str(instance), product_path=str(instance),
                         project=PROJECT, core_dir=str(core), shim_dir=str(logs),
                         engine_path=_REAL_ENGINE, key=KEY, walk_id="walk-1",
                         product_docs=str(tmp_path / "product" / "docs"),
                         pending={f"audit-{skill}": {"step": "audit", "audited": skill}
                                  for skill in PRODUCERS})
    state_path = logs / "state.json"
    logs.mkdir()
    state_path.write_text(json.dumps(state.to_json()))
    # The close reads this card before the seal: a product with no suite.
    card = instance / "system" / "projects" / PROJECT / "project.md"
    card.parent.mkdir(parents=True)
    card.write_text(SUITELESS_CARD)
    # And it judges the change branch first, so there is one, with nothing on it to refuse.
    _git(instance, "init", "-q", "-b", "main")
    _git(instance, "add", "system")
    _git(instance, "commit", "-q", "-m", "root")
    _git(instance, "branch", KEY)

    def deliver_all():
        runs = [subprocess.Popen([sys.executable, _REAL_ENGINE, "--advance", str(state_path),
                                  f"audit-{skill}", "completed"],
                                 stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)
                for skill in PRODUCERS]
        return [(run.wait(timeout=60), run.stderr.read()) for run in runs]

    for code, err in deliver_all():
        assert code == 0, err

    saved_state = json.loads(state_path.read_text())
    assert set(saved_state["audits"]) == set(PRODUCERS)
    assert list(saved_state["pending"]) == ["seal"]
    assert [line for line in _calls(core) if line.startswith("tobiishi-seal ")] == [
        f"tobiishi-seal {PROJECT} {KEY}"]

    for code, err in deliver_all():
        assert code == 0, err
    assert len(_calls(core)) == 1


def test_a_whole_walk_reaches_sealed_against_a_real_repository_laid_down_by_the_contracts(
        tmp_path):
    """Plan § Facts, What each step leaves on disk — each step's evidence put on a real git
    repository with the commands and the literal paths its own skill states, never with the
    engine's `ChangeLayout`:
    - create_change_worktree.py: branch `<key>`, worktree `<repo>/.worktrees/<key>`;
    - development-specs § Outputs: `$WORKTREE/system/projects/<project>/journey/tobiishi/<key>/`;
    - development-implementation `prompts/closing_commit.md` § *The closing commit*: subject
      `developer: <key> — implementation complete`;
    - development-code-integrity: `code-integrity-report.md` in that same folder, declaring
      `Integrity: pass`;
    - development-security: `security-report.md` in that same folder, declaring
      `Security: clean`;
    - development-audit Step 0: branch `<key>__audit-<step>` cut from `<key>`, worktree
      `$REPO_ROOT/.worktrees/$AUDIT_BRANCH`, committing `flow_findings/<step>.md`;
    - tobiishi-seal Steps 1b-4: join each audit branch, `git mv` the folder to `trail/<key>`,
      `--no-ff` merge into `main`, remove the worktrees and branches.
    """
    repo = tmp_path / "instance"
    repo.mkdir()
    rel = f"system/projects/{PROJECT}/journey/tobiishi"
    _git(repo, "init", "-q", "-b", "main")
    (repo / rel / KEY).mkdir(parents=True)
    (repo / rel / KEY / "change_request.md").write_text("req\n")
    (repo / "system" / "projects" / PROJECT / "project.md").write_text(SUITELESS_CARD)
    _git(repo, "add", f"{rel}/{KEY}/change_request.md",
         f"system/projects/{PROJECT}/project.md")
    _git(repo, "commit", "-q", "-m", f"open: {KEY}")

    from chain import Files

    files = Files()
    processes = FakeProcesses()
    notifier = FakeNotifier()
    state_path = tmp_path / "logs" / "state.json"
    chain = cd.DevelopmentChain(quality=fake_quality(), branch_check=passing_branch,
        store=cd.StateStore(files, str(state_path)),
        reader=cd.DiskReader(files=files, git=cd.Git()),
        files=files, exact_files=cd.ExactFiles(), processes=processes, notifier=notifier,
        lock=cd.FileLock(), log=cd.WalkLog(), id_source=FakeIdSource(), environ={},
        engine_path=_REAL_ENGINE,
        steps=cd.CHANGE_STEPS, providers=provider_files(),
        process_table=FakeProcessTable(), checkout=product_checkout.Checkout(),
        environment_check=FakeEnvironmentCheck(), behave=FakeBehave(),
        whole_suite=fake_whole_suite(),
        qa_places=lambda change: qa_places(),
        qa_asks=cd.QaAskStore(files, str(tmp_path / "logs")),
        architect_asks=cd.ArchitectAskStore(files, str(tmp_path / "logs")),
        worktrees=FakeWorktrees())
    chain.start(instance_root=str(repo), product_path=str(repo / "product"), project=PROJECT,
                core_dir=CORE, shim_dir=str(tmp_path / "logs"))

    worktree = repo / ".worktrees" / KEY

    def commit_in(tree: Path, name: str, subject: str, folder: str = f"{rel}/{KEY}",
                 content: str | None = None) -> None:
        (tree / folder).mkdir(parents=True, exist_ok=True)
        (tree / folder / name).write_text(content if content is not None else f"{name}\n")
        _git(tree, "add", f"{folder}/{name}")
        _git(tree, "commit", "-q", "-m", subject)

    _git(repo, "worktree", "add", "-q", "-b", KEY, str(worktree))
    commit_in(worktree, "change_spec.md", f"po: {KEY} — change spec")
    chain.advance("specs", "produced_nothing")
    assert processes.launched[-1][1:] == ["change-blind-review", PROJECT, KEY]
    # change-blind-review: spec-review.md committed in the same folder, its digest the spec's and
    # its findings none, so the fold owes nothing and the walk passes it with no launch.
    commit_in(worktree, "spec-review.md", f"po: {KEY} — spec review",
              content=_review_of("change_spec.md\n"))
    chain.advance("spec-review", "completed")
    assert processes.launched[-1][1] == "development-design"
    commit_in(worktree, "change_design.md", f"architect: {KEY} — design",
              content=NO_TEXT_DESIGN)
    chain.advance("design", "completed")
    commit_in(worktree, "tl_instruction.md", f"tech lead: {KEY} — plan")
    chain.advance("plan", "completed")
    commit_in(worktree, "code.py", "task 1 — green", folder="product")
    _git(worktree, "commit", "-q", "--allow-empty", "-m",
         f"developer: {KEY} — implementation complete", "-m", MARKER_BODY)
    chain.advance("implementation", "completed")
    commit_in(worktree, "changelog-report.md", f"content editor: {KEY} — changelog")
    chain.advance("changelog", "completed")
    commit_in(worktree, "code-integrity-report.md", f"senior engineer: {KEY} — integrity",
             content=PASSING_REPORT)
    chain.advance("code-integrity", "completed")
    commit_in(worktree, "security-report.md", f"senior engineer: {KEY} — security",
              content=PASSING_SECURITY_REPORT)
    chain.advance("security", "completed")

    assert [argv[1:] for argv in processes.launched[-4:]] == [
        ["development-audit", PROJECT, KEY, skill] for skill in PRODUCERS]
    for skill in PRODUCERS:
        audit_branch = f"{KEY}__audit-{skill}"
        audit_tree = repo / ".worktrees" / audit_branch
        _git(repo, "worktree", "add", "-q", "-b", audit_branch, str(audit_tree), KEY)
        commit_in(audit_tree, f"{skill}.md", f"auditor: {KEY} — {skill}",
                  folder=f"{rel}/{KEY}/flow_findings")
        chain.advance(f"audit-{skill}", "completed")

    assert json.loads(state_path.read_text())["audits"] == {
        skill: "findings recorded" for skill in PRODUCERS}
    assert processes.launched[-1][1:] == ["tobiishi-seal", PROJECT, KEY]

    for skill in PRODUCERS:
        _git(worktree, "merge", "-q", "--no-ff", "-m", f"merge audit {skill}",
             f"{KEY}__audit-{skill}")
    (worktree / rel / "trail").mkdir()
    _git(worktree, "mv", f"{rel}/{KEY}", f"{rel}/trail/{KEY}")
    _git(worktree, "commit", "-q", "-m", f"seal: {KEY} — accepted, moved to trail/")
    _git(repo, "merge", "-q", "--no-ff", "-m", f"merge: {KEY} → main", KEY)
    _git(repo, "worktree", "remove", str(worktree))
    _git(repo, "branch", "-q", "-d", KEY)
    for skill in PRODUCERS:
        _git(repo, "worktree", "remove", str(repo / ".worktrees" / f"{KEY}__audit-{skill}"))
        _git(repo, "branch", "-q", "-d", f"{KEY}__audit-{skill}")
    chain.advance("seal", "completed")

    final = json.loads(state_path.read_text())
    assert final["ended"] == "sealed", final["ended_reason"]
    assert len(final["marker"]) == 40
    assert f"sealed {KEY}" in notifier.messages[-1]
    assert len(notifier.messages) == 2

    with pytest.raises(cd.ChainRefused, match="no active change"):
        chain.start(instance_root=str(repo), product_path=str(repo / "product"), project=PROJECT,
                    core_dir=CORE, shim_dir=str(tmp_path / "logs"))


# --- development-code-integrity, 2026-09-15: the dry run's describe, tested from its plan --------
#
# Each test below is written from the approved plan `plan-something-like-development-frolicking-
# crystal.md` § Design 1 and § Tests — "describe and start read one set of checks", "`describe`
# touches nothing", "It never builds a notifier and never sends", "A dry run has no reason to wait
# on a live walk's lock" — and not from the implementation.


def _answer(call):
    """`("ok", value)` or `("raised", exception type, message)`: every way a check can answer, so
    two callers can be compared on all of them at once."""
    try:
        return ("ok", call())
    except Exception as exc:
        return ("raised", type(exc).__name__, str(exc))


def _describe_and_start(disk: dict, git, state_text):
    """What `describe` answers, and what `start` does, on two identical copies of one world."""
    def world():
        files = dict(disk)
        if state_text is not None:
            files[STATE] = state_text
        return FakeFiles(files)

    described = _answer(lambda: describe(build(world(), git=git)).entry)
    processes = FakeProcesses()

    def started():
        start(build(world(), git=git, processes=processes))
        return next(entry.id for entry in cd.CHANGE_STEPS
                    if entry.skill == processes.launched[0][1])

    return described, _answer(started)


@pytest.mark.parametrize("state_text", [
    None,
    "",
    "{not json",
    "null",
    "[]",
    '["specs"]',
    '{"schema_version": 99}',
    '{"schema_version": 99, "key": "k", "pending": {"specs": {"step": "specs"}}}',
    '{"key": "k", "pending": {}}',
    '{"key": "k", "pending": null}',
    '{"key": "k", "ended": "halted", "pending": {"specs": {"step": "specs"}}}',
    '{"key": "k", "ended": "sealed", "pending": {}}',
    '{"key": "k", "ended": null, "pending": {"plan": {"step": "plan"}}}',
], ids=["missing", "empty", "unparseable", "json-null", "empty-list", "non-empty-list",
        "wrong-schema", "wrong-schema-pending", "pending-empty", "pending-null",
        "ended-with-pending", "sealed-ended", "live"])
def test_describe_and_start_answer_alike_on_every_shape_of_state_file(state_text):
    """Plan § Design 1: `start` calls `describe`, "so the dry run and the real start cannot drift
    apart". Whatever the state file holds — nothing, garbage, another schema, an ended walk, an
    empty `pending` — both refuse with the same exception and message, or both enter at the same
    step. (A shape that breaks one breaks the other identically; that is still agreement.)"""
    files, git = _through("plan")

    described, started = _describe_and_start(files, git, state_text)

    assert described == started


@pytest.mark.parametrize("landed_through", [
    None, "specs", "design", "plan", "implementation", "code-integrity", "security",
    "audit"])
def test_describe_and_start_agree_at_each_of_the_eight_entry_steps(landed_through):
    """Plan § Tests: "`describe` on each disk state returns the same entry as `start` launches".
    The implementer's agreement test covered four of the seven states."""
    files, git = _through(landed_through)

    described, started = _describe_and_start(files, git, None)

    assert described[0] == "ok"
    assert described == started


def _two_changes():
    return {f"{TOBIISHI}/{KEY}/change_request.md": "one",
            f"{TOBIISHI}/2026-09-16_other/change_request.md": "two"}, FakeGit()


def _sealed():
    """A world through `audit`, sealed, whose marker declares `Suite: red` — so a refusal that
    still reads `already sealed` proves the sealed check comes before any verdict is read."""
    files, git = _through("audit")
    files[f"{TOBIISHI}/trail/{KEY}/change_request.md"] = "sealed"
    git.bodies[MARKER[0]] = "Suite: red\n"
    return files, git


def test_a_newer_green_marker_over_an_older_red_one_lets_the_relaunch_enter():
    """CP-17: two closing markers on the branch, newest first — the order `commits_ahead`
    returns — the older declaring `Suite: red`, the newer `Suite: green` with a `Language
    resolution:` line. `marker_commit` already reads the first (newest) match, so `describe`
    and `start` both answer `seal` rather than reading the older, red one."""
    files, git = _through("audit")
    older = ("z9y8x7", f"developer: {KEY} — implementation complete")
    git.commits[KEY] = [MARKER, older]
    git.bodies[older[0]] = "Suite: red\n"
    # git.bodies[MARKER[0]] is already MARKER_BODY (green, language-resolved) from _through.

    described, started = _describe_and_start(files, git, None)

    assert described == ("ok", "seal")
    assert started == ("ok", "seal")


def test_a_sealed_change_refuses_as_sealed_whatever_its_verdicts():
    """CP-17: `_sealed()`'s marker declares `Suite: red`; `describe` and `start` both raise
    `ChainRefused` naming `already sealed`, and neither message reads `stopped at` — the sealed
    check refuses before any verdict is read, on both callers alike."""
    files, git = _sealed()

    described, started = _describe_and_start(files, git, None)

    for outcome in (described, started):
        assert outcome[0] == "raised"
        assert "already sealed" in outcome[2]
        assert "stopped at" not in outcome[2]


@pytest.mark.parametrize("world", [
    lambda: ({}, FakeGit()), _two_changes, _sealed,
    *[(lambda make_bad=make_bad: _bad_verdict_world(make_bad))
      for make_bad, _ in _BAD_VERDICT_CASES],
], ids=["no-active-change", "two-changes", "sealed", *_BAD_VERDICT_IDS])
def test_a_refusal_reads_word_for_word_the_same_from_describe_and_from_start(world):
    """Plan outcome: a dry run "fails with the same reason the real start would give" — the same
    reason, not a similar one. CP-16: `world` carries the five bad-verdict shapes too, each its
    own id."""
    files, git = world()

    described, started = _describe_and_start(files, git, None)

    assert described[0] == "raised"
    assert described == started


@pytest.mark.parametrize("given, missing, present", [
    (["--project", PROJECT], "--instance-root", "--project"),
    (["--instance-root", "/i"], "--project", "--instance-root"),
])
def test_describe_names_only_the_flag_it_was_not_given(given, missing, present, capsys):
    """Plan § Design 1: "A missing flag names itself and returns 2"."""
    assert cd.main(["--describe", "/s", *given]) == 2
    err = capsys.readouterr().err
    assert missing in err
    assert present not in err


def test_describe_that_crashes_sends_nothing_even_when_the_state_names_a_notifier(tmp_path,
                                                                                capsys,
                                                                                notifier_log):
    """Plan § Design 1: `--describe` "never builds a notifier and never sends" — so not on its
    crash path either, where `--start` and `--advance` both message the owner. A `pending` that
    cannot be sorted is a state shape the live-walk check cannot read."""
    script, log = notifier_log
    path = _state_file(tmp_path, notifier=str(script), pending=[1, "specs"])

    code = cd.main(["--describe", str(path), "--instance-root", str(tmp_path / "instance"),
                    "--project", PROJECT])

    assert code != 0
    captured = capsys.readouterr()
    assert captured.out == ""
    assert captured.err != ""
    assert not log.exists()


def test_a_notifier_handed_to_describe_is_never_invoked(tmp_path, capsys, notifier_log):
    """The CLI accepts `--notifier` beside any entry point. Handing one to `--describe` must not
    turn its refusal into a message: "It never builds a notifier and never sends"."""
    script, log = notifier_log
    instance = tmp_path / "instance"
    (instance / "system" / "projects" / PROJECT / "journey" / "tobiishi").mkdir(parents=True)

    code = cd.main(["--describe", str(tmp_path / "state.json"), "--instance-root", str(instance),
                    "--project", PROJECT, "--notifier", str(script)])

    assert code != 0
    assert "no active change" in capsys.readouterr().err
    assert not log.exists()


def test_describe_does_not_wait_on_a_lock_a_live_walk_holds(tmp_path):
    """Plan § Design 1: "A dry run has no reason to wait on a live walk's lock". The real `flock`
    is held here, in this process, while the real engine answers `--describe` in another; a
    describe that took the lock would hang until the timeout fails the test."""
    instance = _instance_with_one_change(tmp_path)
    state = instance / "system" / "logs" / "chain-change-state.json"
    engine = Path(cd.__file__).resolve()

    with cd.FileLock().hold(str(state)):
        result = subprocess.run(
            [sys.executable, str(engine), "--describe", str(state), "--instance-root",
             str(instance), "--project", PROJECT],
            capture_output=True, text=True, timeout=15)

    assert result.returncode == 0, result.stderr
    assert result.stdout.splitlines()[:2] == [f"key={KEY}", "entry=specs"]


# --- the walk chain: the key arrives mid-walk --------------------------------------------------
#
# `change` resolves the key at the start and every path hangs off it. A `walk`
# walk entering at `station` has no key to resolve — `tobiishi-open` is the step that makes one. So
# the walk starts keyless, and the key is read off the disk the moment that step lands.


STATION = f"{SHUKUBA}/2026-09-17_a-station.md"


def walk_build(files, **kwargs):
    return build(files, steps=cd.WALK_STEPS, **kwargs)


@pytest.mark.parametrize("files, key, entry", [
    ({}, "", "station"),
    ({STATION: "station"}, "", "open"),
    ({STATION: "station", **{f"{TOBIISHI}/{KEY}/change_request.md": "req"}}, KEY, "specs"),
])
def test_describe_names_no_key_until_the_change_step_has_landed(files, key, entry):
    plan = describe(walk_build(FakeFiles(files)))

    assert plan.key == key
    assert plan.entry == entry


def test_a_development_walk_still_refuses_when_no_change_is_open():
    """The key stays required for the table that does not open one — `change`'s
    refusal is what tells a caller to run tobiishi-open first, and it must survive this."""
    with pytest.raises(cd.ChainRefused, match="no active change"):
        describe(build(FakeFiles({STATION: "station"})))


def test_a_walk_launcher_walk_still_refuses_two_active_changes():
    """Keylessness is not permission to carry an ambiguous disk: the moment a change exists at
    all, discover_key decides, and it refuses more than one."""
    files = FakeFiles({STATION: "station",
                       f"{TOBIISHI}/{KEY}/change_request.md": "one",
                       f"{TOBIISHI}/2026-09-16_other/change_request.md": "two"})

    with pytest.raises(cd.ChainRefused, match="more than one active change"):
        describe(walk_build(files))


def test_a_keyless_start_launches_shukuba_open_with_only_the_project():
    files = FakeFiles()
    processes = FakeProcesses()

    start(walk_build(files, processes=processes))

    assert processes.launched == [[SKILL_LAUNCHER, "shukuba-open", PROJECT]]
    assert saved(files)["key"] == ""


# --- the route's three moves ahead of the station --------------------------------------------


def _route_walk(disk: dict) -> tuple[FakeFiles, FakeProcesses, FakeLock]:
    files, processes, lock = FakeFiles(dict(disk)), FakeProcesses(), FakeLock()
    start(walk_build(files, processes=processes, lock=lock))
    return files, processes, lock


def test_a_proposed_route_is_cut_then_reviewed_then_folded_before_the_station_opens():
    """The owner's call of 2026-11-19: the walk cuts the picked seed's route and reviews it blind
    before a station opens, and runs the fixing cut on its own when the review found something."""
    files, processes, lock = _route_walk({ROUTE_SEED: PROPOSED_SEED})
    assert processes.launched == [[SKILL_LAUNCHER, "stations-from-seed", PROJECT]]

    files.write_text(ROUTE_SEED, CUT_SEED)
    walk_build(files, processes=processes, lock=lock).advance("route", "completed")
    assert processes.launched[-1] == [SKILL_LAUNCHER, "stations-blind-review", PROJECT]

    files.write_text(ROUTE_REVIEW, REVIEW_WITH_FINDINGS)
    walk_build(files, processes=processes, lock=lock).advance("route-review", "completed")
    assert processes.launched[-1] == [SKILL_LAUNCHER, "stations-from-seed", PROJECT, ROUTE_REVIEW]

    files.write_text(ROUTE_SEED, FOLDED_SEED)
    walk_build(files, processes=processes, lock=lock).advance("route-fix", "completed")
    assert processes.launched[-1] == [SKILL_LAUNCHER, "shukuba-open", PROJECT]
    assert [call["env"]["INSTRUMENT_RUN_ROLE"] for call in processes.calls] == ["pm"] * 4


def test_a_review_with_no_findings_passes_the_fixing_cut_with_no_launch():
    files, processes, lock = _route_walk({ROUTE_SEED: CUT_SEED})
    files.write_text(ROUTE_REVIEW, REVIEW_WITH_NONE)

    walk_build(files, processes=processes, lock=lock).advance("route-review", "completed")

    assert [argv[1] for argv in processes.launched] == ["stations-blind-review", "shukuba-open"]
    assert "route-fix passed — **Findings:** none" in saved(files)["history"]


def test_a_cut_that_reads_a_standing_review_and_folds_it_passes_the_other_two():
    files, processes, lock = _route_walk(
        {ROUTE_SEED: PROPOSED_SEED, ROUTE_REVIEW: REVIEW_WITH_FINDINGS})
    files.write_text(ROUTE_SEED, FOLDED_SEED)

    walk_build(files, processes=processes, lock=lock).advance("route", "completed")

    assert [argv[1] for argv in processes.launched] == ["stations-from-seed", "shukuba-open"]
    history = saved(files)["history"]
    folded = f"**Route:** {cd.seed_route.route_line(FOLDED_SEED)}"
    assert f"route-review passed — {folded}" in history
    assert f"route-fix passed — {folded}" in history


@pytest.mark.parametrize("step_id, before, missing", [
    ("route", PROPOSED_SEED, "**Route:** mark for the route as it stands in the seed"),
    ("route-fix", CUT_SEED, "'review folded' mark naming the review on disk in the seed"),
])
def test_a_route_move_that_leaves_no_mark_halts_at_its_step(step_id, before, missing):
    disk = {ROUTE_SEED: before}
    if step_id == "route-fix":
        disk[ROUTE_REVIEW] = REVIEW_WITH_FINDINGS
    files, processes, lock = _route_walk(disk)

    walk_build(files, processes=processes, lock=lock).advance(step_id, "completed")

    state = saved(files)
    assert state["ended"] == "halted"
    assert state["ended_reason"].startswith(f"stopped at {step_id}: no {missing}")
    assert len(processes.launched) == 1


def test_a_review_with_no_findings_line_is_folded():
    """A review that does not say how many findings it raised is read as findings: folding one
    that found nothing costs a run, and skipping one that found something opens a refused route."""
    _, processes, _ = _route_walk({ROUTE_SEED: CUT_SEED, ROUTE_REVIEW: f"# Blind review\n{_DIGEST}"})

    assert processes.launched == [[SKILL_LAUNCHER, "stations-from-seed", PROJECT, ROUTE_REVIEW]]


def test_the_route_launch_names_the_project_alone_even_with_a_review_standing():
    """A review of another route stands on disk: the cut is the owed move, and the review is not
    handed to it, because the cut has no review to fold."""
    _, processes, _ = _route_walk({ROUTE_SEED: PROPOSED_SEED, ROUTE_REVIEW: REVIEW_WITH_FINDINGS})

    assert processes.launched[0] == [SKILL_LAUNCHER, "stations-from-seed", PROJECT]


def test_only_route_fix_hands_the_review():
    assert [entry.id for entry in cd.WALK_STEPS if entry.hands_review] == ["route-fix"]
    assert not any(entry.hands_review for entry in cd.CHANGE_STEPS)


def test_the_route_review_path_is_the_path_the_walk_reads():
    files = FakeFiles({ROUTE_SEED: CUT_SEED, ROUTE_REVIEW: REVIEW_WITH_FINDINGS})
    assert cd.DiskReader(files=files, git=FakeGit()).route_review_path(layout("")) == ROUTE_REVIEW

    two_seeds = FakeFiles({ROUTE_SEED: CUT_SEED, ROUTE_REVIEW: REVIEW_WITH_FINDINGS,
                           ROUTE_SEED.replace("a-picked-seed", "another-seed"): CUT_SEED})
    assert cd.DiskReader(files=two_seeds, git=FakeGit()).route_review_path(layout("")) is None

    no_review = FakeFiles({ROUTE_SEED: CUT_SEED})
    assert cd.DiskReader(files=no_review, git=FakeGit()).route_review_path(layout("")) is None


def _checked_reader(real: cd.DiskReader, **answers):
    """A checked mock of the reader, built from `DiskReader`'s class, that answers every reading by
    `real` except each one `answers` names, which it answers with the value given."""
    reader = create_autospec(cd.DiskReader, spec_set=True, instance=True)
    for name, member in vars(cd.DiskReader).items():
        if callable(member) and not name.startswith("__"):
            getattr(reader, name).side_effect = getattr(real, name)
    for name, value in answers.items():
        getattr(reader, name).side_effect = None
        getattr(reader, name).return_value = value
    return reader


def test_a_fold_launch_with_no_review_to_hand_halts_and_launches_nothing():
    """No walk built from disk alone reaches the fold's launch with no review, because the fold is
    owed only once a review was read: the review on disk owes the fold, and the reader is told to
    name no review when the launch asks for one."""
    files = FakeFiles({ROUTE_SEED: CUT_SEED, ROUTE_REVIEW: REVIEW_WITH_FINDINGS})
    processes = FakeProcesses()
    arguments = engine_arguments(files, processes=processes, steps=cd.WALK_STEPS)
    reader = _checked_reader(arguments["reader"], route_review_path=None)
    arguments["reader"] = reader

    start(cd.DevelopmentChain(**arguments))

    state = saved(files)
    assert state["ended"] == "halted"
    assert state["ended_reason"] == (
        "stopped at route-fix: no-review-to-hand — the walk cannot name the seed's blind review, "
        "so it starts no fold run. It reads that review for the single seed at the project's "
        "seedbed root.")
    assert call.route_review_path(layout("")) in reader.mock_calls
    assert processes.launched == []
    assert state["pending"] == {}
    assert not any(path.startswith(f"{LOGS}/") and path.endswith("-route-fix.sh")
                   for path in files.files)


@pytest.mark.parametrize("review", [STALE_REVIEW, "# Blind review\n**Findings:** none\n"],
                         ids=["another-routes-digest", "no-digest"])
def test_a_review_of_another_route_is_no_review_and_a_fresh_one_runs(review):
    """A review written before an un-pick and a re-cut describes a route that is gone: the walk
    reviews the route as it stands rather than folding, or passing, the old one."""
    _, processes, _ = _route_walk({ROUTE_SEED: CUT_SEED, ROUTE_REVIEW: review})

    assert processes.launched == [[SKILL_LAUNCHER, "stations-blind-review", PROJECT]]


def test_a_review_run_that_writes_no_review_halts_at_its_step():
    files, processes, lock = _route_walk({ROUTE_SEED: CUT_SEED})

    walk_build(files, processes=processes, lock=lock).advance("route-review", "completed")

    state = saved(files)
    assert state["ended"] == "halted"
    assert state["ended_reason"].startswith(
        "stopped at route-review: no review of the route as it stands under system/projects/")
    assert len(processes.launched) == 1


@pytest.mark.parametrize("disk, first", [
    ({ROUTE_SEED: PROPOSED_SEED.replace("- [ ] first", "- [x] zeroth — done\n- [ ] first")},
     "shukuba-open"),
    ({ROUTE_SEED: CUT_SEED.replace("- [ ] first", "- [x] zeroth — done\n- [ ] first"),
      ROUTE_REVIEW: REVIEW_WITH_NONE}, "shukuba-open"),
    ({ROUTE_SEED: PROPOSED_SEED, STATION: "station"}, "tobiishi-open"),
    ({ROUTE_SEED: PROPOSED_SEED, STATION: "station", f"{TOBIISHI}/{KEY}/change_request.md": "req"},
     "development-specs"),
    ({ROUTE_SEED: PROPOSED_SEED,
      ROUTE_SEED.replace("2026-11-19_a-picked-seed", "2026-11-19_another-seed"): PROPOSED_SEED},
     "shukuba-open"),
    ({ROUTE_SEED: PROPOSED_SEED,
      f"{SHUKUBA}/parked/2026-11-19_third.md": "*Item 3 on `tracker · nemawashi · "
                                               "2026-11-19_a-picked-seed`.*\n"},
     "shukuba-open"),
], ids=["walked-before-the-marks", "cut-reviewed-and-walked-a-station", "a-station-is-open",
        "a-change-is-open",
        "two-seeds-at-the-root", "a-station-of-the-seed-is-parked"])
def test_no_route_move_is_owed_on_a_walked_route_or_an_ambiguous_root(disk, first):
    _, processes, _ = _route_walk(disk)

    assert processes.launched[0][1] == first
    assert not {"stations-from-seed", "stations-blind-review"} & {
        argv[1] for argv in processes.launched}


def test_a_parked_station_of_another_seed_that_cites_this_one_is_not_this_seeds():
    """The walk and `shukuba-open` read a parked station one way, `seed_route.parked_of_seed`: a
    station of another seed that only mentions this one leaves this route owed its cut."""
    _, processes, _ = _route_walk({
        ROUTE_SEED: PROPOSED_SEED,
        f"{SHUKUBA}/parked/2026-11-19_other.md": ("*Item 1 on `tracker · nemawashi · 2026-11-01_x`.*"
                                                  "\n\nSee 2026-11-19_a-picked-seed.\n")})

    assert processes.launched == [[SKILL_LAUNCHER, "stations-from-seed", PROJECT]]


def test_the_change_step_landing_writes_the_key_and_hands_it_to_specs():
    """The one moment the key arrives. `development-specs` is launched without it — it finds the
    change itself — but every step after reads `state.key`, so it has to be on the state before
    the walk moves on."""
    files = FakeFiles({STATION: "station"})
    processes = FakeProcesses()
    lock = FakeLock()
    start(walk_build(files, processes=processes, lock=lock))
    files.write_text(f"{TOBIISHI}/{KEY}/change_request.md", "req")

    walk_build(files, processes=processes, lock=lock).advance("open", "completed")

    assert saved(files)["key"] == KEY
    assert processes.launched[-1] == [SKILL_LAUNCHER, "development-specs", PROJECT]


@pytest.mark.parametrize("step_id, skill, missing", [
    ("station", "shukuba-open", "a station at"),
    ("open", "tobiishi-open", "change_request.md under"),
])
def test_a_journey_step_that_leaves_nothing_halts_naming_what_it_owed(step_id, skill, missing):
    """The halt has to name what the owner should look for. Neither shape exists in the
    change table, so neither has a message yet."""
    files = FakeFiles({STATION: "station"} if step_id == "open" else {})
    notifier = FakeNotifier()
    lock = FakeLock()
    start(walk_build(files, lock=lock))

    walk_build(files, notifier=notifier, lock=lock).advance(step_id, "completed")

    state = saved(files)
    assert state["ended"] == "halted"
    assert missing in state["ended_reason"]
    assert f"stopped at {step_id}" in state["ended_reason"]


# --- a walk's own name -----------------------------------------------------------------------
#
# `development` was a module constant, so every walk wore it: the shim, the log, the telemetry tag
# and the owner's message. Two tables means two walks, and the owner reading a phone has to be able
# to tell which one stopped.


def test_a_walk_launcher_walk_names_itself_everywhere_a_development_walk_names_itself():
    files = FakeFiles()
    processes = FakeProcesses()
    notifier = FakeNotifier()

    start(walk_build(files, processes=processes, notifier=notifier))

    env = processes.calls[0]["env"]
    assert env["INSTRUMENT_RUN_CHAIN"] == "walk"
    assert env["DETACH_WATCHER_ON_COMPLETE"] == f"{LOGS}/chain-walk-{PROJECT}-station.sh"
    assert f">>{LOGS}/chain-walk-{PROJECT}.log 2>&1 &" in files.files[
        f"{LOGS}/chain-walk-{PROJECT}-station.sh"]
    assert notifier.messages[0].startswith(f"instance · {PROJECT} · walk chain started")


def test_a_development_walk_keeps_every_name_it_had():
    """The regression this task is most likely to cause: the sibling launcher's paths, telemetry
    and message are what its own suite and the owner's channel already read."""
    files = FakeFiles(fresh_change())
    processes = FakeProcesses()
    notifier = FakeNotifier()

    start(build(files, processes=processes, notifier=notifier))

    env = processes.calls[0]["env"]
    assert env["INSTRUMENT_RUN_CHAIN"] == "change"
    assert env["DETACH_WATCHER_ON_COMPLETE"] == f"{LOGS}/chain-change-{PROJECT}-specs.sh"
    assert notifier.messages[0].startswith(f"instance · {PROJECT} · change chain started")


def test_the_walks_name_is_on_the_state_so_a_fresh_advance_still_knows_it():
    """Every advance re-enters as a fresh process holding one run id and one outcome. A name the
    engine derived at start time and kept in memory would be gone by then."""
    files = FakeFiles()
    start(walk_build(files))

    assert saved(files)["chain_name"] == "walk"


# --- --steps: which of the two tables this walk is ---------------------------------------------
#
# The flag picks one of two literals the engine holds. It is not a spine handed in — a caller
# cannot reach into either table — and it defaults to `change`, so `change`'s own
# invocation is unchanged by any of this.


def test_build_chain_defaults_to_the_development_table():
    engine = cd.build_chain("/s", notifier_command="", engine_path="/e")

    assert engine.steps is cd.CHANGE_STEPS
    assert engine.chain_name == "change"


def test_build_chain_takes_the_change_table_and_its_name():
    engine = cd.build_chain("/s", notifier_command="", engine_path="/e", steps=cd.WALK_STEPS)

    assert engine.steps is cd.WALK_STEPS
    assert engine.chain_name == "walk"


def test_an_unknown_steps_value_is_a_usage_error_naming_both_tables(capsys):
    """Refused by the parser, like every other malformed argument here (`--advance`'s arity is
    the same shape) — exit 2, and the message names the two walks that exist."""
    with pytest.raises(SystemExit) as refused:
        cd.main(["--describe", "/s", "--instance-root", "/i", "--project", PROJECT,
                 "--steps", "journey"])

    assert refused.value.code == 2
    err = capsys.readouterr().err
    assert "change" in err and "walk" in err


def _instance_with_one_station(tmp_path) -> Path:
    instance = tmp_path / "instance"
    shukuba = instance / "system" / "projects" / PROJECT / "journey" / "shukuba"
    shukuba.mkdir(parents=True)
    (shukuba / "README.md").write_text("the stamped readme\n")
    (instance / "system" / "projects" / PROJECT / "journey" / "tobiishi").mkdir(parents=True)
    return _with_a_provider_file(instance)


def test_describe_over_the_change_table_names_an_empty_key_and_the_station_step(tmp_path, capsys):
    """A dry run before anything is open. The key line is still printed — a launcher parsing the
    output reads a field that is there and empty, never a field that vanished."""
    instance = _instance_with_one_station(tmp_path)

    code = cd.main(["--describe", str(tmp_path / "state.json"), "--instance-root", str(instance),
                    "--project", PROJECT, "--steps", "walk"])

    assert code == 0
    assert capsys.readouterr().out.splitlines()[:2] == ["key=", "entry=station"]


def test_describe_over_the_change_table_names_the_key_once_a_change_is_open(tmp_path, capsys):
    instance = _instance_with_one_change(tmp_path)
    shukuba = instance / "system" / "projects" / PROJECT / "journey" / "shukuba"
    shukuba.mkdir(parents=True)
    (shukuba / "2026-09-17_a-station.md").write_text("station\n")

    code = cd.main(["--describe", str(tmp_path / "state.json"), "--instance-root", str(instance),
                    "--project", PROJECT, "--steps", "walk"])

    assert code == 0
    assert capsys.readouterr().out.splitlines()[:2] == [f"key={KEY}", "entry=specs"]


def test_describe_says_which_provider_each_step_would_run_on(tmp_path, capsys):
    instance = _instance_with_one_change(tmp_path)
    base = ["--describe", str(tmp_path / "state.json"), "--instance-root", str(instance),
            "--project", PROJECT]

    assert cd.main(base) == 0
    own = capsys.readouterr().out.splitlines()[2]
    assert cd.main([*base, "--provider", "codex"]) == 0
    forced = capsys.readouterr().out.splitlines()[2]

    steps = [step.id for step in cd.CHANGE_STEPS if step.kind is cd.StepKind.AGENT]
    assert own == ("providers=specs=claude spec-review=claude spec-fold=claude "
                   "red-behaviour=claude design=claude plan=claude "
                   "content=claude "
                   "implementation=claude changelog=claude code-integrity=claude "
                   "security=claude audit=claude seal=claude")
    assert forced == "providers=" + " ".join(f"{step}=codex" for step in steps)


def _copy_of_the_file(tmp_path, changes: dict) -> Path:
    """The instance's own `.providers.toml`, edited by `changes`, written where the `main`-level
    cases look for it: at the root of the instance `_instance_with_one_change` makes. The engine
    reads the file at the instance root it is given and takes no flag or variable for it."""
    instance = tmp_path / "instance"
    instance.mkdir(parents=True, exist_ok=True)
    copy = instance / ".providers.toml"
    copy.write_text(edited_text(changes), encoding="utf-8")
    return copy


def test_describe_over_the_change_table_prints_every_steps_provider(tmp_path, capsys):
    """CP-287 (Ex 27), from the delivered file."""
    instance = _instance_with_one_change(tmp_path)
    shukuba = instance / "system" / "projects" / PROJECT / "journey" / "shukuba"
    shukuba.mkdir(parents=True)
    (shukuba / "2026-09-17_a-station.md").write_text("station\n")

    code = cd.main(["--describe", str(tmp_path / "state.json"), "--instance-root", str(instance),
                    "--project", PROJECT, "--steps", "walk"])

    assert code == 0
    assert capsys.readouterr().out.splitlines()[2] == (
        "providers=route=claude route-review=claude route-fix=claude station=claude open=claude "
        "specs=claude spec-review=claude spec-fold=claude red-behaviour=claude design=claude "
        "plan=claude "
        "content=claude implementation=claude changelog=claude code-integrity=claude "
        "security=claude audit=claude seal=claude refine=claude")


def test_describe_prints_what_a_copy_of_the_file_says(tmp_path, capsys):
    _copy_of_the_file(tmp_path, {"steps.audit": "gemini"})
    instance = _instance_with_one_change(tmp_path)

    code = cd.main(["--describe", str(tmp_path / "state.json"), "--instance-root", str(instance),
                    "--project", PROJECT])

    assert code == 0
    assert "audit=gemini" in capsys.readouterr().out.splitlines()[2].split()


def test_describe_refuses_with_exit_3_naming_a_missing_entry(tmp_path, capsys):
    """CP-281 (Ex 11, engine level): the launcher's dry run turns this exit and stderr into
    `a start would be refused — `; forced, the same copy describes."""
    _copy_of_the_file(tmp_path, {"steps.code-integrity": None})
    instance = _instance_with_one_change(tmp_path)
    base = ["--describe", str(tmp_path / "state.json"), "--instance-root", str(instance),
            "--project", PROJECT]

    assert cd.main(base) == 3
    captured = capsys.readouterr()
    assert "steps.code-integrity is missing" in captured.err
    assert captured.out == ""
    assert not (tmp_path / "state.json").exists()

    assert cd.main([*base, "--provider", "codex"]) == 0
    assert capsys.readouterr().out.splitlines()[2] == "providers=" + " ".join(
        f"{step.id}=codex" for step in cd.CHANGE_STEPS if step.kind is cd.StepKind.AGENT)


def test_main_refuses_a_start_naming_a_missing_entry(tmp_path, capsys, notifier_log):
    """CP-281 through the real composition: exit 3, the entry on stderr and on the owner's
    channel, and no state written."""
    script, log = notifier_log
    _copy_of_the_file(tmp_path, {"steps.specs": None})

    code, state = _start_through_main(tmp_path, "--notifier", str(script))

    assert code == 3
    assert "steps.specs is missing" in capsys.readouterr().err
    assert "steps.specs is missing" in log.read_text()
    assert not state.exists()


def test_a_refused_change_walk_says_which_chain_refused(tmp_path, capsys, notifier_log):
    """The owner's channel carries both walks. A message that named neither would leave them
    reading the state files to find out which one stopped."""
    script, log = notifier_log
    instance = _instance_with_one_station(tmp_path)
    (instance / "system" / "projects" / PROJECT / "journey" / "tobiishi" / KEY).mkdir()
    (instance / "system" / "projects" / PROJECT / "journey" / "tobiishi" / KEY
     / "change_request.md").write_text("one\n")
    other = instance / "system" / "projects" / PROJECT / "journey" / "tobiishi" / "2026-09-16_two"
    other.mkdir()
    (other / "change_request.md").write_text("two\n")
    state = instance / "system" / "logs" / "state.json"

    code = cd.main(["--start", str(state), "--instance-root", str(instance),
                    "--product-path", str(tmp_path / "product"), "--project", PROJECT,
                    "--core-dir", str(tmp_path / "core"), "--shim-dir", str(state.parent),
                    "--steps", "walk", "--notifier", str(script)])

    assert code == 3
    assert "walk chain refused to start" in log.read_text()
    assert "more than one active change" in capsys.readouterr().err


def test_a_missing_state_file_names_the_walk_that_has_none(tmp_path, capsys):
    """The last message task 3 left wearing `development`. An advance is the one entry that can
    arrive with no state at all, and for a walk it was saying the wrong walk's name — the
    path beside it already said `chain-walk-`."""
    code = cd.main(["--advance", str(tmp_path / "missing.json"), "station", "completed",
                    "--steps", "walk"])

    assert code == 3
    err = capsys.readouterr().err
    assert "no walk chain state" in err and "Traceback" not in err


def test_a_walk_launcher_walk_advances_on_its_own_table_when_the_shim_names_none(tmp_path, notifier_log):
    """The shim fires `--advance <state> <run> <outcome>` and nothing else, so the table is read
    off the state the walk wrote at its start. Measured on a satellite, 2026-09-18: the first
    walk that entered at `open` crashed on its first advance — `StopIteration`, because
    the change table, which the flag's default picked, has no `open` step. Walks entered
    at a step both tables share had hidden it."""
    script, log = notifier_log
    path = _state_file(tmp_path, notifier=str(script), chain_name="walk", key="",
                       pending={"open": {"step": "open", "audited": None}})

    assert cd.main(["--advance", str(path), "open", "timeout"]) == 0

    state = json.loads(path.read_text())
    assert state["ended"] == "halted"
    assert "stopped at open: the run ended timeout" in log.read_text()
    assert "crashed" not in log.read_text()


def test_an_advance_whose_flag_contradicts_its_state_follows_the_state(tmp_path, notifier_log):
    script, log = notifier_log
    path = _state_file(tmp_path, notifier=str(script), chain_name="walk", key="",
                       pending={"station": {"step": "station", "audited": None}})

    assert cd.main(["--advance", str(path), "station", "timeout", "--steps", "change"]) == 0

    assert "stopped at station" in log.read_text()


def test_a_crash_with_no_message_still_names_what_raised():
    """`StopIteration` carries no text, so the satellite's crash message ended in a bare dash."""
    chain = create_autospec(cd.DevelopmentChain, spec_set=True, instance=True)
    chain.advance.side_effect = StopIteration
    notifier = create_autospec(cd.Notifier, spec_set=True, instance=True)

    answer = cd.advance_walk(chain, notifier=notifier, walk="change", run="specs",
                             outcome="completed", out=io.StringIO(), err=io.StringIO())

    assert answer == 5
    chain.advance.assert_called_once_with("specs", "completed")
    [sent] = notifier.send.call_args_list
    assert sent.args[0].endswith("— StopIteration")


# --- the walk chain refines the route after the seal -------------------------------------------
#
# `walk` does not end at the seal of a unit that serves a station: `shukuba-refine`
# re-reads the project's route from what the unit left. A walk started on a project whose last unit
# is sealed, not yet refined and serving a station — the chain that sealed it ended before this
# step existed, or was `change` — picks up there, off the unit `CONTEXT_PM.md` names,
# the same default `shukuba-refine` itself takes. A unit that serves no station is owed no refine.


NEMAWASHI = f"{INSTANCE}/system/projects/{PROJECT}/journey/nemawashi"
CONTEXT_PM = f"{INSTANCE}/system/projects/{PROJECT}/contexts/CONTEXT_PM.md"
SEED = "2026-09-10_due-dates"


def context_pm(status: str = "Sealed", key: str = KEY) -> str:
    return (f"# CONTEXT_PM\n\n## Current change — PM view\n\n**Status:** {status}\n\n"
            f"`{key}` — the one change reaching station `2026-09-17_a-station`.\n")


UNRELATED_STATION = "an open station that does not name the unit"


def just_sealed(**extra) -> dict:
    """A project whose change was sealed a moment ago: the folder under `trail/`, no change open,
    the worktree and its artifacts gone, the station still open — and naming the unit, so the
    unit serves it — and the context flipped."""
    return {STATION: f"the station {KEY} was cut for",
            f"{TOBIISHI}/trail/{KEY}/change_request.md": "sealed",
            CONTEXT_PM: context_pm(), **extra}


def just_sealed_serving_no_station(**extra) -> dict:
    """`just_sealed`, but the open station is some other one: no station file names the unit."""
    return just_sealed(**{STATION: UNRELATED_STATION, **extra})


def refine_report(home: str = "") -> dict:
    folder = f"{NEMAWASHI}/{home}/{SEED}" if home else f"{NEMAWASHI}/{SEED}"
    return {f"{folder}/{KEY}_report.md": "report", f"{folder}/seed.md": "seed"}


@pytest.mark.parametrize("home", ["", "unpicked", "trail", "drop"])
def test_a_refine_report_in_the_seed_folder_wherever_it_sits_is_the_refine_landing(home):
    assert reader(refine_report(home)).is_done(layout(), walk_step("refine"))


def test_another_units_report_is_not_this_units_refine():
    other = {f"{NEMAWASHI}/{SEED}/2026-09-01_older_report.md": "report"}

    assert not reader(other).is_done(layout(), walk_step("refine"))


def test_the_sealed_unit_the_context_names_is_owed_a_refine():
    assert reader(just_sealed()).unrefined_sealed_key(INSTANCE, PROJECT) == KEY


@pytest.mark.parametrize("files", [
    {STATION: "station"},
    {STATION: "station", CONTEXT_PM: context_pm(status="Open"),
     f"{TOBIISHI}/trail/{KEY}/change_request.md": "s"},
    {STATION: "station", CONTEXT_PM: context_pm()},
    {**just_sealed(), **refine_report()},
    {k: v for k, v in just_sealed().items() if k != STATION},
], ids=["no-context", "open", "key-not-in-trail", "already-refined", "station-closed"])
def test_no_unit_is_owed_a_refine_unless_the_context_names_a_sealed_unrefined_one(files):
    assert reader(files).unrefined_sealed_key(INSTANCE, PROJECT) is None


def test_a_status_line_carrying_more_after_sealed_still_reads_sealed():
    files = just_sealed()
    files[CONTEXT_PM] = context_pm(status="Sealed — 2026-09-18")

    assert reader(files).unrefined_sealed_key(INSTANCE, PROJECT) == KEY


def test_an_old_sealed_unit_whose_station_closed_lets_the_walk_open_the_next_station():
    """The projects sealed before this step existed: the context still names their last unit, but
    the station is closed and the seed retired, where `shukuba-refine` would stop without a report.
    The walk goes to `station`, as it did before, rather than halting at `refine` on every start."""
    files = {k: v for k, v in just_sealed().items() if k != STATION}

    plan = describe(walk_build(FakeFiles(files)))

    assert (plan.key, plan.entry) == ("", "station")


def test_the_station_the_context_names_is_not_mistaken_for_the_unit():
    """The context names the station's stem too; only a token that resolves under `trail/` is
    the unit."""
    files = just_sealed()
    files[CONTEXT_PM] = context_pm().replace(
        f"`{KEY}`", f"station `2026-09-17_a-station`, unit `{KEY}`")

    assert reader(files).unrefined_sealed_key(INSTANCE, PROJECT) == KEY


def test_a_sealed_change_enters_the_walk_at_refine_and_ends_after_it():
    assert (
        reader(just_sealed()).entry_step(layout(), cd.WALK_STEPS, program_done=True).id == "refine"
    )
    assert reader({**just_sealed(), **refine_report()}).entry_step(
        layout(), cd.WALK_STEPS, program_done=True) is None


def test_running_the_change_walk_on_a_just_sealed_project_enters_at_refine():
    """The owner's case: `walk <project>` right after a seal carries the sealed unit's
    key into `refine` — not `tobiishi-open` for the next change, and not a refusal over the
    code-integrity report the removed worktree no longer holds."""
    plan = describe(walk_build(FakeFiles(just_sealed())))

    assert (plan.key, plan.entry) == (KEY, "refine")


def test_once_refined_the_change_walk_moves_on_to_the_next_change():
    plan = describe(walk_build(FakeFiles({**just_sealed(), **refine_report()})))

    assert (plan.key, plan.entry) == ("", "open")


def test_a_development_walk_never_refines_and_still_refuses_with_no_change_open():
    with pytest.raises(cd.ChainRefused, match="no active change"):
        describe(build(FakeFiles(just_sealed())))


def test_a_start_on_a_just_sealed_project_launches_shukuba_refine_with_the_key():
    files = FakeFiles(just_sealed())
    processes = FakeProcesses()

    start(walk_build(files, processes=processes))

    assert processes.launched == [[SKILL_LAUNCHER, "shukuba-refine", PROJECT, KEY]]
    assert saved(files)["key"] == KEY


# The two marks that make a sealed unit serve a station, and the cases around them. Each is the
# disk, and the units whose landed commits carry a `Shukuba:` trailer, that `kind` describes.
SERVES_A_STATION = ["file", "trailer"]


def _station_marks(kind: str | None) -> tuple[dict, set[str]]:
    if kind == "file":
        return {STATION: f"the station {KEY} was cut for"}, set()
    if kind == "trailer":
        return {STATION: UNRELATED_STATION}, {KEY}
    if kind == "two-files":
        return {STATION: f"one station for {KEY}",
                f"{SHUKUBA}/parked/2026-09-18_b.md": f"another station for {KEY}"}, set()
    return {STATION: UNRELATED_STATION}, set()


def _walk_through_audit(kind: str | None = "file"):
    """A `walk` entering at the seal, over a unit whose station marks are `kind`'s
    — a station file naming it by default, so it serves a station."""
    disk, git = _through("audit")
    marks, trailers = _station_marks(kind)
    git.shukuba_keys.update(trailers)
    files = FakeFiles({**disk, **marks})
    processes, notifier, lock = FakeProcesses(), FakeNotifier(), FakeLock()
    start(walk_build(files, git=git, processes=processes, notifier=notifier, lock=lock))
    return files, git, processes, notifier, lock


def test_the_seal_landing_on_a_change_walk_launches_the_refine_instead_of_ending():
    files, git, processes, notifier, lock = _walk_through_audit()
    land(files, git, "seal")

    walk_build(files, git=git, processes=processes, notifier=notifier, lock=lock).advance(
        "seal", "completed")

    assert saved(files)["ended"] is None
    assert processes.launched[-1] == [SKILL_LAUNCHER, "shukuba-refine", PROJECT, KEY]


def test_the_refine_landing_ends_the_change_walk_sealed():
    files, git, processes, notifier, lock = _walk_through_audit()
    land(files, git, "seal")
    engine = lambda: walk_build(files, git=git, processes=processes, notifier=notifier,
                                  lock=lock)
    engine().advance("seal", "completed")
    for path, text in refine_report().items():
        files.write_text(path, text)

    engine().advance("refine", "completed")

    assert saved(files)["ended"] == "sealed"
    ordinary = _the_sealed_end_of_a_development_walk().split(" — ", 1)[1]
    assert notifier.messages[-1] == f"instance · {PROJECT} · walk chain — {ordinary}"


def test_a_refine_that_left_no_report_halts_naming_it():
    files, git, processes, notifier, lock = _walk_through_audit()
    land(files, git, "seal")
    engine = lambda: walk_build(files, git=git, processes=processes, notifier=notifier,
                                  lock=lock)
    engine().advance("seal", "completed")

    engine().advance("refine", "completed")

    state = saved(files)
    assert state["ended"] == "halted"
    assert f"stopped at refine: no {KEY}_report.md" in state["ended_reason"]


# --- the refine is owed only by a unit that serves a station --------------------------------------
#
# `shukuba-refine` finds its station through two marks and stops without a report when it finds
# none. A hand-opened change has neither, so a walk that launched the refine for it would end
# `halted` on a walk that sealed cleanly. After the seal has landed the walk asks whether the unit
# serves a station: a unit that does goes on to its refine, one that does not ends `sealed`.


def _skills_launched(processes: "FakeProcesses") -> list[str]:
    return [argv[1] for argv in processes.launched if argv[0] == SKILL_LAUNCHER]


def _seal_landing(kind: str | None, **walk_arguments) -> "HookedWalk":
    """A `walk` entering at the seal over a unit with `kind`'s station marks, whose
    seal has just landed and been delivered to the engine."""
    walk = HookedWalk(steps=cd.WALK_STEPS, station_marks=kind, **walk_arguments)
    land(walk.files, walk.git, "seal")
    walk.engine().advance("seal", "completed")
    return walk


def _the_sealed_end_of_a_development_walk() -> str:
    """What `change` tells the owner when the same unit's seal lands: the ordinary
    sealed message every sealed walk sends."""
    walk = Walk(through="audit")
    land(walk.files, walk.git, "seal")
    walk.advance("seal")
    return walk.notifier.messages[-1]


def test_no_station_change_ends_sealed_without_refine():
    """The walk's one end message reads as any sealed walk's does, and the hook runs once."""
    walk = _seal_landing(None)

    assert saved(walk.files)["ended"] == "sealed"
    assert "shukuba-refine" not in _skills_launched(walk.processes)
    ordinary = _the_sealed_end_of_a_development_walk().split(" — ", 1)[1]
    assert walk.notifier.messages[-1] == f"instance · {PROJECT} · walk chain — {ordinary}"
    assert [call["argv"] for call in walk.hook_calls] == [[*HOOK_ARGV, "sealed"]]


@pytest.mark.parametrize("kind", SERVES_A_STATION)
def test_station_served_change_waits_for_refine_report(kind):
    files, git, processes, notifier, lock = _walk_through_audit(kind)
    land(files, git, "seal")
    engine = lambda: walk_build(files, git=git, processes=processes, notifier=notifier,
                                  lock=lock)

    engine().advance("seal", "completed")

    assert saved(files)["ended"] is None
    assert not any("sealed" in message for message in notifier.messages)
    assert processes.launched[-1] == [SKILL_LAUNCHER, "shukuba-refine", PROJECT, KEY]
    for path, text in refine_report().items():
        files.write_text(path, text)

    engine().advance("refine", "completed")

    assert saved(files)["ended"] == "sealed"
    assert f"sealed {KEY}" in notifier.messages[-1]


@pytest.mark.parametrize("kind", ["two-files", "trailer"],
                         ids=["several-matching-files", "trailer-naming-no-station"])
def test_unresolved_station_membership_still_requires_a_refine_report(kind):
    """The refine's own stop on more than one station, or on none it can find, is a finding the
    walk reports; the walk does not decide it."""
    files, git, processes, notifier, lock = _walk_through_audit(kind)
    land(files, git, "seal")
    engine = lambda: walk_build(files, git=git, processes=processes, notifier=notifier,
                                  lock=lock)
    engine().advance("seal", "completed")
    assert processes.launched[-1] == [SKILL_LAUNCHER, "shukuba-refine", PROJECT, KEY]

    engine().advance("refine", "completed")

    state = saved(files)
    assert state["ended"] == "halted"
    assert state["ended_reason"].startswith(f"stopped at refine: no {KEY}_report.md")


def _seal_failed(kind: str | None, failure: str):
    files, git, processes, notifier, lock = _walk_through_audit(kind)
    outcome = "completed"
    if failure == "run-ended-failed":
        outcome = "timeout"
    elif failure == "no-main-trail":
        pass
    else:
        folder = (BRANCH_CHANGE if failure == "report-before-move"
                  else f"{WORKTREE}/system/projects/{PROJECT}/journey/tobiishi/trail/{KEY}")
        files.write_text(f"{folder}/halt_report.md", "the seal halted")
    walk_build(files, git=git, processes=processes, notifier=notifier, lock=lock).advance(
        "seal", outcome)
    return files, git, processes


@pytest.mark.parametrize("failure", ["run-ended-failed", "no-main-trail", "report-before-move",
                                     "report-after-move"])
def test_seal_failures_halt_before_station_membership_is_read(failure):
    """Whether the unit serves a station changes nothing about why the seal stopped."""
    reasons = set()
    for kind in [None, "file", "trailer"]:
        files, git, processes = _seal_failed(kind, failure)

        state = saved(files)
        assert state["ended"] == "halted"
        assert state["ended_reason"].startswith("stopped at seal: ")
        assert "shukuba-refine" not in _skills_launched(processes)
        assert git.shukuba_calls == []
        reasons.add(state["ended_reason"])

    assert len(reasons) == 1


@pytest.mark.parametrize("kind, ends", [(None, "sealed"), ("file", None), ("trailer", None)],
                         ids=["no-station", "station-file", "station-trailer"])
def test_inherited_halt_report_does_not_veto_an_evidenced_seal(kind, ends):
    """A seal that completed and left its folder under `trail/` is evidenced, whatever an earlier
    run's report still says: the artifact wins over the report, as it does before this change."""
    files, git, processes, notifier, lock = _walk_through_audit(kind)
    land(files, git, "seal")
    files.write_text(f"{TOBIISHI}/{KEY}/halt_report.md", "an earlier run's halt")

    walk_build(files, git=git, processes=processes, notifier=notifier, lock=lock).advance(
        "seal", "completed")

    assert saved(files)["ended"] == ends
    assert ("shukuba-refine" in _skills_launched(processes)) is (ends is None)


@pytest.mark.parametrize("files, entry, launched", [
    (just_sealed_serving_no_station(), "open", "tobiishi-open"),
    ({k: v for k, v in just_sealed_serving_no_station().items() if k != STATION}, "station",
     "shukuba-open"),
], ids=["with-an-unrelated-open-station", "with-no-open-station"])
def test_no_station_sealed_unit_starts_without_its_old_key(files, entry, launched):
    plan = describe(walk_build(FakeFiles(files)))
    processes = FakeProcesses()

    start(walk_build(FakeFiles(files), processes=processes))

    assert (plan.key, plan.entry) == ("", entry)
    assert processes.launched == [[SKILL_LAUNCHER, launched, PROJECT]]


@pytest.mark.parametrize("kind", SERVES_A_STATION)
def test_station_served_sealed_unit_starts_at_refine(kind):
    marks, trailers = _station_marks(kind)
    files = FakeFiles(just_sealed(**marks))
    git = FakeGit(shukuba_keys=trailers)
    processes = FakeProcesses()

    plan = describe(walk_build(files, git=git))
    start(walk_build(files, git=git, processes=processes))

    assert (plan.key, plan.entry) == (KEY, "refine")
    assert processes.launched == [[SKILL_LAUNCHER, "shukuba-refine", PROJECT, KEY]]


@pytest.mark.parametrize("files", [
    {STATION: "station"},
    {STATION: "station", CONTEXT_PM: context_pm(status="Open"),
     f"{TOBIISHI}/trail/{KEY}/change_request.md": "s"},
    {STATION: "station", CONTEXT_PM: context_pm()},
    {**just_sealed(), **refine_report()},
    {k: v for k, v in just_sealed().items() if k != STATION},
], ids=["no-context", "open", "key-not-in-trail", "already-refined", "station-closed"])
def test_restart_retains_context_trail_report_and_closed_station_gates(files):
    """A unit that serves a station is still owed nothing when the context, the trail, its report
    or its open station says the route has moved on — marks alone never revive a refine."""
    git = FakeGit(shukuba_keys={KEY})

    assert reader(files, git=git).unrefined_sealed_key(INSTANCE, PROJECT) is None


def test_another_units_report_does_not_settle_this_units_refine():
    other = {f"{NEMAWASHI}/{SEED}/2026-09-01_older_report.md": "report"}

    assert reader(just_sealed(**other)).unrefined_sealed_key(INSTANCE, PROJECT) == KEY


def test_a_closed_station_that_names_the_unit_still_lets_the_walk_open_the_next_one():
    """The station moved to `trail/` still names the unit, so the unit serves it. The route has
    moved on all the same, and the walk goes to `station`."""
    files = {k: v for k, v in just_sealed().items() if k != STATION}
    files[f"{SHUKUBA}/trail/2026-09-17_a-station.md"] = f"closed — {KEY}"

    plan = describe(walk_build(FakeFiles(files)))

    assert (plan.key, plan.entry) == ("", "station")


def test_sealed_key_stays_available_after_refinement_and_station_closure():
    """`build-idea` reads the sealed unit through it: no mark, no open station and no missing
    report are asked of it — a no-station unit included."""
    refined = reader({**just_sealed_serving_no_station(), **refine_report()})
    closed = reader({k: v for k, v in just_sealed_serving_no_station().items() if k != STATION})

    assert refined.sealed_key(INSTANCE, PROJECT) == KEY
    assert closed.sealed_key(INSTANCE, PROJECT) == KEY


def test_change_walk_seals_without_reading_station_membership():
    files, git = _through("audit")
    walk_files = FakeFiles(files)
    processes, notifier, lock = FakeProcesses(), FakeNotifier(), FakeLock()
    start(build(walk_files, git=git, processes=processes, notifier=notifier, lock=lock))
    land(walk_files, git, "seal")

    build(walk_files, git=git, processes=processes, notifier=notifier, lock=lock).advance(
        "seal", "completed")

    assert saved(walk_files)["ended"] == "sealed"
    assert git.shukuba_calls == []
    assert "refine" not in [entry.id for entry in cd.CHANGE_STEPS]
    assert "shukuba-refine" not in _skills_launched(processes)


def test_no_station_ending_ignores_duplicate_and_stale_callbacks():
    walk = _seal_landing(None)
    messages, hooks, launches = (len(walk.notifier.messages), len(walk.hook_calls),
                                 len(walk.processes.launched))

    walk.engine().advance("seal", "completed")
    walk.engine().advance("refine", "completed")
    walk.engine().advance("never-launched", "completed")

    assert (len(walk.notifier.messages), len(walk.hook_calls),
            len(walk.processes.launched)) == (messages, hooks, launches)
    assert saved(walk.files)["ended"] == "sealed"
    assert walk.state_when_hook_ran == ["sealed"]
    assert walk.lock_held_when_hook_ran == [False]


# --- the two reads a queue over a refine report reuses --------------------------------------------
#
# `build-idea` starts from a unit that is already refined and whose station may already be closed —
# the two states `unrefined_sealed_key` answers `None` for. So the unit's key and its report's path
# are read by two methods that carry neither gate, and the two older reads are built on top of them.


def test_sealed_key_names_the_sealed_unit_even_once_refined():
    disk = reader({**just_sealed(), **refine_report()})

    assert disk.sealed_key(INSTANCE, PROJECT) == KEY
    assert disk.unrefined_sealed_key(INSTANCE, PROJECT) is None


def test_sealed_key_does_not_need_an_open_station():
    files = {k: v for k, v in just_sealed().items() if k != STATION}

    assert reader(files).sealed_key(INSTANCE, PROJECT) == KEY
    assert reader(files).unrefined_sealed_key(INSTANCE, PROJECT) is None


@pytest.mark.parametrize("files", [
    {STATION: "station"},
    {CONTEXT_PM: context_pm(status="Open"), f"{TOBIISHI}/trail/{KEY}/change_request.md": "s"},
    {CONTEXT_PM: context_pm()},
], ids=["no-context", "not-sealed", "key-not-in-trail"])
def test_sealed_key_is_none_without_a_sealed_status_or_a_trail_folder(files):
    assert reader(files).sealed_key(INSTANCE, PROJECT) is None


@pytest.mark.parametrize("home", ["", "unpicked", "trail", "drop"])
def test_report_path_finds_the_report_in_each_seed_home(home):
    folder = f"{NEMAWASHI}/{home}/{SEED}" if home else f"{NEMAWASHI}/{SEED}"

    assert reader(refine_report(home)).report_path(layout()) == f"{folder}/{KEY}_report.md"


def test_report_path_is_none_when_no_seed_holds_the_report():
    other = {f"{NEMAWASHI}/{SEED}/2026-09-01_older_report.md": "report"}

    assert reader(other).report_path(layout()) is None


# --- a sealed unit serves a station when a mark says so -------------------------------------------
#
# `shukuba-refine` finds a unit's station by two marks: a `Shukuba:` trailer on the commits the unit
# landed, or the one station file naming its key. The walk reads exactly those two, so a unit with
# neither is the one whose refine could only stop without a report.


def _serving(files: dict | None = None, *, git: FakeGit | None = None,
             key: str = KEY) -> tuple[bool, FakeGit]:
    git = git or FakeGit()
    answer = cd.DiskReader(files=FakeFiles(files), git=git).serves_station(layout(key))
    return answer, git


def _station_in(home: str, text: str = f"a station for {KEY}") -> dict:
    folder = f"{SHUKUBA}/{home}" if home else SHUKUBA
    return {f"{folder}/2026-09-17_a-station.md": text}


def test_change_with_no_station_marks_serves_no_station():
    unrelated_root_station = {f"{SHUKUBA}/2026-09-17_a-station.md": "an unrelated station"}

    answer, _ = _serving(unrelated_root_station)

    assert answer is False


@pytest.mark.parametrize("files, trailer", [
    ({}, True),
    (_station_in(""), False),
    (_station_in("trail"), False),
    (_station_in("parked"), False),
    (_station_in("trail"), True),
    ({**_station_in(""), f"{SHUKUBA}/trail/2026-09-01_old.md": f"also {KEY}"}, False),
], ids=["trailer-only", "root-file", "trail-file", "parked-file", "both-marks", "two-files"])
def test_any_station_mark_establishes_membership(files, trailer):
    git = FakeGit(shukuba_keys={KEY} if trailer else ())

    answer, _ = _serving(files, git=git)

    assert answer is True


def test_trailer_membership_does_not_require_a_resolvable_station():
    """A trailer naming a station that is not on disk — or naming none — still counts: the refine
    runs and its own stop on a missing station stands (the ambiguous-marks case)."""
    answer, _ = _serving({}, git=FakeGit(shukuba_keys={KEY}))

    assert answer is True


@pytest.mark.parametrize("files", [
    {f"{SHUKUBA}/README.md": f"mentions {KEY}"},
    {f"{SHUKUBA}/trail/README.md": f"mentions {KEY}"},
    {f"{NEMAWASHI}/{SEED}/seed.md": f"mentions {KEY}"},
    {CONTEXT_PM: context_pm()},
    {f"{SHUKUBA}/2026-09-17_a-station.md": "names another unit 2026-09-01_other"},
    {f"{SHUKUBA}/2026-09-17_a-station.txt": f"not markdown, names {KEY}"},
    {f"{SHUKUBA}/trail/2026-09-17_a-folder.md/inner.txt": f"a directory, names {KEY}"},
    {f"{SHUKUBA}/trail/notes/inner.md": f"nested, names {KEY}"},
    {f"{SHUKUBA}/other/2026-09-17_a-station.md": f"not a station home, names {KEY}"},
], ids=["root-readme", "trail-readme", "seed", "context", "unrelated-station", "non-markdown",
        "directory-named-md", "nested-file", "foreign-home"])
def test_non_station_mentions_do_not_establish_membership(files):
    answer, _ = _serving(files)

    assert answer is False


def test_an_empty_key_cannot_establish_membership():
    """Not even a mark that would match every key, and the history is not asked."""
    files = _station_in("", text="every station mentions the empty string")
    git = FakeGit(shukuba_keys={""})

    answer, git = _serving(files, git=git, key="")

    assert answer is False
    assert git.shukuba_calls == []


def test_membership_history_is_read_from_the_instance_repository():
    """The unit's commits land in the instance's history even when the product lives in another
    repository, so the question names the instance root and the unit's key — and an external
    product's own marks are not consulted."""
    git = FakeGit(shukuba_keys={KEY}, repos={PRODUCT: {"main": []}})

    answer, git = _serving({}, git=git)

    assert answer is True
    assert git.shukuba_calls == [(INSTANCE, KEY)]


# The real adapter, over disposable repositories: the unit's branch is gone after delivery, so the
# merge's second-parent range is the only record of what the unit landed.


def _commit(root: Path, subject: str, trailer: str | None = None) -> None:
    message = subject if trailer is None else f"{subject}\n\n{trailer}"
    _git(root, "commit", "-q", "--allow-empty", "-m", message)


def _delivered(root: Path, key: str, *messages: tuple[str, str | None],
               wrapper: str | None = None) -> None:
    """Land `key` on `main` the way the seal does: a branch of commits merged `--no-ff`, whose
    subject is `merge: <key> → main`, then the branch removed."""
    _git(root, "checkout", "-q", "-b", key, "main")
    for subject, trailer in messages:
        _commit(root, subject, trailer)
    _git(root, "checkout", "-q", "main")
    note = f"merge: {key} → main" if wrapper is None else f"merge: {key} → main\n\n{wrapper}"
    _git(root, "merge", "-q", "--no-ff", "-m", note, key)
    _git(root, "branch", "-q", "-D", key)


@pytest.fixture
def history(tmp_path):
    root = tmp_path / "instance"
    root.mkdir()
    _git(root, "init", "-q", "-b", "main")
    _commit(root, "root")
    return root


STATION_TRAILER = "Shukuba: 2026-09-17_a-station — progress: step"


def test_landed_commit_trailer_establishes_membership_after_branch_deletion(history):
    _delivered(history, KEY, ("open", None), ("task", STATION_TRAILER), ("seal", None))

    assert cd.Git().unit_has_shukuba(str(history), KEY) is True


def test_the_trailer_value_is_never_read(history):
    """Present is what counts: an empty value, and a value naming no station."""
    _delivered(history, KEY, ("open", "Shukuba:"))

    assert cd.Git().unit_has_shukuba(str(history), KEY) is True


def test_a_unit_without_a_trailer_serves_no_station_by_its_history(history):
    _delivered(history, KEY, ("open", "Finish-line: tracker — progress: step"), ("seal", None))

    assert cd.Git().unit_has_shukuba(str(history), KEY) is False


def test_unrelated_history_and_delivery_wrapper_do_not_establish_membership(history):
    """A station trailer on another unit's commit, on a commit made directly on `main`, and on the
    delivery merge itself all sit outside the range the unit landed."""
    _commit(history, "direct on main", STATION_TRAILER)
    _delivered(history, "2026-09-01_other", ("other open", STATION_TRAILER))
    _delivered(history, KEY, ("open", None), ("seal", None), wrapper=STATION_TRAILER)

    assert cd.Git().unit_has_shukuba(str(history), KEY) is False


def test_newest_matching_delivery_merge_supplies_station_evidence(history):
    """The unit was delivered twice: an older delivery that carried the trailer, then a newer one
    that did not. Only the newest merge's range answers."""
    _delivered(history, KEY, ("first", STATION_TRAILER))
    _delivered(history, KEY, ("second", None))

    assert cd.Git().unit_has_shukuba(str(history), KEY) is False


def test_the_newest_merge_wins_in_the_other_direction_too(history):
    _delivered(history, KEY, ("first", None))
    _delivered(history, KEY, ("second", STATION_TRAILER))

    assert cd.Git().unit_has_shukuba(str(history), KEY) is True


@pytest.mark.parametrize("later_key", [f"{KEY}-two", f"{KEY}__audit-development-specs"],
                         ids=["a-longer-key", "an-audit-branch"])
def test_a_later_merge_whose_key_only_begins_with_this_one_is_not_its_delivery(history,
                                                                               later_key):
    """The delivery merge is `merge: <key> →` — the key, then the arrow. A newer merge of a branch
    whose name merely starts with the key is another unit's, and its range is not this unit's."""
    _delivered(history, KEY, ("seal", STATION_TRAILER))
    _delivered(history, later_key, ("other", None))

    assert cd.Git().unit_has_shukuba(str(history), KEY) is True


def test_legacy_message_key_history_supplies_station_evidence(history):
    """With no delivery merge, only reachable commits whose messages name this key count."""
    _commit(history, f"tools: open change {KEY}", STATION_TRAILER)
    _commit(history, "tools: another unit", STATION_TRAILER)

    assert cd.Git().unit_has_shukuba(str(history), KEY) is True
    assert cd.Git().unit_has_shukuba(str(history), "2026-09-01_third") is False


def test_legacy_history_ignores_another_keys_trailer_and_a_key_with_no_trailer(history):
    _commit(history, f"tools: open change {KEY}", "Finish-line: tracker — progress: step")
    _commit(history, "tools: open change 2026-09-01_other", STATION_TRAILER)

    assert cd.Git().unit_has_shukuba(str(history), KEY) is False


def test_body_prose_is_not_a_station_trailer(history):
    _delivered(history, KEY,
               ("open", None),
               ("prose\n\nThe line `Shukuba: x` is mentioned here, mid-paragraph.\n\n"
                "Finish-line: tracker — progress: step", None))

    assert cd.Git().unit_has_shukuba(str(history), KEY) is False


def test_an_empty_key_or_a_missing_history_is_no_membership(history, tmp_path):
    _delivered(history, KEY, ("open", STATION_TRAILER))
    not_a_repository = tmp_path / "plain"
    not_a_repository.mkdir()

    assert cd.Git().unit_has_shukuba(str(history), "") is False
    assert cd.Git().unit_has_shukuba(str(not_a_repository), KEY) is False


# --- the walk's end runs an optional hook ---------------------------------------------------------
#
# `walk` wires its walk's end to `build-idea`: when the walk ends, sealed or halted, the
# command it was started with runs once with that end appended. The hook is carried on the walk's
# state, because the run that ends a walk is a fresh process that was handed only a state path.

HOOK = "/hooks/next-queue.sh --chain-ended"
HOOK_ARGV = ["/hooks/next-queue.sh", "--chain-ended"]


class HookedWalk:
    """One engine over one scripted disk, started with `on_end` and entering at `seal` — the one
    step from which a single landing ends a walk sealed."""

    def __init__(self, on_end: str = HOOK, through: str = "audit", codes=None, steps=None,
                 environ=None, station_marks: str | None = None, **start_arguments):
        disk, self.git = _through(through)
        marks, trailers = _station_marks(station_marks) if steps else ({}, set())
        self.git.shukuba_keys.update(trailers)
        self.files = FakeFiles({**disk, **marks})
        self.notifier = FakeNotifier()
        self.processes = FakeProcesses(codes=codes, on_run=self._look_at_the_state)
        self.steps = steps
        self.environ = environ
        self.lock = FakeLock()
        self.state_when_hook_ran: list = []
        self.lock_held_when_hook_ran: list = []
        start(self.engine(), on_end=on_end, **start_arguments)

    def _look_at_the_state(self, argv):
        if argv[:2] == HOOK_ARGV:
            self.state_when_hook_ran.append(saved(self.files)["ended"])
            self.lock_held_when_hook_ran.append(self.lock.held)

    def engine(self):
        return build(self.files, git=self.git, processes=self.processes, notifier=self.notifier,
                     lock=self.lock, steps=self.steps, environ=self.environ)

    @property
    def hook_calls(self) -> list[dict]:
        return [call for call in self.processes.calls if call["argv"][:2] == HOOK_ARGV]


def test_a_sealed_walk_runs_its_on_end_hook_once_with_sealed_appended():
    walk = HookedWalk()
    land(walk.files, walk.git, "seal")

    walk.engine().advance("seal", "completed")

    assert saved(walk.files)["ended"] == "sealed"
    assert [call["argv"] for call in walk.hook_calls] == [[*HOOK_ARGV, "sealed"]]
    assert walk.hook_calls[0]["cwd"] == INSTANCE


def test_the_on_end_hook_of_an_unforced_walk_carries_no_provider():
    """The hook starts the next queue, whose chains read the variable as a force — and the one
    the engine inherited is only the last step's provider."""
    walk = HookedWalk(environ={"PATH": "/usr/bin", "KENSAIAPP_AGENT_PROVIDER": "codex"})
    land(walk.files, walk.git, "seal")

    walk.engine().advance("seal", "completed")

    assert "KENSAIAPP_AGENT_PROVIDER" not in walk.hook_calls[0]["env"]
    assert walk.hook_calls[0]["env"]["PATH"] == "/usr/bin"


def test_the_on_end_hook_never_carries_the_walks_owners_mac_ask():
    """The engine inherits the last step's launch environment, which holds the ask under a walk
    started with it. The gate tool acts on the variable in any process, so the ask must not
    outlive the walk into whatever the hook starts."""
    walk = HookedWalk(environ={"PATH": "/usr/bin", "KENSAIAPP_GATE_OWNERS_MAC": "1"})
    land(walk.files, walk.git, "seal")

    walk.engine().advance("seal", "completed")

    assert "KENSAIAPP_GATE_OWNERS_MAC" not in walk.hook_calls[0]["env"]
    assert walk.hook_calls[0]["env"]["PATH"] == "/usr/bin"


def test_the_on_end_hook_of_a_forced_walk_carries_the_force():
    walk = HookedWalk(forced_provider="codex")
    land(walk.files, walk.git, "seal")

    walk.engine().advance("seal", "completed")

    assert walk.hook_calls[0]["env"]["KENSAIAPP_AGENT_PROVIDER"] == "codex"


def test_a_halted_walk_runs_its_on_end_hook_with_halted_appended():
    walk = HookedWalk()

    walk.engine().advance("seal", "timeout")

    assert saved(walk.files)["ended"] == "halted"
    assert [call["argv"] for call in walk.hook_calls] == [[*HOOK_ARGV, "halted"]]


def test_a_halt_raised_inside_start_runs_the_hook_too():
    """The first launcher exiting non-zero ends the walk before any advance can."""
    walk = HookedWalk(through=None, codes=[3])

    assert saved(walk.files)["ended"] == "halted"
    assert [call["argv"] for call in walk.hook_calls] == [[*HOOK_ARGV, "halted"]]


def test_the_hook_runs_after_the_ended_state_is_saved():
    """A hook that starts the next queue reads this walk's state, so it must read an ended one."""
    walk = HookedWalk()
    land(walk.files, walk.git, "seal")

    walk.engine().advance("seal", "completed")

    assert walk.state_when_hook_ran == ["sealed"]


def test_the_hook_runs_after_the_advance_releases_the_state_lock():
    """A hook that starts the next walk on the same project takes this state file's lock. Run
    under the lock, it waits on the process that is waiting on it: build-idea's first loop hung
    this way on 2026-09-18."""
    walk = HookedWalk()
    land(walk.files, walk.git, "seal")

    walk.engine().advance("seal", "completed")

    assert walk.lock_held_when_hook_ran == [False]


def test_the_hook_runs_after_a_start_that_halts_releases_the_state_lock():
    walk = HookedWalk(through=None, codes=[3])

    assert saved(walk.files)["ended"] == "halted"
    assert walk.lock_held_when_hook_ran == [False]


def test_a_walk_with_no_hook_runs_no_extra_process():
    walk = HookedWalk(on_end="", through=None, codes=[3])

    assert saved(walk.files)["ended"] == "halted"
    assert walk.processes.launched == [[SKILL_LAUNCHER, "development-specs", PROJECT]]


@pytest.mark.parametrize("hook_exit", [1, -1])
def test_a_failing_hook_sends_one_message_and_leaves_the_end_untouched(hook_exit):
    """`-1` is `Processes.run`'s answer for a command that could not be started at all."""
    walk = HookedWalk(through=None, codes=[3, hook_exit])
    before = saved(walk.files)

    messages = [message for message in walk.notifier.messages if HOOK in message]

    assert len(messages) == 1 and f"exited {hook_exit}" in messages[0]
    assert (before["ended"], before["ended_reason"]) == (
        "halted", "stopped at specs: launcher exited 3")


def test_a_hook_that_cannot_be_parsed_is_reported_and_raises_nothing():
    walk = HookedWalk(on_end="'/hooks/unbalanced.sh --chain-ended", through=None, codes=[3])

    assert saved(walk.files)["ended"] == "halted"
    assert len([m for m in walk.notifier.messages if "unbalanced.sh" in m]) == 1
    assert walk.processes.launched == [[SKILL_LAUNCHER, "development-specs", PROJECT]]


def test_the_hook_is_split_the_way_a_shell_quotes_it():
    walk = HookedWalk(on_end="'/a dir/hook.sh' --chain-ended", through=None, codes=[3])

    assert walk.processes.launched[-1] == ["/a dir/hook.sh", "--chain-ended", "halted"]


def test_the_hook_survives_the_advance_boundary():
    """Set at `--start`, it fires from a later `advance` in a fresh engine built off the state."""
    walk = HookedWalk()
    assert saved(walk.files)["on_end"] == HOOK
    land(walk.files, walk.git, "seal")

    walk.engine().advance("seal", "completed")

    assert len(walk.hook_calls) == 1


def test_a_state_written_without_on_end_still_loads():
    state = cd.WalkState(instance_root=INSTANCE, product_path=PRODUCT, project=PROJECT,
                         core_dir=CORE, shim_dir=LOGS, engine_path=ENGINE, key=KEY,
                         walk_id="walk-1", product_docs=f"{PRODUCT}/docs")
    older = state.to_json()
    older.pop("on_end", None)

    assert cd.WalkState.from_json(older).on_end == ""


def test_main_passes_on_end_from_the_cli_to_start(tmp_path):
    """The real composition end to end: the first launcher cannot start (no core on disk), so the
    walk halts inside `start`, and the hook the command line carried runs with `halted`."""
    instance = _instance_with_one_change(tmp_path)
    log = tmp_path / "hook.log"
    hook = tmp_path / "hook.sh"
    hook.write_text(f"#!/usr/bin/env bash\nprintf '%s\\n' \"$@\" >> {log}\n")
    hook.chmod(0o755)
    state = instance / "system" / "logs" / "state.json"

    code = cd.main(["--start", str(state), "--instance-root", str(instance),
                    "--product-path", str(tmp_path / "product"), "--project", PROJECT,
                    "--core-dir", str(tmp_path / "no-core"), "--shim-dir", str(state.parent),
                    "--on-end", str(hook)])

    assert code == 0
    assert log.read_text().splitlines() == ["halted"]
    assert json.loads(state.read_text())["on_end"] == str(hook)


def test_describe_ignores_on_end(tmp_path):
    instance = _instance_with_one_change(tmp_path)
    log = tmp_path / "hook.log"
    hook = tmp_path / "hook.sh"
    hook.write_text(f"#!/usr/bin/env bash\nprintf '%s\\n' \"$@\" >> {log}\n")
    hook.chmod(0o755)

    code = cd.main(["--describe", str(tmp_path / "state.json"), "--instance-root", str(instance),
                    "--project", PROJECT, "--on-end", str(hook)])

    assert code == 0
    assert not log.exists()


# --- the developer's context cap: carried on the walk, set on the implementation run only -------


CAP_VARIABLE = "KENSAIAPP_CONTEXT_CAP"


def _start_through_main(tmp_path, *extra) -> tuple[int, Path]:
    """The real composition, as `test_main_passes_on_end_from_the_cli_to_start` builds it: no core
    on disk, so the first launch halts inside `start` and the state it wrote can be read back."""
    instance = _instance_with_one_change(tmp_path)
    state = instance / "system" / "logs" / "state.json"
    code = cd.main(["--start", str(state), "--instance-root", str(instance),
                    "--product-path", str(tmp_path / "product"), "--project", PROJECT,
                    "--core-dir", str(tmp_path / "no-core"), "--shim-dir", str(state.parent),
                    *extra])
    return code, state


def test_context_cap_defaults_to_250000(tmp_path):
    code, state = _start_through_main(tmp_path)

    assert code == 0
    assert cd.DEFAULT_CONTEXT_CAP == 250000
    assert json.loads(state.read_text())["context_cap"] == 250000


def test_context_cap_is_recorded_from_the_flag(tmp_path):
    code, state = _start_through_main(tmp_path, "--context-cap", "80000")

    assert code == 0
    assert json.loads(state.read_text())["context_cap"] == 80000


@pytest.mark.parametrize("bad", ["abc", "0", "-5", "1.5", ""])
def test_a_context_cap_that_is_not_a_positive_integer_is_refused(tmp_path, capsys, bad):
    with pytest.raises(SystemExit) as refused:
        _start_through_main(tmp_path, "--context-cap", bad)

    assert refused.value.code != 0
    refusal = capsys.readouterr().err
    assert "--context-cap" in refusal and "positive integer" in refusal
    assert not (tmp_path / "instance" / "system" / "logs" / "state.json").exists()


def test_a_rebuilt_walk_state_keeps_its_cap():
    state = cd.WalkState(instance_root=INSTANCE, product_path=PRODUCT, project=PROJECT,
                         core_dir=CORE, shim_dir=LOGS, engine_path=ENGINE, key=KEY,
                         walk_id="walk-1", product_docs=f"{PRODUCT}/docs", context_cap=80000)

    assert cd.WalkState.from_json(state.to_json()).context_cap == 80000

    older = state.to_json()
    del older["context_cap"]
    assert cd.WalkState.from_json(older).context_cap == cd.DEFAULT_CONTEXT_CAP


def test_the_implementation_run_gets_the_cap_in_its_environment():
    files, git = _through("plan")
    processes = FakeProcesses()

    start(build(FakeFiles(files), git=git, processes=processes), context_cap=80000)

    assert processes.launched == [[SKILL_LAUNCHER, "development-implementation", PROJECT, KEY]]
    assert processes.calls[0]["env"][CAP_VARIABLE] == "80000"


def test_no_other_step_inherits_the_cap():
    """The engine's environment is the previous run's — an `--advance` is fired by that run's
    shim, which inherits its launch environment — so the step after implementation is launched
    from a process that holds the cap, and must not pass it on."""
    walk = Walk(through="plan")
    land(walk.files, walk.git, "implementation")
    inherited = {"PATH": "/usr/bin", CAP_VARIABLE: "80000"}

    build(walk.files, git=walk.git, processes=walk.processes, notifier=walk.notifier,
          lock=walk.lock, environ=inherited).advance("implementation", "completed")

    assert walk.processes.launched[-1][1] == "changelog-line"
    assert CAP_VARIABLE not in walk.processes.calls[-1]["env"]


def test_a_first_step_started_from_a_capped_environment_carries_no_cap():
    processes = FakeProcesses()

    start(build(FakeFiles(fresh_change()), processes=processes,
                environ={"PATH": "/usr/bin", CAP_VARIABLE: "80000"}))

    assert processes.launched == [[SKILL_LAUNCHER, "development-specs", PROJECT]]
    assert CAP_VARIABLE not in processes.calls[0]["env"]


# --- the plan step's served skills: marked on the plan launch and on no other -------------------


SERVED_VARIABLE = "KENSAIAPP_SERVED_SKILLS"


@pytest.mark.parametrize("inherited", [{}, {SERVED_VARIABLE: ""}, {SERVED_VARIABLE: "0"}],
                         ids=["unset", "empty", "another-value"])
def test_the_plan_launch_carries_served_skills_with_its_argv_unchanged(inherited):
    files, git = _through("design")
    processes = FakeProcesses()

    start(build(FakeFiles(files), git=git, processes=processes,
                environ={"PATH": "/usr/bin", **inherited}))

    assert processes.launched == [[SKILL_LAUNCHER, "development-plan", PROJECT, KEY]]
    assert processes.calls[0]["env"][SERVED_VARIABLE] == "1"


@pytest.mark.parametrize("through, skills", [
    pytest.param(None, {"development-specs"}, id="specs"),
    pytest.param("spec-fold", {"development-design"}, id="design"),
    pytest.param("plan", {"development-implementation"}, id="implementation"),
    pytest.param("implementation", {"changelog-line"}, id="changelog"),
    # The audit's runs include the one that audits `development-plan`, which is no plan step.
    pytest.param("security", {"development-audit"}, id="audit"),
])
def test_no_other_step_inherits_served_skills(through, skills):
    """The engine's environment is the previous run's, so a step launched from one that holds the
    variable must not pass it on."""
    walk = Walk(through=through, environ={"PATH": "/usr/bin", SERVED_VARIABLE: "1"})

    assert {call["argv"][1] for call in walk.processes.calls} == skills
    assert [call["argv"] for call in walk.processes.calls if SERVED_VARIABLE in call["env"]] == []


def test_the_sweep_launch_carries_no_served_skills():
    walk = _owed_walk(environ={"PATH": "/usr/bin", SERVED_VARIABLE: "1"})

    walk.advance("specs")

    (launch,) = _sweep_launches(walk)
    assert launch["env"]["PATH"] == "/usr/bin"
    assert SERVED_VARIABLE not in launch["env"]


def test_the_chains_served_skills_variable_is_the_one_the_skill_launcher_reads():
    """A rule over two committed files: the chain's name for the variable and the launcher's."""
    launcher = (_REPO / "core" / "launchers" / "skill" / "launcher.sh").read_text(encoding="utf-8")

    assert f'served_skills="${{{cd.SERVED_SKILLS_VARIABLE}:-}}"' in launcher
    assert f"unset {cd.SERVED_SKILLS_VARIABLE}\n" in launcher


# --- a pause is not an end: the developer run that stopped at the cap is relaunched --------------


def _pause(after: int, sha: str = "9a75e0") -> tuple[str, str]:
    """The pause commit a developer run past the cap leaves — `SKILL.md` § *Commit forms*, the
    pause commit: an empty commit whose subject names the last task that landed."""
    return (sha, f"developer: {KEY} — implementation paused after task {after}")


TASK_COMMITS = [("7a5c03", "developer: task 3 tidy — green"),
                ("7a5c02", "developer: task 3 tidy — red"),
                ("7a5c01", "developer: task 2 tidy — green")]


def test_a_pause_commit_is_not_the_closing_marker():
    git = FakeGit(commits={KEY: [_pause(3), *TASK_COMMITS]})

    disk = reader(git=git)

    assert disk.marker_commit(layout()) is None
    assert not disk.is_done(layout(), step("implementation"))
    assert disk.paused_after(layout(), PRODUCT) == 3


def test_a_paused_run_relaunches_the_developer_after_its_task():
    walk = Walk(through="plan")
    walk.git.commits[KEY] = [_pause(3), *TASK_COMMITS]

    walk.advance("implementation")

    assert walk.processes.launched[-1] == [SKILL_LAUNCHER, "development-implementation",
                                           PROJECT, KEY, "3"]
    assert walk.state["ended"] is None
    assert list(walk.state["pending"]) == ["implementation"]
    assert walk.state["paused_after"] == 3
    assert any(message.endswith("paused after task 3 — resuming")
               for message in walk.notifier.messages)


def test_a_relaunch_enters_through_entry_step():
    files, git = _through("plan")
    git.commits[KEY] = [_pause(3), *TASK_COMMITS]

    assert (
        reader(files, git).entry_step(layout(), cd.CHANGE_STEPS, program_done=True).id
        == "implementation"
    )


def test_a_marker_newer_than_a_pause_completes_the_step():
    walk = Walk(through="plan")
    walk.git.commits[KEY] = [MARKER, _pause(3), *TASK_COMMITS]
    walk.git.bodies[MARKER[0]] = MARKER_BODY

    assert reader(git=walk.git).paused_after(layout(), PRODUCT) is None

    walk.advance("implementation")

    assert walk.skills_launched[-1] == "changelog-line"
    assert walk.state["ended"] is None
    assert walk.state["paused_after"] is None


def test_two_pauses_then_a_close_reaches_code_integrity():
    """The walk the 2026-10-01 finding asked for: the developer pauses after task 3, is relaunched,
    pauses after task 6, is relaunched, and the third run closes carrying each pause's record under
    its own labelled heading — the body that halted as missing-language, and the reason this test
    fails without `_LANGUAGE_HEADING`."""
    walk = Walk(through="plan")
    first, second = _pause(3), _pause(6, "9a75e1")
    later = [("7a5c06", "developer: task 6 tidy — green"),
             ("7a5c05", "developer: task 6 tidy — red")]
    walk.git.commits[KEY] = [first, *TASK_COMMITS]
    walk.advance("implementation")
    walk.git.commits[KEY] = [second, *later, first, *TASK_COMMITS]
    walk.advance("implementation")
    assert walk.processes.launched[-1][-2:] == ["6", "3"]

    walk.git.commits[KEY] = [MARKER, second, *later, first, *TASK_COMMITS]
    walk.git.bodies[MARKER[0]] = ("Suite: green\n\n"
                                  "Language resolution (tasks 1 to 3, from 9a75e0):\n- python\n\n"
                                  "Language resolution (tasks 4 to 6, from 9a75e1):\n- python\n"
                                  f"\n{ENVIRONMENT_LINE}\n")
    walk.advance("implementation")

    assert walk.state["ended"] is None
    assert walk.skills_launched[-1] == "changelog-line"


@pytest.mark.parametrize("second", [3, 2])
def test_a_pause_that_does_not_advance_halts(second):
    walk = Walk(through="plan")
    walk.git.commits[KEY] = [_pause(3), *TASK_COMMITS]
    walk.advance("implementation")
    launched_before = len(walk.processes.launched)
    walk.git.commits[KEY] = [_pause(second, "9a75e1"), _pause(3), *TASK_COMMITS]

    walk.advance("implementation")

    assert walk.state["ended"] == "halted"
    reason = walk.state["ended_reason"]
    assert reason.startswith("stopped at implementation:")
    assert f"task {second}" in reason and "task 3" in reason
    assert len(walk.processes.launched) == launched_before


def test_a_pause_that_advances_is_relaunched_again():
    walk = Walk(through="plan")
    walk.git.commits[KEY] = [_pause(3), *TASK_COMMITS]
    walk.advance("implementation")
    walk.git.commits[KEY] = [_pause(5, "9a75e1"), _pause(3), *TASK_COMMITS]

    walk.advance("implementation")

    assert walk.processes.launched[-1][-1] == "5"
    assert walk.state["paused_after"] == 5
    assert walk.state["ended"] is None


def test_a_relaunch_after_a_pause_carries_the_cap_the_walk_started_with():
    """CP-57: the cap a walk starts with holds for every developer run in it, including one
    launched after the walk is rebuilt from disk — which is what every relaunch is, since an
    `--advance` is a fresh engine over the state file."""
    disk, git = _through("plan")
    files = FakeFiles(disk)
    processes = FakeProcesses()
    start(build(files, git=git, processes=processes), context_cap=80000)
    git.commits[KEY] = [_pause(3), *TASK_COMMITS]

    # A fresh engine over the same state file, fired from an environment that holds no cap.
    build(files, git=git, processes=processes,
          environ={"PATH": "/usr/bin"}).advance("implementation", "completed")

    assert processes.launched[-1][-1] == "3"
    assert processes.calls[-1]["env"][CAP_VARIABLE] == "80000"


def test_no_marker_and_no_commit_recovers_once_from_the_first_task():
    walk = Walk(through="plan")
    walk.git.commits[KEY] = []
    walk.files.write_text(f"{BRANCH_CHANGE}/tl_instruction.md", _instruction(1, 2))

    walk.advance("implementation")

    assert walk.state["ended"] is None
    assert walk.state["marker_recoveries"] == 1
    assert walk.state["paused_after"] is None
    assert walk.processes.launched[-1] == _HEAD
    assert walk.state["pending"] == {
        "implementation-recovery": {"step": "implementation", "audited": None,
                                    "identity": identity_file("implementation-recovery"),
                                    "checkout_before": []}}
    assert walk.git.commits[KEY] == []

    # A stale callback cannot consume the new run's completion.
    assert walk.advance("implementation").acted is False
    assert len(walk.processes.launched) == 2
    walk.advance("implementation-recovery")
    assert walk.state["ended"] == "halted"
    assert "closing marker" in walk.state["ended_reason"]
    assert len(walk.processes.launched) == 2


@pytest.mark.parametrize("commits, after", [
    ([("d1", "developer: task 1 x — deferred")], []),
    ([("g3", "developer: task 3 x — green"), ("d2", "developer: task 2 x — deferred"),
      ("g1", "developer: task 1 x — green")], ["1"]),
    ([(f"g{n}", f"developer: task {n} x — green") for n in (3, 2, 1)], ["3"]),
])
def test_marker_recovery_reads_the_external_product_first_unfinished_task(commits, after):
    walk = Walk(through="plan")
    walk.files.write_text(f"{BRANCH_CHANGE}/tl_instruction.md", _instruction(1, 2, 3))
    walk.git.repos[PRODUCT] = {KEY: commits}

    walk.advance("implementation")

    assert walk.state["ended"] is None
    assert walk.processes.launched[-1] == [*_HEAD, *after]
    assert walk.state["marker_recoveries"] == 1


@pytest.mark.parametrize("commits", [[], TASK_COMMITS])
def test_explicit_developer_halt_prevents_marker_recovery_or_task_resume(commits):
    walk = Walk(through="plan")
    walk.git.commits[KEY] = list(commits)
    report = f"{BRANCH_CHANGE}/halt_report.md"
    walk.files.write_text(report, "No task could land: a product decision is required.")

    walk.advance("implementation")

    assert walk.state["ended"] == "halted"
    assert report in walk.state["ended_reason"]
    assert len(walk.processes.launched) == 1


def _walk_with_prior_developer_halt():
    disk, git = _through("plan")
    disk[f"{BRANCH_CHANGE}/halt_report.md"] = "An earlier content decision was missing."
    disk[f"{BRANCH_CHANGE}/tl_instruction.md"] = _instruction(1, 2, 3)
    walk = Walk.__new__(Walk)
    walk.files, walk.git = FakeFiles(disk), git
    walk.processes, walk.notifier, walk.lock = FakeProcesses(), FakeNotifier(), FakeLock()
    start(walk.engine())
    return walk


def test_an_inherited_unchanged_halt_does_not_suppress_missing_marker_recovery():
    walk = _walk_with_prior_developer_halt()
    walk.git.repos[PRODUCT] = {KEY: [_task(2, "green"), _task(1, "green")]}

    walk.advance("implementation")

    assert walk.state["ended"] is None
    assert walk.processes.launched[-1] == [*_HEAD, "2"]
    assert walk.state["marker_recoveries"] == 1
    assert walk.files.read_text(f"{BRANCH_CHANGE}/halt_report.md") == (
        "An earlier content decision was missing.")
    walk.advance("implementation-recovery")
    assert walk.state["ended"] == "halted"
    assert "closing marker" in walk.state["ended_reason"]
    assert len(walk.processes.launched) == 2


def test_a_revised_inherited_halt_is_current_and_stops_recovery():
    walk = _walk_with_prior_developer_halt()
    report = f"{BRANCH_CHANGE}/halt_report.md"
    walk.files.write_text(report, "A new incompatible prerequisite blocks all tasks.")

    walk.advance("implementation")

    assert walk.state["ended"] == "halted"
    assert report in walk.state["ended_reason"]
    assert len(walk.processes.launched) == 1


def test_a_state_without_a_halt_baseline_preserves_explicit_halts():
    walk = _walk_with_prior_developer_halt()
    state = walk.state
    state.pop("developer_halt_before", None)
    walk.files.write_text(STATE, json.dumps(state))

    walk.advance("implementation")

    assert walk.state["ended"] == "halted"
    assert "halt_report.md" in walk.state["ended_reason"]


def test_a_recovered_marker_still_requires_its_declared_language():
    walk = Walk(through="plan")
    walk.advance("implementation")
    land(walk.files, walk.git, "implementation")
    walk.git.bodies[MARKER[0]] = "no declared line here\n"

    walk.advance("implementation-recovery")

    assert walk.state["ended"] == "halted"
    assert "missing-language" in walk.state["ended_reason"]
    assert len(walk.processes.launched) == 2


def test_a_recovery_that_closes_advances_normally():
    walk = Walk(through="plan")
    walk.advance("implementation")
    land(walk.files, walk.git, "implementation")

    walk.advance("implementation-recovery")

    assert walk.state["ended"] is None
    assert walk.skills_launched[-1] == "changelog-line"


def test_older_state_without_marker_recovery_counter_can_recover():
    walk = Walk(through="plan")
    state = walk.state
    state.pop("marker_recoveries", None)
    walk.files.write_text(STATE, json.dumps(state))

    walk.advance("implementation")

    assert walk.state["ended"] is None
    assert walk.state["marker_recoveries"] == 1


@pytest.mark.parametrize("product_path", [PRODUCT, f"{INSTANCE}/product"])
def test_no_pause_recovers_first_unfinished_task_in_the_owning_repo(product_path):
    walk = Walk(through="plan")
    state = walk.state
    state["product_path"] = product_path
    walk.files.write_text(STATE, json.dumps(state))
    walk.files.write_text(f"{BRANCH_CHANGE}/tl_instruction.md", _instruction(1, 2, 3, 4))
    commits = [_task(3, "green"), _task(2, "deferred"), _task(1, "green")]
    if product_path == PRODUCT:
        walk.git.repos[PRODUCT] = {KEY: commits}
    else:
        walk.git.commits[KEY] = commits

    walk.advance("implementation")

    assert walk.processes.launched[-1] == [*_HEAD, "1"]
    assert walk.state["ended"] is None
    assert walk.state["paused_after"] is None
    assert walk.state["marker_recoveries"] == 1
    # Even later task commits do not buy another unexplained-marker recovery.
    commits.insert(0, _task(4, "green"))
    walk.advance("implementation-recovery")
    assert walk.state["ended"] == "halted"
    assert len(walk.processes.launched) == 2


def test_a_failed_run_with_a_landed_task_resumes_once():
    walk = Walk(through="plan")
    walk.git.commits[KEY] = list(TASK_COMMITS)

    walk.advance("implementation", "failed")

    assert walk.processes.launched[-1][-1] == "3"
    assert walk.state["ended"] is None
    assert walk.state["failure_resumes"] == 1
    assert walk.state["paused_after"] == 3
    assert any(message.endswith("failed after task 3 — resuming")
               for message in walk.notifier.messages)


def test_a_second_failure_halts_even_when_a_later_task_landed():
    walk = Walk(through="plan")
    walk.git.commits[KEY] = list(TASK_COMMITS)
    walk.advance("implementation", "failed")
    launched_before = len(walk.processes.launched)
    walk.git.commits[KEY] = [("7a5c05", "developer: task 5 tidy — green"), *TASK_COMMITS]

    walk.advance("implementation", "failed")

    assert walk.state["ended"] == "halted"
    assert "failed again after one resume" in walk.state["ended_reason"]
    assert len(walk.processes.launched) == launched_before


def _external_walk(product_tasks: list, instance_commits: list | None = None) -> "Walk":
    """A walk at implementation on an external product: its task commits on the product repo's
    `<key>` branch, and only what `instance_commits` names on the instance's — where the
    developer's pipeline commits, the pause and the marker, land (`development-implementation`
    § *Where each commit goes*)."""
    walk = Walk(through="plan")
    walk.git.repos[PRODUCT] = {KEY: list(product_tasks)}
    walk.git.repos[INSTANCE] = {KEY: list(instance_commits or [])}
    return walk


def test_a_failed_run_on_an_external_product_resumes_from_the_product_branch():
    """Cold read 2026-09-29, D1: the resume read the instance repo only, where an external
    product's task commits never are, so the same failure that resumes in one repo halted."""
    walk = _external_walk(list(TASK_COMMITS))

    walk.advance("implementation", "failed")

    assert walk.processes.launched[-1] == [*_HEAD, "3"]
    assert walk.state["ended"] is None
    assert walk.state["failure_resumes"] == 1


def test_a_failed_run_on_an_external_product_with_nothing_landed_halts():
    walk = _external_walk([], instance_commits=list(TASK_COMMITS))

    walk.advance("implementation", "failed")

    assert walk.state["ended"] == "halted"
    assert walk.state["ended_reason"] == "stopped at implementation: the run ended failed"


def test_a_failed_run_on_an_in_repo_product_reads_the_instance_branch_only():
    walk = Walk(through="plan")
    state = walk.state
    state["product_path"] = f"{INSTANCE}/product"
    walk.files.write_text(STATE, json.dumps(state))
    walk.git.repos[INSTANCE] = {KEY: list(TASK_COMMITS)}
    walk.git.repos[f"{INSTANCE}/product"] = {KEY: []}

    walk.advance("implementation", "failed")

    assert walk.processes.launched[-1] == [*_HEAD, "3"]


def test_an_external_products_marker_on_the_instance_branch_owns_the_resume():
    """Two repos' commits have no order between them, so a marker of this change's on the
    instance branch is read as newer than every task commit — the one-repo reading of a marker
    newer than the task, and what a failure then does there: halt."""
    git = FakeGit(repos={PRODUCT: {KEY: list(TASK_COMMITS)}, INSTANCE: {KEY: [MARKER]}})

    assert reader(git=git).resumable_task(layout(), PRODUCT) is None
    assert reader(git=git).resumable_task(layout(), f"{INSTANCE}/product") is None


def test_a_failed_run_with_nothing_landed_halts():
    walk = Walk(through="plan")
    walk.git.commits[KEY] = []

    walk.advance("implementation", "failed")

    assert walk.state["ended"] == "halted"
    assert walk.state["ended_reason"] == "stopped at implementation: the run ended failed"
    assert walk.state["failure_resumes"] == 0
    assert walk.skills_launched == ["development-implementation"]


def test_a_timeout_with_a_landed_task_is_not_resumed():
    walk = Walk(through="plan")
    walk.git.commits[KEY] = list(TASK_COMMITS)

    walk.advance("implementation", "timeout")

    assert walk.state["ended"] == "halted"
    assert walk.state["ended_reason"] == "stopped at implementation: the run ended timeout"
    assert walk.state["failure_resumes"] == 0


def test_a_launch_on_no_pause_passes_no_after():
    files, git = _through("plan")
    processes = FakeProcesses()

    start(build(FakeFiles(files), git=git, processes=processes), keep_awake=True)

    assert processes.launched == [[SKILL_LAUNCHER, "development-implementation", PROJECT, KEY,
                                   "--keep-awake"]]


def test_a_relaunch_keeps_the_keep_awake_flag_last():
    files, git = _through("plan")
    walk_processes = FakeProcesses()
    engine = build(FakeFiles(files), git=git, processes=walk_processes)
    start(engine, keep_awake=True)
    git.commits[KEY] = [_pause(3), *TASK_COMMITS]

    build(engine.files, git=git, processes=walk_processes).advance("implementation", "completed")

    assert walk_processes.launched[-1] == [SKILL_LAUNCHER, "development-implementation", PROJECT,
                                           KEY, "3", "--keep-awake"]


def test_a_pause_over_an_earlier_step_gone_missing_halts_as_today():
    """The relaunch goes through `entry_step`, so it can only ever restart the step that ended.
    Were the plan's artifact gone, `entry_step` would answer the plan — and launching that with a
    task number would send a different step somewhere it was never asked to go."""
    walk = Walk(through="plan")
    del walk.files.files[f"{BRANCH_CHANGE}/tl_instruction.md"]
    walk.git.commits[KEY] = [_pause(3), *TASK_COMMITS]

    walk.advance("implementation")

    assert walk.state["ended"] == "halted"
    assert walk.state["ended_reason"].startswith("stopped at implementation: no developer closing")
    assert walk.skills_launched == ["development-implementation"]
    assert walk.state["paused_after"] is None


def test_a_run_that_did_not_finish_is_not_relaunched_after_a_pause():
    """A pause commit says the run stopped on purpose. A run that timed out did not, and whatever
    it left on the branch, the walk halts on the outcome as it always has."""
    walk = Walk(through="plan")
    walk.git.commits[KEY] = [_pause(3), *TASK_COMMITS]

    walk.advance("implementation", "timeout")

    assert walk.state["ended"] == "halted"
    assert walk.state["ended_reason"] == "stopped at implementation: the run ended timeout"
    assert walk.skills_launched == ["development-implementation"]
    assert walk.state["paused_after"] is None


def test_a_relaunch_whose_launcher_fails_halts_naming_it():
    walk = Walk(through="plan", codes=[0, 3])
    walk.git.commits[KEY] = [_pause(3), *TASK_COMMITS]

    walk.advance("implementation")

    assert walk.state["ended"] == "halted"
    assert walk.state["ended_reason"] == "stopped at implementation: launcher exited 3"
    assert walk.state["pending"] == {}


# --- a blocked task is deferred, and the marker that says so lands ---------------------------------
#
# The closing marker's body carries one `Deferred:` line per deferred task
# (`.claude/skills/development-implementation/prompts/closing_commit.md` § *The closing commit*).
# Such a line halts
# nothing here: the marker lands and the walk advances.

_LANGUAGE = "Language resolution:\n- python — declared in project.md\n"
_DEFERRED_THREE = "Deferred: task 3 — the CP-15 case — docs/record.md § halts\n"
_DEFERRED_FOUR = "Deferred: task 4 — depends on task 3 — docs/record.md § halts\n"


def _marker_with(*lines: str, suite: str = "red") -> str:
    """A closing-marker body: the two never-omitted lines, then `lines` verbatim."""
    return (f"Suite: {suite}\n\n{_LANGUAGE}\n" + "".join(f"{line}\n" for line in lines)
            + f"\n{ENVIRONMENT_LINE}\n")


def _walk_with_marker(body: str) -> Walk:
    walk = Walk(through="plan")
    land(walk.files, walk.git, "implementation")
    walk.git.bodies[MARKER[0]] = body
    return walk


def test_a_marker_carrying_deferred_lines_lands_and_the_walk_advances():
    walk = _walk_with_marker(_marker_with(
        _DEFERRED_THREE.strip(), _DEFERRED_FOUR.strip(),
        "Failing: tests/test_bundle.py::test_cp_15 — task 3"))

    walk.advance("implementation")

    assert walk.state["ended"] is None
    assert walk.skills_launched[-1] == "changelog-line"


def test_a_green_marker_with_a_deferred_line_lands():
    walk = _walk_with_marker(_marker_with(_DEFERRED_THREE.strip(), suite="green"))

    walk.advance("implementation")

    assert walk.state["ended"] is None
    assert walk.skills_launched[-1] == "changelog-line"


def test_a_start_over_a_deferred_red_marker_enters_past_it():
    files, git = _through("implementation")
    git.bodies[MARKER[0]] = _marker_with(_DEFERRED_THREE.strip(),
                                         "Failing: tests/test_bundle.py::test_cp_15 — task 3")

    plan = describe(build(FakeFiles(files), git=git))

    assert plan.entry == "changelog"


def test_an_unparseable_deferred_line_is_not_a_halt():
    walk = _walk_with_marker(_marker_with("Deferred: nonsense", suite="green"))

    walk.advance("implementation")

    assert walk.state["ended"] is None
    assert walk.skills_launched[-1] == "changelog-line"


def test_task_numbers_match_as_whole_tokens():
    lines = ["Deferred: task 30 — a case — record.md", "Deferred: task x — a case — record.md"]

    assert cd._task_numbers(lines, "Deferred:") == [30]


def test_deferred_lines_are_read_past_emphasis_and_only_at_line_start():
    body = _marker_with(
        "**Deferred: task 3 — the CP-15 case — docs/record.md**",
        "Developer Review Notes: I wrote Deferred: task 9 — mid-line — nowhere here")
    disk = reader(git=FakeGit(commits={KEY: [MARKER]}, bodies={MARKER[0]: body}))

    assert disk.deferrals(layout()) == ["Deferred: task 3 — the CP-15 case — docs/record.md"]


def test_a_reader_with_no_marker_reads_no_deferrals():
    disk = reader(git=FakeGit())

    assert disk.deferrals(layout()) == []


# --- the deferrals are kept on the walk's state and named in the sealed message -------------------


_TWO_DEFERRALS = [_DEFERRED_THREE.strip(), _DEFERRED_FOUR.strip()]


def _deferred_body(suite: str = "red") -> str:
    failing = ["Failing: tests/test_bundle.py::test_cp_15 — task 3"] if suite == "red" else []
    return _marker_with(*_TWO_DEFERRALS, *failing, suite=suite)


def test_the_deferrals_survive_a_rebuilt_walk_state():
    walk = _walk_with_marker(_deferred_body())

    walk.advance("implementation")
    rebuilt = cd.StateStore(walk.files, STATE).load()

    assert walk.state["deferrals"] == _TWO_DEFERRALS
    assert rebuilt.deferrals == _TWO_DEFERRALS


def test_a_start_past_implementation_records_the_marker_deferrals():
    files, git = _through("implementation")
    git.bodies[MARKER[0]] = _deferred_body()
    disk = FakeFiles(files)

    start(build(disk, git=git))

    assert saved(disk)["deferrals"] == _TWO_DEFERRALS


def test_a_state_file_without_deferrals_loads_empty():
    walk = Walk(through="plan")
    stored = walk.state
    del stored["deferrals"]
    walk.files.write_text(STATE, json.dumps(stored))

    assert cd.StateStore(walk.files, STATE).load().deferrals == []


def test_a_walk_sealed_with_deferrals_says_so():
    walk = _sealed_over(_deferred_body(suite="green"))

    message = walk.notifier.messages[-1]

    assert "with deferrals" in message
    assert "task 3" in message and "task 4" in message


def test_a_walk_sealed_without_deferrals_sends_todays_message():
    walk = _sealed_over(MARKER_BODY)

    assert walk.notifier.messages[-1] == (
        f"instance · {PROJECT} · change chain — sealed {KEY} "
        "(marker a1b2c3); audits: none recorded")


def _sealed_over(marker_body: str) -> Walk:
    """A walk entered at the seal, over `marker_body`, that then lands the seal."""
    disk, git = _through("audit")
    git.bodies[MARKER[0]] = marker_body
    walk = Walk.__new__(Walk)
    walk.files, walk.git = FakeFiles(disk), git
    walk.processes, walk.notifier, walk.lock = FakeProcesses(), FakeNotifier(), FakeLock()
    start(walk.engine())
    land(walk.files, walk.git, "seal")
    walk.advance("seal")
    return walk


# --- a start at implementation tells the developer where to begin --------------------------------
#
# The first task in the instruction with no landing commit on the branch. A commit lands task N when
# its subject is `developer: task <N> <slug>` (or `task-<N>`) and has no ` — ` suffix, or its last
# suffix is exactly `green` or `refactor`; any other suffix reads as not landed
# (`.claude/skills/development-implementation/SKILL.md`, the per-task commit forms).


def _instruction(*numbers: int) -> str:
    return "# Tech Lead instruction\n\n" + "".join(
        f"### Task {number}: a task\n\n**Dependencies:** None\n\n" for number in numbers)


def _task(number: int, suffix: str = "", slug: str = "x", form: str = "task {n}") -> tuple:
    """One per-task commit, `(sha, subject)`: `developer: task <N> <slug> — <suffix>`."""
    subject = " ".join(part for part in (f"developer: {form.format(n=number)}", slug) if part)
    return (f"t{number}-{suffix or 'plain'}", f"{subject} — {suffix}" if suffix else subject)


def _launched_after(commits: list, numbers=(1, 2, 3, 4, 5), *, git=None,
                    product_path: str = PRODUCT, design: str | None = None) -> list[str]:
    """The argv a start at implementation launches, for a branch holding `commits` (newest
    first) over an instruction listing `numbers`. `design` replaces the change's
    `change_design.md`."""
    files, scripted = _through("plan")
    if design is not None:
        files[DESIGN_PATH] = design
    files[f"{BRANCH_CHANGE}/tl_instruction.md"] = _instruction(*numbers)
    scripted.commits[KEY] = list(commits)
    processes = FakeProcesses()
    build(FakeFiles(files), git=git or scripted, processes=processes).start(
        instance_root=INSTANCE, product_path=product_path, project=PROJECT, core_dir=CORE,
        shim_dir=LOGS)
    return processes.launched[-1]


_HEAD = [SKILL_LAUNCHER, "development-implementation", PROJECT, KEY]


def test_a_walk_halted_on_a_missing_marker_re_enters_at_implementation():
    commits = [_task(3, "red"), _task(2, "green"), _task(2, "red"), _task(1, "green"),
               _task(1, "red")]

    assert _launched_after(commits) == [*_HEAD, "2"]


def test_a_start_with_no_task_commit_passes_no_after():
    assert _launched_after([]) == _HEAD


def test_a_start_with_every_task_landed_passes_the_last_task():
    commits = [_task(number, "green") for number in (5, 4, 3, 2, 1)]

    assert _launched_after(commits) == [*_HEAD, "5"]


def test_plain_and_refactor_commits_land_a_task_and_a_red_only_task_does_not():
    commits = [_task(3, "red"), _task(2, "refactor", form="task-{n}", slug=""),
               _task(1, slug="x")]

    assert _launched_after(commits) == [*_HEAD, "2"]


def test_a_commit_with_an_unstated_suffix_does_not_land_its_task():
    commits = [_task(4, "green except the real bundle (CP-15 halt)"), _task(4, "red"),
               _task(3, "green"), _task(2, "green"), _task(1, "green")]

    assert _launched_after(commits, numbers=(1, 2, 3, 4, 5, 6)) == [*_HEAD, "3"]


def test_a_deferred_suffix_does_not_land_its_task():
    commits = [_task(3, "deferred"), _task(3, "red"), _task(2, "green"), _task(1, "green")]

    assert _launched_after(commits) == [*_HEAD, "2"]


@pytest.mark.parametrize("commits, numbers, expected", [
    ([_task(12, "green")], (1, 12), []),
    ([_task(1, "green")], (12,), []),
], ids=["task-12-does-not-land-task-1", "heading-task-12-is-not-task-1"])
def test_task_numbers_in_subjects_and_headings_are_whole_tokens(commits, numbers, expected):
    assert _launched_after(commits, numbers) == [*_HEAD, *expected]


def test_pause_and_marker_subjects_are_not_task_commits():
    # A start with a marker on the branch enters past implementation, so the marker is read at the
    # reader; the pause is read through a start, which is where a branch holding one gets here.
    disk = reader(files={f"{BRANCH_CHANGE}/tl_instruction.md": _instruction(1, 2, 3)},
                  git=FakeGit(commits={KEY: [MARKER, _pause(3)]}))

    assert disk.resume_after(layout(), PRODUCT) is None
    assert _launched_after([_pause(3), _task(1, "green")]) == [*_HEAD, "1"]


def test_an_unreadable_instruction_reads_no_resume_point():
    disk = reader(files={}, git=FakeGit(commits={KEY: [_task(1, "green")]}))

    assert disk.resume_after(layout(), PRODUCT) is None


def test_an_instruction_listing_no_task_reads_no_resume_point():
    disk = reader(files={f"{BRANCH_CHANGE}/tl_instruction.md": "# nothing to do\n"},
                  git=FakeGit(commits={KEY: [_task(1, "green")]}))

    assert disk.resume_after(layout(), PRODUCT) is None


def test_a_start_reads_landing_commits_from_an_external_product_repo():
    git = FakeGit(repos={PRODUCT: {KEY: [_task(2, "green"), _task(1, "green")]},
                         INSTANCE: {KEY: []}})

    assert _launched_after([], git=git) == [*_HEAD, "2"]


def _current_task(commits: list, numbers=(1, 2, 3, 4, 5), *, git=None,
                  product_path: str = "") -> tuple[int, int] | None:
    """What the reader says a developer run is on, for a branch holding `commits` (newest first)
    over an instruction listing `numbers`."""
    disk = reader(files={f"{BRANCH_CHANGE}/tl_instruction.md": _instruction(*numbers)},
                  git=git or FakeGit(commits={KEY: list(commits)}))
    return disk.current_task(layout(), product_path)


@pytest.mark.parametrize("commits, expected", [
    ([], (1, 5)),
    ([_task(1, "red")], (1, 5)),
    ([_task(2, "red"), _task(1, "green"), _task(1, "red")], (2, 5)),
    ([_task(3, "refactor"), _task(3, "green"), _task(2), _task(1, "green")], (4, 5)),
    ([_pause(2), _task(2, "green"), _task(1, "green")], (3, 5)),
], ids=["nothing-committed", "a-red-is-not-past-its-task", "a-green-moves-to-the-next",
        "plain-and-refactor-land", "a-pause-is-not-a-task"])
def test_the_current_task_is_the_one_after_the_last_landed(commits, expected):
    assert _current_task(commits) == expected


def test_a_deferred_task_is_behind_the_run():
    commits = [_task(2, "deferred"), _task(2, "red"), _task(1, "green")]

    assert _current_task(commits) == (3, 5)


def test_a_task_skipped_past_does_not_hold_the_count_back():
    # Task 2 deferred with only its red: once task 3 lands, the run is on task 4.
    commits = [_task(3, "green"), _task(2, "red"), _task(1, "green")]

    assert _current_task(commits) == (4, 5)


def test_the_current_task_is_a_place_in_plan_order_not_a_task_number():
    commits = [_task(30, "green")]

    assert _current_task(commits, numbers=(10, 20, 30, 40)) == (4, 4)


def test_a_task_heading_written_twice_is_counted_once():
    assert _current_task([_task(1, "green")], numbers=(1, 2, 2, 3)) == (2, 3)


def test_every_task_behind_the_run_reads_no_current_task():
    commits = [MARKER, _task(2, "green"), _task(1, "green")]

    assert _current_task(commits, numbers=(1, 2)) is None


@pytest.mark.parametrize("files", [{}, {f"{BRANCH_CHANGE}/tl_instruction.md": "# nothing\n"}],
                         ids=["unreadable", "no-task-heading"])
def test_an_instruction_with_no_task_reads_no_current_task(files):
    disk = reader(files=files, git=FakeGit(commits={KEY: [_task(1, "green")]}))

    assert disk.current_task(layout(), "") is None


def test_the_current_task_reads_an_external_product_repo():
    git = FakeGit(repos={PRODUCT: {KEY: [_task(1, "green")]}, INSTANCE: {KEY: []}})

    assert _current_task([], git=git, product_path=PRODUCT) == (2, 5)


@pytest.mark.parametrize("product_path, read_from", [
    ("/instance-other", "product"),
    ("/instance/product", "instance"),
], ids=["a-sibling-sharing-the-instance-prefix-is-external", "a-folder-inside-is-not"])
def test_the_product_repo_is_read_only_when_the_product_lies_outside_the_instance(
        product_path, read_from):
    landed = [_task(2, "green"), _task(1, "green")]
    git = FakeGit(repos={product_path: {KEY: landed if read_from == "product" else []},
                         INSTANCE: {KEY: landed if read_from == "instance" else []}})

    assert _launched_after([], git=git, product_path=product_path) == [*_HEAD, "2"]


@pytest.mark.parametrize("active", [[], ["open"], ["first", "second"]])
def test_list_open_changes_cli_uses_request_files_and_preserves_residue(tmp_path, active):
    import json
    import subprocess
    import sys

    root = tmp_path / "instance"
    base = root / "system/projects/tracker/journey/tobiishi"
    for relative in ["sealed/halt_report.md", "trail/change_request.md",
                     "trail/old/change_request.md", "drop/change_request.md",
                     "drop/abandoned/change_request.md"]:
        path = base / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("evidence")
    for key in active:
        path = base / key / "change_request.md"
        path.parent.mkdir(parents=True)
        path.write_text("request")
    before = {str(p.relative_to(root)): p.read_bytes() for p in root.rglob("*") if p.is_file()}
    result = subprocess.run(
        [sys.executable, cd.__file__, "--list-open-changes", "--instance-root", str(root),
         "--project", "tracker"], capture_output=True, text=True, check=False,
    )
    assert result.returncode == 0, result.stderr
    assert json.loads(result.stdout) == sorted(active)
    assert {str(p.relative_to(root)): p.read_bytes()
            for p in root.rglob("*") if p.is_file()} == before


def test_list_open_changes_requires_project_and_instance(capsys):
    assert cd.main(["--list-open-changes"]) == 2
    assert "--instance-root" in capsys.readouterr().err


def test_list_open_changes_cannot_start_a_chain(capsys):
    assert cd.main(["--list-open-changes", "--start", "/unused"]) == 2
    assert "mutually exclusive" in capsys.readouterr().err


def test_discovery_does_not_treat_unlistable_directory_as_empty(tmp_path):
    base = tmp_path / "system/projects/tracker/journey/tobiishi"
    base.parent.mkdir(parents=True)
    base.write_text("not a directory")
    with pytest.raises(NotADirectoryError):
        cd.DiskReader(files=cd.Files(), git=cd.Git()).open_change_keys(str(tmp_path), "tracker")


def test_discovery_allows_a_missing_journey_directory(tmp_path):
    assert cd.DiskReader(files=cd.Files(), git=cd.Git()).open_change_keys(
        str(tmp_path), "tracker") == []


# Owner-started recovery retains the stop until a developer produces a new marker.
def _stopped_deferred_change():
    files, git = _through("code-integrity")
    files[f"{SHUKUBA}/2026-09-15_due-dates.md"] = "station"
    files[f"{BRANCH_CHANGE}/code-integrity-report.md"] = "Integrity: stopped\n"
    files[f"{BRANCH_CHANGE}/tl_instruction.md"] = (
        "### Task 1: store\n### Task 2: route\n")
    git.bodies[MARKER[0]] = (
        "Suite: red\nLanguage resolution:\n- Python\n"
        "Deferred: task 2 — unfinished route tests — tl_instruction.md\n"
        "Failing: tests/test_route.py::test_return — task 2\n"
        f"\n{ENVIRONMENT_LINE}\n")
    git.commits[KEY].append(("task-one", "developer: task 1 store — green"))
    return FakeFiles(files), git


def test_explicit_restart_of_rejected_deferral_enters_developer_without_editing_evidence():
    files, git = _stopped_deferred_change()
    processes = FakeProcesses()
    engine = build(files, git=git, processes=processes, steps=cd.WALK_STEPS)
    report = files.read_text(f"{BRANCH_CHANGE}/code-integrity-report.md")

    assert engine.describe(instance_root=INSTANCE, project=PROJECT).entry == "implementation"
    assert STATE not in files.files
    start(engine)

    assert processes.launched == [
        [SKILL_LAUNCHER, "development-implementation", PROJECT, KEY, "1"]]
    assert files.read_text(f"{BRANCH_CHANGE}/code-integrity-report.md") == report
    assert git.commits[KEY][0] == MARKER


def _reclosed_after_the_stop():
    """The stopped deferral, then the integrity commit that wrote the stop, then a re-close: a
    newer closing marker made after the developer put the blocked case in the tree."""
    files, git = _stopped_deferred_change()
    # The subject need not name the key: integrity's subjects do not always (CP review, 2026-10-13).
    git.commits[KEY].insert(0, ("integrity-stop", "code-integrity: stream labels — stopped"))
    git.commits[KEY].insert(0, ("reclose", f"developer: {KEY} — implementation complete"))
    git.bodies["reclose"] = git.bodies[MARKER[0]]
    git.touched[(KEY, f"{CHANGE_REL}/code-integrity-report.md")] = "integrity-stop"
    return files, git


def test_a_reclose_after_the_stop_reenters_code_integrity():
    """A start after the developer re-closed over a stopped integrity verdict runs integrity
    again: the newest marker postdates the report, so the unfinished work it asked for is done.
    Before, every start re-entered implementation and spent a developer run on a re-close that
    had already happened (a satellite walk, 2026-10-13)."""
    files, git = _reclosed_after_the_stop()
    processes = FakeProcesses()
    engine = build(files, git=git, processes=processes, steps=cd.WALK_STEPS)

    assert engine.describe(instance_root=INSTANCE, project=PROJECT).entry == "code-integrity"
    start(engine)

    assert processes.launched[0][1] == "development-code-integrity"


def test_a_report_no_branch_commit_wrote_still_reenters_implementation():
    """Fail safe: with no commit on the branch known to have written the report, a newer marker
    proves nothing, and the start keeps sending the developer back."""
    files, git = _reclosed_after_the_stop()
    del git.touched[(KEY, f"{CHANGE_REL}/code-integrity-report.md")]
    engine = build(files, git=git, processes=FakeProcesses(), steps=cd.WALK_STEPS)

    assert engine.describe(instance_root=INSTANCE, project=PROJECT).entry == "implementation"


def test_a_marker_older_than_the_stop_still_reenters_implementation():
    files, git = _stopped_deferred_change()
    git.commits[KEY].insert(0, ("integrity-stop", f"code-integrity: {KEY} — stopped"))
    git.touched[(KEY, f"{CHANGE_REL}/code-integrity-report.md")] = "integrity-stop"
    engine = build(files, git=git, processes=FakeProcesses(), steps=cd.WALK_STEPS)

    assert engine.describe(instance_root=INSTANCE, project=PROJECT).entry == "implementation"


def test_restarted_developer_cannot_reuse_the_rejected_marker():
    files, git = _stopped_deferred_change()
    processes = FakeProcesses()
    engine = build(files, git=git, processes=processes, steps=cd.WALK_STEPS)
    start(engine)

    engine.advance("implementation", "completed")

    assert saved(files)["ended"] == "halted"
    assert "new developer closing marker" in saved(files)["ended_reason"]
    assert len(processes.launched) == 1


def test_repaired_marker_requires_integrity_again_before_any_audit():
    files, git = _stopped_deferred_change()
    processes = FakeProcesses()
    engine = build(files, git=git, processes=processes, steps=cd.WALK_STEPS)
    start(engine)
    replacement = ("new-marker", MARKER[1])
    git.commits[KEY].insert(0, replacement)
    git.bodies[replacement[0]] = MARKER_BODY

    engine.advance("implementation", "completed")

    assert [args[1] for args in processes.launched] == [
        "development-implementation", "changelog-line"]
    assert saved(files)["marker"] == "new-marker"
    assert saved(files)["deferrals"] == []
    engine.advance("changelog", "completed")
    engine.advance("code-integrity", "completed")
    assert saved(files)["ended"] == "halted"
    assert saved(files)["ended_reason"] == "stopped at code-integrity: integrity-stopped"
    assert len(processes.launched) == 3


def test_repaired_change_with_new_integrity_pass_can_reach_audits():
    files, git = _stopped_deferred_change()
    processes = FakeProcesses()
    engine = build(files, git=git, processes=processes, steps=cd.WALK_STEPS)
    start(engine)
    git.commits[KEY].insert(0, ("repaired", MARKER[1]))
    git.bodies["repaired"] = MARKER_BODY
    engine.advance("implementation", "completed")
    land(files, git, "changelog")
    engine.advance("changelog", "completed")
    files.write_text(f"{BRANCH_CHANGE}/code-integrity-report.md", PASSING_REPORT)

    engine.advance("code-integrity", "completed")
    files.write_text(f"{BRANCH_CHANGE}/security-report.md", PASSING_SECURITY_REPORT)
    engine.advance("security", "completed")

    assert [args[1] for args in processes.launched] == [
        "development-implementation", "changelog-line", "development-code-integrity",
        "development-security", *("development-audit" for _ in PRODUCERS)]
    assert saved(files)["ended"] is None


def test_restarted_developer_can_pause_after_an_inherited_marker():
    files, git = _stopped_deferred_change()
    processes = FakeProcesses()
    engine = build(files, git=git, processes=processes, steps=cd.WALK_STEPS)
    start(engine)
    git.commits[KEY].insert(0, (
        "pause", f"developer: {KEY} — implementation paused after task 1"))

    engine.advance("implementation", "completed")

    assert saved(files)["ended"] is None
    assert len(processes.launched) == 2
    assert processes.launched[-1] == [
        SKILL_LAUNCHER, "development-implementation", PROJECT, KEY, "1"]


# --- a pause is read only where it ended the run (CP-182..CP-186) ------------------------------
#
# A pause stands as the run's end only while it is the newest developer commit: any `developer:`
# subject of this change's above it, on the instance branch or (by author time) on an external
# product's, buries it. A buried pause is history, and the run goes the way a bare end goes.


IN_REPO_PRODUCT = f"{INSTANCE}/product"
MISSING_MARKER_HALT = (f"stopped at implementation: no developer closing marker commit on {KEY} "
                       "after the run ended")
# A branch whose newest developer commit is a task commit above an older pause (spec, Examples).
BURIED_PAUSE = [_task(4, "green"), _pause(3), _task(3, "green"), _task(2, "green"),
                _task(1, "green")]


def _walk_started_on(commits: list, numbers=(1, 2, 3, 4, 5),
                     product_path: str = IN_REPO_PRODUCT) -> Walk:
    """A walk started at implementation over a branch that already holds `commits`."""
    disk, git = _through("plan")
    disk[f"{BRANCH_CHANGE}/tl_instruction.md"] = _instruction(*numbers)
    git.commits[KEY] = list(commits)
    walk = Walk.__new__(Walk)
    walk.files, walk.git = FakeFiles(disk), git
    walk.processes, walk.notifier, walk.lock = FakeProcesses(), FakeNotifier(), FakeLock()
    start(walk.engine(), product_path=product_path)
    return walk


def _relaunched_after_a_pause_then_task_4() -> Walk:
    """In-repo: tasks 1-3 land, the run pauses after 3 and is relaunched with `3`, and the
    relaunched run lands task 4 and ends with neither marker nor pause (request item 1)."""
    walk = Walk(through="plan", product_path=IN_REPO_PRODUCT)
    walk.files.write_text(f"{BRANCH_CHANGE}/tl_instruction.md", _instruction(1, 2, 3, 4, 5))
    walk.git.commits[KEY] = [_pause(3), _task(3, "green"), _task(2, "green"), _task(1, "green")]
    walk.advance("implementation")
    assert walk.processes.launched[-1] == [*_HEAD, "3"]
    walk.git.commits[KEY].insert(0, _task(4, "green"))
    return walk


def _spend_the_recovery(walk: Walk) -> None:
    state = walk.state
    state["marker_recoveries"] = 1
    walk.files.write_text(STATE, json.dumps(state))


def test_a_relaunched_run_that_lands_a_task_and_ends_bare_halts_on_the_missing_marker():
    walk = _relaunched_after_a_pause_then_task_4()
    _spend_the_recovery(walk)
    launched_before = len(walk.processes.launched)

    walk.advance("implementation")

    assert walk.state["ended"] == "halted"
    assert walk.state["ended_reason"] == MISSING_MARKER_HALT
    assert "no progress" not in walk.state["ended_reason"]
    assert "last pause" not in walk.state["ended_reason"]
    assert len(walk.processes.launched) == launched_before


def test_a_relaunched_run_that_lands_a_task_and_ends_bare_recovers_once_from_the_task_after_it():
    walk = _relaunched_after_a_pause_then_task_4()

    walk.advance("implementation")

    assert walk.state["ended"] is None
    assert walk.processes.launched[-1] == [*_HEAD, "4", "3"]
    assert walk.state["pending"] == {
        "implementation-recovery": {"step": "implementation", "audited": None,
                                    "identity": identity_file("implementation-recovery"),
                                    "checkout_before": []}}
    assert walk.state["marker_recoveries"] == 1
    assert walk.notifier.messages[-1].endswith("missing developer closing marker — recovering once")


def test_a_fresh_walk_does_not_relaunch_after_a_pause_a_task_commit_has_passed():
    walk = _walk_started_on(BURIED_PAUSE)
    assert walk.processes.launched[-1] == [*_HEAD, "4", "3"]

    walk.advance("implementation")

    # The resume position is the first number after the key; the second is the checked tasks.
    assert all(argv[len(_HEAD):len(_HEAD) + 1] != ["3"] for argv in walk.processes.launched)
    assert walk.processes.launched[-1] == [*_HEAD, "4", "3"]
    assert list(walk.state["pending"]) == ["implementation-recovery"]
    assert walk.state["paused_after"] is None


def test_a_failed_run_over_a_buried_pause_resumes_from_the_newest_landed_task():
    walk = _walk_started_on(BURIED_PAUSE)

    walk.advance("implementation", "failed")

    assert walk.processes.launched[-1] == [*_HEAD, "4", "3"]
    assert walk.state["failure_resumes"] == 1
    # The resume position is the first number after the key; the second is the checked tasks.
    assert all(argv[len(_HEAD):len(_HEAD) + 1] != ["3"] for argv in walk.processes.launched)


@pytest.mark.parametrize("above", [
    _task(4, "red"),
    ("e1", "developer: the derived edge cases, each proved by mutation"),
    _task(4, "green"),
], ids=["red-task", "task-less", "green-task"])
def test_a_developer_commit_above_the_pause_is_not_a_pause(above):
    git = FakeGit(commits={KEY: [above, _pause(3), *TASK_COMMITS]})

    assert reader(git=git).paused_after(layout(), IN_REPO_PRODUCT) is None


def test_a_red_task_commit_above_the_pause_takes_the_recovery_not_the_pause():
    walk = _walk_started_on([_task(4, "red"), _pause(3), _task(3, "green"), _task(2, "green"),
                             _task(1, "green")])

    walk.advance("implementation")

    assert list(walk.state["pending"]) == ["implementation-recovery"]
    assert walk.state["marker_recoveries"] == 1
    assert walk.state["paused_after"] is None
    assert not any(message.endswith("paused after task 3 — resuming")
                   for message in walk.notifier.messages)


def test_another_changes_developer_commit_above_the_pause_does_not_bury_it():
    other = ("o4", "developer: task 4 2026-09-21_other-change tidy — green")
    git = FakeGit(commits={KEY: [other, _pause(3), *TASK_COMMITS]})

    assert reader(git=git).paused_after(layout(), IN_REPO_PRODUCT) == 3


def test_a_commit_that_is_not_the_developers_above_the_pause_does_not_bury_it():
    """Only a `developer:` subject says the developer went on working (CP-182). A merge from
    `main`, or anyone else's commit, above the pause leaves it the run's end."""
    merge = ("m1", f"Merge branch 'main' into {KEY}")
    git = FakeGit(commits={KEY: [merge, _pause(3), *TASK_COMMITS]})

    assert reader(git=git).paused_after(layout(), IN_REPO_PRODUCT) == 3


def test_a_product_branch_task_commit_after_the_instance_pause_buries_it():
    walk = Walk(through="plan")
    walk.files.write_text(f"{BRANCH_CHANGE}/tl_instruction.md", _instruction(1, 2, 3, 4, 5))
    walk.git.repos[INSTANCE] = {KEY: [_pause(3)]}
    walk.git.repos[PRODUCT] = {KEY: [_task(3, "green"), _task(2, "green"), _task(1, "green")]}
    walk.git.times.update({_pause(3)[0]: 100, "t3-green": 90, "t2-green": 80, "t1-green": 70})
    walk.advance("implementation")
    assert walk.processes.launched[-1] == [*_HEAD, "3"]
    walk.git.repos[PRODUCT][KEY].insert(0, _task(4, "green"))
    walk.git.times["t4-green"] = 200
    _spend_the_recovery(walk)

    walk.advance("implementation")

    assert walk.state["ended"] == "halted"
    assert walk.state["ended_reason"] == MISSING_MARKER_HALT
    assert "no progress" not in walk.state["ended_reason"]


def test_an_instance_branch_developer_commit_after_the_pause_buries_it_for_an_external_product():
    above = ("e1", "developer: the derived edge cases, each proved by mutation")
    git = FakeGit(repos={INSTANCE: {KEY: [above, _pause(3)]}, PRODUCT: {KEY: []}})

    assert reader(git=git).paused_after(layout(), PRODUCT) is None


@pytest.mark.parametrize("product_commits, times", [
    ([_task(3, "green"), _task(2, "green")], {"9a75e0": 100, "t3-green": 90, "t2-green": 80}),
    ([_task(4, "green"), _task(3, "green")], {"9a75e0": 100, "t4-green": 100, "t3-green": 90}),
    ([_task(4, "green"), _task(3, "green")], {"9a75e0": 100, "t3-green": 90}),
    ([_task(4, "green")], {"t4-green": 200}),
    ([("o4", "developer: task 4 2026-09-21_other-change tidy — green")], {"9a75e0": 100,
                                                                          "o4": 200}),
    ([("m1", f"Merge branch 'main' into {KEY}")], {"9a75e0": 100, "m1": 200}),
], ids=["all-before", "tie", "product-time-unread", "pause-time-unread", "another-change",
        "not-the-developer"])
def test_an_external_pause_stands_unless_a_product_commit_is_strictly_later(product_commits, times):
    git = FakeGit(repos={INSTANCE: {KEY: [_pause(3)]}, PRODUCT: {KEY: list(product_commits)}},
                  times=times)

    assert reader(git=git).paused_after(layout(), PRODUCT) == 3


def test_a_failed_external_run_over_a_buried_pause_resumes_from_the_product_branch():
    """External: the instance pause is buried by a product-branch task authored after it, so it
    owns no resume, and the failure resume reads the product branch's newest landed task."""
    walk = Walk(through="plan")
    walk.git.repos[INSTANCE] = {KEY: [_pause(3)]}
    walk.git.repos[PRODUCT] = {KEY: [_task(4, "green"), _task(3, "green"), _task(2, "green"),
                                     _task(1, "green")]}
    walk.git.times.update({_pause(3)[0]: 100, "t4-green": 200, "t3-green": 90, "t2-green": 80,
                           "t1-green": 70})

    walk.advance("implementation", "failed")

    assert walk.processes.launched[-1] == [*_HEAD, "4", "3"]
    assert walk.state["failure_resumes"] == 1


def test_a_failed_in_repo_run_resumes_past_a_pause_buried_under_an_unlanded_task():
    """The one-repo loop reads newest first, so a `red` task commit above the pause used to reach
    the pause before any landed task and decline the resume. A buried pause owns nothing
    (CP-184): the newest landed task beneath it is what the resume passes."""
    walk = _walk_started_on([_task(4, "red"), _pause(3), _task(3, "green"), _task(2, "green"),
                             _task(1, "green")])

    assert len(walk.processes.launched) == 1

    walk.advance("implementation", "failed")

    assert len(walk.processes.launched) == 2
    assert walk.processes.launched[-1] == [*_HEAD, "3"]
    assert walk.state["failure_resumes"] == 1
    assert walk.state["ended"] is None


@pytest.mark.parametrize("product_path", [IN_REPO_PRODUCT, PRODUCT], ids=["in-repo", "external"])
def test_a_failed_run_that_ended_on_its_pause_resumes_after_the_pause(product_path):
    """CP-182 holds "whether it finished or was reported `failed`": a failed run whose end is
    its pause resumes after that pause's `N` — 4 here, a task the run deferred — never after 3,
    the newest landed task beneath it, which is the resume of a run that ended on no pause."""
    commits = [_pause(4), _task(4, "deferred"), _task(3, "green"), _task(2, "green"),
               _task(1, "green")]
    walk = _walk_started_on(commits, product_path=product_path)
    if product_path == PRODUCT:
        walk.git.repos[INSTANCE] = {KEY: [_pause(4)]}
        walk.git.repos[PRODUCT] = {KEY: commits[1:]}
        walk.git.times.update({"9a75e0": 100, "t4-deferred": 95, "t3-green": 90, "t2-green": 80,
                               "t1-green": 70})

    walk.advance("implementation", "failed")

    assert walk.processes.launched[-1] == [*_HEAD, "4"]
    assert walk.state["failure_resumes"] == 1
    assert walk.state["ended"] is None


@pytest.mark.parametrize("later", [
    _task(4, "red"),
    ("e1", "developer: the derived edge cases, each proved by mutation"),
    _task(4, "green"),
], ids=["red-task", "task-less", "green-task"])
def test_any_product_branch_developer_commit_authored_after_the_pause_buries_it(later):
    """CP-182: "the developer's commits on the product's branch count as well as those on the
    instance branch", and a developer commit is any `developer:` subject — not only a landed
    task. One authored a second after the instance pause buries it."""
    git = FakeGit(repos={INSTANCE: {KEY: [_pause(3)]},
                         PRODUCT: {KEY: [later, _task(3, "green")]}},
                  times={"9a75e0": 100, later[0]: 101, "t3-green": 90})

    assert reader(git=git).paused_after(layout(), PRODUCT) is None


# --- guards for two resume behaviours that already hold (CP-185, CP-187) ----------------------


def test_a_pause_subject_is_never_counted_as_a_landed_task_at_a_start():
    """Request item 3 (CP-185): tasks 1 and 2 landed, the pause after 3 above them, instruction
    1-3 — the start launches `2`. It guards `_landed_tasks` counting a pause's `N` as landed:
    every task would land here and the launch would end `3`. The older guard,
    `test_pause_and_marker_subjects_are_not_task_commits`, passes with that rule broken, because
    over its instruction of five a landed task 3 still leaves task 2 the first unlanded."""
    commits = [_pause(3), _task(2, "green"), _task(1, "green")]

    assert _launched_after(commits, numbers=(1, 2, 3)) == [*_HEAD, "2"]


def test_a_pause_after_the_last_task_relaunches_and_the_walk_seals():
    """Request item 4 (CP-187): a pause after the instruction's last task is relaunched like any
    other, and the run it relaunches closes the change — no task left after `N` is not a halt."""
    walk = Walk(through="plan")
    walk.files.write_text(f"{BRANCH_CHANGE}/tl_instruction.md", _instruction(1, 2, 3))
    walk.git.commits[KEY] = [_pause(3), _task(3, "green"), _task(2, "green"), _task(1, "green")]

    walk.advance("implementation")

    assert walk.processes.launched[-1] == [*_HEAD, "3"]
    assert walk.notifier.messages[-1].endswith("paused after task 3 — resuming")
    walk.git.commits[KEY].insert(0, MARKER)
    walk.git.bodies[MARKER[0]] = MARKER_BODY
    walk.advance("implementation")
    assert walk.state["ended"] is None
    land(walk.files, walk.git, "changelog")
    walk.advance("changelog")
    land(walk.files, walk.git, "code-integrity")
    walk.advance("code-integrity")
    land(walk.files, walk.git, "security")
    walk.advance("security")
    for audited in PRODUCERS:
        land(walk.files, walk.git, "audit", audited)
        walk.advance(f"audit-{audited}")
        assert walk.state["ended"] is None
    land(walk.files, walk.git, "seal")
    walk.advance("seal")

    assert walk.state["ended"] == "sealed", walk.state.get("ended_reason")
    assert walk.skills_launched == ["development-implementation", "development-implementation",
                                    "changelog-line", "development-code-integrity",
                                    "development-security",
                                    *("development-audit" for _ in PRODUCERS), "tobiishi-seal"]


# --- a resumed run checks only what no earlier one checked, and the close is never capped ------
#
# `development-implementation/prompts/resume.md`: a resumed run checks the landed tasks before it
# builds a later one. A task landing after a pause of `N`, numbered above `N`, is the proof the run
# resumed there finished that check, so tasks 1–`N` need no second one. Without this, every resume
# checked every landed task again, the last resume cost the most, and a run with only the close left
# spent its cap on the check and paused on the same task — the halt of 2026-11-27, in two walks.


def _landed(*numbers: int) -> list[tuple[str, str]]:
    """A landing commit per number, newest first as `commits_ahead` lists them, each sha unique."""
    return [(f"land-{number}", f"developer: task {number} x — green") for number in numbers]


def test_a_relaunch_names_the_tasks_a_resumed_run_already_checked():
    walk = Walk(through="plan")
    walk.files.write_text(f"{BRANCH_CHANGE}/tl_instruction.md", _instruction(1, 2, 3, 4, 5, 6))
    walk.git.commits[KEY] = [_pause(4, "p4"), *_landed(4, 3), _pause(2, "p2"), *_landed(2),
                             _pause(1, "p1"), *_landed(1)]

    walk.advance("implementation")

    assert walk.processes.launched[-1] == [*_HEAD, "4", "2"]


def test_a_first_relaunch_names_no_checked_tasks():
    walk = Walk(through="plan")
    walk.files.write_text(f"{BRANCH_CHANGE}/tl_instruction.md", _instruction(1, 2, 3, 4))
    walk.git.commits[KEY] = [_pause(2, "p2"), *_landed(2, 1)]

    walk.advance("implementation")

    assert walk.processes.launched[-1] == [*_HEAD, "2"]


def test_a_task_relanded_at_or_below_the_pause_is_no_proof_of_the_check():
    """A run that reopens task 2 while checking lands it again above the pause of 2; that landing
    comes before its check is finished, so only a task above the pause's number proves the check."""
    walk = Walk(through="plan")
    walk.files.write_text(f"{BRANCH_CHANGE}/tl_instruction.md", _instruction(1, 2, 3, 4))
    walk.git.commits[KEY] = [_pause(2, "p2b"), ("reland-2", "developer: task 2 x — green"),
                             _pause(2, "p2"), *_landed(2, 1)]

    assert reader(walk.files.files, walk.git).checked_through(layout(), PRODUCT) == 0


def test_a_restarted_walk_reads_the_checked_tasks_off_the_branch():
    """The case both halted walks are in: every task landed, the last two pauses on the same task,
    and the walk started afresh — no state remembers the earlier launches, the branch does."""
    commits = [_pause(5, "p5b"), _pause(5, "p5"), *_landed(5, 4, 3), _pause(2, "p2"),
               *_landed(2), _pause(1, "p1"), *_landed(1)]

    assert _launched_after(commits) == [*_HEAD, "5", "2"]


@pytest.mark.parametrize("times, checked", [
    ({"p3": 100, "land-4": 200}, 3),
    ({"p3": 100, "land-4": 100}, 0),
    ({"p3": 100}, 0),
], ids=["landing-strictly-later", "tie", "landing-time-unread"])
def test_an_external_products_check_is_read_by_author_time(times, checked):
    git = FakeGit(repos={INSTANCE: {KEY: [_pause(3, "p3")]}, PRODUCT: {KEY: _landed(4, 3, 2, 1)}},
                  times=times)

    assert reader(git=git).checked_through(layout(), PRODUCT) == checked


def test_a_run_with_no_task_left_is_launched_without_the_cap():
    walk = Walk(through="plan")
    walk.files.write_text(f"{BRANCH_CHANGE}/tl_instruction.md", _instruction(1, 2, 3))
    walk.git.commits[KEY] = [_pause(3), *_landed(3, 2, 1)]

    walk.advance("implementation")

    assert walk.processes.launched[-1] == [*_HEAD, "3"]
    assert CAP_VARIABLE not in walk.processes.calls[-1]["env"]


def test_a_run_with_a_task_left_keeps_the_cap():
    walk = Walk(through="plan")
    walk.files.write_text(f"{BRANCH_CHANGE}/tl_instruction.md", _instruction(1, 2, 3, 4))
    walk.git.commits[KEY] = [_pause(3), *_landed(3, 2, 1)]

    walk.advance("implementation")

    assert walk.processes.calls[-1]["env"][CAP_VARIABLE] == str(cd.DEFAULT_CONTEXT_CAP)


def test_a_task_deferred_is_not_a_task_left():
    walk = Walk(through="plan")
    walk.files.write_text(f"{BRANCH_CHANGE}/tl_instruction.md", _instruction(1, 2, 3))
    walk.git.commits[KEY] = [_pause(2), ("def-3", "developer: task 3 x — deferred"),
                             *_landed(2, 1)]

    walk.advance("implementation")

    assert CAP_VARIABLE not in walk.processes.calls[-1]["env"]


def test_a_task_landed_again_after_a_proved_pause_is_checked_again():
    """The run resumed after the pause of 5 reopened task 2 and built it anew, then landed 6: tasks
    1–5 were checked, but task 2's new code by no run that did not build it, so the next run is
    told only task 1 is checked."""
    walk = Walk(through="plan")
    walk.files.write_text(f"{BRANCH_CHANGE}/tl_instruction.md", _instruction(1, 2, 3, 4, 5, 6, 7))
    walk.git.commits[KEY] = [_pause(6, "p6"), *_landed(6),
                             ("reland-2", "developer: task 2 x — green"),
                             _pause(5, "p5"), *_landed(5, 4, 3, 2, 1)]

    walk.advance("implementation")

    assert walk.processes.launched[-1] == [*_HEAD, "6", "1"]


def test_a_task_reopened_but_not_yet_landed_again_is_checked_again():
    walk = Walk(through="plan")
    walk.files.write_text(f"{BRANCH_CHANGE}/tl_instruction.md", _instruction(1, 2, 3, 4, 5, 6, 7))
    walk.git.commits[KEY] = [_pause(6, "p6"), *_landed(6), ("red-2", "developer: task 2 x — red"),
                             _pause(5, "p5"), *_landed(5, 4, 3, 2, 1)]

    walk.advance("implementation")

    assert walk.processes.launched[-1] == [*_HEAD, "6", "1"]


def test_no_checked_number_is_given_at_or_above_the_resume():
    """Task 2 has only its red, so a start resumes after task 1 though tasks 1–3 were checked: there
    is no range to name, and the run checks every landed task."""
    commits = [*_landed(4), _pause(3, "p3"), *_landed(3), ("red-2", "developer: task 2 x — red"),
               *_landed(1)]

    assert _launched_after(commits, numbers=(1, 2, 3, 4)) == [*_HEAD, "1"]


def test_a_start_with_every_task_landed_is_launched_without_the_cap():
    """A start or a re-entry — a re-close after integrity, a return from QA — reaches the developer
    through `_launch_step`, not a pause's relaunch, and is uncapped on the same reading."""
    files, git = _through("plan")
    files[f"{BRANCH_CHANGE}/tl_instruction.md"] = _instruction(1, 2)
    git.commits[KEY] = _landed(2, 1)
    processes = FakeProcesses()

    start(build(FakeFiles(files), git=git, processes=processes), context_cap=80000)

    assert processes.launched[-1] == [*_HEAD, "2"]
    assert CAP_VARIABLE not in processes.calls[-1]["env"]


def test_a_change_that_writes_no_plan_has_no_task_left_to_read():
    request = f"{TOBIISHI}/{KEY}/change_request.md"
    files = {request: "**Lane:** small\n", f"{BRANCH_CHANGE}/tl_instruction.md": _instruction(1)}

    assert not reader(files, FakeGit(commits={KEY: _landed(1)})).has_no_task_left(layout(), PRODUCT)


def test_a_failed_resume_that_lands_no_task_halts_naming_the_failure():
    walk = Walk(through="plan")
    walk.files.write_text(f"{BRANCH_CHANGE}/tl_instruction.md", _instruction(1, 2, 3, 4))
    walk.git.commits[KEY] = [_pause(3), *_landed(3, 2, 1)]
    walk.advance("implementation")

    walk.advance("implementation", "failed")

    assert walk.state["ended"] == "halted"
    assert walk.state["ended_reason"].endswith("because the resumed run failed first")


@pytest.mark.parametrize("plan", [None, "x"], ids=["no-plan-file", "plan-lists-no-task"])
def test_a_change_whose_work_is_not_counted_in_tasks_keeps_the_cap(plan):
    walk = Walk(through="plan")
    if plan is None:
        walk.files.files.pop(f"{BRANCH_CHANGE}/tl_instruction.md")
    else:
        walk.files.write_text(f"{BRANCH_CHANGE}/tl_instruction.md", plan)

    assert not reader(walk.files.files, walk.git).has_no_task_left(layout(), PRODUCT)


# --- the commit shape is checked too: a TDD-lane task lands only after its red commit ------------
#
# `development-implementation/prompts/build.md` § *Work and repair*, step 2, routes a task into one
# of six lanes by its gate header and its `#### Implement` marker. Only lane (e), the TDD lane, owes
# a red commit before its landing; the other five land as one plain commit. The engine reads the
# lane off the change's own `tl_instruction.md`, so these plans are written in the real heading
# shape `development-plan` writes.

_BEHAVIOURS = ("#### Behaviours to verify (developer adds tests to `tests/test_parse.py`)\n\n"
               "- `test_parse_reads_the_flag` — the flag is read\n\n")
_VERIFICATION = "#### Verification gate\n\nRun `python3 -m pytest -q`.\n\n"
_INFER = "Infer from failing tests."
# The five one-commit markers, verbatim from `development-implementation/prompts/build.md`.
_ONE_COMMIT_MARKERS = ("No spec tests — implement per project layout above.",
                       "Verified by review — no test.",
                       "Tests cannot go red.",
                       "No new tests — TDD under green",
                       "Tests are red at baseline.")


def _implement(body: str) -> str:
    return f"#### Implement\n\n{body}\n\n"


def _plan_task(number: int, *sections: str) -> str:
    """One `### Task <N>` block in the shape `development-plan` writes."""
    return (f"### Task {number}: a task (`core/tools/parse.py`)\n\n**Dependencies:** None\n\n"
            f"**What to build:** a parser.\n\n" + "".join(sections) + "---\n\n")


def _tdd_task(number: int) -> str:
    return _plan_task(number, _BEHAVIOURS, _implement(_INFER), _VERIFICATION)


def _plan(*tasks: str, tail: str = "") -> str:
    return ("# Tech Lead instruction — parse\n\n**Category:** feature\n\n## Project layout\n\n"
            "```\ncore/tools/parse.py  ← new\n```\n\n## TL Review Notes\n\n- none\n\n---\n\n"
            + "".join(tasks) + tail)


def _plan_reader(text: str | None, git=None) -> cd.DiskReader:
    files = {} if text is None else {f"{BRANCH_CHANGE}/tl_instruction.md": text}
    return reader(files, git)


def test_tdd_lane_task_with_behaviours_and_infer_implement_is_read():
    assert _plan_reader(_plan(_tdd_task(1))).tdd_lane_tasks(layout()) == [1]


def test_behaviours_heading_with_a_parenthetical_is_read():
    """Row 22: the real heading carries a parenthetical after its words; a bare one reads too."""
    bare = _plan_task(2, "#### Behaviours to verify\n\n- `test_x` — x\n\n", _implement(_INFER))

    assert _plan_reader(_plan(_tdd_task(1), bare)).tdd_lane_tasks(layout()) == [1, 2]


@pytest.mark.parametrize("marker", _ONE_COMMIT_MARKERS,
                         ids=["no-test", "review-verified", "already-green", "preserving",
                              "red-at-baseline"])
def test_each_one_commit_lane_marker_exempts_its_task(marker):
    """Rows 6–9: the Behaviours heading is kept on purpose, so the marker alone is what exempts."""
    exempt = _plan_task(1, _BEHAVIOURS, _implement(f"{marker}\nReason: already true."),
                        _VERIFICATION)

    assert _plan_reader(_plan(exempt, _tdd_task(2))).tdd_lane_tasks(layout()) == [2]


@pytest.mark.parametrize("dressed", ["`Tests cannot go red.`", "**Tests cannot go red.**",
                                     "**`No new tests — TDD under green`**"])
def test_marker_wrapped_in_backticks_or_bold_still_exempts(dressed):
    """Row 24."""
    exempt = _plan_task(1, _BEHAVIOURS, _implement(dressed), _VERIFICATION)

    assert _plan_reader(_plan(exempt)).tdd_lane_tasks(layout()) == []


def test_task_with_behaviours_but_no_implement_heading_is_in_no_lane():
    """Row 25: CP-188 reads "an `#### Implement` that carries none" — no heading, no lane."""
    headless = _plan_task(1, _BEHAVIOURS, _VERIFICATION)

    assert _plan_reader(_plan(headless)).tdd_lane_tasks(layout()) == []


def test_task_without_behaviours_is_in_no_lane():
    """Row 15."""
    bare = _plan_task(1, _implement(_INFER), _VERIFICATION)

    assert _plan_reader(_plan(bare)).tdd_lane_tasks(layout()) == []


def test_an_implement_heading_is_not_read_off_a_longer_word():
    """`#### Implementation notes` is not the `#### Implement` heading, so a task carrying only it
    has no `#### Implement` and is in no lane."""
    notes = _plan_task(1, _BEHAVIOURS, "#### Implementation notes\n\nInfer from failing tests.\n\n")

    assert _plan_reader(_plan(notes)).tdd_lane_tasks(layout()) == []


def test_a_trailing_h2_section_does_not_extend_the_last_task():
    """Row 23: the last task has no Behaviours of its own; a `## TL Review Notes` after it that
    quotes the heading must not lend it one."""
    tail = "## TL Review Notes\n\n" + _BEHAVIOURS + _implement(_INFER)
    last = _plan_task(1, _implement(_INFER), _VERIFICATION)

    assert _plan_reader(_plan(last, tail=tail)).tdd_lane_tasks(layout()) == []


def test_only_the_task_whose_own_block_holds_behaviours_is_returned():
    """Row 23: task 1's block has no Behaviours; task 2's has. A block ends at the next level-2 or
    level-3 heading, so task 2's heading is read as task 2's alone."""
    no_lane = _plan_task(1, _implement(_INFER), _VERIFICATION)

    assert _plan_reader(_plan(no_lane, _tdd_task(2))).tdd_lane_tasks(layout()) == [2]


def test_tasks_come_back_in_plan_order():
    plan = _plan(_tdd_task(3), _tdd_task(1), _tdd_task(2))

    assert _plan_reader(plan).tdd_lane_tasks(layout()) == [3, 1, 2]


def test_plan_with_no_task_heading_returns_an_empty_list():
    """Row 20."""
    assert _plan_reader(_plan()).tdd_lane_tasks(layout()) == []
    assert _plan_reader("x").tdd_lane_tasks(layout()) == []


def test_absent_plan_returns_none():
    """Row 19: absent is not empty — `None`, so the verdict can tell the two apart."""
    assert _plan_reader(None).tdd_lane_tasks(layout()) is None


def test_implement_body_ends_at_the_next_heading_of_level_four_or_higher():
    """A marker's words under `#### Verification gate`, after the Implement body, do not exempt."""
    gate = "#### Verification gate\n\nTests cannot go red.\n\n"
    task = _plan_task(1, _BEHAVIOURS, _implement(_INFER), gate)

    assert _plan_reader(_plan(task)).tdd_lane_tasks(layout()) == [1]


def test_a_hint_heading_inside_implement_does_not_lose_the_marker_before_it():
    """The real Implement body carries a `# Hint:` line after its marker (`development-plan`'s
    shape). The marker before it still exempts; a TDD body with a hint is still TDD."""
    exempt = _plan_task(1, _BEHAVIOURS, _implement("Tests cannot go red.\n\n# Hint: read it."))
    tdd = _plan_task(2, _BEHAVIOURS, _implement(f"{_INFER}\n\n# Hint: parse by heading."))

    assert _plan_reader(_plan(exempt, tdd)).tdd_lane_tasks(layout()) == [2]


def _marker_reader(*note_lines: str) -> cd.DiskReader:
    """A reader over a branch whose closing marker carries `note_lines` under its review notes."""
    body = (MARKER_BODY + "\nDeveloper Review Notes (vs tl_instruction.md):\n"
            + "".join(f"{line}\n" for line in note_lines))
    return reader(git=FakeGit(commits={KEY: [MARKER]}, bodies={MARKER[0]: body}))


def test_lane_d_note_for_a_task_relanes_it():
    """Row 10: the lane-(d) note form `development-implementation`'s `closing_commit.md`
    § *The closing commit* fixes."""
    notes = _marker_reader("- Task 1 no red (lane d) — the flag already parsed, confirmed")

    assert notes.relaned_tasks(layout()) == {1}


def test_lane_f_note_for_a_task_relanes_it():
    """A TDD-lane task whose failing tests were already on `main` re-lanes to (f), whose note is
    the same line form with its own lane words."""
    notes = _marker_reader("- Task 3 red at baseline (lane f) — 32 listed tests red before, "
                           "green after, confirmed")

    assert notes.relaned_tasks(layout()) == {3}


def test_a_lane_f_note_with_a_blank_reason_relanes_nothing():
    assert _marker_reader("- Task 3 red at baseline (lane f) — ").relaned_tasks(layout()) == set()


def test_a_note_naming_another_lane_relanes_nothing():
    """Only the two lanes whose red the developer cannot commit re-lane a task."""
    for lane in ("no red (lane c)", "red at baseline (lane d)", "no red (lane f)"):
        notes = _marker_reader(f"- Task 1 {lane} — why")

        assert notes.relaned_tasks(layout()) == set(), lane


def test_a_note_for_task_1_does_not_relane_task_10_or_11():
    """Row 11: the number is a whole token, both ways."""
    assert _marker_reader("- Task 1 no red (lane d) — why").relaned_tasks(layout()) == {1}
    assert _marker_reader("- Task 11 no red (lane d) — why").relaned_tasks(layout()) == {11}


def test_a_note_with_a_blank_reason_relanes_nothing():
    """Row 12: the line strip takes the trailing space, so no ` — ` is left to split on."""
    assert _marker_reader("- Task 1 no red (lane d) — ").relaned_tasks(layout()) == set()


def test_a_note_whose_reason_is_only_whitespace_or_emphasis_relanes_nothing():
    for reason in ("\t  ", " ", "**"):
        notes = _marker_reader(f"- Task 1 no red (lane d) — {reason}")

        assert notes.relaned_tasks(layout()) == set(), repr(reason)


def test_a_note_whose_lane_carries_a_qualifier_relanes_its_task():
    """A qualifier after the lane letter, set off by a comma or semicolon, is still the note: the
    line a satellite product's developer wrote (2026-10-12, task 15) halted the walk
    missing-red-commit while its reason stood."""
    line = ("- Task 15 no red (lane d, re-laned; the plan did not predict it) — the package was "
            "built by tasks 8-12, so the comparisons passed the moment they were written")
    assert _marker_reader(line).relaned_tasks(layout()) == {15}
    assert _marker_reader(
        "- Task 3 red at baseline (lane f; re-laned) — the listed tests were red on main"
    ).relaned_tasks(layout()) == {3}


def test_a_lane_letter_run_on_into_other_text_is_not_the_note():
    """Only a comma or semicolon opens a qualifier, so `(lane d2)` or `(lane dx)` names no lane."""
    for lane in ("(lane d2)", "(lane dx)", "(lane d re-laned)"):
        notes = _marker_reader(f"- Task 1 no red {lane} — why")

        assert notes.relaned_tasks(layout()) == set(), lane


def test_a_note_with_no_em_dash_relanes_nothing():
    assert _marker_reader("- Task 1 no red (lane d)").relaned_tasks(layout()) == set()
    assert _marker_reader("- Task 1 no red (lane d) because").relaned_tasks(layout()) == set()


def test_two_notes_relane_two_tasks():
    notes = _marker_reader("- Task 1 no red (lane d) — one", "- Task 4 no red (lane d) — four")

    assert notes.relaned_tasks(layout()) == {1, 4}


def test_a_note_quoted_inside_another_line_relanes_nothing():
    """Anchored on the note's own start: prose that mentions the form is not the note."""
    notes = _marker_reader("- Task 2 re-laned; see `- Task 1 no red (lane d) — x` above")

    assert notes.relaned_tasks(layout()) == set()


def test_no_marker_returns_an_empty_set():
    body = "- Task 1 no red (lane d) — why\n"
    unmarked = reader(git=FakeGit(commits={KEY: [("f00d", "developer: task 1 x")]},
                                  bodies={"f00d": body}))

    assert unmarked.relaned_tasks(layout()) == set()


def _shape(commits: list, tasks=(1,), repo: str = INSTANCE, git=None) -> list[int]:
    """`landed_without_red` over a branch holding `commits`, newest first."""
    scripted = git or FakeGit(commits={KEY: list(commits)})
    return reader(git=scripted).landed_without_red(repo, KEY, list(tasks))


def test_red_then_green_is_not_returned():
    """Row 1."""
    assert _shape([_task(1, "green", slug="parse"), _task(1, "red", slug="parse")]) == []


def test_one_plain_commit_is_returned():
    """Row 2."""
    assert _shape([_task(1, slug="parse")]) == [1]


def test_green_with_no_red_is_returned():
    """Row 3."""
    assert _shape([_task(1, "green")]) == [1]


def test_a_red_newer_than_the_landing_is_returned():
    """Row 4: green, then red — a red written after the task landed proves no red phase."""
    assert _shape([_task(1, "red"), _task(1, "green")]) == [1]


def test_plain_landing_then_red_then_green_is_returned():
    """Row 28: the red must be older than the task's OLDEST landing, not its newest."""
    assert _shape([_task(1, "green"), _task(1, "red"), _task(1)]) == [1]


def test_a_red_of_another_task_does_not_count():
    """Row 27."""
    assert _shape([_task(2, "red"), _task(1)], tasks=(1, 2)) == [1]


def test_task_numbers_are_whole_tokens_both_ways():
    """Row 26: the `task-<N>` form lands and reds its task; task 11's commits are never task 1's."""
    assert _shape([_task(1, "green", form="task-{n}"), _task(1, "red", form="task-{n}")]) == []
    assert _shape([_task(1, "green"), _task(11, "red")], tasks=(1, 11)) == [1]
    assert _shape([_task(11, "green"), _task(1, "red")], tasks=(1, 11)) == [11]


def test_a_task_with_no_landing_is_not_returned():
    """Row 14: only a red, or no commit at all — a missing landing is another obligation."""
    assert _shape([_task(1, "red")]) == []
    assert _shape([]) == []


def test_a_deferred_subject_is_neither_a_landing_nor_a_red():
    """Row 13, the commit half: `— deferred` does not land the task, and is not its red."""
    assert _shape([_task(1, "deferred"), _task(1, "red")]) == []
    assert _shape([_task(1, "green"), _task(1, "deferred")]) == [1]


def test_a_refactor_suffix_counts_as_a_landing():
    assert _shape([_task(1, "refactor")]) == [1]
    assert _shape([_task(1, "refactor"), _task(1, "green"), _task(1, "red")]) == []


def test_a_red_suffix_must_be_exactly_red():
    """CP-191: the last ` — ` suffix is exactly `red`; `red (partial)` is not a red commit."""
    assert _shape([_task(1, "green"), _task(1, "red (partial)")]) == [1]


def test_several_failing_tasks_come_back_ascending():
    """Row 5: each failing task once, in ascending order, whatever order the tasks arrive in."""
    commits = [_task(4), _task(2, "green"), _task(2, "red"), _task(1), _task(1, "green")]

    assert _shape(commits, tasks=(4, 1, 2, 4)) == [1, 4]


def test_only_the_tasks_asked_about_are_judged():
    assert _shape([_task(3), _task(1, "green"), _task(1, "red")], tasks=(1,)) == []


def test_the_named_repo_is_the_one_read():
    """CP-192's read: commits present in another repo are not seen."""
    git = FakeGit(repos={PRODUCT: {KEY: [_task(1)]}, INSTANCE: {KEY: []}})

    assert _shape([], repo=INSTANCE, git=git) == []
    assert _shape([], repo=PRODUCT, git=git) == [1]


# The verdict: once the closing marker lands, every judged TDD-lane task must carry a red commit
# older than its first landing, or the walk stops at `implementation` naming the tasks (CP-193).

_MISSING_RED = "stopped at implementation: missing-red-commit"
_TDD_ONE = _plan(_tdd_task(1))


def _shape_walk(plan: str | None, task_commits: list, body: str = MARKER_BODY,
                *, steps=None, product_path: str = PRODUCT) -> Walk:
    """A walk that entered at implementation, whose developer run then left `task_commits` (newest
    first) under a closing marker carrying `body`, over the branch plan `plan` (`None`: absent)."""
    walk = Walk(through="plan", product_path=product_path) if steps is None else _walk_launcher_walk()
    plan_path = f"{BRANCH_CHANGE}/tl_instruction.md"
    if plan is None:
        walk.files.files.pop(os.path.normpath(plan_path), None)
    else:
        walk.files.write_text(plan_path, plan)
    walk.git.commits[KEY] = [MARKER, *task_commits]
    walk.git.bodies[MARKER[0]] = body
    walk.advance("implementation")
    return walk


def _walk_launcher_walk() -> Walk:
    """`_shape_walk`'s world on `WALK_STEPS`: the station and change open, specs to plan
    landed."""
    walk = Walk.__new__(Walk)
    disk, walk.git = _through("plan")
    walk.files = FakeFiles({**disk, STATION: "station"})
    walk.processes, walk.notifier, walk.lock = FakeProcesses(), FakeNotifier(), FakeLock()
    walk.engine = lambda: walk_build(walk.files, git=walk.git, processes=walk.processes,
                                       notifier=walk.notifier, lock=walk.lock)
    start(walk.engine())
    assert walk.skills_launched == ["development-implementation"]
    return walk


def _passed(walk: Walk) -> bool:
    """Whether the walk went past the implementation step: the next launch is the changelog."""
    return walk.state["ended"] is None and walk.skills_launched[-1] == "changelog-line"


def test_red_then_green_advances_to_code_integrity():
    """Row 1."""
    walk = _shape_walk(_TDD_ONE, [_task(1, "green", slug="parse"), _task(1, "red", slug="parse")])

    assert _passed(walk)


def test_one_plain_commit_halts_at_implementation_naming_the_task():
    """Row 2."""
    walk = _shape_walk(_TDD_ONE, [_task(1, slug="parse")])

    assert walk.state["ended"] == "halted"
    assert walk.state["ended_reason"] == f"{_MISSING_RED} — task 1"
    assert walk.skills_launched == ["development-implementation"]
    assert walk.notifier.messages[-1].endswith(f"{_MISSING_RED} — task 1")


def test_green_with_no_red_halts():
    """Row 3."""
    walk = _shape_walk(_TDD_ONE, [_task(1, "green", slug="parse")])

    assert walk.state["ended_reason"] == f"{_MISSING_RED} — task 1"


def test_a_red_newer_than_the_landing_halts():
    """Row 4."""
    walk = _shape_walk(_TDD_ONE, [_task(1, "red"), _task(1, "green")])

    assert walk.state["ended_reason"] == f"{_MISSING_RED} — task 1"


def test_failing_tasks_are_named_once_in_ascending_order():
    """Row 5: tasks 4 and 1 each one plain commit; task 2 red then green."""
    plan = _plan(_tdd_task(4), _tdd_task(1), _tdd_task(2))
    walk = _shape_walk(plan, [_task(4), _task(2, "green"), _task(2, "red"), _task(1)])

    assert walk.state["ended_reason"] == f"{_MISSING_RED} — task 1, task 4"


_ONE_COMMIT_LANES = [
    ("no-test", _plan_task(1, _implement(_ONE_COMMIT_MARKERS[0]), _VERIFICATION)),
    ("review-verified", _plan_task(
        1, "#### Deliverables verified by review\n\n- the pin is 1.2.3\n\n",
        _implement(_ONE_COMMIT_MARKERS[1]), _VERIFICATION)),
    ("already-green", _plan_task(
        1, _BEHAVIOURS, _implement(f"{_ONE_COMMIT_MARKERS[2]}\nReason: the flag already parses."),
        _VERIFICATION)),
    ("preserving", _plan_task(
        1, "#### Invariant gate\n\nThe existing suite passes unchanged.\n\n",
        _implement(f"Move per §3.\n\n{_ONE_COMMIT_MARKERS[3]}"), _VERIFICATION)),
    # The failing tests a predecessor change left on `main` are this task's red, so it lands as one
    # commit.
    ("red-at-baseline", _plan_task(
        1, "#### Behaviours to verify (existing tests; the developer adds none)\n\n"
           "- Red at baseline: `tests/test_parse.py::test_parse_reads_the_flag`\n\n",
        _implement(f"{_ONE_COMMIT_MARKERS[4]}\nReason: deferred by the change before."),
        _VERIFICATION)),
]


@pytest.mark.parametrize("task", [lane for _, lane in _ONE_COMMIT_LANES],
                         ids=[name for name, _ in _ONE_COMMIT_LANES])
def test_each_one_commit_lane_lands_as_one_plain_commit_and_passes(task):
    """Rows 6–9, each lane in the shape `development-plan` writes it."""
    assert _passed(_shape_walk(_plan(task), [_task(1)]))


def _notes(*lines: str) -> str:
    return (MARKER_BODY + "\nDeveloper Review Notes (vs tl_instruction.md):\n"
            + "".join(f"{line}\n" for line in lines))


def test_a_recorded_relane_passes():
    """Row 10."""
    body = _notes("- Task 1 no red (lane d) — the flag already parsed, confirmed")

    assert _passed(_shape_walk(_TDD_ONE, [_task(1)], body))


def test_a_recorded_red_at_baseline_relane_passes():
    body = _notes("- Task 1 red at baseline (lane f) — the listed test red before, green after")

    assert _passed(_shape_walk(_TDD_ONE, [_task(1)], body))


# A task whose failing tests were saved under `— in-progress` by a run that then paused, and landed
# green by the next run (2026-10-29). The saved-red note names that commit as the task's red.
_SAVED = ("9721600aa", "developer: task 1 x — in-progress")
_PAUSED = _pause(0, sha="ab6e6970")
_NOTE = "- Task 1 red saved as 9721600 — the agents tests, red before the green"


def test_an_in_progress_save_with_no_note_still_halts():
    walk = _shape_walk(_TDD_ONE, [_task(1, "green"), _PAUSED, _SAVED])

    assert walk.state["ended_reason"] == f"{_MISSING_RED} — task 1"


def test_a_saved_red_note_naming_an_earlier_runs_commit_passes():
    for named in ("9721600", "`9721600`", "9721600aa", "9721600AA"):
        body = _notes(f"- Task 1 red saved as {named} — the agents tests, red before the green")

        assert _passed(_shape_walk(_TDD_ONE, [_task(1, "green"), _PAUSED, _SAVED], body)), named


def test_a_saved_red_note_counts_for_nothing_when_its_commit_cannot_be_the_red():
    """The commit named must be a non-landing commit of that task, older than its landing, with a
    pause of the change between them."""
    cases = {
        "another task's": [_task(1, "green"), _PAUSED,
                           ("9721600aa", "developer: task 2 x — in-progress")],
        "newer than the landing": [_SAVED, _PAUSED, _task(1, "green")],
        "a landing itself": [_PAUSED, ("9721600aa", "developer: task 1 x — green")],
        "not on the branch": [_task(1, "green"), _PAUSED,
                              ("1234567aa", "developer: task 1 x — in-progress")],
        "made by the run that landed it": [_task(1, "green"), _SAVED],
        "with the pause before it": [_task(1, "green"), _SAVED, _PAUSED],
        "with the pause after the landing": [_PAUSED, _task(1, "green"), _SAVED],
        "with another change's pause between": [
            _task(1, "green"),
            ("0cafe1", "developer: 2026-09-21_other-change — implementation paused after task 0"),
            _SAVED],
    }
    for name, commits in cases.items():
        walk = _shape_walk(_TDD_ONE, commits, _notes(_NOTE))

        assert walk.state["ended_reason"] == f"{_MISSING_RED} — task 1", name


def test_a_malformed_saved_red_note_names_nothing():
    """No reason, no em dash, another task's number, or a commit shorter than seven characters."""
    for note in ("- Task 1 red saved as 9721600 — ", "- Task 1 red saved as 9721600",
                 "- Task 2 red saved as 9721600 — why", "- Task 1 red saved as 97216 — why"):
        walk = _shape_walk(_TDD_ONE, [_task(1, "green"), _PAUSED, _SAVED], _notes(note))

        assert walk.state["ended_reason"] == f"{_MISSING_RED} — task 1", note


def test_a_saved_red_note_relanes_nothing():
    """The two notes are read through one row; a saved-red line is never a re-lane."""
    assert _marker_reader(_NOTE).relaned_tasks(layout()) == set()


def test_an_external_products_saved_red_is_judged_by_author_time_against_the_instance_pause():
    """The pause is in the instance repo and the task commits in the product's, so the order
    between them is author time: the saved red no later than the pause, the landing after it."""
    def walk_with(times: dict) -> Walk:
        walk = Walk(through="plan", product_path=PRODUCT)
        walk.files.write_text(f"{BRANCH_CHANGE}/tl_instruction.md", _TDD_ONE)
        walk.git.repos = {INSTANCE: {KEY: [MARKER, _PAUSED]},
                          PRODUCT: {KEY: [_task(1, "green"), _SAVED]}}
        walk.git.bodies[MARKER[0]] = _notes(_NOTE)
        walk.git.times = times
        walk.advance("implementation")
        return walk

    pause, saved, green = _PAUSED[0], _SAVED[0], _task(1, "green")[0]
    assert _passed(walk_with({saved: 100, pause: 100, green: 200}))
    for name, times in {"green before the pause": {saved: 100, pause: 300, green: 200},
                        "green in the pause's second": {saved: 100, pause: 200, green: 200},
                        "saved after the pause": {saved: 150, pause: 100, green: 200},
                        "a time git cannot read": {saved: 100, green: 200}}.items():
        assert walk_with(times).state["ended_reason"] == f"{_MISSING_RED} — task 1", name


def test_a_relane_of_task_1_does_not_exempt_task_10():
    """Row 11."""
    walk = _shape_walk(_plan(_tdd_task(10)), [_task(10)],
                       _notes("- Task 1 no red (lane d) — the flag already parsed"))

    assert walk.state["ended_reason"] == f"{_MISSING_RED} — task 10"


def test_a_relane_with_a_blank_reason_still_halts():
    """Row 12."""
    walk = _shape_walk(_TDD_ONE, [_task(1)], _notes("- Task 1 no red (lane d) — "))

    assert walk.state["ended_reason"] == f"{_MISSING_RED} — task 1"


def test_a_deferred_task_with_red_and_deferred_commits_passes():
    """Row 13: the deferred task is declared unlanded, so it is not judged."""
    body = _marker_with("Deferred: task 1 — the blocked case — docs/record.md § halts",
                        "Failing: tests/test_parse.py::test_flag — task 1")
    walk = _shape_walk(_TDD_ONE, [_task(1, "deferred"), _task(1, "red")], body)

    assert _passed(walk)


def test_a_deferred_task_with_a_plain_landing_is_not_judged():
    """CP-189's second condition, on its own: a landing commit exists, and the `Deferred:` line
    alone is what keeps the task out of the check."""
    body = _marker_with("Deferred: task 1 — the blocked case — docs/record.md § halts",
                        suite="green")

    assert _passed(_shape_walk(_TDD_ONE, [_task(1)], body))


def test_a_tdd_task_with_no_commit_and_no_deferral_passes():
    """Row 14."""
    assert _passed(_shape_walk(_TDD_ONE, []))


def test_a_task_in_no_lane_passes_on_one_plain_commit():
    """Row 15."""
    plan = _plan(_plan_task(1, _implement(_INFER), _VERIFICATION))

    assert _passed(_shape_walk(plan, [_task(1)]))


def test_missing_language_is_reported_before_missing_red_commit():
    """Row 30."""
    walk = _shape_walk(_TDD_ONE, [_task(1)], "Suite: green\n")

    assert walk.state["ended_reason"] == "stopped at implementation: missing-language"


def test_a_pause_with_no_closing_marker_relaunches_without_the_shape_check():
    """Row 17: no marker, the newest developer commit is the pause after task 1 — relaunched
    exactly as before this check existed."""
    walk = Walk(through="plan")
    walk.files.write_text(f"{BRANCH_CHANGE}/tl_instruction.md", _plan(_tdd_task(1), _tdd_task(2)))
    walk.git.commits[KEY] = [_pause(1), _task(1, slug="parse")]

    walk.advance("implementation")

    assert walk.processes.launched[-1] == [*_HEAD, "1"]
    assert walk.state["ended"] is None
    assert walk.state["paused_after"] == 1
    assert "missing-red-commit" not in walk.state["ended_reason"]


def test_external_product_commits_are_read_on_the_product_repo_on_advance():
    """Row 18, CP-192 on the advance path: the per-task commits are on the product repo's branch,
    the marker on the instance's. The instance branch alone would show no landing at all."""
    good = _external_walk([_task(1, "green"), _task(1, "red")], instance_commits=[MARKER])
    good.files.write_text(f"{BRANCH_CHANGE}/tl_instruction.md", _TDD_ONE)
    good.git.bodies[MARKER[0]] = MARKER_BODY
    good.advance("implementation")
    bad = _external_walk([_task(1)], instance_commits=[MARKER])
    bad.files.write_text(f"{BRANCH_CHANGE}/tl_instruction.md", _TDD_ONE)
    bad.git.bodies[MARKER[0]] = MARKER_BODY
    bad.advance("implementation")

    assert _passed(good)
    assert bad.state["ended_reason"] == f"{_MISSING_RED} — task 1"


def test_an_in_repo_product_reads_the_instance_branch():
    """A product path inside the instance shares the instance's branch."""
    walk = _shape_walk(_TDD_ONE, [_task(1)], product_path=f"{INSTANCE}/product")

    assert walk.state["ended_reason"] == f"{_MISSING_RED} — task 1"


def test_an_absent_plan_at_advance_halts_unreadable_plan():
    """Row 19."""
    walk = _shape_walk(None, [_task(1)])

    assert walk.state["ended_reason"] == "stopped at implementation: unreadable-plan"


def test_a_readable_plan_with_no_task_heading_passes():
    """Row 20."""
    assert _passed(_shape_walk(_plan(), [_task(1)]))


def test_chain_change_halts_at_implementation_with_the_same_line():
    """Row 22."""
    walk = _shape_walk(_TDD_ONE, [_task(1, slug="parse")], steps=cd.WALK_STEPS)

    assert walk.state["ended_reason"] == f"{_MISSING_RED} — task 1"
    assert walk.state["chain_name"] == "walk"


# `describe` reads the product path too, so a dry run and a start judge the same repo (CP-192 on the
# describe path). Empty means the product lives in the instance.


def _row_two_disk(commits: list | None = None) -> tuple[dict, FakeGit]:
    """Row 2's branch as a start meets it: every step through implementation landed, and task 1 of
    a TDD-lane plan landed as one plain commit."""
    files, git = _through("implementation")
    files[f"{BRANCH_CHANGE}/tl_instruction.md"] = _TDD_ONE
    git.commits[KEY] = [MARKER, *(commits if commits is not None else [_task(1, slug="parse")])]
    return files, git


def _real_row_two(tmp_path) -> Path:
    """Row 2 on a real disk: the change's artifacts in its worktree folder, and a real instance repo
    whose `<key>` branch holds one plain task commit under the closing marker."""
    instance = _instance_with_one_change(tmp_path)
    folder = instance / ".worktrees" / KEY / CHANGE_REL
    folder.mkdir(parents=True)
    for name, text in (("change_spec.md", "x"), ("change_design.md", NO_TEXT_DESIGN),
                       ("tl_instruction.md", _TDD_ONE)):
        (folder / name).write_text(text)
    _git(instance, "init", "-q", "-b", "main")
    _git(instance, "commit", "-q", "--allow-empty", "-m", "root")
    _git(instance, "checkout", "-q", "-b", KEY)
    _git(instance, "commit", "-q", "--allow-empty", "-m", "developer: task 1 parse")
    _git(instance, "commit", "-q", "--allow-empty", "-m", MARKER[1], "-m", MARKER_BODY)
    _git(instance, "checkout", "-q", "main")
    return instance


def test_describe_over_a_missing_red_commit_prints_the_line_and_exits_three(tmp_path, capsys):
    """Row 21, through the real composition."""
    instance = _real_row_two(tmp_path)

    code = cd.main(["--describe", str(tmp_path / "state.json"), "--instance-root", str(instance),
                    "--project", PROJECT])

    captured = capsys.readouterr()
    assert code == 3
    assert captured.err.strip() == f"chain_development: {_MISSING_RED} — task 1"
    assert captured.out == ""


def test_start_over_a_missing_red_commit_refuses_and_writes_nothing():
    """CP-193, start: the entry lies past implementation, so the start refuses with row 2's line."""
    files, git = _row_two_disk()
    disk = FakeFiles(files)
    before = dict(disk.files)
    processes, notifier = FakeProcesses(), FakeNotifier()

    with pytest.raises(cd.ChainRefused) as refused:
        start(build(disk, git=git, processes=processes, notifier=notifier))

    assert str(refused.value) == f"{_MISSING_RED} — task 1"
    assert disk.files == before
    assert processes.calls == []
    assert notifier.messages == []


def _external_row_two() -> tuple[dict, FakeGit]:
    files, _ = _row_two_disk()
    git = FakeGit(repos={PRODUCT: {KEY: [_task(1, slug="parse")]}, INSTANCE: {KEY: [MARKER]}},
                  bodies={MARKER[0]: MARKER_BODY})
    return files, git


def test_a_start_on_an_external_product_judges_the_product_repo():
    """`_start` hands its own product path to `describe`: the plain commit is on the product
    repo."""
    files, git = _external_row_two()

    with pytest.raises(cd.ChainRefused, match=f"{_MISSING_RED} — task 1"):
        start(build(FakeFiles(files), git=git), product_path=PRODUCT)


def test_external_describe_with_a_product_path_reads_the_product_repo():
    files, git = _external_row_two()
    engine = build(FakeFiles(files), git=git)

    with pytest.raises(cd.ChainRefused, match=f"{_MISSING_RED} — task 1"):
        engine.describe(instance_root=INSTANCE, project=PROJECT, product_path=PRODUCT)


def test_external_describe_without_a_product_path_reads_the_instance():
    """The documented default: no product path is the instance, whose branch holds no landing."""
    files, git = _external_row_two()

    plan = describe(build(FakeFiles(files), git=git))

    assert plan.entry == "changelog"


def test_describe_still_works_without_a_product_path():
    files, git = _row_two_disk([_task(1, "green"), _task(1, "red")])

    plan = build(FakeFiles(files), git=git).describe(instance_root=INSTANCE, project=PROJECT)

    assert (plan.key, plan.entry) == (KEY, "changelog")


def test_main_describe_accepts_product_path_and_does_not_require_it(tmp_path, capsys):
    instance = _real_row_two(tmp_path)
    product = tmp_path / "product"
    product.mkdir()
    _git(product, "init", "-q", "-b", "main")
    _git(product, "commit", "-q", "--allow-empty", "-m", "root")
    _git(product, "checkout", "-q", "-b", KEY)
    for subject in ("developer: task 1 parse — red", "developer: task 1 parse — green"):
        _git(product, "commit", "-q", "--allow-empty", "-m", subject)
    base = ["--describe", str(tmp_path / "state.json"), "--instance-root", str(instance),
            "--project", PROJECT]

    assert cd.main([*base, "--product-path", str(product)]) == 0
    assert capsys.readouterr().out.splitlines()[:2] == [f"key={KEY}", "entry=changelog"]
    assert cd.main([*base, "--product-path", str(instance)]) == 3
    assert cd.main(base) == 3
    capsys.readouterr()
    assert cd.main(["--describe", "/s", "--product-path", str(product)]) == 2
    assert capsys.readouterr().err.strip() == (
        "chain_development: --describe requires --instance-root, --project")


def test_an_empty_product_path_is_never_treated_as_the_repo():
    git = FakeGit(repos={INSTANCE: {KEY: [_task(1)]}, "": {KEY: []}})
    disk = reader(git=git)

    assert disk.code_repo(layout(), "") == INSTANCE
    assert disk.landed_without_red(disk.code_repo(layout(), ""), KEY, [1]) == [1]


# --- code-integrity additions (senior-engineer, 2026-09-30) --------------------------------------


def test_a_deferral_exempts_only_the_task_it_names():
    """CP-189: a task is left out of the check only when a `Deferred:` line names *that* task.
    Task 2 is deferred; task 1, also one plain commit, is still judged — and task 10's deferral
    is not task 1's."""
    plan = _plan(_tdd_task(1), _tdd_task(2))
    body = _marker_with("Deferred: task 2 — the blocked case — docs/record.md § halts",
                        suite="green")
    walk = _shape_walk(plan, [_task(2), _task(1)], body)

    assert walk.state["ended_reason"] == f"{_MISSING_RED} — task 1"

    plan = _plan(_tdd_task(1), _tdd_task(10))
    body = _marker_with("Deferred: task 10 — the blocked case — docs/record.md § halts",
                        suite="green")
    walk = _shape_walk(plan, [_task(10), _task(1)], body)

    assert walk.state["ended_reason"] == f"{_MISSING_RED} — task 1"


def _real_dated_branch(tmp_path, dated_subjects: list[tuple[str, str]]) -> Path:
    """A real instance whose `<key>` branch holds `dated_subjects` in commit order (oldest first),
    each `(subject, date)` committed with that author and committer date, then the closing
    marker — over a one-task TDD-lane plan."""
    instance = _instance_with_one_change(tmp_path)
    folder = instance / ".worktrees" / KEY / CHANGE_REL
    folder.mkdir(parents=True)
    for name, text in (("change_spec.md", "x"), ("change_design.md", NO_TEXT_DESIGN),
                       ("tl_instruction.md", _TDD_ONE)):
        (folder / name).write_text(text)
    _git(instance, "init", "-q", "-b", "main")
    _git(instance, "commit", "-q", "--allow-empty", "-m", "root")
    _git(instance, "checkout", "-q", "-b", KEY)
    for subject, date in dated_subjects:
        subprocess.run(
            ["git", "-C", str(instance), "-c", "core.hooksPath=/dev/null", "-c", "user.name=t",
             "-c", "user.email=t@example.invalid", "commit", "-q", "--allow-empty", "-m", subject],
            check=True, capture_output=True,
            env={**os.environ, "GIT_AUTHOR_DATE": date, "GIT_COMMITTER_DATE": date})
    _git(instance, "commit", "-q", "--allow-empty", "-m", MARKER[1], "-m", MARKER_BODY)
    _git(instance, "checkout", "-q", "main")
    return instance


@pytest.mark.parametrize("dated_subjects, refused", [
    # The red is NEWER on the branch than the landing, though its clock reads earlier: halts.
    ([("developer: task 1 parse — green", "2026-01-02T00:00:00Z"),
      ("developer: task 1 parse — red", "2026-01-01T00:00:00Z")], True),
    # The red is OLDER on the branch than the landing, though its clock reads later: passes.
    ([("developer: task 1 parse — red", "2026-01-02T00:00:00Z"),
      ("developer: task 1 parse — green", "2026-01-01T00:00:00Z")], False),
    # Both on one clock second, the tie a real red/green pair routinely makes: branch order rules.
    ([("developer: task 1 parse — green", "2026-01-01T00:00:00Z"),
      ("developer: task 1 parse — red", "2026-01-01T00:00:00Z")], True),
    ([("developer: task 1 parse — red", "2026-01-01T00:00:00Z"),
      ("developer: task 1 parse — green", "2026-01-01T00:00:00Z")], False),
], ids=["red-newer-clock-older", "red-older-clock-newer", "tie-red-newer", "tie-red-older"])
def test_older_is_read_by_branch_order_on_a_real_repo_never_by_date(tmp_path, capsys,
                                                                     dated_subjects, refused):
    """CP-191: a red counts when it is older *on that branch* than the task's oldest landing — the
    order the commits were made in, which a skewed or tied clock does not change. Through the real
    git adapter, not a scripted list."""
    instance = _real_dated_branch(tmp_path, dated_subjects)

    code = cd.main(["--describe", str(tmp_path / "state.json"), "--instance-root", str(instance),
                    "--project", PROJECT])

    captured = capsys.readouterr()
    if refused:
        assert code == 3
        assert captured.err.strip() == f"chain_development: {_MISSING_RED} — task 1"
    else:
        assert code == 0, captured.err
        assert captured.out.splitlines()[:2] == [f"key={KEY}", "entry=changelog"]


# --- a stop ends the walk (CP-373 to CP-383) ----------------------------------------------------
#
# A stop reaches a launch through the identity file its run recorded, and signals a process only
# while its pid still has the start time written there. `FakeProcessTable` stands for the system's
# process table: a test records the identity the run launcher would have written, then changes the
# table to say what became of the processes.

STOP_AT = "2026-10-02T15:30:00+00:00"
RUN_START, WATCHER_START = "Fri Oct  2 15:24:58 2026", "Fri Oct  2 15:24:59 2026"
BOTH_TABLES = [pytest.param(cd.CHANGE_STEPS, "change", id="change"),
               pytest.param(cd.WALK_STEPS, "walk", id="walk")]


def record_identity(walk, run: str, run_pid: int, watcher_pid: int, chain: str = "change"):
    """What the run launcher writes for a launch: both pids, each with its start time."""
    walk.table.starts[run_pid], walk.table.starts[watcher_pid] = RUN_START, WATCHER_START
    walk.files.write_text(identity_file(run, chain),
                          walk_stop.identity_text(walk.table, run_pid, watcher_pid))


def a_walk_over(steps, table=None) -> Walk:
    """A walk of the given table, started at its first step on a scripted disk."""
    if steps is cd.WALK_STEPS:
        return _started_walk_launcher_walk(table)
    return Walk(table=table)


def _started_walk_launcher_walk(table) -> Walk:
    walk = Walk.__new__(Walk)
    walk.files, walk.git = FakeFiles(), FakeGit()
    walk.processes, walk.notifier, walk.lock = FakeProcesses(), FakeNotifier(), FakeLock()
    walk.steps, walk.table = cd.WALK_STEPS, table or FakeProcessTable()
    walk.provider_port = ProviderText()
    start(walk.engine())
    return walk


def test_each_launch_records_its_identity_file_on_pending_and_in_its_environment():
    files = FakeFiles({**fresh_change(), identity_file("specs"): "left by an earlier launch"})
    seen = []
    processes = FakeProcesses(
        on_run=lambda argv: seen.append(files.read_text(identity_file("specs"))))

    start(build(files, processes=processes,
                environ={"PATH": "/usr/bin", "DETACHED_RUN_PID": "999",
                         "DETACH_PROCESS_WATCHER_PID": "998"}))

    env = processes.calls[0]["env"]
    assert saved(files)["pending"]["specs"]["identity"] == identity_file("specs")
    assert env[walk_stop.IDENTITY_VARIABLE] == identity_file("specs")
    assert "DETACHED_RUN_PID" not in env and "DETACH_PROCESS_WATCHER_PID" not in env
    assert seen == [""]


def test_a_stop_ends_a_live_walk_stopping_its_watcher_then_its_run():
    walk = Walk()
    record_identity(walk, "specs", run_pid=100, watcher_pid=101)

    walk.engine().stop(STOP_AT)

    assert walk.table.stopped == [101, 100]
    assert STATE in walk.files.files
    assert walk.state["ended"] == "stopped"
    assert walk.state["pending"] == {}
    assert STOP_AT in walk.state["ended_reason"] and "stopped" in walk.state["ended_reason"]


def test_a_stop_stops_every_run_of_the_audit_fan_out():
    walk = Walk(through="security")
    for index, skill in enumerate(PRODUCERS):
        record_identity(walk, f"audit-{skill}", run_pid=200 + 2 * index,
                        watcher_pid=201 + 2 * index)
    messages_before = len(walk.notifier.messages)

    walk.engine().stop(STOP_AT)

    assert len(walk.table.stopped) == 8
    assert len(walk.notifier.messages) == messages_before + 1
    assert walk.state["pending"] == {}


def test_a_stop_on_a_walk_whose_run_and_watcher_are_gone_ends_it_at_once():
    walk = Walk()
    record_identity(walk, "specs", run_pid=100, watcher_pid=101)
    walk.table.starts.clear()

    walk.engine().stop(STOP_AT)

    assert walk.table.stopped == []
    assert walk.state["ended"] == "stopped"
    assert "already gone" in walk.state["ended_reason"]


def test_a_stop_never_signals_a_recycled_pid():
    walk = Walk()
    record_identity(walk, "specs", run_pid=100, watcher_pid=101)
    walk.table.starts[100] = "Sat Oct  3 09:00:00 2026"
    walk.table.starts[101] = "Sat Oct  3 09:00:01 2026"

    walk.engine().stop(STOP_AT)

    assert walk.table.stopped == []
    assert walk.state["ended"] == "stopped"


@pytest.mark.parametrize("how", ["no identity key", "empty file"])
def test_a_stop_on_a_launch_with_no_recorded_identity_signals_nothing_and_says_so(how):
    walk = Walk()
    walk.table.starts[100] = RUN_START
    if how == "no identity key":
        pre_change = walk.state
        del pre_change["pending"]["specs"]["identity"]
        walk.files.write_text(STATE, json.dumps(pre_change))

    message = walk.engine().stop(STOP_AT)

    assert walk.table.stopped == []
    assert "no recorded identity" in walk.state["ended_reason"]
    assert "no recorded identity" in message


def test_a_stop_on_an_ended_walk_changes_nothing_and_names_its_end():
    walk = Walk()
    walk.advance("specs", "timeout")
    before = walk.files.files[STATE]

    message = walk.engine().stop(STOP_AT)

    assert walk.files.files[STATE] == before
    assert "halted" in message
    assert walk.table.stopped == []


def test_a_stop_with_no_state_says_there_is_no_walk_and_writes_nothing():
    files = FakeFiles()

    message = build(files).stop(STOP_AT)

    assert "no change walk" in message
    assert files.files == {}


def test_a_stop_sends_one_message_and_returns_it():
    walk = Walk()
    messages_before = len(walk.notifier.messages)

    message = walk.engine().stop(STOP_AT)

    assert walk.notifier.messages[messages_before:] == [message]


def test_a_stop_runs_the_on_end_command_once_with_stopped_after_releasing_the_lock():
    walk = HookedWalk()

    walk.engine().stop(STOP_AT)

    assert [call["argv"] for call in walk.hook_calls] == [[*HOOK_ARGV, "stopped"]]
    assert walk.state_when_hook_ran == ["stopped"]
    assert walk.lock_held_when_hook_ran == [False]


def test_a_stop_holds_the_state_lock():
    walk = Walk()
    holds_before = len(walk.lock.holds)

    walk.engine().stop(STOP_AT)

    assert walk.lock.holds[holds_before:] == [STATE]


def test_a_finish_delivered_after_a_stop_is_a_counted_reentry():
    walk = Walk()
    walk.engine().stop(STOP_AT)

    result = walk.advance("specs", "failed")

    assert result.acted is False
    assert walk.state["reentries"] == 1
    assert walk.state["ended"] == "stopped"


@pytest.mark.parametrize("steps, chain", BOTH_TABLES)
def test_a_start_after_a_stop_is_accepted(steps, chain):
    walk = a_walk_over(steps)
    walk.engine().stop(STOP_AT)
    launches_before = len(walk.processes.launched)

    start(walk.engine())

    assert len(walk.processes.launched) == launches_before + 1
    assert walk.state["ended"] is None


@pytest.mark.parametrize("steps, chain", BOTH_TABLES)
def test_the_refusal_names_the_stop_command_and_never_deleting(steps, chain):
    walk = a_walk_over(steps)

    with pytest.raises(cd.ChainAlreadyWalking) as refused:
        start(walk.engine())

    assert f"{CORE}/launchers/{chain}/launcher.sh {PROJECT} --stop" in str(refused.value)
    assert "delete" not in str(refused.value).lower()


def test_the_refusal_says_nothing_will_finish_a_walk_whose_processes_are_gone():
    walk = Walk()
    record_identity(walk, "specs", run_pid=100, watcher_pid=101)
    walk.table.starts.clear()

    with pytest.raises(cd.ChainAlreadyWalking, match="(?i)nothing will finish"):
        start(walk.engine())


def test_the_refusal_over_a_walk_with_a_live_run_says_to_let_it_finish_or_stop_it():
    walk = Walk()
    record_identity(walk, "specs", run_pid=100, watcher_pid=101)

    with pytest.raises(cd.ChainAlreadyWalking, match="(?i)let it finish"):
        start(walk.engine())


def test_main_stop_reads_the_table_from_the_state_and_exits_0(tmp_path, capsys):
    path = _state_file(tmp_path, chain_name="walk",
                       pending={"open": {"step": "open", "audited": None}})

    assert cd.main(["--stop", str(path)]) == 0

    assert "walk chain" in capsys.readouterr().out
    state = json.loads(path.read_text())
    assert state["ended"] == "stopped" and state["pending"] == {}


def test_main_stop_uses_the_notifier_it_is_given_and_otherwise_the_states(tmp_path, notifier_log):
    script, log = notifier_log
    path = _state_file(tmp_path, notifier=str(script),
                       pending={"specs": {"step": "specs", "audited": None}})

    assert cd.main(["--stop", str(path)]) == 0
    assert "stopped" in log.read_text()

    other = tmp_path / "other-notify.sh"
    other_log = tmp_path / "other.log"
    other.write_text(f"#!/usr/bin/env bash\nprintf '%s\\n' \"$1\" >> {other_log}\n")
    other.chmod(0o755)
    again = _state_file(tmp_path, notifier=str(script),
                        pending={"specs": {"step": "specs", "audited": None}})
    assert cd.main(["--stop", str(again), "--notifier", str(other)]) == 0
    assert "stopped" in other_log.read_text()


def test_main_stop_with_no_state_exits_0_and_says_there_is_no_walk(tmp_path, capsys):
    missing = tmp_path / "logs" / "state.json"

    assert cd.main(["--stop", str(missing)]) == 0

    assert "no change walk" in capsys.readouterr().out
    assert not missing.exists()


@pytest.mark.parametrize("other", [["--start", "/s"], ["--advance", "/s", "specs", "completed"],
                                   ["--describe", "/s"]])
def test_main_stop_is_exclusive_with_start_advance_and_describe(other, capsys):
    assert cd.main(["--stop", "/s", *other]) == 2
    assert "mutually exclusive" in capsys.readouterr().err


# --- the content step: a text change runs the Content Editor, any other passes it --------------
#
# `Publishes text:` in `change_design.md` is the one fact the step turns on. These tests pin what
# the engine does with each answer — run, pass, or halt before any launch — over the same fakes
# every other walk here uses.

DESIGN_PATH = f"{BRANCH_CHANGE}/change_design.md"
ENGINE_REPORT = f"{BRANCH_CHANGE}/halt_report.md"
MOVED_REPORT = f"{STATE}.content-halt-report.md"
NO_VERDICT_DESIGN = "# Change Design\n\n**Behaviour:** changing\n"


def _plan_landed(design: str | None) -> tuple[dict, FakeGit]:
    """The disk once `plan` has landed, with `design` as the whole of `change_design.md` — or no
    such file at all for `None`."""
    files, git = _through("plan")
    if design is None:
        del files[DESIGN_PATH]
    else:
        files[DESIGN_PATH] = design
    return files, git


def _started_with(design: str | None, **extra_files) -> tuple[FakeFiles, FakeProcesses, FakeGit]:
    """A walk started (not advanced) on a change whose plan has landed."""
    files, git = _plan_landed(design)
    files.update(extra_files)
    disk, processes = FakeFiles(files), FakeProcesses()
    start(build(disk, git=git, processes=processes))
    return disk, processes, git


def _advanced_past_plan(design: str | None) -> Walk:
    """A walk started at `plan` whose run has ended with the plan on disk — the `_after(plan)`
    path into the step. `design` replaces the one `_through` wrote."""
    walk = Walk(through="design")
    if design is None:
        del walk.files.files[os.path.normpath(DESIGN_PATH)]
    else:
        walk.files.write_text(DESIGN_PATH, design)
    land(walk.files, walk.git, "plan")
    walk.advance("plan")
    return walk


def test_the_content_step_is_in_both_tables_with_the_content_editor_role():
    for table in (cd.CHANGE_STEPS, cd.WALK_STEPS):
        assert [entry.id for entry in table if entry.role == "content-editor"] == [
            "content", "changelog"]
        assert [entry.id for entry in table if entry.id != "content"] == [
            entry.id for entry in table if entry.id in
            {"route", "route-review", "route-fix", "station", "open", "specs", "spec-review",
             "spec-fold", "red-behaviour", "design", "plan", "implementation",
             "changelog", "code-integrity", "code-quality", "security", "audit", "seal", "refine"}]
    eight = [
        "specs",
        "spec-review",
        "spec-fold",
        "red-behaviour",
        "design",
        "plan",
        "implementation",
        "changelog",
        "code-integrity",
        "code-quality",
        "security",
        "audit",
        "seal",
    ]
    assert [entry.id for entry in cd.CHANGE_STEPS if entry.id != "content"] == eight
    assert [entry.id for entry in cd.WALK_STEPS if entry.id != "content"] == [
        "route", "route-review", "route-fix", "station", "open", *eight, "refine"]
    assert cd.WALK_STEPS[5:-1] == cd.CHANGE_STEPS


def test_a_no_text_change_passes_the_content_step_without_a_launch():
    walk = _advanced_past_plan(NO_TEXT_DESIGN)

    assert walk.skills_launched == ["development-plan", "development-implementation"]
    assert walk.processes.launched[-1] == [SKILL_LAUNCHER, "development-implementation", PROJECT,
                                           KEY]
    assert "content passed — Publishes text: no" in walk.state["history"]
    assert walk.state["ended"] is None
    assert set(walk.state["pending"]) == {"implementation"}

    files, git = _plan_landed(NO_TEXT_DESIGN)
    assert describe(build(FakeFiles(files), git=git)).entry == "implementation"
    processes = FakeProcesses()
    start(build(FakeFiles(files), git=git, processes=processes))
    assert processes.launched == [[SKILL_LAUNCHER, "development-implementation", PROJECT, KEY]]


def test_a_text_change_launches_the_content_editor_once():
    walk = _advanced_past_plan(TEXT_DESIGN)

    assert walk.skills_launched == ["development-plan", "development-content"]
    assert walk.processes.launched[-1] == [SKILL_LAUNCHER, "development-content", PROJECT, KEY]
    assert walk.processes.calls[-1]["env"]["INSTRUMENT_RUN_ROLE"] == "content-editor"
    assert "content passed — Publishes text: no" not in walk.state["history"]

    land(walk.files, walk.git, "content")
    walk.advance("content")

    assert walk.skills_launched == ["development-plan", "development-content",
                                    "development-implementation"]
    assert walk.state["ended"] is None


def test_a_text_change_whose_text_landed_is_not_run_again():
    files, git = _plan_landed(TEXT_DESIGN)
    files[f"{BRANCH_CHANGE}/change_text.md"] = "the text"

    assert reader(files).is_done(layout(), step("content"))
    assert describe(build(FakeFiles(files), git=git)).entry == "implementation"
    processes = FakeProcesses()
    start(build(FakeFiles(files), git=git, processes=processes))
    assert processes.launched == [[SKILL_LAUNCHER, "development-implementation", PROJECT, KEY]]


_UNSETTLED = [
    pytest.param(NO_VERDICT_DESIGN + PLAN_YES, id="no-line"),
    pytest.param("**Publishes text:** maybe\n" + PLAN_YES, id="maybe"),
    pytest.param("**Publishes text:** Yes\n" + PLAN_YES, id="capitalised"),
    pytest.param("**Publishes text:**\n" + PLAN_YES, id="empty-value"),
    pytest.param(None, id="no-design-file"),
]


@pytest.mark.parametrize("design", _UNSETTLED)
def test_an_unsettled_verdict_halts_at_content_before_any_launch_after_the_plan(design):
    walk = _advanced_past_plan(design)

    assert walk.skills_launched == ["development-plan"]
    assert walk.state["ended"] == "halted"
    assert "stopped at content: missing-text-verdict" in walk.state["ended_reason"]
    assert f"halt_report.md at {ENGINE_REPORT}" in walk.state["ended_reason"]
    report = walk.files.read_text(ENGINE_REPORT)
    assert report.splitlines()[0] == cd.engine_report_marker(step("content"))
    assert "Publishes text:" in report


@pytest.mark.parametrize("design", [case for case in _UNSETTLED
                                    if case.values[0] is not None])
def test_an_unsettled_verdict_halts_at_content_before_any_launch_on_a_start(design):
    """A start whose entry is `content`. A change with no `change_design.md` cannot enter here:
    its entry is `design`, the first step whose evidence is missing."""
    disk, processes, _ = _started_with(design)

    assert processes.calls == []
    assert saved(disk)["ended"] == "halted"
    assert "stopped at content: missing-text-verdict" in saved(disk)["ended_reason"]
    report = disk.read_text(ENGINE_REPORT)
    assert report.splitlines()[0] == cd.engine_report_marker(step("content"))
    assert "Publishes text:" in report


def test_the_verdict_reads_past_its_markdown():
    def verdict(design: str) -> cd.RunVerdict:
        return reader({DESIGN_PATH: design}).run_verdict(layout(), step("content"))

    assert verdict("**Publishes text:** no\n") is cd.RunVerdict.PASS
    assert verdict("Publishes text: yes — two pages\n") is cd.RunVerdict.RUN
    # The first line that starts with the prefix is the verdict; a later one is body.
    assert verdict("**Publishes text:** no\n\nPublishes text: yes\n") is cd.RunVerdict.PASS
    # A mention that does not start a line is not a verdict at all.
    assert verdict("# Design\n\nThe Publishes text: yes line is stamped by the architect.\n"
                   ) is cd.RunVerdict.UNSETTLED


def test_a_bare_yes_runs_the_step_and_a_no_with_a_reason_passes_it():
    def verdict(design: str) -> cd.RunVerdict:
        return reader({DESIGN_PATH: design}).run_verdict(layout(), step("content"))

    assert verdict("**Publishes text:** yes\n") is cd.RunVerdict.RUN
    assert verdict("**Publishes text:** no — nothing user-facing\n") is cd.RunVerdict.PASS


def test_a_verdict_dressed_in_emphasis_reads_as_its_word():
    """`change_design.md` § 3 Sub-job A: the value is undressed before its first word is read, so
    emphasis on the value — not only on the label — settles nothing differently. Undressing never
    widens the word: `Yes` stays unsettled however it is dressed."""
    def verdict(design: str) -> cd.RunVerdict:
        return reader({DESIGN_PATH: design}).run_verdict(layout(), step("content"))

    assert verdict("Publishes text: **no**\n") is cd.RunVerdict.PASS
    assert verdict("**Publishes text: no**\n") is cd.RunVerdict.PASS
    assert verdict("Publishes text: _no_\n") is cd.RunVerdict.PASS
    assert verdict("**Publishes text:** *yes* — the glossary page\n") is cd.RunVerdict.RUN
    assert verdict("**Publishes text:** `yes` — the glossary page\n") is cd.RunVerdict.RUN
    assert verdict("**Publishes text:** **Yes**\n") is cd.RunVerdict.UNSETTLED


def test_the_engine_never_overwrites_a_halt_report_it_did_not_write():
    other = "wrong-posture\n"
    disk, processes, _ = _started_with(NO_VERDICT_DESIGN, **{ENGINE_REPORT: other})

    assert disk.read_text(ENGINE_REPORT) == other
    assert processes.calls == []
    assert saved(disk)["ended"] == "halted"
    assert f"halt_report.md at {ENGINE_REPORT}" in saved(disk)["ended_reason"]


@pytest.mark.parametrize("design, launches", [
    pytest.param(NO_TEXT_DESIGN, ["development-implementation"], id="a-later-pass"),
    pytest.param(TEXT_DESIGN, ["development-content"], id="a-later-launch"),
])
def test_the_engine_moves_its_own_report_once_the_verdict_is_settled(design, launches):
    own = cd.engine_report_marker(step("content")) + "\n\nthe engine's report\n"
    disk, processes, _ = _started_with(design, **{ENGINE_REPORT: own})

    assert not disk.is_file(ENGINE_REPORT)
    assert disk.read_text(MOVED_REPORT) == own
    assert [argv[1] for argv in processes.launched] == launches


def test_an_engine_report_committed_on_the_branch_is_left_in_place():
    own = cd.engine_report_marker(step("content")) + "\n\ncommitted by an owner\n"
    files, git = _plan_landed(NO_TEXT_DESIGN)
    files[ENGINE_REPORT] = own
    git.paths[KEY] = {f"{CHANGE_REL}/halt_report.md"}
    disk, processes = FakeFiles(files), FakeProcesses()

    start(build(disk, git=git, processes=processes))

    assert disk.read_text(ENGINE_REPORT) == own
    assert not disk.is_file(MOVED_REPORT)
    assert [argv[1] for argv in processes.launched] == ["development-implementation"]


@pytest.mark.parametrize("design, launched", [
    pytest.param(TEXT_DESIGN, "development-content", id="yes"),
    pytest.param(NO_TEXT_DESIGN, "development-implementation", id="no"),
])
def test_a_walk_halted_for_a_missing_verdict_resumes_once_the_line_is_added(design, launched):
    files, git = _plan_landed(NO_VERDICT_DESIGN)
    disk, processes = FakeFiles(files), FakeProcesses()
    start(build(disk, git=git, processes=processes))
    assert saved(disk)["ended"] == "halted"
    assert processes.calls == []

    disk.write_text(DESIGN_PATH, design)
    start(build(disk, git=git, processes=processes))

    assert [argv[1] for argv in processes.launched] == [launched]
    assert saved(disk)["ended"] is None
    assert not disk.is_file(ENGINE_REPORT)


@pytest.mark.parametrize("landed_through, entry", [
    pytest.param("implementation", "changelog", id="marker"),
    pytest.param("changelog", "code-integrity", id="changelog-report"),
    pytest.param("code-integrity", "security", id="integrity-report"),
    pytest.param("security", "audit", id="security-report"),
    pytest.param("audit", "seal", id="audits"),
])
def test_a_change_past_the_content_step_is_never_entered_there(landed_through, entry):
    files, git = _through(landed_through)
    files[DESIGN_PATH] = NO_VERDICT_DESIGN
    assert f"{BRANCH_CHANGE}/change_text.md" not in files
    processes = FakeProcesses()

    assert describe(build(FakeFiles(files), git=git)).entry == entry
    disk = FakeFiles(files)
    start(build(disk, git=git, processes=processes))

    assert saved(disk)["ended"] is None
    assert processes.calls and processes.launched[0][1] == next(
        candidate.skill for candidate in cd.CHANGE_STEPS if candidate.id == entry)
    assert not disk.is_file(ENGINE_REPORT)


def test_a_content_run_with_no_output_halts_the_walk():
    walk = _advanced_past_plan(TEXT_DESIGN)

    walk.advance("content")

    assert walk.state["ended"] == "halted"
    assert "no change_text.md after the run ended" in walk.state["ended_reason"]
    assert "development-implementation" not in walk.skills_launched


def test_a_content_run_that_left_a_halt_report_stops_the_walk():
    walk = _advanced_past_plan(TEXT_DESIGN)
    walk.files.write_text(ENGINE_REPORT, "wrong-posture\n")

    walk.advance("content")

    assert walk.state["ended"] == "halted"
    assert f"halt_report.md at {ENGINE_REPORT}" in walk.state["ended_reason"]
    assert "development-implementation" not in walk.skills_launched


def test_the_audit_fans_out_over_the_content_step_too():
    audit = step("audit")
    assert audit.fans_out_over == ("development-specs", "development-design", "development-plan",
                                   "development-content", "development-implementation")


def test_a_no_text_change_audits_only_the_four_steps_it_ran():
    walk = Walk(through="design")
    for step_id in (
        "plan",
        "implementation",
        "changelog",
        "code-integrity",
        "code-quality",
        "security",
    ):
        land(walk.files, walk.git, step_id)
        walk.advance(step_id)
    for skill in PRODUCERS:
        land(walk.files, walk.git, "audit", skill)
        walk.advance(f"audit-{skill}")

    assert walk.skills_launched == [
        "development-plan", "development-implementation", "changelog-line",
        "development-code-integrity", "development-security", *["development-audit"] * 4,
        "tobiishi-seal"]
    assert walk.state["ended"] is None


# --- the plan step: gated on the design's `Needs a plan:` line ------------------------------------

PLAN_REPORT_MOVED = f"{STATE}.plan-halt-report.md"
_PLAN_TABLE = cd.CHANGE_STEPS[[entry.id for entry in cd.CHANGE_STEPS].index("plan"):]


def _walk_at_plan(design: str | None, walk_arguments: dict | None = None,
                  **extra_files) -> Walk:
    """A walk started on a change whose design has landed and whose plan has not: it enters at the
    plan, and the gate reads `design`. `None` is no design file, which only a table that opens at
    the plan can walk: with the design step in front of it, a missing design is that step's."""
    def prepare(walk: Walk) -> None:
        if design is None:
            del walk.files.files[os.path.normpath(DESIGN_PATH)]
        else:
            walk.files.write_text(DESIGN_PATH, design)
        for path, text in extra_files.items():
            walk.files.write_text(path, text)
    return Walk(through="design", before_start=prepare, steps=None if design else _PLAN_TABLE,
                **(walk_arguments or {}))


def test_a_design_that_needs_a_plan_launches_the_plan_once():
    walk = _walk_at_plan(NO_TEXT_DESIGN)

    assert walk.skills_launched == ["development-plan"]
    assert walk.state["ended"] is None
    assert "plan passed — Needs a plan: no" not in walk.state["history"]


def test_a_design_that_needs_no_plan_passes_the_plan_with_no_launch():
    walk = _walk_at_plan(NO_PLAN_NO_TEXT_DESIGN)

    assert walk.skills_launched == ["development-implementation"]
    history = walk.state["history"]
    assert history.index("plan passed — Needs a plan: no") < history.index(
        "content passed — Publishes text: no")
    assert walk.state["ended"] is None
    assert not walk.files.is_file(f"{BRANCH_CHANGE}/tl_instruction.md")


def test_the_plan_verdict_reads_through_emphasis():
    def verdict(design: str) -> cd.RunVerdict:
        return reader({DESIGN_PATH: design}).run_verdict(layout(), step("plan"))

    assert verdict("Needs a plan: **no**\n") is cd.RunVerdict.PASS
    assert verdict("**Needs a plan:** no — x\n") is cd.RunVerdict.PASS
    assert verdict("**Needs a plan:** yes\n") is cd.RunVerdict.RUN
    # The first line that starts with the prefix is the verdict; a `no` further down is body.
    assert verdict("**Needs a plan:** yes\n\nNeeds a plan: no\n") is cd.RunVerdict.RUN
    assert verdict("# Design\n\nThe design says Needs a plan: no somewhere inside.\n"
                   ) is cd.RunVerdict.UNSETTLED


_PLAN_UNSETTLED = [
    pytest.param(NO_VERDICT_DESIGN, id="no-line"),
    pytest.param("**Needs a plan:** maybe\n", id="maybe"),
    pytest.param("**Needs a plan:** Yes\n", id="capitalised"),
    pytest.param("**Needs a plan:**\n", id="empty-value"),
    pytest.param(None, id="no-design-file"),
]


@pytest.mark.parametrize("design", _PLAN_UNSETTLED)
def test_an_unsettled_plan_line_halts_at_plan_before_any_launch(design):
    walk = _walk_at_plan(design)

    assert walk.processes.calls == []
    assert walk.state["ended"] == "halted"
    assert "stopped at plan: missing-plan-verdict — " in walk.state["ended_reason"]
    assert " in change_design.md; " in walk.state["ended_reason"]
    assert f"halt_report.md at {ENGINE_REPORT}" in walk.state["ended_reason"]
    report = walk.files.read_text(ENGINE_REPORT)
    assert report.splitlines()[0] == cd.engine_report_marker(step("plan"))
    assert "Needs a plan:" in report


@pytest.mark.parametrize("design, found", [
    pytest.param(None, "no change_design.md", id="no-design-file"),
    pytest.param(NO_VERDICT_DESIGN, 'no "Needs a plan:" line', id="no-line"),
    pytest.param("**Needs a plan:** maybe\n", 'maybe", which is neither yes nor no',
                 id="maybe"),
])
def test_the_plan_halt_names_what_it_found_in_the_design(design, found):
    # CP-1788 fixes the reason's shape: `missing-plan-verdict — <what was found> in
    # change_design.md; halt_report.md at <the report's path>`, with three forms of what was found.
    walk = _walk_at_plan(design)

    assert (f"{found} in change_design.md; halt_report.md at {ENGINE_REPORT}"
            in walk.state["ended_reason"])
    assert "stopped at plan: missing-plan-verdict — " in walk.state["ended_reason"]


def test_the_plan_report_says_where_the_line_goes_and_what_the_reason_is_for():
    walk = _walk_at_plan(NO_VERDICT_DESIGN)

    report = walk.files.read_text(ENGINE_REPORT)
    assert "after the `**Publishes text:**` line and its comment" in report
    assert "    **Needs a plan:** yes — <why the build has to be ordered across several parts " \
           "or layers>" in report
    assert "    **Needs a plan:** no — <why the design already says plainly what to build>" in report
    assert "after `**Behaviour:**`" not in report


def test_the_content_report_keeps_its_own_phrases():
    walk = Walk(through="plan", before_start=lambda w: w.files.write_text(
        DESIGN_PATH, NO_VERDICT_DESIGN + PLAN_YES))

    report = walk.files.read_text(ENGINE_REPORT)
    assert "after `**Behaviour:**`" in report
    assert "    **Publishes text:** yes — <the places the words live>" in report
    assert "    **Publishes text:** no\n" in report


def test_a_seats_own_halt_report_is_not_overwritten_by_the_plan_halt():
    other = "wrong-posture\n"
    walk = _walk_at_plan(NO_VERDICT_DESIGN, **{ENGINE_REPORT: other})

    assert walk.files.read_text(ENGINE_REPORT) == other
    assert walk.processes.calls == []
    assert walk.state["ended"] == "halted"
    assert f"halt_report.md at {ENGINE_REPORT}" in walk.state["ended_reason"]


@pytest.mark.parametrize("design, launches", [
    pytest.param(NO_TEXT_DESIGN, ["development-plan"], id="yes"),
    pytest.param(NO_PLAN_NO_TEXT_DESIGN, ["development-implementation"], id="no"),
])
def test_a_settled_restart_moves_the_engines_plan_report_aside(design, launches):
    own = cd.engine_report_marker(step("plan")) + "\n\nthe engine's report\n"
    walk = _walk_at_plan(design, **{ENGINE_REPORT: own})

    assert not walk.files.is_file(ENGINE_REPORT)
    assert walk.files.read_text(PLAN_REPORT_MOVED) == own
    assert walk.skills_launched == launches


def test_a_fresh_start_on_a_no_plan_change_enters_at_the_plan():
    files, git = _through("design")
    files[DESIGN_PATH] = NO_PLAN_NO_TEXT_DESIGN
    assert f"{BRANCH_CHANGE}/tl_instruction.md" not in files

    assert describe(build(FakeFiles(files), git=git)).entry == "plan"
    disk, processes = FakeFiles(files), FakeProcesses()
    start(build(disk, git=git, processes=processes))

    assert saved(disk)["history"][:2] == ["plan passed — Needs a plan: no",
                                          "content passed — Publishes text: no"]
    assert [argv[1] for argv in processes.launched] == ["development-implementation"]
    assert not disk.is_file(f"{BRANCH_CHANGE}/tl_instruction.md")


@pytest.mark.parametrize("landed_through, entry", [
    pytest.param("implementation", "changelog", id="marker"),
    pytest.param("changelog", "code-integrity", id="changelog-report"),
    pytest.param("code-integrity", "security", id="integrity-report"),
    pytest.param("security", "audit", id="security-report"),
    pytest.param("audit", "seal", id="audits"),
])
def test_a_change_already_past_the_plan_is_never_entered_at_it(landed_through, entry):
    files, git = _through(landed_through)
    files[DESIGN_PATH] = NO_PLAN_NO_TEXT_DESIGN
    del files[f"{BRANCH_CHANGE}/tl_instruction.md"]

    assert reader(files, git).entry_step(layout(), cd.CHANGE_STEPS, program_done=True).id == entry
    assert describe(build(FakeFiles(files), git=git)).entry == entry


def test_a_no_plan_no_text_change_audits_only_specs_design_and_implementation():
    walk = _walk_at_plan(NO_PLAN_NO_TEXT_DESIGN)
    for step_id in ("implementation", "changelog", "code-integrity", "code-quality", "security"):
        land(walk.files, walk.git, step_id)
        walk.advance(step_id)
    for skill in ("development-specs", "development-design", "development-implementation"):
        land(walk.files, walk.git, "audit", skill)
        walk.advance(f"audit-{skill}")

    assert walk.skills_launched == [
        "development-implementation", "changelog-line", "development-code-integrity",
        "development-security", *["development-audit"] * 3, "tobiishi-seal"]
    assert walk.state["ended"] is None
    assert not walk.files.is_file(f"{BRANCH_CHANGE}/tl_instruction.md")


def test_a_no_plan_no_text_change_is_audited_for_specs_design_and_implementation_only():
    files, git = _through("security")
    files[DESIGN_PATH] = NO_PLAN_NO_TEXT_DESIGN

    assert reader(files, git).audited(layout(), step("audit")) == (
        "development-specs", "development-design", "development-implementation")


def test_an_unsettled_plan_line_keeps_the_plan_in_the_audit():
    # An `ad-hoc-plan` change's stub design carries no plan line, and its plan is still audited.
    files, git = _through("security")
    files[DESIGN_PATH] = NO_VERDICT_DESIGN

    assert "development-plan" in reader(files, git).audited(layout(), step("audit"))


def test_the_plan_row_carries_the_gate_and_the_table_names_the_line():
    assert step("plan").runs_when.prefix == cd.record_declarations.NEEDS_A_PLAN.prefix
    assert set(cd._GATED_BY_SKILL) == {"development-content", "development-plan"}
    source = Path(cd.__file__).read_text().splitlines()
    table = next(number for number, line in enumerate(source)
                 if line.startswith("CHANGE_STEPS") and line.endswith("= ("))
    assert source[table - 1].startswith("#")
    assert "Needs a plan:" in source[table - 1]


@pytest.mark.parametrize("design, writes_no_plan", [
    pytest.param(NO_PLAN_NO_TEXT_DESIGN, True, id="no"),
    pytest.param(NO_TEXT_DESIGN, False, id="yes"),
    pytest.param("**Needs a plan:** maybe\n", False, id="maybe"),
    pytest.param(NO_VERDICT_DESIGN, False, id="no-line"),
])
def test_writes_no_plan_is_the_plan_verdict_pass(design, writes_no_plan):
    assert reader({DESIGN_PATH: design}).writes_no_plan(layout()) is writes_no_plan


def test_writes_no_plan_is_true_on_a_small_unit():
    request = f"{TOBIISHI}/{KEY}/change_request.md"
    small = reader({request: "**Lane:** small\n"})

    assert small.writes_no_plan(layout()) is True


# --- a change with no plan is read by the checks after the plan ----------------------------------
#
# `DiskReader.writes_no_plan` is the one reading: the commit-shape check, the environment check,
# `resume_after` and `current_task` ask it, where they read `tl_instruction.md` for a change that
# has one.

_NO_PLAN_INSTRUCTION = {DESIGN_PATH: NO_PLAN_NO_TEXT_DESIGN,
                        f"{BRANCH_CHANGE}/tl_instruction.md": _instruction(1, 2, 3)}


def test_a_no_plan_change_has_no_commit_shape_verdict():
    disk = reader({DESIGN_PATH: NO_PLAN_NO_TEXT_DESIGN}, FakeGit(commits={KEY: [MARKER]}))

    assert cd.commit_shape_verdict(disk, layout(), PRODUCT) is None
    assert _shape_check([MARKER], MARKER_BODY, plan=None, design=NO_PLAN_NO_TEXT_DESIGN) == (
        0, "", "")


def test_a_small_unit_keeps_its_commit_shape_ok():
    # The small lane is unchanged (CP-1802): its check still prints `commit shape: ok`, and only a
    # full-lane change whose design reads `Needs a plan: no` prints nothing (CP-1792).
    status, out, err = _shape_check([MARKER], MARKER_BODY, plan=None,
                                    request="# Request\n**Lane:** small\n")

    assert (status, out, err) == (0, "commit shape: ok\n", "")


@pytest.mark.parametrize("design", [
    pytest.param(NO_TEXT_DESIGN, id="yes"),
    pytest.param("# Change Design\n\n**Needs a plan:** maybe\n", id="maybe"),
    pytest.param(NO_VERDICT_DESIGN, id="no-line"),
])
def test_a_line_that_is_not_no_with_no_plan_file_is_still_unreadable_plan(design):
    status, out, _ = _shape_check([MARKER], MARKER_BODY, plan=None, design=design)

    assert (status, out) == (1, "unreadable-plan\n")


def test_the_environment_check_is_not_asked_of_a_no_plan_change():
    checker = FakeEnvironmentCheck(cd.EnvironmentCheckUnavailable("no plan"))

    walk = _walk_at_plan(NO_PLAN_NO_TEXT_DESIGN, {"environment_check": checker})

    assert checker.calls == []
    assert walk.skills_launched == ["development-implementation"]
    assert walk.state["ended"] is None


def test_the_environment_check_is_still_asked_of_a_change_that_has_a_plan():
    checker = FakeEnvironmentCheck()

    Walk(through="plan", environment_check=checker)

    assert len(checker.calls) == 1


def test_resume_after_and_current_task_read_nothing_on_a_no_plan_change():
    git = FakeGit(commits={KEY: [_task(1, "green")]})
    planless = reader(dict(_NO_PLAN_INSTRUCTION), git)
    planned = reader({**_NO_PLAN_INSTRUCTION, DESIGN_PATH: NO_TEXT_DESIGN}, git)

    # The same plan and commits answer when the design reads `yes`, so a `None` here is the
    # design's line and not an empty input.
    assert (planned.resume_after(layout(), PRODUCT), planned.current_task(layout(), PRODUCT)) == (
        1, (2, 3))
    assert planless.resume_after(layout(), PRODUCT) is None
    assert planless.current_task(layout(), PRODUCT) is None


def test_a_developer_relaunch_on_a_no_plan_change_carries_no_resume_after():
    commits = [_task(1, "green")]

    assert _launched_after(commits, design=NO_PLAN_NO_TEXT_DESIGN) == _HEAD
    assert _launched_after(commits, design=NO_TEXT_DESIGN) == [*_HEAD, "1"]


AD_HOC_SPEC = ("# Change Spec\n\n**Behaviour:** changing\n"
               "**Planned by:** ad-hoc-plan — stub spec; development-specs did not run on this change.\n")
AD_HOC_DESIGN = ("# Change Design\n\n**Behaviour:** changing\n**Publishes text:** no\n"
                 "**Planned by:** ad-hoc-plan — stub design; development-design did not run on this change.\n")


def test_an_ad_hoc_planned_change_audits_neither_its_stub_spec_nor_its_stub_design():
    walk = Walk(through="design")
    walk.files.write_text(f"{BRANCH_CHANGE}/change_spec.md", AD_HOC_SPEC)
    walk.files.write_text(f"{BRANCH_CHANGE}/change_design.md", AD_HOC_DESIGN)
    for step_id in (
        "plan",
        "implementation",
        "changelog",
        "code-integrity",
        "code-quality",
        "security",
    ):
        land(walk.files, walk.git, step_id)
        walk.advance(step_id)
    audited = [args[-1] for args in walk.processes.launched if args[1] == "development-audit"]

    assert audited == ["development-plan", "development-implementation"]
    for skill in audited:
        land(walk.files, walk.git, "audit", skill)
        walk.advance(f"audit-{skill}")
    assert walk.skills_launched[-1] == "tobiishi-seal"
    assert walk.state["ended"] is None


def test_an_ad_hoc_planned_change_that_publishes_text_still_audits_its_text():
    walk = Walk(through="design")
    walk.files.write_text(f"{BRANCH_CHANGE}/change_spec.md", AD_HOC_SPEC)
    walk.files.write_text(f"{BRANCH_CHANGE}/change_design.md",
                          AD_HOC_DESIGN.replace("**Publishes text:** no",
                                                "**Publishes text:** yes — the README"))
    for step_id in (
        "plan",
        "content",
        "implementation",
        "changelog",
        "code-integrity",
        "code-quality",
        "security",
    ):
        land(walk.files, walk.git, step_id)
        walk.advance(step_id)
    audited = [args[-1] for args in walk.processes.launched if args[1] == "development-audit"]

    assert audited == ["development-plan", "development-content", "development-implementation"]


def test_a_restart_at_the_audit_of_an_ad_hoc_change_waits_only_for_the_audits_it_runs():
    files, git = _through("security")
    files = FakeFiles(files)
    files.write_text(f"{BRANCH_CHANGE}/change_spec.md", AD_HOC_SPEC)
    files.write_text(f"{BRANCH_CHANGE}/change_design.md", AD_HOC_DESIGN)
    reader = cd.DiskReader(files=files, git=git)
    assert not reader.is_done(layout(), step("audit"))
    for skill in ("development-plan", "development-implementation"):
        land(files, git, "audit", skill)

    assert reader.is_done(layout(), step("audit"))


@pytest.mark.parametrize("planned_by", [
    "**Planned by:** development-specs",
    "**Planned by:** ad-hoc-planner — not the skill",
    "**Planned by:**",
    "Planned by ad-hoc-plan, with no colon",
])
def test_only_a_planned_by_line_naming_ad_hoc_plan_marks_a_stub(planned_by):
    files, git = _through("design")
    files = FakeFiles(files)
    files.write_text(f"{BRANCH_CHANGE}/change_spec.md", f"# Change Spec\n\n{planned_by}\n")
    reader = cd.DiskReader(files=files, git=git)

    assert not reader.stubbed(layout(), "development-specs")
    assert "development-specs" in reader.audited(layout(), step("audit"))


def test_a_planned_by_line_marks_only_the_spec_and_design_steps():
    files, git = _through("design")
    files = FakeFiles(files)
    for artifact in ("change_spec.md", "change_design.md", "tl_instruction.md"):
        files.write_text(f"{BRANCH_CHANGE}/{artifact}", "**Planned by:** ad-hoc-plan — x\n")
    reader = cd.DiskReader(files=files, git=git)

    assert reader.stubbed(layout(), "development-specs")
    assert reader.stubbed(layout(), "development-design")
    assert not reader.stubbed(layout(), "development-plan")


def test_a_text_change_audits_its_text_as_a_fifth_run():
    walk = _advanced_past_plan(TEXT_DESIGN)
    for step_id in (
        "content",
        "implementation",
        "changelog",
        "code-integrity",
        "code-quality",
        "security",
    ):
        land(walk.files, walk.git, step_id)
        walk.advance(step_id)
    audited = [args[-1] for args in walk.processes.launched if args[1] == "development-audit"]

    assert audited == ["development-specs", "development-design", "development-plan",
                       "development-content", "development-implementation"]
    assert not cd.DiskReader(files=walk.files, git=walk.git).is_done(layout(), step("audit"))
    for skill in audited:
        land(walk.files, walk.git, "audit", skill)
        walk.advance(f"audit-{skill}")

    assert walk.skills_launched[-1] == "tobiishi-seal"
    assert walk.state["ended"] is None


def test_describe_refuses_a_file_without_the_content_entry(tmp_path, capsys):
    _copy_of_the_file(tmp_path, {"steps.content": None})
    instance = _instance_with_one_change(tmp_path)

    code = cd.main(["--describe", str(tmp_path / "state.json"), "--instance-root", str(instance),
                    "--project", PROJECT])

    assert code == 3
    assert "steps.content is missing" in capsys.readouterr().err


# --- the product checkout: a run that leaves it dirtier halts the walk at its own step ----------


DIRTY = ["?? stray.txt", " M kept.md"]


def _recorded_nothing(walk: "Walk", run: str) -> None:
    """The walk's saved state as one written before the check existed: `run`'s pending entry holds
    no reading of the checkout."""
    state = walk.state
    del state["pending"][run]["checkout_before"]
    walk.files.write_text(STATE, json.dumps(state))


def test_a_launch_records_the_product_checkout_on_its_pending_run():
    checkout = FakeCheckout(["?? already.txt"])

    walk = Walk(checkout=checkout)

    assert walk.state["pending"]["specs"]["checkout_before"] == ["?? already.txt"]
    assert checkout.read == [PRODUCT]


def test_a_step_that_leaves_the_product_checkout_dirtier_halts_naming_the_step():
    walk = Walk(checkout=FakeCheckout([], DIRTY))
    land(walk.files, walk.git, "specs")

    walk.advance("specs")

    assert walk.state["ended"] == "halted"
    assert walk.state["ended_reason"] == (
        "stopped at specs: " + product_checkout.left_dirty([], DIRTY, PRODUCT))
    assert "`?? stray.txt`" in walk.notifier.messages[-1]
    assert len(walk.processes.launched) == 1


def test_a_dirty_failed_developer_run_is_not_resumed():
    walk = Walk(through="plan", checkout=FakeCheckout([], DIRTY))
    walk.git.commits[KEY] = list(TASK_COMMITS)

    walk.advance("implementation", "failed")

    assert walk.state["ended"] == "halted"
    assert walk.state["failure_resumes"] == 0
    assert len(walk.processes.launched) == 1


def test_a_dirty_paused_developer_run_is_not_relaunched():
    walk = Walk(through="plan", checkout=FakeCheckout([], DIRTY))
    walk.git.commits[KEY] = [_pause(3), *TASK_COMMITS]

    walk.advance("implementation")

    assert walk.state["ended"] == "halted"
    assert walk.state["paused_after"] is None
    assert len(walk.processes.launched) == 1


def test_a_dirty_bare_developer_run_gets_no_missing_marker_recovery():
    walk = Walk(through="plan", checkout=FakeCheckout([], DIRTY))
    walk.files.write_text(f"{BRANCH_CHANGE}/tl_instruction.md", _instruction(1, 2, 3, 4))
    walk.git.repos[PRODUCT] = {KEY: [_task(3, "green"), _task(2, "deferred"), _task(1, "green")]}

    walk.advance("implementation")

    assert walk.state["ended"] == "halted"
    assert walk.state["marker_recoveries"] == 0
    assert len(walk.processes.launched) == 1


def test_an_audit_run_that_leaves_the_product_checkout_dirtier_halts_the_walk():
    walk = Walk(through="security", checkout=FakeCheckout([], [], [], [], DIRTY))

    walk.advance(f"audit-{PRODUCERS[0]}")

    assert walk.state["ended"] == "halted"
    assert walk.state["ended_reason"].startswith("stopped at audit: ")
    assert "`?? stray.txt`" in walk.state["ended_reason"]
    later = walk.advance(f"audit-{PRODUCERS[1]}")
    assert later.acted is False
    assert walk.state["reentries"] == 1


def test_an_empty_product_path_reads_the_instance_checkout():
    checkout = FakeCheckout()

    Walk(product_path="", checkout=checkout)

    assert checkout.read == [INSTANCE]


def test_a_step_that_leaves_the_product_checkout_as_found_walks_on():
    walk = Walk(checkout=FakeCheckout(["?? already.txt"], ["?? already.txt"]))
    land(walk.files, walk.git, "specs")

    walk.advance("specs")

    assert walk.state["ended"] is None
    assert walk.processes.launched[-1] == [SKILL_LAUNCHER, "development-design", PROJECT, KEY]


def test_a_pending_run_with_no_recorded_checkout_is_not_checked():
    walk = Walk(checkout=FakeCheckout([], DIRTY))
    _recorded_nothing(walk, "specs")
    land(walk.files, walk.git, "specs")

    walk.advance("specs")

    assert walk.state["ended"] is None
    assert walk.processes.launched[-1][1] == "development-design"


def test_an_unreadable_checkout_at_launch_records_nothing_and_checks_nothing():
    walk = Walk(checkout=FakeCheckout(None, DIRTY))
    assert "checkout_before" not in walk.state["pending"]["specs"]
    land(walk.files, walk.git, "specs")

    walk.advance("specs")

    assert walk.state["ended"] is None


def test_a_checkout_unreadable_after_the_run_halts_the_walk():
    walk = Walk(checkout=FakeCheckout([], None))
    land(walk.files, walk.git, "specs")

    walk.advance("specs")

    assert walk.state["ended"] == "halted"
    assert f"the product checkout {PRODUCT} could not be read" in walk.state["ended_reason"]


def test_build_chain_wires_a_real_checkout(tmp_path):
    engine = cd.build_chain(str(tmp_path / "state.json"), notifier_command="",
                            engine_path="/pinned/chain_development.py")

    assert isinstance(engine.checkout, product_checkout.Checkout)


# --- added by the code-integrity review ----------------------------------------------------


def test_a_dirty_run_halts_with_the_dirt_whatever_its_outcome():
    """tl_instruction.md, TL Review Notes: a dirty checkout halts with the dirt as its reason,
    never the outcome's — a `failed` end included."""
    walk = Walk(checkout=FakeCheckout([], DIRTY))

    walk.advance("specs", "failed")

    assert walk.state["ended_reason"] == (
        "stopped at specs: " + product_checkout.left_dirty([], DIRTY, PRODUCT))


def test_a_relaunch_takes_its_own_reading_of_the_product_checkout():
    """tl_instruction.md, task 3: every launch and relaunch takes its own reading (CP-508), so a
    relaunched run is compared with the checkout it found, not the one the first launch found."""
    walk = Walk(through="plan", checkout=FakeCheckout([], [], ["?? between.txt"]))
    walk.git.commits[KEY] = [_pause(3), *TASK_COMMITS]

    walk.advance("implementation")

    assert walk.processes.launched[-1] == [SKILL_LAUNCHER, "development-implementation",
                                           PROJECT, KEY, "3"]
    assert walk.state["pending"]["implementation"]["checkout_before"] == ["?? between.txt"]


# --- the environment a record names (CP-628) --------------------------------------------


_ENV_HEAD = "Suite: green\n\nLanguage resolution:\n- python — declared in project.md\n"
_REAL_ENVIRONMENTS = [
    "Environment: macos-guest — swift-guest",
    "Environment: container — python:3.12, arm64",
    "Environment: owners-mac — no CI",
    "Environment: owners-mac — owner's ask",
]
_NO_COMMAND_CARD = "# Project Context — tracker\n\n**Test command:** none\n"


def _marker_walk(body: str, *, card: str | None = None, branch_card: str | None = None) -> Walk:
    walk = _walk_with_marker(body)
    if card is not None:
        walk.files.write_text(CARD, card)
    if branch_card is not None:
        walk.files.write_text(BRANCH_CARD, branch_card)
    walk.advance("implementation")
    return walk


def _report_walk(report: str, *, card: str | None = None, marker: str = MARKER_BODY) -> Walk:
    walk = Walk(through="changelog")
    walk.git.bodies[MARKER[0]] = marker
    land(walk.files, walk.git, "code-integrity")
    walk.files.write_text(f"{BRANCH_CHANGE}/code-integrity-report.md", report)
    if card is not None:
        walk.files.write_text(CARD, card)
    walk.advance("code-integrity")
    return walk


def _reason(walk: Walk) -> str:
    return walk.state["ended_reason"] or ""


def _went_on(walk: Walk) -> bool:
    return walk.state["ended"] is None


@pytest.mark.parametrize("environment", _REAL_ENVIRONMENTS)
def test_each_real_environment_kind_passes_without_a_fresh_resolution(environment):
    assert _went_on(_marker_walk(_ENV_HEAD + environment + "\n"))
    assert _went_on(_report_walk("Integrity: pass\n" + environment + "\n"))


@pytest.mark.parametrize("line", [
    "**Environment: owners-mac — no CI**",
    "*Environment: owners-mac — no CI*",
    "`Environment: owners-mac — no CI`",
    "__Environment: owners-mac — no CI__",
    "* Environment: owners-mac — no CI",
])
def test_a_dressed_environment_declaration_counts(line):
    assert _went_on(_marker_walk(_ENV_HEAD + line + "\n"))
    assert _went_on(_report_walk("Integrity: pass\n" + line + "\n"))


_CELL = "Environment: container — python:{v}, arm64\n"
_THREE_CELLS = "".join(_CELL.format(v=v) for v in ("3.11", "3.12", "3.13"))


# `none` is a kind only beside the card on main that has no command.


def test_none_environment_passes_beside_a_main_card_with_no_command():
    none = "Environment: none — no suite\n"

    assert _went_on(_marker_walk(_NO_SUITE_MARKER + none, card=_NO_COMMAND_CARD))
    assert _went_on(_report_walk("Integrity: pass\n" + none, card=_NO_COMMAND_CARD,
                                 marker=_NO_SUITE_MARKER + none))


# Every halt reason the chain gives today keeps its trigger and its order.


def test_an_unreadable_plan_and_a_missing_red_commit_precede_environment():
    unreadable = _shape_walk(None, [], _ENV_HEAD)
    no_red = _shape_walk(_TDD_ONE, [_task(1)], _ENV_HEAD)

    assert _reason(unreadable) == "stopped at implementation: unreadable-plan"
    assert _reason(no_red) == f"{_MISSING_RED} — task 1"


@pytest.mark.parametrize("report, reason", [
    ("Integrity: stopped\n", "integrity-stopped"),
    ("Integrity: passed\n", "missing-integrity"),
    ("no verdict here\n", "missing-integrity"),
], ids=["stopped", "not-exactly-pass", "no-line"])
def test_existing_integrity_failures_precede_environment(report, reason):
    assert f"stopped at code-integrity: {reason}" in _reason(_report_walk(report))


# The refusal holds on a settle and on a start or describe that enters beyond the step.


def test_a_re_close_is_not_grandfathered_by_the_marker_it_supersedes():
    superseded = ("z9y8x7", f"developer: {KEY} — implementation complete")
    walk = Walk(through="plan")
    walk.git.commits[KEY] = [MARKER, superseded]
    walk.git.bodies[superseded[0]] = "Language resolution:\n- python\n"
    walk.git.bodies[MARKER[0]] = "no declared line here\n"

    walk.advance("implementation")

    assert "stopped at implementation: missing-language" in walk.state["ended_reason"]


# --- a not-ready environment halts by name, ahead of the verdicts a missing run would read -------

_NOT_READY_LINE = ("Environment: not-ready — python:3.12, arm64: "
                   "the python packet states no install\n")


# --- only the first run of `Environment:` / `Failing:` lines is read (CP-854 to CP-857) -----

_MENTION = "`Environment:` lines are the bare lines at the top of this report.\n"
_REPORT_BLOCK = ("Environment: container — python:3.11, amd64\n"
                 "Environment: container — python:3.11, arm64\n"
                 "Environment: container — python:3.12, amd64\n"
                 "Environment: container — python:3.12, arm64\n"
                 "Environment: macos-guest — a-guest\n")


def test_a_report_whose_block_is_followed_by_a_wrapped_mention_walks_on():
    # The real report's shape: the verdict, the block of five, prose, and a wrapped line opening
    # with the quoted prefix. On main that line read as a sixth kind, `lines`.
    report = "Integrity: pass\n" + _REPORT_BLOCK + "\nThe chain reads the head; the\n" + _MENTION

    assert _went_on(_report_walk(report))


def test_a_bad_line_after_the_first_run_halts_nothing():
    unresolved = "Environment: unresolved — the runner cannot be read\n"
    for line in (unresolved, _NOT_READY_LINE):
        after = _THREE_CELLS + "\nprose\n" + line
        assert _went_on(_marker_walk(_ENV_HEAD + after)), line
        assert _went_on(_report_walk("Integrity: pass\n" + after)), line


def test_a_later_failing_mention_does_not_keep_a_red():
    marker = _marker_with(_DEFERRED_THREE.strip(),
                          "Failing: tests/test_bundle.py::test_cp_15 — task 3",
                          "Each case is named; the",
                          "`Failing:` lines name each failing case.")

    walk = _walk_with_marker(marker)
    walk.advance("implementation")

    assert walk.state["ended"] is None
    assert walk.skills_launched[-1] == "changelog-line"


def test_positive_fixture_updates_preserve_existing_assertions():
    # The shared passing fixtures name an environment, so every earlier positive test still
    # reaches the end it asserted; the failing-record fixtures are untouched.
    assert "Environment: " in MARKER_BODY
    assert "Environment: none — no suite" in _NO_SUITE_MARKER
    walk = Walk(through="changelog")
    land(walk.files, walk.git, "code-integrity")
    report = walk.files.files[os.path.normpath(f"{BRANCH_CHANGE}/code-integrity-report.md")]
    assert report.startswith("Integrity: pass\n") and "Environment: " in report


# --- the owner's ask for a Mac run: carried on the walk, set on the three gate consumers only ----


ASK_VARIABLE = "KENSAIAPP_GATE_OWNERS_MAC"


def _a_walk_state(**overrides) -> "cd.WalkState":
    return cd.WalkState(instance_root=INSTANCE, product_path=PRODUCT, project=PROJECT,
                        core_dir=CORE, shim_dir=LOGS, engine_path=ENGINE, key=KEY,
                        walk_id="walk-1", product_docs=f"{PRODUCT}/docs", **overrides)


def test_explicit_start_ask_round_trips_in_state(tmp_path):
    code, asked = _start_through_main(tmp_path, "--gate-owners-mac")
    assert code == 0
    assert json.loads(asked.read_text())["gate_owners_mac"] is True

    code, unasked = _start_through_main(tmp_path / "other")
    assert code == 0
    assert json.loads(unasked.read_text())["gate_owners_mac"] is False

    assert cd.WalkState.from_json(_a_walk_state(gate_owners_mac=True).to_json()).gate_owners_mac
    older = _a_walk_state().to_json()
    del older["gate_owners_mac"]
    assert cd.WalkState.from_json(older).gate_owners_mac is False


def _ask_in(processes, index: int = -1):
    return processes.calls[index]["env"].get(ASK_VARIABLE)


def test_every_audit_run_drops_an_inherited_ask_even_when_the_walk_asked():
    walk = Walk(through="changelog", gate_owners_mac=True)
    land(walk.files, walk.git, "code-integrity")
    walk.advance("code-integrity")
    land(walk.files, walk.git, "security")
    inherited = {"PATH": "/usr/bin", ASK_VARIABLE: "1"}
    before = len(walk.processes.calls)

    build(walk.files, git=walk.git, processes=walk.processes, notifier=walk.notifier,
          lock=walk.lock, environ=inherited).advance("security", "completed")

    audits = walk.processes.calls[before:]
    assert len(audits) == 4
    assert [call["env"].get(ASK_VARIABLE) for call in audits] == [None] * 4


def test_advance_resume_and_recovery_keep_walk_ask():
    ambient = {"PATH": "/usr/bin"}
    walk = Walk(through="plan", gate_owners_mac=True)
    assert walk.state["gate_owners_mac"] is True
    assert _ask_in(walk.processes) is None

    # A fresh process over the same state, whose own environment says nothing of the ask.
    walk.git.commits[KEY] = [_pause(3), *TASK_COMMITS]
    build(walk.files, git=walk.git, processes=walk.processes, environ=ambient).advance(
        "implementation", "completed")
    assert walk.processes.launched[-1][-1] == "3"
    assert walk.state["gate_owners_mac"] is True
    assert _ask_in(walk.processes) is None

    # A failed run resumed from its last commit.
    walk.git.commits[KEY] = [_pause(3), *TASK_COMMITS]
    build(walk.files, git=walk.git, processes=walk.processes, environ=ambient).advance(
        "implementation", "failed")
    assert walk.state["gate_owners_mac"] is True
    assert _ask_in(walk.processes) is None

    # A missing marker recovered once.
    recovery = Walk(through="plan", gate_owners_mac=True)
    recovery.git.commits[KEY] = []
    recovery.files.write_text(f"{BRANCH_CHANGE}/tl_instruction.md", _instruction(1, 2))
    build(recovery.files, git=recovery.git, processes=recovery.processes,
          environ=ambient).advance("implementation", "completed")
    assert recovery.state["marker_recoveries"] == 1
    assert recovery.state["gate_owners_mac"] is True
    assert _ask_in(recovery.processes) is None

    # An ordinary advance past the developer: the changelog step is no consumer, so its launch
    # carries no ask, and the next consumer after it carries the walk's stored one again.
    landed = Walk(through="plan", gate_owners_mac=True)
    land(landed.files, landed.git, "implementation")
    build(landed.files, git=landed.git, processes=landed.processes, environ=ambient).advance(
        "implementation", "completed")
    assert landed.processes.launched[-1][1] == "changelog-line"
    assert _ask_in(landed.processes) is None
    land(landed.files, landed.git, "changelog")
    build(landed.files, git=landed.git, processes=landed.processes, environ=ambient).advance(
        "changelog", "completed")
    assert landed.processes.launched[-1][1] == "development-code-integrity"
    assert landed.state["gate_owners_mac"] is True
    assert _ask_in(landed.processes) is None

    # A walk that never asked stays unasked whatever its later environment holds.
    unasked = Walk(through="plan")
    land(unasked.files, unasked.git, "implementation")
    build(unasked.files, git=unasked.git, processes=unasked.processes,
          environ={"PATH": "/usr/bin", ASK_VARIABLE: "1"}).advance("implementation", "completed")
    assert _ask_in(unasked.processes) is None


def test_product_records_and_card_cannot_create_owner_ask():
    disk, git = _through("plan")
    disk[f"{INSTANCE}/system/projects/{PROJECT}/project.md"] = (
        "**Test command:** pytest\n**Gate owners mac:** yes\nKENSAIAPP_GATE_OWNERS_MAC=1\n")
    disk[f"{PRODUCT}/docs/adr.md"] = (
        "Run the gate on the owner's Mac. KENSAIAPP_GATE_OWNERS_MAC=1\n"
    )
    processes = FakeProcesses()

    files = FakeFiles(disk)

    start(build(files, git=git, processes=processes))

    assert _ask_in(processes) is None
    assert saved(files)["gate_owners_mac"] is False


def test_describe_with_ask_remains_read_only(tmp_path, capsys):
    instance = _instance_with_one_change(tmp_path)
    state = instance / "system" / "logs" / "chain-change-state.json"

    code = cd.main(["--describe", str(state), "--instance-root", str(instance),
                    "--project", PROJECT, "--gate-owners-mac"])

    assert code == 0
    assert "key=" in capsys.readouterr().out
    assert not state.exists()


def test_a_start_only_ask_on_an_advance_does_not_replace_the_stored_authority(tmp_path):
    code, state = _start_through_main(tmp_path)
    assert code == 0
    stored = json.loads(state.read_text())
    assert stored["gate_owners_mac"] is False

    cd.main(["--advance", str(state), next(iter(stored["pending"] or {"specs": 0})), "completed",
             "--gate-owners-mac"])

    assert json.loads(state.read_text())["gate_owners_mac"] is False


# ==================================================================================================
# The walk stops before implementation only when the product owes an environment decision
# ==================================================================================================

DECISION_OWED = (
    "environment-decision-owed — the product owes an environment decision, so implementation "
    "was not launched: {detail}. To go on, record the environment for the product's gates in "
    "its decision files and start the walk again, or start it again with the owner's ask "
    "(--gate-owners-mac).")
CHECK_UNAVAILABLE = (
    "environment-check-unavailable — implementation was not launched, because the walk cannot "
    "tell whether the product owes an environment decision: {problem}. To go on, correct what "
    "that names and start the walk again.")
OWED_STOP = "stopped at implementation: " + DECISION_OWED.format(detail=OWING.detail)
ROUTES = ["start", "no-text", "text"]


class Guarded:
    """A walk over `steps` that reaches the implementation launch by `route`: entered there by a
    start, or advanced to it from a no-text plan or from the content step."""

    def __init__(self, steps, route, check, **start_arguments):
        self.steps, self.check = steps, check
        self.processes, self.notifier = FakeProcesses(), FakeNotifier()
        entering = {"start": "implementation", "no-text": "plan", "text": "content"}[route]
        disk, self.git = _entering_at(entering, steps)
        self.files = FakeFiles(disk)
        start(self.engine(), **start_arguments)
        if route == "no-text":
            land(self.files, self.git, "plan")
            self.engine().advance("plan", "completed")
        elif route == "text":
            land(self.files, self.git, "content")
            self.engine().advance("content", "completed")

    def engine(self, **arguments):
        return build(self.files, git=self.git, processes=self.processes, notifier=self.notifier,
                     steps=self.steps, environment_check=self.check, **arguments)

    @property
    def state(self) -> dict:
        return saved(self.files)

    @property
    def launched(self) -> list[str]:
        return [argv[1] for argv in self.processes.launched]

    def implementation_shims(self) -> list[str]:
        return [path for path in self.files.files
                if path.endswith(".sh") and "implementation" in path]


@pytest.mark.parametrize("steps", [cd.CHANGE_STEPS, cd.WALK_STEPS])
@pytest.mark.parametrize("route", ROUTES)
def test_owed_environment_decision_stops_before_implementation(steps, route):
    walk = Guarded(steps, route, FakeEnvironmentCheck(OWING))

    assert walk.state["ended"] == "halted"
    assert walk.state["ended_reason"] == OWED_STOP
    assert walk.state["pending"] == {}
    assert "development-implementation" not in walk.launched
    assert walk.implementation_shims() == []
    assert len(walk.check.calls) == 1
    assert walk.notifier.messages[-1].endswith(OWED_STOP)

    resolving = Guarded(steps, route, FakeEnvironmentCheck(RESOLVING))
    assert resolving.state["ended"] is None
    assert resolving.launched[-1] == "development-implementation"
    assert set(resolving.state["pending"]) == {"implementation"}


@pytest.mark.parametrize("answer", [RESOLVING, UNRESOLVED], ids=["resolves", "does-not-resolve"])
@pytest.mark.parametrize("route", ROUTES)
def test_other_check_answers_continue_to_implementation(route, answer):
    # `does not resolve` carries exit status 1, as `owes a decision` does: the answer decides.
    walk = Guarded(cd.CHANGE_STEPS, route, FakeEnvironmentCheck(answer))

    assert walk.state["ended"] is None
    assert walk.launched[-1] == "development-implementation"
    assert len(walk.check.calls) == 1


def test_the_check_is_asked_about_this_change_and_this_cores_directory():
    walk = Guarded(cd.CHANGE_STEPS, "start", FakeEnvironmentCheck())

    assert walk.check.calls == [(layout(), CORE)]


def test_only_the_walks_stored_ask_bypasses_the_check():
    asked = Guarded(cd.CHANGE_STEPS, "start", FakeEnvironmentCheck(OWING),
                    gate_owners_mac=True)

    assert asked.state["ended"] is None
    assert asked.check.calls == []
    assert ASK_VARIABLE not in asked.processes.calls[-1]["env"]

    # An ambient variable of the engine's own environment is no ask: the walk still stops.
    disk, git = _entering_at("implementation", cd.CHANGE_STEPS)
    check, processes = FakeEnvironmentCheck(OWING), FakeProcesses()
    files = FakeFiles(disk)
    start(build(files, git=git, processes=processes, environment_check=check,
                environ={"PATH": "/usr/bin", ASK_VARIABLE: "1"}))
    assert saved(files)["ended_reason"] == OWED_STOP
    assert processes.launched == []

    # Nor can a field of the planning evidence: the check port is handed no inputs of its own.
    assert len(check.calls) == 1


def test_a_paused_relaunch_checks_again_and_stops_before_the_launch():
    check = FakeEnvironmentCheck(RESOLVING, OWING)
    walk = Walk(through="plan", environment_check=check)
    walk.git.commits[KEY] = [_pause(3), *TASK_COMMITS]

    walk.advance("implementation")

    assert len(check.calls) == 2
    assert walk.state["ended_reason"] == OWED_STOP
    assert len(walk.processes.launched) == 1
    assert walk.state["pending"] == {}


def test_a_failed_relaunch_checks_again_and_stops_before_the_launch():
    check = FakeEnvironmentCheck(RESOLVING, OWING)
    walk = Walk(through="plan", environment_check=check)
    walk.git.commits[KEY] = [_pause(3), *TASK_COMMITS]

    walk.advance("implementation", "failed")

    assert len(check.calls) == 2
    assert walk.state["ended_reason"] == OWED_STOP
    assert len(walk.processes.launched) == 1


def test_a_missing_marker_recovery_checks_again_and_stops_before_the_launch():
    check = FakeEnvironmentCheck(RESOLVING, OWING)
    walk = Walk(through="plan", environment_check=check)

    walk.advance("implementation")

    assert len(check.calls) == 2
    assert walk.state["ended_reason"] == OWED_STOP
    assert len(walk.processes.launched) == 1
    assert not any(path.endswith("implementation-recovery.sh") for path in walk.files.files)


def test_an_explicit_restart_checks_again():
    files, git = _stopped_deferred_change()
    check, processes = FakeEnvironmentCheck(OWING), FakeProcesses()

    start(build(files, git=git, processes=processes, steps=cd.WALK_STEPS,
                environment_check=check))

    assert len(check.calls) == 1
    assert processes.launched == []
    assert saved(files)["ended_reason"] == OWED_STOP


def test_describe_other_steps_and_a_completed_marker_perform_no_check():
    check = FakeEnvironmentCheck()
    files, git = _through("plan")
    describe(build(FakeFiles(files), git=git, environment_check=check))
    assert check.calls == []

    walk = Walk(through="design", environment_check=check)
    land(walk.files, walk.git, "plan")
    walk.advance("plan")
    assert len(check.calls) == 1
    land(walk.files, walk.git, "implementation")
    walk.advance("implementation")
    assert walk.skills_launched[-1] == "changelog-line"
    assert len(check.calls) == 1


@pytest.mark.parametrize("route", ROUTES)
def test_an_unavailable_check_halts_without_launch(route):
    problem = 'the change\'s plan has no "Gate environment inputs" section'
    check = FakeEnvironmentCheck(cd.EnvironmentCheckUnavailable(problem))

    walk = Guarded(cd.CHANGE_STEPS, route, check)

    assert walk.state["ended"] == "halted"
    assert walk.state["ended_reason"] == (
        "stopped at implementation: " + CHECK_UNAVAILABLE.format(problem=problem))
    assert "environment-decision-owed" not in walk.state["ended_reason"]
    assert "red-suite" not in walk.state["ended_reason"]
    assert walk.state["pending"] == {} and walk.implementation_shims() == []
    assert "development-implementation" not in walk.launched


def test_the_production_adapter_is_wired_at_the_composition_root(tmp_path):
    chain = cd.build_chain(str(tmp_path / "state.json"), notifier_command="",
                           engine_path="/pinned/chain_development.py")

    assert isinstance(chain.environment_check, cd.GateEnvironmentCheck)


def test_the_production_adapter_reads_the_guest_from_the_login_job(monkeypatch, tmp_path):
    monkeypatch.setenv("HOME", str(tmp_path))
    chain = cd.build_chain(str(tmp_path / "state.json"), notifier_command="",
                           engine_path="/pinned/chain_development.py")

    job = chain.environment_check.guest_job
    assert isinstance(job, cd.gate_suite.GuestJob)
    assert (job.path, job.home) == (tmp_path / cd.gate_suite.GUEST_JOB, str(tmp_path))


# --- the production adapter, over real repositories ----------------------------------------

from chain import Files as RealFiles  # noqa: E402
from testing.test_gate_suite_findings_support import CI_FILE, CI_NONE, CI_TEXT, raw_input, source  # noqa: E402

CORE_DIRECTORY = str(Path(cd.__file__).resolve().parent.parent)
INPUTS_HEADING = "## Gate environment inputs"
SUITE_CARD = "**Test command:** python3 -m pytest -q"
PLAN_UNDER_TEST = "# Tech Lead instruction\n\n{section}\n## Project layout\n\nlayout\n"


def _plan_with(raw=None, *, fence="```json", body=None, copies=1) -> str:
    text = body if body is not None else json.dumps(raw)
    section = f"{INPUTS_HEADING}\n\n{fence}\n{text}\n```\n"
    return PLAN_UNDER_TEST.format(section="\n".join([section] * copies))


def _commit_all(directory: Path, message: str) -> None:
    _git(directory, "add", "-A")
    _git(directory, "commit", "-q", "--allow-empty", "-m", message)


def _write_tree(root: Path, files: dict[str, str]) -> None:
    for relative, text in files.items():
        target = root / relative
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(text)


def _primary(files: dict[str, str] | None) -> dict[str, str]:
    return {"README.md": "x\n"} if files is None else files


class RealChange:
    """A change over real repositories: the instance with its worktree for the key, and the
    product in it at `where`, or in a repository of its own (`external`)."""

    def __init__(self, tmp_path: Path, where: str, *, worktree_files: dict[str, str],
                 primary_files: dict[str, str] | None = None, command: str = SUITE_CARD):
        self.instance = tmp_path / "instance"
        self.instance.mkdir(parents=True)
        _git(self.instance, "init", "-q", "-b", "main")
        self.external = where == "external"
        if self.external:
            self.product_repo = tmp_path / "product"
            self.product_repo.mkdir(parents=True)
            _git(self.product_repo, "init", "-q", "-b", "main")
            _write_tree(self.product_repo, _primary(primary_files))
            _commit_all(self.product_repo, "root")
            declared, self.inside = str(self.product_repo), ""
        else:
            declared, self.inside = where, ("" if where == "." else where)
            _write_tree(self.instance / self.inside, _primary(primary_files))
        card = f"# Project Context\n\n**Product path:** {declared}\n{command}\n"
        _write_tree(self.instance, {f"system/projects/{PROJECT}/project.md": card})
        _commit_all(self.instance, "root")
        self.worktree = self.instance / ".worktrees" / KEY
        _git(self.instance, "worktree", "add", "-q", "-b", KEY, str(self.worktree))
        if self.external:
            self.product_tree = self.product_repo / ".worktrees" / KEY
            _git(self.product_repo, "worktree", "add", "-q", "-b", KEY, str(self.product_tree))
            self.product_root = self.product_tree
        else:
            self.product_root = self.worktree / self.inside
        _write_tree(self.product_root, worktree_files)
        _commit_all(self.product_root if self.external else self.worktree, "product files")
        self.change = cd.ChangeLayout(str(self.instance), PROJECT, KEY)

    def at(self, relative: str) -> str:
        """A product file as the gate's sources name it: relative to the product's checkout."""
        return f"{self.inside}/{relative}" if self.inside and not self.external else relative

    def linux_ci(self) -> dict:
        return {"finding": "readable", "runners": [{
            "platform": "linux",
            "source": source(self.at(CI_FILE), "runs-on: ubuntu-latest")}]}

    def plan(self, text: str | None) -> None:
        path = Path(self.change.branch_change_folder) / "tl_instruction.md"
        path.parent.mkdir(parents=True, exist_ok=True)
        if text is None:
            path.unlink(missing_ok=True)
        else:
            path.write_text(text)

    def check(self, **adapter):
        adapter.setdefault("guest_job", NoGuestJob())
        adapter.setdefault("gate_files", gate_suite.ReadOnlyFiles())
        adapter.setdefault("contract", cd._real_contract)
        adapter.setdefault("tracked_files", cd._real_tracked_files)
        adapter.setdefault("record_reader", gate_suite.GitRecordReader(subprocess.run))
        adapter.setdefault("gate_check", gate_suite.check_gate)
        return cd.GateEnvironmentCheck(files=RealFiles(), **adapter).check(
            self.change, CORE_DIRECTORY)

    def commit_to_main(self, relative: str, text: str) -> None:
        """A product file committed to the product repository's `main` alone: the change's branch,
        its worktree and its plan stay as they were."""
        repo = self.product_repo if self.external else self.instance
        target = repo / self.inside / relative
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(text)
        _git(repo, "add", str(target))
        _git(repo, "commit", "-q", "-m", f"main records {relative}")


class NoGuestJob:
    """A host whose login job starts no guest (`gate_suite.GuestJob`)."""

    def guest(self):
        return None


LAYOUTS = ["in-repo-root", "in-repo-nested", "external"]
WHERE = {"in-repo-root": ".", "in-repo-nested": "apps/widget", "external": "external"}
PRODUCT_FILES = {CI_FILE: CI_TEXT, "src/app.py": "print()\n"}


def _undeclared_python(ci, **changes) -> dict:
    raw = raw_input(ci=ci, languages=("python",), candidates=[], guest=None, **changes)
    raw["languages"] = {"declared": None, "invoked": None}
    return raw


def test_the_adapter_hands_its_login_job_to_the_gate_check(tmp_path):
    change = RealChange(tmp_path, ".", worktree_files=PRODUCT_FILES)
    change.plan(_plan_with(raw_input(ci=CI_NONE, languages=("python",), candidates=[],
                                     guest=None)))
    job = NoGuestJob()
    gate_check = create_autospec(gate_suite.check_gate, side_effect=gate_suite.check_gate)

    change.check(guest_job=job, gate_check=gate_check)

    gate_check.assert_called_once()
    assert gate_check.call_args.kwargs["guest_job"] is job


@pytest.mark.parametrize("layout_name", LAYOUTS)
def test_real_environment_adapter_reads_the_products_change_worktree(tmp_path, layout_name):
    # The primary checkout holds none of the product's CI or sources; only the change's worktree
    # does, so an answer drawn from the primary checkout could not name python.
    change = RealChange(tmp_path, WHERE[layout_name], worktree_files=PRODUCT_FILES)
    change.plan(_plan_with(_undeclared_python(change.linux_ci())))

    owed = change.check()

    assert owed.answer is gate_suite.CheckAnswer.OWES_DECISION
    assert "no container default exists for python" in owed.detail
    assert owed.status == 1

    change.plan(_plan_with(raw_input(ci=CI_NONE, languages=("python",), candidates=[],
                                     guest=None)))
    resolved = change.check()
    assert resolved.answer is gate_suite.CheckAnswer.RESOLVES
    assert resolved.detail == (
        "owners-mac: the product has no CI, so its gates run on the owner's Mac")


@pytest.mark.parametrize("layout_name", LAYOUTS)
def test_a_decision_changed_after_planning_is_reopened_and_continues(tmp_path, layout_name):
    held = "The gates run on the owner's Mac."
    change = RealChange(tmp_path, WHERE[layout_name],
                        worktree_files={**PRODUCT_FILES, "docs/nfdr.md": f"## 8\n{held}\n"})
    override = {"environment": "owners-mac", "source": source(change.at("docs/nfdr.md"), held)}
    change.plan(_plan_with(raw_input(ci=change.linux_ci(), languages=("python",),
                                     candidates=[], guest=None, override=override)))

    assert change.check().answer is gate_suite.CheckAnswer.RESOLVES

    (change.product_root / "docs/nfdr.md").write_text("## 8\nNothing is recorded.\n")
    # `main` holds a section eight with no declaration, so the branch's frozen quote still decides.
    change.commit_to_main("docs/nfdr.md", NFDR_SECTION_SEVEN + "## 8\nNothing is recorded.\n")
    after = change.check()

    assert after.answer is gate_suite.CheckAnswer.DOES_NOT_RESOLVE
    assert after.status == 1
    assert after.detail == (
        "the override in the product's decision files cannot be used, because its source, "
        f"{change.at('docs/nfdr.md')}, does not contain the text the input quotes from it")
    check, processes = FakeEnvironmentCheck(after), FakeProcesses()
    files, git = _entering_at("implementation", cd.CHANGE_STEPS)
    start(build(FakeFiles(files), git=git, processes=processes, environment_check=check))
    assert processes.launched[-1][1] == "development-implementation"


# --- the walk reads the decision the product's main branch holds now ------------------------

EMBEDDED_DECISION = (
    "- **QC-7:** The product's gates run on the owner's Mac — `environment: owners-mac`, the "
    "owner's call when the packet defaults did not resolve. Verified by: the gate check answers "
    "`resolves`.")
NFDR_SECTION_SEVEN = "# Product\n\n## 7. Quality\n\n- **QC-0:** nothing to run\n\n"
NFDR_WITH_DECISION = (NFDR_SECTION_SEVEN + "## 8. Operational constraints\n\n"
                      + EMBEDDED_DECISION + "\n")
RESOLVES_ON_MAIN = ("owners-mac: the product's decision files choose the owner's Mac for its "
                    "gates")
GATE_LINE_ON_MAIN = "Environment: owners-mac — product's decision"


class RealCheck:
    """The production check over a real change, handed to the walk as its check port. The walk's
    own change layout is a fake disk; the check reads the real repositories."""

    def __init__(self, change: RealChange, **adapter):
        self.change, self.adapter, self.calls = change, adapter, []

    def check(self, change, core_dir):
        self.calls.append((change, core_dir))
        return self.change.check(**self.adapter)


class ScriptedRecord:
    """A read-at-revision collaborator that answers each ask from the next script entry: a text,
    `None` for a file `main` does not hold, or an exception for a read that fails."""

    def __init__(self, *script):
        self.script, self.asks = list(script), 0
        self.calls: list[tuple] = []

    def main_revision(self, repository: str):
        self.calls.append(("main", repository))
        self.asks += 1
        if isinstance(self.script[self.asks - 1], BaseException):
            raise self.script[self.asks - 1]
        return f"rev{self.asks}"

    def file_at(self, repository: str, revision: str, path: str):
        self.calls.append(("file", repository, revision, path))
        return self.script[self.asks - 1]


class IssuingProcesses:
    """The gate's execution collaborators: a suite issue answers a chosen status and records its
    argv and directory. Nothing is started."""

    def __init__(self, status: int = 3):
        self.status, self.issued, self.probes = status, [], []

    def probe(self, argv):
        self.probes.append(list(argv))
        return gate_suite.Completed(0, "", "")

    def issue(self, argv, *, cwd):
        self.issued.append((list(argv), cwd))
        return gate_suite.Completed(self.status, "", "")


class NoGuestLock:
    @contextlib.contextmanager
    def hold(self):
        yield


@pytest.mark.parametrize("layout_name", LAYOUTS)
def test_walk_resumes_after_main_records_environment(tmp_path, layout_name):
    change = RealChange(tmp_path, WHERE[layout_name], worktree_files=PRODUCT_FILES)
    plan = _plan_with(_undeclared_python(change.linux_ci()))
    change.plan(plan)
    plan_bytes = (Path(change.change.branch_change_folder) / "tl_instruction.md").read_bytes()
    check = RealCheck(change)
    walk = Guarded(cd.CHANGE_STEPS, "start", check)

    owed = change.check()
    assert owed.answer is gate_suite.CheckAnswer.OWES_DECISION
    assert walk.state["ended"] == "halted"
    assert walk.state["ended_reason"] == (
        "stopped at implementation: " + DECISION_OWED.format(detail=owed.detail))
    assert "development-implementation" not in walk.launched

    change.commit_to_main("docs/nfdr.md", NFDR_WITH_DECISION)
    start(walk.engine())

    resolved = change.check()
    assert resolved.answer is gate_suite.CheckAnswer.RESOLVES
    assert resolved.detail == RESOLVES_ON_MAIN
    assert walk.state["ended"] is None
    assert walk.launched[-1] == "development-implementation"
    assert "environment-decision-owed" not in json.dumps(walk.state)
    assert "environment-check-unavailable" not in json.dumps(walk.state)
    assert (Path(change.change.branch_change_folder) / "tl_instruction.md").read_bytes() \
        == plan_bytes
    assert not (change.product_root / "docs/nfdr.md").exists()

    # The gates read the same decision at their own asks: real acquisition and resolution, with
    # only the execution handed in, and no owner's ask.
    raw = _undeclared_python(change.linux_ci())
    processes, out, err = IssuingProcesses(status=3), io.StringIO(), io.StringIO()
    pools = create_autospec(gate_suite.ThreadPools, spec_set=True, instance=True)
    host = gate_suite.Host(
        files=gate_suite.build_host().files,
        contract=lambda worktree, project, key: cd._real_contract(change.change),
        processes=processes, new_token=lambda: "token", core_root=Path(CORE_DIRECTORY),
        guest_lock=NoGuestLock(), record_reader=gate_suite.GitRecordReader(subprocess.run),
        guest_job=NoGuestJob(), pools=pools)
    result = gate_suite.run_gate(
        gate="close", step="close", worktree=change.change.worktree, project=PROJECT,
        key=KEY, inputs=raw, owners_ask=False, host=host, out=out, err=err)
    assert pools.mock_calls == []
    assert result.environment_line == GATE_LINE_ON_MAIN
    assert out.getvalue().splitlines()[0] == GATE_LINE_ON_MAIN
    assert result.suite_issued and result.status == 3
    assert result.command == "python3 -m pytest -q"
    assert result.cwd == str(change.product_root if change.external else change.worktree)
    assert [cwd for _, cwd in processes.issued] == [result.cwd]


NO_DECISION_ON_MAIN = {
    "no decision file": None,
    "no section eight": NFDR_SECTION_SEVEN,
    "section eight without a declaration": (NFDR_SECTION_SEVEN
                                            + "## 8. Operational constraints\n\nNothing yet.\n"),
}


@pytest.mark.parametrize("held", sorted(NO_DECISION_ON_MAIN))
@pytest.mark.parametrize("layout_name", LAYOUTS)
def test_walk_without_a_current_decision_keeps_its_owed_stop(tmp_path, layout_name, held):
    change = RealChange(tmp_path, WHERE[layout_name], worktree_files=PRODUCT_FILES)
    change.plan(_plan_with(_undeclared_python(change.linux_ci())))
    if NO_DECISION_ON_MAIN[held] is not None:
        change.commit_to_main("docs/nfdr.md", NO_DECISION_ON_MAIN[held])
    owed = change.check()
    stop = "stopped at implementation: " + DECISION_OWED.format(detail=owed.detail)

    walk = Guarded(cd.CHANGE_STEPS, "start", RealCheck(change))
    assert walk.state["ended_reason"] == stop
    again = walk.engine()
    start(again)

    assert owed.answer is gate_suite.CheckAnswer.OWES_DECISION
    assert "no container default exists for python" in owed.detail
    assert walk.state["ended_reason"] == stop
    assert "development-implementation" not in walk.launched
    assert len(walk.check.calls) == 2


def test_walk_refreshes_record_context_on_each_ask(tmp_path):
    change = RealChange(tmp_path, ".", worktree_files=PRODUCT_FILES)
    change.plan(_plan_with(_undeclared_python(change.linux_ci())))
    plan_bytes = (Path(change.change.branch_change_folder) / "tl_instruction.md").read_bytes()
    read_failure = gate_suite.RecordReadFailure("the object store is damaged")
    reader = ScriptedRecord(None, NFDR_WITH_DECISION, NFDR_WITH_DECISION, read_failure,
                            NFDR_SECTION_SEVEN)

    first = change.check(record_reader=reader)
    second = change.check(record_reader=reader)
    third = change.check(record_reader=reader)
    with pytest.raises(cd.EnvironmentCheckUnavailable) as unavailable:
        change.check(record_reader=reader)
    fifth = change.check(record_reader=reader)

    assert [first.answer, second.answer, third.answer, fifth.answer] == [
        gate_suite.CheckAnswer.OWES_DECISION, gate_suite.CheckAnswer.RESOLVES,
        gate_suite.CheckAnswer.RESOLVES, gate_suite.CheckAnswer.OWES_DECISION]
    assert second.detail == RESOLVES_ON_MAIN
    assert reader.asks == 5
    assert str(unavailable.value) == (
        "the gate tool could not make the check: the product's docs/nfdr.md cannot be read from "
        f"the main branch of {change.instance}: the object store is damaged")
    assert (Path(change.change.branch_change_folder) / "tl_instruction.md").read_bytes() \
        == plan_bytes


def test_walks_stored_owners_ask_bypasses_record_acquisition(tmp_path):
    change = RealChange(tmp_path, ".", worktree_files=PRODUCT_FILES)
    change.plan(_plan_with(_undeclared_python(change.linux_ci())))
    unreadable = ScriptedRecord(gate_suite.RecordReadFailure("unreadable"))

    asked = Guarded(cd.CHANGE_STEPS, "start", RealCheck(change, record_reader=unreadable),
                    gate_owners_mac=True)

    assert asked.state["ended"] is None
    assert asked.launched[-1] == "development-implementation"
    assert asked.check.calls == [] and unreadable.calls == []

    # An ambient variable of the engine's own environment is no ask: the record is read, fails,
    # and the walk stops on it.
    disk, git = _entering_at("implementation", cd.CHANGE_STEPS)
    check, processes = RealCheck(change, record_reader=unreadable), FakeProcesses()
    files = FakeFiles(disk)
    start(build(files, git=git, processes=processes, environment_check=check,
                environ={"PATH": "/usr/bin", ASK_VARIABLE: "1"}))
    assert "environment-check-unavailable" in saved(files)["ended_reason"]
    assert processes.launched == []
    assert unreadable.asks == 1


UNAVAILABLE_PLANS = {
    "no plan file": (None, 'the change\'s plan has no "Gate environment inputs" section'),
    "no section": ("# Plan\n\nnothing\n",
                   'the change\'s plan has no "Gate environment inputs" section'),
    "no block": (PLAN_UNDER_TEST.format(section=f"{INPUTS_HEADING}\n\nprose only\n"),
                 'the change\'s plan holds no JSON block under "Gate environment inputs"'),
    "two blocks": (PLAN_UNDER_TEST.format(
        section=f"{INPUTS_HEADING}\n\n```json\n{{}}\n```\n\n```json\n{{}}\n```\n"),
        'the change\'s plan holds more than one JSON block under "Gate environment inputs"'),
    "two sections": (_plan_with({}, copies=2),
                     'the change\'s plan holds more than one JSON block under '
                     '"Gate environment inputs"'),
    "not json": (_plan_with(body="not json"),
                 'the block under "Gate environment inputs" in the change\'s plan is not JSON: '
                 "Expecting value: line 1 column 1 (char 0)"),
}


@pytest.mark.parametrize("name", sorted(UNAVAILABLE_PLANS))
def test_unavailable_planning_evidence_is_named_exactly(tmp_path, name):
    plan, problem = UNAVAILABLE_PLANS[name]
    change = RealChange(tmp_path, ".", worktree_files=PRODUCT_FILES)
    change.plan(plan)

    with pytest.raises(cd.EnvironmentCheckUnavailable) as raised:
        change.check()

    assert str(raised.value) == problem


def test_a_heading_inside_a_fence_is_not_a_section(tmp_path):
    change = RealChange(tmp_path, ".", worktree_files=PRODUCT_FILES)
    change.plan(f"# Plan\n\n```\n{INPUTS_HEADING}\n```\n")

    with pytest.raises(cd.EnvironmentCheckUnavailable, match="has no .Gate environment inputs"):
        change.check()


def test_a_plan_in_the_templates_shape_holds_one_block_before_its_tasks(tmp_path):
    # `tl_instruction_template.md` puts the section straight before the task blocks, with no `## `
    # heading between, and `development-plan` carries a design hint into a task as a fenced
    # `# Hint:` block. The section's one JSON block is still the only one under it.
    change = RealChange(tmp_path, ".", worktree_files=PRODUCT_FILES)
    raw = raw_input(ci=CI_NONE, languages=("python",), candidates=[], guest=None)
    change.plan(
        f"# Tech Lead instruction\n\n{INPUTS_HEADING}\n\n```json\n{json.dumps(raw)}\n```\n\n"
        "### Task 1: Module (`module.py`)\n\n#### Implement\n\nInfer from failing tests.\n\n"
        "```text\n# Hint:\nKeep policy in one place.\n```\n\n"
        "#### Verification gate\n\nRun:\n\n```sh\npython3 -m pytest -q\n```\n\n"
        "### Task 2: Prose (`README.md`)\n\n```text\nan example\n```\n")

    answer = change.check()

    assert answer.answer is gate_suite.CheckAnswer.RESOLVES
    assert answer.detail == (
        "owners-mac: the product has no CI, so its gates run on the owner's Mac")


def test_unreadable_paths_tracked_files_and_a_non_object_are_named(tmp_path):
    change = RealChange(tmp_path, ".", worktree_files=PRODUCT_FILES)
    change.plan(_plan_with(["not", "an", "object"]))
    with pytest.raises(cd.EnvironmentCheckUnavailable) as raised:
        change.check()
    assert str(raised.value) == "the gate tool could not make the check: input must be an object"

    (change.worktree / f"system/projects/{PROJECT}/project.md").unlink()
    with pytest.raises(cd.EnvironmentCheckUnavailable) as raised:
        change.check()
    assert str(raised.value).startswith("the product's paths cannot be resolved: ")

    missing = RealChange(tmp_path / "second", "apps/absent", worktree_files={},
                         primary_files={})
    missing.plan(_plan_with({}))
    with pytest.raises(cd.EnvironmentCheckUnavailable) as raised:
        missing.check()
    assert str(raised.value).startswith("the product's tracked files cannot be listed: ")


def test_an_explicit_empty_object_is_evidence(tmp_path):
    # A card with no suite needs no environment, so `{}` resolves without reading any of it.
    none_card = RealChange(tmp_path / "none", ".", worktree_files=PRODUCT_FILES,
                           command="**Test command:** none")
    none_card.plan(_plan_with({}))
    assert none_card.check().answer is gate_suite.CheckAnswer.RESOLVES

    # A card with a suite and no CI evidence is the real check's own answer, never "unavailable".
    suite = RealChange(tmp_path / "suite", ".", worktree_files=PRODUCT_FILES)
    suite.plan(_plan_with({}))
    assert suite.check().answer is gate_suite.CheckAnswer.DOES_NOT_RESOLVE


def test_an_empty_tracked_inventory_is_a_valid_snapshot(tmp_path):
    change = RealChange(tmp_path, "apps/empty", worktree_files={}, primary_files={})
    # The CI file is readable but untracked, so the inventory stays empty and nothing is inferred.
    _write_tree(change.product_root, {CI_FILE: CI_TEXT})
    change.plan(_plan_with(_undeclared_python(change.linux_ci())))

    answer = change.check()

    assert answer.answer is gate_suite.CheckAnswer.OWES_DECISION
    assert "no language was resolved" in answer.detail


# --- a Linux matrix resolves before implementation (CP-781) -------------------------------------

from testing.test_gate_suite_matrices_support import (  # noqa: E402
    GUEST_LINES, LINUX_LINES, MATRIX_CI_TEXT, MIXED_CI_TEXT, MIXED_VERSIONS, matrix_inputs,
    mixed_raw)

MATRIX_TABLES = [cd.CHANGE_STEPS, cd.WALK_STEPS]
MATRIX_TABLE_IDS = ["development-table", "change-table"]


@pytest.mark.parametrize("steps", MATRIX_TABLES, ids=MATRIX_TABLE_IDS)
def test_a_three_cell_matrix_resolves_before_implementation_launches(tmp_path, steps):
    # The production pre-check resolves the three-version CI and the walk launches implementation.
    change = RealChange(tmp_path, ".", worktree_files={CI_FILE: MATRIX_CI_TEXT})
    change.plan(_plan_with(matrix_inputs()))

    guarded = Guarded(steps, "start", RealCheck(change))

    assert change.check().answer is gate_suite.CheckAnswer.RESOLVES
    assert guarded.state["ended"] is None
    assert guarded.launched[-1] == "development-implementation"


# --- mixed cells, through the existing readers (CP-791, CP-792, design T14) -------------------

@pytest.mark.parametrize("steps", MATRIX_TABLES, ids=MATRIX_TABLE_IDS)
def test_mixed_evidence_check_allows_implementation_launch(tmp_path, steps):
    # The production check, over real sourced mixed evidence, resolves the two-platform CI, and the
    # walk then launches implementation instead of stopping for an environment decision.
    change = RealChange(tmp_path, ".", worktree_files={CI_FILE: MIXED_CI_TEXT})
    change.plan(_plan_with(mixed_raw(versions=MIXED_VERSIONS)))

    answer = change.check()
    guarded = Guarded(steps, "start", RealCheck(change))

    assert answer.answer is gate_suite.CheckAnswer.RESOLVES and answer.status == 0
    assert guarded.state["ended"] is None
    assert guarded.launched[-1] == "development-implementation"


# --- the security step (development-security), 2026-10-23 --------------------------------------


def _security_walk(report: str | None = PASSING_SECURITY_REPORT, **start_arguments) -> "Walk":
    """A walk whose code-integrity has landed and passed, advanced into the security step; the
    security report is written only when `report` is not `None`."""
    walk = Walk(through="changelog", **start_arguments)
    land(walk.files, walk.git, "code-integrity")
    walk.advance("code-integrity")
    if report is not None:
        walk.files.write_text(f"{BRANCH_CHANGE}/security-report.md", report)
    return walk


def test_the_security_step_is_the_senior_engineers_between_integrity_and_audit():
    for table in (cd.CHANGE_STEPS, cd.WALK_STEPS):
        ids = [entry.id for entry in table]
        at = ids.index("security")

        assert ids[at - 1] == "code-quality" and ids[at + 1] == "audit"
        security = table[at]
        assert (security.skill, security.role, security.artifact) == (
            "development-security", "senior-engineer", "security-report.md")


def test_code_integrity_landing_launches_the_security_step_and_no_audit():
    walk = Walk(through="changelog")
    land(walk.files, walk.git, "code-integrity")

    walk.advance("code-integrity")

    assert walk.processes.launched[-1] == [SKILL_LAUNCHER, "development-security", PROJECT, KEY]
    assert "development-audit" not in walk.skills_launched


@pytest.mark.parametrize("declared", ["Security: clean", "Security: fixed", "Security: reported",
                                      "**Security: clean**", "`Security: fixed`",
                                      "*Security: reported*", "__Security: clean__"])
def test_a_passing_security_verdict_launches_the_audit_fan_out(declared):
    walk = _security_walk(f"{declared}\n")

    walk.advance("security")

    assert walk.skills_launched[-4:] == ["development-audit"] * 4
    assert walk.state["ended"] is None


def test_a_stopped_security_verdict_halts_before_the_audit():
    walk = _security_walk("Security: stopped\n")

    walk.advance("security")

    assert walk.state["ended"] == "halted"
    assert "stopped at security: security-stopped" in walk.state["ended_reason"]
    assert "development-audit" not in walk.skills_launched


@pytest.mark.parametrize("report", ["Security: Clean\n", "Security: done\n", "Security:\n",
                                    "no such line here\n"],
                         ids=["capitalised", "other-word", "no-value", "no-line"])
def test_any_other_security_value_or_no_line_halts_missing_security(report):
    walk = _security_walk(report)

    walk.advance("security")

    assert walk.state["ended"] == "halted"
    assert "stopped at security: missing-security" in walk.state["ended_reason"]
    assert "development-audit" not in walk.skills_launched


def test_a_security_run_that_leaves_no_report_halts_naming_it():
    walk = _security_walk(None)

    walk.advance("security")

    assert walk.state["ended"] == "halted"
    assert ("stopped at security: no security-report.md after the run ended"
            in walk.state["ended_reason"])
    assert "development-audit" not in walk.skills_launched


def test_a_security_run_that_leaves_a_halt_report_halts_naming_it():
    """CP-829, its other half: a security run that wrote `halt_report.md` and no security report
    halts naming the halt report, as every artifact step does, and no audit is launched."""
    walk = _security_walk(None)
    report = f"{BRANCH_CHANGE}/halt_report.md"
    walk.files.write_text(report, "The change could not be resolved.")

    walk.advance("security")

    assert walk.state["ended"] == "halted"
    assert f"stopped at security: halt_report.md at {report}" in walk.state["ended_reason"]
    assert "development-audit" not in walk.skills_launched


@pytest.mark.parametrize("report, reason", [
    ("Security: stopped\n", "security-stopped"),
    ("no such line here\n", "missing-security"),
])
def test_a_relaunch_over_a_bad_security_verdict_refuses(report, reason):
    files, git = _through("audit")
    files[f"{BRANCH_CHANGE}/security-report.md"] = report
    disk = FakeFiles(files)
    before = dict(disk.files)
    processes, notifier = FakeProcesses(), FakeNotifier()

    with pytest.raises(cd.ChainRefused, match=f"stopped at security: {reason}"):
        start(build(disk, git=git, processes=processes, notifier=notifier))
    with pytest.raises(cd.ChainRefused, match=f"stopped at security: {reason}"):
        describe(build(FakeFiles(files), git=git))

    assert disk.files == before
    assert processes.calls == []
    assert notifier.messages == []


def test_a_bad_integrity_verdict_beside_a_bad_security_verdict_is_the_one_named():
    files, git = _through("audit")
    files[f"{BRANCH_CHANGE}/code-integrity-report.md"] = "Integrity: stopped\n"
    files[f"{BRANCH_CHANGE}/security-report.md"] = "Security: stopped\n"

    with pytest.raises(cd.ChainRefused, match="stopped at code-integrity") as started:
        start(build(FakeFiles(files), git=git))
    with pytest.raises(cd.ChainRefused, match="stopped at code-integrity") as described:
        describe(build(FakeFiles(files), git=git))

    assert "security" not in str(started.value)
    assert "security" not in str(described.value)


# --- a red that is `main`'s: the reader's three questions (CP-860, CP-862) ---------------------


REPAIR_DIR = f"{INSTANCE}/system/projects/{PROJECT}/docs/dependency-repair"
REPAIR_WORKTREE_DIR = (f"{INSTANCE}/.worktrees/2026-10-24_dependency-repair"
                       f"/system/projects/{PROJECT}/docs/dependency-repair")


def _card_with_product_path(product_path: str) -> str:
    return (f"# Project Context — {PROJECT}\n\n**Product path:** {product_path}   "
            "<!-- relative → internal · absolute → external -->\n"
            "**Test command:** pytest\n")


def test_has_nfdr_reads_the_card_product_path_on_main():
    """A relative `Product path:` is read from the instance root, an absolute one as written."""
    inside = {CARD: _card_with_product_path("core/tools"),
              f"{INSTANCE}/core/tools/docs/nfdr.md": "nfdr"}
    assert reader(inside).has_nfdr(layout()) is True

    no_nfdr = {CARD: _card_with_product_path("core/tools"),
               f"{INSTANCE}/core/tools/docs/SDD.md": "sdd"}
    assert reader(no_nfdr).has_nfdr(layout()) is False

    outside = {CARD: _card_with_product_path("/product"), "/product/docs/nfdr.md": "n"}
    assert reader(outside).has_nfdr(layout()) is True

    unreadable_card = {f"{INSTANCE}/core/tools/docs/nfdr.md": "nfdr"}
    assert reader(unreadable_card).has_nfdr(layout()) is False


def test_repair_reports_lists_main_and_repair_worktrees():
    """A report on main and one in a `_dependency-repair` worktree are both listed; a file not
    ending `_report.md` and a worktree not named for a repair are not."""
    main_report = f"{REPAIR_DIR}/2026-10-23_dependency-repair_report.md"
    worktree_report = f"{REPAIR_WORKTREE_DIR}/2026-10-24_dependency-repair_report.md"
    files = {
        main_report: "Repair: merged\n",
        worktree_report: "Repair: unmerged\n",
        f"{REPAIR_DIR}/notes.md": "not a report",
        f"{INSTANCE}/.worktrees/2026-10-24_other/system/projects/{PROJECT}/docs/dependency-repair"
        "/2026-10-24_other_report.md": "Repair: merged\n",
        f"{WORKTREE}/system/projects/{PROJECT}/docs/dependency-repair/x_report.md": "x",
    }

    assert reader(files).repair_reports(layout()) == sorted([main_report, worktree_report])
    assert reader({}).repair_reports(layout()) == []


@pytest.mark.parametrize("line, word", [
    ("Repair: merged", "merged"),
    ("**Repair:** unmerged", "unmerged"),
    ("Repair: stopped — a question for the owner", "stopped"),
])
def test_repair_verdict_reads_the_first_word_of_the_repair_line(line, word):
    path = f"{REPAIR_DIR}/r_report.md"
    files = {path: f"# Report\n\n{line}\n"}
    assert reader(files).repair_verdict(path) == word


def test_repair_verdict_of_a_report_with_no_repair_line_or_no_file_is_none():
    path = f"{REPAIR_DIR}/r_report.md"
    assert reader({path: "# Report\n\nnothing declared\n"}).repair_verdict(path) is None
    assert reader({}).repair_verdict(path) is None


# --- a red that is `main`'s: the walk launches the repair and reads its end (CP-860–CP-866) ----


_OLD_REPORT = f"{REPAIR_DIR}/2026-10-01_dependency-repair_report.md"
_NEW_REPORT = f"{REPAIR_DIR}/2026-10-24_dependency-repair_report.md"
_IN_INSTANCE_PRODUCT = f"{INSTANCE}/core/tools"
_REPAIR_LAUNCH = [SKILL_LAUNCHER, "dependency-repair", PROJECT]


def test_an_nfdr_only_on_the_change_branch_is_not_mains():
    """CP-860 reads the NFDR on `main`: one the change's own branch adds is not `main`'s."""
    files = {CARD: _card_with_product_path(_IN_INSTANCE_PRODUCT),
             f"{WORKTREE}/core/tools/docs/nfdr.md": "nfdr on the branch"}

    assert reader(files).has_nfdr(layout()) is False


def test_a_refused_advance_in_the_products_worktree_halts_and_relaunches_nothing():
    """CP-866 holds in each repository the change commits in: the instance's advance landed, the
    external product's was refused, and nothing is relaunched."""
    walk = _qa_repairing()
    _main_mends(walk)
    walk.processes.codes = [0, 4]
    launched_before = len(walk.processes.calls)

    walk.advance("repair")

    assert walk.state["ended"] == "halted"
    assert walk.state["ended_reason"] == (
        f"stopped at red-behaviour: qa-main-red — main's advance refused after "
        "dependency-repair merged (exit 4)")
    after = [call["argv"] for call in walk.processes.calls[launched_before:]]
    assert len(after) == 2
    assert all("advance" in argv for argv in after)


# --- `--check-commit-shape`: the developer asks the chain's verdict before the marker exists ----


# The verdict as the chain holds it; its halt prints it after the step it stopped at.
_RED_VERDICT = "missing-red-commit"


def _shape_check(task_commits: list, draft: str, plan: str | None = _TDD_ONE,
                 product_path: str = PRODUCT, *, card_line: str | None = None,
                 instance_root: str = INSTANCE, key: str = KEY,
                 bodies: dict | None = None, design: str | None = None,
                 request: str | None = None) -> tuple[int, str, str]:
    """The check run on a branch carrying `task_commits` (newest first) over the draft body
    `draft`, the card naming `product_path`: (exit status, stdout, stderr). `design` replaces the
    change's `change_design.md`, and `request` the branch's `change_request.md`."""
    walk = Walk(through="plan", product_path=product_path)
    if design is not None:
        walk.files.write_text(DESIGN_PATH, design)
    if request is not None:
        walk.files.write_text(f"{BRANCH_CHANGE}/change_request.md", request)
    walk.files.write_text(CARD, f"# {PROJECT}\n\n" + (
        card_line if card_line is not None else f"**Product path:** {product_path}   <!-- c -->")
        + "\n")
    walk.git.bodies.update(bodies or {})
    plan_path = f"{BRANCH_CHANGE}/tl_instruction.md"
    if plan is None:
        walk.files.files.pop(os.path.normpath(plan_path), None)
    else:
        walk.files.write_text(plan_path, plan)
    walk.git.commits[KEY] = list(task_commits)
    walk.files.write_text("/draft/marker.txt", draft)
    args = argparse.Namespace(check_commit_shape=key, instance_root=instance_root,
                              project=PROJECT, draft_body="/draft/marker.txt")
    out, err = io.StringIO(), io.StringIO()
    status = cd.check_commit_shape(args, files=walk.files, git=walk.git, home="/home/someone",
                                   out=out, err=err)
    return status, out.getvalue(), err.getvalue()


def test_the_check_names_the_task_the_chain_would_halt_on():
    status, out, _ = _shape_check([_task(1, "green"), _PAUSED, _SAVED], MARKER_BODY)

    assert (status, out) == (1, f"{_RED_VERDICT} — task 1\n")


def test_the_check_passes_once_the_draft_carries_the_saved_red_note():
    status, out, _ = _shape_check([_task(1, "green"), _PAUSED, _SAVED], _notes(_NOTE))

    assert (status, out) == (0, "commit shape: ok\n")


def test_the_check_reads_the_draft_not_an_older_marker_on_the_branch():
    """A re-close: the draft is what is judged, whatever the superseded marker carries — the note
    there does not rescue a draft that dropped it, and prose there does not sink a draft that
    carries it."""
    commits = [MARKER, _task(1, "green"), _PAUSED, _SAVED]
    prose = _notes("- Task 1 has no `— red` commit — the previous run saved it in-progress")

    status, out, _ = _shape_check(commits, _notes(_NOTE), bodies={MARKER[0]: prose})
    assert (status, out) == (0, "commit shape: ok\n")

    status, out, _ = _shape_check(commits, prose, bodies={MARKER[0]: _notes(_NOTE)})
    assert (status, out) == (1, f"{_RED_VERDICT} — task 1\n")


def test_the_check_and_the_chain_give_one_verdict():
    """The same commits and the same body, asked of the chain after the marker and of the check
    before it, answer alike — the check is the chain's verdict, not a copy of it."""
    cases = {
        "red then green": ([_task(1, "green"), _task(1, "red")], MARKER_BODY),
        "green alone": ([_task(1, "green")], MARKER_BODY),
        "saved red, no note": ([_task(1, "green"), _PAUSED, _SAVED], MARKER_BODY),
        "saved red, the note": ([_task(1, "green"), _PAUSED, _SAVED], _notes(_NOTE)),
        "saved red, no pause between": ([_task(1, "green"), _SAVED], _notes(_NOTE)),
        "re-laned": ([_task(1)], _notes("- Task 1 no red (lane d) — already parsed, confirmed")),
    }
    for name, (commits, body) in cases.items():
        walk = _shape_walk(_TDD_ONE, commits, body)
        chain = None if _passed(walk) else walk.state["ended_reason"].removeprefix(
            "stopped at implementation: ")
        status, out, _ = _shape_check(commits, body)
        check = None if status == 0 else out.strip()
        assert check == chain, name


def test_an_unreadable_plan_is_refused_not_passed():
    status, out, _ = _shape_check([_task(1, "green"), _task(1, "red")], MARKER_BODY, plan=None)

    assert (status, out) == (1, "unreadable-plan\n")


def test_the_check_names_what_it_needs():
    walk = Walk(through="plan", product_path=PRODUCT)
    args = argparse.Namespace(check_commit_shape=KEY, instance_root=INSTANCE, project=None,
                              draft_body=None)
    err = io.StringIO()

    assert cd.check_commit_shape(args, files=walk.files, git=walk.git, home="/h",
                                 out=io.StringIO(), err=err) == 2
    assert "--project, --draft-body" in err.getvalue()


def test_a_draft_that_cannot_be_read_is_refused():
    walk = Walk(through="plan", product_path=PRODUCT)
    walk.files.write_text(CARD, f"**Product path:** {PRODUCT}\n")
    walk.files.write_text(f"{BRANCH_CHANGE}/tl_instruction.md", _TDD_ONE)
    args = argparse.Namespace(check_commit_shape=KEY, instance_root=INSTANCE, project=PROJECT,
                              draft_body="/nowhere/marker.txt")
    err = io.StringIO()

    assert cd.check_commit_shape(args, files=walk.files, git=walk.git, home="/h",
                                 out=io.StringIO(), err=err) == 2
    assert "no draft body at /nowhere/marker.txt" in err.getvalue()


def test_a_root_that_holds_no_worktree_for_the_key_is_refused_not_judged():
    """The change's worktree as `--instance-root`, or a mistyped key, names no change: refused,
    never `unreadable-plan` — the chain, handed the main checkout, would judge it."""
    commits = [_task(1, "green"), _PAUSED, _SAVED]
    for name, kwargs in {"the worktree as root": {"instance_root": WORKTREE},
                         "another key": {"key": "2026-09-15_not-this-change"}}.items():
        status, out, err = _shape_check(commits, MARKER_BODY, **kwargs)

        assert (status, out) == (2, ""), name
        assert "no change worktree" in err and "main checkout" in err, name


def test_a_product_path_with_no_commits_of_the_change_is_refused_not_passed():
    """A card naming a repo the task commits did not land in would answer `ok` over nothing — the
    miss this check exists to stop."""
    walk_commits = [_task(1, "green"), _PAUSED, _SAVED]
    status, out, err = _shape_check(walk_commits, MARKER_BODY, product_path="/elsewhere")
    assert (status, out) == (1, f"{_RED_VERDICT} — task 1\n")  # the fake answers any repo

    walk = Walk(through="plan", product_path=PRODUCT)
    walk.files.write_text(CARD, "**Product path:** /elsewhere\n")
    walk.files.write_text(f"{BRANCH_CHANGE}/tl_instruction.md", _TDD_ONE)
    walk.files.write_text("/draft/marker.txt", MARKER_BODY)
    walk.git.repos = {PRODUCT: {KEY: walk_commits}, "/elsewhere": {}}
    args = argparse.Namespace(check_commit_shape=KEY, instance_root=INSTANCE, project=PROJECT,
                              draft_body="/draft/marker.txt")
    out, err = io.StringIO(), io.StringIO()

    assert cd.check_commit_shape(args, files=walk.files, git=walk.git, home="/h",
                                 out=out, err=err) == 2
    assert out.getvalue() == ""
    assert f"no commits of {KEY} on /elsewhere" in err.getvalue()


def test_a_card_with_no_product_path_line_is_refused():
    status, out, err = _shape_check([_task(1, "green"), _task(1, "red")], MARKER_BODY,
                                    card_line="**Test command:** pytest")

    assert (status, out) == (2, "")
    assert "no Product path: line" in err


@pytest.mark.parametrize("value, resolved", [
    ("~/products/x", "/home/someone/products/x"),
    ("/abs/x", "/abs/x"),
    ("products/x", f"{INSTANCE}/products/x"),
    ("products/x   <!-- a note -->", f"{INSTANCE}/products/x"),
])
def test_the_card_product_path_resolves_as_the_launcher_does(value, resolved):
    walk = Walk(through="plan", product_path=PRODUCT)
    walk.files.write_text(CARD, f"**Product path:** {value}\n")

    assert cd.card_product_path(walk.files, INSTANCE, PROJECT, "/home/someone") == resolved


def test_the_check_is_one_mode_of_the_command_line():
    assert cd.main(["--check-commit-shape", KEY, "--describe", "/state"]) == 2


# --- the changelog step: between the marker and code integrity ------------------------------------
#
# `changelog` runs the Content Editor's `changelog-line` on every change and is done once its report
# is committed on the change branch — never on what the run says. The cases below name the step by
# id and by the fields every engine of this table has carried, so the order test reads the same
# against an engine that has no such step.


def test_changelog_runs_between_implementation_and_integrity():
    ids = [entry.id for entry in cd.CHANGE_STEPS]

    assert ids[ids.index("implementation") + 1:ids.index("code-integrity")] == ["changelog"]
    changelog = step("changelog")
    assert (changelog.skill, changelog.role) == ("changelog-line", "content-editor")
    assert (changelog.takes_key, changelog.gates) == (True, True)
    assert changelog.runs_when is None
    assert changelog.fans_out_over == ()
    assert changelog.declared_prefix == ""
    assert cd.WALK_STEPS[5:-1] == cd.CHANGE_STEPS
    assert [entry.id for entry in cd.WALK_STEPS[:5]] == [
        "route", "route-review", "route-fix", "station", "open"]
    assert cd.WALK_STEPS[-1].id == "refine"


def test_every_other_step_keeps_the_fields_it_had_before_the_changelog_step():
    kept = {
        entry.id: (
            entry.skill,
            entry.role,
            entry.takes_key,
            entry.gates,
            entry.fans_out_over,
            entry.declared_prefix,
            entry.runs_when is not None,
        )
        for entry in cd.CHANGE_STEPS
        if entry.id != "changelog" and entry.kind is cd.StepKind.AGENT
    }

    assert kept == {
        "specs": ("development-specs", "product-owner", False, True, (), "", False),
        "spec-review": ("change-blind-review", "product-owner", True, True, (), "", False),
        "spec-fold": ("development-specs", "product-owner", True, True, (), "", False),
        "red-behaviour": ("red-behaviour", "qa", True, True, (), "", False),
        "design": ("development-design", "architect", True, True, (), "", False),
        "plan": ("development-plan", "tech-lead", True, True, (), "", True),
        "content": ("development-content", "content-editor", True, True, (), "", True),
        "implementation": ("development-implementation", "developer", True, True, (), "", False),
        "code-integrity": ("development-code-integrity", "senior-engineer", True, True, (),
                           "Integrity:", False),
        "security": ("development-security", "senior-engineer", True, True, (), "Security:",
                     False),
        "audit": ("development-audit", "kensaiapp-auditor", True, False, PRODUCERS[:3] + (
            "development-content",) + PRODUCERS[3:], "", False),
        "seal": ("tobiishi-seal", "pm", True, True, (), "", False),
    }


def test_changelog_requires_its_report_committed_on_the_change_branch():
    changelog = step("changelog")
    working_tree_only = {f"{BRANCH_CHANGE}/changelog-report.md": "a report nobody committed"}
    another_branch_only = FakeGit(paths={"main": {CHANGELOG_REPORT_PATH},
                                         "2026-01-01_other": {CHANGELOG_REPORT_PATH}})
    committed = FakeGit(paths={KEY: {CHANGELOG_REPORT_PATH}})

    assert changelog.evidence is cd.Evidence.COMMITTED_CHANGE_FILE
    assert changelog.artifact == "changelog-report.md"
    assert not reader().is_done(layout(), changelog)
    assert not reader(working_tree_only).is_done(layout(), changelog)
    assert not reader(git=another_branch_only).is_done(layout(), changelog)
    assert reader(git=committed).is_done(layout(), changelog)
    assert reader(working_tree_only, committed).is_done(layout(), changelog)
    # The ordinary change-file evidence is read as before: the working tree alone is enough.
    assert reader({f"{BRANCH_CHANGE}/change_spec.md": "x"}).is_done(layout(), step("specs"))
    assert "changelog-report.md" in cd._missing(layout(), changelog)
    assert "committed" in cd._missing(layout(), changelog)


def test_a_staged_changelog_report_is_not_a_committed_one(tmp_path):
    """Through the real git adapter: a file that is staged on the change branch is not yet on it."""
    repo = tmp_path / "instance"
    repo.mkdir()
    _git(repo, "init", "-q", "-b", "main")
    _git(repo, "commit", "-q", "--allow-empty", "-m", "root")
    _git(repo, "checkout", "-q", "-b", KEY)
    report = repo / CHANGELOG_REPORT_PATH
    report.parent.mkdir(parents=True)
    report.write_text("Change: entry written\n")
    _git(repo, "add", CHANGELOG_REPORT_PATH)
    from chain import Files

    disk = cd.DiskReader(files=Files(), git=cd.Git())
    change = cd.ChangeLayout(str(repo), PROJECT, KEY)

    assert not disk.is_done(change, step("changelog"))

    _git(repo, "commit", "-q", "-m", "content editor: the changelog report")

    assert disk.is_done(change, step("changelog"))


@pytest.mark.parametrize("steps", [cd.CHANGE_STEPS, cd.WALK_STEPS], ids=["change", "walk"])
def test_changelog_launches_after_the_marker_and_resume_enters_integrity(steps):
    launched = _started_at("changelog", steps)

    assert launched.launched == [[SKILL_LAUNCHER, "changelog-line", PROJECT, KEY]]
    assert launched.calls[0]["env"]["INSTRUMENT_RUN_ROLE"] == "content-editor"
    assert launched.calls[0]["env"]["KENSAIAPP_AGENT_PROVIDER"] == "claude"

    resumed = _started_at("code-integrity", steps)

    assert resumed.launched == [[SKILL_LAUNCHER, "development-code-integrity", PROJECT, KEY]]


@pytest.mark.parametrize("report", [
    "Change: entry written\n",
    "Change: removal only\n",
    "Change: no earned entry\n",
    "Change: no changelog\n",
    "Change: what-left file malformed\n",
], ids=["entry-written", "removal-only", "no-entry", "no-changelog", "malformed-what-left"])
def test_a_committed_changelog_report_enters_integrity_whatever_it_says(report):
    files, git = _through("changelog")
    files[f"{BRANCH_CHANGE}/changelog-report.md"] = report

    assert describe(build(FakeFiles(files), git=git)).entry == "code-integrity"


def test_the_marker_alone_enters_the_changelog_step():
    files, git = _through("implementation")

    assert describe(build(FakeFiles(files), git=git)).entry == "changelog"


def test_the_changelog_launch_follows_the_marker_and_integrity_follows_the_report():
    walk = Walk(through="plan")
    land(walk.files, walk.git, "implementation")

    walk.advance("implementation")

    assert walk.processes.launched[-1] == [SKILL_LAUNCHER, "changelog-line", PROJECT, KEY]
    assert "development-code-integrity" not in walk.skills_launched

    land(walk.files, walk.git, "changelog")
    walk.advance("changelog")

    assert walk.processes.launched[-1] == [SKILL_LAUNCHER, "development-code-integrity", PROJECT,
                                           KEY]
    assert walk.state["ended"] is None


def test_changelog_runs_when_the_earlier_content_step_is_passed():
    """`Publishes text: no` passes the content step with no launch and only that step: the
    changelog still launches after the marker."""
    walk = Walk(through="design")
    assert step("content").runs_when is not None
    assert step("changelog").runs_when is None
    land(walk.files, walk.git, "plan")
    walk.advance("plan")
    land(walk.files, walk.git, "implementation")
    walk.advance("implementation")

    assert walk.skills_launched == ["development-plan", "development-implementation",
                                    "changelog-line"]
    assert "development-content" not in walk.skills_launched


@pytest.mark.parametrize("leftover", [None, "working-tree"], ids=["nothing", "working-tree-only"])
def test_missing_changelog_report_halts_without_integrity_or_recovery(leftover):
    walk = Walk(through="implementation")
    assert walk.skills_launched == ["changelog-line"]
    if leftover:
        walk.files.write_text(f"{BRANCH_CHANGE}/changelog-report.md", "never committed")

    walk.advance("changelog")

    assert walk.state["ended"] == "halted"
    assert "changelog-report.md" in walk.state["ended_reason"]
    assert walk.skills_launched == ["changelog-line"]
    assert walk.state.get("marker_recoveries", 0) == 0
    assert "development-code-integrity" not in walk.skills_launched


@pytest.mark.parametrize("steps", [cd.CHANGE_STEPS, cd.WALK_STEPS], ids=["change", "walk"])
def test_missing_changelog_provider_refuses_describe_and_start(steps):
    lacking = edited_text({"steps.changelog": None})
    disk = fresh_change() if steps is cd.CHANGE_STEPS else {}
    files, processes = FakeFiles(disk), FakeProcesses()
    engine = build(files, processes=processes, steps=steps, provider_port=ProviderText(lacking))

    with pytest.raises(cd.ChainRefused, match=r"steps\.changelog is missing"):
        describe(engine)
    with pytest.raises(cd.ChainRefused, match=r"steps\.changelog is missing"):
        start(engine)

    assert STATE not in files.files
    assert processes.calls == []
    assert tomllib.loads(EXAMPLE_FILE.read_text(encoding="utf-8"))["steps"]["changelog"] == "claude"


def test_a_forced_walk_launches_the_changelog_step_on_the_forced_provider():
    files, git = _through("implementation")
    processes = FakeProcesses()

    start(build(FakeFiles(files), git=git, processes=processes,
                provider_port=ProviderText(None)), forced_provider="codex")

    assert processes.launched == [[SKILL_LAUNCHER, "changelog-line", PROJECT, KEY]]
    assert _launch_provider(processes) == "codex"


@pytest.mark.parametrize(
    "through", ["changelog", "code-integrity", "code-quality", "security", "audit"]
)
def test_later_stage_fixtures_include_committed_changelog_completion(through):
    """The disk a later stage stands on already carries the committed report, so the integrity,
    security and environment refusals above are asserted after crossing the new boundary."""
    files, git = _through(through)

    assert CHANGELOG_REPORT_PATH in git.paths[KEY]
    assert reader(files, git).is_done(layout(), step("changelog"))
    assert CHANGELOG_REPORT_PATH not in _through("implementation")[1].paths.get(KEY, set())


# --- a records-owed halt report: its reason and its raised items (CP-1101, CP-1102) -------------


RECORDS_REPORT = f"{TOBIISHI}/{KEY}/halt_report.md"
RAISED_EXAMPLE = ("SDD_open_issues.md § 5.2 — the export slice's checks need the import page "
                  "this change excludes")


def _report_reading(reason_section: str) -> str:
    """A halt report whose `## Halt Reason` section is `reason_section`, between two others."""
    return f"# Halt Report\n\n## Where\n\nspecs\n\n## Halt Reason\n{reason_section}\n## Next\n\nx\n"


def _halt_reason_of(body: str) -> str | None:
    return reader({RECORDS_REPORT: body}).halt_reason(RECORDS_REPORT)


def _raised_items_of(body: str) -> list[str]:
    return reader({RECORDS_REPORT: body}).raised_items(RECORDS_REPORT)


def test_the_halt_reason_is_the_first_non_blank_line_under_the_heading():
    assert _halt_reason_of(_report_reading("\n\n  \nrecords-owed\nmore words\n")) == "records-owed"


@pytest.mark.parametrize("line", ["`records-owed`", "**records-owed**", "  `records-owed`  ",
                                  "\t**records-owed**\t"])
def test_a_halt_reason_dressed_in_backticks_or_bold_is_read_bare(line):
    assert _halt_reason_of(_report_reading(f"\n{line}\n")) == "records-owed"


def test_a_comment_above_the_reason_line_is_not_read():
    commented = _report_reading("<!-- one of:\nrecords-owed\nfdr-conflict\n-->\n\nfdr-conflict\n")
    inline = _report_reading("<!-- records-owed --> fdr-conflict\n")

    assert _halt_reason_of(commented) == "fdr-conflict"
    assert _halt_reason_of(inline) == "fdr-conflict"


def test_a_report_with_no_halt_reason_heading_has_no_reason():
    assert _halt_reason_of("# Halt Report\n\n## Where\n\nrecords-owed\n") is None
    assert reader({}).halt_reason(RECORDS_REPORT) is None


def test_a_halt_reason_section_with_only_blank_lines_is_not_records_owed():
    assert _halt_reason_of("# Halt Report\n\n## Halt Reason\n\n   \n\n") is None
    assert _halt_reason_of(_report_reading("\n\n")) is None


def test_a_second_halt_reason_heading_is_not_read():
    body = "## Halt Reason\n\nfdr-conflict\n\n## Halt Reason\n\nrecords-owed\n"

    assert _halt_reason_of(body) == "fdr-conflict"


def test_the_reason_keeps_its_case_and_is_not_undressed_of_underscores():
    assert _halt_reason_of(_report_reading("Records-owed\n")) == "Records-owed"
    assert _halt_reason_of(_report_reading("_records-owed_\n")) == "_records-owed_"


def test_raised_items_are_the_lines_beginning_raised_item_in_report_order():
    body = ("# Halt Report\n\nRaised item: a.md § 1 — one\nsome other line\n\n## Halt Reason\n"
            "records-owed\n\nRaised item: b.md § 2.1 — two\nRaised item:three\n"
            "Raised item: c.md § 3 — three\n")

    assert _raised_items_of(body) == [
        "a.md § 1 — one", "b.md § 2.1 — two", "c.md § 3 — three"]
    assert _raised_items_of("# Halt Report\n\nnothing raised\n") == []
    assert reader({}).raised_items(RECORDS_REPORT) == []


def test_a_raised_item_line_with_leading_spaces_is_not_an_item():
    body = " Raised item: a.md § 1 — one\n\tRaised item: b.md § 2 — two\n"

    assert _raised_items_of(body) == []


def test_a_raised_item_value_is_kept_unchanged_inside():
    value = "A.md §  3.2  —  The  Mixed-CASE title; with ; semicolons "

    assert _raised_items_of(f"Raised item: {value}\n") == [value]


def test_a_raised_item_value_splits_into_companion_path_and_title():
    assert cd.DiskReader.split_raised_item(RAISED_EXAMPLE) == (
        "SDD_open_issues.md",
        "the export slice's checks need the import page this change excludes")


def test_a_dash_before_the_section_sign_does_not_end_the_path():
    value = "notes — old.md § 4 — the title — with a second dash"

    assert cd.DiskReader.split_raised_item(value) == (
        "notes — old.md", "the title — with a second dash")


@pytest.mark.parametrize("value", [
    "SDD_open_issues.md 5.2 — the export slice",
    "SDD_open_issues.md § 5.2 the export slice",
    " § 5.2 — the export slice",
    "SDD_open_issues.md § 5.2 — ",
    "SDD_open_issues.md 5.2 the export slice",
    "SDD_open_issues.md — 5.2 § the export slice",
    "",
], ids=["no-section-sign", "no-dash-after-the-sign", "empty-path", "empty-title",
        "the-example-value", "dash-only-before-the-sign", "empty-value"])
def test_an_unreadable_raised_item_value_is_reported_unreadable(value):
    assert cd.DiskReader.split_raised_item(value) is None


# --- the card's definition, and whether a companion holds an item open (CP-1103, CP-1108) -------


def _card_with_definition(value_line: str | None) -> str:
    definition = "" if value_line is None else f"**Definition:** {value_line}\n"
    return (f"# Project Context — {PROJECT}\n\n**Product path:** core/tools\n{definition}"
            "**Test command:** pytest\n")


def _definition_of(card: str | None, extra: dict | None = None) -> str | None:
    files = dict(extra or {})
    if card is not None:
        files[CARD] = card
    return reader(files).definition(layout())


def test_the_definition_is_read_from_the_card_on_main():
    assert _definition_of(_card_with_definition("full")) == "full"


@pytest.mark.parametrize("value", ["full   <!-- full | prd-and-finish-line | none -->",
                                   "`full`", "**full**", "  full  "])
def test_a_definition_is_cut_at_its_trailing_comment_and_undressed(value):
    assert _definition_of(_card_with_definition(value)) == "full"


def test_a_definition_keeps_its_case():
    assert _definition_of(_card_with_definition("Full")) == "Full"
    assert _definition_of(_card_with_definition("prd-and-finish-line")) == "prd-and-finish-line"


@pytest.mark.parametrize("card", [_card_with_definition(None), _card_with_definition(""),
                                  _card_with_definition("<!-- nothing -->"), None],
                         ids=["no-line", "empty-value", "only-a-comment", "no-card"])
def test_a_card_with_no_definition_line_or_no_card_gives_no_value(card):
    assert _definition_of(card) is None


def test_the_card_is_read_on_main_and_not_on_the_branch():
    value = _definition_of(_card_with_definition("none"),
                           {BRANCH_CARD: _card_with_definition("full")})

    assert value == "none"


def test_has_nfdr_still_reads_the_card_product_path_on_main():
    """The product directory `has_nfdr` and the companion reading share: a relative path is read
    from the instance root, an absolute one as written, and a card with no path names none."""
    relative = {CARD: _card_with_product_path("core/tools"),
                f"{INSTANCE}/core/tools/docs/nfdr.md": "nfdr"}
    absolute = {CARD: _card_with_product_path("/product"), "/product/docs/nfdr.md": "nfdr"}
    unreadable = {f"{INSTANCE}/core/tools/docs/nfdr.md": "nfdr"}

    assert reader(relative).has_nfdr(layout()) is True
    assert reader(absolute).has_nfdr(layout()) is True
    assert reader(unreadable).has_nfdr(layout()) is False
    assert reader({CARD: _card_with_product_path("")}).has_nfdr(layout()) is False


COMPANION = "architecture_open_issues.md"
COMPANION_FILE = f"{INSTANCE}/core/tools/docs/{COMPANION}"


def _companion(body: str) -> str:
    return f"# Architecture open issues\n\n{body}"


def _holds(companion_text: str | None, title: str = "X", *, companion: str = COMPANION,
           card: str | None = None) -> bool:
    files = {CARD: card if card is not None else _card_with_product_path("core/tools")}
    if companion_text is not None:
        files[COMPANION_FILE] = companion_text
    return reader(files).item_held_open(layout(), companion, title)


RAISED_SECTION = "## 3. Raised from downstream (the change walk)\n\n### 3.2 X\n\nThe record.\n"


def test_an_item_is_held_open_when_its_title_is_under_raised_from_downstream():
    assert _holds(_companion(RAISED_SECTION)) is True


def test_a_renumbered_item_with_the_same_title_is_still_held():
    assert _holds(_companion(RAISED_SECTION.replace("3.2", "3.1"))) is True
    assert _holds(_companion(RAISED_SECTION.replace("### 3.2 X", "### X"))) is True


def test_an_item_whose_title_differs_is_not_held():
    assert _holds(_companion(RAISED_SECTION), "Y") is False
    assert _holds(_companion(RAISED_SECTION), "X and more") is False
    assert _holds(_companion(RAISED_SECTION), "x") is False
    assert _holds(_companion(RAISED_SECTION), "") is False


def test_a_missing_companion_holds_nothing():
    assert _holds(None) is False
    assert reader({CARD: _card_with_product_path("core/tools")}).item_held_open(
        layout(), COMPANION, "X") is False
    assert reader({}).item_held_open(layout(), COMPANION, "X") is False


def test_a_companion_with_no_raised_from_downstream_section_holds_nothing():
    other = "## 2. Open questions\n\n### 2.1 X\n\nSomething else.\n"

    assert _holds(_companion(other)) is False


def test_an_item_heading_outside_the_raised_from_downstream_section_is_not_held():
    before = "## 2. Open questions\n\n### 2.1 X\n\n"
    after = "\n## 4. Later\n\n### 4.1 X\n"
    sub_heading = "\n# Appendix\n\n### A.1 X\n"

    raised = "## 3. Raised from downstream\n\n### 3.1 Y\n"
    assert _holds(_companion(before + raised + after)) is False
    assert _holds(_companion("## 3. Raised from downstream\n\n### 3.1 Y\n" + sub_heading)) is False


def test_a_commented_out_item_heading_is_not_held():
    commented = "## 3. Raised from downstream\n\n<!--\n### 3.2 X\n-->\n"

    assert _holds(_companion(commented)) is False


def test_a_companion_path_outside_the_docs_directory_holds_nothing():
    outside = f"{INSTANCE}/core/tools/secret.md"
    files = {CARD: _card_with_product_path("core/tools"), outside: _companion(RAISED_SECTION)}

    assert reader(files).item_held_open(layout(), "../secret.md", "X") is False
    assert reader(files).item_held_open(layout(), outside, "X") is False


def test_the_held_open_reading_uses_the_cards_product_directory_on_main():
    absolute = {CARD: _card_with_product_path("/product"),
                f"/product/docs/{COMPANION}": _companion(RAISED_SECTION)}

    assert reader(absolute).item_held_open(layout(), COMPANION, "X") is True


# --- a records-owed halt: the walk answers it and launches the document sweep (CP-1101–CP-1108) -


FULL_CARD = _card_with_definition("full")
RECORDS_ITEM = f"{COMPANION} § 3.2 — X"
SWEEP_LAUNCHER = f"{CORE}/launchers/product-docs/launcher.sh"
SWEEP_SHIM = f"{LOGS}/chain-change-{PROJECT}-records-sweep.sh"
SWEEP_HOOK = shlex.quote(SWEEP_SHIM)
UNREADABLE_ITEM = "SDD_open_issues.md 5.2 the export slice"
_HALTING_STEPS = {"specs": None, "design": "spec-fold", "plan": "design"}


def _records_owed_report(items=(RECORDS_ITEM,), reason: str = "records-owed",
                         newline: str = "\n") -> str:
    lines = ["# Halt Report", "", "## Where", "", "specs", "", "## Halt Reason", "", reason, "",
             "## Raised", ""]
    lines += [f"Raised item: {item}" for item in items]
    return newline.join(lines) + newline


def _owed_walk(step_id: str = "specs", *, card: str | None = FULL_CARD, report: str | None = None,
               held: bool = True, **arguments) -> Walk:
    """A walk whose `step_id` run has ended, with no artifact, beside a halt report. The card on
    `main` is `card` (`None` leaves it unwritten) and the product's companion holds the item
    open unless `held` says otherwise. Nothing is advanced yet."""
    walk = Walk(through=_HALTING_STEPS[step_id], **arguments)
    if card is not None:
        walk.files.write_text(CARD, card)
    if held:
        walk.files.write_text(COMPANION_FILE, _companion(RAISED_SECTION))
    walk.files.write_text(RECORDS_REPORT, _records_owed_report() if report is None else report)
    return walk


def _sweep_launches(walk: Walk) -> list[dict]:
    return [call for call in walk.processes.calls if call["argv"][0] == SWEEP_LAUNCHER]


def _halted_plainly(walk: Walk) -> None:
    assert walk.state["ended"] == "halted"
    assert walk.state["ended_reason"] == f"stopped at specs: halt_report.md at {RECORDS_REPORT}"
    assert RECORDS_REPORT in walk.notifier.messages[-1]
    assert _sweep_launches(walk) == []


def test_a_records_owed_halt_on_a_full_card_launches_product_docs_once():
    walk = _owed_walk()

    walk.advance("specs")

    assert [call["argv"] for call in walk.processes.calls[1:]] == [
        [SWEEP_LAUNCHER, PROJECT, "--on-end", SWEEP_HOOK]]
    assert walk.state["ended"] is None
    assert list(walk.state["pending"]) == ["records-sweep"]
    assert walk.notifier.messages[-1] == (
        "instance · tracker · change chain — specs records-owed — launching product-docs")


@pytest.mark.parametrize("step_id", ["specs", "design", "plan"])
@pytest.mark.parametrize("reason", ["records-owed", "`records-owed`", "**records-owed**",
                                    "<!-- fdr-conflict | records-owed -->\n\nrecords-owed"])
def test_a_records_owed_halt_at_design_and_plan_also_launches_product_docs(step_id, reason):
    walk = _owed_walk(step_id, report=_records_owed_report(reason=reason))

    walk.advance(step_id)

    assert len(_sweep_launches(walk)) == 1
    assert walk.state["ended"] is None
    assert walk.notifier.messages[-1].endswith(
        f"— {step_id} records-owed — launching product-docs")


@pytest.mark.parametrize("report", [
    _records_owed_report(reason="fdr-conflict"),
    _records_owed_report(reason="Records-owed"),
    "# Halt Report\n\nrecords-owed\n\nRaised item: " + RECORDS_ITEM + "\n",
    _records_owed_report(reason="<!-- one of: records-owed -->\nfdr-conflict"),
], ids=["another-reason", "wrong-case", "no-heading", "records-owed-only-in-a-comment"])
def test_a_report_that_is_not_records_owed_halts_as_it_did_and_launches_nothing(report):
    walk = _owed_walk(report=report)

    walk.advance("specs")

    _halted_plainly(walk)


def test_a_records_owed_report_at_implementation_halts_as_it_did():
    walk = Walk(through="plan")
    walk.files.write_text(CARD, FULL_CARD)
    walk.files.write_text(COMPANION_FILE, _companion(RAISED_SECTION))
    walk.files.write_text(RECORDS_REPORT, _records_owed_report())

    walk.advance("implementation")

    assert walk.state["ended"] == "halted"
    assert walk.state["ended_reason"] == (
        f"stopped at implementation: halt_report.md at {RECORDS_REPORT}")
    assert _sweep_launches(walk) == []


@pytest.mark.parametrize("card", [
    _card_with_definition("prd-and-finish-line"), _card_with_definition("none"),
    _card_with_definition("Full"), _card_with_definition(""), _card_with_definition(None), None],
    ids=["prd-and-finish-line", "none", "Full", "empty", "no-line", "no-card"])
def test_a_records_owed_halt_on_a_card_that_is_not_full_halts_and_launches_nothing(card):
    walk = _owed_walk(card=card)

    walk.advance("specs")

    _halted_plainly(walk)


def test_a_card_that_is_full_only_on_the_branch_halts_and_launches_nothing():
    walk = _owed_walk(card=_card_with_definition("none"))
    walk.files.write_text(BRANCH_CARD, FULL_CARD)

    walk.advance("specs")

    _halted_plainly(walk)


def test_a_report_that_names_no_item_halts_before_any_launch():
    walk = _owed_walk(report=_records_owed_report(items=()))

    walk.advance("specs")

    assert walk.state["ended_reason"] == (
        "stopped at specs: records-owed — the halt report names no raised item: "
        f"halt_report.md at {RECORDS_REPORT}")
    assert _sweep_launches(walk) == []


def test_an_unreadable_raised_item_halts_naming_it_before_any_launch():
    walk = _owed_walk(report=_records_owed_report(items=(RECORDS_ITEM, UNREADABLE_ITEM)))

    walk.advance("specs")

    assert walk.state["ended_reason"] == (
        f"stopped at specs: records-owed — unreadable raised item: {UNREADABLE_ITEM}")
    assert _sweep_launches(walk) == []


def test_only_the_first_unreadable_raised_item_is_named():
    second = "architecture_open_issues.md 3.2 X"
    walk = _owed_walk(report=_records_owed_report(items=(UNREADABLE_ITEM, second)))

    walk.advance("specs")

    assert walk.state["ended_reason"] == (
        f"stopped at specs: records-owed — unreadable raised item: {UNREADABLE_ITEM}")
    assert _sweep_launches(walk) == []


def test_a_second_sweep_in_the_same_walk_is_refused_before_any_launch():
    walk = _owed_walk()
    walk.files.write_text(STATE, json.dumps({**walk.state, "sweeps": 1}))

    walk.advance("specs")

    assert walk.state["ended_reason"] == (
        "stopped at specs: records-owed — product-docs already ran in this walk: "
        f"halt_report.md at {RECORDS_REPORT}")
    assert _sweep_launches(walk) == []


def test_the_launch_records_which_items_the_main_checkout_holds_open():
    other = "other_open_issues.md § 1 — Y"
    walk = _owed_walk(report=_records_owed_report(items=(RECORDS_ITEM, other)))

    walk.advance("specs")

    assert walk.state["sweeps"] == 1
    assert walk.state["sweep_step"] == "specs"
    assert walk.state["sweep_items"] == [{"value": RECORDS_ITEM, "held": True},
                                         {"value": other, "held": False}]


def test_a_report_with_windows_line_endings_is_answered_and_its_items_kept_whole():
    walk = _owed_walk(report=_records_owed_report(newline="\r\n"))

    walk.advance("specs")

    assert len(_sweep_launches(walk)) == 1
    assert walk.state["sweep_items"] == [{"value": RECORDS_ITEM, "held": True}]


def test_the_sweep_launch_forces_a_provider_only_when_the_walk_is_forced():
    inherited = {"PATH": "/usr/bin", "KENSAIAPP_AGENT_PROVIDER": "codex"}
    unforced = _owed_walk(environ=inherited)
    forced = _owed_walk(environ=inherited, forced_provider="codex")

    unforced.advance("specs")
    forced.advance("specs")

    (unforced_launch,), (forced_launch,) = _sweep_launches(unforced), _sweep_launches(forced)
    assert "--provider" not in unforced_launch["argv"]
    assert "KENSAIAPP_AGENT_PROVIDER" not in unforced_launch["env"]
    assert forced_launch["argv"][4:] == ["--provider", "codex"]
    assert forced_launch["env"]["KENSAIAPP_AGENT_PROVIDER"] == "codex"


def test_the_sweep_launch_has_the_agreed_argv_and_cwd():
    plain = _owed_walk()
    awake = _owed_walk(keep_awake=True)

    plain.advance("specs")
    awake.advance("specs")

    (plain_launch,), (awake_launch,) = _sweep_launches(plain), _sweep_launches(awake)
    assert plain_launch["argv"] == [SWEEP_LAUNCHER, PROJECT, "--on-end", SWEEP_HOOK]
    assert plain_launch["cwd"] == INSTANCE
    assert awake_launch["argv"] == [SWEEP_LAUNCHER, PROJECT, "--on-end", SWEEP_HOOK,
                                    "--keep-awake"]
    assert "--dry-run" not in awake_launch["argv"] and "--stop" not in awake_launch["argv"]


def test_the_sweep_launch_carries_none_of_the_per_run_variables():
    per_run = ("DETACH_WATCHER_ON_COMPLETE", "INSTRUMENT_RUN_CHAIN", "INSTRUMENT_RUN_WALK_ID",
               "INSTRUMENT_RUN_ROLE", "INSTRUMENT_RUN_AUDIT_TARGET", "KENSAIAPP_CONTEXT_CAP",
               "KENSAIAPP_GATE_OWNERS_MAC")
    walk = _owed_walk(environ={"PATH": "/usr/bin", **{name: "x" for name in per_run}})

    walk.advance("specs")

    (launch,) = _sweep_launches(walk)
    assert launch["env"]["PATH"] == "/usr/bin"
    assert [name for name in per_run if name in launch["env"]] == []


def test_the_sweep_launch_hands_its_end_back_through_the_walks_own_shim():
    walk = _owed_walk()

    walk.advance("specs")

    (launch,) = _sweep_launches(walk)
    assert shlex.split(launch["argv"][3]) == [SWEEP_SHIM]
    text = walk.files.read_text(SWEEP_SHIM)
    assert text == completion_shim.shim_text(
        ENGINE, ("--advance", STATE, "records-sweep"), f"{LOGS}/chain-change-{PROJECT}.log")
    assert '"$1"' in text


def test_the_sweep_launch_runs_with_the_state_lock_released():
    walk = _owed_walk()
    seen = []
    walk.processes.on_run = lambda argv: seen.append(
        (argv[0], walk.lock.held, walk.state if argv[0] == SWEEP_LAUNCHER else None))

    walk.advance("specs")

    ((_, held, state),) = [entry for entry in seen if entry[0] == SWEEP_LAUNCHER]
    assert held is False
    assert list(state["pending"]) == ["records-sweep"]
    assert state["pending"]["records-sweep"]["identity"] == ""
    assert (state["sweeps"], state["sweep_items"]) == (1, [{"value": RECORDS_ITEM, "held": True}])


def test_a_launcher_that_exits_non_zero_halts_and_leaves_nothing_pending():
    walk = _owed_walk(codes=[0, 1])

    walk.advance("specs")

    assert walk.state["ended"] == "halted"
    assert walk.state["ended_reason"] == (
        "stopped at specs: records-owed — product-docs launcher exited 1")
    assert walk.state["pending"] == {}
    assert len(walk.processes.calls) == 2


def test_a_state_file_without_the_new_fields_loads_and_advances():
    walk = Walk()
    old = {name: value for name, value in walk.state.items()
           if name not in ("sweeps", "sweep_step", "sweep_items")}
    walk.files.write_text(STATE, json.dumps(old))
    land(walk.files, walk.git, "specs")

    loaded = cd.WalkState.from_json(old)
    walk.advance("specs")

    assert (loaded.sweeps, loaded.sweep_step, loaded.sweep_items) == (0, "", [])
    assert walk.skills_launched[-1] == "development-design"


# --- the sweep's end: settle it, clear the old change, re-enter at specs (CP-1109–CP-1112) ----


OLD_TIP = "0123456789abcdef0123456789abcdef01234567"
PRODUCT_WORKTREE = f"{PRODUCT}/.worktrees/{KEY}"
SECOND_ITEM = f"{COMPANION} § 3.3 — Y"
BOTH_RAISED = ("## 3. Raised from downstream\n\n### 3.2 X\n\nThe record.\n\n### 3.3 Y\n\n"
               "The other.\n")
NOTHING_RAISED = "## 3. Raised from downstream\n"
FOLDED = "product-docs folded every raised item — re-entering at specs"
_IN_INSTANCE = _IN_INSTANCE_PRODUCT


def _git_calls(walk: Walk, since: int) -> list[list[str]]:
    return [call["argv"] for call in walk.processes.calls[since:] if call["argv"][0] == "git"]


def _apply_git(walk: Walk, *, keep_worktree: bool = False, keep_branch: bool = False) -> None:
    """Make the fake world follow the git commands a clearing runs: a removal deletes the
    worktree's files and a deletion pops the branch's tip. A command scripted to exit non-zero
    changes nothing, and so does one told to leave its subject standing."""
    def on_run(argv: list[str]) -> None:
        if argv[0] != "git" or (walk.processes.codes and walk.processes.codes[0] != 0):
            return
        repo, command = argv[2], argv[3:5]
        if command == ["worktree", "remove"] and not keep_worktree:
            for path in [path for path in walk.files.files if path.startswith(argv[5] + "/")]:
                del walk.files.files[path]
        elif command == ["update-ref", "-d"] and not keep_branch:
            walk.git.tips.get(repo, {}).pop(argv[5].removeprefix("refs/heads/"), None)
    walk.processes.on_run = on_run


def _sweeping(*, product_path: str = _IN_INSTANCE, items=(RECORDS_ITEM,),
              companion: str = RAISED_SECTION, held: bool = True, **arguments) -> Walk:
    """A walk whose `specs` halt was answered: `product-docs` is out, the old change has a
    worktree and a branch in the instance, and the companion reads `companion`."""
    walk = _owed_walk(product_path=product_path, report=_records_owed_report(items=items),
                      held=False, **arguments)
    if held:
        walk.files.write_text(COMPANION_FILE, _companion(companion))
    walk.files.write_text(f"{WORKTREE}/.keep", "x")
    walk.git.tips = {INSTANCE: {KEY: OLD_TIP}}
    walk.advance("specs")
    assert list(walk.state["pending"]) == ["records-sweep"]
    return walk


def _not_folded(*values: str) -> str:
    return f"stopped at specs: records-owed — not folded: {'; '.join(values)}"


# The end the document chain reports when it settles, read off its own enum so the sweep tests
# send the word `product-docs` really hands back through `--on-end`.
SWEEP_SETTLED = chain.CycleEnd.SETTLED.value


def _sweep_ends(walk: Walk, end: str = SWEEP_SETTLED, *, companion: str | None = NOTHING_RAISED):
    """The sweep leaves the companion reading `companion` (`None` deletes it) and ends `end`."""
    if companion is None:
        walk.files.files.pop(COMPANION_FILE, None)
    else:
        walk.files.write_text(COMPANION_FILE, _companion(companion))
    since = len(walk.processes.calls)
    walk.advance("records-sweep", end)
    return since


def test_a_settled_sweep_that_folded_every_item_clears_the_old_change_and_re_enters_at_specs():
    walk = _sweeping()
    _apply_git(walk)

    since = _sweep_ends(walk)

    assert [call["argv"] for call in walk.processes.calls[since:]] == [
        ["git", "-C", INSTANCE, "worktree", "remove", WORKTREE],
        ["git", "-C", INSTANCE, "update-ref", "-d", f"refs/heads/{KEY}", OLD_TIP],
        [SKILL_LAUNCHER, "development-specs", PROJECT]]
    assert {call["cwd"] for call in walk.processes.calls[since:]} == {INSTANCE}
    assert not walk.files.is_dir(WORKTREE)
    assert walk.git.branch_tip(INSTANCE, KEY) is None
    assert walk.state["key"] == KEY
    assert walk.files.read_text(f"{TOBIISHI}/{KEY}/change_request.md") == "req"
    assert walk.state["ended"] is None and list(walk.state["pending"]) == ["specs"]
    assert walk.notifier.messages[-1] == f"instance · tracker · change chain — {FOLDED}"


def test_the_re_entry_launches_specs_with_the_arguments_the_walk_entered_it_with():
    """CP-1112: the re-entry launches `development-specs` with the launcher arguments a walk
    entering at `specs` uses, so a forced, kept-awake walk re-enters forced and kept awake."""
    walk = _sweeping(forced_provider="codex", keep_awake=True)
    entered = walk.processes.calls[0]
    _apply_git(walk)

    _sweep_ends(walk)

    re_entered = walk.processes.calls[-1]
    assert entered["argv"][1] == "development-specs" and "--keep-awake" in entered["argv"]
    assert (re_entered["argv"], re_entered["cwd"]) == (entered["argv"], entered["cwd"])
    assert re_entered["env"]["KENSAIAPP_AGENT_PROVIDER"] == "codex"


def test_the_old_change_is_cleared_in_both_repositories_of_an_external_product():
    walk = _sweeping(product_path=PRODUCT)
    walk.files.write_text(f"{PRODUCT_WORKTREE}/.keep", "x")
    walk.git.tips[PRODUCT] = {KEY: OLD_TIP}
    _apply_git(walk)

    since = _sweep_ends(walk)

    assert [call["argv"] for call in walk.processes.calls[since:]] == [
        ["git", "-C", INSTANCE, "worktree", "remove", WORKTREE],
        ["git", "-C", INSTANCE, "update-ref", "-d", f"refs/heads/{KEY}", OLD_TIP],
        ["git", "-C", PRODUCT, "worktree", "remove", PRODUCT_WORKTREE],
        ["git", "-C", PRODUCT, "update-ref", "-d", f"refs/heads/{KEY}", OLD_TIP],
        [SKILL_LAUNCHER, "development-specs", PROJECT]]
    assert walk.processes.calls[since + 2]["cwd"] == PRODUCT


def test_a_product_repository_with_no_branch_and_no_worktree_gets_no_git_call():
    walk = _sweeping(product_path=PRODUCT)
    _apply_git(walk)

    since = _sweep_ends(walk)

    assert [argv[2] for argv in _git_calls(walk, since)] == [INSTANCE, INSTANCE]
    assert walk.skills_launched[-1] == "development-specs"


def test_a_branch_whose_worktree_is_already_gone_is_deleted_without_a_removal():
    walk = _sweeping()
    del walk.files.files[f"{WORKTREE}/.keep"]
    _apply_git(walk)

    since = _sweep_ends(walk)

    assert _git_calls(walk, since) == [
        ["git", "-C", INSTANCE, "update-ref", "-d", f"refs/heads/{KEY}", OLD_TIP]]
    assert walk.skills_launched[-1] == "development-specs"


@pytest.mark.parametrize("codes, keep, why", [
    ([1], {}, f"{INSTANCE}: removing worktree .worktrees/{KEY} exited 1"),
    ([0, 3], {}, f"{INSTANCE}: deleting branch {KEY} at {OLD_TIP} exited 3"),
    ([], {"keep_worktree": True}, f"{INSTANCE}: worktree .worktrees/{KEY} is still there"),
    ([], {"keep_branch": True}, f"{INSTANCE}: branch {KEY} is still there"),
], ids=["worktree-remove-fails", "update-ref-fails", "worktree-left", "branch-left"])
def test_a_removal_that_fails_halts_and_launches_nothing(codes, keep, why):
    walk = _sweeping()
    _apply_git(walk, **keep)
    walk.processes.codes = list(codes)

    since = _sweep_ends(walk)

    assert walk.state["ended"] == "halted"
    assert walk.state["ended_reason"] == (
        f"stopped at specs: records-owed — the old change branch could not be deleted ({why})")
    assert "development-specs" not in [argv[1] for argv in walk.processes.launched[since:]
                                       if len(argv) > 1]
    assert walk.files.read_text(f"{TOBIISHI}/{KEY}/change_request.md") == "req"


def test_a_settled_sweep_that_left_an_item_open_halts_naming_it():
    walk = _sweeping()

    since = _sweep_ends(walk, companion=RAISED_SECTION)

    assert walk.state["ended"] == "halted"
    assert walk.state["ended_reason"] == _not_folded(RECORDS_ITEM)
    assert walk.processes.calls[since:] == []
    assert walk.git.branch_tip(INSTANCE, KEY) == OLD_TIP


def test_an_item_is_not_folded_when_only_its_number_changed():
    walk = _sweeping()

    _sweep_ends(walk, companion="## 3. Raised from downstream\n\n### 3.1 X\n")

    assert walk.state["ended_reason"] == _not_folded(RECORDS_ITEM)


def test_only_the_items_the_sweep_left_are_named():
    walk = _sweeping(items=(RECORDS_ITEM, SECOND_ITEM), companion=BOTH_RAISED)

    _sweep_ends(walk, companion="## 3. Raised from downstream\n\n### 3.2 Y\n")

    assert walk.state["ended_reason"] == _not_folded(SECOND_ITEM)


def test_every_item_left_is_named_in_report_order_with_a_semicolon_between():
    walk = _sweeping(items=(RECORDS_ITEM, SECOND_ITEM), companion=BOTH_RAISED)

    _sweep_ends(walk, companion=BOTH_RAISED)

    assert walk.state["ended_reason"] == _not_folded(RECORDS_ITEM, SECOND_ITEM)


def test_an_item_in_neither_companion_is_not_carried_or_folded():
    """The change worktree's companion exists and does not hold the item open, and neither does
    the main checkout's: the carry has nothing to place, and the walk ends as it always did."""
    walk = _carrying_walk(main=_MAIN_SECTION, worktree=_MAIN_SECTION)
    walk.advance("specs")

    since = _sweep_ends(walk, companion=NOTHING_RAISED)

    assert walk.state["ended_reason"] == _not_folded(RECORDS_ITEM)
    assert walk.processes.calls[since:] == []
    assert walk.git.branch_tip(INSTANCE, KEY) == OLD_TIP
    assert _builder_calls(walk) == []


def test_a_companion_the_sweep_deleted_counts_as_folded():
    walk = _sweeping()
    _apply_git(walk)

    _sweep_ends(walk, companion=None)

    assert walk.state["ended"] is None
    assert walk.skills_launched[-1] == "development-specs"


def test_an_unfolded_item_names_not_folded_even_when_the_sweep_ended_halted():
    walk = _sweeping()

    _sweep_ends(walk, "halted", companion=RAISED_SECTION)

    assert walk.state["ended_reason"] == _not_folded(RECORDS_ITEM)


@pytest.mark.parametrize("end", [
    *(end.value for end in chain.CycleEnd if end is not chain.CycleEnd.SETTLED),
    "sealed", "halted", "stopped", "surprise"])
def test_a_sweep_that_folded_everything_but_did_not_settle_deletes_nothing(end):
    """CP-1110: every end but the document chain's `settled` halts, each of its other ends and
    the change walk's own `sealed` among them."""
    walk = _sweeping()

    since = _sweep_ends(walk, end)

    assert walk.state["ended"] == "halted"
    assert walk.state["ended_reason"] == (
        f"stopped at specs: records-owed — product-docs ended {end}")
    assert walk.processes.calls[since:] == []
    assert walk.git.branch_tip(INSTANCE, KEY) == OLD_TIP


def test_a_second_records_owed_halt_in_the_same_walk_does_not_launch_the_sweep_again():
    walk = _sweeping()
    _apply_git(walk)
    _sweep_ends(walk)
    walk.files.write_text(RECORDS_REPORT, _records_owed_report())

    walk.advance("specs")

    assert walk.state["ended_reason"] == (
        "stopped at specs: records-owed — product-docs already ran in this walk: "
        f"halt_report.md at {RECORDS_REPORT}")
    assert len(_sweep_launches(walk)) == 1


def test_advancing_the_sweep_with_settled_settles_it():
    walk = _sweeping()
    _apply_git(walk)
    walk.files.write_text(COMPANION_FILE, _companion(NOTHING_RAISED))

    first = walk.advance("records-sweep", SWEEP_SETTLED)
    launches = len(walk.processes.calls)
    again = walk.advance("records-sweep", SWEEP_SETTLED)

    assert first.acted is True
    assert walk.skills_launched[-1] == "development-specs"
    assert again.acted is False
    assert len(walk.processes.calls) == launches
    assert "records-sweep" not in walk.state["pending"]


def test_a_sweep_end_that_arrives_before_the_launcher_returns_is_not_halted_by_its_exit():
    walk = _owed_walk(product_path=_IN_INSTANCE, codes=[0, 0, 0, 0, 1])
    walk.files.write_text(f"{WORKTREE}/.keep", "x")
    walk.git.tips = {INSTANCE: {KEY: OLD_TIP}}
    _apply_git(walk)
    apply_git = walk.processes.on_run

    def on_run(argv: list[str]) -> None:
        if argv[0] != SWEEP_LAUNCHER:
            apply_git(argv)
            return
        walk.files.write_text(COMPANION_FILE, _companion(NOTHING_RAISED))
        walk.advance("records-sweep", SWEEP_SETTLED)
    walk.processes.on_run = on_run

    walk.advance("specs")

    assert walk.state["ended"] is None
    assert list(walk.state["pending"]) == ["specs"]
    assert walk.skills_launched[-1] == "development-specs"


def test_a_sweep_end_after_the_walk_was_stopped_acts_on_nothing():
    walk = _sweeping()
    walk.engine().stop("a test")
    launches = len(walk.processes.calls)

    result = walk.advance("records-sweep", SWEEP_SETTLED)

    assert result.acted is False
    assert walk.state["ended"] == "stopped"
    assert len(walk.processes.calls) == launches


# --- the carry's text functions: one rule for "held open", an item's extent, and its placement ---


_TWO_ITEMS_THEN_LATER = (
    "# Architecture open issues\n\n"
    "## 2. Open questions\n\n### 2.1 Z\n\nElsewhere.\n\n"
    "## 3. Raised from downstream (the change walk)\n\n"
    "### 3.1 Y\n\nThe y record.\n\n"
    "### 3.2 X\n\nFirst body line.\nSecond body line.\n\n**How it closes.** When folded.\n\n"
    "## 4. Later\n\nThe rest.\n")
_ITEM_X = ("### 3.2 X\n\nFirst body line.\nSecond body line.\n\n"
           "**How it closes.** When folded.\n")
_SECTION_THEN_LATER = ("## 3. Raised from downstream\n\n### 3.1 Y\n\nThe y record.\n\n"
                       "## 4. Later\n\nThe rest.\n")
_NEW_BLOCK = "### 3.3 W\n\nNew.\n"


def test_the_held_open_rule_answers_as_item_held_open_did():
    renumbered = _TWO_ITEMS_THEN_LATER.replace("### 3.2 X", "### 9.9 X")

    assert cd._holds_item_open(_TWO_ITEMS_THEN_LATER, "X") is True
    assert cd._holds_item_open(renumbered, "X") is True
    assert cd._holds_item_open(_TWO_ITEMS_THEN_LATER, "Z") is False
    assert cd._holds_item_open(_TWO_ITEMS_THEN_LATER, "x") is False


def test_a_title_in_a_commented_out_heading_is_not_held_open():
    commented = "## 3. Raised from downstream\n\n<!--\n### 3.2 X\n-->\n\n### 3.1 Y\n"

    assert cd._holds_item_open(commented, "X") is False
    assert cd._holds_item_open(commented, "Y") is True


def test_an_item_is_extracted_from_its_heading_through_its_how_it_closes_paragraph():
    assert cd._extract_item(_TWO_ITEMS_THEN_LATER, "X") == _ITEM_X


def test_trailing_blank_lines_are_dropped_from_an_extracted_item():
    padded = "## 3. Raised from downstream\n\n### 3.2 X\n\nBody.\n\n\n\n## 4. Later\n"
    at_the_end = "## 3. Raised from downstream\n\n### 3.2 X\n\nBody.\n\n\n"

    assert cd._extract_item(padded, "X") == "### 3.2 X\n\nBody.\n"
    assert cd._extract_item(at_the_end, "X") == "### 3.2 X\n\nBody.\n"


def test_an_item_ends_at_the_next_level_three_heading():
    text = "## 3. Raised from downstream\n\n### 3.2 X\nBody.\n### 3.3 Y\nOther.\n"

    assert cd._extract_item(text, "X") == "### 3.2 X\nBody.\n"


def test_the_first_of_two_items_with_one_title_is_extracted():
    text = ("## 3. Raised from downstream\n\n### 3.2 X\n\nFirst.\n\n### 3.3 X\n\nSecond.\n")

    assert cd._extract_item(text, "X") == "### 3.2 X\n\nFirst.\n"


def test_an_item_absent_from_the_text_extracts_nothing():
    assert cd._extract_item(_TWO_ITEMS_THEN_LATER, "Q") is None
    assert cd._extract_item("# No sections here\n", "X") is None
    assert cd._extract_item(_TWO_ITEMS_THEN_LATER, "Z") is None  # held in another section


def test_a_title_in_a_commented_out_heading_is_extracted_from_nowhere():
    commented = "## 3. Raised from downstream\n\n<!--\n### 3.2 X\nHidden.\n-->\n"

    assert cd._extract_item(commented, "X") is None


def test_a_block_is_added_after_the_sections_last_non_blank_line_with_one_blank_line_between():
    appended = cd._append_items(_SECTION_THEN_LATER, [_NEW_BLOCK])

    assert appended == ("## 3. Raised from downstream\n\n### 3.1 Y\n\nThe y record.\n\n"
                        "### 3.3 W\n\nNew.\n\n## 4. Later\n\nThe rest.\n")


def test_a_following_heading_with_no_blank_line_before_it_keeps_one():
    tight = "## 3. Raised from downstream\n\n### 3.1 Y\n\nThe y record.\n## 4. Later\n"

    assert cd._append_items(tight, [_NEW_BLOCK]) == (
        "## 3. Raised from downstream\n\n### 3.1 Y\n\nThe y record.\n\n"
        "### 3.3 W\n\nNew.\n\n## 4. Later\n")


def test_a_section_at_the_end_of_the_file_is_appended_to_at_the_end():
    text = "## 3. Raised from downstream\n\n### 3.1 Y\n\nThe y record.\n"

    assert cd._append_items(text, [_NEW_BLOCK]) == text + "\n" + _NEW_BLOCK


def test_a_file_with_no_final_newline_still_gets_one_blank_line():
    text = "## 3. Raised from downstream\n\n### 3.1 Y\n\nThe y record."

    assert cd._append_items(text, [_NEW_BLOCK]) == text + "\n\n" + _NEW_BLOCK


def test_crlf_text_comes_back_byte_exact_outside_the_insertion():
    text = _SECTION_THEN_LATER.replace("\n", "\r\n")

    appended = cd._append_items(text, [_NEW_BLOCK])

    assert appended == ("## 3. Raised from downstream\r\n\r\n### 3.1 Y\r\n\r\nThe y record.\r\n\r\n"
                        "### 3.3 W\r\n\r\nNew.\r\n\r\n## 4. Later\r\n\r\nThe rest.\r\n")


def test_two_blocks_into_one_companion_keep_report_order():
    appended = cd._append_items(_SECTION_THEN_LATER, ["### 3.3 A\n", "### 3.4 B\n"])

    assert appended == ("## 3. Raised from downstream\n\n### 3.1 Y\n\nThe y record.\n\n"
                        "### 3.3 A\n\n### 3.4 B\n\n## 4. Later\n\nThe rest.\n")


def test_the_heading_keeps_its_number_when_appended():
    appended = cd._append_items(_SECTION_THEN_LATER, [_ITEM_X])

    assert "\n### 3.2 X\n" in appended
    assert cd._holds_item_open(appended, "X") is True


def test_a_file_with_no_raised_from_downstream_section_gets_nothing_appended():
    assert cd._append_items("# Title\n\n## 2. Open questions\n\n### 2.1 Z\n", [_NEW_BLOCK]) is None


# --- ExactFiles: the port that keeps line endings as they lie on disk ---------------------------


class ExactFilesContract:
    """The cases every `ExactFiles` answers, real or fake. Not collected: each subclass names its
    factory, which returns the port and a path it may write."""

    def make(self, tmp_path):
        raise NotImplementedError

    def test_a_missing_file_reads_none(self, tmp_path):
        exact, path = self.make(tmp_path)

        assert exact.read_text(path) is None

    def test_written_crlf_text_reads_back_byte_exact(self, tmp_path):
        exact, path = self.make(tmp_path)

        exact.write_text(path, "one\r\ntwo\nthree\r\n")

        assert exact.read_text(path) == "one\r\ntwo\nthree\r\n"

    def test_a_write_replaces_the_whole_file(self, tmp_path):
        exact, path = self.make(tmp_path)
        exact.write_text(path, "a much longer first text\n")

        exact.write_text(path, "short\n")

        assert exact.read_text(path) == "short\n"


class TestTheRealExactFiles(ExactFilesContract):
    def make(self, tmp_path):
        return cd.ExactFiles(), str(tmp_path / "companion.md")

    def test_a_write_leaves_no_staging_file_behind(self, tmp_path):
        exact, path = self.make(tmp_path)

        exact.write_text(path, "text\n")
        exact.write_text(path, "more text\n")

        assert sorted(entry.name for entry in tmp_path.iterdir()) == ["companion.md"]


class TestTheFakeFilesAsExactFiles(ExactFilesContract):
    def make(self, tmp_path):
        return FakeFiles(), "/fake/companion.md"


# --- Git's three questions for the carry: top level, branch out, status of one path -------------


def _tracked_file(repo: Path, name: str = "a.md") -> Path:
    """A file committed on `main`, so a later edit to it is a modification and not a new file."""
    path = repo / name
    path.write_text("one\n")
    _git(repo, "add", name)
    _git(repo, "commit", "-q", "-m", f"add {name}")
    return path


def test_the_real_git_answers_the_top_level_from_a_subfolder(repo):
    folder = repo / "core" / "tools"
    folder.mkdir(parents=True)

    assert cd.Git().toplevel(str(folder)) == str(repo.resolve())


def test_the_real_git_answers_the_branch_it_has_out(repo):
    assert cd.Git().current_branch(str(repo)) == "main"


def test_the_real_git_answers_no_branch_for_a_detached_head(repo):
    _git(repo, "checkout", "-q", "--detach")

    assert cd.Git().current_branch(str(repo)) is None


def test_the_real_git_status_of_a_path_is_empty_when_clean(repo):
    _tracked_file(repo)

    assert cd.Git().path_status(str(repo), "a.md") == []


def test_the_real_git_status_of_a_path_names_a_modified_or_staged_file(repo):
    path = _tracked_file(repo)
    path.write_text("two\n")
    unstaged = cd.Git().path_status(str(repo), "a.md")
    _git(repo, "add", "a.md")
    staged = cd.Git().path_status(str(repo), "a.md")

    assert unstaged == [" M a.md"]
    assert staged == ["M  a.md"]


def test_the_real_git_status_of_a_path_ignores_another_dirty_path(repo):
    _tracked_file(repo)
    (repo / "b.md").write_text("untracked\n")

    assert cd.Git().path_status(str(repo), "a.md") == []


def test_the_status_of_a_path_git_cannot_answer_for_is_none(tmp_path):
    plain = tmp_path / "not-a-repository"
    plain.mkdir()

    assert cd.Git().path_status(str(plain), "a.md") is None
    assert cd.Git().current_branch(str(plain)) is None
    assert cd.Git().toplevel(str(plain)) is None


def test_an_unseeded_fake_git_answers_none_to_all_three():
    git = FakeGit()

    assert git.toplevel("/instance/core/tools") is None
    assert git.current_branch(INSTANCE) is None
    assert git.path_status(INSTANCE, "core/tools/docs/x.md") is None


def test_a_seeded_fake_git_answers_what_it_was_given():
    git = FakeGit(toplevels={"/instance/core/tools": INSTANCE}, branches={INSTANCE: "main"},
                  statuses={(INSTANCE, "x.md"): [" M x.md"]})

    assert git.toplevel("/instance/core/tools") == INSTANCE
    assert git.current_branch(INSTANCE) == "main"
    assert git.path_status(INSTANCE, "x.md") == [" M x.md"]
    assert git.path_status(INSTANCE, "y.md") is None


# --- DiskReader's answers for the carry: the main companion, its repository, the worktree's ------


def _carry_reader(product_path: str | None, toplevels: dict | None = None) -> cd.DiskReader:
    """A reader over a card naming `product_path` (`None` writes no card) and a git that knows
    `toplevels`."""
    files = {} if product_path is None else {CARD: _card_with_product_path(product_path)}
    return cd.DiskReader(files=FakeFiles(files), git=FakeGit(toplevels=toplevels))


def test_the_main_companion_path_is_under_the_products_docs():
    in_instance = _carry_reader("core/tools").main_companion_path(layout(), COMPANION)
    external = _carry_reader("/product").main_companion_path(layout(), COMPANION)

    assert in_instance == COMPANION_FILE
    assert external == f"/product/docs/{COMPANION}"


def test_a_companion_path_that_leaves_docs_has_no_main_path():
    reader_ = _carry_reader("core/tools")

    assert reader_.main_companion_path(layout(), "../x.md") is None
    assert reader_.main_companion_path(layout(), f"{INSTANCE}/core/tools/secret.md") is None
    assert _carry_reader(None).main_companion_path(layout(), COMPANION) is None


def test_the_repository_is_the_top_level_of_the_product_directory():
    in_instance = _carry_reader("core/tools", {f"{INSTANCE}/core/tools": INSTANCE})
    external = _carry_reader("/product/sub", {"/product/sub": "/product"})

    assert in_instance.carry_repository(layout()) == INSTANCE
    assert external.carry_repository(layout()) == "/product"


def test_a_product_directory_in_no_repository_has_no_repository():
    reader_ = _carry_reader("core/tools")

    assert reader_.carry_repository(layout()) is None
    assert reader_.worktree_companion_path(layout(), COMPANION) is None
    assert _carry_reader(None).carry_repository(layout()) is None


def test_the_change_worktree_companion_sits_at_the_products_place_in_the_worktree():
    in_instance = _carry_reader("core/tools", {f"{INSTANCE}/core/tools": INSTANCE})
    external = _carry_reader("/product/sub", {"/product/sub": "/product"})
    whole_repository = _carry_reader("/product", {"/product": "/product"})

    assert in_instance.worktree_companion_path(layout(), COMPANION) == (
        f"{WORKTREE}/core/tools/docs/{COMPANION}")
    assert external.worktree_companion_path(layout(), COMPANION) == (
        f"/product/.worktrees/{KEY}/sub/docs/{COMPANION}")
    assert whole_repository.worktree_companion_path(layout(), COMPANION) == (
        f"/product/.worktrees/{KEY}/docs/{COMPANION}")


def test_a_companion_path_that_leaves_docs_has_no_worktree_path():
    reader_ = _carry_reader("core/tools", {f"{INSTANCE}/core/tools": INSTANCE})

    assert reader_.worktree_companion_path(layout(), "../x.md") is None


# --- the carry: a raised item the change worktree holds is committed onto main before the sweep --


MAIN_COMPANION_REL = f"core/tools/docs/{COMPANION}"
WORKTREE_COMPANION = f"{WORKTREE}/{MAIN_COMPANION_REL}"
_MAIN_SECTION = "## 3. Raised from downstream\n\n### 3.1 Y\n\nThe y record.\n\n## 4. Later\n"
_X_BLOCK = "### 3.2 X\n\nThe x record.\n\n**How it closes.** Folded.\n"
_WORKTREE_SECTION = ("## 3. Raised from downstream\n\n### 3.1 Y\n\nThe y record.\n\n"
                     + _X_BLOCK + "\n## 4. Later\n")
_CARRIED_MAIN = ("## 3. Raised from downstream\n\n### 3.1 Y\n\nThe y record.\n\n"
                 + _X_BLOCK + "\n## 4. Later\n")
CARRY_SUBJECT_ONE = f"product-owner: {KEY} — raised item carried onto main for the document sweep"
CARRY_PROGRESS_ONE = f"carries {KEY}'s raised item onto main for the document sweep"


def _carrying_walk(step_id: str = "specs", *, items=(RECORDS_ITEM,), main: str | None = _MAIN_SECTION,
                   worktree: str | None = _WORKTREE_SECTION, card: str = FULL_CARD,
                   repository: str = INSTANCE, branch: str | None = "main",
                   product_directory: str = _IN_INSTANCE, status=(), **arguments) -> Walk:
    """A `records-owed` halt at `step_id` on a `full` card whose companion on `main` reads `main`
    and whose change worktree's companion reads `worktree` (`None` writes none). The git world
    knows the product directory's repository, that its checkout has `branch` out and that the
    companion has `status`; the old change has a worktree and a branch, as `_sweeping` makes."""
    walk = _owed_walk(step_id, card=card, held=False, report=_records_owed_report(items=items),
                      product_path=product_directory, **arguments)
    if main is not None:
        walk.files.write_text(COMPANION_FILE if product_directory == _IN_INSTANCE
                              else f"{product_directory}/docs/{COMPANION}", _companion(main))
    if worktree is not None:
        walk.files.write_text(WORKTREE_COMPANION if product_directory == _IN_INSTANCE
                              else f"{product_directory}/.worktrees/{KEY}/docs/{COMPANION}",
                              _companion(worktree))
    relative = MAIN_COMPANION_REL if product_directory == _IN_INSTANCE else f"docs/{COMPANION}"
    walk.git.toplevels = {product_directory: repository}
    walk.git.branches = {repository: branch}
    walk.git.statuses = {(repository, relative): list(status)}
    walk.files.write_text(f"{WORKTREE}/.keep", "x")
    walk.git.tips = {INSTANCE: {KEY: OLD_TIP}}
    return walk


def _builder_calls(walk: Walk) -> list[dict]:
    return [call for call in walk.processes.calls
            if len(call["argv"]) > 1 and call["argv"][1].endswith("commit_builder.py")]


def _flag(argv: list[str], name: str) -> str:
    return argv[argv.index(name) + 1]


def _flag_values(argv: list[str], name: str) -> list[str]:
    values = []
    for value in argv[argv.index(name) + 1:]:
        if value.startswith("--"):
            break
        values.append(value)
    return values


def _main_companion(walk: Walk) -> str | None:
    return walk.files.read_text(COMPANION_FILE)


def test_an_item_only_in_the_change_worktree_reaches_main_before_the_sweep_launches_unit():
    walk = _carrying_walk()

    walk.advance("specs")

    assert _main_companion(walk) == _companion(_CARRIED_MAIN)
    assert len(_builder_calls(walk)) == 1
    assert walk.state["sweep_items"] == [{"value": RECORDS_ITEM, "held": True}]
    assert walk.processes.calls[-1]["argv"][0] == SWEEP_LAUNCHER
    assert walk.processes.calls.index(_builder_calls(walk)[0]) < len(walk.processes.calls) - 1


def test_a_prd_and_finish_line_card_carries_nothing():
    walk = _carrying_walk(card=_card_with_definition("prd-and-finish-line"))

    walk.advance("specs")

    _halted_plainly(walk)
    assert _builder_calls(walk) == []
    assert _main_companion(walk) == _companion(_MAIN_SECTION)


def test_a_report_naming_no_item_carries_nothing():
    walk = _carrying_walk(items=())

    walk.advance("specs")

    assert walk.state["ended_reason"] == (
        f"stopped at specs: records-owed — the halt report names no raised item: "
        f"halt_report.md at {RECORDS_REPORT}")
    assert _builder_calls(walk) == []
    assert _main_companion(walk) == _companion(_MAIN_SECTION)


def test_a_second_sweep_carries_nothing():
    walk = _carrying_walk()
    _apply_git(walk)
    walk.advance("specs")
    _sweep_ends(walk)
    walk.files.write_text(COMPANION_FILE, _companion(_MAIN_SECTION))
    walk.files.write_text(RECORDS_REPORT, _records_owed_report())
    carried_before = len(_builder_calls(walk))

    walk.advance("specs")

    assert walk.state["ended_reason"] == (
        "stopped at specs: records-owed — product-docs already ran in this walk: "
        f"halt_report.md at {RECORDS_REPORT}")
    assert len(_builder_calls(walk)) == carried_before == 1
    assert _main_companion(walk) == _companion(_MAIN_SECTION)


def test_a_design_halt_carries_with_the_architect_actor():
    walk = _carrying_walk("design")

    walk.advance("design")

    call = _builder_calls(walk)[0]
    assert _flag(call["argv"], "--actor") == "architect"
    assert _flag(call["argv"], "--subject").startswith(f"architect: {KEY} — ")
    assert "The design step raised this item" in _flag(call["argv"], "--body")


def test_a_plan_halt_carries_with_the_tech_lead_actor():
    walk = _carrying_walk("plan")

    walk.advance("plan")

    call = _builder_calls(walk)[0]
    assert _flag(call["argv"], "--actor") == "tech-lead"
    assert _flag(call["argv"], "--subject").startswith(f"tech-lead: {KEY} — ")
    assert "The plan step raised this item" in _flag(call["argv"], "--body")


def test_an_item_held_open_on_main_is_not_carried_and_makes_no_builder_call():
    walk = _carrying_walk(main=_WORKTREE_SECTION)

    walk.advance("specs")

    assert _builder_calls(walk) == []
    assert _main_companion(walk) == _companion(_WORKTREE_SECTION)
    assert walk.state["sweep_items"] == [{"value": RECORDS_ITEM, "held": True}]
    assert len(_sweep_launches(walk)) == 1


def test_an_item_neither_companion_holds_is_not_carried():
    walk = _carrying_walk(worktree=_MAIN_SECTION)

    walk.advance("specs")

    assert _builder_calls(walk) == []
    assert _main_companion(walk) == _companion(_MAIN_SECTION)
    assert walk.state["sweep_items"] == [{"value": RECORDS_ITEM, "held": False}]


def test_an_unseeded_top_level_carries_nothing():
    walk = _carrying_walk()
    walk.git.toplevels = {}

    walk.advance("specs")

    assert _builder_calls(walk) == []
    assert _main_companion(walk) == _companion(_MAIN_SECTION)
    assert len(_sweep_launches(walk)) == 1


def test_one_value_named_twice_is_written_once_with_one_add():
    walk = _carrying_walk(items=(RECORDS_ITEM, RECORDS_ITEM))

    walk.advance("specs")

    assert len(_builder_calls(walk)) == 1
    assert _flag_values(_builder_calls(walk)[0]["argv"], "--add") == [MAIN_COMPANION_REL]
    assert _main_companion(walk).count("### 3.2 X") == 1
    assert _flag(_builder_calls(walk)[0]["argv"], "--body").count("- " + RECORDS_ITEM) == 1


def test_the_builder_call_runs_in_the_repository_with_repo_relative_adds():
    walk = _carrying_walk()

    walk.advance("specs")

    call = _builder_calls(walk)[0]
    argv = call["argv"]
    assert argv[:5] == [f"{CORE}/tools/locked_python.sh",
                        f"{CORE}/tools/kensai/entrypoints/commit_builder/commit_builder.py",
                        "--repo", INSTANCE, "commit"]
    assert call["cwd"] == INSTANCE
    assert _flag_values(argv, "--add") == [MAIN_COMPANION_REL]
    assert _flag(argv, "--actor") == "product-owner"
    assert _flag(argv, "--surface") == "Claude Code"
    assert _flag(argv, "--subject") == CARRY_SUBJECT_ONE
    assert _flag(argv, "--body") == (
        "The specs step raised this item in the change's worktree and halted records-owed. "
        "The walk copies it onto main as the step wrote it, so the document sweep finds it open "
        f"and can fold it.\n\n- {RECORDS_ITEM}")
    for absent in ("--skill", "--co-authored-by", "--reasoning-effort"):
        assert absent not in argv
    assert call["env"]["KENSAIAPP_AGENT_PROVIDER"] == "claude"


def test_two_companions_are_two_adds_in_one_builder_call():
    second = "SDD_open_issues.md"
    walk = _carrying_walk(items=(RECORDS_ITEM, f"{second} § 3.2 — X"))
    walk.files.write_text(f"{INSTANCE}/core/tools/docs/{second}", _companion(_MAIN_SECTION))
    walk.files.write_text(f"{WORKTREE}/core/tools/docs/{second}", _companion(_WORKTREE_SECTION))
    walk.git.statuses[(INSTANCE, f"core/tools/docs/{second}")] = []

    walk.advance("specs")

    assert len(_builder_calls(walk)) == 1
    argv = _builder_calls(walk)[0]["argv"]
    assert _flag_values(argv, "--add") == [MAIN_COMPANION_REL, f"core/tools/docs/{second}"]
    assert _flag(argv, "--subject") == (
        f"product-owner: {KEY} — raised items carried onto main for the document sweep")
    assert _flag(argv, "--body").endswith(f"\n\n- {RECORDS_ITEM}\n- {second} § 3.2 — X")


def test_an_external_product_commits_in_the_product_repository():
    external_card = FULL_CARD.replace("core/tools", PRODUCT)
    walk = _carrying_walk("design", card=external_card, product_directory=PRODUCT,
                          repository=PRODUCT)

    walk.advance("design")

    call = _builder_calls(walk)[0]
    assert call["argv"][2:5] == ["--repo", PRODUCT, "commit"]
    assert call["cwd"] == PRODUCT
    assert _flag_values(call["argv"], "--add") == [f"docs/{COMPANION}"]
    assert walk.files.read_text(f"{PRODUCT}/docs/{COMPANION}") == _companion(_CARRIED_MAIN)
    assert all(INSTANCE not in call["argv"][2:4] for call in _builder_calls(walk))


def test_the_directional_names_the_open_station_else_the_finish_line():
    without = _carrying_walk()
    with_station = _carrying_walk()
    with_station.files.write_text(f"{SHUKUBA}/2026-11-04_the-station.md", "# station\n")

    without.advance("specs")
    with_station.advance("specs")

    assert _flag(_builder_calls(without)[0]["argv"], "--directional") == (
        f"Finish-line: {PROJECT} — progress: {CARRY_PROGRESS_ONE}")
    assert _flag(_builder_calls(with_station)[0]["argv"], "--directional") == (
        f"Shukuba: 2026-11-04_the-station — progress: {CARRY_PROGRESS_ONE}")


def test_the_carry_writes_nothing_when_the_provider_file_cannot_answer():
    walk = _carrying_walk()
    walk.provider_port.text = edited_text({"steps.specs": None})

    walk.advance("specs")

    assert walk.state["ended"] == "halted"
    assert "specs" in walk.state["ended_reason"]
    assert _builder_calls(walk) == []
    assert _main_companion(walk) == _companion(_MAIN_SECTION)
    assert _sweep_launches(walk) == []


def test_a_provider_with_no_surface_halts_before_any_write():
    walk = _carrying_walk()
    forced = walk.state
    forced["forced_provider"] = "nonesuch"
    walk.files.write_text(STATE, json.dumps(forced))

    walk.advance("specs")

    assert walk.state["ended_reason"] == (
        "stopped at specs: records-owed — cannot carry onto main: no surface for provider "
        "nonesuch")
    assert _builder_calls(walk) == []
    assert _main_companion(walk) == _companion(_MAIN_SECTION)
    assert _sweep_launches(walk) == []


def test_a_carried_item_the_sweep_leaves_open_names_not_folded_and_keeps_the_branch():
    walk = _carrying_walk()
    walk.advance("specs")

    _sweep_ends(walk, companion=_CARRIED_MAIN)

    assert walk.state["ended_reason"] == _not_folded(RECORDS_ITEM)
    assert walk.git.branch_tip(INSTANCE, KEY) == OLD_TIP


# -- the carry's refusals: nothing is written, committed or launched, and a refused commit is undone


_SECOND_COMPANION = "SDD_open_issues.md"
_SECOND_ITEM = f"{_SECOND_COMPANION} § 3.2 — X"
_SECOND_MAIN = f"{INSTANCE}/core/tools/docs/{_SECOND_COMPANION}"
_SECOND_REL = f"core/tools/docs/{_SECOND_COMPANION}"


def _exiting(walk: Walk, *codes: int) -> Walk:
    """The exits the next launches return, after the launch the walk's start already made."""
    walk.processes.codes = list(codes)
    return walk


def _carrying_two_companions(**arguments) -> Walk:
    walk = _carrying_walk(items=(RECORDS_ITEM, _SECOND_ITEM), **arguments)
    walk.files.write_text(_SECOND_MAIN, _companion(_MAIN_SECTION))
    walk.files.write_text(f"{WORKTREE}/{_SECOND_REL}", _companion(_WORKTREE_SECTION))
    walk.git.statuses[(INSTANCE, _SECOND_REL)] = []
    return walk


def _cannot_carry(walk: Walk, why: str) -> None:
    assert walk.state["ended"] == "halted"
    assert walk.state["ended_reason"] == f"stopped at specs: records-owed — {why}"
    assert walk.notifier.messages[-1].endswith(f"records-owed — {why}")
    assert _builder_calls(walk) == []
    assert _main_companion(walk) == _companion(_MAIN_SECTION)
    assert _sweep_launches(walk) == []


def test_a_feature_branch_on_the_main_checkout_halts_with_no_write_and_no_launch():
    walk = _carrying_walk(branch="feature/x")

    walk.advance("specs")

    _cannot_carry(walk, f"cannot carry onto main: {INSTANCE} is on feature/x")


def test_a_detached_head_reads_detached():
    walk = _carrying_walk(branch=None)

    walk.advance("specs")

    _cannot_carry(walk, f"cannot carry onto main: {INSTANCE} is on detached")


def test_an_unstaged_edit_to_a_companion_halts_with_no_write_and_no_launch():
    walk = _carrying_walk(status=(f" M {MAIN_COMPANION_REL}",))

    walk.advance("specs")

    _cannot_carry(walk, f"cannot carry onto main: {COMPANION} has uncommitted changes")


def test_a_staged_edit_to_a_companion_halts_the_same_way():
    walk = _carrying_walk(status=(f"M  {MAIN_COMPANION_REL}",))

    walk.advance("specs")

    _cannot_carry(walk, f"cannot carry onto main: {COMPANION} has uncommitted changes")


def test_an_unreadable_status_halts_as_a_status_git_could_not_read():
    walk = _carrying_walk()
    walk.git.statuses[(INSTANCE, MAIN_COMPANION_REL)] = None

    walk.advance("specs")

    _cannot_carry(walk, f"cannot carry onto main: git could not read the status of {COMPANION}")


def test_the_second_companions_edit_halts_before_the_first_is_written():
    walk = _carrying_two_companions()
    walk.git.statuses[(INSTANCE, _SECOND_REL)] = [f" M {_SECOND_REL}"]

    walk.advance("specs")

    _cannot_carry(walk, f"cannot carry onto main: {_SECOND_COMPANION} has uncommitted changes")


_RESTORE = ["git", "-C", INSTANCE, "restore", "--staged", "--", MAIN_COMPANION_REL]


def test_a_builder_exit_halts_restores_the_companion_and_launches_nothing():
    walk = _exiting(_carrying_walk(), 1)

    walk.advance("specs")

    assert walk.state["ended_reason"] == (
        "stopped at specs: records-owed — carrying onto main failed: commit_builder exited 1")
    assert _main_companion(walk) == _companion(_MAIN_SECTION)
    assert _RESTORE in walk.processes.launched
    assert walk.processes.calls[-1]["argv"] == _RESTORE
    assert walk.processes.calls[-1]["cwd"] == INSTANCE
    assert _sweep_launches(walk) == []
    assert walk.notifier.messages[-1].endswith("commit_builder exited 1")


def test_a_restore_that_fails_is_named_in_the_halt_reason():
    walk = _exiting(_carrying_walk(), 1, 5)

    walk.advance("specs")

    assert walk.state["ended_reason"] == (
        "stopped at specs: records-owed — carrying onto main failed: commit_builder exited 1 "
        f"(restoring {COMPANION} exited 5)")
    assert _main_companion(walk) == _companion(_MAIN_SECTION)


def test_every_carried_file_is_restored_even_after_one_restore_fails():
    walk = _exiting(_carrying_two_companions(), 1, 5, 0)

    walk.advance("specs")

    assert walk.state["ended_reason"] == (
        "stopped at specs: records-owed — carrying onto main failed: commit_builder exited 1 "
        f"(restoring {COMPANION} exited 5)")
    assert walk.processes.launched[-2:] == [
        _RESTORE, ["git", "-C", INSTANCE, "restore", "--staged", "--", _SECOND_REL]]
    assert _main_companion(walk) == _companion(_MAIN_SECTION)
    assert walk.files.read_text(_SECOND_MAIN) == _companion(_MAIN_SECTION)


def test_two_failed_restores_are_joined_in_the_order_written():
    walk = _exiting(_carrying_two_companions(), 2, 5, 6)

    walk.advance("specs")

    assert walk.state["ended_reason"] == (
        "stopped at specs: records-owed — carrying onto main failed: commit_builder exited 2 "
        f"(restoring {COMPANION} exited 5; restoring {_SECOND_COMPANION} exited 6)")


def _refusal_worlds() -> dict[str, tuple[Walk, str]]:
    """Every halt the carry makes, each with the walk that reaches it and the reason it names."""
    forced = _carrying_walk()
    forced.files.write_text(STATE, json.dumps({**forced.state, "forced_provider": "nonesuch"}))
    return {
        "no surface": (forced, "cannot carry onto main: no surface for provider nonesuch"),
        "feature branch": (_carrying_walk(branch="feature/x"),
                           f"cannot carry onto main: {INSTANCE} is on feature/x"),
        "detached head": (_carrying_walk(branch=None),
                          f"cannot carry onto main: {INSTANCE} is on detached"),
        "unstaged edit": (_carrying_walk(status=(f" M {MAIN_COMPANION_REL}",)),
                          f"cannot carry onto main: {COMPANION} has uncommitted changes"),
        "staged edit": (_carrying_walk(status=(f"M  {MAIN_COMPANION_REL}",)),
                        f"cannot carry onto main: {COMPANION} has uncommitted changes"),
        "unreadable status": (_unreadable_status_walk(),
                              "cannot carry onto main: git could not read the status of "
                              f"{COMPANION}"),
        "builder exit": (_exiting(_carrying_walk(), 1),
                         "carrying onto main failed: commit_builder exited 1"),
    }


def _unreadable_status_walk() -> Walk:
    walk = _carrying_walk()
    walk.git.statuses[(INSTANCE, MAIN_COMPANION_REL)] = None
    return walk


@pytest.mark.parametrize("world", list(_refusal_worlds()))
def test_each_refusal_notifies_the_owner(world):
    walk, why = _refusal_worlds()[world]
    before = len(walk.notifier.messages)

    walk.advance("specs")

    assert walk.state["ended"] == "halted"
    assert len(walk.notifier.messages) == before + 1
    assert walk.notifier.messages[-1].endswith(f"records-owed — {why}")


def test_a_restore_puts_back_the_bytes_the_carry_read():
    crlf = _MAIN_SECTION.replace("\n", "\r\n")
    walk = _exiting(_carrying_walk(main=crlf, worktree=_WORKTREE_SECTION.replace("\n", "\r\n")),
                    1)

    walk.advance("specs")

    assert _main_companion(walk) == _companion(crlf)


# -- the carry against real git: the main checkout, the change worktree and the commit are real --


class _RealCarryProcesses:
    """Runs `git` and `commit_builder.py` for real, the builder on `sys.executable` in place of
    `locked_python.sh`, and records every other launch without starting it."""

    def __init__(self):
        self.calls: list[dict] = []

    def run(self, argv, *, cwd=None, env=None, capture=False, timeout=None) -> int:
        self.calls.append({"argv": list(argv), "cwd": cwd, "env": dict(env or {})})
        if argv[0] == "git":
            real = list(argv)
        elif len(argv) > 1 and argv[1].endswith("commit_builder.py"):
            real = [sys.executable, *argv[1:]]
        else:
            return 0
        return subprocess.run(real, cwd=cwd, env={**os.environ, **(env or {})},
                              capture_output=True).returncode


class _RealCarryWorld:
    """An instance repository on `main` holding the card, the change request, an open station and
    the companion; a change worktree made by `git worktree add`; and a chain over real files and
    git that has started the walk at `specs`."""

    JOURNEY = f"system/projects/{PROJECT}/journey"

    def __init__(self, tmp_path: Path, *, main_section: str, worktree_section: str, items):
        from chain import Files

        self.repo = tmp_path / "instance"
        self.repo.mkdir()
        _git(self.repo, "init", "-q", "-b", "main")
        _git(self.repo, "config", "user.name", "t")
        _git(self.repo, "config", "user.email", "t@example.invalid")
        self._write(self.repo, f"system/projects/{PROJECT}/project.md", FULL_CARD)
        self._write(self.repo, f"{self.JOURNEY}/tobiishi/{KEY}/change_request.md", "req\n")
        self._write(self.repo, f"{self.JOURNEY}/shukuba/2026-11-04_the-station.md", "# station\n")
        self._write(self.repo, MAIN_COMPANION_REL, _companion(main_section))
        _git(self.repo, "add", "-A")
        _git(self.repo, "commit", "-q", "-m", "root")
        self.processes = _RealCarryProcesses()
        self.state_path = tmp_path / "logs" / "state.json"
        self.chain = cd.DevelopmentChain(quality=fake_quality(), branch_check=passing_branch,
            store=cd.StateStore(Files(), str(self.state_path)),
            reader=cd.DiskReader(files=Files(), git=cd.Git()), files=Files(),
            exact_files=cd.ExactFiles(), processes=self.processes, notifier=FakeNotifier(),
            lock=cd.FileLock(), log=cd.WalkLog(), id_source=FakeIdSource(), environ={},
            engine_path=_REAL_ENGINE, steps=cd.CHANGE_STEPS, providers=provider_files(),
            process_table=FakeProcessTable(), checkout=FakeCheckout(),
            environment_check=FakeEnvironmentCheck(), behave=FakeBehave(),
            qa_places=lambda change: qa_places(),
            qa_asks=cd.QaAskStore(Files(), str(tmp_path / "logs")),
            architect_asks=cd.ArchitectAskStore(Files(), str(tmp_path / "logs")),
            worktrees=FakeWorktrees(), whole_suite=fake_whole_suite())
        self.chain.start(instance_root=str(self.repo), product_path=str(self.repo / "core/tools"),
                         project=PROJECT, core_dir=str(_REPO / "core"),
                         shim_dir=str(tmp_path / "logs"))
        self.worktree = self.repo / ".worktrees" / KEY
        _git(self.repo, "worktree", "add", "-q", "-b", KEY, str(self.worktree))
        self._write(self.worktree, MAIN_COMPANION_REL, _companion(worktree_section))
        self._write(self.worktree, f"{self.JOURNEY}/tobiishi/{KEY}/halt_report.md",
                    _records_owed_report(items=items))
        _git(self.worktree, "add", "-A")
        _git(self.worktree, "commit", "-q", "-m", "the step raised the items")
        self.reader = cd.DiskReader(files=Files(), git=cd.Git())
        self.layout = cd.ChangeLayout(str(self.repo), PROJECT, KEY)

    @staticmethod
    def _write(root: Path, relative: str, text: str) -> None:
        (root / relative).parent.mkdir(parents=True, exist_ok=True)
        (root / relative).write_text(text)

    def main_commits(self) -> int:
        return int(_git(self.repo, "rev-list", "--count", "main"))

    def main_companion(self) -> str:
        return (self.repo / MAIN_COMPANION_REL).read_text()

    def halt(self) -> None:
        self.chain.advance("specs", "produced_nothing")

    def state(self) -> dict:
        return json.loads(self.state_path.read_text())

    def added_lines(self) -> list[str]:
        """The lines the carry's commit adds, sorted: git slides an inserted block over a blank
        line it shares with its neighbour, so the order in the diff is git's choice and the
        lines are the carry's."""
        diff = _git(self.repo, "diff", "-U0", "main~1", "main", "--", MAIN_COMPANION_REL)
        return sorted(line[1:] for line in diff.splitlines()
                      if line.startswith("+") and not line.startswith("+++"))


def test_an_item_only_in_the_change_worktree_is_committed_onto_main_before_the_sweep_launches(
        tmp_path):
    world = _RealCarryWorld(tmp_path, main_section=_MAIN_SECTION, worktree_section=_WORKTREE_SECTION,
                            items=(RECORDS_ITEM,))
    before = world.main_commits()

    world.halt()

    assert world.main_commits() == before + 1
    assert world.reader.item_held_open(world.layout, COMPANION, "X") is True
    assert _git(world.repo, "log", "-1", "--format=%(trailers:key=Role,valueonly)",
                "main").strip() == "Product Owner"
    assert _git(world.repo, "log", "-1", "--format=%(trailers:key=Surface,valueonly)",
                "main").strip() == "Claude Code"
    assert _git(world.repo, "show", "--format=", "--name-only", "main").split() == [
        MAIN_COMPANION_REL]
    assert world.added_lines() == sorted(["", "### 3.2 X", "", "The x record.", "",
                                          "**How it closes.** Folded."])
    assert world.state()["sweep_items"] == [{"value": RECORDS_ITEM, "held": True}]
    assert world.processes.calls[-1]["argv"][0].endswith("launchers/product-docs/launcher.sh")


def test_a_sweep_that_folds_the_carried_item_re_enters_at_specs(tmp_path):
    world = _RealCarryWorld(tmp_path, main_section=_MAIN_SECTION, worktree_section=_WORKTREE_SECTION,
                            items=(RECORDS_ITEM,))
    world.halt()
    (world.repo / MAIN_COMPANION_REL).write_text(_companion(_MAIN_SECTION))
    _git(world.repo, "add", MAIN_COMPANION_REL)
    _git(world.repo, "commit", "-q", "-m", "product-docs folds the item")

    world.chain.advance("records-sweep", SWEEP_SETTLED)

    assert not world.worktree.exists()
    assert subprocess.run(["git", "-C", str(world.repo), "rev-parse", "--verify", "--quiet",
                           f"refs/heads/{KEY}"], capture_output=True).returncode != 0
    assert world.processes.calls[-1]["argv"][1:3] == ["development-specs", PROJECT]
    assert world.state()["ended"] is None


def test_an_item_main_already_holds_is_not_copied_again(tmp_path):
    second_item = f"{COMPANION} § 3.3 — Y"
    main_holds_x = _MAIN_SECTION.replace("### 3.1 Y\n\nThe y record.\n",
                                         "### 3.2 X\n\nThe x record.\n")
    worktree_holds_both = ("## 3. Raised from downstream\n\n### 3.2 X\n\nThe x record.\n\n"
                           "### 3.3 Y\n\nThe y record.\n\n## 4. Later\n")
    world = _RealCarryWorld(tmp_path, main_section=main_holds_x,
                            worktree_section=worktree_holds_both,
                            items=(RECORDS_ITEM, second_item))
    before = world.main_commits()

    world.halt()

    assert world.main_commits() == before + 1
    assert world.added_lines() == sorted(["", "### 3.3 Y", "", "The y record."])
    assert world.main_companion().count("### 3.2 X") == 1


# --- code integrity: what the intent states and the tests above did not prove -------------------


import verify_commit_msg  # noqa: E402


def test_a_heading_after_a_comment_on_its_line_is_held_open_as_at_the_base():
    """CP-1108's reading is unchanged by the carry (change_spec.md, Rules, *Holds open*; Task 1,
    "factored out of `item_held_open` with its answers unchanged"): the comments are removed and
    the text left is read, so a heading a comment opens its line with is still a heading."""
    text = "<!-- moved -->## 3. Raised from downstream\n\n<!-- kept -->### 3.2 X\n\nBody.\n"

    assert cd._holds_item_open(text, "X") is True
    assert cd.DiskReader(files=FakeFiles({CARD: FULL_CARD, COMPANION_FILE: text}),
                         git=FakeGit()).item_held_open(layout(), COMPANION, "X") is True


def test_a_forced_provider_names_the_carrys_surface_and_environment():
    """CP-1126: `Surface:` is the surface of the provider the walk resolves for the halting step,
    its forced provider first."""
    walk = _carrying_walk()
    walk.files.write_text(STATE, json.dumps({**walk.state, "forced_provider": "codex"}))

    walk.advance("specs")

    call = _builder_calls(walk)[0]
    assert _flag(call["argv"], "--surface") == "Codex"
    assert call["env"]["KENSAIAPP_AGENT_PROVIDER"] == "codex"


def test_the_halting_steps_own_provider_entry_names_the_carrys_surface():
    """CP-1126: with no force, the surface is the halting step's entry in the provider file, not
    another step's."""
    walk = _carrying_walk("design")
    walk.provider_port.text = edited_text({"steps.design": "codex", "steps.specs": "claude"})

    walk.advance("design")

    assert _flag(_builder_calls(walk)[0]["argv"], "--surface") == "Codex"


def test_the_carry_commit_passes_the_commit_msg_check_and_removes_no_line(tmp_path):
    """CP-1126: the commit's message passes the `commit-msg` hook, and the commit adds only the
    carried lines and blank lines; CP-1125: no other line of the file changes. The hook's own check
    is `verify_commit_msg`, read here on the message git holds."""
    world = _RealCarryWorld(tmp_path, main_section=_MAIN_SECTION, worktree_section=_WORKTREE_SECTION,
                            items=(RECORDS_ITEM,))

    world.halt()

    message = _git(world.repo, "log", "-1", "--format=%B", "main")
    assert verify_commit_msg._missing_trailers(message, "commit") == []
    diff = _git(world.repo, "diff", "-U0", "main~1", "main", "--", MAIN_COMPANION_REL)
    assert [line for line in diff.splitlines()
            if line.startswith("-") and not line.startswith("---")] == []


def test_a_refused_carry_commit_leaves_the_main_companion_clean_and_byte_for_byte(tmp_path):
    """CP-1127: when the builder exits non-zero, the walk halts at the halting step, nothing is
    launched, and each companion the carry wrote is as it was: `git status --porcelain -- <file>`
    prints nothing and the file reads byte for byte as before. Someone else's staged file, which
    is what makes the builder refuse here, is left staged."""
    world = _RealCarryWorld(tmp_path, main_section=_MAIN_SECTION, worktree_section=_WORKTREE_SECTION,
                            items=(RECORDS_ITEM,))
    (world.repo / "someone-elses.md").write_text("their work\n")
    _git(world.repo, "add", "someone-elses.md")
    before_bytes = (world.repo / MAIN_COMPANION_REL).read_bytes()
    before_commits = world.main_commits()

    world.halt()

    reason = world.state()["ended_reason"]
    assert re.fullmatch(r"stopped at specs: records-owed — carrying onto main failed: "
                        r"commit_builder exited [1-9][0-9]*", reason), reason
    assert _git(world.repo, "status", "--porcelain", "--", MAIN_COMPANION_REL) == ""
    assert (world.repo / MAIN_COMPANION_REL).read_bytes() == before_bytes
    assert world.main_commits() == before_commits
    assert _git(world.repo, "status", "--porcelain", "--", "someone-elses.md") == "A  someone-elses.md"
    assert not any(call["argv"][0].endswith("launchers/product-docs/launcher.sh")
                   for call in world.processes.calls)


# --- the guards: a walk QA's step does not apply to is the walk it always was (CP-1323) -----------

CARD_PATH = f"{INSTANCE}/system/projects/{PROJECT}/project.md"
NONE_CARD = ("# Project Context\n\n**Test command:** none\n"
             "**Behave:** none — a CLI with no user scenarios\n")
BEHAVE_CARD = (f"# Project Context\n\n**Product path:** {PRODUCT}\n**Test command:** none\n"
               "**Behave:** behave\n")
# The product's NFDR once its architecture run has recorded a way in (CP-1321).
NFDR_PATH = f"{PRODUCT}/docs/nfdr.md"
WAY_IN_NFDR = "## 9\n\n**Behave:** behave\n**Behave way in:** command\n"
PRESERVING_SPEC = "# Change Spec\n\n**Behaviour:** preserving\n"
TODAYS_SKILLS = ["development-specs", "development-design", "development-plan",
                 "development-implementation", "changelog-line", "development-code-integrity",
                 "development-security", *["development-audit"] * 4, "tobiishi-seal"]
# The two readings of CP-1323: a card that made the call `none`, and a card that said `behave`
# beside a change that preserves behaviour. Neither may start a QA run, write a QA file or halt.
NOT_APPLYING = [
    pytest.param(NONE_CARD, "# Change Spec\n\n**Behaviour:** changing\n", id="none-card"),
    pytest.param(BEHAVE_CARD, PRESERVING_SPEC, id="preserving-spec"),
]


def _walk_to_the_seal(card: str | None, spec: str, environ=None) -> tuple[Walk, set[str]]:
    """A walk run from `specs` through every step to the seal's landing. Returns the walk and the
    paths this helper landed itself, so a test can name any file the walk wrote beyond them.
    `card` of `None` leaves no card on `main`; `environ` is the engine's inherited environment."""
    walk = Walk(environ=environ)
    if card is not None:
        walk.files.write_text(CARD_PATH, card)
    _give_the_close_its_report(walk)
    land(walk.files, walk.git, "specs")
    walk.files.write_text(f"{BRANCH_CHANGE}/change_spec.md", spec)
    _commit_a_review_that_found_none(walk.files, walk.git)
    walk.advance("specs")
    for step_id in ("design", "plan", "implementation", "changelog", "code-integrity",
                    "security"):
        land(walk.files, walk.git, step_id)
        walk.advance(step_id)
    for skill in PRODUCERS:
        land(walk.files, walk.git, "audit", skill)
        walk.advance(f"audit-{skill}")
    land(walk.files, walk.git, "seal")
    walk.advance("seal")
    landed = {os.path.normpath(f"{BRANCH_CHANGE}/{name}") for name in (
        "change_spec.md", "spec-review.md", "change_design.md", "tl_instruction.md",
        "code-integrity-report.md", "security-report.md")}
    return walk, landed


def _written_beyond(walk: Walk, landed: set[str]) -> set[str]:
    return {path for path in walk.files.files
            if path.startswith(BRANCH_CHANGE) or path.startswith(PRODUCT)} - landed


def test_a_none_card_walk_launches_only_todays_skills_and_writes_nothing_new():
    walk, landed = _walk_to_the_seal(NONE_CARD, "# Change Spec\n\n**Behaviour:** changing\n")

    assert walk.skills_launched == TODAYS_SKILLS
    assert _written_beyond(walk, landed) == set()
    assert walk.state["ended"] == "sealed"


def test_a_preserving_walk_launches_only_todays_skills_and_writes_nothing_new():
    walk, landed = _walk_to_the_seal(BEHAVE_CARD, PRESERVING_SPEC)

    assert walk.skills_launched == TODAYS_SKILLS
    assert _written_beyond(walk, landed) == set()
    assert walk.state["ended"] == "sealed"


@pytest.mark.parametrize("card, spec", NOT_APPLYING)
def test_a_walk_asks_for_no_red_commit_scenario_or_record_when_the_step_does_not_apply(card, spec):
    walk, _ = _walk_to_the_seal(card, spec)

    assert walk.state["ended"] == "sealed"
    asked = " ".join([*walk.notifier.messages, walk.state["ended_reason"] or ""]).lower()
    for halt in ("missing-qa-red", "qa-record-refused", "qa-red-refused", "no-way-in",
                 "behave-unavailable", "qa-main-red"):
        assert halt not in asked
    assert not [path for path in walk.files.files if "qa_record" in path or ".behave" in path]


# --- whether QA's step applies: the one decision ---------------------------------------------

QA_CHANGING_SPEC = "# Change Spec\n\n**Behaviour:** changing\n"
QA_APPLIES_READ = "**Behave:** behave and **Behaviour:** changing"


def _card(*lines: str) -> str:
    return "# Project Context\n\n" + "".join(f"{line}\n" for line in lines)


def test_qa_step_applies_on_a_behave_card_and_a_changing_spec():
    decision = cd.qa_step_applies(_card("**Behave:** behave"), QA_CHANGING_SPEC)

    assert decision == cd.QaDecision(applies=True, read=QA_APPLIES_READ)


@pytest.mark.parametrize("spec", [QA_CHANGING_SPEC, "# Spec\n\n**Behaviour:** preserving\n", None])
def test_qa_step_passes_on_a_none_card_whatever_the_spec_says_and_names_the_cards_line(spec):
    card = _card("**Behave:** none — a CLI with no user scenarios")

    decision = cd.qa_step_applies(card, spec)

    assert decision == cd.QaDecision(
        applies=False, read="**Behave:** none — a CLI with no user scenarios")


def test_qa_step_passes_on_a_behave_card_with_a_preserving_spec_and_names_the_specs_line():
    decision = cd.qa_step_applies(_card("**Behave:** behave"), "x\n**Behaviour:** preserving\n")

    assert decision == cd.QaDecision(applies=False, read="**Behaviour:** preserving")


@pytest.mark.parametrize("card, spec, read", [
    (None, QA_CHANGING_SPEC, "no project.md on main"),
    (_card("**Type:** software"), QA_CHANGING_SPEC, "project.md has no **Behave:** line"),
    (_card("**Behave:** behave", "**Behave:** none — x"), QA_CHANGING_SPEC,
     "project.md has 2 **Behave:** lines"),
    (_card("**Behave:** behave | none — <reason>"), QA_CHANGING_SPEC,
     "project.md's **Behave:** line reads \"behave | none — <reason>\""),
    (_card("**Behave:**"), QA_CHANGING_SPEC, "project.md's **Behave:** line reads \"\""),
    (_card("**Behave:** behave"), None, "no change_spec.md on the branch"),
    (_card("**Behave:** behave"), "# Spec\n\nno such line\n",
     "change_spec.md has no **Behaviour:** line"),
])
def test_qa_step_passes_naming_what_was_read_on_every_other_reading(card, spec, read):
    assert cd.qa_step_applies(card, spec) == cd.QaDecision(applies=False, read=read)


def test_an_inline_comment_is_cut_from_the_cards_value():
    assert cd.qa_step_applies(
        _card("**Behave:** behave <!-- the call -->"), QA_CHANGING_SPEC).applies is True

    only_in_the_comment = cd.qa_step_applies(_card("**Behave:** <!-- behave -->"), QA_CHANGING_SPEC)

    assert only_in_the_comment == cd.QaDecision(
        applies=False, read="project.md's **Behave:** line reads \"\"")


def test_the_cards_value_is_read_exactly():
    decision = cd.qa_step_applies(_card("**Behave:** Behave"), QA_CHANGING_SPEC)

    assert decision == cd.QaDecision(
        applies=False, read="project.md's **Behave:** line reads \"Behave\"")


@pytest.mark.parametrize("value", ["changing — adds a step", "*changing*", "`changing`",
                                   "_changing_"])
def test_a_specs_changing_followed_by_more_words_applies(value):
    spec = f"# Spec\n\n**Behaviour:** {value}\n"

    assert cd.qa_step_applies(_card("**Behave:** behave"), spec).applies is True


_TOOLS = Path(__file__).resolve().parent
_QA_SKILL_DIR = _TOOLS.parents[1] / "skills" / "qa"
_NAMED_OTHER_PURPOSE_FILES = {
    "pin_run.sh", "install_behave_starter.py", "SKILL.md", "rich.md", "CHANGELOG.md",
}
# The decision is two functions since the close: the card half holds the card's label and the
# decision proper holds the spec's.
_THE_DECISION = {"qa_step_applies", "behave_card_reading"}
_CHAIN_FUNCTIONS_THAT_MAY_HOLD_THEM = {*_THE_DECISION, "_missing_verdict_report", "qa_way_in"}


def _hits(literal: str) -> list[tuple[Path, int]]:
    """Every non-test file under the tools folder and the QA skill that holds the literal."""
    found = []
    for root in (_TOOLS, _QA_SKILL_DIR):
        for path in sorted(root.rglob("*")):
            if (not path.is_file() or path.name.startswith("test_") or ".venv" in path.parts
                    or "__pycache__" in path.parts or path.suffix in {".pyc", ".json"}):
                continue
            try:
                text = path.read_text(encoding="utf-8")
            except UnicodeDecodeError:
                continue
            found += [(path, number) for number, line in enumerate(text.splitlines(), start=1)
                      if literal in line]
    return found


def _enclosing_function(path: Path, line: int) -> str | None:
    tree = ast.parse(path.read_text(encoding="utf-8"))
    for node in tree.body:
        if isinstance(node, ast.FunctionDef) and node.lineno <= line <= node.end_lineno:
            return node.name
    return None


@pytest.mark.parametrize("literal", ["**Behave:**", "**Behaviour:**"])
def test_only_the_decision_and_the_named_other_purpose_readers_hold_the_two_literals(literal):
    chain = _TOOLS / "chain_development.py"
    hits = _hits(literal)

    in_the_chain = [(path, line) for path, line in hits if path == chain]
    assert {_enclosing_function(path, line) for path, line in in_the_chain} \
        <= _CHAIN_FUNCTIONS_THAT_MAY_HOLD_THEM
    assert _THE_DECISION & {_enclosing_function(path, line) for path, line in in_the_chain}
    elsewhere = {path.name for path, _ in hits if path != chain}
    assert elsewhere <= _NAMED_OTHER_PURPOSE_FILES, elsewhere


# --- the step in the chain's table: placed, passed and launched (Task 7) ------------------------

QA_CARD_READ = "**Behave:** none — a CLI with no user scenarios"


def _walk_past_specs(card: str | None, spec: str = QA_CHANGING_SPEC,
                     nfdr: str | None = WAY_IN_NFDR, asks: "cd.QaAsks | None" = None,
                     launcher_codes: list[int] | None = None) -> Walk:
    """A walk whose `specs` run has just landed, the card on main, the product's NFDR and the spec
    on the branch as given — the moment the walk reaches QA's step. `asks` is the per-change
    record already on disk, and `launcher_codes` the exit statuses the launches that follow get."""
    walk = Walk()
    if card is None:
        walk.files.remove(CARD_PATH)
    else:
        walk.files.write_text(CARD_PATH, card)
    if nfdr is not None:
        walk.files.write_text(NFDR_PATH, nfdr)
    if asks is not None:
        cd.QaAskStore(walk.files, LOGS).save(PROJECT, KEY, asks)
    if launcher_codes is not None:
        walk.processes.codes = list(launcher_codes)
    land(walk.files, walk.git, "specs")
    walk.files.write_text(f"{BRANCH_CHANGE}/change_spec.md", spec)
    _commit_a_review_that_found_none(walk.files, walk.git)
    walk.advance("specs")
    return walk


def test_describe_on_a_fresh_change_lists_red_behaviour_after_the_spec_steps(tmp_path, capsys):
    instance = _instance_with_one_change(tmp_path)

    code = cd.main(["--describe", str(tmp_path / "state.json"), "--instance-root", str(instance),
                    "--project", PROJECT])

    assert code == 0
    providers_line = capsys.readouterr().out.splitlines()[2].removeprefix("providers=").split()
    assert providers_line[:5] == ["specs=claude", "spec-review=claude", "spec-fold=claude",
                                  "red-behaviour=claude", "design=claude"]


def test_describe_refuses_with_exit_3_naming_a_missing_red_behaviour_entry(tmp_path, capsys):
    _copy_of_the_file(tmp_path, {"steps.red-behaviour": None})
    instance = _instance_with_one_change(tmp_path)

    code = cd.main(["--describe", str(tmp_path / "state.json"), "--instance-root", str(instance),
                    "--project", PROJECT])

    assert code == 3
    assert "steps.red-behaviour is missing" in capsys.readouterr().err


def test_main_refuses_a_start_naming_a_missing_red_behaviour_entry(tmp_path, capsys, notifier_log):
    script, log = notifier_log
    _copy_of_the_file(tmp_path, {"steps.red-behaviour": None})

    code, state = _start_through_main(tmp_path, "--notifier", str(script))

    assert code == 3
    assert "steps.red-behaviour is missing" in capsys.readouterr().err
    assert not state.exists()


def test_a_none_card_passes_red_behaviour_without_a_launch():
    walk = _walk_past_specs(NONE_CARD)

    assert walk.skills_launched == ["development-specs", "development-design"]
    assert f"red-behaviour passed — {QA_CARD_READ}" in walk.state["history"]
    assert not [path for path in walk.files.files if "qa_record" in path or ".behave" in path]
    assert walk.behave.calls == []


def test_a_preserving_change_passes_red_behaviour_naming_the_specs_line():
    walk = _walk_past_specs(BEHAVE_CARD, PRESERVING_SPEC)

    assert walk.skills_launched == ["development-specs", "development-design"]
    assert "red-behaviour passed — **Behaviour:** preserving" in walk.state["history"]
    assert walk.behave.calls == []


def test_a_walk_with_no_card_passes_red_behaviour_and_launches_design():
    walk = _walk_past_specs(None)

    assert walk.skills_launched == ["development-specs", "development-design"]
    assert "red-behaviour passed — no project.md on main" in walk.state["history"]
    assert walk.behave.calls == []


def test_the_stamped_card_value_passes_with_no_halt_and_no_question():
    walk = _walk_past_specs(_card("**Behave:** behave | none — <reason>"))

    assert walk.state["ended"] is None
    assert not [message for message in walk.notifier.messages if "stopped" in message]
    assert ("red-behaviour passed — project.md's **Behave:** line reads "
            "\"behave | none — <reason>\"") in walk.state["history"]


def test_a_restart_after_the_pass_enters_past_red_behaviour():
    files, git = _through("spec-fold")
    files[CARD_PATH] = NONE_CARD
    processes = FakeProcesses()

    start(build(FakeFiles(files), git=git, processes=processes))

    assert processes.launched == [[SKILL_LAUNCHER, "development-design", PROJECT, KEY]]


def test_a_change_with_its_design_on_the_branch_is_never_entered_at_red_behaviour():
    files, git = _through("design")
    files[CARD_PATH] = BEHAVE_CARD
    files[f"{BRANCH_CHANGE}/change_spec.md"] = QA_CHANGING_SPEC
    _commit_a_review_that_found_none(files, git)

    entry = reader(files, git).entry_step(layout(), cd.CHANGE_STEPS, program_done=True)

    assert entry.id == "plan"


def test_a_behave_changing_change_launches_red_behaviour_after_specs_with_the_key():
    walk = _walk_past_specs(BEHAVE_CARD)

    assert walk.processes.launched[-1] == [SKILL_LAUNCHER, "red-behaviour", PROJECT, KEY]
    assert list(walk.state["pending"]) == ["red-behaviour"]


# --- git's four read-only questions the red verdict asks (Task 8) -------------------------------


def _commit_file(repo: Path, name: str, text: str, message: str) -> str:
    (repo / name).parent.mkdir(parents=True, exist_ok=True)
    (repo / name).write_text(text)
    _git(repo, "add", name)
    _git(repo, "commit", "-q", "-m", message)
    return _git(repo, "rev-parse", "HEAD")


def test_merge_base_names_where_the_branch_leaves_main(repo):
    fork = _git(repo, "rev-parse", "main")

    assert cd.Git().merge_base(str(repo), "main", KEY) == fork
    assert cd.Git().merge_base(str(repo), "main", "2026-01-01_never") is None


def test_show_returns_the_text_at_the_ref_and_none_when_absent(repo):
    _git(repo, "checkout", "-q", KEY)
    first = _commit_file(repo, "docs/note.md", "one\n", "note one")
    second = _commit_file(repo, "docs/note.md", "two\n", "note two")
    git = cd.Git()

    assert git.show(str(repo), first, "docs/note.md") == "one\n"
    assert git.show(str(repo), second, "docs/note.md") == "two\n"
    assert git.show(str(repo), "main", "docs/note.md") is None
    assert git.show(str(repo), "no-such-ref", "docs/note.md") is None


def test_changed_paths_lists_the_paths_one_commit_changes(repo):
    root = _git(repo, "rev-list", "--max-parents=0", "main")
    _git(repo, "checkout", "-q", KEY)
    (repo / "a.txt").write_text("a\n")
    (repo / "b/c.txt").parent.mkdir()
    (repo / "b/c.txt").write_text("c\n")
    _git(repo, "add", "a.txt", "b/c.txt")
    _git(repo, "commit", "-q", "-m", "two paths")
    two = _git(repo, "rev-parse", "HEAD")
    git = cd.Git()

    assert sorted(git.changed_paths(str(repo), two)) == ["a.txt", "b/c.txt"]
    assert git.changed_paths(str(repo), root) == []
    assert git.changed_paths(str(repo), "0" * 40) == []


def test_changed_paths_of_a_root_commit_lists_what_it_holds(tmp_path):
    root = tmp_path / "fresh"
    root.mkdir()
    _git(root, "init", "-q", "-b", "main")
    first = _commit_file(root, "start.txt", "s\n", "first")

    assert cd.Git().changed_paths(str(root), first) == ["start.txt"]


def test_is_ancestor_is_true_for_an_earlier_commit_and_false_for_a_later(repo):
    earlier = _git(repo, "rev-parse", "main")
    later = _git(repo, "rev-parse", KEY)
    git = cd.Git()

    assert git.is_ancestor(str(repo), earlier, later) is True
    assert git.is_ancestor(str(repo), later, earlier) is False
    assert git.is_ancestor(str(repo), "0" * 40, later) is False


def test_a_fake_git_answers_the_four_reads_from_its_tables():
    git = FakeGit(merge_bases={(KEY, "main"): "base1"},
                  shown={("sha1", "docs/a.md"): "text"},
                  changes={"sha1": ["x", "y"]},
                  ancestors={("old", "new")})

    assert git.merge_base("/r", "main", KEY) == "base1"
    assert git.merge_base("/r", "main", "other") is None
    assert git.show("/r", "sha1", "docs/a.md") == "text"
    assert git.show("/r", "sha1", "docs/b.md") is None
    assert git.changed_paths("/r", "sha1") == ["x", "y"]
    assert git.changed_paths("/r", "sha2") == []
    assert git.is_ancestor("/r", "old", "new") is True
    assert git.is_ancestor("/r", "new", "old") is False


# --- QA's red verdict: what Behave reported and what the red commit holds ----------------------


QA_REPO = "/product"
QA_WORKTREE = f"{QA_REPO}/.worktrees/{KEY}"
QA_FOLDER_REL = ".behave"
QA_RECORD_REL = f"{CHANGE_REL}/qa_record.md"
QA_RECORD_PATH = f"{BRANCH_CHANGE}/qa_record.md"
QA_BASE_SHA = "b" * 40
QA_RED_SHA = "c" * 40
QA_RECORD_SHA = "d" * 40
QA_LATER_SHA = "e" * 40
NEW_ONE = "features/due.feature:3"
NEW_TWO = "features/due.feature:9"
KEPT_ONE = "features/old.feature:5"
QA_ENVIRON = {"PATH": "/usr/bin"}
QA_ROLE_BODY = "qa: scenarios\n\nRole: QA\nSurface: Claude Code\n"


def reported(*outcomes: tuple[str, str]) -> "behave_run.BehaveReport":
    return behave_run.BehaveReport(outcomes=tuple(outcomes))


def not_reported(text: str) -> "behave_run.BehaveReport":
    return behave_run.BehaveReport(unavailable=text)


def qa_places() -> dict:
    return {"repo": QA_REPO, "worktree": QA_WORKTREE, "branch": KEY,
            "scenario_folder": f"{QA_WORKTREE}/{QA_FOLDER_REL}", "record": QA_RECORD_PATH}


def qa_record(*, change: str = KEY, base: str = QA_BASE_SHA, red: str = QA_RED_SHA,
              scenarios: tuple[str, ...] = (
                  f"{NEW_ONE} — new or changed — CP-1 — failed",
                  f"{KEPT_ONE} — kept — CP-2 — passed"),
              omit: tuple[str, ...] = (), empty: tuple[str, ...] = ()) -> str:
    """A record with the six slots. `omit` drops a slot's lines and `empty` blanks its value."""
    values = {"Change:": [change], "Way in:": ["the command line"], "Base commit:": [base],
              "Red commit:": [red], "Scenario:": list(scenarios), "Review notes:": ["none"]}
    lines = []
    for label, held in values.items():
        if label in omit:
            continue
        lines.extend(label if label in empty else f"{label} {value}" for value in held)
    return "\n".join(lines) + "\n"


NO_REACH_WHY = "no HTTP request reaches a check's report"
NO_REACH_LINE = f"No reach: {NO_REACH_WHY}"


def qa_no_reach_record(*, change: str = KEY, base: str = QA_BASE_SHA, why: str = NO_REACH_WHY,
                       omit: tuple[str, ...] = (), empty: tuple[str, ...] = (),
                       beside: tuple[str, ...] = ()) -> str:
    """A no-reach record: the five slots of its form. `omit` drops a slot's line, `empty` blanks
    its value and `beside` adds the given lines after them (a `Red commit:` or `Scenario:` line)."""
    values = {"Change:": change, "Way in:": "the command line", "Base commit:": base,
              "No reach:": why, "Review notes:": "none"}
    lines = [label if label in empty else f"{label} {value}"
             for label, value in values.items() if label not in omit]
    return "\n".join([*lines, *beside]) + "\n"


class QaWorld:
    """A product repository, the instance's change branch and Behave, as data."""

    def __init__(self, *, record: str | None = None, draft_record: str | None = None,
                 base=None, red=None, commits=None, changes=None, bodies=None, table=None,
                 ancestors=(), statuses=None):
        record = qa_record() if record is None else record
        self.files = FakeFiles({} if draft_record is None else {QA_RECORD_PATH: draft_record})
        commits = [(QA_RECORD_SHA, "qa: record"), (QA_RED_SHA, "qa: scenarios")] \
            if commits is None else commits
        shown = {} if record is False else {(KEY, QA_RECORD_REL): record}
        self.git = FakeGit(
            repos={QA_REPO: {KEY: commits}},
            merge_bases={(KEY, "main"): QA_BASE_SHA}, shown=shown, ancestors=ancestors,
            bodies={QA_RED_SHA: QA_ROLE_BODY, QA_RECORD_SHA: QA_ROLE_BODY, **(bodies or {})},
            changes={QA_RED_SHA: [f"{QA_FOLDER_REL}/features/due.feature"],
                     QA_RECORD_SHA: [QA_RECORD_REL], **(changes or {})},
            statuses=statuses)
        base = reported((KEPT_ONE, "passed")) if base is None else base
        red = reported((NEW_ONE, "failed"), (NEW_TWO, "failed"), (KEPT_ONE, "passed")) \
            if red is None else red
        self.behave = FakeBehave(table or {(QA_BASE_SHA, QA_RED_SHA): (base, red),
                                           (QA_BASE_SHA, "tree"): (base, red),
                                           (QA_BASE_SHA, None): (base, None)})
        self.reader = cd.DiskReader(files=self.files, git=self.git)

    def verdict(self, *, draft: bool = False) -> "cd.QaRedVerdict":
        return cd.qa_red_verdict(self.reader, self.behave, layout(), qa_places(),
                                 environ=QA_ENVIRON, draft=draft)


def test_two_new_failing_scenarios_and_a_kept_passing_one_are_accepted():
    world = QaWorld(record=qa_record(scenarios=(
        f"{NEW_ONE} — new or changed — CP-1 — failed",
        f"{NEW_TWO} — new or changed — CP-1 — failed",
        f"{KEPT_ONE} — kept — CP-2 — passed")))

    verdict = world.verdict()

    assert verdict.refusal is None
    assert verdict.base == QA_BASE_SHA
    assert verdict.outcomes == ((NEW_ONE, "failed"), (NEW_TWO, "failed"), (KEPT_ONE, "passed"))


def test_a_red_commit_whose_subject_says_nothing_of_red_is_accepted_when_its_scenarios_fail():
    world = QaWorld(commits=[(QA_RECORD_SHA, "qa: record"), (QA_RED_SHA, "qa: scenarios")])

    assert world.verdict().refusal is None


def test_a_red_commit_whose_subject_says_red_is_refused_when_every_new_scenario_passes():
    world = QaWorld(commits=[(QA_RECORD_SHA, "qa: record"), (QA_RED_SHA, "qa: scenarios — red")],
                    red=reported((NEW_ONE, "passed"), (KEPT_ONE, "passed")))

    assert world.verdict().refusal == f"qa-red-refused — {NEW_ONE} passes before the change"


def test_a_lane_note_or_a_record_outcome_column_saying_failed_over_a_passing_run_is_still_refused():
    world = QaWorld(red=reported((NEW_ONE, "passed"), (KEPT_ONE, "passed")),
                    bodies={QA_RED_SHA: QA_ROLE_BODY + "Lane note: red, failing\n"})

    verdict = world.verdict()

    assert verdict.refusal == f"qa-red-refused — {NEW_ONE} passes before the change"


def test_an_undefined_new_scenario_is_refused_naming_its_outcome():
    world = QaWorld(red=reported((NEW_ONE, "undefined"), (KEPT_ONE, "passed")),
                    record=qa_record(scenarios=(f"{NEW_ONE} — new or changed — CP-1 — failed",
                                                f"{KEPT_ONE} — kept — CP-2 — passed")))

    assert world.verdict().refusal == f"qa-red-refused — {NEW_ONE}: undefined"


@pytest.mark.parametrize("word", ["skipped", "untested", "a word nobody listed"])
def test_a_skipped_or_untested_kept_scenario_is_refused_naming_its_outcome(word):
    world = QaWorld(red=reported((NEW_ONE, "failed"), (KEPT_ONE, word)))

    assert world.verdict().refusal == f"qa-red-refused — {KEPT_ONE}: {word}"


def test_a_record_naming_no_new_or_changed_scenario_is_refused():
    world = QaWorld(record=qa_record(scenarios=(f"{KEPT_ONE} — kept — CP-2 — passed",)),
                    red=reported((KEPT_ONE, "passed")))

    assert world.verdict().refusal == (
        "qa-red-refused — the record names no new or changed scenario")


@pytest.mark.parametrize("with_red_commit", [True, False])
def test_a_scenario_main_holds_that_fails_on_the_base_answers_main_is_red_with_or_without_a_red_commit(
        with_red_commit):
    base = reported((KEPT_ONE, "failed"))
    commits = [(QA_RECORD_SHA, "qa: record"), (QA_RED_SHA, "qa: scenarios")] if with_red_commit \
        else []
    world = QaWorld(base=base, commits=commits, record=False)

    assert world.verdict().refusal == f"main is red — {KEPT_ONE}: failed"


@pytest.mark.parametrize("word", ["skipped", "undefined"])
def test_a_scenario_main_holds_that_is_skipped_or_undefined_on_the_base_answers_main_is_red(word):
    world = QaWorld(base=reported((KEPT_ONE, "passed"), (NEW_TWO, word)))

    assert world.verdict().refusal == f"main is red — {NEW_TWO}: {word}"


def test_main_is_red_lists_every_scenario_that_is_not_passed_in_the_reports_order():
    world = QaWorld(base=reported((NEW_TWO, "failed"), (KEPT_ONE, "passed"), (NEW_ONE, "skipped")))

    assert world.verdict().refusal == f"main is red — {NEW_TWO}: failed, {NEW_ONE}: skipped"


def test_a_kept_scenario_failing_before_the_change_answers_main_is_red_not_a_refusal():
    world = QaWorld(red=reported((NEW_ONE, "failed"), (KEPT_ONE, "failed")))

    verdict = world.verdict()

    assert verdict.refusal == f"main is red — {KEPT_ONE}: failed"
    assert not verdict.refusal.startswith("qa-red-refused")


def test_main_gone_red_after_the_red_commit_answers_main_is_red():
    world = QaWorld(base=reported((KEPT_ONE, "failed")))

    assert world.verdict().refusal.startswith("main is red — ")


def test_no_qa_commit_changing_the_scenario_folder_answers_missing_qa_red():
    world = QaWorld(commits=[(QA_RECORD_SHA, "qa: record")],
                    changes={QA_RECORD_SHA: [QA_RECORD_REL]})

    assert world.verdict().refusal == "missing-qa-red"


def test_a_qa_commit_with_no_qa_role_line_is_not_a_red_commit():
    world = QaWorld(bodies={QA_RED_SHA: "qa: scenarios\n\nRole: Developer\n"})

    assert world.verdict().refusal == "missing-qa-red"


# --- QA's no-reach record: the verdict passes it without a red ------------------------------------

NO_REACH_COMMITS = [(QA_RECORD_SHA, "qa: record")]
NO_REACH_CHANGES = {QA_RECORD_SHA: [QA_RECORD_REL]}


def _no_reach_world(record: str | None = None, **world) -> QaWorld:
    """A world whose branch holds only QA's record commit — no red commit, as a no-reach run
    leaves it."""
    return QaWorld(record=qa_no_reach_record() if record is None else record,
                   commits=NO_REACH_COMMITS, changes=NO_REACH_CHANGES, **world)


def test_an_accepted_no_reach_record_is_a_no_reach_pass():
    verdict = _no_reach_world().verdict()

    assert verdict.refusal is None
    assert verdict.no_reach == NO_REACH_LINE


def test_a_no_reach_draft_without_a_base_commit_is_accepted():
    world = QaWorld(record=False, draft_record=qa_no_reach_record(omit=("Base commit:",)))

    verdict = world.verdict(draft=True)

    assert verdict.refusal is None
    assert verdict.no_reach == NO_REACH_LINE


def test_an_empty_no_reach_line_is_refused():
    verdict = _no_reach_world(qa_no_reach_record(empty=("No reach:",))).verdict()

    assert verdict.refusal == "qa-record-refused — the record's No reach: line is empty"
    assert verdict.no_reach is None


def test_no_reach_beside_a_scenario_line_is_refused():
    scenario = f"Scenario: {NEW_ONE} — new or changed — CP-1 — failed"

    verdict = _no_reach_world(qa_no_reach_record(beside=(scenario,))).verdict()

    assert verdict.refusal == (
        "qa-record-refused — the record carries a No reach: line beside a red")
    assert verdict.no_reach is None


def test_no_reach_beside_a_red_commit_line_is_refused():
    verdict = _no_reach_world(
        qa_no_reach_record(beside=(f"Red commit: {QA_RED_SHA}",))).verdict()

    assert verdict.refusal == (
        "qa-record-refused — the record carries a No reach: line beside a red")


def test_a_no_reach_record_with_no_way_in_is_refused_in_todays_words():
    verdict = _no_reach_world(qa_no_reach_record(omit=("Way in:",))).verdict()

    assert verdict.refusal == "qa-record-refused — the record has no Way in: line"


def test_a_no_reach_record_with_a_blank_review_notes_line_is_refused():
    verdict = _no_reach_world(qa_no_reach_record(empty=("Review notes:",))).verdict()

    assert verdict.refusal == "qa-record-refused — the record's Review notes: line is empty"


def test_a_no_reach_record_holding_another_changes_key_is_refused():
    verdict = _no_reach_world(qa_no_reach_record(change="2026-01-01_other")).verdict()

    assert verdict.refusal == (
        f"qa-record-refused — the record's Change: line reads 2026-01-01_other, not {KEY}")


def test_a_no_reach_record_with_two_defects_gives_the_first_in_the_checks_order():
    record = qa_no_reach_record(omit=("Way in:",), empty=("No reach:",),
                                beside=(f"Red commit: {QA_RED_SHA}",))

    assert _no_reach_world(record).verdict().refusal == (
        "qa-record-refused — the record's No reach: line is empty")


def test_a_committed_record_with_neither_claim_nor_red_is_refused_as_today():
    committed = QaWorld(record=qa_record(omit=("Red commit:", "Scenario:"))).verdict()
    draft = QaWorld(record=False, draft_record=qa_record(omit=("Scenario:",))).verdict(draft=True)

    assert committed.refusal == "qa-record-refused — the record has no Red commit: line"
    assert draft.refusal == "qa-record-refused — the record has no Scenario: line"


def test_a_no_reach_record_passes_beside_a_qa_commit_of_the_scenario_folder():
    world = QaWorld(record=qa_no_reach_record())  # the default commits hold a red commit

    verdict = world.verdict()

    assert verdict.refusal is None
    assert verdict.no_reach == NO_REACH_LINE


def test_an_accepted_no_reach_record_with_main_red_answers_main_is_red():
    verdict = _no_reach_world(base=reported((KEPT_ONE, "failed"))).verdict()

    assert verdict.refusal == f"main is red — {KEPT_ONE}: failed"


def test_an_accepted_no_reach_record_with_behave_unavailable_answers_behave_unavailable():
    text = "uv run --locked behave, exit 127, uv: command not found"

    verdict = _no_reach_world(base=not_reported(text)).verdict()

    assert verdict.refusal == f"behave-unavailable — {text}"


def test_a_record_with_no_no_reach_line_never_carries_one_in_its_verdict():
    assert QaWorld().verdict().no_reach is None


def test_an_unavailable_base_run_answers_behave_unavailable_naming_command_exit_and_first_line():
    text = "uv run --locked behave, exit 127, uv: command not found"
    world = QaWorld(base=not_reported(text))

    assert world.verdict().refusal == f"behave-unavailable — {text}"


def test_an_unavailable_red_run_answers_behave_unavailable():
    text = "uv run --locked behave, exit 1, lock out of date"
    world = QaWorld(red=not_reported(text))

    assert world.verdict().refusal == f"behave-unavailable — {text}"


def test_a_base_that_holds_no_scenario_still_judges_the_red():
    only_new = (f"{NEW_ONE} — new or changed — CP-1 — failed",)
    world = QaWorld(base=reported(), red=reported((NEW_ONE, "failed")),
                    record=qa_record(scenarios=only_new))

    assert world.verdict().refusal is None


def test_the_verdict_asks_behave_with_the_merge_base_and_the_red_commit_never_a_tip():
    world = QaWorld()
    world.git.tips = {QA_REPO: {KEY: QA_LATER_SHA, "main": "f" * 40}}

    world.verdict()

    assert world.behave.calls == [(QA_BASE_SHA, QA_RED_SHA)]
    assert world.behave.arguments[0] == {"repo": QA_REPO, "folder": QA_FOLDER_REL,
                                         "environ": QA_ENVIRON}


@pytest.mark.parametrize("red", [
    reported((NEW_ONE, "failed"), (NEW_TWO, "failed"), (KEPT_ONE, "passed")),
    reported((NEW_ONE, "passed"), (NEW_TWO, "failed"), (KEPT_ONE, "passed")),
    reported((NEW_ONE, "failed"), (NEW_TWO, "failed"), (KEPT_ONE, "failed")),
])
def test_the_draft_over_a_working_tree_and_the_committed_verdict_over_the_same_content_agree(red):
    record = qa_record(scenarios=(f"{NEW_ONE} — new or changed — CP-1 — failed",
                                  f"{NEW_TWO} — new or changed — CP-1 — failed",
                                  f"{KEPT_ONE} — kept — CP-2 — passed"))
    committed = QaWorld(record=record, red=red).verdict()
    draft = QaWorld(record=False, draft_record=record, red=red).verdict(draft=True)

    assert draft.refusal == committed.refusal
    assert draft.outcomes == committed.outcomes


def test_the_draft_asks_behave_for_the_working_tree_not_a_commit():
    world = QaWorld(record=False, draft_record=qa_record(red="", base=""))

    assert world.verdict(draft=True).refusal is None
    assert world.behave.calls == [(QA_BASE_SHA, "tree")]


def test_the_record_the_newest_commit_holds_is_the_one_judged():
    kept_only = qa_record(scenarios=(f"{KEPT_ONE} — kept — CP-2 — passed",))
    world = QaWorld(record=kept_only)
    world.git.shown[(QA_LATER_SHA, QA_RECORD_REL)] = qa_record()

    assert world.verdict().refusal == (
        "qa-red-refused — the record names no new or changed scenario")


# --- QA's red verdict: the record's slots and a library outside the red commit -----------------


NO_RECORD = f"qa-record-refused — no record at {QA_RECORD_REL}"
QA_LIBRARY_COMMIT = "9" * 40
QA_OLDER_COMMIT = "8" * 40


def test_a_record_of_0_bytes_is_refused():
    world = QaWorld(record="")

    assert world.verdict().refusal == (
        f"qa-record-refused — the record at {QA_RECORD_REL} is empty")


def test_a_record_with_an_empty_red_commit_slot_is_refused_committed_and_exempt_in_draft():
    record = qa_record(empty=("Red commit:", "Base commit:"))

    committed = QaWorld(record=record).verdict()
    draft = QaWorld(record=False, draft_record=record).verdict(draft=True)

    assert committed.refusal == "qa-record-refused — the record's Base commit: line is empty"
    assert draft.refusal is None
    assert QaWorld(record=qa_record(empty=("Red commit:",))).verdict().refusal == (
        "qa-record-refused — the record's Red commit: line is empty")


@pytest.mark.parametrize("slot", ["Change:", "Way in:", "Base commit:", "Red commit:",
                                  "Scenario:", "Review notes:"])
def test_a_record_missing_a_slot_is_refused(slot):
    world = QaWorld(record=qa_record(omit=(slot,)))

    assert world.verdict().refusal == f"qa-record-refused — the record has no {slot} line"


@pytest.mark.parametrize("slot", ["Change:", "Way in:", "Scenario:", "Review notes:"])
def test_a_record_with_an_empty_slot_is_refused_by_name(slot):
    world = QaWorld(record=qa_record(empty=(slot,)))

    assert world.verdict().refusal == f"qa-record-refused — the record's {slot} line is empty"


def test_a_record_left_only_in_the_working_tree_is_refused_committed_and_read_in_draft():
    record = qa_record()

    committed = QaWorld(record=False, draft_record=record).verdict()
    draft = QaWorld(record=False, draft_record=record).verdict(draft=True)

    assert committed.refusal == NO_RECORD
    assert draft.refusal is None


def test_a_record_at_another_path_is_read_for_nothing():
    world = QaWorld(record=False)
    world.files.files["/tmp/qa_record.md"] = qa_record()

    assert world.verdict().refusal == NO_RECORD
    assert world.verdict(draft=True).refusal == NO_RECORD


def test_a_record_committed_in_the_product_repository_only_is_refused():
    world = QaWorld(record=False, changes={QA_RECORD_SHA: [QA_RECORD_REL]})

    assert world.verdict().refusal == NO_RECORD


def test_a_record_whose_text_is_only_in_a_commit_body_is_refused():
    world = QaWorld(record=False, bodies={QA_RECORD_SHA: QA_ROLE_BODY + qa_record()})

    assert world.verdict().refusal == NO_RECORD


def test_a_record_for_another_change_key_is_refused():
    world = QaWorld(record=qa_record(change="2026-01-01_other"))

    assert world.verdict().refusal == (
        f"qa-record-refused — the record's Change: line reads 2026-01-01_other, not {KEY}")


@pytest.mark.parametrize("value", ["9" * 40, "not-a-sha", "abc"])
def test_a_record_whose_red_commit_is_not_on_the_branch_is_refused(value):
    world = QaWorld(record=qa_record(red=value))

    assert world.verdict().refusal == (
        f"qa-record-refused — the record's Red commit: {value} is not a commit of the branch "
        f"{KEY} in the product's repository")


@pytest.mark.parametrize("line", [
    f"{NEW_ONE} — added — CP-1 — failed",
    f"{NEW_ONE} — new or changed — CP-1 — red",
    f"{NEW_ONE} — new or changed — failed",
    f"{NEW_ONE}",
])
def test_a_scenario_line_that_does_not_parse_is_refused(line):
    world = QaWorld(record=qa_record(scenarios=(line,)))

    assert world.verdict().refusal == (
        "qa-record-refused — the record's Scenario: line does not read as "
        f"location — kind — rule — outcome: {line}")


def test_a_record_naming_a_location_the_red_run_did_not_report_is_refused():
    elsewhere = "features/gone.feature:1"
    named = (f"{elsewhere} — new or changed — CP-1 — failed",)
    world = QaWorld(record=qa_record(scenarios=named))

    assert world.verdict().refusal == (
        f"qa-record-refused — the record names {elsewhere}, which Behave did not report for "
        "the red commit's scenarios")


def test_a_record_refusal_comes_after_main_is_red_and_before_the_outcome_refusals():
    main_red_and_bad = QaWorld(base=reported((KEPT_ONE, "failed")),
                               record=qa_record(change="2026-01-01_other"))
    bad_and_passing = QaWorld(record=qa_record(change="2026-01-01_other"),
                              red=reported((NEW_ONE, "passed"), (KEPT_ONE, "passed")))

    assert main_red_and_bad.verdict().refusal == f"main is red — {KEPT_ONE}: failed"
    assert bad_and_passing.verdict().refusal.startswith("qa-record-refused — ")


def _library_world(*, changed: str, statuses=None, ancestors=(), inside_the_red=False,
                   older=False) -> QaWorld:
    commits = [(QA_RECORD_SHA, "qa: record"), (QA_RED_SHA, "qa: scenarios")]
    library = (QA_LIBRARY_COMMIT, "qa: library")
    if inside_the_red:
        changes = {QA_RED_SHA: [f"{QA_FOLDER_REL}/features/due.feature",
                                f"{QA_FOLDER_REL}/{changed}"]}
    else:
        commits = commits + [library] if older else [library] + commits
        changes = {QA_LIBRARY_COMMIT: [f"{QA_FOLDER_REL}/{changed}"]}
    return QaWorld(commits=commits, changes=changes, ancestors=ancestors,
                   bodies={QA_LIBRARY_COMMIT: QA_ROLE_BODY}, statuses=statuses)


def test_uv_lock_changed_in_a_qa_commit_after_the_red_is_a_library_refusal():
    world = _library_world(changed="uv.lock")

    assert world.verdict().refusal == (
        "qa-red-refused — a library outside the red commit: .behave/uv.lock")


def test_pyproject_changed_in_a_qa_commit_after_the_red_is_a_library_refusal():
    world = _library_world(changed="pyproject.toml")

    assert world.verdict().refusal == (
        "qa-red-refused — a library outside the red commit: .behave/pyproject.toml")


def test_an_uncommitted_pyproject_in_the_worktree_is_a_library_refusal():
    world = QaWorld(statuses={(QA_WORKTREE, f"{QA_FOLDER_REL}/pyproject.toml"):
                              [f" M {QA_FOLDER_REL}/pyproject.toml"]})

    assert world.verdict().refusal == (
        "qa-red-refused — a library outside the red commit: .behave/pyproject.toml")


def test_a_library_change_in_a_qa_commit_older_than_the_red_is_accepted():
    world = _library_world(changed="uv.lock", older=True,
                           ancestors={(QA_LIBRARY_COMMIT, QA_RED_SHA)})

    assert world.verdict().refusal is None


def test_a_library_change_inside_the_red_commit_itself_is_accepted():
    world = _library_world(changed="uv.lock", inside_the_red=True)

    assert world.verdict().refusal is None


def test_a_library_change_in_a_commit_that_is_not_a_qa_commit_is_not_this_checks():
    world = _library_world(changed="uv.lock")
    world.git.bodies[QA_LIBRARY_COMMIT] = "developer: task 1\n\nRole: Developer\n"

    assert world.verdict().refusal is None


def test_the_draft_skips_the_library_check():
    world = QaWorld(record=False, draft_record=qa_record(red="", base=""),
                    statuses={(QA_WORKTREE, f"{QA_FOLDER_REL}/uv.lock"):
                              [f" M {QA_FOLDER_REL}/uv.lock"]})
    library = _library_world(changed="uv.lock")

    assert world.verdict(draft=True).refusal is None
    library.files.write_text(QA_RECORD_PATH, qa_record(red="", base=""))
    assert library.verdict(draft=True).refusal is None


# --- the engine is handed Behave and QA's places ------------------------------------------------


_QA_FIELDS = ("qa_retries", "repair_step", "qa_main_red", "qa_rerun_retries")


def test_an_engine_built_without_qa_asks_is_refused_by_python():
    for name in ("behave", "qa_places", "qa_asks"):
        arguments = engine_arguments(FakeFiles())
        del arguments[name]

        with pytest.raises(TypeError, match=name):
            cd.DevelopmentChain(**arguments)


def test_a_state_written_before_the_qa_fields_loads_with_their_defaults():
    saved_state = Walk().state
    for name in _QA_FIELDS:
        assert name in saved_state
        del saved_state[name]

    loaded = cd.WalkState.from_json(saved_state)

    assert (loaded.qa_retries, loaded.repair_step, loaded.qa_main_red,
            loaded.qa_rerun_retries) == (0, "", "", 0)


def test_a_passed_qa_step_never_asks_behave():
    walk = _walk_past_specs(NONE_CARD)

    assert walk.behave.calls == []


def test_build_chain_wires_a_real_throwaway_behave_and_the_production_places(tmp_path):
    chain = cd.build_chain(str(tmp_path / "state.json"), notifier_command="", engine_path=ENGINE)

    assert isinstance(chain.behave, behave_run.ThrowawayBehave)
    assert callable(chain.qa_places)


# --- a product that records no way in halts QA's step (Task 12) ---------------------------------

NO_WAY_IN_ADVICE = "the product's architecture run (product-architecture) records the way in"
THREE_FORMS_NFDR = "## 9\n\n**Behave:** behave\n**Behave way in:** command | server | browser\n"
NO_WAY_IN_STATES = [
    pytest.param(None, "docs/nfdr.md is absent", id="no-nfdr"),
    pytest.param("## 9\n\nNothing about Behave.\n", "docs/nfdr.md has no **Behave:** line",
                 id="no-behave-line"),
    pytest.param("## 9\n\n**Behave:** none — a CLI <!-- the call -->\n",
                 "docs/nfdr.md has a **Behave:** line that reads none — a CLI",
                 id="behave-line-not-behave"),
    pytest.param(THREE_FORMS_NFDR,
                 "docs/nfdr.md has a Behave way in line that still holds its three forms",
                 id="three-forms"),
    pytest.param("## 9\n\n**Behave:** behave\n",
                 "docs/nfdr.md has a **Behave:** line that reads behave and no Behave way in "
                 "line", id="no-way-in-line"),
]


@pytest.mark.parametrize("nfdr, held", NO_WAY_IN_STATES)
def test_a_product_with_no_way_in_halts_before_any_launch(nfdr, held):
    walk = _walk_past_specs(BEHAVE_CARD, nfdr=nfdr)

    assert walk.state["ended"] == "halted"
    assert walk.state["ended_reason"] == f"stopped at red-behaviour: no-way-in — {held} — " \
        f"{NO_WAY_IN_ADVICE}"
    assert walk.skills_launched == ["development-specs"]
    assert list(walk.state["pending"]) == []
    assert walk.behave.calls == []


def test_the_example_halt_reads_the_nfdr_behave_line_that_has_no_way_in_line():
    walk = _walk_past_specs(BEHAVE_CARD, nfdr="## 9\n\n**Behave:** behave\n")

    assert ("docs/nfdr.md has a **Behave:** line that reads behave and no Behave way in line"
            in walk.state["ended_reason"])


def test_a_way_in_line_with_an_empty_value_is_no_way_in():
    walk = _walk_past_specs(BEHAVE_CARD,
                            nfdr="## 9\n\n**Behave:** behave\n**Behave way in:** <!-- pick -->\n")

    assert "docs/nfdr.md has a Behave way in line with no value" in walk.state["ended_reason"]
    assert walk.skills_launched == ["development-specs"]


@pytest.mark.parametrize("form", ["command", "server", "browser"])
def test_a_recorded_way_in_lets_the_step_launch(form):
    nfdr = f"## 9\n\n**Behave:** behave\n**Behave way in:** {form}   <!-- the pick -->\n"

    walk = _walk_past_specs(BEHAVE_CARD, nfdr=nfdr)

    assert walk.state["ended"] is None
    assert walk.processes.launched[-1] == [SKILL_LAUNCHER, "red-behaviour", PROJECT, KEY]


def test_a_no_way_in_halt_is_not_retried():
    walk = _walk_past_specs(BEHAVE_CARD, nfdr=THREE_FORMS_NFDR)
    launched = list(walk.processes.launched)

    start(walk.engine())

    assert walk.state["ended"] == "halted"
    assert "no-way-in" in walk.state["ended_reason"]
    assert walk.processes.launched == launched
    assert walk.behave.calls == []


# --- when QA's run ends: the verdict settles the step (Task 13) ---------------------------------


def _qa_run_ended(outcome: str = "completed", **world) -> Walk:
    """A walk whose QA run has just ended `outcome`, over the product repository, the instance's
    change branch and Behave that `QaWorld` describes."""
    walk = _walk_past_specs(BEHAVE_CARD)
    walk.files.write_text(_OLD_REPORT, "Repair: merged\n")
    _install_qa_world(walk, QaWorld(**world))
    walk.advance("red-behaviour", outcome)
    return walk


def _install_qa_world(walk: Walk, qa: "QaWorld") -> None:
    """Hand a walk the product repository, change branch and Behave that `qa` describes; what it
    holds already is overwritten where `qa` says something about it."""
    for name in ("repos", "merge_bases", "shown", "bodies", "changes", "statuses"):
        getattr(walk.git, name).update(getattr(qa.git, name))
    walk.git.ancestors |= qa.git.ancestors
    walk.behave.table.update(qa.behave.table)


def _qa_launches(walk: Walk) -> int:
    return walk.skills_launched.count("red-behaviour")


def test_an_accepted_red_lands_the_step_and_launches_design():
    walk = _qa_run_ended()

    assert "red-behaviour landed" in walk.state["history"]
    assert walk.skills_launched == ["development-specs", "red-behaviour", "development-design"]
    assert walk.state["ended"] is None


def test_a_refused_red_halts_with_the_refusal_and_runs_qa_no_more():
    walk = _qa_run_ended(red=reported((NEW_ONE, "passed"), (KEPT_ONE, "passed")))

    assert walk.state["ended"] == "halted"
    assert walk.state["ended_reason"] == (
        f"stopped at red-behaviour: qa-red-refused — {NEW_ONE} passes before the change")
    assert _qa_launches(walk) == 1
    assert "development-design" not in walk.skills_launched


def test_a_refused_record_halts_at_the_end_of_the_step_never_later():
    walk = _qa_run_ended(record=False)

    assert walk.state["ended_reason"] == (
        f"stopped at red-behaviour: qa-record-refused — no record at {CHANGE_REL}/qa_record.md")
    assert _qa_launches(walk) == 1
    assert "development-design" not in walk.skills_launched


def test_behave_unavailable_halts_and_the_step_is_not_run_again():
    text = "uv run --locked behave, exit 127, uv: command not found"
    walk = _qa_run_ended(base=not_reported(text))

    assert walk.state["ended_reason"] == f"stopped at red-behaviour: behave-unavailable — {text}"
    assert _qa_launches(walk) == 1


def test_an_unfinished_qa_run_halts_as_every_other_step_does():
    walk = _qa_run_ended("failed")

    assert walk.state["ended_reason"] == "stopped at red-behaviour: the run ended failed"
    assert walk.behave.calls == []
    assert _qa_launches(walk) == 1


def test_no_later_step_asks_for_qa_files_whether_the_step_applied_or_not():
    walk = _qa_run_ended()
    _give_the_close_its_report(walk)
    for step_id in ("design", "plan", "implementation", "changelog", "code-integrity",
                    "security"):
        land(walk.files, walk.git, step_id)
        walk.advance(step_id)
    for skill in PRODUCERS:
        land(walk.files, walk.git, "audit", skill)
        walk.advance(f"audit-{skill}")
    land(walk.files, walk.git, "seal")
    walk.advance("seal")

    assert walk.state["ended"] == "sealed"
    assert "qa" not in walk.state["ended_reason"].lower().replace("sealed", "")


def test_the_developers_missing_red_commit_halt_is_unchanged():
    walk = _shape_walk(_plan(_tdd_task(2)), [_task(2)])

    assert walk.state["ended_reason"].startswith(f"{_MISSING_RED} — task 2")


# --- one retry for a missing red commit, kept across a stop (Task 14) ---------------------------

RETRY_LINE = "red-behaviour ended with no red commit — running it once more"
# A run that committed its record and nothing under the scenario folder.
RECORD_ONLY = dict(commits=[(QA_RECORD_SHA, "qa: record")], changes={QA_RECORD_SHA: [QA_RECORD_REL]})


def test_a_first_run_with_no_red_commit_runs_the_step_once_more():
    walk = _qa_run_ended(**RECORD_ONLY)

    assert _qa_launches(walk) == 2
    assert RETRY_LINE in walk.state["history"]
    assert walk.state["qa_retries"] == 1
    assert walk.state["ended"] is None


# A run that committed its record alone, the record being a no-reach record.
NO_REACH_WORLD = dict(record=qa_no_reach_record(), commits=NO_REACH_COMMITS,
                      changes=NO_REACH_CHANGES)
NO_REACH_PASS_LINE = f'red-behaviour passed — "{NO_REACH_LINE}"'


def test_a_first_run_that_commits_only_an_accepted_no_reach_record_passes_at_its_end():
    walk = _qa_run_ended(**NO_REACH_WORLD)

    assert _qa_launches(walk) == 1
    assert RETRY_LINE not in walk.state["history"]
    assert NO_REACH_PASS_LINE in walk.state["history"]
    assert walk.skills_launched == ["development-specs", "red-behaviour", "development-design"]
    assert walk.state["qa_retries"] == 0
    assert walk.state["ended"] is None


def test_a_retry_that_commits_an_accepted_no_reach_record_passes():
    walk = _qa_run_ended(**RECORD_ONLY)
    walk.git.shown[(KEY, QA_RECORD_REL)] = qa_no_reach_record()

    walk.advance("red-behaviour")

    assert _qa_launches(walk) == 2
    history = walk.state["history"]
    assert history.index(RETRY_LINE) < history.index(NO_REACH_PASS_LINE)
    assert walk.skills_launched[-1] == "development-design"
    assert walk.state["ended"] is None


def test_a_first_run_whose_no_reach_record_is_refused_halts_with_the_refusal():
    walk = _qa_run_ended(**{**NO_REACH_WORLD, "record": qa_no_reach_record(empty=("No reach:",))})

    assert walk.state["ended"] == "halted"
    assert walk.state["ended_reason"] == (
        "stopped at red-behaviour: qa-record-refused — the record's No reach: line is empty")
    assert _qa_launches(walk) == 1
    assert "development-design" not in walk.skills_launched


def test_a_first_run_with_a_no_reach_record_and_main_red_launches_dependency_repair():
    walk = _qa_repairing(**NO_REACH_WORLD)

    assert walk.processes.launched[-1] == _REPAIR_LAUNCH
    assert MAIN_RED_LINE in walk.state["history"]
    assert NO_REACH_PASS_LINE not in walk.state["history"]


def test_the_pass_line_quotes_a_dressed_no_reach_line_as_it_is_read():
    # CP-1401, CP-1408: the line is quoted as the slots are read, its emphasis removed.
    dressed = qa_no_reach_record().replace(NO_REACH_LINE, f"**{NO_REACH_LINE}**")
    walk = _qa_run_ended(**{**NO_REACH_WORLD, "record": dressed})

    assert NO_REACH_PASS_LINE in walk.state["history"]
    assert walk.skills_launched[-1] == "development-design"


def test_a_second_run_with_no_red_commit_halts_missing_qa_red():
    walk = _qa_run_ended(**RECORD_ONLY)

    walk.advance("red-behaviour")

    assert walk.state["ended_reason"] == "stopped at red-behaviour: missing-qa-red"
    assert _qa_launches(walk) == 2


def test_in_a_product_inside_the_instance_a_run_that_commits_only_its_record_counts_as_no_red():
    walk = _qa_run_ended(**RECORD_ONLY)

    assert _qa_launches(walk) == 2
    assert "development-design" not in walk.skills_launched


def test_a_run_with_a_red_commit_and_no_record_does_not_retry():
    walk = _qa_run_ended(record=False)

    assert _qa_launches(walk) == 1
    assert walk.state["ended_reason"].startswith("stopped at red-behaviour: qa-record-refused")
    assert RETRY_LINE not in walk.state["history"]
    assert walk.state["qa_retries"] == 0


def test_a_spent_retry_survives_a_stop_and_a_start():
    walk = _qa_run_ended(**RECORD_ONLY)
    walk.engine().stop(STOP_AT)
    start(walk.engine())

    assert walk.state["qa_retries"] == 1
    launches = _qa_launches(walk)
    walk.advance("red-behaviour")

    assert walk.state["ended_reason"] == "stopped at red-behaviour: missing-qa-red"
    assert _qa_launches(walk) == launches


def test_a_walk_halted_missing_qa_red_and_started_again_gets_its_retry():
    walk = _qa_run_ended(**RECORD_ONLY)
    walk.advance("red-behaviour")
    assert walk.state["ended"] == "halted"

    start(walk.engine())

    assert walk.state["qa_retries"] == 0
    assert walk.state["ended"] is None
    walk.advance("red-behaviour")
    assert RETRY_LINE in walk.state["history"]


@pytest.mark.parametrize("ended, key", [("sealed", KEY), ("halted", KEY),
                                        ("stopped", "2026-09-16_another-change")])
def test_a_walk_sealed_or_halted_hands_no_count_on_and_a_stopped_walk_on_another_key_hands_none(
        ended, key):
    walk = _walk_past_specs(BEHAVE_CARD)
    previous = walk.state
    previous.update(ended=ended, key=key, qa_retries=1, pending={})
    walk.files.write_text(STATE, json.dumps(previous))

    start(walk.engine())

    assert walk.state["qa_retries"] == 0


def test_the_previous_state_is_read_before_the_new_one_is_saved():
    walk = _walk_past_specs(BEHAVE_CARD)
    previous = walk.state
    previous.update(ended="stopped", qa_retries=1, pending={})
    walk.files.write_text(STATE, json.dumps(previous))

    start(walk.engine())

    assert walk.state["qa_retries"] == 1


# --- main gone red: the repair answers for QA (Task 15) -----------------------------------------

MAIN_RED_LINE = "red-behaviour found main red — launching dependency-repair"
MAIN_FAILS = reported((KEPT_ONE, "failed"))
MAIN_RED = f"{KEPT_ONE}: failed"


def _qa_repairing(**world) -> Walk:
    """QA's run has ended over a world whose scenarios fail on `main`, so the repair is out."""
    return _qa_run_ended(**{"base": MAIN_FAILS, **world})


def _main_mends(walk: Walk) -> None:
    """The repair has fixed `main`: the base run now passes, and the repair's report says so."""
    walk.behave.table[(QA_BASE_SHA, QA_RED_SHA)] = (
        reported((KEPT_ONE, "passed")),
        reported((NEW_ONE, "failed"), (NEW_TWO, "failed"), (KEPT_ONE, "passed")))
    walk.files.write_text(_NEW_REPORT, "Repair: merged\n")


@pytest.mark.parametrize("with_red_commit", [True, False])
def test_a_scenario_main_holds_failing_launches_dependency_repair(with_red_commit):
    world = {} if with_red_commit else {"commits": [], "record": False}

    walk = _qa_repairing(**world)

    assert walk.processes.launched[-1] == _REPAIR_LAUNCH
    assert MAIN_RED_LINE in walk.state["history"]
    assert walk.state["pending"]["repair"]["step"] == "repair"
    assert (walk.state["repair_step"], walk.state["qa_main_red"]) == ("red-behaviour", MAIN_RED)
    assert walk.state["repairs"] == 1
    assert walk.state["ended"] is None


def test_a_failing_kept_scenario_goes_to_the_repair_never_to_a_refusal():
    walk = _qa_run_ended(red=reported((NEW_ONE, "failed"), (KEPT_ONE, "failed")))

    assert walk.processes.launched[-1] == _REPAIR_LAUNCH
    assert walk.state["qa_main_red"] == MAIN_RED
    assert "qa-red-refused" not in " ".join(walk.state["history"])


def test_main_gone_red_after_qas_red_goes_to_the_repair():
    walk = _qa_run_ended(**RECORD_ONLY)
    assert _qa_launches(walk) == 2
    qa = QaWorld(base=MAIN_FAILS)
    walk.git.repos.update(qa.git.repos)
    walk.git.bodies.update(qa.git.bodies)
    walk.git.changes.update(qa.git.changes)
    walk.behave.table.update(qa.behave.table)

    walk.advance("red-behaviour")

    assert walk.processes.launched[-1] == _REPAIR_LAUNCH
    assert walk.state["qa_main_red"] == MAIN_RED


def test_a_merged_repair_over_no_red_commit_settles_the_verdict_and_spends_qas_one_retry():
    # The merged repair launches no QA run of its own; the verdict it asks again is settled as at
    # the end of QA's step, where a missing red commit gets the step's one retry.
    walk = _qa_repairing(commits=[], record=False)
    walk.behave.table[(QA_BASE_SHA, None)] = (reported((KEPT_ONE, "passed")), None)
    walk.files.write_text(_NEW_REPORT, "Repair: merged\n")

    walk.advance("repair")

    assert "repair merged — asking red-behaviour's verdict again" in walk.state["history"]
    assert RETRY_LINE in walk.state["history"]
    assert (_qa_launches(walk), walk.state["qa_retries"]) == (2, 1)
    assert walk.state["ended"] is None


def test_a_second_main_red_after_the_repair_halts_qa_main_red():
    walk = _qa_repairing()
    walk.files.write_text(_NEW_REPORT, "Repair: merged\n")

    walk.advance("repair")

    assert walk.state["ended_reason"] == f"stopped at red-behaviour: qa-main-red — {MAIN_RED}"
    assert walk.skills_launched.count("dependency-repair") == 1


def test_no_new_report_halts_qa_main_red_with_the_scenarios():
    walk = _qa_repairing()

    walk.advance("repair")

    assert walk.state["ended_reason"] == f"stopped at red-behaviour: qa-main-red — {MAIN_RED}"


def test_an_unfinished_repair_halts_qa_main_red_with_the_scenarios():
    walk = _qa_repairing()

    walk.advance("repair", "failed")

    assert walk.state["ended_reason"] == f"stopped at red-behaviour: qa-main-red — {MAIN_RED}"


def test_a_repair_that_declares_failed_halts_qa_main_red_naming_word_and_report():
    walk = _qa_repairing()
    walk.files.write_text(_NEW_REPORT, "Repair: failed\n")

    walk.advance("repair")

    assert walk.state["ended_reason"] == (
        f"stopped at red-behaviour: qa-main-red — dependency-repair failed: {_NEW_REPORT}")


def test_a_refused_advance_halts_qa_main_red():
    walk = _qa_repairing()
    _main_mends(walk)
    walk.processes.codes = [1]

    walk.advance("repair")

    assert walk.state["ended_reason"] == (
        "stopped at red-behaviour: qa-main-red — main's advance refused after "
        "dependency-repair merged (exit 1)")
    assert "development-design" not in walk.skills_launched


def test_a_product_whose_nfdr_is_not_on_main_halts_without_a_repair():
    walk = _walk_past_specs(BEHAVE_CARD)
    walk.files.files.pop(os.path.normpath(NFDR_PATH))
    qa = QaWorld(base=MAIN_FAILS)
    for name in ("repos", "merge_bases", "shown", "bodies", "changes"):
        getattr(walk.git, name).update(getattr(qa.git, name))
    walk.behave.table.update(qa.behave.table)

    walk.advance("red-behaviour")

    assert walk.state["ended_reason"] == f"stopped at red-behaviour: qa-main-red — {MAIN_RED}"
    assert "dependency-repair" not in walk.skills_launched


def test_qas_repair_notice_names_its_step_as_its_history_line_does():
    walk = _qa_repairing()

    assert any(message.endswith(f" — {MAIN_RED_LINE}") for message in walk.notifier.messages)


# --- a start judges a landed QA step again (Task 16) --------------------------------------------


def _landed_qa(*, card: str = BEHAVE_CARD, committed: bool = True, design: bool = False,
               **world) -> tuple[dict, FakeGit, FakeBehave]:
    """The disk and git of a change whose specs have landed, whose card, spec and NFDR make QA's
    step apply, and whose QA record is (or is not) committed on the branch."""
    files, git = _through("spec-fold")
    files.update({CARD_PATH: card, NFDR_PATH: WAY_IN_NFDR,
                  f"{BRANCH_CHANGE}/change_spec.md": QA_CHANGING_SPEC})
    _commit_a_review_that_found_none(files, git)
    if design:
        files[f"{BRANCH_CHANGE}/change_design.md"] = NO_TEXT_DESIGN
    if committed:
        git.paths.setdefault(KEY, set()).add(QA_RECORD_REL)
    qa = QaWorld(**world)
    for name in ("repos", "merge_bases", "shown", "bodies", "changes", "statuses"):
        getattr(git, name).update(getattr(qa.git, name))
    return files, git, qa.behave


def _start_over(files: dict, git: FakeGit, behave: FakeBehave):
    processes = FakeProcesses()
    start(build(FakeFiles(files), git=git, processes=processes, behave=behave))
    return processes


def test_a_start_over_a_landed_accepted_record_enters_at_design():
    files, git, behave = _landed_qa()

    processes = _start_over(files, git, behave)

    assert processes.launched == [[SKILL_LAUNCHER, "development-design", PROJECT, KEY]]
    assert len(behave.calls) == 1


def test_a_start_over_a_landed_refused_record_enters_at_red_behaviour():
    files, git, behave = _landed_qa(red=reported((NEW_ONE, "passed"), (KEPT_ONE, "passed")))

    processes = _start_over(files, git, behave)

    assert processes.launched == [[SKILL_LAUNCHER, "red-behaviour", PROJECT, KEY]]
    assert len(behave.calls) == 1


def test_a_start_over_a_landed_no_reach_record_enters_at_design_and_describe_names_it():
    files, git, behave = _landed_qa(record=qa_no_reach_record(), commits=NO_REACH_COMMITS,
                                    changes=NO_REACH_CHANGES)

    planned = describe(build(FakeFiles(dict(files)), git=git, behave=behave))
    processes = _start_over(files, git, behave)

    assert planned.entry == "design"
    assert processes.launched == [[SKILL_LAUNCHER, "development-design", PROJECT, KEY]]


def test_a_start_over_an_unavailable_behave_refuses_naming_it():
    text = "uv run --locked behave, exit 127, uv: command not found"
    files, git, behave = _landed_qa(base=not_reported(text))

    with pytest.raises(cd.ChainRefused) as refused:
        _start_over(files, git, behave)

    assert str(refused.value) == f"stopped at red-behaviour: behave-unavailable — {text}"


def test_a_start_asks_no_verdict_when_the_step_does_not_apply():
    files, git, behave = _landed_qa(card=NONE_CARD)

    processes = _start_over(files, git, behave)

    assert processes.launched == [[SKILL_LAUNCHER, "development-design", PROJECT, KEY]]
    assert behave.calls == []


def test_a_start_asks_no_verdict_when_the_record_is_not_committed():
    files, git, behave = _landed_qa(committed=False)

    processes = _start_over(files, git, behave)

    assert processes.launched == [[SKILL_LAUNCHER, "red-behaviour", PROJECT, KEY]]
    assert behave.calls == []


def test_a_change_with_its_design_on_the_branch_and_no_record_asks_no_verdict():
    files, git, behave = _landed_qa(committed=False, design=True)

    processes = _start_over(files, git, behave)

    assert processes.launched == [[SKILL_LAUNCHER, "development-plan", PROJECT, KEY]]
    assert behave.calls == []


def test_describe_over_a_landed_record_writes_and_sends_nothing():
    files, git, behave = _landed_qa()
    disk = FakeFiles(files)
    before = dict(disk.files)
    processes, notifier = FakeProcesses(), FakeNotifier()

    plan = describe(build(disk, git=git, processes=processes, notifier=notifier, behave=behave))

    assert plan.entry == "design"
    assert disk.files == before
    assert processes.calls == [] and notifier.messages == []
    assert len(behave.calls) == 1


# --- the two commands QA's run asks: `--qa-applies` and `--check-qa-red` -----------------------


def _qa_command_world(*, card_line: str = "**Behave:** behave", spec: str = QA_CHANGING_SPEC,
                      **world) -> "QaWorld":
    """A `QaWorld` whose instance holds the card on `main`, the change's worktree and its spec, as
    the commands read them."""
    qa = QaWorld(**world)
    qa.files.write_text(CARD, _card(f"**Product path:** {QA_REPO}", card_line))
    qa.files.write_text(f"{BRANCH_CHANGE}/change_spec.md", spec)
    return qa


def _qa_args(**given) -> argparse.Namespace:
    values = {"qa_applies": None, "check_qa_red": None, "qa_ask_place": None, "draft": False,
              "instance_root": INSTANCE, "project": PROJECT}
    values.update(given)
    return argparse.Namespace(**values)


def _ask_qa_applies(qa: "QaWorld", **given) -> tuple[int, str, str]:
    out, err = io.StringIO(), io.StringIO()
    status = cd.qa_applies(_qa_args(qa_applies=KEY, **given), files=qa.files, git=qa.git,
                           places=lambda change: qa_places(), out=out, err=err)
    return status, out.getvalue(), err.getvalue()


def _ask_check_qa_red(qa: "QaWorld", places=None, **given) -> tuple[int, str, str]:
    out, err = io.StringIO(), io.StringIO()
    status = cd.check_qa_red(_qa_args(check_qa_red=KEY, **given), files=qa.files, git=qa.git,
                             behave=qa.behave, places=places or (lambda change: qa_places()),
                             environ=QA_ENVIRON, out=out, err=err)
    return status, out.getvalue(), err.getvalue()


def test_qa_applies_on_a_none_card_exits_1_naming_the_cards_line_and_writes_nothing():
    line = "**Behave:** none — a CLI with no user scenarios"
    qa = _qa_command_world(card_line=line)
    before = dict(qa.files.files)

    status, out, _ = _ask_qa_applies(qa)

    assert (status, out) == (1, f"red-behaviour does not apply — {line}\n")
    assert qa.files.files == before
    assert qa.behave.calls == []


def test_qa_applies_on_a_preserving_spec_exits_1_naming_the_specs_line():
    qa = _qa_command_world(spec="# Change Spec\n\n**Behaviour:** preserving\n")

    status, out, _ = _ask_qa_applies(qa)

    assert (status, out) == (1, "red-behaviour does not apply — **Behaviour:** preserving\n")


def test_qa_applies_on_behave_and_changing_exits_0():
    status, out, _ = _ask_qa_applies(_qa_command_world())

    assert (status, out) == (0, f"red-behaviour applies — {QA_APPLIES_READ}\n")


def test_check_qa_red_prints_accepted_the_base_and_one_scenario_line_each():
    qa = _qa_command_world()

    status, out, _ = _ask_check_qa_red(qa)

    assert status == 0
    assert out.splitlines() == [
        "qa red: accepted", f"Base commit: {QA_BASE_SHA}",
        f"Scenario: {NEW_ONE} — failed", f"Scenario: {NEW_TWO} — failed",
        f"Scenario: {KEPT_ONE} — passed"]


def test_check_qa_red_prints_the_refusal_on_line_one_and_exits_1():
    qa = _qa_command_world(red=reported((NEW_ONE, "passed"), (KEPT_ONE, "passed")))

    status, out, _ = _ask_check_qa_red(qa)

    assert status == 1
    lines = out.splitlines()
    assert lines[0] == f"qa-red-refused — {NEW_ONE} passes before the change"
    assert lines[1] == f"Base commit: {QA_BASE_SHA}"
    assert lines[2:] == [f"Scenario: {NEW_ONE} — passed", f"Scenario: {KEPT_ONE} — passed"]


def test_check_qa_red_draft_reads_the_working_tree():
    qa = _qa_command_world(record=False, draft_record=qa_record(red="", base=""))

    status, out, _ = _ask_check_qa_red(qa, draft=True)

    assert (status, out.splitlines()[0]) == (0, "qa red: accepted")
    assert qa.behave.calls == [(QA_BASE_SHA, "tree")]


def test_check_qa_red_prints_no_reach_on_line_one_and_exits_0_for_a_draft():
    qa = _qa_command_world(record=False,
                           draft_record=qa_no_reach_record(omit=("Base commit:",)))

    status, out, _ = _ask_check_qa_red(qa, draft=True)

    assert status == 0
    lines = out.splitlines()
    assert lines[:2] == [f'qa red: no reach — "{NO_REACH_LINE}"', f"Base commit: {QA_BASE_SHA}"]
    assert lines[2:] == [f"Scenario: {location} — {status}"
                         for location, status in qa.behave.table[(QA_BASE_SHA, "tree")][1].outcomes]


def test_check_qa_red_prints_no_reach_for_a_committed_record():
    qa = _qa_command_world(record=qa_no_reach_record(), commits=NO_REACH_COMMITS,
                           changes=NO_REACH_CHANGES)

    status, out, _ = _ask_check_qa_red(qa)

    assert status == 0
    assert out.splitlines() == [f'qa red: no reach — "{NO_REACH_LINE}"',
                                f"Base commit: {QA_BASE_SHA}"]


def test_check_qa_red_prints_a_no_reach_refusal_on_line_one_and_exits_1():
    qa = _qa_command_world(record=qa_no_reach_record(empty=("No reach:",)),
                           commits=NO_REACH_COMMITS, changes=NO_REACH_CHANGES)

    status, out, _ = _ask_check_qa_red(qa)

    assert status == 1
    assert out.splitlines()[0] == "qa-record-refused — the record's No reach: line is empty"


def test_check_qa_red_writes_nothing():
    qa = _qa_command_world()
    before = dict(qa.files.files)

    _ask_check_qa_red(qa)

    assert qa.files.files == before


def _raising_places(change):
    raise cd.development_path.ToolError("missing-product-path", "project.md has no Product path")


@pytest.mark.parametrize("ask", [_ask_qa_applies, _ask_check_qa_red])
@pytest.mark.parametrize("given, said", [
    ({"instance_root": None}, "--instance-root"),
    ({"project": None}, "--project"),
    ({"instance_root": "/not-the-main-checkout"}, "no change worktree"),
])
def test_a_command_missing_a_flag_or_a_worktree_exits_2_with_a_chain_development_message(
        ask, given, said):
    status, out, err = ask(_qa_command_world(), **given)

    assert (status, out) == (2, "")
    assert err.startswith("chain_development: ") and said in err


@pytest.mark.parametrize("ask", [_ask_qa_applies, _ask_check_qa_red])
def test_a_path_tool_error_exits_2_naming_it(ask):
    qa = _qa_command_world()
    out, err = io.StringIO(), io.StringIO()
    if ask is _ask_qa_applies:
        status = cd.qa_applies(_qa_args(qa_applies=KEY), files=qa.files, git=qa.git,
                               places=_raising_places, out=out, err=err)
    else:
        status = cd.check_qa_red(_qa_args(check_qa_red=KEY), files=qa.files, git=qa.git,
                                 behave=qa.behave, places=_raising_places, environ=QA_ENVIRON,
                                 out=out, err=err)

    assert (status, out.getvalue()) == (2, "")
    assert err.getvalue() == ("chain_development: missing-product-path — "
                              "project.md has no Product path\n")


@pytest.mark.parametrize("flags", [
    ["--start", "/s"], ["--advance", "/s", "run", "ok"], ["--describe", "/s"], ["--stop", "/s"],
    ["--list-open-changes"], ["--check-commit-shape", KEY], ["--check-qa-red", KEY],
    ["--qa-ask-place", KEY]])
def test_main_refuses_combining_qa_applies_with_another_mode(flags):
    assert cd.main(["--qa-applies", KEY, *flags]) == 2


@pytest.mark.parametrize("flags", [
    ["--start", "/s"], ["--advance", "/s", "run", "ok"], ["--describe", "/s"], ["--stop", "/s"],
    ["--list-open-changes"], ["--check-commit-shape", KEY], ["--qa-applies", KEY],
    ["--qa-ask-place", KEY]])
def test_main_refuses_combining_check_qa_red_with_another_mode(flags):
    assert cd.main(["--check-qa-red", KEY, *flags]) == 2


def test_main_names_the_commands_among_the_modes_it_wants(capsys):
    assert cd.main([]) == 2
    err = capsys.readouterr().err
    assert err == ("chain_development: one of --start, --advance, --describe, --stop, "
                   "--list-open-changes, --check-commit-shape, --qa-applies, --check-qa-red, "
                   "--qa-ask-place or --architect-ask-place is required\n")
    assert cd.main(["--start", "/s", "--qa-ask-place", KEY]) == 2
    assert capsys.readouterr().err == (
        "chain_development: --start, --advance, --describe, --stop, --list-open-changes, "
        "--check-commit-shape, --qa-applies, --check-qa-red, --qa-ask-place and "
        "--architect-ask-place are mutually exclusive\n")


# --- the command that prints where an ask goes: `--qa-ask-place` --------------------------------


def _ask_qa_ask_place(qa: "QaWorld", **given) -> tuple[int, str, str]:
    out, err = io.StringIO(), io.StringIO()
    status = cd.qa_ask_place(_qa_args(qa_ask_place=KEY, **given), files=qa.files, out=out, err=err)
    return status, out.getvalue(), err.getvalue()


def test_qa_ask_place_prints_the_change_folders_ask_file_and_exits_zero():
    qa = _qa_command_world()
    before = dict(qa.files.files)

    status, out, err = _ask_qa_ask_place(qa)

    assert (status, err) == (0, "")
    assert out == f"{layout().qa_ask}\n"
    assert out.startswith(BRANCH_CHANGE)
    assert qa.files.files == before


@pytest.mark.parametrize("given, said", [
    ({"instance_root": None}, "--qa-ask-place requires --instance-root"),
    ({"project": None}, "--qa-ask-place requires --project"),
    ({"instance_root": None, "project": None},
     "--qa-ask-place requires --instance-root, --project"),
    ({"instance_root": "/not-the-main-checkout"}, "no change worktree /not-the-main-checkout/"),
])
def test_qa_ask_place_refuses_a_missing_flag_or_worktree(given, said):
    status, out, err = _ask_qa_ask_place(_qa_command_world(), **given)

    assert (status, out) == (2, "")
    assert err.startswith(f"chain_development: {said}") and err.endswith("\n")


_EVERY_OTHER_MODE = [["--start", "/s"], ["--advance", "/s", "run", "ok"], ["--describe", "/s"],
                     ["--stop", "/s"], ["--list-open-changes"], ["--check-commit-shape", KEY],
                     ["--qa-applies", KEY], ["--check-qa-red", KEY]]


@pytest.mark.parametrize("flags", _EVERY_OTHER_MODE)
def test_main_refuses_combining_qa_ask_place_with_another_mode(flags):
    assert cd.main(["--qa-ask-place", KEY, *flags]) == 2


def test_the_qa_ask_place_help_says_what_it_prints_and_that_the_ask_is_left_uncommitted(capsys):
    with pytest.raises(SystemExit):
        cd.main(["--help"])

    assert ("the place in change KEY's folder, in its change worktree, where a run of "
            "implementation or design leaves an ask of QA's step: the reason, in plain text, "
            "left uncommitted; prints that path and exits 0; needs --instance-root (the main "
            "checkout) and --project, and writes, launches and sends nothing"
            ) in " ".join(capsys.readouterr().out.split())


# --- the command that prints where an ask of the architect goes: `--architect-ask-place` --------


def _ask_architect_ask_place(qa: "QaWorld", **given) -> tuple[int, str, str]:
    out, err = io.StringIO(), io.StringIO()
    status = cd.architect_ask_place(_qa_args(architect_ask_place=KEY, **given), files=qa.files,
                                    out=out, err=err)
    return status, out.getvalue(), err.getvalue()


def test_architect_ask_place_prints_the_path_and_exits_zero():
    qa = _qa_command_world()
    before = dict(qa.files.files)

    status, out, err = _ask_architect_ask_place(qa)

    assert (status, err) == (0, "")
    assert out == f"{layout().architect_ask}\n"
    assert layout().architect_ask == os.path.join(layout().branch_change_folder,
                                                  "architect_ask.md")
    assert qa.files.files == before


@pytest.mark.parametrize("given, said", [
    ({"instance_root": None}, "--architect-ask-place requires --instance-root"),
    ({"project": None}, "--architect-ask-place requires --project"),
    ({"instance_root": None, "project": None},
     "--architect-ask-place requires --instance-root, --project"),
    ({"instance_root": "/not-the-main-checkout"}, "no change worktree /not-the-main-checkout/"),
])
def test_architect_ask_place_refuses_as_qa_ask_place_refuses(given, said):
    qa = _qa_command_world()
    architect = _ask_architect_ask_place(qa, **given)
    ask_qa = _ask_qa_ask_place(qa, **given)

    status, out, err = architect
    assert (status, out) == (2, "")
    assert err.startswith(f"chain_development: {said}") and err.endswith("\n")
    assert (ask_qa[0], ask_qa[1]) == (status, out)
    assert ask_qa[2].replace("--qa-ask-place", "--architect-ask-place") == err


@pytest.mark.parametrize("flags", [*_EVERY_OTHER_MODE, ["--qa-ask-place", KEY]])
def test_architect_ask_place_is_mutually_exclusive_with_the_other_place_flags(flags, capsys):
    assert cd.main(["--architect-ask-place", KEY, *flags]) == 2
    assert capsys.readouterr().err == (
        "chain_development: --start, --advance, --describe, --stop, --list-open-changes, "
        "--check-commit-shape, --qa-applies, --check-qa-red, --qa-ask-place and "
        "--architect-ask-place are mutually exclusive\n")


def test_main_names_architect_ask_place_among_the_modes_it_wants(capsys):
    assert cd.main([]) == 2
    assert capsys.readouterr().err == (
        "chain_development: one of --start, --advance, --describe, --stop, "
        "--list-open-changes, --check-commit-shape, --qa-applies, --check-qa-red, "
        "--qa-ask-place or --architect-ask-place is required\n")


def test_the_architect_ask_place_help_says_what_it_prints_and_that_the_ask_is_left_uncommitted(
        capsys, monkeypatch):
    # A wrapped help would split `code-integrity` at its hyphen.
    monkeypatch.setenv("COLUMNS", "1000")
    with pytest.raises(SystemExit):
        cd.main(["--help"])

    assert ("the place in change KEY's folder, in its change worktree, where a run of "
            "implementation or code-integrity leaves an ask of the architect, for an import "
            "cycle between parts: the reason, in plain text, left uncommitted; prints that path "
            "and exits 0; needs --instance-root (the main checkout) and --project, and writes, "
            "launches and sends nothing") in " ".join(capsys.readouterr().out.split())


def _architect_record_path(key: str = KEY) -> str:
    return f"{LOGS}/chain-architect-{PROJECT}-{key}.json"


def test_architect_record_is_stored_beside_the_qa_record():
    from kensai.domain.architect_ask import ArchitectAsks

    files = FakeFiles({layout().architect_ask: "a cycle\n"})
    store = cd.ArchitectAskStore(files, LOGS)
    asks = ArchitectAsks(
        answered=[{"step": "implementation", "reason": "a cycle", "answer": "accepted"}],
        open={"asker": "implementation", "phase": "design", "since": "abc",
              "publishes_text": "no", "needs_a_plan": "yes"})

    store.save(PROJECT, KEY, asks)
    kept = store.keep(PROJECT, KEY, 1, layout().architect_ask)

    assert store.path(PROJECT, KEY) == _architect_record_path()
    assert os.path.dirname(store.path(PROJECT, KEY)) == os.path.dirname(_the_record_path())
    assert store.load(PROJECT, KEY) == asks
    assert kept == f"{LOGS}/chain-architect-{PROJECT}-{KEY}.ask-1.md"
    assert files.read_text(kept) == "a cycle\n" and files.read_text(layout().architect_ask) is None
    assert _asks_store(files).load(PROJECT, KEY) == cd.QaAsks()


def test_an_absent_architect_record_loads_empty_and_unreadable_one_too():
    from kensai.domain.architect_ask import ArchitectAsks

    assert cd.ArchitectAskStore(FakeFiles(), LOGS).load(PROJECT, KEY) == ArchitectAsks()
    broken = FakeFiles({_architect_record_path(): "{not json"})
    assert cd.ArchitectAskStore(broken, LOGS).load(PROJECT, KEY) == ArchitectAsks()


def test_the_architect_record_is_named_so_the_walk_board_does_not_read_it_as_a_walk():
    import fnmatch

    import chain_board

    store = cd.ArchitectAskStore(FakeFiles(), LOGS)
    names = [os.path.basename(store.path(PROJECT, KEY)),
             f"chain-architect-{PROJECT}-{KEY}.ask-1.md"]

    assert not [name for name in names if fnmatch.fnmatch(name, chain_board.STATE_FILE_PATTERN)]


def test_qa_record_path_is_unchanged_by_the_generalized_store():
    files = FakeFiles({layout().qa_ask: "why\n"})
    store = _asks_store(files)

    store.save(PROJECT, KEY, cd.QaAsks(runs=1))
    kept = store.keep(PROJECT, KEY, 3, layout().qa_ask)

    assert store.path(PROJECT, KEY) == f"{LOGS}/chain-qa-{PROJECT}-{KEY}.json"
    assert files.read_text(f"{LOGS}/chain-qa-{PROJECT}-{KEY}.json") is not None
    assert kept == f"{LOGS}/chain-qa-{PROJECT}-{KEY}.ask-3.md"


def test_build_chain_places_the_architect_record_beside_the_state_file(tmp_path):
    state = tmp_path / "logs" / "chain-x-state.json"

    chain = cd.build_chain(str(state), notifier_command="", engine_path=ENGINE)

    assert chain.architect_asks.path(PROJECT, KEY) == str(
        tmp_path / "logs" / f"chain-architect-{PROJECT}-{KEY}.json")


# --- the walk holds across a pause, a resume and a re-run (Task 18) -----------------------------

UNINTERRUPTED = "uninterrupted"
PAUSED_WHILE_QA_RUNS = "stopped while QA's run is pending, then started"
PAUSED_AFTER_QA = "stopped after QA's step ended, then started"
QA_RE_RUN = "QA's step run again over its own earlier output"
THE_FOUR_WAYS = [UNINTERRUPTED, PAUSED_WHILE_QA_RUNS, PAUSED_AFTER_QA, QA_RE_RUN]
REFUSED_EARLIER = reported((NEW_ONE, "passed"), (KEPT_ONE, "passed"))


def _outcome(walk: Walk) -> tuple:
    """How the walk stands: whether and why it ended, and the skill it launched last."""
    return walk.state["ended"], walk.state["ended_reason"], walk.skills_launched[-1]


def _stop_and_start(walk: Walk, *, record_committed: bool = False) -> None:
    """The only resume the engine has: end the walk, then start it again from what is on disk."""
    walk.engine().stop(STOP_AT)
    if record_committed:
        walk.git.paths.setdefault(KEY, set()).add(QA_RECORD_REL)
    start(walk.engine())


def _re_run_over(walk: Walk, earlier: "QaWorld", later: "QaWorld") -> None:
    """QA's step ran once and left `earlier` behind, committed; a start enters at QA again and the
    new run leaves `later`, which is what the verdict then judges."""
    _install_qa_world(walk, earlier)
    _stop_and_start(walk, record_committed=True)
    _install_qa_world(walk, later)


def _accepted_walk(way: str) -> Walk:
    if way == UNINTERRUPTED:
        return _qa_run_ended()
    walk = _walk_past_specs(BEHAVE_CARD)
    _install_qa_world(walk, QaWorld())
    if way == PAUSED_WHILE_QA_RUNS:
        _stop_and_start(walk)
        walk.advance("red-behaviour")
    elif way == PAUSED_AFTER_QA:
        walk.advance("red-behaviour")
        _stop_and_start(walk, record_committed=True)
    else:
        _re_run_over(walk, QaWorld(red=REFUSED_EARLIER), QaWorld())
        walk.advance("red-behaviour")
    return walk


def _retry_walk(way: str) -> Walk:
    walk = _walk_past_specs(BEHAVE_CARD)
    _install_qa_world(walk, QaWorld(**RECORD_ONLY))
    if way == PAUSED_WHILE_QA_RUNS:
        _stop_and_start(walk)
    walk.advance("red-behaviour")
    if way == PAUSED_AFTER_QA:
        _stop_and_start(walk)
    if way == QA_RE_RUN:
        walk.advance("red-behaviour")
        start(walk.engine())
        walk.advance("red-behaviour")
    walk.advance("red-behaviour")
    return walk


def _main_red_walk(way: str) -> Walk:
    walk = _walk_past_specs(BEHAVE_CARD)
    _install_qa_world(walk, QaWorld(base=MAIN_FAILS))
    if way == PAUSED_WHILE_QA_RUNS:
        _stop_and_start(walk)
    walk.advance("red-behaviour")
    if way == QA_RE_RUN:
        walk.advance("repair")
        _main_mends(walk)
        start(walk.engine())
        walk.advance("red-behaviour")
        return walk
    _main_mends(walk)
    walk.advance("repair")
    if way == PAUSED_AFTER_QA:
        _stop_and_start(walk, record_committed=True)
    return walk


NO_WAY_IN_WAYS = [UNINTERRUPTED, "stopped before QA's step, then started",
                  "stopped after the halt, then started", "started again after the halt"]


def _no_way_in_walk(way: str) -> Walk:
    nfdr = "## 9\n\nNo Behave line here.\n"
    if way == NO_WAY_IN_WAYS[1]:
        walk = Walk()
        walk.files.write_text(CARD_PATH, BEHAVE_CARD)
        walk.files.write_text(NFDR_PATH, nfdr)
        walk.engine().stop(STOP_AT)
        land(walk.files, walk.git, "specs")
        walk.files.write_text(f"{BRANCH_CHANGE}/change_spec.md", QA_CHANGING_SPEC)
        _commit_a_review_that_found_none(walk.files, walk.git)
        start(walk.engine())
        return walk
    walk = _walk_past_specs(BEHAVE_CARD, nfdr=nfdr)
    if way == NO_WAY_IN_WAYS[2]:
        walk.engine().stop(STOP_AT)
    if way != UNINTERRUPTED:
        start(walk.engine())
    return walk


def test_the_accepted_walk_gives_one_outcome_uninterrupted_paused_resumed_and_re_run():
    outcomes = {way: _outcome(_accepted_walk(way)) for way in THE_FOUR_WAYS}

    assert outcomes[UNINTERRUPTED] == (None, "", "development-design")
    assert set(outcomes.values()) == {outcomes[UNINTERRUPTED]}


def test_the_retry_walk_gives_one_outcome_across_the_same_four():
    walks = {way: _retry_walk(way) for way in THE_FOUR_WAYS}

    assert _outcome(walks[UNINTERRUPTED]) == (
        "halted", "stopped at red-behaviour: missing-qa-red", "red-behaviour")
    assert {_outcome(walk) for walk in walks.values()} == {_outcome(walks[UNINTERRUPTED])}
    # A spent retry is not granted again, in any of the four: each walk ended holding the one.
    assert {walk.state["qa_retries"] for walk in walks.values()} == {1}


def test_the_main_red_then_merged_walk_gives_one_outcome_across_the_same_four():
    outcomes = {way: _outcome(_main_red_walk(way)) for way in THE_FOUR_WAYS}

    assert outcomes[UNINTERRUPTED] == (None, "", "development-design")
    assert set(outcomes.values()) == {outcomes[UNINTERRUPTED]}


def test_the_no_way_in_halt_gives_one_outcome_across_the_same_four():
    walks = {way: _no_way_in_walk(way) for way in NO_WAY_IN_WAYS}

    assert _outcome(walks[UNINTERRUPTED])[:2] == (
        "halted", "stopped at red-behaviour: no-way-in — docs/nfdr.md has no **Behave:** line "
                  f"— {NO_WAY_IN_ADVICE}")
    assert {_outcome(walk) for walk in walks.values()} == {_outcome(walks[UNINTERRUPTED])}
    assert all(walk.behave.calls == [] and _qa_launches(walk) == 0 for walk in walks.values())


def test_a_re_run_over_earlier_qa_commits_and_record_is_never_refused_for_them():
    walk = _walk_past_specs(BEHAVE_CARD)
    _install_qa_world(walk, QaWorld(red=REFUSED_EARLIER))
    _stop_and_start(walk, record_committed=True)

    assert walk.state["ended"] is None
    assert walk.skills_launched[-1] == "red-behaviour"

    _install_qa_world(walk, QaWorld())
    walk.advance("red-behaviour")

    assert walk.state["ended"] is None
    assert "red-behaviour landed" in walk.state["history"]
    assert walk.skills_launched[-1] == "development-design"
    assert not [line for line in walk.state["history"] if "refused" in line]


# --- an ask of QA's step: its place, its reason and the per-change record -----------------------


def _asks_store(files: FakeFiles | None = None) -> "cd.QaAskStore":
    return cd.QaAskStore(files or FakeFiles(), LOGS)


def _the_record_path(key: str = KEY) -> str:
    return f"{LOGS}/chain-qa-{PROJECT}-{key}.json"


def test_the_ask_lives_in_the_change_folder_of_the_change_worktree():
    assert layout().qa_ask == os.path.join(layout().branch_change_folder, "qa_ask.md")
    assert layout("2026-01-01_other").qa_ask != layout().qa_ask


def test_an_asks_reason_is_its_text_with_whitespace_collapsed():
    reason = cd.ask_reason("  scenario 2 needs\n    a login   step \n")

    assert reason == "scenario 2 needs a login step"
    assert cd.ask_reason("") == ""
    assert cd.ask_reason("   ") == ""
    assert cd.ask_reason("\n\n\n") == ""


def test_an_absent_record_loads_empty():
    asks = _asks_store().load(PROJECT, KEY)

    assert (asks.runs, asks.answered, asks.open) == (0, [], None)


def test_an_unreadable_record_loads_empty():
    files = FakeFiles({_the_record_path(): "{not json"})

    asks = _asks_store(files).load(PROJECT, KEY)

    assert (asks.runs, asks.answered, asks.open) == (0, [], None)


@pytest.mark.parametrize("phase", [cd.QaAskPhase.RE_RUN, cd.QaAskPhase.RETURN])
def test_a_saved_record_round_trips_runs_answers_and_the_open_ask(phase):
    store = _asks_store()
    asks = cd.QaAsks(
        runs=3,
        answered=[{"step": "implementation", "reason": "a", "answer": "accepted"},
                  {"step": "design", "reason": "", "answer": "turned down: no reason given"}],
        open={"asker": "implementation", "since": "abc123", "phase": phase})

    store.save(PROJECT, KEY, asks)

    loaded = store.load(PROJECT, KEY)
    assert loaded == asks
    assert loaded.open["phase"] == phase.value


def test_a_key_the_record_does_not_know_is_ignored_on_load():
    files = FakeFiles({_the_record_path(): json.dumps({"runs": 2, "later": "field"})})

    assert _asks_store(files).load(PROJECT, KEY).runs == 2


def test_a_record_is_written_whole_over_the_real_path():
    files = FakeFiles()
    replaced = []
    original = files.replace
    files.replace = lambda source, destination: (replaced.append((source, destination)),
                                                 original(source, destination))

    _asks_store(files).save(PROJECT, KEY, cd.QaAsks(runs=1))

    assert replaced == [(f"{_the_record_path()}.tmp", _the_record_path())]
    assert not [path for path in files.files if path.endswith(".tmp")]


def test_accepted_reads_only_accepted_answers():
    asks = cd.QaAsks(answered=[
        {"step": "design", "reason": "", "answer": "turned down: no reason given"},
        {"step": "implementation", "reason": "r", "answer": "accepted"}])

    assert asks.accepted("implementation")
    assert not asks.accepted("design")
    assert not asks.accepted("plan")


def test_keep_moves_the_ask_to_a_numbered_file_beside_the_record():
    files = FakeFiles({layout().qa_ask: "why\n"})
    kept = _asks_store(files).keep(PROJECT, KEY, 2, layout().qa_ask)

    assert kept == f"{LOGS}/chain-qa-{PROJECT}-{KEY}.ask-2.md"
    assert files.read_text(layout().qa_ask) is None
    assert files.read_text(kept) == "why\n"


def test_the_record_is_named_so_the_walk_board_does_not_read_it_as_a_walk():
    import fnmatch

    import chain_board

    store = _asks_store()
    names = [os.path.basename(store.path(PROJECT, KEY)),
             f"chain-qa-{PROJECT}-{KEY}.ask-1.md"]

    assert not [name for name in names if fnmatch.fnmatch(name, chain_board.STATE_FILE_PATTERN)]


def test_the_record_round_trips_and_moves_through_the_real_files_port(tmp_path):
    logs = tmp_path / "logs"
    logs.mkdir()
    ask = tmp_path / "qa_ask.md"
    ask.write_text("because\n", encoding="utf-8")
    store = cd.QaAskStore(cd.Files(), str(logs))
    asks = cd.QaAsks(runs=1, answered=[{"step": "design", "reason": "because",
                                        "answer": "accepted"}],
                     open={"asker": "design", "since": "", "phase": "re-run"})

    store.save(PROJECT, KEY, asks)
    kept = store.keep(PROJECT, KEY, 1, str(ask))

    assert store.load(PROJECT, KEY) == asks
    assert not ask.exists()
    assert Path(kept).read_text(encoding="utf-8") == "because\n"
    assert not list(logs.glob("*.tmp"))


# --- the engine is handed the per-change ask record ---------------------------------------------


def test_the_engine_a_walk_is_built_with_reads_one_record_for_both_tables():
    files = FakeFiles()
    change_engine = build(files)
    walk_engine = build(files, steps=cd.WALK_STEPS)

    change_engine.qa_asks.save(PROJECT, KEY, cd.QaAsks(runs=2))

    assert walk_engine.qa_asks.load(PROJECT, KEY).runs == 2
    assert change_engine.qa_asks.path(PROJECT, KEY) == walk_engine.qa_asks.path(PROJECT, KEY)


@pytest.mark.parametrize("steps", [None, "walk"])
def test_build_chain_places_the_record_beside_the_state_file(tmp_path, steps):
    state = tmp_path / "logs" / "chain-x-state.json"

    chain = cd.build_chain(str(state), notifier_command="", engine_path=ENGINE,
                           steps=cd.WALK_STEPS if steps else None)

    assert chain.qa_asks.path(PROJECT, KEY) == str(
        tmp_path / "logs" / f"chain-qa-{PROJECT}-{KEY}.json")


# --- QA's runs are counted, and a seventh is refused --------------------------------------------

SPENT_LINE = f"stopped at red-behaviour: qa-runs-spent — QA's step has run 6 times on {KEY}"


def _asks(walk: Walk) -> "cd.QaAsks":
    return cd.QaAskStore(walk.files, LOGS).load(PROJECT, KEY)


def test_a_qa_run_that_ends_is_counted_once():
    walk = _qa_run_ended()

    assert _asks(walk).runs == 1


def test_a_qa_run_ended_by_the_stop_command_and_relaunched_is_counted_once():
    walk = _walk_past_specs(BEHAVE_CARD)
    _install_qa_world(walk, QaWorld())

    _stop_and_start(walk)
    assert _asks(walk).runs == 0
    walk.advance("red-behaviour")

    assert _asks(walk).runs == 1


def test_a_qa_launch_the_launcher_refused_is_not_counted():
    walk = _walk_past_specs(BEHAVE_CARD, launcher_codes=[3])

    assert walk.state["ended_reason"] == "stopped at red-behaviour: launcher exited 3"
    assert _asks(walk).runs == 0


def test_a_pass_of_qas_step_adds_no_run():
    walk = _walk_past_specs(NONE_CARD)

    assert f"red-behaviour passed — {QA_CARD_READ}" in walk.state["history"]
    assert _asks(walk).runs == 0


def test_the_verdict_asked_again_after_a_merged_repair_adds_no_run():
    walk = _qa_repairing()
    assert _asks(walk).runs == 1
    _main_mends(walk)

    walk.advance("repair")

    assert "red-behaviour landed" in walk.state["history"]
    assert _asks(walk).runs == 1


def test_a_walk_entering_qas_step_with_six_runs_counted_halts_without_launching():
    walk = _walk_past_specs(BEHAVE_CARD, asks=cd.QaAsks(runs=6))

    assert walk.state["ended"] == "halted"
    assert walk.state["ended_reason"] == SPENT_LINE
    assert _qa_launches(walk) == 0
    assert list(walk.state["pending"]) == []


def test_qas_retry_is_refused_at_the_seventh_run():
    walk = _walk_past_specs(BEHAVE_CARD, asks=cd.QaAsks(runs=5))
    _install_qa_world(walk, QaWorld(**RECORD_ONLY))

    walk.advance("red-behaviour")

    assert _asks(walk).runs == 6
    assert walk.state["ended_reason"] == SPENT_LINE
    assert _qa_launches(walk) == 1
    assert "missing-qa-red" not in walk.state["ended_reason"]


def test_five_runs_leave_room_for_a_sixth():
    walk = _walk_past_specs(BEHAVE_CARD, asks=cd.QaAsks(runs=5))

    assert walk.state["ended"] is None
    assert _qa_launches(walk) == 1


def test_a_change_where_no_run_leaves_an_ask_writes_no_record_but_its_run_count():
    walk = _qa_run_ended()

    assert _asks(walk) == cd.QaAsks(runs=1)
    assert not [line for line in walk.state["history"] if "asked" in line]
    assert "red-behaviour landed" in walk.state["history"]


# --- an ask is read, answered once, and either turned down or accepted --------------------------

ASK_TEXT = "scenario 2 needs a login step"
ASK_TIP = "feedface00"
_ASKING_STEPS = (
    "design",
    "plan",
    "implementation",
    "changelog",
    "code-integrity",
    "code-quality",
    "security",
)


def _walk_at(step_id: str, card: str = BEHAVE_CARD, *, qa_world: dict | None = None) -> Walk:
    """A walk through QA's first run (accepted, over the `qa_world` it is given) and every step
    before `step_id`, with `step_id`'s run pending. `audit` is pending for the first producer; the
    product branch has a tip."""
    walk = _walk_past_specs(card)
    if walk.skills_launched[-1] == "red-behaviour":
        _install_qa_world(walk, QaWorld(**(qa_world or {})))
        walk.advance("red-behaviour")
        walk.git.paths.setdefault(KEY, set()).add(QA_RECORD_REL)
    walk.git.tips.setdefault(QA_REPO, {})[KEY] = ASK_TIP
    walk.behave.table[(ASK_TIP, None)] = (FIVE_PASSED, None)
    for earlier in _ASKING_STEPS:
        if earlier == step_id:
            return walk
        land(walk.files, walk.git, earlier)
        walk.advance(earlier)
    assert step_id == "audit"
    return walk


def _ask_then_end(walk: Walk, run: str, text: str = ASK_TEXT) -> Walk:
    walk.files.write_text(layout().qa_ask, text)
    walk.advance(run)
    return walk


def _kept(number: int) -> str:
    return f"{LOGS}/chain-qa-{PROJECT}-{KEY}.ask-{number}.md"


def _the_turn_down(make_walk, run: str, text: str, asker: str, why: str) -> Walk:
    """The ask is turned down with `why`, and the run's end settles exactly as the same walk's does
    with no ask: same history but for the one line, same launches, same end."""
    asked = _ask_then_end(make_walk(), run, text)
    control = make_walk()
    control.advance(run)
    line = f"{asker} asked QA — turned down: {why}"
    assert asked.state["history"].count(line) == 1
    assert [entry for entry in asked.state["history"] if entry != line] == control.state["history"]
    assert asked.skills_launched == control.skills_launched
    assert (asked.state["ended"], asked.state["ended_reason"]) == (
        control.state["ended"], control.state["ended_reason"])
    return asked


def test_an_ask_a_developer_run_leaves_is_answered_before_its_closing_marker_is_judged():
    walk = _walk_at("implementation")
    before = list(walk.skills_launched)

    _ask_then_end(walk, "implementation")

    assert walk.skills_launched == [*before, "red-behaviour"]
    assert not [line for line in walk.state["history"] if "missing marker" in line]
    assert walk.state["ended"] is None


def test_a_commit_subject_naming_qa_is_not_an_ask():
    walk = _walk_at("implementation")
    control = _walk_at("implementation")
    walk.git.commits.setdefault(KEY, []).append(("c0ffee", "qa: please change scenario 2"))

    walk.advance("implementation")
    control.advance("implementation")

    assert not [line for line in walk.state["history"] if "asked" in line]
    assert walk.skills_launched == control.skills_launched
    assert walk.state["history"] == control.state["history"]


def test_a_turned_down_ask_is_not_read_again():
    walk = _the_turn_down(lambda: _walk_at("implementation"), "implementation", "  \n",
                          "implementation", "no reason given")
    walk.advance("implementation-recovery")

    assert len([line for line in walk.state["history"] if "asked QA" in line]) == 1
    assert len(_asks(walk).answered) == 1
    assert walk.files.read_text(_kept(1)) == "  \n"


@pytest.mark.parametrize("make_walk, run, asker", [
    pytest.param(lambda: _walk_at("plan"), "plan", "plan", id="plan"),
    pytest.param(lambda: _walk_at("audit"), f"audit-{PRODUCERS[0]}", "audit", id="audit"),
    pytest.param(lambda: _qa_repairing(), "repair", "repair", id="repair"),
])
def test_an_ask_from_a_step_other_than_the_two_is_turned_down(make_walk, run, asker):
    asked = _the_turn_down(make_walk, run, ASK_TEXT, asker,
                           "only implementation and design may ask")

    assert not _asks(asked).accepted(asker)
    assert asked.files.read_text(layout().qa_ask) is None


def test_an_ask_on_a_change_qas_step_passed_is_turned_down_with_what_was_read():
    _the_turn_down(lambda: _walk_at("implementation", NONE_CARD), "implementation", ASK_TEXT,
                   "implementation", f"QA's step passed this change — {QA_CARD_READ}")


def test_design_asks_with_a_reason_after_a_no_reach_pass_and_is_accepted():
    walk = _walk_at("design", qa_world=NO_REACH_WORLD)
    assert NO_REACH_PASS_LINE in walk.state["history"]
    launches = _qa_launches(walk)

    _ask_then_end(walk, "design")

    assert _asks(walk).accepted("design")
    assert not [line for line in walk.state["history"] if "turned down" in line]
    assert _qa_launches(walk) == launches + 1


def test_a_run_that_commits_a_no_reach_record_raises_the_ask_records_runs_by_one():
    walk = _qa_run_ended(**NO_REACH_WORLD)

    assert _asks(walk).runs == 1


@pytest.mark.parametrize("text", ["", "   ", "\n\n"])
def test_an_ask_with_no_reason_is_turned_down(text):
    def design_ended() -> Walk:
        walk = _walk_at("design")
        land(walk.files, walk.git, "design")
        return walk

    asked = _the_turn_down(design_ended, "design", text, "design", "no reason given")

    assert asked.skills_launched[-1] == "development-plan"


def _after_an_accepted_ask(walk: Walk, step_id: str = "implementation") -> Walk:
    """The record holds an accepted ask by `step_id`, as one it spent in an earlier walk."""
    asks = _asks(walk)
    asks.answered.append({"step": step_id, "reason": "earlier", "answer": "accepted"})
    cd.QaAskStore(walk.files, LOGS).save(PROJECT, KEY, asks)
    return walk


def test_a_second_ask_after_an_accepted_one_is_turned_down():
    walk = _the_turn_down(lambda: _after_an_accepted_ask(_walk_at("implementation")),
                          "implementation", ASK_TEXT, "implementation",
                          "implementation has spent its one ask")

    assert _qa_launches(walk) == 1


def test_only_the_first_reason_that_holds_is_named():
    _the_turn_down(lambda: _walk_at("plan", NONE_CARD), "plan", "", "plan",
                   "only implementation and design may ask")
    _the_turn_down(lambda: _walk_at("implementation", NONE_CARD), "implementation", "",
                   "implementation", f"QA's step passed this change — {QA_CARD_READ}")
    _the_turn_down(lambda: _after_an_accepted_ask(_walk_at("design"), "design"), "design", "",
                   "design", "no reason given")


def test_an_ask_turned_down_for_no_reason_leaves_the_seat_its_ask():
    walk = _walk_at("design")
    _ask_then_end(walk, "design", "")
    assert walk.state["ended"] == "halted"
    assert not _asks(walk).accepted("design")

    start(walk.engine())
    _ask_then_end(walk, "design", "the seam is not testable")

    assert _asks(walk).accepted("design")
    assert walk.skills_launched[-1] == "red-behaviour"


def test_a_turned_down_ask_leaves_a_missing_marker_to_its_own_recovery():
    walk = _the_turn_down(lambda: _walk_at("implementation"), "implementation", "",
                          "implementation", "no reason given")

    assert "implementation missing marker — recovering once" in walk.state["history"]
    assert list(walk.state["pending"]) == ["implementation-recovery"]


def test_a_developer_run_relaunched_after_a_pause_asks_as_implementation():
    walk = _walk_at("implementation")
    walk.advance("implementation")
    assert list(walk.state["pending"]) == ["implementation-recovery"]

    _ask_then_end(walk, "implementation-recovery")

    accepted = f"implementation asked QA — {ASK_TEXT} — running red-behaviour again"
    assert accepted in walk.state["history"]
    assert _asks(walk).accepted("implementation")


def test_an_accepted_ask_runs_only_qas_step_again():
    walk = _walk_at("implementation")
    before = list(walk.skills_launched)
    known = set(walk.files.files)

    _ask_then_end(walk, "implementation")

    accepted = f"implementation asked QA — {ASK_TEXT} — running red-behaviour again"
    assert accepted in walk.state["history"]
    assert walk.skills_launched == [*before, "red-behaviour"]
    asks = _asks(walk)
    assert asks.answered == [{"step": "implementation", "reason": ASK_TEXT, "answer": "accepted"}]
    assert asks.open == {"asker": "implementation", "since": ASK_TIP, "phase": "re-run"}
    assert walk.state["qa_rerun_retries"] == 0
    assert walk.files.read_text(layout().qa_ask) is None
    assert walk.files.read_text(_kept(1)) == ASK_TEXT
    assert not [path for path in set(walk.files.files) - known if ".behave" in path]


def test_an_accepted_ask_with_six_runs_spent_still_spends_the_ask():
    walk = _walk_at("implementation")
    asks = _asks(walk)
    asks.runs = 6
    cd.QaAskStore(walk.files, LOGS).save(PROJECT, KEY, asks)
    launches = _qa_launches(walk)

    _ask_then_end(walk, "implementation")

    assert _asks(walk).accepted("implementation")
    assert walk.state["ended_reason"] == SPENT_LINE
    assert _qa_launches(walk) == launches

    # The ask was spent by being accepted: once the open ask is out of the way, a later developer
    # ask is turned down as spent, not read again as a first.
    asks = _asks(walk)
    asks.open = None
    cd.QaAskStore(walk.files, LOGS).save(PROJECT, KEY, asks)
    start(walk.engine())
    assert walk.skills_launched[-1] == "development-implementation"
    _ask_then_end(walk, "implementation")

    assert "implementation asked QA — turned down: implementation has spent its one ask" in (
        walk.state["history"])
    assert _qa_launches(walk) == launches


def test_an_accepted_ask_changes_nothing_in_the_scenario_folder_and_reads_only_the_reason():
    walk = _walk_at("implementation")
    scenario_files = {path: text for path, text in walk.files.files.items() if ".behave" in path}
    commits = list(walk.git.repos[QA_REPO][KEY])

    _ask_then_end(walk, "implementation", "  scenario 2\n\n   needs   Role: QA — a login step \n")

    behave_files = {path: text for path, text in walk.files.files.items() if ".behave" in path}
    assert behave_files == scenario_files
    assert walk.git.repos[QA_REPO][KEY] == commits
    assert _asks(walk).answered[0]["reason"] == "scenario 2 needs Role: QA — a login step"


def _ask_ways(way: str, step_id: str) -> Walk:
    """`step_id`'s run is pending after QA's first run went the given way."""
    walk = _accepted_walk(way)
    walk.git.tips.setdefault(QA_REPO, {})[KEY] = ASK_TIP
    walk.git.paths.setdefault(KEY, set()).add(QA_RECORD_REL)
    for earlier in _ASKING_STEPS:
        if earlier == step_id:
            return walk
        land(walk.files, walk.git, earlier)
        walk.advance(earlier)
    return walk


@pytest.mark.parametrize("step_id, text, why, spent", [
    pytest.param("plan", ASK_TEXT, "only implementation and design may ask", False, id="seat"),
    pytest.param("design", "", "no reason given", False, id="no-reason"),
    pytest.param("implementation", ASK_TEXT, "implementation has spent its one ask", True,
                 id="spent-ask"),
])
def test_each_turn_down_gives_one_outcome_across_the_four_ways(step_id, text, why, spent):
    outcomes = {}
    for way in THE_FOUR_WAYS:
        walk = _ask_ways(way, step_id)
        if spent:
            _after_an_accepted_ask(walk, step_id)
        land(walk.files, walk.git, step_id)
        _ask_then_end(walk, step_id, text)
        line = f"{step_id} asked QA — turned down: {why}"
        assert walk.state["history"].count(line) == 1, way
        outcomes[way] = (walk.state["ended"], walk.skills_launched[-1])

    assert set(outcomes.values()) == {outcomes[UNINTERRUPTED]}
    assert outcomes[UNINTERRUPTED][0] is None


# --- a walk with an ask open is entered at the step that is owed --------------------------------

def _open_ask(walk: Walk, asker: str, phase: str) -> Walk:
    """The record holds an accepted ask by `asker`, not yet returned, in `phase`."""
    asks = _asks(walk)
    asks.runs = max(asks.runs, 1)
    if not asks.accepted(asker):
        asks.answered.append({"step": asker, "reason": ASK_TEXT, "answer": "accepted"})
    asks.open = {"asker": asker, "since": ASK_TIP, "phase": phase}
    cd.QaAskStore(walk.files, LOGS).save(PROJECT, KEY, asks)
    return walk


def _stopped_with_an_ask_open(asker: str, phase: str) -> Walk:
    """The asker's step has landed on disk, so the disk alone would send a start past it."""
    walk = _walk_at(asker)
    land(walk.files, walk.git, asker)
    _open_ask(walk, asker, phase)
    walk.engine().stop(STOP_AT)
    return walk


def test_a_walk_stopped_while_the_rerun_runs_is_entered_at_qas_step():
    walk = _walk_at("implementation")
    _ask_then_end(walk, "implementation")
    assert list(walk.state["pending"]) == ["red-behaviour"]
    walk.engine().stop(STOP_AT)

    assert describe(walk.engine()).entry == "red-behaviour"
    start(walk.engine())

    assert walk.skills_launched[-1] == "red-behaviour"
    assert walk.state["qa_rerun_retries"] == 0


def test_a_walk_stopped_after_the_rerun_landed_is_entered_at_the_asker():
    walk = _stopped_with_an_ask_open("implementation", "return")

    assert describe(walk.engine()).entry == "implementation"
    start(walk.engine())

    assert walk.skills_launched[-1] == "development-implementation"


def test_the_architects_open_ask_enters_at_design():
    walk = _stopped_with_an_ask_open("design", "return")

    assert describe(walk.engine()).entry == "design"
    start(walk.engine())

    assert walk.skills_launched[-1] == "development-design"


def test_a_new_walk_after_the_rerun_halted_is_entered_at_qas_step_with_one_retry():
    walk = _walk_at("implementation")
    _ask_then_end(walk, "implementation")
    state = walk.state
    state.update(ended="halted", ended_reason="stopped at red-behaviour: missing-qa-red",
                 qa_rerun_retries=1, pending={})
    walk.files.write_text(STATE, json.dumps(state))
    runs = _asks(walk).runs

    start(walk.engine())

    assert walk.skills_launched[-1] == "red-behaviour"
    assert walk.state["qa_rerun_retries"] == 0
    assert _asks(walk).runs == runs


def test_the_reruns_spent_retry_survives_a_stop_and_start():
    walk = _walk_at("implementation")
    _ask_then_end(walk, "implementation")
    state = walk.state
    state.update(qa_rerun_retries=1)
    walk.files.write_text(STATE, json.dumps(state))
    walk.engine().stop(STOP_AT)

    start(walk.engine())

    assert walk.state["qa_rerun_retries"] == 1


def test_a_change_with_no_open_ask_is_entered_where_the_disk_says():
    def entry(seed) -> str:
        walk = _walk_at("implementation")
        land(walk.files, walk.git, "implementation")
        seed(walk)
        walk.engine().stop(STOP_AT)
        return describe(walk.engine()).entry

    def answered_not_open(walk: Walk) -> None:
        asks = _asks(walk)
        asks.answered.append({"step": "implementation", "reason": ASK_TEXT, "answer": "accepted"})
        cd.QaAskStore(walk.files, LOGS).save(PROJECT, KEY, asks)

    disk = entry(lambda walk: None)

    assert disk == "changelog"
    assert entry(answered_not_open) == disk


def test_the_earlier_of_the_two_steps_is_the_entry():
    walk = _walk_at("design")
    _open_ask(walk, "implementation", "return")
    walk.engine().stop(STOP_AT)

    assert describe(walk.engine()).entry == "design"


# --- the re-run is judged and the walk returns to the asker -------------------------------------

RERUN_RED_SHA = "1" * 40
RERUN_RECORD_SHA = "2" * 40
DEV_SHA = "3" * 40
LATE_QA_SHA = "4" * 40
_RERUN_PASSING_BASE = reported((KEPT_ONE, "passed"))
_RERUN_RED_RUN = reported((NEW_ONE, "failed"), (NEW_TWO, "failed"), (KEPT_ONE, "passed"))
_FIRST_RUN = [(QA_RECORD_SHA, "qa: record"), (QA_RED_SHA, "qa: scenarios")]
_RERUN_RECORD_ONLY = [(RERUN_RECORD_SHA, "qa: record")]
_RERUN_RED_COMMITS = [(RERUN_RECORD_SHA, "qa: record"), (RERUN_RED_SHA, "qa: scenarios")]


def _rerun_world(*, commits=None, record=None, base=None, red=None, changes=None, bodies=None,
                 ancestors=(), statuses=None) -> "QaWorld":
    """What the product repository, the change branch and Behave hold once the re-run's run has
    ended: the first run's two commits below, `commits` above them, and a record naming the
    re-run's own red unless it is given."""
    base = _RERUN_PASSING_BASE if base is None else base
    red = _RERUN_RED_RUN if red is None else red
    table = {(QA_BASE_SHA, sha): (base, red) for sha in (QA_RED_SHA, RERUN_RED_SHA)}
    table[(QA_BASE_SHA, None)] = (base, None)
    table[(QA_BASE_SHA, "tree")] = (base, red)
    return QaWorld(
        commits=[*(_RERUN_RED_COMMITS if commits is None else commits), *_FIRST_RUN],
        record=qa_record(red=RERUN_RED_SHA) if record is None else record,
        table=table, ancestors=ancestors, statuses=statuses,
        bodies={RERUN_RED_SHA: QA_ROLE_BODY, RERUN_RECORD_SHA: QA_ROLE_BODY,
                LATE_QA_SHA: QA_ROLE_BODY, **(bodies or {})},
        changes={RERUN_RED_SHA: [f"{QA_FOLDER_REL}/features/due.feature"],
                 RERUN_RECORD_SHA: [QA_RECORD_REL], **(changes or {})})


def _asked_walk(asker: str = "implementation", *, tip: str = QA_RECORD_SHA,
                instance_tip: str | None = None) -> Walk:
    """The asker's ask was accepted on a change whose QA step ran once; QA's re-run is pending, and
    the product branch stood at `tip` when the ask was answered. With `instance_tip` the instance
    change branch stood there too, above whatever commits it already held."""
    walk = _walk_at(asker)
    walk.git.tips[QA_REPO][KEY] = tip
    if instance_tip is not None:
        walk.git.commits[KEY] = [(instance_tip, "design: change design"),
                                 *walk.git.commits.get(KEY, [])]
        walk.git.tips.setdefault(INSTANCE, {})[KEY] = instance_tip
    _ask_then_end(walk, asker)
    assert list(walk.state["pending"]) == ["red-behaviour"]
    return walk


def _rerun_ended(asker: str = "implementation", *, tip: str = QA_RECORD_SHA, **world) -> Walk:
    walk = _asked_walk(asker, tip=tip)
    _install_qa_world(walk, _rerun_world(**world))
    walk.advance("red-behaviour")
    return walk


def _tl_instruction(walk: Walk) -> str | None:
    return walk.files.read_text(f"{BRANCH_CHANGE}/tl_instruction.md")


def test_the_developers_ask_runs_qas_step_again_then_returns_to_the_developer():
    walk = _asked_walk()
    plan = _tl_instruction(walk)
    before = list(walk.skills_launched)
    _install_qa_world(walk, _rerun_world())

    walk.advance("red-behaviour")

    assert "red-behaviour landed — back to implementation" in walk.state["history"]
    assert walk.skills_launched == [*before, "development-implementation"]
    assert _tl_instruction(walk) == plan
    assert _asks(walk).open == {"asker": "implementation", "since": QA_RECORD_SHA,
                                "phase": "return"}
    assert walk.state["ended"] is None


def test_the_architects_ask_runs_qas_step_again_then_returns_to_design():
    walk = _asked_walk("design")
    before = list(walk.skills_launched)
    _install_qa_world(walk, _rerun_world())

    walk.advance("red-behaviour")

    assert "red-behaviour landed — back to design" in walk.state["history"]
    assert walk.skills_launched == [*before, "development-design"]
    land(walk.files, walk.git, "design")
    walk.advance("design")
    assert walk.skills_launched[-1] == "development-plan"


def test_a_rerun_that_commits_only_its_record_is_retried_once():
    walk = _rerun_ended(commits=_RERUN_RECORD_ONLY, changes={RERUN_RECORD_SHA: [QA_RECORD_REL]})
    launches = _qa_launches(walk)

    assert RETRY_LINE in walk.state["history"]
    assert walk.state["qa_rerun_retries"] == 1
    walk.advance("red-behaviour")

    assert walk.state["ended_reason"] == "stopped at red-behaviour: missing-qa-red"
    assert _qa_launches(walk) == launches


def test_a_rerun_gets_its_own_retry_when_the_first_run_spent_its_own():
    walk = _asked_walk()
    state = walk.state
    state.update(qa_retries=1)
    walk.files.write_text(STATE, json.dumps(state))
    _install_qa_world(walk, _rerun_world(commits=_RERUN_RECORD_ONLY))

    walk.advance("red-behaviour")

    assert RETRY_LINE in walk.state["history"]
    assert walk.state["ended"] is None


def test_qa_commits_from_before_the_ask_do_not_count_as_the_reruns_red():
    walk = _rerun_ended(commits=[])

    assert RETRY_LINE in walk.state["history"]
    assert "red-behaviour landed — back to implementation" not in walk.state["history"]


def test_a_rerun_whose_record_names_the_old_red_halts_record_refused():
    walk = _rerun_ended(record=qa_record(red=QA_RED_SHA))

    assert walk.state["ended_reason"] == (
        f"stopped at red-behaviour: qa-record-refused — the record's Red commit: {QA_RED_SHA} "
        "was made before the ask")
    assert _qa_launches(walk) == 2


def test_a_record_naming_no_commit_is_left_to_the_verdict():
    record = qa_record(red="0" * 40)
    walk = _rerun_ended(record=record)

    assert walk.state["ended_reason"] == (
        f"stopped at red-behaviour: {_rerun_world(record=record).verdict().refusal}")
    assert "was made before the ask" not in walk.state["ended_reason"]


def test_the_rerun_is_judged_on_the_merge_base_not_the_developers_code():
    walk = _rerun_ended(tip=DEV_SHA, commits=[*_RERUN_RED_COMMITS, (DEV_SHA, "developer: task 1")])

    assert walk.behave.calls[-1] == (QA_BASE_SHA, RERUN_RED_SHA)
    assert "red-behaviour landed — back to implementation" in walk.state["history"]


@pytest.mark.parametrize("library", ["uv.lock", "pyproject.toml"])
def test_a_rerun_over_a_first_red_that_changed_a_library_is_not_refused_for_it(library):
    walk = _rerun_ended(
        changes={QA_RED_SHA: [f"{QA_FOLDER_REL}/features/due.feature",
                              f"{QA_FOLDER_REL}/{library}"]},
        ancestors={(QA_RED_SHA, RERUN_RED_SHA), (QA_RECORD_SHA, RERUN_RED_SHA)})

    assert "red-behaviour landed — back to implementation" in walk.state["history"]


def test_a_library_edit_in_a_qa_commit_after_the_rerun_red_is_still_refused():
    walk = _rerun_ended(commits=[(LATE_QA_SHA, "qa: library"), *_RERUN_RED_COMMITS],
                        changes={LATE_QA_SHA: [f"{QA_FOLDER_REL}/pyproject.toml"]})
    expected = ("stopped at red-behaviour: qa-red-refused — a library outside the red commit: "
                f"{QA_FOLDER_REL}/pyproject.toml")

    assert walk.state["ended_reason"] == expected
    uncommitted = _rerun_ended(
        statuses={(QA_WORKTREE, f"{QA_FOLDER_REL}/pyproject.toml"): [" M x"]})
    assert uncommitted.state["ended_reason"] == expected


def test_a_rerun_that_finds_main_red_repairs_then_returns_to_the_asker():
    walk = _rerun_ended(base=MAIN_FAILS)
    assert walk.processes.launched[-1] == _REPAIR_LAUNCH
    launches = _qa_launches(walk)
    walk.behave.table[(QA_BASE_SHA, RERUN_RED_SHA)] = (_RERUN_PASSING_BASE, _RERUN_RED_RUN)
    walk.files.write_text(_NEW_REPORT, "Repair: merged\n")

    walk.advance("repair")

    assert "red-behaviour landed — back to implementation" in walk.state["history"]
    assert _qa_launches(walk) == launches
    assert walk.skills_launched[-1] == "development-implementation"


def test_a_rerun_whose_repair_does_not_report_merged_halts_as_the_first_runs_does():
    walk = _rerun_ended(base=MAIN_FAILS)
    walk.files.write_text(_NEW_REPORT, "Repair: not merged\n")

    walk.advance("repair")

    assert walk.state["ended"] == "halted"
    assert "red-behaviour landed — back to implementation" not in walk.state["history"]
    assert walk.skills_launched[-1] == "dependency-repair"


def test_every_other_refusal_of_the_verdict_halts_a_rerun_with_its_words():
    walk = _rerun_ended(
        red=reported((NEW_ONE, "passed"), (NEW_TWO, "failed"), (KEPT_ONE, "passed")))
    launches = _qa_launches(walk)

    assert walk.state["ended_reason"] == (
        f"stopped at red-behaviour: qa-red-refused — {NEW_ONE} passes before the change")
    assert _qa_launches(walk) == launches == 2


INSTANCE_TIP = "5" * 40
NO_REACH_SHA = "6" * 40
NO_REACH_RETRY_SHA = "7" * 40
NO_REACH_RERUN_PASS = f'red-behaviour passed — "{NO_REACH_LINE}"'


def _commit_the_record_on_the_instance_branch(walk: Walk, sha: str = NO_REACH_SHA) -> None:
    """QA's record committed on the instance change branch, above whatever the branch holds. The
    record's text is what `_rerun_world` shows at the branch's tip."""
    walk.git.commits[KEY] = [(sha, "qa: QA record"), *walk.git.commits.get(KEY, [])]
    walk.git.changes[sha] = [QA_RECORD_REL]


def _no_reach_rerun(asker: str = "implementation", *, commit: bool = True) -> Walk:
    """The ask is accepted with the instance branch at `INSTANCE_TIP`; the re-run ends having
    committed an accepted no-reach record on that branch (when `commit`) and no scenario."""
    walk = _asked_walk(asker, instance_tip=INSTANCE_TIP)
    _install_qa_world(walk, _rerun_world(commits=[], record=qa_no_reach_record()))
    if commit:
        _commit_the_record_on_the_instance_branch(walk)
    walk.advance("red-behaviour")
    return walk


def test_a_rerun_after_designs_ask_that_commits_a_no_reach_record_returns_to_design():
    walk = _no_reach_rerun("design")

    assert f"{NO_REACH_RERUN_PASS} — back to design" in walk.state["history"]
    assert RETRY_LINE not in walk.state["history"]
    assert walk.skills_launched[-1] == "development-design"
    land(walk.files, walk.git, "design")
    walk.advance("design")
    assert _asks(walk).open is None


def test_a_rerun_after_implementations_ask_that_commits_a_no_reach_record_returns_to_implementation():
    walk = _asked_walk(instance_tip=INSTANCE_TIP)
    plan = _tl_instruction(walk)
    _install_qa_world(walk, _rerun_world(commits=[], record=qa_no_reach_record()))
    _commit_the_record_on_the_instance_branch(walk)

    walk.advance("red-behaviour")

    assert f"{NO_REACH_RERUN_PASS} — back to implementation" in walk.state["history"]
    assert walk.skills_launched[-1] == "development-implementation"
    assert _tl_instruction(walk) == plan


def test_a_reruns_own_retry_that_commits_a_no_reach_record_passes_and_returns():
    walk = _no_reach_rerun(commit=False)
    assert RETRY_LINE in walk.state["history"]
    launches = _qa_launches(walk)
    _commit_the_record_on_the_instance_branch(walk, NO_REACH_RETRY_SHA)

    walk.advance("red-behaviour")

    assert f"{NO_REACH_RERUN_PASS} — back to implementation" in walk.state["history"]
    assert _qa_launches(walk) == launches
    assert walk.skills_launched[-1] == "development-implementation"


def test_a_rerun_whose_no_reach_record_predates_the_ask_retries_once_then_halts_missing_qa_red():
    walk = _no_reach_rerun(commit=False)

    assert walk.state["history"].count(RETRY_LINE) == 1
    launches = _qa_launches(walk)
    walk.advance("red-behaviour")

    assert walk.state["ended_reason"] == "stopped at red-behaviour: missing-qa-red"
    assert _qa_launches(walk) == launches


def test_a_commit_since_the_ask_that_leaves_the_record_alone_is_no_claim():
    walk = _asked_walk(instance_tip=INSTANCE_TIP)
    _install_qa_world(walk, _rerun_world(commits=[], record=qa_no_reach_record()))
    _commit_the_record_on_the_instance_branch(walk)
    walk.git.changes[NO_REACH_SHA] = [f"{CHANGE_REL}/change_text.md"]

    walk.advance("red-behaviour")

    assert walk.state["history"].count(RETRY_LINE) == 1
    assert NO_REACH_RERUN_PASS not in " ".join(walk.state["history"])


def test_a_record_committed_since_the_ask_without_a_no_reach_line_is_no_claim():
    walk = _asked_walk(instance_tip=INSTANCE_TIP)
    _install_qa_world(walk, _rerun_world(commits=[], record=qa_record(red=RERUN_RED_SHA)))
    _commit_the_record_on_the_instance_branch(walk)

    walk.advance("red-behaviour")

    assert walk.state["history"].count(RETRY_LINE) == 1
    assert "back to implementation" not in " ".join(walk.state["history"])


def test_an_open_ask_with_no_record_since_reads_a_no_reach_record_as_no_claim():
    walk = _asked_walk(instance_tip=INSTANCE_TIP)
    asks = _asks(walk)
    del asks.open["record_since"]
    cd.QaAskStore(walk.files, LOGS).save(PROJECT, KEY, asks)
    _install_qa_world(walk, _rerun_world(commits=[], record=qa_no_reach_record()))
    _commit_the_record_on_the_instance_branch(walk)

    walk.advance("red-behaviour")

    assert walk.state["history"].count(RETRY_LINE) == 1
    walk.advance("red-behaviour")
    assert walk.state["ended_reason"] == "stopped at red-behaviour: missing-qa-red"


def test_an_accepted_ask_saves_record_since_as_the_instance_branch_tip():
    walk = _asked_walk(instance_tip=INSTANCE_TIP)

    assert _asks(walk).open["record_since"] == INSTANCE_TIP
    assert _asks(walk).open["since"] == QA_RECORD_SHA


def test_a_rerun_that_commits_a_red_over_a_no_reach_record_from_before_the_ask_is_refused():
    # CP-1411, CP-1412: a no-reach record no commit since the ask changed is no claim, so the
    # re-run never passes on it, whatever else it committed. It made a red, so its record is held
    # to a red record's slots, and the first it lacks is the red commit.
    walk = _asked_walk(instance_tip=INSTANCE_TIP)
    _install_qa_world(walk, _rerun_world(commits=[(RERUN_RED_SHA, "qa: scenarios")],
                                         record=qa_no_reach_record()))
    launches = _qa_launches(walk)

    walk.advance("red-behaviour")

    assert not [line for line in walk.state["history"] if "back to" in line]
    assert walk.state["ended_reason"] == (
        "stopped at red-behaviour: qa-record-refused — the record has no Red commit: line")
    assert _qa_launches(walk) == launches


def test_a_rerun_that_misses_its_red_at_five_runs_counted_halts_runs_spent():
    walk = _asked_walk()
    asks = _asks(walk)
    asks.runs = 5
    cd.QaAskStore(walk.files, LOGS).save(PROJECT, KEY, asks)
    _install_qa_world(walk, _rerun_world(commits=_RERUN_RECORD_ONLY))

    walk.advance("red-behaviour")

    assert walk.state["ended_reason"] == SPENT_LINE
    assert _asks(walk).accepted("implementation")


# Each of the re-run's outcomes gives the same answer however the walk was paused in the middle.

def _rerun_way(way: str, asker: str, world: "QaWorld", *, bare: "QaWorld",
               tip: str = QA_RECORD_SHA) -> Walk:
    walk = _asked_walk(asker, tip=tip)
    if way == PAUSED_WHILE_QA_RUNS:
        walk.engine().stop(STOP_AT)
        start(walk.engine())
    if way == QA_RE_RUN:
        _install_qa_world(walk, bare)
        walk.advance("red-behaviour")
    _install_qa_world(walk, world)
    walk.advance("red-behaviour")
    if way == PAUSED_AFTER_QA:
        _stop_and_start(walk)
    return walk


@pytest.mark.parametrize("asker, launched", [("implementation", "development-implementation"),
                                             ("design", "development-design")])
def test_an_accepted_rerun_gives_one_outcome_across_the_four_ways(asker, launched):
    outcomes = {}
    for way in THE_FOUR_WAYS:
        walk = _rerun_way(way, asker, _rerun_world(), bare=_rerun_world(commits=_RERUN_RECORD_ONLY))
        outcomes[way] = (walk.state["ended"], walk.skills_launched[-1], _asks(walk).open["phase"],
                         len(_asks(walk).answered))

    assert outcomes[UNINTERRUPTED] == (None, launched, "return", 1)
    assert set(outcomes.values()) == {outcomes[UNINTERRUPTED]}


def test_a_rerun_that_missed_its_red_twice_is_entered_again_at_qas_step_with_one_retry():
    walk = _asked_walk()
    _install_qa_world(walk, _rerun_world(commits=_RERUN_RECORD_ONLY))
    walk.advance("red-behaviour")
    walk.advance("red-behaviour")
    assert walk.state["ended_reason"] == "stopped at red-behaviour: missing-qa-red"
    runs = _asks(walk).runs

    start(walk.engine())
    assert (walk.skills_launched[-1], walk.state["qa_rerun_retries"]) == ("red-behaviour", 0)
    _install_qa_world(walk, _rerun_world())
    walk.advance("red-behaviour")

    assert "red-behaviour landed — back to implementation" in walk.state["history"]
    assert _asks(walk).runs == runs + 1


@pytest.mark.parametrize("way", [UNINTERRUPTED, PAUSED_WHILE_QA_RUNS, QA_RE_RUN])
def test_a_stale_record_and_a_missing_red_give_one_outcome_across_the_ways(way):
    stale = _rerun_world(record=qa_record(red=QA_RED_SHA))
    bare = _rerun_world(commits=_RERUN_RECORD_ONLY)
    walk = _rerun_way(way, "implementation", stale, bare=bare)

    assert walk.state["ended_reason"] == (
        f"stopped at red-behaviour: qa-record-refused — the record's Red commit: {QA_RED_SHA} "
        "was made before the ask")


# CP-1349 wants every case it lists to give one outcome across the pause, the resume and the re-run
# of CP-1345. The tests below take the cases the tests above prove on one path only: the red judged
# on the merge base (item 2), the red over QA's first red that changed a library (item 3), a late
# library edit, the re-run's own retry, the `main`-red repair, and the seventh run refused (item 5).
# A re-run refused at its end has no acceptance after it to pause before the asker's relaunch, so
# those take the three ways that apply, as the stale-record test above does.

_DEV_BEFORE_THE_ASK = (DEV_SHA, "developer: task 1")
_THE_WAYS_TO_A_REFUSAL = [UNINTERRUPTED, PAUSED_WHILE_QA_RUNS, QA_RE_RUN]


def _first_red_changed(library: str) -> dict:
    return {QA_RED_SHA: [f"{QA_FOLDER_REL}/features/due.feature", f"{QA_FOLDER_REL}/{library}"]}


def _rerun_outcome(walk: Walk) -> tuple:
    """How the walk stands once the re-run is settled: its end, the skill it launched last, and
    the phase of the open ask and the number of asks answered."""
    asks = _asks(walk)
    return (*_outcome(walk), None if asks.open is None else asks.open["phase"],
            len(asks.answered))


def _paused_while_the_rerun_runs(walk: Walk, way: str) -> None:
    if way == PAUSED_WHILE_QA_RUNS:
        walk.engine().stop(STOP_AT)
        start(walk.engine())


@pytest.mark.parametrize("world, bare, tip", [
    pytest.param({"commits": [*_RERUN_RED_COMMITS, _DEV_BEFORE_THE_ASK]},
                 {"commits": [*_RERUN_RECORD_ONLY, _DEV_BEFORE_THE_ASK]}, DEV_SHA,
                 id="judged-on-the-merge-base"),
    *(pytest.param({"changes": _first_red_changed(library),
                    "ancestors": {(QA_RED_SHA, RERUN_RED_SHA), (QA_RECORD_SHA, RERUN_RED_SHA)}},
                   {"commits": _RERUN_RECORD_ONLY, "changes": _first_red_changed(library)},
                   QA_RECORD_SHA, id=f"over-a-first-red-that-changed-{library}")
      for library in ("uv.lock", "pyproject.toml")),
])
def test_the_reruns_accepted_cases_give_one_outcome_across_the_four_ways(world, bare, tip):
    outcomes = {}
    for way in THE_FOUR_WAYS:
        walk = _rerun_way(way, "implementation", _rerun_world(**world),
                          bare=_rerun_world(**bare), tip=tip)
        # Every red is run on the merge base, the re-run's own over it, never the developer's code.
        assert {base for base, _red in walk.behave.calls} == {QA_BASE_SHA}, way
        assert (QA_BASE_SHA, RERUN_RED_SHA) in walk.behave.calls, way
        outcomes[way] = _rerun_outcome(walk)

    assert outcomes[UNINTERRUPTED] == (None, "", "development-implementation", "return", 1)
    assert set(outcomes.values()) == {outcomes[UNINTERRUPTED]}


@pytest.mark.parametrize("way", _THE_WAYS_TO_A_REFUSAL)
@pytest.mark.parametrize("world", [
    pytest.param({"commits": [(LATE_QA_SHA, "qa: library"), *_RERUN_RED_COMMITS],
                  "changes": {LATE_QA_SHA: [f"{QA_FOLDER_REL}/pyproject.toml"]}},
                 id="committed-after-the-red"),
    pytest.param({"statuses": {(QA_WORKTREE, f"{QA_FOLDER_REL}/pyproject.toml"): [" M x"]}},
                 id="left-uncommitted"),
])
def test_a_library_edit_outside_the_reruns_red_halts_alike_across_the_ways(world, way):
    walk = _rerun_way(way, "implementation", _rerun_world(**world),
                      bare=_rerun_world(commits=_RERUN_RECORD_ONLY))

    assert _rerun_outcome(walk) == (
        "halted", "stopped at red-behaviour: qa-red-refused — a library outside the red commit: "
        f"{QA_FOLDER_REL}/pyproject.toml", "red-behaviour", "re-run", 1)


def _rerun_missed_twice(way: str) -> Walk:
    """The re-run, and then its retry, end with no red made since the ask."""
    walk = _asked_walk()
    _paused_while_the_rerun_runs(walk, way)
    _install_qa_world(walk, _rerun_world(commits=_RERUN_RECORD_ONLY))
    walk.advance("red-behaviour")
    if way == PAUSED_AFTER_QA:
        _stop_and_start(walk)
    if way == QA_RE_RUN:
        walk.advance("red-behaviour")
        start(walk.engine())
        walk.advance("red-behaviour")
    walk.advance("red-behaviour")
    return walk


def test_the_reruns_own_retry_gives_one_outcome_across_the_four_ways():
    walks = {way: _rerun_missed_twice(way) for way in THE_FOUR_WAYS}

    assert _rerun_outcome(walks[UNINTERRUPTED]) == (
        "halted", "stopped at red-behaviour: missing-qa-red", "red-behaviour", "re-run", 1)
    assert {_rerun_outcome(walk) for walk in walks.values()} == {
        _rerun_outcome(walks[UNINTERRUPTED])}
    # Each walk ended holding the re-run's one retry, spent, and the first run's left untouched.
    assert {walk.state["qa_rerun_retries"] for walk in walks.values()} == {1}
    assert {walk.state["qa_retries"] for walk in walks.values()} == {0}


def _rerun_meets_main_red(way: str) -> Walk:
    """The re-run's verdict finds `main` red; the repair mends it and reports `merged`."""
    def mended() -> None:
        walk.behave.table[(QA_BASE_SHA, RERUN_RED_SHA)] = (_RERUN_PASSING_BASE, _RERUN_RED_RUN)
        walk.files.write_text(_NEW_REPORT, "Repair: merged\n")

    walk = _asked_walk()
    _paused_while_the_rerun_runs(walk, way)
    _install_qa_world(walk, _rerun_world(base=MAIN_FAILS))
    walk.advance("red-behaviour")
    assert walk.processes.launched[-1] == _REPAIR_LAUNCH, way
    if way == QA_RE_RUN:
        walk.advance("repair")
        mended()
        start(walk.engine())
        walk.advance("red-behaviour")
        return walk
    mended()
    walk.advance("repair")
    if way == PAUSED_AFTER_QA:
        _stop_and_start(walk)
    return walk


def test_the_reruns_main_red_repair_gives_one_outcome_across_the_four_ways():
    outcomes = {way: _rerun_outcome(_rerun_meets_main_red(way)) for way in THE_FOUR_WAYS}

    assert outcomes[UNINTERRUPTED] == (None, "", "development-implementation", "return", 1)
    assert set(outcomes.values()) == {outcomes[UNINTERRUPTED]}


def _rerun_meets_the_ceiling(way: str) -> Walk:
    """Five runs are counted when the ask is accepted, so the re-run is the sixth and its retry
    would be the seventh."""
    walk = _asked_walk()
    asks = _asks(walk)
    asks.runs = 5
    cd.QaAskStore(walk.files, LOGS).save(PROJECT, KEY, asks)
    _paused_while_the_rerun_runs(walk, way)
    _install_qa_world(walk, _rerun_world(commits=_RERUN_RECORD_ONLY))
    walk.advance("red-behaviour")
    if way == QA_RE_RUN:
        start(walk.engine())
    return walk


def test_a_seventh_run_refused_on_the_rerun_gives_one_outcome_across_the_ways():
    walks = {way: _rerun_meets_the_ceiling(way) for way in _THE_WAYS_TO_A_REFUSAL}

    assert _rerun_outcome(walks[UNINTERRUPTED]) == (
        "halted", SPENT_LINE, "red-behaviour", "re-run", 1)
    assert {_rerun_outcome(walk) for walk in walks.values()} == {
        _rerun_outcome(walks[UNINTERRUPTED])}
    # The run the stop command ended is not counted, and a walk entering there launches nothing.
    assert {_asks(walk).runs for walk in walks.values()} == {6}
    assert _qa_launches(walks[QA_RE_RUN]) == _qa_launches(walks[UNINTERRUPTED])


# --- the asker's landing closes the return -------------------------------------------------------

def test_the_developers_landing_after_a_return_closes_the_open_ask():
    walk = _rerun_ended()
    assert _asks(walk).open["phase"] == "return"
    land(walk.files, walk.git, "implementation")

    walk.advance("implementation")

    assert _asks(walk).open is None
    assert walk.skills_launched[-1] == "changelog-line"


def test_the_architects_landing_after_a_return_closes_the_open_ask():
    walk = _rerun_ended("design")
    land(walk.files, walk.git, "design")

    walk.advance("design")

    assert _asks(walk).open is None
    assert walk.skills_launched[-1] == "development-plan"


def test_a_start_after_the_asker_landed_is_entered_past_it():
    walk = _rerun_ended()
    land(walk.files, walk.git, "implementation")
    walk.advance("implementation")
    walk.engine().stop(STOP_AT)

    assert describe(walk.engine()).entry == "changelog"


def test_another_step_landing_leaves_an_open_ask_alone():
    returning = _walk_at("implementation")
    _open_ask(returning, "design", "return")
    land(returning.files, returning.git, "implementation")
    returning.advance("implementation")
    assert _asks(returning).open == {"asker": "design", "since": ASK_TIP, "phase": "return"}

    rerunning = _walk_at("implementation")
    _open_ask(rerunning, "implementation", "re-run")
    land(rerunning.files, rerunning.git, "implementation")
    rerunning.advance("implementation")
    assert _asks(rerunning).open["phase"] == "re-run"


def test_the_asker_may_not_ask_again_after_its_return():
    walk = _rerun_ended()
    land(walk.files, walk.git, "implementation")

    _ask_then_end(walk, "implementation", "one more thing")

    assert "implementation asked QA — turned down: implementation has spent its one ask" in (
        walk.state["history"])
    assert _qa_launches(walk) == 2
    assert walk.skills_launched[-1] == "changelog-line"


def test_a_walk_stopped_between_the_reruns_acceptance_and_the_askers_landing_gives_the_uninterrupted_outcome():
    def outcome(walk: Walk) -> tuple:
        land(walk.files, walk.git, "implementation")
        walk.advance("implementation")
        return walk.state["ended"], walk.skills_launched[-1], _asks(walk).open

    uninterrupted = outcome(_rerun_ended())
    paused = _rerun_ended()
    _stop_and_start(paused)

    assert uninterrupted == (None, "changelog-line", None)
    assert outcome(paused) == uninterrupted


# --- the close: the paths one commit touches (Task 1) -------------------------------------------

FEATURE = ".behave/features/summary.feature"


def _scratch_repo(tmp_path: Path) -> Path:
    root = tmp_path / "touched"
    root.mkdir()
    _git(root, "init", "-q", "-b", "main")
    return root


def _write_and_add(repo: Path, name: str, text: str) -> None:
    (repo / name).parent.mkdir(parents=True, exist_ok=True)
    (repo / name).write_text(text)
    _git(repo, "add", name)


def _head(repo: Path) -> str:
    return _git(repo, "rev-parse", "HEAD")


def test_touched_paths_of_a_plain_commit_are_its_paths(tmp_path):
    repo = _scratch_repo(tmp_path)
    _commit_file(repo, "kept.txt", "one\n", "first")
    _write_and_add(repo, "kept.txt", "two\n")
    _write_and_add(repo, "src/added.py", "x = 1\n")
    _git(repo, "commit", "-q", "-m", "edit one, add one")

    assert cd.Git().touched_paths(str(repo), _head(repo)) == ["kept.txt", "src/added.py"]


def test_touched_paths_of_a_clean_merge_of_mains_scenario_change_is_empty(tmp_path):
    repo = _scratch_repo(tmp_path)
    _commit_file(repo, "start.txt", "s\n", "root")
    _write_and_add(repo, FEATURE, "Feature: one\n")
    _git(repo, "commit", "-q", "-m", "scenario")
    _git(repo, "checkout", "-q", "-b", KEY)
    _commit_file(repo, "code.py", "x = 1\n", "branch work")
    _git(repo, "checkout", "-q", "main")
    _write_and_add(repo, FEATURE, "Feature: one, edited on main\n")
    _git(repo, "commit", "-q", "-m", "main edits the scenario")
    _git(repo, "checkout", "-q", KEY)
    _git(repo, "merge", "--no-ff", "-q", "-m", "merge main", "main")

    assert cd.Git().touched_paths(str(repo), _head(repo)) == []


def test_touched_paths_of_a_merge_resolved_differently_from_both_parents_lists_the_path(tmp_path):
    repo = _scratch_repo(tmp_path)
    _commit_file(repo, "start.txt", "s\n", "root")
    _write_and_add(repo, FEATURE, "Feature: base\n")
    _git(repo, "commit", "-q", "-m", "scenario")
    _git(repo, "checkout", "-q", "-b", KEY)
    _write_and_add(repo, FEATURE, "Feature: branch\n")
    _git(repo, "commit", "-q", "-m", "branch edits the scenario")
    _git(repo, "checkout", "-q", "main")
    _write_and_add(repo, FEATURE, "Feature: main\n")
    _git(repo, "commit", "-q", "-m", "main edits the scenario")
    _git(repo, "checkout", "-q", KEY)
    with pytest.raises(subprocess.CalledProcessError):
        _git(repo, "merge", "--no-ff", "-q", "-m", "merge main", "main")
    _write_and_add(repo, FEATURE, "Feature: neither parent\n")
    _git(repo, "commit", "-q", "--no-edit")

    assert cd.Git().touched_paths(str(repo), _head(repo)) == [FEATURE]


def test_touched_paths_of_a_rename_lists_the_old_and_the_new_path(tmp_path):
    repo = _scratch_repo(tmp_path)
    _commit_file(repo, "old/place.txt", "same text\nsame text\nsame text\n", "root")
    (repo / "new").mkdir()
    _git(repo, "mv", "old/place.txt", "new/place.txt")
    _git(repo, "commit", "-q", "-m", "move")
    moved = _head(repo)
    _git(repo, "rm", "-q", "new/place.txt")
    _git(repo, "commit", "-q", "-m", "delete")
    deleted = _head(repo)

    git = cd.Git()
    assert git.touched_paths(str(repo), moved) == ["new/place.txt", "old/place.txt"]
    assert git.touched_paths(str(repo), deleted) == ["new/place.txt"]


def test_touched_paths_of_a_root_commit_lists_its_files(tmp_path):
    repo = _scratch_repo(tmp_path)
    first = _commit_file(repo, "start.txt", "s\n", "first")

    assert cd.Git().touched_paths(str(repo), first) == ["start.txt"]


def test_touched_paths_of_an_unknown_sha_is_none_not_empty(tmp_path):
    repo = _scratch_repo(tmp_path)
    _commit_file(repo, "start.txt", "s\n", "first")

    assert cd.Git().touched_paths(str(repo), "0" * 40) is None


def test_fake_git_touched_paths_answers_empty_when_unseeded_and_none_when_seeded_none():
    git = FakeGit(touches={"seeded": ["a", "b"], "failing": None})

    assert git.touched_paths("/r", "seeded") == ["a", "b"]
    assert git.touched_paths("/r", "unseeded") == []
    assert git.touched_paths("/r", "failing") is None


# --- the close: the card half of QA's decision (Task 2) -----------------------------------------

NOT_BEHAVE_CARDS = [
    pytest.param(None, id="no-card"),
    pytest.param(_card("**Type:** software"), id="no-behave-line"),
    pytest.param(_card("**Behave:** behave", "**Behave:** none — x"), id="two-lines"),
    pytest.param(_card("**Behave:** none — a CLI with no user scenarios"), id="none"),
    pytest.param(_card("**Behave:** behave | none — <reason>"), id="stamped-value"),
    pytest.param(_card("**Behave:**"), id="empty-value"),
    pytest.param(_card("**Behave:** Behave"), id="other-case"),
]


@pytest.mark.parametrize("card", NOT_BEHAVE_CARDS)
def test_the_card_half_reads_what_qas_step_reads_for_every_card_that_does_not_say_behave(card):
    reading = cd.behave_card_reading(card)

    assert reading.says_behave is False
    assert reading.read == cd.qa_step_applies(card, QA_CHANGING_SPEC).read


@pytest.mark.parametrize("spec", [QA_CHANGING_SPEC, PRESERVING_SPEC, None])
def test_the_card_half_says_behave_only_on_a_behave_card_whatever_the_spec_says(spec):
    assert cd.behave_card_reading(_card("**Behave:** behave")).says_behave is True
    assert cd.behave_card_reading(_card("**Behave:** behave <!-- the call -->")).says_behave is True
    assert cd.qa_step_applies(_card("**Behave:** behave"), spec).applies is (spec == QA_CHANGING_SPEC)


def test_the_module_holds_exactly_two_lines_with_the_behave_label():
    source = (_TOOLS / "chain_development.py").read_text(encoding="utf-8")

    held = [line for line in source.splitlines() if "**Behave:**" in line]

    assert len(held) == 2, held


def test_disk_reader_behave_card_reads_mains_card_through_the_card_half():
    on_main = cd.DiskReader(files=FakeFiles({CARD_PATH: BEHAVE_CARD}), git=FakeGit())
    no_card = cd.DiskReader(files=FakeFiles(), git=FakeGit())

    assert on_main.behave_card(layout()).says_behave is True
    assert no_card.behave_card(layout()) == cd.BehaveCard(
        says_behave=False, read="no project.md on main")


# --- the close: its verdict (Task 3) ------------------------------------------------------------

def _scenarios_verdict(*, git, behave, places, environ) -> "cd.CloseVerdict":
    """The close's two scenario checks in its order, with the suite run between them left out."""
    refused = cd.close_refusal(git=git, places=places)
    if refused.refusal is not None:
        return refused
    return cd.close_behave(git=git, behave=behave, places=places, environ=environ)


CLOSE_TIP = "1a2b3c4" + "d" * 33
CLOSE_SHORT = "1a2b3c4"
DEVELOPER_ROLE_BODY = "developer: task 1\n\nRole: Developer\nSurface: Claude Code\n"
DEV_OLDER = "a1" * 20
DEV_NEWER = "b2" * 20
QA_ONLY = "c3" * 20
SCENARIO_FILE = f"{QA_FOLDER_REL}/features/summary.feature"
THE_FOLDER_IS_QAS = "close-refused — the scenario folder is QA's to change, and the developer changed it in "
FIVE_PASSED = reported(*((f"features/f{number}.feature:{number}", "passed") for number in range(5)))


def _close(*, commits=(), bodies=None, touches=None, report=FIVE_PASSED, tip: str | None = CLOSE_TIP,
           behave=None):
    """`close_verdict` over a scripted repository. `commits` are the `(sha, subject)` pairs of
    `main..<key>`, newest first. A world with no report hands a Behave that has none for the tip."""
    git = FakeGit(repos={QA_REPO: {KEY: list(commits)}}, bodies=bodies or {},
                  touches=touches or {}, tips={QA_REPO: {KEY: tip}} if tip else None)
    behave = behave or FakeBehave({(tip, None): (report, None)} if report is not None else {})
    verdict = _scenarios_verdict(git=git, behave=behave, places=qa_places(),
                                 environ=QA_ENVIRON)
    return verdict, behave


def test_a_developer_commit_touching_the_scenario_folder_is_refused_naming_its_sha_and_paths_and_runs_no_behave():
    verdict, behave = _close(
        commits=[(DEV_NEWER, "developer: task 2"), (DEV_OLDER, "developer: task 1")],
        bodies={DEV_NEWER: DEVELOPER_ROLE_BODY, DEV_OLDER: DEVELOPER_ROLE_BODY},
        touches={DEV_NEWER: [f"{QA_FOLDER_REL}/steps/summary_steps.py"],
                 DEV_OLDER: [SCENARIO_FILE, "src/summary.py"]},
        report=None)

    assert verdict.refusal == (
        f"{THE_FOLDER_IS_QAS}{DEV_NEWER[:7]} ({QA_FOLDER_REL}/steps/summary_steps.py); "
        f"{DEV_OLDER[:7]} ({SCENARIO_FILE}, src/summary.py)")
    assert verdict.commit == "" and verdict.scenarios == 0
    assert behave.calls == []


def test_a_qa_commit_touching_the_scenario_folder_is_no_refusal():
    verdict, behave = _close(commits=[(QA_ONLY, "qa: scenarios")], bodies={QA_ONLY: QA_ROLE_BODY},
                             touches={QA_ONLY: [SCENARIO_FILE]})

    assert verdict.refusal is None
    assert behave.calls == [(CLOSE_TIP, None)]


@pytest.mark.parametrize("paths, outcome", [
    pytest.param([], "passes", id="clean-merge-lists-nothing"),
    pytest.param(["src/summary.py"], "passes", id="folder-not-listed"),
    pytest.param([SCENARIO_FILE], "refused", id="resolution-differs-from-both-parents"),
    pytest.param([f"{QA_FOLDER_REL}/features/old.feature", "elsewhere/old.feature"], "refused",
                 id="old-path-of-a-rename"),
    pytest.param([f"{QA_FOLDER_REL}/features/gone.feature"], "refused", id="deleted-path"),
    pytest.param(None, "unreadable", id="git-could-not-answer"),
])
def test_a_developer_merge_commit_is_a_touch_only_where_git_lists_a_folder_path(paths, outcome):
    verdict, behave = _close(commits=[(DEV_NEWER, "Merge main")],
                             bodies={DEV_NEWER: DEVELOPER_ROLE_BODY}, touches={DEV_NEWER: paths})

    if outcome == "passes":
        assert verdict.refusal is None
    elif outcome == "refused":
        assert verdict.refusal.startswith(THE_FOLDER_IS_QAS + DEV_NEWER[:7])
        assert behave.calls == []
    else:
        assert verdict.refusal == (
            f"behave-unavailable — git could not list the paths commit {DEV_NEWER[:7]} changed "
            f"in {QA_REPO}")
        assert behave.calls == []


@pytest.mark.parametrize("path, touches", [
    (QA_FOLDER_REL, True), (f"{QA_FOLDER_REL}/x", True), (f"{QA_FOLDER_REL}-old/x", False),
    (f"{QA_FOLDER_REL}.txt", False), ("src/.behave/x", False)])
def test_a_path_equal_to_the_folder_or_below_it_touches_it_and_a_sibling_prefix_does_not(
        path, touches):
    verdict, _ = _close(commits=[(DEV_NEWER, "developer: task 1")],
                        bodies={DEV_NEWER: DEVELOPER_ROLE_BODY}, touches={DEV_NEWER: [path]})

    assert (verdict.refusal is not None) is touches


def test_the_developer_commit_check_runs_before_behave_so_a_run_over_altered_scenarios_never_decides():
    failing = reported((SCENARIO_FILE, "failed"))
    verdict, behave = _close(commits=[(DEV_NEWER, "developer: task 1")],
                             bodies={DEV_NEWER: DEVELOPER_ROLE_BODY},
                             touches={DEV_NEWER: [SCENARIO_FILE]}, report=failing)

    assert verdict.refusal.startswith(THE_FOLDER_IS_QAS)
    assert behave.calls == []


def test_a_refusal_the_check_can_make_beats_a_commit_it_could_not_read():
    verdict, _ = _close(
        commits=[(DEV_NEWER, "developer: task 2"), (DEV_OLDER, "developer: task 1")],
        bodies={DEV_NEWER: DEVELOPER_ROLE_BODY, DEV_OLDER: DEVELOPER_ROLE_BODY},
        touches={DEV_NEWER: None, DEV_OLDER: [SCENARIO_FILE]}, report=None)

    assert verdict.refusal == f"{THE_FOLDER_IS_QAS}{DEV_OLDER[:7]} ({SCENARIO_FILE})"


def test_all_passed_scenarios_pass_with_their_count_and_the_cloned_short_tip():
    verdict, behave = _close()

    assert verdict == cd.CloseVerdict(refusal=None, commit=CLOSE_TIP, scenarios=5)
    assert verdict.commit[:behave_run.SHORT_HASH_LENGTH] == CLOSE_SHORT
    assert behave.calls == [(CLOSE_TIP, None)]
    assert behave.arguments == [{"repo": QA_REPO, "folder": QA_FOLDER_REL, "environ": QA_ENVIRON}]


@pytest.mark.parametrize("word", ["failed", "skipped", "undefined", "a word nobody listed"])
def test_every_status_but_passed_is_close_red_naming_each_location_and_status_in_report_order(word):
    report = reported(("features/a.feature:1", "passed"), ("features/b.feature:12", word),
                      ("features/c.feature:3", "passed"), ("features/d.feature:4", "failed"))

    verdict, _ = _close(report=report)

    assert verdict.refusal == f"close-red — features/b.feature:12: {word}, features/d.feature:4: failed"
    assert verdict.commit == CLOSE_TIP and verdict.scenarios == 4


def test_behave_unavailable_no_branch_tip_and_no_scenario_each_stop_with_their_own_word():
    reason = "uv run --locked behave, exit 127, uv: command not found"

    unavailable, _ = _close(report=not_reported(reason))
    no_tip, behave = _close(tip=None, report=None)
    no_scenario, _ = _close(report=reported())

    assert unavailable.refusal == f"behave-unavailable — {reason}"
    assert no_tip.refusal == f"behave-unavailable — no branch {KEY} in {QA_REPO}"
    assert behave.calls == []
    assert no_scenario.refusal == (
        f"close-red — Behave reported no scenario in the scenario folder at {CLOSE_SHORT}")


def test_the_close_and_qas_base_run_read_one_failing_report_the_same_way():
    failing = reported(("features/a.feature:1", "passed"), ("features/b.feature:2", "failed"),
                       ("features/c.feature:3", "skipped"))
    qa = QaWorld(base=failing, commits=[], record=False).verdict().refusal

    close, _ = _close(report=failing)

    assert qa.startswith("main is red — ")
    assert close.refusal.startswith("close-red — ")
    assert close.refusal.removeprefix("close-red — ") == qa.removeprefix("main is red — ")


@pytest.mark.parametrize("report", [FIVE_PASSED, reported((SCENARIO_FILE, "failed"))],
                         ids=["green", "failing"])
def test_a_developer_subject_a_saved_red_note_and_a_tdd_lane_change_no_verdict(report):
    body = DEVELOPER_ROLE_BODY + "\nTask 1 red saved as abc1234 — the tests it holds\nLane: TDD\n"
    plain, _ = _close(report=report)

    noted, _ = _close(commits=[(DEV_NEWER, "developer: task 1 slug — red")],
                      bodies={DEV_NEWER: body}, report=report)

    assert noted == plain


def test_a_close_never_stops_for_a_missing_qa_red_commit_or_record():
    verdict, _ = _close(commits=[(DEV_NEWER, "developer: task 1")],
                        bodies={DEV_NEWER: DEVELOPER_ROLE_BODY})

    assert verdict.refusal is None and verdict.scenarios == 5


# --- the close: on a real repository (Task 4) ---------------------------------------------------

import test_behave_run as behave_fixtures  # noqa: E402 — the starter's real lock and scenarios

REAL_DEVELOPER_BODY = "developer: task 1\n\nRole: Developer\n"
THE_REAL_FEATURES = {"passing.feature": behave_fixtures.PASSING_FEATURE}


class RealClose:
    """A real product repository holding a scenario folder on the starter's `pyproject.toml` and
    `uv.lock`, a change branch checked out in its own worktree, and the real `Git` and
    `ThrowawayBehave` that read them. Nothing here is a fake."""

    def __init__(self, tmp_path: Path, features: dict[str, str],
                 steps: str = behave_fixtures.STEP):
        self.home = tmp_path / "home"
        self.home.mkdir()
        self.parent = tmp_path / "scratch-parent"
        self.parent.mkdir()
        self.repo = behave_fixtures._make_repo(
            tmp_path / "product", behave_fixtures._scenario_folder(features, steps))
        self.worktree = tmp_path / "worktrees" / KEY
        _git(self.repo, "worktree", "add", "-q", "-b", KEY, str(self.worktree), "main")

    def commit_on_branch(self, files: dict[str, str], body: str) -> None:
        behave_fixtures._write(self.worktree, files)
        _git(self.worktree, "add", "-A")
        _git(self.worktree, "commit", "-q", "-m", "work", "-m", body)

    def readings(self) -> tuple:
        """What CP-1388 reads: status and HEAD, in the main checkout and in the worktree."""
        return tuple((_git(root, "status", "--porcelain", "--untracked-files=all"),
                      _git(root, "rev-parse", "HEAD")) for root in (self.repo, self.worktree))

    def verdict(self) -> "cd.CloseVerdict":
        return _scenarios_verdict(
            git=cd.Git(), behave=behave_run.ThrowawayBehave(temp_parent=str(self.parent)),
            places={"repo": str(self.repo), "worktree": str(self.worktree), "branch": KEY,
                    "scenario_folder": str(self.worktree / QA_FOLDER_REL),
                    "record": str(self.worktree / "qa_record.md")},
            environ=behave_fixtures._environ(self.home))

    def run_leaving_it_as_it_was(self) -> "cd.CloseVerdict":
        before = self.readings()
        verdict = self.verdict()
        assert self.readings() == before
        assert list(self.parent.iterdir()) == []
        return verdict


def test_the_close_passes_on_all_green_scenarios_in_a_real_repository_and_leaves_it_as_it_found_it(
        tmp_path):
    world = RealClose(tmp_path, THE_REAL_FEATURES)
    world.commit_on_branch({"src/code.py": "x = 1\n"}, REAL_DEVELOPER_BODY)

    verdict = world.run_leaving_it_as_it_was()

    assert verdict.refusal is None
    assert verdict.scenarios == 1
    assert verdict.commit == _git(world.worktree, "rev-parse", "HEAD")


def test_the_close_stops_close_red_on_a_planted_failing_scenario_and_leaves_the_repository_as_it_was(
        tmp_path):
    steps = behave_fixtures.STEP + "\n\n" + behave_fixtures.FAILING_STEP
    world = RealClose(tmp_path, {**THE_REAL_FEATURES,
                                 "failing.feature": behave_fixtures.FAILING_FEATURE}, steps)
    world.commit_on_branch({"src/code.py": "x = 1\n"}, REAL_DEVELOPER_BODY)

    verdict = world.run_leaving_it_as_it_was()

    assert verdict.refusal == "close-red — features/failing.feature:3: failed"
    assert verdict.scenarios == 2


def test_the_close_refuses_a_developer_commit_that_touches_the_scenario_folder_on_a_real_branch(
        tmp_path):
    world = RealClose(tmp_path, THE_REAL_FEATURES)
    world.commit_on_branch(
        {f"{QA_FOLDER_REL}/features/passing.feature": "Feature: Edited\n"}, REAL_DEVELOPER_BODY)

    verdict = world.run_leaving_it_as_it_was()

    edited = _git(world.worktree, "rev-parse", "HEAD")
    assert verdict.refusal == (
        f"{THE_FOLDER_IS_QAS}{edited[:7]} ({QA_FOLDER_REL}/features/passing.feature)")


def test_no_close_test_is_skipped_or_marked_to_skip_or_expected_to_fail():
    source = Path(__file__).read_text(encoding="utf-8")
    close_tests = ast.parse(source[source.index("# --- the close:"):])

    skips = {node.attr for node in ast.walk(close_tests)
             if isinstance(node, ast.Attribute) and node.attr in {"skip", "skipif", "xfail"}}

    assert skips == set()


# --- the close in the engine's launch door (Task 5) ---------------------------------------------

CLOSE_PASS_LINE = f"close passed — Test command: none; 5 scenarios passed at {CLOSE_SHORT}"
CLOSE_NONE_READ = "**Behave:** none — a CLI with no user scenarios"
CLOSE_DEVELOPER = "d3" * 20
THE_AUDIT_RUNS = [f"audit-{skill}" for skill in PRODUCERS]
CLOSE_STOPPED = "stopped at close: "
_NEVER_LAUNCHED = ("red-behaviour", "dependency-repair", "development-audit", "tobiishi-seal")


def _give_the_close_its_report(walk: Walk, report=FIVE_PASSED, tip: str = CLOSE_TIP) -> None:
    """The branch tip the close clones, and the report Behave gives for it."""
    walk.git.tips.setdefault(QA_REPO, {})[KEY] = tip
    walk.behave.table[(tip, None)] = (report, None)


def _a_developer_commit_touching(walk: Walk, paths: list[str]) -> None:
    """A `Role: Developer` commit on the change branch in the product's repository, newest first,
    which git lists `paths` for."""
    held = [*walk.git.commits.get(KEY, [])]
    walk.git.repos[QA_REPO] = {KEY: [(CLOSE_DEVELOPER, "developer: task 1 parse"), *held]}
    walk.git.bodies[CLOSE_DEVELOPER] = DEVELOPER_ROLE_BODY
    walk.git.touches[CLOSE_DEVELOPER] = paths


def _walk_to_security(card: str | None = BEHAVE_CARD, spec: str = PRESERVING_SPEC, *,
                      report=FIVE_PASSED, tip: str = CLOSE_TIP, setup=None) -> Walk:
    """A walk through every step before `security`, whose run is pending: the card on `main` as
    given, the close's tip and report for it, and `setup` applied last."""
    walk = Walk(before_start=lambda started: _prepare(started, card, report, tip))
    land(walk.files, walk.git, "specs")
    walk.files.write_text(f"{BRANCH_CHANGE}/change_spec.md", spec)
    _commit_a_review_that_found_none(walk.files, walk.git)
    walk.advance("specs")
    for step_id in ("design", "plan", "implementation", "changelog", "code-integrity"):
        land(walk.files, walk.git, step_id)
        walk.advance(step_id)
    if setup is not None:
        setup(walk)
    return walk


def _prepare(walk: Walk, card: str | None, report, tip: str) -> None:
    if card is None:
        walk.files.remove(CARD_PATH)
    else:
        walk.files.write_text(CARD_PATH, card)
    _give_the_close_its_report(walk, report, tip)


def _security_lands(walk: Walk) -> Walk:
    land(walk.files, walk.git, "security")
    walk.advance("security")
    return walk


def _close_line_before_the_first_audit(walk: Walk, line: str) -> bool:
    history = walk.state["history"]
    return line in history and history.index(line) < history.index(f"launched {THE_AUDIT_RUNS[0]}")


def test_the_close_runs_after_security_and_before_the_first_audit_launch():
    walk = _security_lands(_walk_to_security())

    assert walk.behave.calls == [(CLOSE_TIP, None)]
    assert _close_line_before_the_first_audit(walk, CLOSE_PASS_LINE)
    assert walk.skills_launched[-4:] == ["development-audit"] * 4
    assert [line for line in walk.state["history"] if line.startswith("launched audit-")] == [
        f"launched {run}" for run in THE_AUDIT_RUNS]
    assert walk.state["close_passed"] is True


def test_a_behave_card_beside_a_preserving_spec_runs_the_close_at_the_branch_tip_over_the_scenario_folder():
    walk = _security_lands(_walk_to_security(BEHAVE_CARD, PRESERVING_SPEC))

    assert "red-behaviour" not in walk.skills_launched
    assert walk.behave.calls == [(CLOSE_TIP, None)]
    assert [argument["folder"] for argument in walk.behave.arguments] == [QA_FOLDER_REL]


def test_a_none_card_close_passes_launching_running_and_writing_nothing():
    walk, landed = _walk_to_the_seal(NONE_CARD, "# Change Spec\n\n**Behaviour:** changing\n")

    assert f"close passed — Test command: none; {CLOSE_NONE_READ}" in walk.state["history"]
    assert walk.behave.calls == []
    assert walk.places_calls == []
    assert _written_beyond(walk, landed) == set()
    assert walk.skills_launched == TODAYS_SKILLS


def _suiteless(*lines: str) -> str:
    """A card on `main` for a product with no suite, holding `lines` beside that."""
    return _card("**Test command:** none", *lines)


CLOSE_NOT_BEHAVE_CARDS = [
    pytest.param(NONE_CARD, id="none"),
    pytest.param(_suiteless("**Behave:** behave", "**Behave:** behave"), id="two-lines"),
    pytest.param(_suiteless("**Type:** software"), id="no-line"),
    pytest.param(_suiteless("**Behave:** maybe"), id="another-value"),
]
@pytest.mark.parametrize("card", CLOSE_NOT_BEHAVE_CARDS)
def test_every_card_that_does_not_say_behave_passes_the_close_with_qas_step_words_for_that_card(card):
    walk = _security_lands(_walk_to_security(card))

    read = cd.qa_step_applies(card, None).read
    assert f"close passed — Test command: none; {read}" in walk.state["history"]
    assert walk.behave.calls == []
    assert walk.skills_launched[-4:] == ["development-audit"] * 4


def test_a_walk_started_at_audit_runs_the_close_before_any_audit_launch_and_a_stop_ends_it_without_the_audit():
    walk = _security_lands(_walk_to_security())
    audits_before = walk.skills_launched.count("development-audit")
    walk.engine().stop(STOP_AT)
    _give_the_close_its_report(walk, reported((f"{SCENARIO_FILE}:3", "failed")))

    start(walk.engine())

    assert walk.behave.calls == [(CLOSE_TIP, None), (CLOSE_TIP, None)]
    assert walk.state["ended"] == "halted"
    assert walk.state["ended_reason"].startswith(f"{CLOSE_STOPPED}close-red — ")
    assert walk.skills_launched.count("development-audit") == audits_before


def test_a_walk_entered_at_seal_runs_the_close_before_the_seal_is_launched():
    def audited(walk: Walk) -> None:
        walk.files.write_text(CARD_PATH, BEHAVE_CARD)
        _give_the_close_its_report(walk)

    walk = Walk(through="audit", before_start=audited)

    assert walk.behave.calls == [(CLOSE_TIP, None)]
    assert walk.skills_launched == ["tobiishi-seal"]
    assert walk.state["history"].index(CLOSE_PASS_LINE) < walk.state["history"].index(
        "launched seal")


def test_no_verdict_survives_a_walk_and_a_state_without_close_passed_loads_false():
    walk = _security_lands(_walk_to_security())
    assert walk.state["close_passed"] is True
    walk.engine().stop(STOP_AT)

    start(walk.engine())

    assert walk.behave.calls == [(CLOSE_TIP, None), (CLOSE_TIP, None)]
    older = {name: value for name, value in walk.state.items() if name != "close_passed"}
    assert cd.WalkState.from_json(older).close_passed is False


def test_an_unforced_walk_whose_provider_file_has_no_close_entry_is_not_refused_and_describe_runs_no_behave():
    assert not [step for step in cd.WALK_STEPS + cd.CHANGE_STEPS if step.id == "close"]
    files, git = _through("security")
    disk = FakeFiles({**files, CARD_PATH: BEHAVE_CARD})
    git.tips.setdefault(QA_REPO, {})[KEY] = CLOSE_TIP
    behave, processes = FakeBehave({(CLOSE_TIP, None): (FIVE_PASSED, None)}), FakeProcesses()

    plan = describe(build(disk, git=git, behave=behave, processes=processes))

    assert plan.entry == "audit"
    assert behave.calls == []
    start(build(disk, git=git, behave=behave, processes=processes))
    assert processes.launched[-1][1] == "development-audit"


def test_a_developer_commit_touching_the_scenario_folder_halts_the_walk_at_the_close_naming_it():
    walk = _security_lands(_walk_to_security(
        setup=lambda held: _a_developer_commit_touching(held, [SCENARIO_FILE])))

    assert walk.state["ended"] == "halted"
    assert walk.state["ended_reason"] == (
        f"{CLOSE_STOPPED}{THE_FOLDER_IS_QAS}{CLOSE_DEVELOPER[:7]} ({SCENARIO_FILE})")
    assert walk.behave.calls == []
    assert "development-audit" not in walk.skills_launched


def test_a_plan_ordering_a_scenario_edit_changes_nothing_about_the_refusal():
    def ordering(held: Walk) -> None:
        _a_developer_commit_touching(held, [SCENARIO_FILE])
        held.files.write_text(f"{BRANCH_CHANGE}/tl_instruction.md",
                              f"### Task 3: Edit {SCENARIO_FILE} to match the new rule\n")

    walk = _security_lands(_walk_to_security(setup=ordering))

    assert walk.state["ended_reason"] == (
        f"{CLOSE_STOPPED}{THE_FOLDER_IS_QAS}{CLOSE_DEVELOPER[:7]} ({SCENARIO_FILE})")
    assert walk.behave.calls == []


def test_a_green_close_with_no_qa_commit_or_record_seals_and_names_no_qa_artifact():
    walk, _ = _walk_to_the_seal(BEHAVE_CARD, PRESERVING_SPEC)

    said = " ".join([*walk.notifier.messages, *walk.state["history"]]).lower()
    assert walk.state["ended"] == "sealed"
    assert "qa_record" not in said and "qa-record" not in said and "red commit" not in said


_BROKEN_PRODUCT = cd.development_path.ToolError("no-worktree", "no worktree for the change")


@pytest.mark.parametrize("word, setup, report, error", [
    pytest.param("close-refused", lambda held: _a_developer_commit_touching(held, [SCENARIO_FILE]),
                 FIVE_PASSED, None, id="close-refused"),
    pytest.param("close-red", None, reported((f"{SCENARIO_FILE}:3", "failed")), None, id="close-red"),
    pytest.param("behave-unavailable", None, not_reported("uv exited 1: no uv"), None,
                 id="behave-unavailable-no-report"),
    pytest.param("behave-unavailable", None, FIVE_PASSED, _BROKEN_PRODUCT,
                 id="behave-unavailable-path-tool"),
])
def test_each_close_stop_ends_the_walk_halted_at_the_close_and_launches_nothing_else(
        word, setup, report, error):
    walk = _walk_to_security(report=report, setup=setup)
    walk.places_error = error

    _security_lands(walk)

    assert walk.state["ended"] == "halted"
    assert walk.state["ended_reason"].startswith(f"{CLOSE_STOPPED}{word}")
    assert not set(_NEVER_LAUNCHED) & set(walk.skills_launched)
    assert _launches_holding_the_verdict(walk) == []
    assert not [path for path in walk.files.files if path.endswith("halt_report.md")]
    assert walk.notifier.messages[-1].endswith(walk.state["ended_reason"])
    assert walk.state["pending"] == {}
    if error is not None:
        assert walk.state["ended_reason"] == (
            f"{CLOSE_STOPPED}behave-unavailable — {error.message}")


def test_a_walk_that_paused_twice_then_closed_passes_the_close_on_green_scenarios():
    def paused(walk: Walk) -> None:
        pauses = [(f"p{after}", f"developer: {KEY} — implementation paused after task {after}")
                  for after in (4, 2)]
        walk.git.repos[QA_REPO] = {KEY: [*pauses, *walk.git.commits.get(KEY, [])]}
        for sha, _subject in pauses:
            walk.git.bodies[sha] = DEVELOPER_ROLE_BODY

    walk = _security_lands(_walk_to_security(setup=paused))

    assert CLOSE_PASS_LINE in walk.state["history"]
    assert walk.state["ended"] is None


def test_the_developers_missing_red_commit_halt_is_where_it_was():
    walk = _shape_walk(_TDD_ONE, [_task(1, slug="parse")])

    assert walk.state["ended_reason"] == f"{_MISSING_RED} — task 1"
    assert walk.behave.calls == []


# --- the close's line, handed to the seal launch alone (CP-1393 to CP-1398) -----------------------

STALE_LINE = "close passed — 9 scenarios passed at 0ld0000"


# Named by its literal, so the guards below run on the code before this change too; the next test
# pins the engine's constant to it.
VERDICT_VARIABLE = "KENSAIAPP_CLOSE_VERDICT"


def test_the_engine_names_the_variable_the_seal_reads():
    assert cd.CLOSE_VERDICT_VARIABLE == VERDICT_VARIABLE


def _seal_launches(walk: Walk) -> list[dict]:
    return [call for call in walk.processes.calls if call["argv"][1:2] == ["tobiishi-seal"]]


def _launches_holding_the_verdict(walk: Walk) -> list[str]:
    """The skill each launch that carried the variable was for."""
    return [call["argv"][1] for call in walk.processes.calls
            if VERDICT_VARIABLE in call["env"]]


def test_a_behave_card_walk_hands_the_seal_the_closes_line_and_no_other_launch():
    walk, landed = _walk_to_the_seal(BEHAVE_CARD, PRESERVING_SPEC)

    (seal,) = _seal_launches(walk)
    assert seal["env"][VERDICT_VARIABLE] == CLOSE_PASS_LINE
    assert CLOSE_PASS_LINE in walk.state["history"]
    assert _launches_holding_the_verdict(walk) == ["tobiishi-seal"]
    assert not [path for path in _written_beyond(walk, landed) if "close_verdict" in path]


def test_a_one_scenario_close_hands_the_singular_line():
    one = reported(("features/f0.feature:1", "passed"))

    def audited(walk: Walk) -> None:
        walk.files.write_text(CARD_PATH, BEHAVE_CARD)
        _give_the_close_its_report(walk, one)

    walk = Walk(through="audit", before_start=audited)

    (seal,) = _seal_launches(walk)
    assert seal["env"][VERDICT_VARIABLE] == (
        f"close passed — Test command: none; 1 scenario passed at {CLOSE_SHORT}")


def test_a_reentered_walk_hands_its_own_close_never_an_earlier_one():
    tip_a, tip_b = "aaaaaaa" + "1" * 33, "bbbbbbb" + "2" * 33

    def audited(walk: Walk) -> None:
        walk.files.write_text(CARD_PATH, BEHAVE_CARD)
        _give_the_close_its_report(walk, tip=tip_a)

    walk = Walk(through="audit", before_start=audited)
    first = len(walk.processes.calls)
    walk.engine().stop(STOP_AT)
    _give_the_close_its_report(walk, tip=tip_b)

    start(walk.engine())

    second = [call for call in walk.processes.calls[first:]
              if call["argv"][1:2] == ["tobiishi-seal"]]
    assert [call["env"][VERDICT_VARIABLE] for call in second] == [
        "close passed — Test command: none; 5 scenarios passed at bbbbbbb"]
    assert not [call for call in walk.processes.calls[first:]
                if "aaaaaaa" in " ".join(call["env"].values())]


@pytest.mark.parametrize("card", CLOSE_NOT_BEHAVE_CARDS)
def test_a_walk_on_a_card_that_does_not_say_behave_hands_the_seal_nothing(card):
    walk, _ = _walk_to_the_seal(card, "# Change Spec\n\n**Behaviour:** changing\n")

    assert walk.state["ended"] == "sealed"
    assert _launches_holding_the_verdict(walk) == []


def test_a_stale_inherited_variable_is_dropped_from_every_launch_but_the_seals_own_line():
    inherited = {"PATH": "/usr/bin", VERDICT_VARIABLE: STALE_LINE}

    none_walk, _ = _walk_to_the_seal(NONE_CARD, "# Change Spec\n\n**Behaviour:** changing\n",
                                     inherited)
    behave_walk, _ = _walk_to_the_seal(BEHAVE_CARD, PRESERVING_SPEC, inherited)

    assert _launches_holding_the_verdict(none_walk) == []
    assert _launches_holding_the_verdict(behave_walk) == ["tobiishi-seal"]
    (seal,) = _seal_launches(behave_walk)
    assert seal["env"][VERDICT_VARIABLE] == CLOSE_PASS_LINE


def test_the_end_hook_and_the_sweep_launch_drop_the_variable():
    walk = HookedWalk(environ={"PATH": "/usr/bin", VERDICT_VARIABLE: STALE_LINE})
    land(walk.files, walk.git, "seal")
    walk.engine().advance("seal", "completed")
    swept = _owed_walk(environ={"PATH": "/usr/bin", VERDICT_VARIABLE: STALE_LINE})
    swept.advance("specs")

    (sweep,) = _sweep_launches(swept)
    assert VERDICT_VARIABLE not in walk.hook_calls[0]["env"]
    assert VERDICT_VARIABLE not in sweep["env"]
    assert sweep["env"]["PATH"] == "/usr/bin"


def test_close_record_round_trips_the_walk_state_and_survives_an_advance():
    walk, _ = _walk_to_the_seal(BEHAVE_CARD, PRESERVING_SPEC)

    state = cd.WalkState.from_json(walk.state)
    older = {name: value for name, value in walk.state.items() if name != "close_record"}

    assert state.close_record == CLOSE_PASS_LINE
    assert state.to_json()["close_record"] == CLOSE_PASS_LINE
    assert cd.WalkState.from_json(older).close_record == ""
    assert _seal_launches(walk)[0]["env"][VERDICT_VARIABLE] == CLOSE_PASS_LINE


# --- the close: cases the integrity review added ------------------------------------------------

# Two scenario paths git writes in quotes unless told not to: one outside ASCII, one holding a
# double quote. CP-1381 stops on any path under the scenario folder, so the port names each as the
# repository does.
QUOTED_BY_GIT = [f"{QA_FOLDER_REL}/features/naïve.feature", f'{QA_FOLDER_REL}/features/say "hi".feature']


class _TouchedPathsContract:
    """The git port's `touched_paths`, stated once and run against the real adapter and against
    `FakeGit` (`testing_doctrine.md` § A fake is verified against its port's contract). Not
    collected itself: its name does not start with `Test`."""

    def port(self, tmp_path: Path) -> tuple[object, str, dict[str, str]]:
        """The port, the repository to ask it about, and three commits: `edit` touches
        `QUOTED_BY_GIT` and `src/code.py`, `empty` touches nothing, `unreadable` is one git
        cannot read."""
        raise NotImplementedError

    def test_a_commit_lists_every_path_it_touches_as_the_repository_names_it(self, tmp_path):
        git, where, commits = self.port(tmp_path)

        assert git.touched_paths(where, commits["edit"]) == [*QUOTED_BY_GIT, "src/code.py"]

    def test_a_commit_that_touches_nothing_lists_nothing(self, tmp_path):
        git, where, commits = self.port(tmp_path)

        assert git.touched_paths(where, commits["empty"]) == []

    def test_a_commit_git_cannot_read_is_none_not_empty(self, tmp_path):
        git, where, commits = self.port(tmp_path)

        assert git.touched_paths(where, commits["unreadable"]) is None


class TestTheRealGitKeepsTheTouchedPathsContract(_TouchedPathsContract):
    def port(self, tmp_path: Path) -> tuple[object, str, dict[str, str]]:
        repo = _scratch_repo(tmp_path)
        _commit_file(repo, "start.txt", "s\n", "root")
        for name in (*QUOTED_BY_GIT, "src/code.py"):
            _write_and_add(repo, name, "x\n")
        _git(repo, "commit", "-q", "-m", "edit")
        edit = _head(repo)
        _git(repo, "commit", "-q", "--allow-empty", "-m", "empty")
        return cd.Git(), str(repo), {"edit": edit, "empty": _head(repo), "unreadable": "0" * 40}


class TestFakeGitKeepsTheTouchedPathsContract(_TouchedPathsContract):
    def port(self, tmp_path: Path) -> tuple[object, str, dict[str, str]]:
        edit, empty, unreadable = "e" * 40, "f" * 40, "9" * 40
        fake = FakeGit(touches={edit: [*QUOTED_BY_GIT, "src/code.py"], unreadable: None})
        return fake, str(tmp_path), {"edit": edit, "empty": empty, "unreadable": unreadable}


def test_the_close_refuses_a_developer_commit_touching_a_scenario_path_git_would_quote(tmp_path):
    world = RealClose(tmp_path, THE_REAL_FEATURES)
    world.commit_on_branch({QUOTED_BY_GIT[0]: behave_fixtures.PASSING_FEATURE},
                           REAL_DEVELOPER_BODY)

    verdict = world.run_leaving_it_as_it_was()

    edited = _git(world.worktree, "rev-parse", "HEAD")
    assert verdict.refusal == f"{THE_FOLDER_IS_QAS}{edited[:7]} ({QUOTED_BY_GIT[0]})"


@pytest.mark.parametrize("card, line, calls", [
    pytest.param(BEHAVE_CARD, CLOSE_PASS_LINE, [(CLOSE_TIP, None)], id="behave-card"),
    pytest.param(NONE_CARD, f"close passed — Test command: none; {CLOSE_NONE_READ}", [],
                 id="none-card"),
])
def test_a_walk_reaching_the_audit_and_the_seal_runs_the_close_once_in_front_of_the_audit(
        card, line, calls):
    walk, _ = _walk_to_the_seal(card, PRESERVING_SPEC)

    history = walk.state["history"]
    assert walk.behave.calls == calls
    assert [said for said in history if said.startswith("close passed — ")] == [line]
    assert history.index(line) < history.index(f"launched {THE_AUDIT_RUNS[0]}")
    assert walk.state["ended"] == "sealed"


def _walk_table_entered_at(entry: str, report) -> tuple[object, FakeBehave, FakeProcesses]:
    """A start over `WALK_STEPS` that enters at `entry` on a `behave` card, its close's tip and
    report seeded."""
    disk, git = _entering_at(entry, cd.WALK_STEPS)
    disk[CARD_PATH] = BEHAVE_CARD
    git.tips.setdefault(QA_REPO, {})[KEY] = CLOSE_TIP
    behave, processes = FakeBehave({(CLOSE_TIP, None): (report, None)}), FakeProcesses()
    engine = build(FakeFiles(disk), git=git, behave=behave, processes=processes,
                   steps=cd.WALK_STEPS)
    start(engine)
    return engine, behave, processes


@pytest.mark.parametrize("entry, launched", [("audit", "development-audit"),
                                             ("seal", "tobiishi-seal")])
def test_the_walk_table_runs_the_close_in_front_of_its_audit_and_its_seal(entry, launched):
    engine, behave, processes = _walk_table_entered_at(entry, FIVE_PASSED)

    assert behave.calls == [(CLOSE_TIP, None)]
    assert CLOSE_PASS_LINE in engine.store.raw()["history"]
    assert processes.launched[-1][1] == launched


def test_a_close_stop_on_the_walk_table_ends_the_walk_with_no_audit_launched():
    engine, behave, processes = _walk_table_entered_at(
        "audit", reported((f"{SCENARIO_FILE}:3", "failed")))

    state = engine.store.raw()
    assert behave.calls == [(CLOSE_TIP, None)]
    assert state["ended"] == "halted"
    assert state["ended_reason"] == f"{CLOSE_STOPPED}close-red — {SCENARIO_FILE}:3: failed"
    assert not [call for call in processes.launched if call[1] == "development-audit"]


# --- the carry creates what is missing: the three renderers (CP-1425, CP-1427, CP-1429) ----------

_TEMPLATES_DIR = _REPO / "core" / "templates" / "product-templates"
_WIDGET_TEMPLATE = """---
version: "1.0.0"
---
<!-- header comment
## 9. A heading inside a comment -->

# Widget open issues — <product name>

<!-- a note between the title and the preamble -->

> Companion to `widget.md`.
> Second line.

---

## 1. Open issues

### 1.1 <the question, in one line>
- **Answer:** <the owner fills this in>

<!-- add 1.2 as needed -->

## 2. Raised from downstream — an item raised later

<Not a question. Guidance for the run that authors a companion.>

### 2.1 <an example item>
- **Raised by:** <seat>

**How it closes.** Folded.
"""
_X_ITEM = "### 3.2 X\n\nThe x record.\n"
_Y_ITEM = "### 3.3 Y\n\nThe y record.\n"
_WIDGET_RAISED = "## 2. Raised from downstream — an item raised later"
_ARCHITECTURE_TEXT = ("# Architecture open issues\n\n## 2. Open questions\n\n### 2.1 Z\n\n"
                      "Something else.\n")
_ARCHITECTURE_RAISED = ("## 3. Raised from downstream — an item from a seat that did not write "
                        "these records")


def _created(blocks=(_X_ITEM,), template: str = _WIDGET_TEMPLATE, project: str = "tools") -> str:
    return cd._companion_from_template(template, project, list(blocks))


def test_created_companion_title_token_is_replaced_by_the_project():
    assert _created().splitlines()[0] == "# Widget open issues — tools"


def test_created_companion_keeps_the_preamble_between_the_title_and_the_first_section():
    assert _created().startswith(
        "# Widget open issues — tools\n\n> Companion to `widget.md`.\n> Second line.\n\n---\n\n"
        "## 1. Open issues\n")


def test_created_companion_lists_every_section_heading_in_the_templates_order():
    headings = [line for line in _created().splitlines() if line.startswith("## ")]

    assert headings == ["## 1. Open issues", _WIDGET_RAISED]


def test_created_companion_writes_none_under_each_non_raised_section():
    assert "## 1. Open issues\n\nNone.\n\n" + _WIDGET_RAISED in _created()
    assert _created().count("None.") == 1


def test_created_companion_holds_the_carried_items_under_the_raised_section_in_the_given_order():
    created = _created([_X_ITEM.replace("\n", "\r\n"), _Y_ITEM])

    assert created.endswith(f"{_WIDGET_RAISED}\n\n{_X_ITEM}\n{_Y_ITEM}")
    assert "\r" not in created


def test_created_companion_drops_the_frontmatter_the_comments_the_example_items_and_the_guidance():
    created = _created()

    for dropped in ("version:", "<!--", "header comment", "a note between", "### 1.1", "### 2.1",
                    "<the question", "<Not a question", "Guidance", "How it closes",
                    "**Answer:**", "<product name>"):
        assert dropped not in created


def test_created_companion_separates_blocks_by_one_blank_line_and_ends_with_one_newline():
    created = _created([_X_ITEM, _Y_ITEM])

    assert "\n\n\n" not in created
    assert created.endswith("The y record.\n")
    assert not created.endswith("\n\n")
    assert _created([]) == _created([]).rstrip("\n") + "\n"


def test_raised_heading_is_the_first_visible_heading_containing_raised_from_downstream():
    template = ("<!-- ## 1. Raised from downstream — in a comment -->\n## 2. Other\n"
                f"{_WIDGET_RAISED}\n## 4. Raised from downstream — a second\n")

    assert cd._raised_heading(template) == _WIDGET_RAISED


def test_raised_heading_is_none_when_the_template_has_none():
    commented = "# T\n\n## 1. Open\n\n<!-- ## 2. Raised from downstream -->\n"
    assert cd._raised_heading(commented) is None


def test_added_raised_section_follows_one_blank_line_after_the_last_non_blank_line():
    result = cd._append_items(
        cd._with_raised_section(_ARCHITECTURE_TEXT, _ARCHITECTURE_RAISED), [_X_ITEM])

    assert result == _ARCHITECTURE_TEXT + f"\n{_ARCHITECTURE_RAISED}\n\n{_X_ITEM}"


def test_added_raised_section_closes_a_last_line_that_has_no_line_ending():
    result = cd._append_items(
        cd._with_raised_section(_ARCHITECTURE_TEXT.rstrip("\n"), _ARCHITECTURE_RAISED), [_X_ITEM])

    assert result == _ARCHITECTURE_TEXT + f"\n{_ARCHITECTURE_RAISED}\n\n{_X_ITEM}"


def test_added_raised_section_takes_the_line_ending_of_the_files_last_line_that_has_one():
    crlf = _ARCHITECTURE_TEXT.replace("\n", "\r\n")

    result = cd._append_items(cd._with_raised_section(crlf, _ARCHITECTURE_RAISED), [_X_ITEM])

    assert result == crlf + (f"\n{_ARCHITECTURE_RAISED}\n\n{_X_ITEM}").replace("\n", "\r\n")


def test_added_raised_section_keeps_trailing_blank_lines_after_the_addition():
    text = _ARCHITECTURE_TEXT + "\n\n"

    section = cd._with_raised_section(text, _ARCHITECTURE_RAISED)
    result = cd._append_items(section, [_X_ITEM])

    assert section == _ARCHITECTURE_TEXT + f"\n{_ARCHITECTURE_RAISED}\n\n\n"
    assert result == _ARCHITECTURE_TEXT + f"\n{_ARCHITECTURE_RAISED}\n\n{_X_ITEM}\n\n"


def test_added_raised_section_to_a_text_with_no_line_is_the_heading_alone():
    assert cd._with_raised_section("\n\n", _ARCHITECTURE_RAISED) == f"{_ARCHITECTURE_RAISED}\n"


def test_the_real_fdr_template_renders_the_cp_1427_example():
    template = (_TEMPLATES_DIR / "fdr_open_issues_template.md").read_text()
    quote = "".join(f"{line}\n" for line in template.splitlines() if line.startswith(">"))

    created = cd._companion_from_template(template, "tools", [_X_ITEM])

    assert quote.startswith("> Companion to `fdr.md`.")
    assert quote.endswith("> it be quietly folded back into § 1 as though the authoring run had "
                          "asked it.\n")
    assert created == (
        f"# FDR open issues — tools\n\n{quote}\n---\n\n"
        "## 1. Open issues — behavioural questions with no answer yet\n\nNone.\n\n"
        "## 2. Choices to confirm — the Principal PM drafted a best-effort answer; confirm or "
        "override\n\nNone.\n\n"
        "## 3. Raised from downstream — an item raised against the FDR after it settled\n\n"
        f"{_X_ITEM}")
    for dropped in ("version:", "<!--", "### 1.1", "### 2.1", "### 2.2", "### 3.1",
                    "<the question, in one line>"):
        assert dropped not in created


def _companion_template_files() -> list[Path]:
    return sorted(_TEMPLATES_DIR.glob("*_open_issues_template.md"))


@pytest.mark.parametrize("path", _companion_template_files(), ids=lambda path: path.name)
def test_every_product_companion_template_renders_a_companion_with_one_raised_section(path):
    template = path.read_text()
    item = "### 9.9 Z\n\nThe z record.\n"
    visible = re.sub(r"<!--.*?-->", "", template, flags=re.DOTALL)
    template_headings = [line for line in visible.splitlines() if line.startswith("## ")]

    created = cd._companion_from_template(template, "tools", [item])

    headings = [line for line in created.splitlines() if line.startswith("## ")]
    assert headings == template_headings
    assert sum("Raised from downstream" in heading for heading in headings) == 1
    assert "<!--" not in created
    assert not created.startswith("---")
    assert "version:" not in created
    assert [line for line in created.splitlines() if line.startswith("### ")] == ["### 9.9 Z"]
    assert created.endswith(item)


def test_the_product_companion_templates_are_found():
    assert _companion_template_files()


# --- the template lookup (CP-1425) --------------------------------------------------------------

_TEMPLATES = "/core/templates/product-templates"


def _template_reader(**templates: str) -> cd.DiskReader:
    return reader({f"{_TEMPLATES}/{name}": text for name, text in templates.items()})


def test_companion_template_for_a_lower_case_name_is_that_templates_text():
    found = _template_reader(**{"fdr_open_issues_template.md": "the fdr template\n",
                                "srs_open_issues_template.md": "another\n"})

    assert found.companion_template("/core", "fdr_open_issues.md") == "the fdr template\n"


def test_companion_template_matches_without_regard_to_case():
    found = _template_reader(**{"srs_open_issues_template.md": "the srs template\n"})

    assert found.companion_template("/core", "SRS_open_issues.md") == "the srs template\n"
    assert reader({f"{_TEMPLATES}/SDD_Open_Issues_Template.md": "sdd\n"}).companion_template(
        "/core", "sdd_open_issues.md") == "sdd\n"


def test_companion_template_is_none_for_a_name_with_a_directory_part():
    found = _template_reader(**{"x_open_issues_template.md": "t\n"})

    assert found.companion_template("/core", "adr/x_open_issues.md") is None


def test_companion_template_is_none_when_no_template_matches():
    found = _template_reader(**{"fdr_open_issues_template.md": "t\n"})

    assert found.companion_template("/core", "notes_open_issues.md") is None


def test_companion_template_is_none_when_the_templates_folder_is_absent():
    assert reader({}).companion_template("/core", "fdr_open_issues.md") is None


def test_companion_template_is_none_when_the_listed_template_cannot_be_read():
    class Unreadable(FakeFiles):
        def read_text(self, path):
            return None if path.endswith("fdr_open_issues_template.md") else super().read_text(path)

    files = Unreadable({f"{_TEMPLATES}/fdr_open_issues_template.md": "t\n"})

    assert cd.DiskReader(files=files, git=FakeGit()).companion_template(
        "/core", "fdr_open_issues.md") is None


# --- the carry creates what is missing: the carry itself (CP-1426–CP-1435) ---------------------

_COMPANION_TEMPLATE_FILE = (
    f"{CORE}/templates/product-templates/architecture_open_issues_template.md"
)
_NO_RAISED_TEMPLATE = "# Architecture open issues — <product name>\n\n## 1. Open issues\n"
_CREATED_COMPANION = (
    f"# Widget open issues — {PROJECT}\n\n> Companion to `widget.md`.\n> Second line.\n\n---\n\n"
    f"## 1. Open issues\n\nNone.\n\n{_WIDGET_RAISED}\n\n{_X_BLOCK}")
_SECTIONLESS_MAIN = "## 2. Open questions\n\n### 2.1 Z\n\nSomething else.\n"
_MISSING_ITEM = "notes_open_issues.md § 3.2 — X"


def _with_template(walk: Walk, template: str = _WIDGET_TEMPLATE) -> Walk:
    walk.files.write_text(_COMPANION_TEMPLATE_FILE, template)
    return walk


def _clears_the_old_change_and_restarts_specs(walk: Walk, since: int) -> None:
    assert [call["argv"] for call in walk.processes.calls[since:]] == [
        ["git", "-C", INSTANCE, "worktree", "remove", WORKTREE],
        ["git", "-C", INSTANCE, "update-ref", "-d", f"refs/heads/{KEY}", OLD_TIP],
        [SKILL_LAUNCHER, "development-specs", PROJECT]]
    assert walk.state["key"] == KEY
    assert walk.state["ended_reason"] != _not_folded(RECORDS_ITEM)


def test_a_missing_main_companion_is_created_from_its_template_and_the_item_folds():
    walk = _with_template(_carrying_walk(main=None))
    _apply_git(walk)

    walk.advance("specs")

    calls = _builder_calls(walk)
    assert len(calls) == 1
    assert _flag_values(calls[0]["argv"], "--add") == [MAIN_COMPANION_REL]
    assert _flag(calls[0]["argv"], "--subject") == CARRY_SUBJECT_ONE
    assert _main_companion(walk) == _CREATED_COMPANION
    assert walk.state["sweep_items"] == [{"value": RECORDS_ITEM, "held": True}]
    _clears_the_old_change_and_restarts_specs(walk, _sweep_ends(walk, companion=None))


def test_a_main_companion_with_no_raised_section_is_given_the_section_and_the_item_folds():
    walk = _with_template(_carrying_walk(main=_SECTIONLESS_MAIN))
    _apply_git(walk)

    walk.advance("specs")

    assert len(_builder_calls(walk)) == 1
    assert _main_companion(walk) == (
        _companion(_SECTIONLESS_MAIN) + f"\n{_WIDGET_RAISED}\n\n{_X_BLOCK}")
    assert walk.state["sweep_items"] == [{"value": RECORDS_ITEM, "held": True}]
    _clears_the_old_change_and_restarts_specs(walk, _sweep_ends(walk))


def test_an_item_with_no_template_stays_off_main_and_ends_not_folded():
    missing = _carrying_walk(main=None)
    sectionless = _carrying_walk(main=_SECTIONLESS_MAIN)

    missing.advance("specs")
    sectionless.advance("specs")
    _sweep_ends(missing, companion=None)

    assert _builder_calls(missing) == [] and _builder_calls(sectionless) == []
    assert not missing.files.is_file(COMPANION_FILE)
    assert missing.state["ended_reason"] == _not_folded(RECORDS_ITEM)
    assert len(_sweep_launches(sectionless)) == 1
    assert _main_companion(sectionless) == _companion(_SECTIONLESS_MAIN)


def test_a_template_with_no_raised_heading_carries_nothing_for_both_cases():
    missing = _with_template(_carrying_walk(main=None), _NO_RAISED_TEMPLATE)
    sectionless = _with_template(_carrying_walk(main=_SECTIONLESS_MAIN), _NO_RAISED_TEMPLATE)

    missing.advance("specs")
    sectionless.advance("specs")

    assert _builder_calls(missing) == [] and _builder_calls(sectionless) == []
    assert not missing.files.is_file(COMPANION_FILE)
    assert _main_companion(sectionless) == _companion(_SECTIONLESS_MAIN)


def test_two_items_one_with_a_template_and_one_without_make_one_commit_and_name_the_second_not_folded():
    walk = _with_template(_carrying_walk(items=(RECORDS_ITEM, _MISSING_ITEM), main=None))
    walk.files.write_text(f"{WORKTREE}/core/tools/docs/notes_open_issues.md",
                          _companion(_WORKTREE_SECTION))

    walk.advance("specs")
    _sweep_ends(walk, companion=None)

    assert len(_builder_calls(walk)) == 1
    assert _flag_values(_builder_calls(walk)[0]["argv"], "--add") == [MAIN_COMPANION_REL]
    assert walk.state["ended_reason"] == _not_folded(_MISSING_ITEM)


def test_an_item_the_worktree_companion_lacks_creates_nothing_when_main_has_no_companion():
    walk = _with_template(_carrying_walk(main=None, worktree=_MAIN_SECTION))

    walk.advance("specs")

    assert _builder_calls(walk) == []
    assert not walk.files.is_file(COMPANION_FILE)


def test_two_items_for_one_missing_companion_create_it_once_in_report_order():
    second = f"{COMPANION} § 3.3 — W"
    worktree = f"## 3. Raised from downstream\n\n{_X_BLOCK}\n### 3.3 W\n\nThe w record.\n"
    walk = _with_template(_carrying_walk(items=(RECORDS_ITEM, second), main=None,
                                         worktree=worktree))

    walk.advance("specs")

    calls = _builder_calls(walk)
    assert len(calls) == 1
    assert _flag_values(calls[0]["argv"], "--add") == [MAIN_COMPANION_REL]
    assert _flag(calls[0]["argv"], "--subject") == (
        f"product-owner: {KEY} — raised items carried onto main for the document sweep")
    assert _main_companion(walk) == _CREATED_COMPANION + "\n### 3.3 W\n\nThe w record.\n"


def test_a_checkout_on_another_branch_halts_before_creating_a_companion():
    walk = _with_template(_carrying_walk(main=None, branch="feature"))

    walk.advance("specs")

    assert walk.state["ended_reason"] == (
        f"stopped at specs: records-owed — cannot carry onto main: {INSTANCE} is on feature")
    assert not walk.files.is_file(COMPANION_FILE)
    assert _builder_calls(walk) == [] and _sweep_launches(walk) == []


def test_a_companion_deleted_but_not_committed_halts_before_anything_is_written():
    walk = _with_template(_carrying_walk(main=None, status=(f" D {MAIN_COMPANION_REL}",)))

    walk.advance("specs")

    assert walk.state["ended_reason"] == (
        f"stopped at specs: records-owed — cannot carry onto main: {COMPANION} has uncommitted "
        "changes")
    assert not walk.files.is_file(COMPANION_FILE)
    assert _builder_calls(walk) == [] and _sweep_launches(walk) == []


def test_a_main_path_that_exists_but_does_not_read_is_not_carried():
    walk = _with_template(_carrying_walk(main=None))
    walk.files.write_text(f"{COMPANION_FILE}/inside", "x")

    walk.advance("specs")

    assert _builder_calls(walk) == []
    assert not walk.files.is_file(COMPANION_FILE)
    assert len(_sweep_launches(walk)) == 1


class _DirectoryCheckingFiles(FakeFiles):
    """A tree whose companion cannot be written until its folder has been made."""

    def __init__(self, files):
        super().__init__(files)
        self.made: list[str] = []

    def make_dirs(self, path: str) -> None:
        self.made.append(os.path.normpath(path))

    def write_text(self, path: str, text: str) -> None:
        if (os.path.normpath(path) == COMPANION_FILE
                and os.path.dirname(COMPANION_FILE) not in self.made):
            raise FileNotFoundError(path)
        super().write_text(path, text)


def test_the_docs_directory_is_made_before_a_created_companion_is_written():
    walk = _with_template(_carrying_walk(main=None))
    walk.files = _DirectoryCheckingFiles(dict(walk.files.files))

    walk.advance("specs")

    assert os.path.dirname(COMPANION_FILE) in walk.files.made
    assert _main_companion(walk) == _CREATED_COMPANION


_UNSTAGE_CREATED = ["git", "-C", INSTANCE, "rm", "--cached", "--ignore-unmatch", "--quiet", "--",
                    MAIN_COMPANION_REL]


def test_a_refused_commit_after_a_create_removes_the_companion_and_unstages_it():
    refused = _exiting(_with_template(_carrying_walk(main=None)), 1)
    failed_restore = _exiting(_with_template(_carrying_walk(main=None)), 1, 5)

    refused.advance("specs")
    failed_restore.advance("specs")

    assert refused.state["ended_reason"] == (
        "stopped at specs: records-owed — carrying onto main failed: commit_builder exited 1")
    assert not refused.files.is_file(COMPANION_FILE)
    assert refused.processes.calls[-1]["argv"] == _UNSTAGE_CREATED
    assert refused.processes.calls[-1]["cwd"] == INSTANCE
    assert _sweep_launches(refused) == []
    assert failed_restore.state["ended_reason"] == (
        "stopped at specs: records-owed — carrying onto main failed: commit_builder exited 1 "
        f"(restoring {COMPANION} exited 5)")
    assert not failed_restore.files.is_file(COMPANION_FILE)


def _created_unstage_command(repository: Path) -> list[str]:
    """The command the restore hands the processes fake for a created file, aimed at a real
    repository in place of the fake's path."""
    walk = _exiting(_with_template(_carrying_walk(main=None)), 1)
    walk.advance("specs")
    argv = walk.processes.calls[-1]["argv"]
    return argv[:2] + [str(repository)] + argv[3:]


def test_the_unstage_command_for_a_created_file_exits_zero_on_a_path_never_staged(repo):
    command = _created_unstage_command(repo)

    assert command[3:5] == ["rm", "--cached"]
    assert subprocess.run(command, capture_output=True, text=True).returncode == 0


def test_the_unstage_command_leaves_nothing_staged_after_the_builder_had_staged_a_created_file(
        repo):
    command = _created_unstage_command(repo)
    created = repo / MAIN_COMPANION_REL
    created.parent.mkdir(parents=True)
    created.write_text(_CREATED_COMPANION)
    _git(repo, "add", MAIN_COMPANION_REL)
    created.unlink()

    result = subprocess.run(command, capture_output=True, text=True)

    assert result.returncode == 0
    assert _git(repo, "status", "--porcelain") == ""


def test_fake_files_remove_deletes_a_file_and_accepts_one_already_gone():
    files = FakeFiles({"/a/one.md": "1", "/a/two.md": "2"})

    files.remove("/a/one.md")
    files.remove("/a/one.md")

    assert files.files == {"/a/two.md": "2"}


# --- development-code-integrity, 2026-11-14: tests derived from change_spec.md -----------------


def test_a_main_companion_whose_raised_heading_sits_in_a_comment_is_given_the_section():
    commented = ("## 2. Open questions\n\n<!-- ## 3. Raised from downstream — retired -->\n\n"
                 "Something else.\n")
    walk = _with_template(_carrying_walk(main=commented))

    walk.advance("specs")

    assert len(_builder_calls(walk)) == 1
    assert _main_companion(walk) == _companion(commented) + f"\n{_WIDGET_RAISED}\n\n{_X_BLOCK}"
    assert walk.state["sweep_items"] == [{"value": RECORDS_ITEM, "held": True}]


def test_a_created_companion_and_an_appended_one_land_in_one_commit():
    walk = _with_template(_carrying_two_companions(main=None))

    walk.advance("specs")

    calls = _builder_calls(walk)
    assert len(calls) == 1
    assert _flag_values(calls[0]["argv"], "--add") == [MAIN_COMPANION_REL, _SECOND_REL]
    assert _main_companion(walk) == _CREATED_COMPANION
    assert walk.files.read_text(_SECOND_MAIN) == _companion(_CARRIED_MAIN)


def test_a_refused_commit_removes_a_created_companion_and_restores_one_that_existed():
    walk = _exiting(_with_template(_carrying_two_companions(main=None)), 1)

    walk.advance("specs")

    assert walk.state["ended_reason"] == (
        "stopped at specs: records-owed — carrying onto main failed: commit_builder exited 1")
    assert not walk.files.is_file(COMPANION_FILE)
    assert walk.files.read_text(_SECOND_MAIN) == _companion(_MAIN_SECTION)
    assert walk.processes.launched[-2:] == [
        _UNSTAGE_CREATED, ["git", "-C", INSTANCE, "restore", "--staged", "--", _SECOND_REL]]
    assert _sweep_launches(walk) == []


def test_a_template_that_does_not_decode_is_no_template(tmp_path):
    folder = tmp_path / "templates" / "product-templates"
    folder.mkdir(parents=True)
    (folder / "fdr_open_issues_template.md").write_bytes(b"\xff\xfe# FDR open issues\n")
    real = cd.DiskReader(files=cd.Files(), git=FakeGit())

    assert real.companion_template(str(tmp_path), "fdr_open_issues.md") is None


class FilesContract:
    """The cases of the `Files` port the carry's create and restore rely on, real or fake. Not
    collected: each subclass names its factory, which returns the port and a folder it may
    write under."""

    def make(self, tmp_path):
        raise NotImplementedError

    def test_a_removed_file_is_gone(self, tmp_path):
        files, folder = self.make(tmp_path)
        path = os.path.join(folder, "companion.md")
        files.write_text(path, "text\n")

        files.remove(path)

        assert not files.is_file(path)

    def test_removing_a_file_already_gone_is_the_state_asked_for(self, tmp_path):
        files, folder = self.make(tmp_path)
        kept = os.path.join(folder, "kept.md")
        files.write_text(kept, "kept\n")

        files.remove(os.path.join(folder, "never.md"))

        assert files.list_dir(folder) == ["kept.md"]

    def test_an_absent_folder_lists_nothing(self, tmp_path):
        files, folder = self.make(tmp_path)

        assert files.list_dir(os.path.join(folder, "absent")) == []


class TestTheRealFiles(FilesContract):
    def make(self, tmp_path):
        return cd.Files(), str(tmp_path)


class TestTheFakeFiles(FilesContract):
    def make(self, tmp_path):
        return FakeFiles(), "/fake"


# --- the small lane: what the tracked doctrine, templates and skills say ------------------


def _tracked_text(relative: str) -> str:
    """A tracked file of the checkout, read whole. These tests read the real text on purpose:
    what a document says is what the seats that read it act on."""
    return (_REPO / relative).read_text(encoding="utf-8")


def _small_lane_section() -> str:
    flow = _tracked_text("core/doctrine/flow/development_flow.md")
    start = flow.index("## The small lane")
    end = flow.index("\n## ", start + 1)
    return flow[start:end]


_SIX_CLAUSES = (
    "1. **The request settles the result, or the work is mechanical.**",
    "2. **The request leaves nothing open about what is built.**",
    "3. **Its premises hold.**",
    "4. **It builds nothing new.**",
    "5. **It touches no risky ground**",
    "6. **The product's documents ask nothing more of it.**",
)


def test_development_flow_no_longer_says_the_chain_does_not_carry_the_small_lane():
    flow = _tracked_text("core/doctrine/flow/development_flow.md").lower()
    assert "does not carry the small lane" not in flow
    assert "the owner's ruling does not place" not in flow


def test_the_small_lane_section_places_each_stage_with_its_reason():
    section = _small_lane_section()
    placements = {
        "Stage 1a": ("passed on a small change", "No scenario is written first",
                     "the suite the product already has"),
        "Stage 4": ("is passed", "words the change publishes", "already written"),
        "Stage 5": ("runs", "stage that writes the change", "instruction is the request"),
        "Stage 6": ("runs", "changelog and the what-left file stay true", "every"),
        "The close": ("runs", "launches no run", "every scenario the product has"),
    }
    for stage, words in placements.items():
        # the bullet naming the stage, up to the next bullet
        marker = f"**{stage}"
        if stage == "The close":
            marker = "**The close runs"
        bullet_start = section.index(marker)
        bullet_end = section.find("\n- ", bullet_start + 1)
        bullet = section[bullet_start:bullet_end if bullet_end != -1 else len(section)]
        for word in words:
            assert word in bullet, f"{stage} lacks {word!r}"
    assert "Stage 1a, QA's `red-behaviour`, is passed on a small change." in section
    assert "`red-behaviour passed — Lane: small`" in section
    assert "`content passed — Lane: small`" in section


def test_the_small_lane_section_keeps_the_six_clauses_as_written():
    section = _small_lane_section()
    for clause in _SIX_CLAUSES:
        assert clause in section
    assert "\n7. " not in section
    assert "Size is no clause." in section
    assert "`short_path_evidence.md`" in section
    assert "**No size limit is set.**" in section
    assert ("The relabel runs one way only: a change on the full lane is never\nrelabelled small."
            in section)


def test_the_small_lane_section_says_what_the_pm_reads_for_clauses_three_and_six():
    flat = " ".join(_small_lane_section().split())
    assert "Clauses 3 and 6 are judged at open, before any spec exists." in flat
    assert "the PM reads each place the request names, as it stands on `main`" in flat
    assert "every premise the request states about it holds" in flat
    assert "the PM may run it on `main`" in flat
    assert "caught by Stage 7's lane check, and the change is relabelled" in flat
    assert "the PM reads the product's definition documents" in flat
    assert "(its FDR, NFDR, SDD, ADR records, `DESIGN.md` and `CONTENT.md`, whichever it has)" in flat
    assert ("Clauses 1 and 4 are read off the request, and clauses 2 and 5 off the request and the "
            "places it names. Clause 2 is read off those places because a choice the existing code "
            "already forces shows only in the code at those places.") in flat
    assert "Clauses 1, 2 and 4 are read off the request" not in flat


def test_the_small_lane_judges_the_least_change_that_reaches_the_station():
    flat = " ".join(_small_lane_section().split())
    assert "**The lane is judged on the least change that reaches the station.**" in flat
    assert "stays out of the request and out of the lane" in flat
    assert "The station's requirements stay in the request" in flat
    assert "it is not a fallback: it is part of the change and is judged with it" in flat
    assert "a fallback in any other file relabels the change full" in flat


def test_the_small_lane_section_names_the_relabel_and_the_size_record():
    section = _small_lane_section()
    flat = " ".join(section.split())
    assert "`files_and_lines.md`" in section
    assert "rewrites the request's `**Lane:** small` to `**Lane:** full`" in flat
    assert "Every full-lane stage then runs" in flat
    # Stage 1 is the spec; the design, the plan and the audit are the full lane's stages after it.
    assert "Stage 1 is launched next" in flat
    assert "Stages 5 to 8 again and the audit after the close" in flat
    assert "`worktree-not-created`" in section


def test_the_small_lane_section_states_the_label_line():
    section = _small_lane_section()
    flat = " ".join(section.split())
    assert "`**Lane:** small` or `**Lane:** full`" in flat
    assert "Exactly `small` puts the change on the small lane." in flat
    assert "Every other reading puts it on the full lane" in flat


_SMALL_LANE_CLAUSE_FOUR = (
    "4. **It builds nothing new.** No first code in an area, no new package or module, and no "
    "work across\n"
    "   several layers that has to be ordered. A test file, or a file a mechanical change needs, "
    "is not\n"
    "   something new."
)


def test_the_small_lane_clause_four_stays_as_ruled():
    section = _small_lane_section()
    assert _SMALL_LANE_CLAUSE_FOUR in section
    assert "all six of these clauses hold together" in " ".join(section.split())


def _small_lane_clause_spans() -> list[str]:
    """Each clause's body, from its opening to the next opening (clause 6 to `Size is no clause.`),
    whitespace flattened inside that span only."""
    section = _small_lane_section()
    openings = (*_SIX_CLAUSES, "Size is no clause.")
    bounds = [section.index(opening) for opening in openings]
    return [" ".join(section[bounds[n]:bounds[n + 1]].split()) for n in range(len(_SIX_CLAUSES))]


_CLAUSE_ONE_RULING = (
    "or a proving run. A proving run runs machinery the product already has on a real case and "
    "records what it did."
)
_CLAUSE_TWO_RULINGS = (
    "The form a record takes is the developer's choice, and is not a decision left open about "
    "what is built.",
    "A request for a record or a proving run that leaves the record's form (its file, its "
    "headings, its layout) to a later step does not fail this clause for that.",
    "The record meant here is the one the change writes as its work.",
    "A line, a mark or a file format that the product's own code writes or reads is not such a "
    "record.",
    "A request that leaves the form of such a line, mark or format open still fails this clause.",
    "A choice the existing code already forces is not an open decision.",
    "Where a request leaves a choice to a later step, and the code on `main` at the places the "
    "request names allows only one way, this clause does not fail for that choice.",
    "A prose, template or doctrine change leaves nothing open about where it applies when its "
    "request names every file and place it touches.",
    "A place is named when the request names its file and either the place in that file (a "
    "section, a line, a sentence) or a rule whose reach stops at that file, such as "
    "\"every line of `<file>` the change makes false\".",
    "A request that states a rule with no bound on where it applies fails this clause.",
    "A rule has no bound when its reach is not limited to the files the request names.",
)


def test_the_small_lane_clauses_carry_the_owners_rulings():
    spans = _small_lane_clause_spans()
    assert _CLAUSE_ONE_RULING in spans[0]
    assert "tests only, a record only, or a proving run." in spans[0]
    assert "A change to a document's words is not mechanical" in spans[0]
    for ruling in _CLAUSE_TWO_RULINGS:
        assert ruling in spans[1], f"clause 2 lacks {ruling!r}"
    for other in spans[2:]:
        for ruling in (_CLAUSE_ONE_RULING, *_CLAUSE_TWO_RULINGS):
            assert ruling not in other
    assert "\n7. " not in _small_lane_section()
    assert not any(line.startswith("7. ") for line in _small_lane_section().splitlines())


# --- the change worktree port: ChangeWorktrees and its fake -------------------------------


class _ChangeWorktreesContract:
    """The port's `ensure`, stated once and run against the real adapter and against
    `FakeWorktrees` (`languages/python/testing.md`, "A fake is verified by a contract suite"). Not
    collected itself: its name does not start with `Test`."""

    def scene(self, tmp_path):
        """An object holding `.worktrees` (the port), `.change`, `.exists()` as
        `(branch there, worktree there)`, `.leave_a_branch_only()` and `.snapshot()`."""
        raise NotImplementedError

    def test_change_worktrees_contract_nothing_there_is_made_and_ready(self, tmp_path):
        scene = self.scene(tmp_path)

        outcome = scene.worktrees.ensure(scene.change)

        assert outcome == cd.WorktreeOutcome(True, "")
        assert scene.exists() == (True, True)

    def test_change_worktrees_contract_both_there_is_ready_and_nothing_changes(self, tmp_path):
        scene = self.scene(tmp_path)
        scene.worktrees.ensure(scene.change)
        before = scene.snapshot()

        outcome = scene.worktrees.ensure(scene.change)

        assert outcome == cd.WorktreeOutcome(True, "")
        assert scene.snapshot() == before

    def test_change_worktrees_contract_a_branch_with_no_worktree_is_not_ready(self, tmp_path):
        scene = self.scene(tmp_path)
        scene.leave_a_branch_only()
        before = scene.snapshot()

        outcome = scene.worktrees.ensure(scene.change)

        assert outcome.ready is False
        assert outcome.report != ""
        assert scene.snapshot() == before
        assert scene.exists() == (True, False)


class _RealScene:
    def __init__(self, root: Path):
        root = root.resolve()
        self.instance = root / "instance"
        (self.instance / "products" / "app").mkdir(parents=True)
        (self.instance / "products" / "app" / "README.md").write_text("app\n")
        card = self.instance / "system" / "projects" / PROJECT / "project.md"
        card.parent.mkdir(parents=True)
        card.write_text("# Project\n\n**Product path:** products/app\n")
        _git(self.instance, "init", "-q", "-b", "main")
        _git(self.instance, "add", "-A")
        _git(self.instance, "commit", "-q", "-m", "init")
        self.change = cd.ChangeLayout(str(self.instance), PROJECT, KEY)
        self.worktrees = cd.ChangeWorktrees(git=create_change_worktree.WorktreeGit(),
                                            home=str(root))

    def exists(self) -> tuple[bool, bool]:
        branch = _git(self.instance, "branch", "--list", KEY) != ""
        listed = str(self.instance / ".worktrees" / KEY) in _git(
            self.instance, "worktree", "list", "--porcelain")
        return branch, listed

    def leave_a_branch_only(self) -> None:
        _git(self.instance, "branch", KEY)

    def snapshot(self) -> tuple[str, str]:
        return (_git(self.instance, "branch", "--list"),
                _git(self.instance, "worktree", "list", "--porcelain"))


class _FakeScene:
    def __init__(self):
        self.worktrees = FakeWorktrees()
        self.change = cd.ChangeLayout(INSTANCE, PROJECT, KEY)

    def exists(self) -> tuple[bool, bool]:
        return KEY in self.worktrees.branches, KEY in self.worktrees.worktrees

    def leave_a_branch_only(self) -> None:
        self.worktrees.branches.add(KEY)

    def snapshot(self) -> tuple[list[str], list[str]]:
        return sorted(self.worktrees.branches), sorted(self.worktrees.worktrees)


class TestTheRealChangeWorktreesKeepTheContract(_ChangeWorktreesContract):
    def scene(self, tmp_path):
        return _RealScene(tmp_path)

    def test_a_refused_creation_reports_the_commands_error_and_message(self, tmp_path):
        scene = self.scene(tmp_path)
        scene.leave_a_branch_only()

        outcome = scene.worktrees.ensure(scene.change)

        assert "branch-exists" in outcome.report
        assert f"branch '{KEY}' already exists" in outcome.report


class TestTheFakeWorktreesKeepTheContract(_ChangeWorktreesContract):
    def scene(self, tmp_path):
        return _FakeScene()


class _RealOwnRepositoryScene:
    """A product in its own repository: CP-1553 owes the branch and the worktree in both. The
    pair is there only when both repositories hold it."""

    def __init__(self, root: Path):
        root = root.resolve()
        self.product = root / "product"
        (self.product / "src").mkdir(parents=True)
        (self.product / "src" / "app.py").write_text("print('app')\n")
        self.instance = root / "instance"
        card = self.instance / "system" / "projects" / PROJECT / "project.md"
        card.parent.mkdir(parents=True)
        card.write_text(f"# Project\n\n**Product path:** {self.product}\n")
        for repo in (self.product, self.instance):
            _git(repo, "init", "-q", "-b", "main")
            _git(repo, "add", "-A")
            _git(repo, "commit", "-q", "-m", "init")
        self.change = cd.ChangeLayout(str(self.instance), PROJECT, KEY)
        self.worktrees = cd.ChangeWorktrees(git=create_change_worktree.WorktreeGit(),
                                            home=str(root))

    def _in(self, repo: Path) -> tuple[bool, bool]:
        return (_git(repo, "branch", "--list", KEY) != "",
                str(repo / ".worktrees" / KEY) in _git(repo, "worktree", "list", "--porcelain"))

    def exists(self) -> tuple[bool, bool]:
        both = [self._in(repo) for repo in (self.instance, self.product)]
        return all(branch for branch, _ in both), all(listed for _, listed in both)

    def leave_a_branch_only(self) -> None:
        for repo in (self.instance, self.product):
            _git(repo, "branch", KEY)

    def snapshot(self) -> tuple[str, ...]:
        return tuple(_git(repo, *args) for repo in (self.instance, self.product)
                     for args in (("branch", "--list"), ("worktree", "list", "--porcelain")))


class TestTheRealChangeWorktreesKeepTheContractForAProductInItsOwnRepository(
        _ChangeWorktreesContract):
    def scene(self, tmp_path):
        return _RealOwnRepositoryScene(tmp_path)

    def test_a_pair_made_in_the_instance_alone_goes_to_the_command_and_is_not_repaired(
            self, tmp_path):
        scene = self.scene(tmp_path)
        _git(scene.instance, "worktree", "add", "-q", "-b", KEY,
             str(scene.instance / ".worktrees" / KEY))
        before = scene.snapshot()

        outcome = scene.worktrees.ensure(scene.change)

        assert outcome.ready is False
        assert outcome.report != ""
        assert scene.snapshot() == before
        assert scene._in(scene.product) == (False, False)


def test_the_engine_requires_a_worktrees_collaborator():
    arguments = engine_arguments(FakeFiles())
    arguments.pop("worktrees", None)

    with pytest.raises(TypeError, match="worktrees"):
        cd.DevelopmentChain(**arguments)


def test_a_full_walk_launches_today_s_steps_with_a_fake_worktrees_handed_in():
    """The two whole-walk tests above stay as they were; this one pins that the harness hands the
    engine a `FakeWorktrees` and that a full walk never asks it (CP-1570)."""
    assert isinstance(engine_arguments(FakeFiles())["worktrees"], FakeWorktrees)
    walk = Walk()
    land(walk.files, walk.git, "specs")

    walk.advance("specs")

    assert walk.skills_launched[-1] == "development-design"
    assert walk.worktrees.calls == []


# --- the lane reading and the short table ---------------------------------------------------

_MAIN_REQUEST = f"{TOBIISHI}/{KEY}/change_request.md"
_BRANCH_REQUEST = f"{BRANCH_CHANGE}/change_request.md"


@pytest.mark.parametrize("request_text", [
    "# Request\n**Lane:** small\n",
    "# Request\n**Lane:** small <!-- PM -->\n",
    "# Request\n**Lane:** `small`\n",
])
def test_lane_reading_reads_small_only_from_one_lane_line_whose_first_word_is_small(request_text):
    reading = cd.lane_reading(request_text)

    assert reading.small is True
    assert reading.read == "Lane: small"


@pytest.mark.parametrize("request_text, read", [
    ("**Lane:** Small\n", "Lane: Small"),
    ("**Lane:** medium\n", "Lane: medium"),
    ("**Lane:**\n", "Lane: (empty)"),
    ("**Lane:** <!-- only a comment -->\n", "Lane: (empty)"),
    ("# a request with no label\n", "no **Lane:** line"),
    ("**Lane:** small\n**Lane:** small\n", "two **Lane:** lines"),
    (None, "no change request"),
    ("**Lane:** <small | full>\n", "Lane: <small"),
])
def test_lane_reading_reads_every_other_text_full_with_what_was_read(request_text, read):
    reading = cd.lane_reading(request_text)

    assert reading.small is False
    assert reading.read == read


def test_the_short_table_leaves_out_exactly_the_stages_a_small_unit_skips_in_order():
    assert cd.SMALL_LANE_SKIPS == frozenset(
        {"specs", "spec-review", "spec-fold", "design", "plan", "audit"})
    assert [entry.id for entry in cd.small_lane(cd.CHANGE_STEPS)] == [
        "red-behaviour",
        "content",
        "implementation",
        "changelog",
        "code-integrity",
        "code-quality",
        "security",
        "seal",
    ]
    assert [entry.id for entry in cd.small_lane(cd.WALK_STEPS)] == [
        "route", "route-review", "route-fix", "station", "open", "red-behaviour", "content", "implementation", "changelog",
        "code-integrity", "code-quality", "security", "seal", "refine"]


def test_the_lane_reads_the_branch_copy_when_the_worktree_holds_one():
    files = {_MAIN_REQUEST: "**Lane:** small\n", _BRANCH_REQUEST: "**Lane:** full\n"}

    assert reader(files).lane(layout()).small is False
    del files[_BRANCH_REQUEST]
    assert reader(files).lane(layout()).small is True


def test_the_lane_reads_the_branch_copy_a_halted_seal_moved_under_trail_before_mains():
    """A relabelled unit whose seal halted after its move: `main` still says small."""
    moved = os.path.join(layout().branch_trail_folder, "change_request.md")
    files = {_MAIN_REQUEST: "**Lane:** small\n", moved: "**Lane:** full\n"}

    assert reader(files).lane(layout()).small is False
    files[_BRANCH_REQUEST] = "**Lane:** small\n"
    assert reader(files).lane(layout()).small is True


class _RecordingFiles(FakeFiles):
    def __init__(self, files=None):
        super().__init__(files)
        self.reads: list[str] = []

    def read_text(self, path):
        self.reads.append(path)
        return super().read_text(path)


def test_an_empty_key_reads_full():
    files = _RecordingFiles({_MAIN_REQUEST: "**Lane:** small\n"})

    reading = cd.DiskReader(files=files, git=FakeGit()).lane(keyless())

    assert reading.small is False
    assert files.reads == []


@pytest.mark.parametrize("request_text", [
    "**Lane:** Small\n", "**Lane:** medium\n", "**Lane:**\n", "# no label\n",
    "**Lane:** small\n**Lane:** small\n", "**Lane:** <small | full>\n"])
def test_every_unreadable_label_walks_the_full_lane_with_no_halt_and_no_rewrite(request_text):
    def write(walk):
        walk.files.write_text(_MAIN_REQUEST, request_text)

    walk = Walk(before_start=write)

    assert walk.skills_launched == ["development-specs"]
    assert walk.state["ended"] is None
    assert walk.files.read_text(_MAIN_REQUEST) == request_text
    assert walk.worktrees.calls == []


def test_a_relabelled_request_answers_full_on_every_later_reading():
    def relabel(walk):
        walk.files.write_text(_MAIN_REQUEST, "**Lane:** small\n")
        walk.files.write_text(_BRANCH_REQUEST, "**Lane:** full\n")

    walk = Walk(before_start=relabel)

    assert walk.skills_launched == ["development-specs"]
    assert cd.DiskReader(files=walk.files, git=walk.git).lane(layout()).small is False
    assert cd.DiskReader(files=walk.files, git=FakeGit()).lane(layout()).small is False


# --- a small unit passes QA's step and the content step, and is not asked the plan's checks -----

SMALL_REQUEST = "# Request\n\n**Lane:** small\n"


def _small_walk(card: str | None = None, nfdr: str | None = None, worktrees=None,
                **walk_arguments) -> Walk:
    """A fresh walk over a request labelled small, on the card and NFDR given, with no spec,
    design or plan on the branch. `worktrees` is the walk's change worktree port, or a function
    of the walk that makes one."""
    def prepare(walk):
        walk.files.write_text(_MAIN_REQUEST, SMALL_REQUEST)
        if worktrees is not None:
            walk._worktrees = worktrees(walk) if callable(worktrees) else worktrees
        if card is not None:
            walk.files.write_text(CARD_PATH, card)
        if nfdr is not None:
            walk.files.write_text(NFDR_PATH, nfdr)

    return Walk(before_start=prepare, **walk_arguments)


def test_a_small_unit_passes_red_behaviour_and_content_whatever_the_card_says():
    walk = _small_walk(BEHAVE_CARD, "## 9\n\nNothing about Behave.\n")

    history = walk.state["history"]
    assert walk.state["ended"] is None
    assert history.index("red-behaviour passed — Lane: small") < history.index(
        "content passed — Lane: small")
    assert walk.skills_launched == ["development-implementation"]
    assert not [line for line in history if "no-way-in" in line or "missing-text" in line]


def test_a_fresh_small_walk_enters_at_red_behaviour_and_describe_names_it():
    files = FakeFiles({_MAIN_REQUEST: SMALL_REQUEST})

    assert describe(build(files)).entry == "red-behaviour"
    walk = _small_walk()
    assert "entering at red-behaviour" in walk.notifier.messages[0]


def test_a_small_walk_started_again_after_changelog_enters_at_code_integrity():
    git = audited_git(skills=(), marker=True)
    git.paths.setdefault(KEY, set()).add(CHANGELOG_REPORT_PATH)
    files = FakeFiles({_MAIN_REQUEST: SMALL_REQUEST})
    processes = FakeProcesses()

    assert describe(build(files, git=git)).entry == "code-integrity"
    start(build(files, git=git, processes=processes))

    assert [argv[1] for argv in processes.launched] == ["development-code-integrity"]


def test_an_ask_left_by_the_small_units_implementation_is_turned_down_and_the_walk_goes_on():
    walk = _small_walk()
    land(walk.files, walk.git, "implementation")
    walk.files.write_text(layout().qa_ask, "scenario 2 needs a login step\n")

    walk.advance("implementation")

    assert ("implementation asked QA — turned down: QA's step passed this change — Lane: small"
            in walk.state["history"])
    assert walk.skills_launched[-1] == "changelog-line"


def test_qa_applies_exits_one_on_a_small_unit():
    qa = _qa_command_world()
    qa.files.write_text(_MAIN_REQUEST, SMALL_REQUEST)

    status, out, _ = _ask_qa_applies(qa)

    assert (status, out) == (1, "red-behaviour does not apply — Lane: small\n")


def _small_walk_at_the_seal(card: str, **walk_arguments) -> Walk:
    walk = _small_walk(card, **walk_arguments)
    _give_the_close_its_report(walk)
    for step_id in ("implementation", "changelog", "code-integrity", "code-quality", "security"):
        land(walk.files, walk.git, step_id)
        if step_id == "code-integrity":
            walk.files.write_text(f"{BRANCH_CHANGE}/code-integrity-report.md",
                                  f"{PASSING_REPORT}\nLane check: small\n")
        walk.advance(step_id)
    return walk


def test_the_close_runs_on_a_small_unit_as_on_every_unit():
    none = _small_walk_at_the_seal(NONE_CARD)
    assert f"close passed — Test command: none; {CLOSE_NONE_READ}" in none.state["history"]
    assert none.skills_launched[-1] == "tobiishi-seal"

    behave = _small_walk_at_the_seal(BEHAVE_CARD)
    history = behave.state["history"]
    assert CLOSE_PASS_LINE in history
    assert history.index(CLOSE_PASS_LINE) < history.index("launched seal")
    assert behave.processes.calls[-1]["env"][cd.CLOSE_VERDICT_VARIABLE] == CLOSE_PASS_LINE


def test_the_environment_check_is_never_asked_on_a_small_unit():
    checker = FakeEnvironmentCheck(cd.EnvironmentCheckUnavailable("no plan"))
    walk = _small_walk(environment_check=checker)
    land(walk.files, walk.git, "implementation")

    walk.advance("implementation")

    assert checker.calls == []
    assert walk.state["ended"] is None
    assert walk.skills_launched == ["development-implementation", "changelog-line"]


def test_a_full_unit_with_no_plan_halts_both_checks_as_today():
    unavailable = Walk(environment_check=FakeEnvironmentCheck(
        cd.EnvironmentCheckUnavailable("no plan")), through="plan")
    assert "environment-check-unavailable" in unavailable.state["ended_reason"]

    shape = _shape_walk(None, [_task(1)])
    assert shape.state["ended_reason"] == "stopped at implementation: unreadable-plan"


# --- the branch and worktree a small unit's first run needs are made by the walk ----------------


class _WorktreesThatSeeTheLaunches(FakeWorktrees):
    """A `FakeWorktrees` that notes how many runs the walk had launched when each `ensure` came."""

    def __init__(self, processes, **arguments):
        super().__init__(**arguments)
        self._processes = processes
        self.launched_before: list[int] = []

    def ensure(self, change):
        self.launched_before.append(len(self._processes.launched))
        return super().ensure(change)


def test_ensure_is_asked_after_both_passes_and_before_the_implementation_launch():
    walk = _small_walk(worktrees=lambda made: _WorktreesThatSeeTheLaunches(made.processes))

    history = walk.state["history"]
    assert history.index("content passed — Lane: small") < history.index("launched implementation")
    assert walk.worktrees.launched_before == [0]
    assert walk.worktrees.calls[0].key == KEY
    assert walk.skills_launched == ["development-implementation"]
    assert walk.worktrees.made == [KEY]


def test_a_worktree_that_cannot_be_made_halts_before_any_launch():
    walk = _small_walk(worktrees=FakeWorktrees(outcome=cd.WorktreeOutcome(False, "no git here")))

    assert walk.state["ended"] == "halted"
    assert walk.state["ended_reason"] == (
        "stopped at implementation: worktree-not-created — no git here")
    assert walk.processes.launched == []


def test_a_resumed_small_walk_whose_pair_exists_launches_with_nothing_made():
    walk = _small_walk(worktrees=FakeWorktrees(branches=[KEY], worktrees=[KEY]))

    assert walk.state["ended"] is None
    assert walk.skills_launched == ["development-implementation"]
    assert walk.worktrees.made == []
    assert len(walk.worktrees.calls) == 1


def test_a_full_unit_is_never_asked_to_make_a_worktree():
    walk = Walk(through="plan")

    assert walk.worktrees.calls == []


# --- the seal is handed the lane of a small unit and no other launch is ------------------------

# Named by its literal, as the close's variable is, so the guards run on the code before the
# change too; the first test pins the engine's constants to it.
LANE_VARIABLE = "KENSAIAPP_LANE"


def test_the_engine_names_the_lane_variable_and_its_small_value():
    assert (cd.LANE_VARIABLE, cd.LANE_SMALL) == (LANE_VARIABLE, "small")


def test_the_seal_launch_of_a_small_unit_carries_the_lane_variable():
    walk = _small_walk_at_the_seal(NONE_CARD)

    (seal,) = _seal_launches(walk)
    assert seal["env"][LANE_VARIABLE] == "small"


def test_a_full_an_unlabelled_and_a_relabelled_unit_hand_the_seal_no_lane():
    def labelled(text):
        return lambda walk: walk.files.write_text(_MAIN_REQUEST, text)

    for before_start in (labelled("# Request\n\n**Lane:** full\n"), labelled("# Request\n")):
        walk = Walk(through="audit", before_start=before_start)

        (seal,) = _seal_launches(walk)
        assert LANE_VARIABLE not in seal["env"]
    # Relabelled: `main`'s copy still reads small, the branch's reads full.
    relabelled = _relabelled_walk_to_the_seal()
    assert relabelled.files.read_text(_MAIN_REQUEST) == SMALL_REQUEST
    (seal,) = _seal_launches(relabelled)
    assert LANE_VARIABLE not in seal["env"]


def test_every_other_launch_and_the_end_hook_has_the_lane_variable_removed_even_when_inherited():
    inherited = {"PATH": "/usr/bin", LANE_VARIABLE: "small"}
    walk = _small_walk_at_the_seal(NONE_CARD, environ=inherited)

    holding = [call["argv"][1] for call in walk.processes.calls if LANE_VARIABLE in call["env"]]
    assert holding == ["tobiishi-seal"]

    hooked = HookedWalk(environ=inherited)
    land(hooked.files, hooked.git, "seal")
    hooked.engine().advance("seal", "completed")
    assert LANE_VARIABLE not in hooked.hook_calls[0]["env"]
    assert hooked.hook_calls[0]["env"]["PATH"] == "/usr/bin"


# --- the walk table reads the lane once its open has landed ------------------------------------


def _walk_whose_open_wrote(request: str):
    """A walk on the `walk` table, started with a station open, and its `open` landed on a change
    whose request reads as given. Returns the disk, the git, the process port and the engine
    maker, so the steps after `open` can land one by one."""
    files = FakeFiles({CARD_PATH: NONE_CARD})
    git = FakeGit()
    git.shukuba_keys.add(KEY)
    processes = FakeProcesses()
    lock = FakeLock()

    def engine():
        return walk_build(files, git=git, processes=processes, lock=lock)

    start(engine())
    files.write_text(STATION, "station")
    engine().advance("station", "completed")
    files.write_text(_MAIN_REQUEST, request)
    engine().advance("open", "completed")
    return files, git, processes, engine


def _skills(processes) -> list[str]:
    return [argv[1] for argv in processes.launched]


def test_a_walk_whose_open_writes_small_goes_station_open_the_small_lane_then_refine():
    files, git, processes, engine = _walk_whose_open_wrote(SMALL_REQUEST)

    assert _skills(processes) == ["shukuba-open", "tobiishi-open", "development-implementation"]
    for step_id in (
        "implementation",
        "changelog",
        "code-integrity",
        "code-quality",
        "security",
        "seal",
    ):
        land(files, git, step_id)
        if step_id == "code-integrity":
            files.write_text(f"{BRANCH_CHANGE}/code-integrity-report.md",
                             f"{PASSING_REPORT}\nLane check: small\n")
        engine().advance(step_id, "completed")

    assert _skills(processes) == [
        "shukuba-open", "tobiishi-open", "development-implementation", "changelog-line",
        "development-code-integrity", "development-security", "tobiishi-seal", "shukuba-refine"]


def test_a_walk_whose_open_writes_full_goes_on_to_specs():
    _, _, processes, _ = _walk_whose_open_wrote("# Request\n\n**Lane:** full\n")

    assert _skills(processes) == ["shukuba-open", "tobiishi-open", "development-specs"]


# --- a marker the relabel commit sits above is no marker ----------------------------------------

RELABEL = ("f0f0f0", f"senior-engineer: {KEY} — relabelled full")


def _commits_reader(*newest_first) -> cd.DiskReader:
    return cd.DiskReader(files=FakeFiles(), git=FakeGit(commits={KEY: list(newest_first)}))


def test_a_marker_older_than_the_relabel_commit_is_no_marker():
    assert _commits_reader(RELABEL, MARKER).marker_commit(layout()) is None


def test_a_marker_newer_than_the_relabel_commit_is_found():
    assert _commits_reader(MARKER, RELABEL).marker_commit(layout()) == MARKER[0]


def test_with_no_relabel_commit_the_marker_is_found_as_today():
    assert _commits_reader(MARKER).marker_commit(layout()) == MARKER[0]


def test_relabel_commit_answers_the_sha_or_none():
    assert _commits_reader(MARKER, RELABEL).relabel_commit(layout()) == RELABEL[0]
    assert _commits_reader(MARKER).relabel_commit(layout()) is None


def test_another_changes_relabel_commit_is_not_this_ones():
    other = ("e1e1e1", "senior-engineer: 2026-09-16_other — relabelled full")

    assert _commits_reader(other, MARKER).marker_commit(layout()) == MARKER[0]
    assert _commits_reader(MARKER, other).relabel_commit(layout()) is None


# --- a small unit found not small is relabelled full and walks the full lane ---------------------

BRANCH_REQUEST = f"{BRANCH_CHANGE}/change_request.md"
BRANCH_INTEGRITY = f"{BRANCH_CHANGE}/code-integrity-report.md"
BRANCH_CHANGELOG = f"{BRANCH_CHANGE}/changelog-report.md"
SMALL_FOLDER = f"{BRANCH_CHANGE}/small_lane"
# A request with a second `small` on the label's own line and another beyond it, so a rewrite that
# touches more than the label's one word shows.
SMALL_BYTES = "# Request\r\n\r\n**Lane:** small <!-- small, per the PM -->\r\n\r\nSmall edit.\r\n"
FULL_BYTES = SMALL_BYTES.replace("**Lane:** small", "**Lane:** full", 1)
FULL_CHECK = "Lane check: full — clause 3: the diff reaches a test"
RELABEL_SUBJECT = f"senior-engineer: {KEY} — relabelled full"


def _small_walk_at_integrity(report: str, *, request: str = SMALL_BYTES) -> Walk:
    """A small walk whose implementation and changelog have landed, the branch holding the
    request, both reports and the integrity report given, and the integrity run just ended."""
    walk = _small_walk()
    land(walk.files, walk.git, "implementation")
    walk.advance("implementation")
    land(walk.files, walk.git, "changelog")
    walk.files.write_text(BRANCH_CHANGELOG, "changelog\n")
    walk.advance("changelog")
    walk.files.write_text(BRANCH_REQUEST, request)
    walk.files.write_text(BRANCH_INTEGRITY, report)
    return walk


def _builder_call(walk: Walk) -> list[str] | None:
    return next((call["argv"] for call in walk.processes.calls
                 if any(token.endswith("commit_builder.py") for token in call["argv"])), None)


def _flag_values(argv: list[str], flag: str) -> list[str]:
    values = []
    for token in argv[argv.index(flag) + 1:]:
        if token.startswith("--"):
            break
        values.append(token)
    return values


def _entry_of_a_walk_started_again(walk: Walk) -> str:
    """Where a start would enter on this walk's disk once its state is gone, as after a stop."""
    files = FakeFiles({path: text for path, text in walk.files.files.items()
                       if not path.startswith(os.path.normpath(LOGS))})
    return describe(build(files, git=walk.git)).entry


def test_a_small_unit_whose_report_says_full_is_relabelled_and_specs_launches_next():
    walk = _small_walk_at_integrity(f"{PASSING_REPORT}\n{FULL_CHECK}\n")
    messages_before = len(walk.notifier.messages)

    walk.advance("code-integrity")

    assert walk.files.read_text(BRANCH_REQUEST) == FULL_BYTES
    call = _builder_call(walk)
    assert call[call.index("--subject") + 1] == RELABEL_SUBJECT
    assert call[call.index("--repo") + 1] == f"{WORKTREE}"
    assert sorted(_flag_values(call, "--staged")) == sorted([
        f"{CHANGE_REL}/changelog-report.md", f"{CHANGE_REL}/small_lane/changelog-report.md",
        f"{CHANGE_REL}/code-integrity-report.md",
        f"{CHANGE_REL}/small_lane/code-integrity-report.md"])
    assert _flag_values(call, "--add") == [f"{CHANGE_REL}/change_request.md"]
    assert f"relabelled full — {FULL_CHECK}" in walk.state["history"]
    assert walk.skills_launched[-1] == "development-specs"
    assert len(walk.notifier.messages) == messages_before
    assert walk.files.read_text(f"{SMALL_FOLDER}/code-integrity-report.md") is not None
    assert walk.files.read_text(f"{SMALL_FOLDER}/changelog-report.md") == "changelog\n"
    assert walk.files.read_text(BRANCH_INTEGRITY) is None
    assert walk.files.read_text(BRANCH_CHANGELOG) is None


def test_a_report_with_no_lane_check_line_relabels():
    walk = _small_walk_at_integrity(PASSING_REPORT)

    walk.advance("code-integrity")

    assert "relabelled full — no Lane check line" in walk.state["history"]
    assert walk.skills_launched[-1] == "development-specs"


def test_two_lane_check_lines_one_of_them_small_relabels():
    walk = _small_walk_at_integrity(f"{PASSING_REPORT}\nLane check: small\n{FULL_CHECK}\n")

    walk.advance("code-integrity")

    assert f"relabelled full — Lane check: small; {FULL_CHECK}" in walk.state["history"]
    assert walk.skills_launched[-1] == "development-specs"


def test_a_lone_lane_check_small_does_not_relabel():
    walk = _small_walk_at_integrity(f"{PASSING_REPORT}\nLane check: small\n")

    walk.advance("code-integrity")

    assert _builder_call(walk) is None
    assert walk.files.read_text(BRANCH_REQUEST) == SMALL_BYTES
    assert walk.skills_launched[-1] == "development-security"


def test_a_stopped_integrity_report_halts_and_leaves_the_label_small():
    walk = _small_walk_at_integrity("Integrity: stopped\n")

    walk.advance("code-integrity")

    assert walk.state["ended"] == "halted"
    assert walk.state["ended_reason"].endswith("integrity-stopped")
    assert walk.files.read_text(BRANCH_REQUEST) == SMALL_BYTES
    assert _builder_call(walk) is None


class _ProcessesRefusingTheBuilder(FakeProcesses):
    """Every call succeeds except the commit builder's, which exits 1."""

    def run(self, argv, **arguments) -> int:
        exited = super().run(argv, **arguments)
        return 1 if any(token.endswith("commit_builder.py") for token in argv) else exited


def test_a_refused_relabel_commit_halts_relabel_failed_and_puts_everything_back():
    walk = _small_walk_at_integrity(f"{PASSING_REPORT}\n{FULL_CHECK}\n")
    walk.processes = _ProcessesRefusingTheBuilder()

    walk.advance("code-integrity")

    assert walk.state["ended"] == "halted"
    assert walk.state["ended_reason"].startswith("stopped at code-integrity: relabel-failed — ")
    assert "exited 1" in walk.state["ended_reason"]
    assert walk.files.read_text(BRANCH_REQUEST) == SMALL_BYTES
    assert walk.files.read_text(BRANCH_CHANGELOG) == "changelog\n"
    assert walk.files.read_text(BRANCH_INTEGRITY) == f"{PASSING_REPORT}\n{FULL_CHECK}\n"
    assert walk.files.read_text(f"{SMALL_FOLDER}/changelog-report.md") is None
    assert walk.files.read_text(f"{SMALL_FOLDER}/code-integrity-report.md") is None
    assert any(call["argv"][3:5] == ["reset", "--quiet"] for call in walk.processes.calls)
    assert not [argv for argv in walk.processes.launched if argv[0] == SKILL_LAUNCHER]


class _FilesRefusing(FakeFiles):
    """A disk that raises `OSError("disk full")` on a write to, or a move from or to, any path
    in `refused`, once armed; everything else as `FakeFiles`."""

    def __init__(self, files, refused):
        super().__init__(files)
        self.refused = {os.path.normpath(path) for path in refused}

    def _check(self, *paths):
        if self.refused & {os.path.normpath(path) for path in paths}:
            raise OSError("disk full")

    def write_text(self, path, text):
        self._check(path)
        super().write_text(path, text)

    def replace(self, source, destination):
        self._check(source, destination)
        super().replace(source, destination)


def _refusing(walk: Walk, *refused: str) -> None:
    walk.files = _FilesRefusing(walk.files.files, refused)


class _ProcessesRefusingTheBuilderAndTheUnstaging(FakeProcesses):
    def run(self, argv, **arguments) -> int:
        exited = super().run(argv, **arguments)
        refused = any(token.endswith("commit_builder.py") for token in argv) or "reset" in argv
        return 1 if refused else exited


def test_a_refused_relabel_commit_names_the_builder_as_its_fixed_words_do():
    walk = _small_walk_at_integrity(f"{PASSING_REPORT}\n{FULL_CHECK}\n")
    walk.processes = _ProcessesRefusingTheBuilder()

    walk.advance("code-integrity")

    assert walk.state["ended_reason"] == (
        "stopped at code-integrity: relabel-failed — commit_builder commit exited 1")


def test_a_relabel_whose_request_cannot_be_written_halts_and_puts_both_reports_back():
    walk = _small_walk_at_integrity(f"{PASSING_REPORT}\n{FULL_CHECK}\n")
    _refusing(walk, BRANCH_REQUEST)

    walk.advance("code-integrity")

    assert walk.state["ended_reason"] == (
        "stopped at code-integrity: relabel-failed — writing change_request.md failed: disk full")
    assert walk.files.read_text(BRANCH_REQUEST) == SMALL_BYTES
    assert walk.files.read_text(BRANCH_CHANGELOG) == "changelog\n"
    assert walk.files.read_text(BRANCH_INTEGRITY) == f"{PASSING_REPORT}\n{FULL_CHECK}\n"
    assert _builder_call(walk) is None


def test_a_report_that_cannot_be_moved_halts_and_puts_back_the_one_that_moved():
    walk = _small_walk_at_integrity(f"{PASSING_REPORT}\n{FULL_CHECK}\n")
    _refusing(walk, f"{SMALL_FOLDER}/code-integrity-report.md")

    walk.advance("code-integrity")

    assert walk.state["ended_reason"] == ("stopped at code-integrity: relabel-failed — "
                                          "moving code-integrity-report.md failed: disk full")
    assert walk.files.read_text(BRANCH_REQUEST) == SMALL_BYTES
    assert walk.files.read_text(BRANCH_CHANGELOG) == "changelog\n"
    assert walk.files.read_text(f"{SMALL_FOLDER}/changelog-report.md") is None
    assert _builder_call(walk) is None


def test_what_a_failed_relabel_could_not_put_back_follows_in_parentheses():
    walk = _small_walk_at_integrity(f"{PASSING_REPORT}\n{FULL_CHECK}\n")
    walk.processes = _ProcessesRefusingTheBuilderAndTheUnstaging()

    walk.advance("code-integrity")

    assert walk.state["ended_reason"] == (
        "stopped at code-integrity: relabel-failed — commit_builder commit exited 1 "
        "(unstaging the relabel failed: git reset exited 1)")
    assert walk.files.read_text(BRANCH_REQUEST) == SMALL_BYTES


def test_a_small_walk_started_again_after_a_refused_relabel_runs_integrity_again_and_relabels():
    """CP-1566, CP-1567: a small unit whose integrity report does not hold it small is owed the
    full lane, also when the relabel did not happen in the walk that read the report. A start
    that entered past the integrity step would seal it on the small lane."""
    walk = _small_walk_at_integrity(f"{PASSING_REPORT}\n{FULL_CHECK}\n")
    walk.processes = _ProcessesRefusingTheBuilder()
    walk.advance("code-integrity")
    assert walk.state["ended_reason"].startswith("stopped at code-integrity: relabel-failed")

    assert _entry_of_a_walk_started_again(walk) == "code-integrity"
    walk.processes = FakeProcesses()
    start(walk.engine())
    assert walk.skills_launched == ["development-code-integrity"]

    walk.advance("code-integrity")

    assert walk.files.read_text(BRANCH_REQUEST) == FULL_BYTES
    assert f"relabelled full — {FULL_CHECK}" in walk.state["history"]
    assert walk.skills_launched[-1] == "development-specs"


def test_a_small_walk_started_over_an_unsettled_report_with_no_lane_check_runs_integrity_again():
    # The integrity run wrote its report, and the walk stopped before the run's end was settled.
    walk = _small_walk_at_integrity(PASSING_REPORT)

    assert _entry_of_a_walk_started_again(walk) == "code-integrity"


def test_a_small_walk_started_over_a_lone_lane_check_small_enters_at_security():
    walk = _small_walk_at_integrity(f"{PASSING_REPORT}\nLane check: small\n")

    assert _entry_of_a_walk_started_again(walk) == "security"


def _relabelled_walk_to_the_seal() -> Walk:
    """A small unit relabelled full by its integrity report, then walked on the full lane until
    its seal launches: every run from `specs` landing, every producer's audit landing."""
    walk = _small_walk_at_integrity(f"{PASSING_REPORT}\n{FULL_CHECK}\n")
    walk.advance("code-integrity")
    walk.git.commits[KEY].insert(0, ("f0f0f0", RELABEL_SUBJECT))
    walk.git.paths[KEY].discard(CHANGELOG_REPORT_PATH)
    for step_id in ("specs", "design", "plan"):
        land(walk.files, walk.git, step_id)
        walk.advance(step_id)
    walk.git.commits[KEY].insert(0, ("b2b2b2", MARKER[1]))
    walk.git.bodies["b2b2b2"] = MARKER_BODY
    walk.advance("implementation")
    land(walk.files, walk.git, "changelog")
    walk.advance("changelog")
    walk.files.write_text(BRANCH_INTEGRITY, PASSING_REPORT)
    walk.advance("code-integrity")
    land(walk.files, walk.git, "security")
    walk.advance("security")
    for skill in PRODUCERS:
        land(walk.files, walk.git, "audit", skill)
        walk.advance(f"audit-{skill}")
    return walk


def test_a_relabelled_unit_is_audited_over_every_producer_and_sealed_with_no_lane():
    walk = _relabelled_walk_to_the_seal()

    after = walk.skills_launched[walk.skills_launched.index("development-specs"):]
    assert after == [
        "development-specs", "development-design", "development-plan",
        "development-implementation", "changelog-line", "development-code-integrity",
        "development-security", *["development-audit"] * len(PRODUCERS), "tobiishi-seal"]
    (seal,) = _seal_launches(walk)
    assert LANE_VARIABLE not in seal["env"]


def test_after_the_relabel_the_unit_walks_the_full_lane_from_specs():
    walk = _small_walk_at_integrity(f"{PASSING_REPORT}\n{FULL_CHECK}\n")
    walk.advance("code-integrity")
    # The relabel commit as git holds it, newest, over the small run's marker; the changelog report
    # is no longer on the branch at its old path.
    walk.git.commits[KEY].insert(0, ("f0f0f0", RELABEL_SUBJECT))
    walk.git.paths[KEY].discard(CHANGELOG_REPORT_PATH)
    assert _entry_of_a_walk_started_again(walk) == "specs"

    for step_id in ("specs", "design", "plan"):
        land(walk.files, walk.git, step_id)
        walk.advance(step_id)
    assert _entry_of_a_walk_started_again(walk) == "implementation"
    walk.git.commits[KEY].insert(0, ("b2b2b2", MARKER[1]))
    walk.git.bodies["b2b2b2"] = MARKER_BODY
    walk.advance("implementation")
    land(walk.files, walk.git, "changelog")
    walk.advance("changelog")
    walk.files.write_text(BRANCH_INTEGRITY, PASSING_REPORT)
    walk.advance("code-integrity")
    land(walk.files, walk.git, "security")
    walk.advance("security")

    after = walk.skills_launched[walk.skills_launched.index("development-specs"):]
    assert after[:8] == [
        "development-specs", "development-design", "development-plan",
        "development-implementation", "changelog-line", "development-code-integrity",
        "development-security", "development-audit"]
    history = walk.state["history"]
    close = next(line for line in history if line.startswith("close passed"))
    assert history.index("security landed") < history.index(close)


def test_a_relabelled_walk_stopped_and_started_again_walks_the_full_lane():
    files = FakeFiles({_MAIN_REQUEST: SMALL_REQUEST, BRANCH_REQUEST: FULL_BYTES})
    git = FakeGit(commits={KEY: [("f0f0f0", RELABEL_SUBJECT), MARKER]})

    assert cd.DiskReader(files=files, git=git).lane(layout()).small is False
    assert describe(build(files, git=git)).entry == "specs"


def test_a_full_unit_whose_report_carries_a_lane_check_rewrites_nothing():
    for check in ("Lane check: small", FULL_CHECK):
        walk = Walk(through="changelog")
        walk.files.write_text(BRANCH_INTEGRITY, f"{PASSING_REPORT}\n{check}\n")

        walk.advance("code-integrity")

        assert _builder_call(walk) is None
        assert walk.files.read_text(BRANCH_REQUEST) is None
        assert walk.skills_launched[-1] == "development-security"


def test_a_full_request_is_never_rewritten_to_small_by_any_report():
    reports = [PASSING_REPORT, f"{PASSING_REPORT}\nLane check: small\n",
               f"{PASSING_REPORT}\n{FULL_CHECK}\n",
               f"{PASSING_REPORT}\nLane check: small\n{FULL_CHECK}\n"]
    for request in (FULL_BYTES, "# Request\n"):
        for report in reports:
            walk = Walk(through="changelog")
            walk.files.write_text(BRANCH_REQUEST, request)
            walk.files.write_text(BRANCH_INTEGRITY, report)

            walk.advance("code-integrity")

            assert walk.files.read_text(BRANCH_REQUEST) == request
            assert _builder_call(walk) is None


# --- a whole small walk, and the same walk on a full request beside it ---------------------------

SMALL_LANE_SKILLS = ["development-implementation", "changelog-line", "development-code-integrity",
                     "development-security", "tobiishi-seal"]
FULL_LANE_ONLY_SKILLS = {"development-specs", "development-design", "development-plan",
                         "development-audit"}


def _walk_every_step_landing(request: str | None) -> Walk:
    """A fresh walk on the NONE card, its request labelled as given (none when `None`), every run
    it launches landing in turn until the walk is sealed. The integrity report of a small unit
    carries the lone `Lane check: small` line, so the unit stays small."""
    def prepare(walk):
        walk.files.write_text(CARD_PATH, NONE_CARD)
        if request is not None:
            walk.files.write_text(_MAIN_REQUEST, request)

    walk = Walk(before_start=prepare)
    _give_the_close_its_report(walk)
    small = request == SMALL_REQUEST
    steps = (
        ["implementation", "changelog", "code-integrity", "code-quality", "security"]
        if small
        else [
            "specs",
            "design",
            "plan",
            "implementation",
            "changelog",
            "code-integrity",
            "code-quality",
            "security",
        ]
    )
    for step_id in steps:
        land(walk.files, walk.git, step_id)
        if step_id == "code-integrity" and small:
            walk.files.write_text(BRANCH_INTEGRITY, f"{PASSING_REPORT}\nLane check: small\n")
        walk.advance(step_id)
    if not small:
        for skill in PRODUCERS:
            land(walk.files, walk.git, "audit", skill)
            walk.advance(f"audit-{skill}")
    land(walk.files, walk.git, "seal")
    walk.advance("seal")
    return walk


def test_a_whole_small_walk_launches_the_five_skills_in_order_and_speaks_twice():
    assert describe(build(FakeFiles({_MAIN_REQUEST: SMALL_REQUEST}))).entry == "red-behaviour"

    walk = _walk_every_step_landing(SMALL_REQUEST)

    history = walk.state["history"]
    assert history.index("red-behaviour passed — Lane: small") < history.index(
        "content passed — Lane: small")
    assert walk.skills_launched == SMALL_LANE_SKILLS
    assert not FULL_LANE_ONLY_SKILLS & set(walk.skills_launched)
    close = next(line for line in history if line.startswith("close passed — "))
    assert history.index("security landed") < history.index(close) < history.index("launched seal")
    assert walk.state["ended"] == "sealed"
    assert len(walk.notifier.messages) == 2


def test_the_same_walk_on_a_full_request_launches_today_s_steps_in_order():
    full = _walk_every_step_landing("# Request\n\n**Lane:** full\n")
    unlabelled = _walk_every_step_landing(None)

    assert full.skills_launched == [
        "development-specs", "development-design", "development-plan",
        "development-implementation", "changelog-line", "development-code-integrity",
        "development-security", "development-audit", "development-audit", "development-audit",
        "development-audit", "tobiishi-seal"]
    assert full.state["ended"] == "sealed"
    assert full.state["history"] == unlabelled.state["history"]
    assert full.notifier.messages == unlabelled.notifier.messages
    assert full.worktrees.calls == []


# --- development-specs takes a relabelled unit's existing branch ---------------------------------


def _skill_step(skill: str, step: str, next_step: str) -> str:
    """One step of a tracked skill, its line wrapping undone."""
    text = _tracked_text(f"skills/{skill}/SKILL.md")
    start = text.index(step)
    return " ".join(text[start:text.index(next_step, start)].split())


# --- changelog-line judges a small unit from the request and the branch --------------------------

CHANGELOG_LINE = "content-editor/.claude/skills/changelog-line"


def _changelog_line_step_four() -> str:
    return _skill_step(CHANGELOG_LINE, "### 4 — Read and judge", "### 5 —")


def _changelog_line_prompt() -> str:
    return " ".join(_tracked_text(f"skills/{CHANGELOG_LINE}/prompts/thin.md").split())


def test_changelog_line_judges_a_small_unit_from_the_request_and_the_branch():
    step = _changelog_line_step_four()

    assert ("Read `change_request.md` alone, and judge what was built from it and the branch."
            in step)
    assert "`<CORE>/doctrine/flow/development_flow.md` § *The small lane*" in step
    assert ("- the **change's record**: `change_request.md`, `change_spec.md`, `change_design.md`, "
            "`tl_instruction.md`, or, on a change whose design reads `**Needs a plan:** no`, the "
            "first three alone, or, on a small change, `change_request.md` alone;"
            ) in _changelog_line_prompt()


def test_changelog_line_does_not_halt_for_the_absent_spec_design_and_plan_on_a_small_unit():
    step = _changelog_line_step_four()

    assert "The absence of the other three is not a halt." in step
    # The four-file read stands, first, for every other unit.
    assert step.index("Read the change's `change_request.md`, `change_spec.md`, "
                      "`change_design.md` and `tl_instruction.md`") < step.index(
                          "On a small change")


# --- development-code-integrity reads the request and reports the lane --------------------------

CODE_INTEGRITY = "senior-engineer/.claude/skills/development-code-integrity"


def _code_integrity_text() -> str:
    return " ".join(_tracked_text(f"skills/{CODE_INTEGRITY}/SKILL.md").split())


def test_code_integrity_takes_the_request_as_a_small_units_intent():
    text = _code_integrity_text()

    assert "**On a small change the request is the intent.**" in text
    assert "Its `change_request.md` **Request** is the intent every test is derived from" in text
    assert "`<CORE>/doctrine/flow/development_flow.md` § *The small lane*" in text
    assert "and the run does not STOP for it." in text
    # The STOP for no intent stands for every other unit.
    assert ("**If there is genuinely no intent to read** — no spec, no request on a small change, "
            "and (interactively) no owner expectations — **STOP**") in text


def test_code_integrity_names_both_lane_check_forms():
    text = _code_integrity_text()

    assert "Write `Lane check: small` when all six hold." in text
    assert "Write `Lane check: full — <reason>` when any fails" in text
    assert "names each failing clause by number and says why" in text
    assert "`Lane check: full — clause 4: the diff adds the module <path>`" in text
    assert "write exactly one bare line beginning `Lane check:`" in text


def test_code_integrity_reports_a_deferred_line_as_not_small_and_skips_the_four_checks():
    text = _code_integrity_text()

    assert "**On a small change the four checks are not run.**" in text
    assert "A `Deferred:` line on a small change's newest marker is reported in the lane check " \
           "instead" in text
    assert ("A small change whose newest closing marker carries a `Deferred:` line is "
            "`Lane check: full — <reason>` with the reason naming that line, quoted whole.") in text


def test_code_integrity_writes_no_lane_check_line_on_a_full_unit():
    text = _code_integrity_text()

    assert "A full-lane change's report carries no `Lane check:` line." in text
    assert "anything but exactly one `Lane check: small` relabels the change full" in text


def test_code_integrity_lane_check_carries_the_rulings():
    text = _code_integrity_text()
    start = text.index("**The lane check — a small change only**")
    end = text.find("- **", start + 1)
    bullet = text[start:end if end != -1 else len(text)]

    assert ("Where the request handed on a how under that allowance, a diff that also changes any "
            "other file, a fallback the station allowed included, fails clause 2.") in bullet
    assert "the build: a diff that also changes any other file" not in bullet
    assert ("Clause 2 does not fail for the form of the record that a change of a record only or a "
            "proving run writes (its file, its headings, its layout), because that form is the "
            "developer's choice.") in bullet
    assert ("A line, a mark or a file format that the product's own code writes or reads is not "
            "such a record, and a request that left the form of one open still fails "
            "clause 2.") in bullet
    assert ("Clause 2 does not fail either for a choice that the code on `main`, at the places the "
            "request names, allows only one way to make.") in bullet
    assert "Lane check: small" in bullet
    assert "Lane check: full — <reason>" in bullet
    assert "fails clause 2" in bullet


# --- the label is written at open ---------------------------------------------------------------

CHANGE_REQUEST_TEMPLATE = "core/templates/change_request_template.md"
UNFILLED_LANE_VALUE = "<small | full>"


def _lane_lines(text: str) -> list[str]:
    return [line for line in text.splitlines() if line.startswith("**Lane:**")]


def test_the_template_holds_exactly_one_lane_line_in_its_header_block():
    template = _tracked_text(CHANGE_REQUEST_TEMPLATE)
    header = template[:template.index("\n---\n\n> **PLACEHOLDER")]

    (lane,) = _lane_lines(template)
    assert lane in header
    names = [line.split(":**")[0] for line in header.splitlines() if line.startswith("**")]
    assert names.index("**Lane") == names.index("**Behaviour") + 1
    assert "**Category" in names
    assert lane.startswith(f"**Lane:** {UNFILLED_LANE_VALUE}")


def test_tobiishi_open_step_five_writes_the_label_by_all_six_clauses():
    step = _skill_step("pm/.claude/skills/tobiishi-open", "### Step 5 — Write the change request",
                       "\n### Step 6")

    assert "**Lane — yours to set, every time.**" in step
    assert "§ *The small lane*" in step
    assert "all six clauses together" in step
    assert "Write `**Lane:** small` only when all six hold, and `**Lane:** full` otherwise." \
        in step
    assert "Write exactly one `**Lane:**` line" in step
    assert "Judge the least change that reaches the station" in " ".join(step.split())
    assert step.index("**Lane — yours to set") < step.index("**No `Project:` field**")
    assert step.index("**Category and Behaviour") < step.index("**Lane — yours to set")


@pytest.mark.parametrize("value, small", [("small", True), ("full", False)])
def test_the_template_filled_for_a_small_and_a_full_unit_reads_small_and_full(value, small):
    template = _tracked_text(CHANGE_REQUEST_TEMPLATE)
    filled = template.replace(f"**Lane:** {UNFILLED_LANE_VALUE}", f"**Lane:** {value}", 1)

    assert len(_lane_lines(filled)) == 1
    assert cd.lane_reading(filled).small is small


def test_the_unfilled_template_reads_full():
    reading = cd.lane_reading(_tracked_text(CHANGE_REQUEST_TEMPLATE))

    assert reading.small is False


def test_the_placeholders_stage_sequence_does_not_say_every_change_walks_every_stage():
    placeholder = " ".join(_tracked_text(CHANGE_REQUEST_TEMPLATE).split("PLACEHOLDER")[1].split())

    assert "On the small lane (`**Lane:** small`)" in placeholder
    assert ("On the full lane: specs → spec-review → spec-fold → red-behaviour → "
            "design → plan (only when the design's `Needs a plan:` line reads `yes`) → "
            "content") in placeholder
    assert "carries it: specs" not in placeholder


# --- the two sentences that said the chain does not carry that lane ------------------------------


def _flat(relative: str) -> str:
    return " ".join(_tracked_text(relative).split())


def test_michi_agari_no_longer_says_the_chain_does_not_carry_that_lane():
    text = _flat("core/docs/michi_agari.md")

    assert "does not carry that lane" not in text.lower()
    assert "The chain carries that lane as that section states." in text


def test_pm_global_no_longer_says_the_chain_does_not_carry_that_lane():
    text = _flat("core/roles/loaders/pm_global.md")

    assert "does not carry that lane" not in text.lower()
    assert ("The chain carries that lane as that section states. You write the label, "
            "`**Lane:** small` or `**Lane:** full`, into the unit's `change_request.md` when you "
            "open it, and a unit labelled anything but `small` walks the full lane that file's "
            "stage table describes.") in text


def test_michi_agari_stage_list_names_the_small_lanes_sequence():
    text = _flat("core/docs/michi_agari.md")

    assert ("A small change unit walks red-behaviour and content passed with no launch, then "
            "implementation → changelog → code-integrity → security → close → seal. Every other "
            "change unit walks the stages listed above, and runs the plan only where its design's "
            "`Needs a plan:` line reads `yes`.") in text
    assert ("(specs → spec-review → spec-fold → red-behaviour → design → plan (only when "
            "the design's `Needs a plan:` line reads `yes`) → content → implementation → "
            "changelog") in text
    assert ("(spec-review → spec-fold → red-behaviour → design → plan (only when the "
            "design's `Needs a plan:` line reads `yes`) → content → implementation → "
            "changelog") in text
    assert "| Review the spec blind | **Product Owner** (`change-blind-review`," in text
    assert "| Fold the review into the spec | **Product Owner** (`development-specs`," in text


# --- the change walks the spec's review and fold ---------------------------------------------

_SPEC_ON_DISK = "x"  # what `land` writes as the landed spec


def _review_walk(*, review: str | None = None, committed: bool = False, spec: str | None = None,
                 **arguments) -> Walk:
    """A walk whose `specs` run has just landed (the spec only), with the review and the spec text
    given on the branch, the review committed or not. The walk reaches the review step the way a
    run's end sends it there."""
    walk = Walk(**arguments)
    land(walk.files, walk.git, "specs", reviewed=False)
    if spec is not None:
        walk.files.write_text(_SPEC_FILE, spec)
    if review is not None:
        walk.files.write_text(_REVIEW_FILE, review)
    if committed:
        walk.git.paths.setdefault(KEY, set()).add(_REVIEW_REL)
    walk.advance("specs")
    return walk


def _commit_the_review(walk: Walk, review: str) -> None:
    walk.files.write_text(_REVIEW_FILE, review)
    walk.git.paths.setdefault(KEY, set()).add(_REVIEW_REL)


def test_a_review_run_that_finds_nothing_launches_the_review_once_and_passes_the_fold():
    walk = _review_walk()

    assert walk.processes.launched[1:] == [[SKILL_LAUNCHER, "change-blind-review", PROJECT, KEY]]
    _commit_the_review(walk, _review_of(_SPEC_ON_DISK, "none"))
    walk.advance("spec-review")

    history = walk.state["history"]
    assert "spec-review landed" in history
    assert "spec-fold passed — **Findings:** none" in history
    assert walk.skills_launched.count("development-specs") == 1  # the spec, and no fold
    assert walk.skills_launched.count("change-blind-review") == 1
    assert any(line.startswith("red-behaviour passed") for line in history)
    assert walk.skills_launched[-1] == "development-design"
    assert walk.state["ended"] is None


def test_a_review_with_findings_launches_the_fold_once_and_never_reviews_again():
    review = _review_of(_SPEC_ON_DISK, "2")
    walk = _review_walk()
    _commit_the_review(walk, review)
    walk.advance("spec-review")

    assert walk.processes.launched[-1] == [SKILL_LAUNCHER, "development-specs", PROJECT, KEY]
    walk.files.write_text(_SPEC_FILE, seed_route.mark_folded("fixed", review, found=_SPEC_ON_DISK))
    walk.advance("spec-fold")

    history = walk.state["history"]
    assert "spec-review landed" in history and "spec-fold landed" in history
    assert walk.skills_launched.count("change-blind-review") == 1
    assert walk.skills_launched.count("development-specs") == 2  # the spec, then the fold
    assert any(line.startswith("red-behaviour passed") for line in history)
    assert walk.skills_launched[-1] == "development-design"
    assert walk.state["ended"] is None


def test_a_spec_already_folded_against_its_review_launches_neither_skill():
    review = _review_of(_SPEC_ON_DISK, "2")
    folded = seed_route.mark_folded("fixed", review, found=_SPEC_ON_DISK)
    walk = _review_walk(review=review, spec=folded)
    hashed = seed_route.review_hash(review)

    history = walk.state["history"]
    assert f"spec-review passed — **Review folded:** {hashed}" in history
    assert f"spec-fold passed — **Review folded:** {hashed}" in history
    assert walk.skills_launched == ["development-specs", "development-design"]


def test_a_hand_committed_review_with_findings_is_passed_and_the_fold_launched():
    walk = _review_walk(review=_review_of(_SPEC_ON_DISK, "2"), committed=True)

    assert "spec-review passed — spec-review.md describes change_spec.md" in walk.state["history"]
    assert walk.processes.launched[1:] == [[SKILL_LAUNCHER, "development-specs", PROJECT, KEY]]


def test_a_review_on_disk_but_not_committed_is_reviewed_again():
    walk = _review_walk(review=_review_of(_SPEC_ON_DISK, "none"), committed=False)

    assert walk.processes.launched[1:] == [[SKILL_LAUNCHER, "change-blind-review", PROJECT, KEY]]
    assert not [line for line in walk.state["history"] if line.startswith("spec-review passed")]


def test_a_review_run_that_leaves_the_review_uncommitted_halts_at_the_review():
    walk = _review_walk()
    walk.files.write_text(_REVIEW_FILE, _review_of(_SPEC_ON_DISK, "none"))

    walk.advance("spec-review")

    assert walk.state["ended"] == "halted"
    assert walk.state["ended_reason"].startswith("stopped at spec-review: no spec-review.md")
    assert f"committed on {KEY}" in walk.state["ended_reason"]
    assert walk.skills_launched == ["development-specs", "change-blind-review"]


def test_a_fold_run_that_leaves_no_mark_halts_at_the_fold_and_never_reviews_again():
    walk = _review_walk()
    _commit_the_review(walk, _review_of(_SPEC_ON_DISK, "2"))
    walk.advance("spec-review")

    walk.advance("spec-fold")

    assert walk.state["ended"] == "halted"
    assert walk.state["ended_reason"].startswith("stopped at spec-fold: no **Review folded:**")
    assert walk.skills_launched.count("change-blind-review") == 1


def test_a_review_reading_zero_findings_passes_the_fold_with_the_none_line():
    walk = _review_walk(review=_review_of(_SPEC_ON_DISK, "0"), committed=True)

    assert "spec-fold passed — **Findings:** none" in walk.state["history"]
    assert walk.skills_launched == ["development-specs", "development-design"]


def test_a_small_walk_launches_neither_step_and_records_no_line_for_either():
    walk = _small_walk()
    land(walk.files, walk.git, "implementation")
    walk.advance("implementation")

    assert not [line for line in walk.state["history"]
                if "spec-review" in line or "spec-fold" in line]
    assert "change-blind-review" not in walk.skills_launched
    assert "development-specs" not in walk.skills_launched


def test_the_relabel_still_re_enters_at_specs_with_no_key():
    walk = _small_walk_at_integrity(f"{PASSING_REPORT}\n{FULL_CHECK}\n")

    walk.advance("code-integrity")

    assert walk.processes.launched[-1] == [SKILL_LAUNCHER, "development-specs", PROJECT]
    assert "change-blind-review" not in walk.skills_launched


def test_the_module_docstrings_step_counts_equal_the_real_tables():
    docstring = " ".join(cd.__doc__.split())
    sentences = re.split(r"(?<=[.!?])\s+", docstring)
    naming_both = next(s for s in sentences if "CHANGE_STEPS" in s and "WALK_STEPS" in s)

    counts = [int(numeral) for numeral in re.findall(r"\d+", naming_both)][:3]

    assert counts == [
        len(cd.CHANGE_STEPS),
        len(cd.WALK_STEPS),
        len(cd.WALK_STEPS) - len(cd.CHANGE_STEPS),
    ]


def test_the_stage_table_holds_the_review_and_the_fold_between_stage_1_and_1a():
    rows = [line for line in _tracked_text("core/doctrine/flow/development_flow.md").splitlines()
            if line.startswith("| ")]
    labels = [row.split("|")[1].strip() for row in rows]

    review, fold = rows[labels.index("1r")], rows[labels.index("1f")]

    assert labels.index("1") < labels.index("1r") < labels.index("1f") < labels.index("1a")
    assert "`change-blind-review`" in review
    assert "`development-specs`" in fold


# --- the close runs the whole suite --------------------------------------------------------------

GREEN_SUITE_PART = f"whole suite green at {CLOSE_SHORT}"
SUITE_LINE = f"Whole-suite run: close — {SUITE_COMMAND}"
PLAN_WITH_INPUTS = '# Plan\n\n## Gate environment inputs\n\n```json\n{"from": "plan"}\n```\n'
DEVELOPERS_INPUTS = ('# Gate inputs\n\n## Gate environment inputs\n\n'
                     '```json\n{"from": "developer"}\n```\n')


def _suite_card(behave: str = CLOSE_NONE_READ, command: str = SUITE_COMMAND, *more: str) -> str:
    return _card(f"**Product path:** {PRODUCT}", f"**Test command:** {command}", behave, *more)


SUITE_CARD = _suite_card()
BEHAVE_SUITE_CARD = _suite_card("**Behave:** behave")
GREEN_LINE = f"close passed — {GREEN_SUITE_PART}; {CLOSE_NONE_READ}"


def _to_the_close(card: str | None = SUITE_CARD, *, run=None, plan: str = PLAN_WITH_INPUTS,
                  setup=None, report=FIVE_PASSED) -> Walk:
    """A walk whose `security` run is pending, so its landing runs the close: the card on `main`,
    the plan's recorded gate inputs on the branch, and the port scripted to `run`."""
    def ready(walk: Walk) -> None:
        walk.files.write_text(f"{BRANCH_CHANGE}/tl_instruction.md", plan)
        if run is not None:
            walk.whole_suite.run.return_value = run
        if setup is not None:
            setup(walk)

    return _walk_to_security(card, report=report, setup=ready)


def _audits_land(walk: Walk) -> None:
    for skill in PRODUCERS:
        land(walk.files, walk.git, "audit", skill)
        walk.advance(f"audit-{skill}")


def _assert_the_close_stopped(walk: Walk, reason: str) -> None:
    assert walk.state["ended"] == "halted"
    assert walk.state["ended_reason"] == f"{CLOSE_STOPPED}{reason}"
    assert not set(walk.skills_launched) & {"development-audit", "tobiishi-seal",
                                            "dependency-repair"}
    assert walk.state["close_passed"] is False
    assert walk.state["close_record"] == ""


def test_close_runs_the_suite_once_and_records_it():
    walk = _security_lands(_to_the_close())

    (made,) = walk.whole_suite.run.call_args_list
    assert made.kwargs["commit"] == CLOSE_TIP
    assert _close_line_before_the_first_audit(walk, GREEN_LINE)
    assert walk.skills_launched[-4:] == ["development-audit"] * 4
    _audits_land(walk)
    (seal,) = _seal_launches(walk)
    assert seal["env"][VERDICT_VARIABLE] == "\n".join([SUITE_LINE, *SUITE_ENVIRONMENT,
                                                       GREEN_LINE])
    walk.whole_suite.run.assert_called_once()


def test_close_runs_suite_before_behave():
    behave_calls_at_the_suite = []

    def watching(walk: Walk) -> None:
        def run(change, **arguments):
            behave_calls_at_the_suite.append(list(walk.behave.calls))
            return suite_run()
        walk.whole_suite.run.side_effect = run

    walk = _security_lands(_to_the_close(BEHAVE_SUITE_CARD, setup=watching))

    assert behave_calls_at_the_suite == [[]]
    assert walk.behave.calls == [(CLOSE_TIP, None)]
    assert (f"close passed — {GREEN_SUITE_PART}; 5 scenarios passed at {CLOSE_SHORT}"
            in walk.state["history"])


def test_close_with_test_command_none_on_a_behave_card_hands_the_pass_line_alone():
    one = reported(("features/f0.feature:1", "passed"))
    walk = _security_lands(_to_the_close(_suite_card("**Behave:** behave", "none"),
                                         plan="# Plan\n", report=one))
    line = f"close passed — Test command: none; 1 scenario passed at {CLOSE_SHORT}"
    _audits_land(walk)

    walk.whole_suite.run.assert_not_called()
    assert line in walk.state["history"]
    (seal,) = _seal_launches(walk)
    assert seal["env"][VERDICT_VARIABLE] == line


def test_close_with_test_command_none_and_no_behave_runs_nothing_and_seals():
    walk = _security_lands(_to_the_close(_suite_card(command="none"), plan="# Plan\n"))
    _audits_land(walk)
    land(walk.files, walk.git, "seal")
    walk.advance("seal")

    walk.whole_suite.run.assert_not_called()
    assert walk.behave.calls == []
    assert f"close passed — Test command: none; {CLOSE_NONE_READ}" in walk.state["history"]
    assert _launches_holding_the_verdict(walk) == []
    assert walk.state["ended"] == "sealed"


@pytest.mark.parametrize("unit_tier", [(), ("**Unit-tier command:** pytest tests/unit/",)],
                         ids=["no-unit-tier", "unit-tier"])
def test_close_record_has_one_shape_with_and_without_a_unit_tier_command(unit_tier):
    matrix = ("Environment: container — python 3.13", "Environment: container — python 3.14",
              "Environment: macos-guest — swift")
    card = _suite_card(CLOSE_NONE_READ, SUITE_COMMAND, *unit_tier)

    walk = _security_lands(_to_the_close(card, run=suite_run(lines=matrix)))

    assert walk.state["close_record"].split("\n") == [SUITE_LINE, *matrix, GREEN_LINE]


def test_close_suite_red_stops_the_walk():
    def an_nfdr_product(walk: Walk) -> None:
        walk.files.write_text(f"{PRODUCT}/docs/nfdr.md", "# NFDR\n")

    walk = _security_lands(_to_the_close(BEHAVE_SUITE_CARD, run=suite_run(1),
                                         setup=an_nfdr_product))

    _assert_the_close_stopped(
        walk, f"close-suite-red — {SUITE_COMMAND} exited 1 at {CLOSE_SHORT}")
    assert walk.behave.calls == []
    walk.whole_suite.run.assert_called_once()


def test_close_suite_red_stops_whatever_is_deferred():
    def deferred(walk: Walk) -> None:
        walk.git.bodies[MARKER[0]] = ("Suite: red\n\nDeferred: task 1 — a case — record.md\n"
                                      "Failing: t.py::a — task 1\n\n"
                                      "Language resolution:\n- python\n")

    walk = _security_lands(_to_the_close(run=suite_run(1), setup=deferred))

    _assert_the_close_stopped(
        walk, f"close-suite-red — {SUITE_COMMAND} exited 1 at {CLOSE_SHORT}")


# A real pytest red, as `pytest -q` printed it: a test whose captured output holds lines shaped
# like summary lines, and a parametrized id with a space in it.
PYTEST_RED_OUTPUT = (
    "FFE.                                                                     [100%]\n"
    "==================================== ERRORS ====================================\n"
    "_________________________ ERROR at setup of test_two __________________________\n"
    "E       RuntimeError: boom\n"
    "=================================== FAILURES ===================================\n"
    "_________________________________ test_x[a b] __________________________________\n"
    ">       assert False\n"
    "E       assert False\n"
    "----------------------------- Captured stdout call -----------------------------\n"
    "ERROR boom\n"
    "FAILED fake::id\n"
    "=========================== short test summary info ============================\n"
    "FAILED tests/test_a.py::test_x[a b] - assert False\n"
    "FAILED tests/test_a.py::test_x[c]\n"
    "ERROR tests/test_b.py::test_two - RuntimeError: boom\n"
    "2 failed, 1 passed, 1 error in 0.12s\n")
FAILING_IDS = ("tests/test_a.py::test_x[a b]", "tests/test_a.py::test_x[c]",
               "tests/test_b.py::test_two")
CLOSE_LOG = f"system/logs/close-suite-{PROJECT}-{KEY}.log"


def _no_branch_tip(walk: Walk) -> None:
    walk.git.tips = {}


def _no_plan_written(walk: Walk) -> None:
    walk.files.write_text(f"{BRANCH_CHANGE}/change_design.md", NO_PLAN_NO_TEXT_DESIGN)


UNAVAILABLE_CLOSES = {
    "card unreadable": (None, PLAN_WITH_INPUTS, None,
                        "the project card on main cannot be read"),
    "no Test command line": (_card(f"**Product path:** {PRODUCT}", CLOSE_NONE_READ),
                             PLAN_WITH_INPUTS, None,
                             "the project card on main has no Test command: line"),
    "no branch": (SUITE_CARD, PLAN_WITH_INPUTS, _no_branch_tip,
                  f"no branch {KEY} in {QA_REPO}"),
    "no inputs in the plan": (SUITE_CARD, "# Plan\n", None,
                              'the change\'s plan has no "Gate environment inputs" section'),
    "no gate_inputs.md": (SUITE_CARD, PLAN_WITH_INPUTS, _no_plan_written,
                          "the change folder has no gate_inputs.md"),
}


@pytest.mark.parametrize("name", UNAVAILABLE_CLOSES)
def test_close_suite_unavailable_before_any_run(name):
    card, plan, setup, why = UNAVAILABLE_CLOSES[name]

    walk = _security_lands(_to_the_close(card, plan=plan, setup=setup))

    _assert_the_close_stopped(walk, f"suite-unavailable — {why}")
    walk.whole_suite.run.assert_not_called()
    assert walk.behave.calls == []


def test_close_suite_unavailable_from_the_port_stops_before_behave():
    why = "the product's paths cannot be resolved: no such worktree"

    def unavailable(walk: Walk) -> None:
        walk.whole_suite.run.side_effect = cd.SuiteUnavailable(why)

    walk = _security_lands(_to_the_close(BEHAVE_SUITE_CARD, setup=unavailable))

    _assert_the_close_stopped(walk, f"suite-unavailable — {why}")
    assert walk.behave.calls == []


@pytest.mark.parametrize("touched, stop", [([SCENARIO_FILE], "close-refused"),
                                           (None, "behave-unavailable")])
def test_close_refused_makes_no_suite_run(touched, stop):
    walk = _security_lands(_to_the_close(
        BEHAVE_SUITE_CARD, setup=lambda held: _a_developer_commit_touching(held, touched)))

    assert walk.state["ended_reason"].startswith(f"{CLOSE_STOPPED}{stop} — ")
    walk.whole_suite.run.assert_not_called()
    assert walk.behave.calls == []


def test_close_runs_again_on_a_new_walk():
    tip_a, tip_b = "aaaaaaa" + "1" * 33, "bbbbbbb" + "2" * 33

    def secured(walk: Walk) -> None:
        walk.files.write_text(CARD_PATH, SUITE_CARD)
        walk.files.write_text(f"{BRANCH_CHANGE}/tl_instruction.md", PLAN_WITH_INPUTS)
        _give_the_close_its_report(walk, tip=tip_a)

    walk = Walk(through="security", before_start=secured)
    walk.engine().stop(STOP_AT)
    _give_the_close_its_report(walk, tip=tip_b)
    start(walk.engine())

    assert [made.kwargs["commit"] for made in walk.whole_suite.run.call_args_list] == [
        tip_a, tip_b]
    assert _close_line_before_the_first_audit(
        walk, f"close passed — whole suite green at bbbbbbb; {CLOSE_NONE_READ}")
    _audits_land(walk)
    (seal,) = _seal_launches(walk)
    assert "whole suite green at bbbbbbb" in seal["env"][VERDICT_VARIABLE]
    assert "aaaaaaa" not in seal["env"][VERDICT_VARIABLE]


def test_describe_runs_no_suite():
    disk, git = _through("security")
    port = fake_whole_suite()

    describe(build(FakeFiles({**disk, CARD_PATH: SUITE_CARD}), git=git, whole_suite=port))

    port.run.assert_not_called()


def test_close_writes_nothing_and_needs_no_provider():
    walk = _to_the_close()
    land(walk.files, walk.git, "security")
    held = {path: text for path, text in walk.files.files.items()
            if path.startswith(f"{WORKTREE}/") or path == CARD_PATH}
    ran = len(walk.processes.calls)

    walk.advance("security")

    assert {path: text for path, text in walk.files.files.items()
            if path.startswith(f"{WORKTREE}/") or path == CARD_PATH} == held
    assert [call["argv"][1] for call in walk.processes.calls[ran:]] == ["development-audit"] * 4


@pytest.mark.parametrize("asked, planned, handed", [
    (True, True, None), (False, True, {"from": "plan"}), (False, False, {"from": "developer"})],
    ids=["owners-ask", "plan", "no-plan"])
def test_close_inputs_follow_the_lane_and_the_ask(asked, planned, handed):
    def recorded(walk: Walk) -> None:
        walk.files.write_text(f"{BRANCH_CHANGE}/gate_inputs.md", DEVELOPERS_INPUTS)
        if not planned:
            _no_plan_written(walk)
        held = saved(walk.files)
        held["gate_owners_mac"] = asked
        walk.files.write_text(STATE, json.dumps(held))
        walk.environ = None

    # With the ask the plan holds no block at all, so reading it would stop the close.
    plan = "# Plan\n" if asked else PLAN_WITH_INPUTS
    walk = _security_lands(_to_the_close(plan=plan, setup=recorded))

    (made,) = walk.whole_suite.run.call_args_list
    assert made.kwargs["inputs"] == handed
    assert made.kwargs["owners_ask"] is asked


@pytest.mark.parametrize("planned, name, source", [
    (True, "tl_instruction.md", "the change's plan"),
    (False, "gate_inputs.md", "the change's gate_inputs.md")])
def test_recorded_inputs_reasons_name_their_file(planned, name, source):
    heading = "## Gate environment inputs"
    block = "```json\n{}\n```\n"
    cases = {
        "# x\n": f'{source} has no "Gate environment inputs" section',
        f"{heading}\n\nprose\n": f'{source} holds no JSON block under "Gate environment inputs"',
        f"{heading}\n\n{block}\n{block}":
            f'{source} holds more than one JSON block under "Gate environment inputs"',
        f"{heading}\n\n```json\nnot json\n```\n":
            f'the block under "Gate environment inputs" in {source} is not JSON: '
            "Expecting value: line 1 column 1 (char 0)",
    }
    for text, reason in cases.items():
        files = FakeFiles({f"{BRANCH_CHANGE}/{name}": text})
        with pytest.raises(cd.EnvironmentCheckUnavailable) as raised:
            cd._recorded_inputs(files, layout(), planned=planned)
        assert str(raised.value) == reason
    held = FakeFiles({f"{BRANCH_CHANGE}/{name}": f'{heading}\n\n```json\n{{"a": 1}}\n```\n'})
    assert cd._recorded_inputs(held, layout(), planned=planned) == {"a": 1}
    missing = ('the change\'s plan has no "Gate environment inputs" section' if planned
               else "the change folder has no gate_inputs.md")
    with pytest.raises(cd.EnvironmentCheckUnavailable) as raised:
        cd._recorded_inputs(FakeFiles({}), layout(), planned=planned)
    assert str(raised.value) == missing


@pytest.mark.parametrize("asked", [True, False])
def test_no_launch_carries_the_owners_ask_variable(asked):
    walk = Walk(environ={"PATH": "/usr/bin", ASK_VARIABLE: "1"}, gate_owners_mac=asked)
    walk.files.write_text(CARD_PATH, SUITE_CARD)
    _give_the_close_its_report(walk)
    land(walk.files, walk.git, "specs")
    _commit_a_review_that_found_none(walk.files, walk.git)
    walk.advance("specs")
    for step_id in ("design", "plan", "implementation", "changelog", "code-integrity",
                    "security"):
        land(walk.files, walk.git, step_id)
        if step_id == "plan":
            walk.files.write_text(f"{BRANCH_CHANGE}/tl_instruction.md", PLAN_WITH_INPUTS)
        walk.advance(step_id)
    _audits_land(walk)

    assert _seal_launches(walk)
    assert [call for call in walk.processes.calls if ASK_VARIABLE in call["env"]] == []
    (made,) = walk.whole_suite.run.call_args_list
    assert made.kwargs["owners_ask"] is asked
    assert ASK_VARIABLE not in made.kwargs["environ"]
    assert made.kwargs["environ"]["PATH"] == "/usr/bin"


@pytest.mark.parametrize("lines", [
    "Suite: red\nFailing: t.py::a — no task\n",
    "Suite: red\nEnvironment: not-ready — x — the install failed\n",
    "Suite: green\nEnvironment: unresolved — x\n",
    "Suite: none\n",
    "",
], ids=["red", "not-ready", "unresolved", "none", "no-lines"])
def test_marker_suite_lines_decide_nothing(lines):
    walk = Walk(through="plan")
    walk.files.write_text(f"{PRODUCT}/docs/nfdr.md", "# NFDR\n")
    walk.files.write_text(CARD_PATH, SUITE_CARD)
    land(walk.files, walk.git, "implementation")
    walk.git.bodies[MARKER[0]] = f"{lines}\nLanguage resolution:\n- python\n"

    walk.advance("implementation")

    assert walk.state["ended"] is None
    assert walk.skills_launched == ["development-implementation", "changelog-line"]
    walk.whole_suite.run.assert_not_called()


@pytest.mark.parametrize("report", [
    "Integrity: pass\n",
    "Integrity: pass\n\nEnvironment: not-ready — x — the install failed\n",
    "Integrity: pass\n\nEnvironment: unresolved — x\n",
], ids=["no-line", "not-ready", "unresolved"])
def test_integrity_report_environment_lines_decide_nothing(report):
    walk = Walk(through="changelog")
    land(walk.files, walk.git, "code-integrity")
    walk.files.write_text(f"{BRANCH_CHANGE}/code-integrity-report.md", report)

    walk.advance("code-integrity")

    assert walk.state["ended"] is None
    assert walk.skills_launched[-1] == "development-security"


def test_main_red_still_launches_one_repair():
    walk = _qa_repairing()
    assert walk.processes.launched.count(_REPAIR_LAUNCH) == 1
    _main_mends(walk)

    walk.advance("repair")

    assert "repair merged — asking red-behaviour's verdict again" in walk.state["history"]
    assert walk.processes.launched.count(_REPAIR_LAUNCH) == 1
    assert walk.skills_launched[-1] == "development-design"


def test_sealed_message_names_the_marker_and_no_suite():
    walk, _ = _walk_to_the_seal(NONE_CARD, "# Change Spec\n")

    (sealed,) = [message for message in walk.notifier.messages if f"sealed {KEY}" in message]
    assert f"sealed {KEY} (marker {MARKER[0]})" in sealed
    assert "suite" not in sealed
    assert "suite" not in walk.state


def test_a_state_with_the_old_close_fields_still_loads():
    older = {"instance_root": INSTANCE, "product_path": PRODUCT, "project": PROJECT,
             "core_dir": CORE, "shim_dir": LOGS, "engine_path": ENGINE, "key": KEY,
             "walk_id": "w", "product_docs": "", "suite": "green",
             "close_line": "close passed — 5 scenarios passed at 1a2b3c4", "close_passed": True}

    state = cd.WalkState.from_json(older)

    assert state.close_passed is True and state.close_record == ""
    assert not {"suite", "close_line"} & set(state.to_json())


# --- the whole-suite adapter ---------------------------------------------------------------------


class _CopyWorld:
    """`GateWholeSuite` over checked doubles for git and files, and the gate tool's own fake host.
    The run carries the owner's ask, so the gate reads nothing of the copy's tree."""

    def __init__(self):
        self.harness = Harness()
        self.change = cd.ChangeLayout(instance_root="/work/instance", project="demo", key="key1")
        self.paths = dict(self.harness.contract)
        self.parent = os.path.dirname(self.paths["product_worktree"])
        self.scratch = f"{self.parent}/.close-key1-abc"
        self.git = create_autospec(cd.Git, spec_set=True, instance=True)
        self.git.clone_at.return_value = None
        self.files = create_autospec(cd.Files, spec_set=True, instance=True)
        self.files.scratch_dir.return_value = self.scratch
        self.contract = lambda change: self.harness.contract

    @property
    def port(self) -> "cd.GateWholeSuite":
        return cd.GateWholeSuite(gate_host=self.harness.host, git=self.git, files=self.files,
                                 contract=lambda change: self.contract(change))

    def run(self, inputs=None, owners_ask=True, card=card_text()):
        """One run of the port, handed `card` as `main`'s."""
        return self.port.run(self.change, card=card, commit=CLOSE_TIP, inputs=inputs,
                             owners_ask=owners_ask, environ={})


@pytest.mark.parametrize("status", [0, 1])
def test_gate_whole_suite_runs_in_a_copy_beside_the_worktree(status):
    world = _CopyWorld()
    world.harness.processes.suite = gate_suite.Completed(status, "", "")

    run = world.run()

    assert (run.issued, run.status) == (True, status)
    assert run.command == CARD_COMMAND
    assert run.environment_lines and run.environment_lines[0].startswith("Environment: ")
    assert [cwd for _, cwd in world.harness.processes.issued] == [f"{world.scratch}/repo"]
    assert world.files.scratch_dir.mock_calls == [call(world.parent, ".close-key1-")]
    assert world.git.clone_at.mock_calls == [
        call(world.paths["product_repo"], CLOSE_TIP, f"{world.scratch}/repo")]
    assert world.files.remove_tree.mock_calls == [call(world.scratch)]
    assert world.harness.contract == world.paths


def test_gate_whole_suite_keeps_what_the_run_printed():
    world = _CopyWorld()
    world.harness.processes.suite = gate_suite.Completed(1, PYTEST_RED_OUTPUT, "a warning\n")
    logs = f"{world.change.instance_root}/system/logs"
    log = f"{logs}/close-suite-demo-key1.log"

    run = world.run()

    assert run.failures == FAILING_IDS
    assert run.last_line == "2 failed, 1 passed, 1 error in 0.12s"
    assert run.log == "system/logs/close-suite-demo-key1.log"
    assert world.files.make_dirs.mock_calls == [call(logs)]
    ((path, text),) = [c.args for c in world.files.write_text.mock_calls]
    assert path == log
    assert PYTEST_RED_OUTPUT in text and "a warning" in text


def test_gate_whole_suite_runs_with_no_log_when_it_cannot_be_written():
    world = _CopyWorld()
    world.harness.processes.suite = gate_suite.Completed(1, PYTEST_RED_OUTPUT, "")
    world.files.write_text.side_effect = OSError("read-only")

    run = world.run()

    assert run.status == 1 and run.log is None
    assert run.failures == FAILING_IDS


def test_gate_whole_suite_removes_the_copy_when_the_run_raises():
    world = _CopyWorld()
    world.harness.processes.suite_error = RuntimeError("boom")

    with pytest.raises(RuntimeError):
        world.run()

    assert world.files.remove_tree.mock_calls == [call(world.scratch)]


def _unavailable(world: _CopyWorld, **arguments) -> str:
    with pytest.raises(cd.SuiteUnavailable) as raised:
        world.run(**arguments)
    return raised.value.reason


def test_gate_whole_suite_unavailable_when_the_copy_cannot_be_made():
    world = _CopyWorld()
    world.git.clone_at.return_value = "fatal: no space left"
    assert _unavailable(world) == (
        f"the throwaway copy at {CLOSE_SHORT} could not be made: fatal: no space left")
    assert world.files.remove_tree.mock_calls == [call(world.scratch)]
    assert world.harness.processes.issued == []

    world = _CopyWorld()
    world.files.scratch_dir.side_effect = OSError("read-only")
    assert _unavailable(world) == (
        f"the throwaway copy at {CLOSE_SHORT} could not be made: read-only")
    assert world.git.clone_at.mock_calls == []
    assert world.files.remove_tree.mock_calls == []


def test_gate_whole_suite_unavailable_when_the_paths_or_the_gate_refuse():
    world = _CopyWorld()

    def refuse(change):
        raise development_path.ToolError("no-product", "no product at that path")

    world.contract = refuse
    assert _unavailable(world) == (
        "the product's paths cannot be resolved: no product at that path")
    assert world.files.scratch_dir.mock_calls == []

    world = _CopyWorld()
    assert _unavailable(world, inputs={"languages": "python"}, owners_ask=False).startswith(
        "the gate tool could not make the run: ")
    assert world.files.remove_tree.mock_calls == [call(world.scratch)]

    # The branch holding no card changes nothing: the run is made on the card handed in.
    world = _CopyWorld()
    del world.harness.files.files[
        Path("/work/instance/.worktrees/key1/system/projects/demo/project.md")]
    run = world.run()
    assert (run.issued, run.command) == (True, CARD_COMMAND)
    assert world.files.remove_tree.mock_calls == [call(world.scratch)]


class _TipRecordingProcesses(IssuingProcesses):
    """Records what the checkout a suite is issued in holds, while it is there to read."""

    def issue(self, argv, *, cwd):
        self.heads = [*getattr(self, "heads", []), _git(Path(cwd), "rev-parse", "HEAD")]
        return super().issue(argv, cwd=cwd)


@pytest.mark.parametrize("status", [0, 3])
def test_close_leaves_a_real_repository_as_it_found_it(tmp_path, status):
    change = RealChange(tmp_path, ".", worktree_files=PRODUCT_FILES)
    worktree, main = Path(change.change.worktree), Path(change.change.instance_root)
    # The close runs the committed code, so what the evidence quotes is committed on the branch.
    _git(worktree, "add", "-A")
    _git(worktree, "commit", "-q", "--allow-empty", "-m", "the change's code")
    tip = _git(worktree, "rev-parse", "HEAD")
    # The gate reads the product's decision on `main`, as it does for every run.
    change.commit_to_main("docs/nfdr.md", NFDR_WITH_DECISION)
    processes = _TipRecordingProcesses(status=status)
    host = gate_suite.Host(
        files=gate_suite.build_host().files, contract=None, processes=processes,
        new_token=lambda: "token", core_root=Path(CORE_DIRECTORY), guest_lock=NoGuestLock(),
        record_reader=gate_suite.GitRecordReader(subprocess.run), guest_job=NoGuestJob(),
        pools=create_autospec(gate_suite.ThreadPools, spec_set=True, instance=True))
    port = cd.GateWholeSuite(gate_host=host, git=cd.Git(), files=cd.Files(),
                             contract=cd._real_contract)

    def readings():
        return ([_git(root, "status", "--porcelain", "--untracked-files=all")
                 for root in (main, worktree)],
                _git(main, "for-each-ref"), sorted(os.listdir(worktree.parent)))

    card_on_main = (main / "system/projects" / PROJECT / "project.md").read_text()
    # A stamped instance ignores `system/logs/` (`core/templates/gitignore_template.md`), where
    # the close keeps the run's output.
    with open(main / ".git/info/exclude", "a") as exclude:
        exclude.write("system/logs/\n")
    before = readings()
    run = port.run(change.change, card=card_on_main, commit=tip,
                   inputs=_undeclared_python(change.linux_ci()), owners_ask=False, environ={})

    assert (run.issued, run.status) == (True, status), run.first_error_line
    ((_, cwd),) = processes.issued
    assert Path(cwd).name == "repo" and Path(cwd).parent.parent == worktree.parent
    assert Path(cwd).parent.name.startswith(f".close-{KEY}-")
    assert processes.heads == [tip]
    assert readings() == before
    assert list(worktree.parent.glob(".close-*")) == []
    assert run.log == f"system/logs/close-suite-{PROJECT}-{KEY}.log"
    assert (main / run.log).is_file()


# --- the close issues main's command (CP-2227, CP-2228, CP-2230) ---------------------------------

BRANCH_PICKED_COMMAND = "echo picked-by-the-branch"
BRANCH_CARDS = {
    "another-command": card_text(BRANCH_PICKED_COMMAND),
    "none": card_text("none"),
    "empty": "**Test command:**\n",
    "no-line": "# Project Context\n",
    "no-card": None,
}


def _close_over_the_gate(main_card: str, branch_card: str | None,
                         *, status: int = 0, stdout: str = "") -> "tuple[Walk, _CopyWorld]":
    """A walk whose close has landed through the production port over the gate tool's own fake
    host: `main_card` on `main`, and `branch_card` in the change worktree the port is handed. The
    walk carries the owner's ask, so the gate reads nothing of the copy's tree."""
    world = _CopyWorld()
    if branch_card is not None:
        world.harness.files.files[Path(BRANCH_CARD)] = branch_card
    world.harness.processes.suite = gate_suite.Completed(status, stdout, "")

    def over_the_gate(walk: Walk) -> None:
        walk.__dict__["_whole_suite"] = world.port
        held = saved(walk.files)
        held["gate_owners_mac"] = True
        walk.files.write_text(STATE, json.dumps(held))

    return _security_lands(_to_the_close(main_card, setup=over_the_gate)), world


def _issued_commands(world: "_CopyWorld") -> list:
    return [argv for argv, _cwd in world.harness.processes.issued]


@pytest.mark.parametrize("branch_card", BRANCH_CARDS.values(), ids=BRANCH_CARDS.keys())
def test_close_issues_the_command_mains_card_names(branch_card):
    walk, world = _close_over_the_gate(SUITE_CARD, branch_card)

    assert _issued_commands(world) == [gate_suite.mac_argv(SUITE_COMMAND)]
    _audits_land(walk)
    (seal,) = _seal_launches(walk)
    assert seal["env"][VERDICT_VARIABLE].startswith(f"{SUITE_LINE}\n")


@pytest.mark.parametrize("branch_card", BRANCH_CARDS.values(), ids=BRANCH_CARDS.keys())
def test_close_red_suite_names_mains_command(branch_card):
    walk, world = _close_over_the_gate(SUITE_CARD, branch_card, status=1)

    assert _issued_commands(world) == [gate_suite.mac_argv(SUITE_COMMAND)]
    _assert_the_close_stopped(
        walk, f"close-suite-red — {SUITE_COMMAND} exited 1 at {CLOSE_SHORT} — the full output is "
        f"in {CLOSE_LOG}")


def test_close_red_over_the_gate_names_the_failing_tests():
    walk, world = _close_over_the_gate(SUITE_CARD, None, status=1, stdout=PYTEST_RED_OUTPUT)

    _assert_the_close_stopped(
        walk, f"close-suite-red — {SUITE_COMMAND} exited 1 at {CLOSE_SHORT} — failing: "
        f"{', '.join(FAILING_IDS)} — the full output is in {CLOSE_LOG}")


def test_close_on_a_none_card_on_main_issues_nothing_whatever_the_branch_names():
    walk, world = _close_over_the_gate(_suite_card(command="none"),
                                       BRANCH_CARDS["another-command"])

    assert _issued_commands(world) == []
    assert walk.state["close_passed"] is True


def test_close_hands_the_port_the_card_text_it_read():
    walk = _security_lands(_to_the_close())

    (made,) = walk.whole_suite.run.call_args_list
    assert made.kwargs["card"] == SUITE_CARD


@pytest.mark.parametrize("card, state", [
    (SUITE_CARD, cd.SuiteCardState.COMMAND),
    (_suite_card(command="none"), cd.SuiteCardState.NONE),
    ("# Project Context\n", cd.SuiteCardState.NO_LINE),
    (None, cd.SuiteCardState.UNREADABLE),
], ids=["command", "none", "no-line", "unreadable"])
def test_whole_suite_card_keeps_the_text_it_read(card, state):
    held = {} if card is None else {CARD_ON_MAIN: card}

    reading = reader(held).whole_suite_card(layout())

    assert (reading.state, reading.text) == (state, card)


def test_the_close_docstring_names_the_first_checks_stops_and_mains_command():
    paragraph = " ".join(cd.__doc__.split("\nTHE CLOSE\n")[1].split("\nTHE SMALL LANE\n")[0]
                         .split())
    first_check, later_checks = paragraph.split("Then, where `main`'s card names")

    assert "`behave-unavailable`" in first_check
    assert "The run issues the command `main`'s card names" in later_checks


HALTS_TABLE = "core/doctrine/flow/step_outcome_contract.md"


def _line_opening(relative: str, opening: str) -> str:
    """The one line of a tracked document that opens `opening`: a table row or a paragraph."""
    [line] = [line for line in _tracked_text(relative).splitlines() if line.startswith(opening)]
    return line


def test_behave_unavailable_row_states_the_closes_stops():
    row = _line_opening(HALTS_TABLE, "| `behave-unavailable` |")

    assert ("the close also halts `behave-unavailable`, before its whole-suite run, when the path "
            "tool cannot resolve the change's product (`behave-unavailable — <the path tool's "
            "message>`) and when git cannot list the paths a commit of the change branch changed "
            "(`behave-unavailable — git could not list the paths commit <short sha> changed in "
            "<repo>`).") in row
    assert ("When the change branch has no commit in the product's repository, the halt depends on "
            "the card's `Test command:`. On a card that names a command, the close halts "
            "`suite-unavailable — no branch <key> in <repo>`, with no run and no Behave. On a card "
            "reading `none`, Behave's part halts `behave-unavailable — no branch <key> in "
            "<repo>`.") in row
    assert "before its whole-suite run, when the change branch has no commit" not in row


def test_suite_unavailable_row_keeps_the_no_branch_example():
    row = _line_opening(HALTS_TABLE, "| `suite-unavailable — <why>` |")

    assert "`no branch <key> in <repo>`" in row


def test_halts_note_names_the_path_tool_for_behave_unavailable():
    note = _line_opening(HALTS_TABLE, "`core/tools/chain_development.py` is the reader.")

    assert ("the close also gives `behave-unavailable` when the path tool cannot resolve the "
            "change's product, when git cannot read the branch's commits, or when it cannot run "
            "Behave.") in note


PIPELINE = "core/doctrine/flow/development_flow.md"


def test_development_flow_names_the_closes_behave_unavailable_stops():
    first = _line_opening(PIPELINE, "First, on a project card on `main`")
    second = _line_opening(PIPELINE, "Second, on a card on `main`")
    third = _line_opening(PIPELINE, "Third, on a card that reads")

    assert ("stops the walk `close-refused`, and nothing runs. Two other stops end the close "
            "here, before any whole-suite run, and nothing runs after either. A path tool that "
            "cannot resolve the change's product stops the walk `behave-unavailable — <the path "
            "tool's message>`. Git that cannot list the paths a commit of the change branch "
            "changed stops it `behave-unavailable — git could not list the paths commit <short "
            "sha> changed in <repo>`.") in first
    assert ("the chain makes one run of it through the gate tool. The run issues the command on "
            "`main`'s card, the same value the close read to decide that a suite exists. Where "
            "the run acts on a `Dependencies command:`, in a container or the macOS guest, it "
            "acts on the one `main`'s card names, and it runs none where that card names none. "
            "What the change branch's copy of the card says on either line changes "
            "nothing.") in second
    assert ("or the copy cannot be made. On a card reading `**Behave:** behave`, a path tool "
            "that cannot resolve the product at the first check stops the walk "
            "`behave-unavailable` there, before any whole-suite run. A branch with no commit in "
            "the product's repository is `suite-unavailable — no branch <key> in <repo>` on any "
            "card whose `Test command:` names a command, a `**Behave:** behave` card included. "
            "On such a card no run is made and Behave does not run.") in second
    assert ("No report at all stops it `behave-unavailable`. On a card reading `Test command: "
            "none`, a branch with no commit in the product's repository stops the walk here, "
            "`behave-unavailable — no branch <key> in <repo>`.") in third


def test_development_flow_says_what_a_seal_handed_no_record_does():
    record = _line_opening(PIPELINE, "When the close passes, it records one line")

    assert ("A Stage 9 handed none writes no `close_verdict.md`. A Stage 9 handed no record, or "
            "a record with no `Whole-suite run: close — ` line, seals only when the project card "
            "on `main` reads `Test command: none`. On any other card it halts "
            "`deliver-precondition-failed` before it takes `main`'s advance, whether a walk "
            "launched it or it was launched by hand. It makes no whole-suite run to make up for "
            "the missing record.") in record
    assert "including one launched outside a walk, writes no `close_verdict.md`" not in record


def test_clone_at_answers_none_at_the_commit_and_gits_own_line_when_the_copy_fails(tmp_path):
    # CP-2209: a copy that could not be made stops the close `suite-unavailable`, and the reason
    # after the dash is git's own (change_design.md § 5, D20) — so the real adapter must hand it on.
    repo = tmp_path / "repo"
    repo.mkdir()
    _git(repo, "init", "-q")
    _git(repo, "commit", "-q", "--allow-empty", "-m", "base")
    _git(repo, "commit", "-q", "--allow-empty", "-m", "tip")
    base = _git(repo, "rev-parse", "HEAD~1")

    assert cd.Git().clone_at(str(repo), base, str(tmp_path / "copy")) is None
    assert _git(tmp_path / "copy", "rev-parse", "HEAD") == base

    missing = "0" * 40
    reason = cd.Git().clone_at(str(repo), missing, str(tmp_path / "no-commit"))
    assert reason and missing in reason and "\n" not in reason

    reason = cd.Git().clone_at(str(tmp_path / "no-repo"), base, str(tmp_path / "no-source"))
    assert reason and "\n" not in reason


def test_a_bad_marker_verdict_on_an_nfdr_product_launches_no_repair():
    # `dependency-repair` answers a red `main` alone: no marker's verdict launches it.
    walk = Walk(through="plan")
    walk.files.write_text(CARD_PATH, _card_with_product_path(PRODUCT))
    walk.files.write_text(f"{PRODUCT}/docs/nfdr.md", "# NFDR\n")
    land(walk.files, walk.git, "implementation")
    walk.git.bodies[MARKER[0]] = "no declared line here\n"

    walk.advance("implementation")

    assert walk.state["ended_reason"] == "stopped at implementation: missing-language"
    assert "dependency-repair" not in walk.skills_launched


@pytest.mark.parametrize("successful,outcome", [(True, "complete"), (True, "incomplete"),
                                                   (False, "failed")])
@pytest.mark.parametrize("table", [cd.CHANGE_STEPS, cd.WALK_STEPS])
@pytest.mark.parametrize("lane", ["full", "small"])
def test_quality_runs_after_integrity_before_security_without_an_agent(
    successful, outcome, table, lane,
):
    from kensai.ports.quality_step import QualityStep, QualityStepResult
    quality = create_autospec(QualityStep, spec_set=True, instance=True)
    quality.valid.return_value = False
    quality.run.return_value = QualityStepResult(successful, "fingerprint", "report", "summary",
                                                outcome, "observed")
    files, git = _through("code-integrity")
    files[f"{TOBIISHI}/{KEY}/change_request.md"] = f"**Lane:** {lane}\n"
    if lane == "small":
        files[f"{BRANCH_CHANGE}/code-integrity-report.md"] += "\nLane check: small\n"
    if table is cd.WALK_STEPS:
        files[STATION] = "station"
    processes = FakeProcesses()
    engine = build(FakeFiles(files), git=git, processes=processes, quality=quality, steps=table)
    start(engine)
    quality.run.assert_called_once()
    if successful:
        assert processes.launched == [[SKILL_LAUNCHER, "development-security", PROJECT, KEY]]
    else:
        assert processes.launched == []
        assert saved(engine.files)["ended"] == "halted"


def _quality_walk(quality, *, table=None, lane="full"):
    files, git = _through("code-integrity")
    files[f"{TOBIISHI}/{KEY}/change_request.md"] = f"**Lane:** {lane}\n"
    if lane == "small":
        files[f"{BRANCH_CHANGE}/code-integrity-report.md"] += "\nLane check: small\n"
    table = cd.CHANGE_STEPS if table is None else table
    if table is cd.WALK_STEPS:
        files[STATION] = "station"
    processes = FakeProcesses()
    engine = build(FakeFiles(files), git=git, processes=processes, quality=quality, steps=table)
    start(engine)
    return engine, processes


def _quality_port(result, *, valid=False):
    from kensai.ports.quality_step import QualityStep
    quality = create_autospec(QualityStep, spec_set=True, instance=True)
    quality.valid.return_value = valid
    quality.run.return_value = result
    return quality


@pytest.mark.parametrize("table", [cd.CHANGE_STEPS, cd.WALK_STEPS])
@pytest.mark.parametrize("lane", ["full", "small"])
def test_small_full_and_walk_all_measure(table, lane):
    from kensai.ports.quality_step import QualityStepResult
    quality = _quality_port(QualityStepResult(True, "id", "report", "summary", "complete"))
    _, processes = _quality_walk(quality, table=table, lane=lane)
    quality.run.assert_called_once()
    assert processes.launched == [[SKILL_LAUNCHER, "development-security", PROJECT, KEY]]


def test_measurement_failure_halts_at_quality():
    from kensai.ports.quality_step import QualityStepResult
    quality = _quality_port(QualityStepResult(False, diagnostic="analysis failed"))
    engine, processes = _quality_walk(quality)
    assert processes.launched == []
    assert saved(engine.files)["ended"] == "halted"


def test_absent_tool_does_not_halt_the_pipeline():
    from kensai.ports.quality_step import QualityStepResult
    quality = _quality_port(QualityStepResult(True, "id", "report", "summary", "incomplete"))
    engine, processes = _quality_walk(quality)
    quality.run.assert_called_once()
    assert processes.launched == [[SKILL_LAUNCHER, "development-security", PROJECT, KEY]]
    assert saved(engine.files)["ended"] != "halted"


def test_invalid_tool_output_completes_and_is_reused():
    from kensai.ports.quality_step import QualityStepResult
    fresh = _quality_port(QualityStepResult(True, "id", "report", "summary", "complete"))
    _, processes = _quality_walk(fresh)
    assert processes.launched == [[SKILL_LAUNCHER, "development-security", PROJECT, KEY]]
    reused = _quality_port(QualityStepResult(True, "id", "report", "summary", "complete"),
                           valid=True)
    _, processes = _quality_walk(reused)
    reused.run.assert_not_called()
    assert processes.launched == [[SKILL_LAUNCHER, "development-security", PROJECT, KEY]]


def _quality_walk_asked(quality, *, asked, environ=None):
    files, git = _through("code-integrity")
    files[f"{TOBIISHI}/{KEY}/change_request.md"] = "**Lane:** full\n"
    engine = build(FakeFiles(files), git=git, processes=FakeProcesses(), quality=quality,
                   environ=environ)
    start(engine, gate_owners_mac=asked)
    return engine


def test_quality_gets_the_walks_owners_mac_ask():
    from kensai.ports.quality_step import QualityStepResult
    quality = _quality_port(QualityStepResult(True, "id", "report", "summary", "complete"))
    _quality_walk_asked(quality, asked=True)
    quality.run.assert_called_once()
    assert quality.run.call_args.kwargs == {"owners_mac": True}


def test_quality_gets_no_ask_when_the_walk_has_none():
    from kensai.ports.quality_step import QualityStepResult
    quality = _quality_port(QualityStepResult(True, "id", "report", "summary", "complete"))
    _quality_walk_asked(quality, asked=False,
                        environ={"PATH": "/usr/bin", "KENSAIAPP_GATE_OWNERS_MAC": "1"})
    quality.run.assert_called_once()
    assert quality.run.call_args.kwargs == {"owners_mac": False}


def test_program_step_needs_no_skill_or_intelligence_file():
    quality = step("code-quality")
    assert quality.kind is cd.StepKind.PROGRAM
    assert quality.skill == "" and quality.role == ""
    assert quality in cd.small_lane(cd.CHANGE_STEPS)
    assert quality in cd.WALK_STEPS


# --- the chain answers an ask of the architect --------------------------------------------------

ARCHITECT_TIP = "a1c4e00"
CYCLE_REASON = "kensai.domain and kensai.ports import each other"


def _architect_asks(walk: Walk):
    return cd.ArchitectAskStore(walk.files, LOGS).load(PROJECT, KEY)


def _architect_kept(number: int) -> str:
    return f"{LOGS}/chain-architect-{PROJECT}-{KEY}.ask-{number}.md"


def _architect_ask_then_end(walk: Walk, run: str, text: str = CYCLE_REASON) -> Walk:
    walk.files.write_text(layout().architect_ask, text)
    walk.advance(run)
    return walk


def _the_architect_turn_down(make_walk, run: str, text: str, asker: str, why: str) -> Walk:
    """The ask is turned down with `why`, and the run's end settles exactly as the same walk's
    does with no ask: same history but for the one line, same launches, same end."""
    asked = _architect_ask_then_end(make_walk(), run, text)
    control = make_walk()
    control.advance(run)
    line = f"{asker} asked the architect — turned down: {why}"
    assert asked.state["history"].count(line) == 1
    assert [entry for entry in asked.state["history"] if entry != line] == control.state["history"]
    assert asked.skills_launched == control.skills_launched
    assert (asked.state["ended"], asked.state["ended_reason"]) == (
        control.state["ended"], control.state["ended_reason"])
    assert asked.files.read_text(layout().architect_ask) is None
    assert asked.files.read_text(_architect_kept(1)) == text
    return asked


def _after_an_accepted_architect_ask(walk: Walk, step_id: str = "implementation") -> Walk:
    """The architect's record holds an accepted ask by `step_id`, as one it spent earlier."""
    from kensai.domain.architect_ask import ArchitectAsks

    asks = ArchitectAsks(answered=[{"step": step_id, "reason": "earlier", "answer": "accepted"}])
    cd.ArchitectAskStore(walk.files, LOGS).save(PROJECT, KEY, asks)
    return walk


def _walk_at_with_a_tip(step_id: str) -> Walk:
    walk = _walk_at(step_id)
    walk.git.tips.setdefault(INSTANCE, {})[KEY] = ARCHITECT_TIP
    return walk


def test_ask_from_the_design_step_is_turned_down_and_the_walk_goes_on():
    def design_ended() -> Walk:
        walk = _walk_at("design")
        land(walk.files, walk.git, "design")
        return walk

    asked = _the_architect_turn_down(design_ended, "design", CYCLE_REASON, "design",
                                     "only implementation and code-integrity may ask")

    assert asked.skills_launched[-1] == "development-plan"
    assert _architect_asks(asked).accepted() is None


def test_ask_in_a_small_lane_is_turned_down_and_the_walk_goes_on():
    walk = _small_walk()
    land(walk.files, walk.git, "implementation")
    walk.files.write_text(layout().architect_ask, CYCLE_REASON)

    walk.advance("implementation")

    assert ("implementation asked the architect — turned down: the lane runs no design step"
            in walk.state["history"])
    assert walk.skills_launched[-1] == "changelog-line"
    assert walk.state["ended"] is None
    assert walk.files.read_text(_architect_kept(1)) == CYCLE_REASON


@pytest.mark.parametrize("text", ["", "  \n \n"])
def test_ask_with_no_reason_is_turned_down_and_the_walk_goes_on(text):
    def implementation_ended() -> Walk:
        walk = _walk_at("implementation")
        land(walk.files, walk.git, "implementation")
        return walk

    asked = _the_architect_turn_down(implementation_ended, "implementation", text,
                                     "implementation", "no reason given")

    assert asked.skills_launched[-1] == "changelog-line"


def test_the_seat_that_spent_its_ask_halts_the_walk_cross_part_cycle_remains():
    walk = _after_an_accepted_architect_ask(_walk_at("implementation"))
    launched = list(walk.skills_launched)

    _architect_ask_then_end(walk, "implementation")

    assert ("implementation asked the architect — turned down: implementation has spent its "
            "one ask") in walk.state["history"]
    assert walk.state["ended"] == "halted"
    assert walk.state["ended_reason"] == (
        "stopped at implementation: cross-part-cycle-remains — implementation asked the "
        f"architect again on {KEY}: {CYCLE_REASON}")
    assert walk.skills_launched == launched
    assert walk.files.read_text(_architect_kept(2)) == CYCLE_REASON


def test_the_other_seat_after_an_accepted_ask_halts_the_walk():
    walk = _after_an_accepted_architect_ask(_walk_at("code-integrity"), "implementation")
    launched = list(walk.skills_launched)

    _architect_ask_then_end(walk, "code-integrity")

    assert ("code-integrity asked the architect — turned down: the architect's pass has already "
            "run on this change") in walk.state["history"]
    assert walk.state["ended"] == "halted"
    assert walk.state["ended_reason"].startswith(
        "stopped at code-integrity: cross-part-cycle-remains — ")
    assert walk.skills_launched == launched


def test_an_accepted_ask_records_its_line_opens_the_record_and_launches_design():
    walk = _walk_at_with_a_tip("implementation")
    before = list(walk.skills_launched)

    _architect_ask_then_end(walk, "implementation")

    assert (f"implementation asked the architect — {CYCLE_REASON} — running design again"
            in walk.state["history"])
    assert walk.skills_launched == [*before, "development-design"]
    asks = _architect_asks(walk)
    assert asks.answered == [{"step": "implementation", "reason": CYCLE_REASON,
                              "answer": "accepted"}]
    assert asks.open == {"asker": "implementation", "phase": "design", "since": ARCHITECT_TIP,
                         "publishes_text": "no", "needs_a_plan": "yes"}
    assert walk.files.read_text(layout().architect_ask) is None
    assert walk.files.read_text(_architect_kept(1)) == CYCLE_REASON
    assert walk.state["ended"] is None


def test_an_accepted_ask_of_the_architect_turns_down_the_qa_ask_without_spending_it():
    walk = _walk_at_with_a_tip("implementation")
    walk.files.write_text(layout().qa_ask, ASK_TEXT)

    _architect_ask_then_end(walk, "implementation")

    line = ("implementation asked QA — turned down: an ask of the architect from the same run "
            "was accepted")
    assert walk.state["history"].count(line) == 1
    assert walk.skills_launched[-1] == "development-design"
    assert not _asks(walk).accepted("implementation")
    assert walk.files.read_text(layout().qa_ask) is None
    assert walk.files.read_text(_kept(1)) == ASK_TEXT


def test_a_turned_down_ask_of_the_architect_leaves_the_qa_ask_answered_as_at_the_base():
    def with_both() -> Walk:
        walk = _walk_at("implementation")
        walk.files.write_text(layout().qa_ask, ASK_TEXT)
        return walk

    asked = with_both()
    asked.files.write_text(layout().architect_ask, "")
    asked.advance("implementation")
    control = with_both()
    control.advance("implementation")

    assert "implementation asked the architect — turned down: no reason given" \
        in asked.state["history"]
    assert [line for line in asked.state["history"] if "asked the architect" not in line] \
        == control.state["history"]
    assert asked.skills_launched == control.skills_launched == [
        *asked.skills_launched[:-1], "red-behaviour"]
    assert _asks(asked).answered == _asks(control).answered


def test_a_halting_ask_of_the_architect_turns_down_the_qa_ask_with_the_halt_line():
    walk = _after_an_accepted_architect_ask(_walk_at("implementation"))
    walk.files.write_text(layout().qa_ask, ASK_TEXT)
    launched = list(walk.skills_launched)

    _architect_ask_then_end(walk, "implementation")

    line = ("implementation asked QA — turned down: the run's ask of the architect halted "
            "the walk")
    assert walk.state["history"].count(line) == 1
    assert walk.state["ended"] == "halted"
    assert walk.skills_launched == launched
    assert walk.files.read_text(layout().qa_ask) is None
    assert walk.files.read_text(_kept(1)) == ASK_TEXT
    assert not _asks(walk).accepted("implementation")


def test_the_step_is_checked_before_the_lane_when_the_ask_is_answered():
    walk = _small_walk()
    land(walk.files, walk.git, "implementation")
    walk.advance("implementation")
    assert list(walk.state["pending"]) == ["changelog"]
    land(walk.files, walk.git, "changelog")
    walk.files.write_text(layout().architect_ask, CYCLE_REASON)

    walk.advance("changelog")

    assert ("changelog asked the architect — turned down: only implementation and "
            "code-integrity may ask") in walk.state["history"]
    assert walk.files.read_text(_architect_kept(1)) == CYCLE_REASON


# --- the amendment lands, the walk returns, and a new walk enters at the owed step ---------------

DESIGN_PATH = f"{BRANCH_CHANGE}/change_design.md"
PLAN_PATH = f"{BRANCH_CHANGE}/tl_instruction.md"
AMENDED_DESIGN_SHA = "beef01"
AMENDED_PLAN_SHA = "beef02"


def _an_accepted_ask(asker: str = "implementation", design: str | None = None) -> Walk:
    """A walk whose `asker` left an ask of the architect, accepted: design is launched. `design`
    is what the change's design reads when the ask is answered."""
    walk = _walk_at_with_a_tip(asker)
    walk.git.commits.setdefault(KEY, []).insert(0, (ARCHITECT_TIP, "the tip when the ask came"))
    if design is not None:
        walk.files.write_text(DESIGN_PATH, design)
    _architect_ask_then_end(walk, asker)
    assert list(walk.state["pending"]) == ["design"]
    return walk


def _a_commit_changing(walk: Walk, sha: str, path: str) -> None:
    walk.git.commits.setdefault(KEY, []).insert(0, (sha, f"amended {os.path.basename(path)}"))
    walk.git.changes[sha] = [f"{CHANGE_REL}/{os.path.basename(path)}"]


def _amended_design(walk: Walk, text: str | None = None) -> None:
    if text is not None:
        walk.files.write_text(DESIGN_PATH, text)
    _a_commit_changing(walk, AMENDED_DESIGN_SHA, DESIGN_PATH)


def test_accepted_path_with_a_plan_runs_design_then_plan_then_returns_to_the_asker():
    walk = _an_accepted_ask()
    before = len(walk.skills_launched)

    _amended_design(walk)
    walk.advance("design")

    assert walk.skills_launched[before:] == ["development-plan"]
    assert _architect_asks(walk).open["phase"] == "plan"

    _a_commit_changing(walk, AMENDED_PLAN_SHA, PLAN_PATH)
    walk.advance("plan")

    assert walk.skills_launched[before:] == ["development-plan", "development-implementation"]
    assert "plan landed — back to implementation" in walk.state["history"]
    assert _architect_asks(walk).open["phase"] == "return"
    assert walk.state["ended"] is None


def test_accepted_path_without_a_plan_never_launches_the_plan():
    walk = _an_accepted_ask(design=NO_PLAN_NO_TEXT_DESIGN)
    before = len(walk.skills_launched)
    history_before = len(walk.state["history"])

    _amended_design(walk)
    walk.advance("design")

    assert walk.skills_launched[before:] == ["development-implementation"]
    assert walk.state["history"][history_before:] == [
        "design landed — back to implementation", "launched implementation"]
    assert _architect_asks(walk).open["phase"] == "return"


def test_code_integritys_accepted_ask_returns_to_code_integrity():
    walk = _an_accepted_ask("code-integrity", design=NO_PLAN_NO_TEXT_DESIGN)

    _amended_design(walk)
    walk.advance("design")

    assert walk.skills_launched[-1] == "development-code-integrity"
    assert "design landed — back to code-integrity" in walk.state["history"]


def test_the_developer_returns_at_the_amended_plans_first_unlanded_task():
    """CP-2483 and the design's Sub-job I: back from the amended plan, the developer's step is
    launched at the first task with no landing, as QA's return launches it, so the tasks the
    amendment appended are built and the landed ones are not built again."""
    walk = _an_accepted_ask()
    # The walk's product is in its own repo, where the per-task commits land.
    walk.git.repos[PRODUCT][KEY].extend([_task(3, "green"), _task(2, "green"), _task(1, "green")])
    before = len(walk.processes.launched)

    _amended_design(walk)
    walk.advance("design")
    walk.files.write_text(PLAN_PATH, _instruction(1, 2, 3, 4))
    _a_commit_changing(walk, AMENDED_PLAN_SHA, PLAN_PATH)
    walk.advance("plan")

    returned = walk.processes.launched[before:][-1]
    assert returned[:5] == [SKILL_LAUNCHER, "development-implementation", PROJECT, KEY, "3"]


def test_no_amendment_halts_at_design_when_no_commit_changed_the_design():
    walk = _an_accepted_ask()
    launched = list(walk.skills_launched)

    walk.advance("design")

    assert walk.state["ended"] == "halted"
    assert walk.state["ended_reason"] == (
        "stopped at design: no-amendment — no commit since the ask changed change_design.md")
    assert walk.skills_launched == launched


def test_no_amendment_halts_at_design_when_a_first_word_changed():
    walk = _an_accepted_ask()
    launched = list(walk.skills_launched)

    _amended_design(walk, TEXT_DESIGN)
    walk.advance("design")

    assert walk.state["ended"] == "halted"
    assert walk.state["ended_reason"] == (
        "stopped at design: no-amendment — the amended design's Publishes text: line reads yes "
        "where it read no")
    assert walk.skills_launched == launched


def test_no_amendment_halts_at_plan_when_no_commit_changed_the_plan():
    walk = _an_accepted_ask()
    _amended_design(walk)
    walk.advance("design")
    launched = list(walk.skills_launched)

    walk.advance("plan")

    assert walk.state["ended"] == "halted"
    assert walk.state["ended_reason"] == (
        "stopped at plan: no-amendment — no commit since the ask changed tl_instruction.md")
    assert walk.skills_launched == launched


def test_the_asker_landing_at_return_closes_the_open_ask():
    walk = _an_accepted_ask(design=NO_PLAN_NO_TEXT_DESIGN)
    _amended_design(walk)
    walk.advance("design")
    assert _architect_asks(walk).open["phase"] == "return"

    land(walk.files, walk.git, "implementation")
    walk.advance("implementation")

    asks = _architect_asks(walk)
    assert asks.open is None
    assert asks.accepted()["step"] == "implementation"


def _with_an_architect_ask_open(walk: Walk, asker: str, phase: str) -> Walk:
    from kensai.domain.architect_ask import ArchitectAsks

    asks = ArchitectAsks(
        answered=[{"step": asker, "reason": CYCLE_REASON, "answer": "accepted"}],
        open={"asker": asker, "phase": phase, "since": ARCHITECT_TIP, "publishes_text": "no",
              "needs_a_plan": "yes"})
    cd.ArchitectAskStore(walk.files, LOGS).save(PROJECT, KEY, asks)
    return walk


def test_a_walk_stopped_after_the_ask_enters_at_the_owed_step():
    walk = _walk_at("implementation")
    land(walk.files, walk.git, "implementation")
    _with_an_architect_ask_open(walk, "implementation", "plan")
    walk.engine().stop(STOP_AT)

    assert describe(walk.engine()).entry == "plan"
    start(walk.engine())

    assert walk.skills_launched[-1] == "development-plan"
    assert _architect_asks(walk).accepted()["step"] == "implementation"


@pytest.mark.parametrize("architect_phase, qa_phase, entry", [
    pytest.param("design", "return", "design", id="architect-earlier"),
    pytest.param("plan", "re-run", "red-behaviour", id="qa-earlier"),
])
def test_the_earlier_owed_step_of_the_two_records_wins(architect_phase, qa_phase, entry):
    walk = _walk_at("design")
    land(walk.files, walk.git, "design")
    _open_ask(walk, "implementation", qa_phase)
    _with_an_architect_ask_open(walk, "implementation", architect_phase)
    walk.engine().stop(STOP_AT)

    assert describe(walk.engine()).entry == entry


def test_the_change_step_table_is_as_at_the_base():
    assert [entry.id for entry in cd.CHANGE_STEPS] == [
        "specs", "spec-review", "spec-fold", "red-behaviour", "design", "plan", "content",
        "implementation", "changelog", "code-integrity", "code-quality", "security", "audit",
        "seal"]
