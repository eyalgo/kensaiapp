"""review.py's checks, through the git port, file port and home it is handed. One case runs real
git on a repository it makes in its own temporary folder; no other touches one."""

import inspect
import json
import subprocess
import sys
from pathlib import Path
from unittest.mock import create_autospec

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))
import review  # noqa: E402
from fakes import FakeFiles  # noqa: E402

sys.path.insert(0, str(Path(__file__).resolve().parents[6] / "core" / "tools"))
import seed_route  # noqa: E402

PROJECT = "demo"
KEY = "2026-11-19_a-change"
ROOT = Path("/repo")
HOME = "/home/nobody"
SHORT = "abc1234"
KINDS = ("Not carried", "Contradicted", "Not checkable")
GIT_PORT_METHODS = {"toplevel", "branch", "short_head", "changes"}
FILE_PORT_METHODS = {"read_text", "is_file", "is_dir", "entries"}

WORKTREE_REPO = ROOT / ".worktrees" / KEY
FOLDER_UNDER = Path("system") / "projects" / PROJECT / "journey" / "tobiishi"
PLACES = {
    "worktree": (WORKTREE_REPO / FOLDER_UNDER / KEY, WORKTREE_REPO),
    "open": (ROOT / FOLDER_UNDER / KEY, ROOT),
    "trail": (ROOT / FOLDER_UNDER / "trail" / KEY, ROOT),
}


def checked_git(branch="work", changes=()):
    """The git port as `unittest.mock`'s checked mock: it answers branch, status and short HEAD,
    refuses a method or an argument `review.Git` lacks, and records every call it gets."""
    git = create_autospec(review.Git, spec_set=True, instance=True)
    git.toplevel.return_value = ROOT
    git.branch.return_value = branch
    git.short_head.return_value = SHORT
    listed = list(changes)
    git.changes.side_effect = lambda path: [
        c for c in listed if c.path == path or path in c.path.parents]
    return git


def asked(git):
    """The names of the git port's methods the checked mock was called through."""
    return {name for name, _, _ in git.mock_calls}


def world(where="trail", *, product=".claude", extra=None, spec="the spec\n", drop=()):
    """The tree for a change folder at `where` (a key of PLACES), and its repo."""
    folder, repo = PLACES[where]
    card = repo / "system" / "projects" / PROJECT / "project.md"
    tree = {
        folder / "change_request.md": "the request\n",
        folder / "change_spec.md": spec,
        card: f"# card\n\n**Product path:** {product}\n",
    }
    tree.update({Path(k) if str(k).startswith("/") else folder / k: v
                 for k, v in (extra or {}).items()})
    for gone in drop:
        tree.pop(folder / gone, None)
    return tree, folder, repo


def records(base, *names):
    return {Path(base) / "docs" / name: f"{name}\n" for name in names}


def check_plan(files, git=None, **kwargs):
    return review.check(ROOT, PROJECT, KEY, git=git or checked_git(), files=files, home=HOME,
                        **kwargs)


def run(argv, files, git=None):
    return review.run_command(argv, git=git or checked_git(), files=files, home=HOME,
                              default_root=ROOT)


def run_args(command):
    return [command, PROJECT, KEY]


def valid_review(plan, findings=0, *, kinds=KINDS):
    """A review that holds: the head, the Findings line, a coverage map, the kinds."""
    stated = "none" if findings == 0 else str(findings)
    parts = [plan.head, f"**Findings:** {stated}", "## Coverage map\n\n### The request\n\n- a row"]
    for kind in kinds:
        parts.append(f"## {kind}")
        parts.append("None.")
    return "\n\n".join(parts) + "\n"


def with_two_findings(plan):
    return "\n\n".join([
        plan.head, "**Findings:** 2", "## Coverage map\n\n### 1. a map row, not a finding",
        "## Not carried", "### 1. one\n\nwords", "## Contradicted", "### 2. two\n\nwords",
        "## Not checkable", "None."]) + "\n"


def put_review(files, plan, text):
    files.tree[plan.folder / "spec-review.md"] = text


def verify_lines(files, git=None):
    return review.verify(ROOT, PROJECT, KEY, git=git or checked_git(), files=files, home=HOME)


def test_the_read_set_of_a_sealed_trail_folder_names_the_request_the_spec_the_card_and_the_records_in_order():
    tree, folder, repo = world("trail", extra={
        "change_design.md": "d\n", "code-integrity-report.md": "r\n",
        **records(ROOT / ".claude", "fdr.md", "fdr_open_issues.md", "what_left.md"),
        **{ROOT / ".claude" / "docs" / "trail" / "x.md": "x\n",
           ROOT / ".claude" / "docs" / "other" / "y.md": "y\n",
           ROOT / ".claude" / "docs" / "adr" / "0002-b.md": "b\n",
           ROOT / ".claude" / "docs" / "adr" / "0001-a.md": "a\n",
           ROOT / ".claude" / "docs" / "adr" / "sub" / "z.md": "z\n"}})
    plan = check_plan(FakeFiles(tree))
    card = ROOT / "system" / "projects" / PROJECT / "project.md"
    docs = ROOT / ".claude" / "docs"
    assert plan.read == [folder / "change_request.md", folder / "change_spec.md", card,
                         docs / "fdr.md", docs / "adr" / "0001-a.md", docs / "adr" / "0002-b.md"]
    assert ("**Read:** `change_request.md`, `change_spec.md`, `project.md`, `docs/fdr.md`, "
            "`docs/adr/0001-a.md`, `docs/adr/0002-b.md`") in plan.head
    assert plan.folder == folder and plan.repo == repo


def test_a_deferred_decisions_file_is_read_third_when_the_folder_holds_one_and_not_named_otherwise():
    with_file, folder, _ = world("trail", extra={"deferred_decisions.md": "parked\n"})
    plan = check_plan(FakeFiles(with_file))
    card = ROOT / "system" / "projects" / PROJECT / "project.md"
    assert plan.read == [folder / "change_request.md", folder / "change_spec.md",
                         folder / "deferred_decisions.md", card]
    assert "`change_spec.md`, `deferred_decisions.md`, `project.md`" in plan.head
    without, _, _ = world("trail")
    assert "deferred_decisions" not in check_plan(FakeFiles(without)).head


def test_a_product_with_no_docs_names_the_two_folder_files_the_card_and_no_records():
    tree, _, _ = world("trail", product=".claude")
    head = check_plan(FakeFiles(tree)).head.split("\n\n")
    assert head[2] == "**Read:** `change_request.md`, `change_spec.md`, `project.md`"
    assert head[3] == "No product records: .claude/docs holds none."


def test_a_docs_folder_holding_only_what_is_not_a_record_names_no_records():
    tree, _, _ = world("trail", extra={
        **records(ROOT / ".claude", "fdr_open_issues.md", "what_left.md", "notes.txt"),
        ROOT / ".claude" / "docs" / "trail" / "fdr.md": "an old fdr\n"})
    plan = check_plan(FakeFiles(tree))
    assert plan.read[-1] == ROOT / "system" / "projects" / PROJECT / "project.md"
    assert plan.head.split("\n\n")[3] == "No product records: .claude/docs holds none."


def test_an_absolute_product_path_reads_the_records_from_that_path_as_written():
    tree, _, _ = world("trail", product="/elsewhere/product",
                       extra=records("/elsewhere/product", "fdr.md"))
    plan = check_plan(FakeFiles(tree))
    assert plan.read[-1] == Path("/elsewhere/product/docs/fdr.md")
    assert plan.head.split("\n\n")[2].endswith("`project.md`, `docs/fdr.md`")
    assert "No product records" not in plan.head


def test_the_head_is_the_five_lines_in_order_with_one_blank_line_between_each():
    with_record, _, _ = world("trail", extra=records(ROOT / ".claude", "fdr.md"))
    head = check_plan(FakeFiles(with_record)).head
    digest = seed_route.document_digest("the spec\n")
    assert head == "\n\n".join([
        f"# Spec review: {KEY}", f"Read at {SHORT}.",
        "**Read:** `change_request.md`, `change_spec.md`, `project.md`, `docs/fdr.md`",
        f"**Spec digest:** {digest}"])
    assert not head.endswith("\n")
    without, _, _ = world("trail")
    lines = check_plan(FakeFiles(without)).head.split("\n\n")
    assert [line.split(" ")[0] for line in lines] == ["#", "Read", "**Read:**", "No", "**Spec"]


@pytest.mark.parametrize("spec", ["a\r\nb\r\n", "no final newline", "é\n\n"])
def test_the_spec_digest_is_the_documents_digest_of_the_exact_text_on_disk(spec):
    tree, _, _ = world("trail", spec=spec)
    head = check_plan(FakeFiles(tree)).head
    assert head.endswith(f"**Spec digest:** {seed_route.document_digest(spec)}")


def test_the_folder_resolves_the_worktree_first_then_the_open_folder_then_the_trail():
    everywhere = {}
    for place in PLACES:
        everywhere.update(world(place)[0])
    plan = check_plan(FakeFiles(everywhere))
    assert plan.folder == PLACES["worktree"][0] and plan.repo == PLACES["worktree"][1]
    del_worktree = {p: t for p, t in everywhere.items() if WORKTREE_REPO not in p.parents}
    assert check_plan(FakeFiles(del_worktree)).folder == PLACES["open"][0]
    only_trail = {p: t for p, t in del_worktree.items() if p.parent != PLACES["open"][0]}
    assert check_plan(FakeFiles(only_trail)).folder == PLACES["trail"][0]
    with pytest.raises(review.Refused) as refused:
        check_plan(FakeFiles({}))
    message = str(refused.value)
    assert all(str(folder) in message for folder, _ in PLACES.values())


def refusal_cases():
    base, _, _ = world("trail")
    folder = PLACES["trail"][0]
    no_card_path = dict(base)
    no_card_path[ROOT / "system" / "projects" / PROJECT / "project.md"] = "# card\n"
    return {
        "main": (base, checked_git(branch="main"), "main checked out"),
        "detached": (base, checked_git(branch=""), "no branch checked out"),
        "spec missing": (world("trail", drop=("change_spec.md",))[0], checked_git(),
                         "holds no change_spec.md"),
        "request missing": (world("trail", drop=("change_request.md",))[0], checked_git(),
                            "holds no change_request.md"),
        "both missing": (world("trail", extra={"change_design.md": "d\n"},
                               drop=("change_request.md", "change_spec.md"))[0],
                         checked_git(), "holds neither change_request.md nor change_spec.md"),
        "spec modified": (base, checked_git(
            changes=[review.Change(" M", folder / "change_spec.md")]),
                          "change_spec.md is not committed as it stands"),
        "spec untracked": (base, checked_git(
            changes=[review.Change("??", folder / "change_spec.md")]),
                           "change_spec.md is not committed as it stands"),
        "request modified": (base, checked_git(
            changes=[review.Change(" M", folder / "change_request.md")]),
                             "change_request.md is not committed as it stands"),
        "both modified": (base, checked_git(changes=[
            review.Change(" M", folder / "change_request.md"),
            review.Change(" M", folder / "change_spec.md")]),
                          "change_request.md and change_spec.md are not committed as they stand"),
        "no product path": (no_card_path, checked_git(), "project.md gives no usable Product path"),
    }


@pytest.mark.parametrize("case", list(refusal_cases()))
def test_each_refusal_names_its_case_and_prints_nothing_on_stdout(case, capsys):
    tree, git, words = refusal_cases()[case]
    for command in ("check", "verify"):
        assert run(run_args(command), FakeFiles(tree), git) == 1
        out, err = capsys.readouterr()
        assert out == ""
        assert err.startswith("REFUSED: ") and words in err and err.count("\n") == 1


def test_refusals_are_checked_in_the_stated_order(capsys):
    folder = PLACES["trail"][0]
    no_spec = world("trail", drop=("change_spec.md",))[0]
    run(run_args("check"), FakeFiles(no_spec), checked_git(branch="main"))
    assert "main checked out" in capsys.readouterr().err
    modified_request = checked_git(changes=[review.Change(" M", folder / "change_request.md")])
    run(run_args("check"), FakeFiles(no_spec), modified_request)
    assert "holds no change_spec.md" in capsys.readouterr().err


def test_check_prints_one_json_object_with_the_four_values(capsys):
    tree, folder, repo = world("trail")
    assert run(run_args("check"), FakeFiles(tree)) == 0
    out, err = capsys.readouterr()
    answer = json.loads(out)
    plan = check_plan(FakeFiles(tree))
    assert err == "" and list(answer) == ["folder", "repo", "head", "read"]
    assert answer == {"folder": str(folder), "repo": str(repo), "head": plan.head,
                      "read": [str(path) for path in plan.read]}


def test_verify_holds_for_no_findings_with_the_three_kinds_reading_none():
    tree, _, _ = world("trail")
    files = FakeFiles(tree)
    plan = check_plan(files)
    put_review(files, plan, valid_review(plan))
    assert verify_lines(files) == []


def test_verify_holds_for_two_findings_under_their_kinds(capsys):
    tree, _, _ = world("trail")
    files = FakeFiles(tree)
    plan = check_plan(files)
    put_review(files, plan, with_two_findings(plan))
    assert verify_lines(files) == []
    assert run(run_args("verify"), files) == 0
    assert capsys.readouterr() == ("", "")


def test_verify_accepts_a_fourth_kind_heading_and_does_not_count_the_coverage_map():
    tree, _, _ = world("trail")
    files = FakeFiles(tree)
    plan = check_plan(files)
    text = with_two_findings(plan).replace("## Not checkable\n\nNone.", (
        "## Not checkable\n\nNone.\n\n## A stray premise\n\n### 3. three\n\nwords")
        ).replace("**Findings:** 2", "**Findings:** 3")
    put_review(files, plan, text)
    assert verify_lines(files) == []


def failing_review(name, plan):
    good = valid_review(plan)
    two = with_two_findings(plan)
    cases = {
        "head differs": (good.replace("Read at", "Read on"), "does not open with the head"),
        "no findings line": (good.replace("**Findings:** none\n\n", ""),
                             "has no **Findings:** line straight after the head"),
        "one for two": (two.replace("**Findings:** 2", "**Findings:** 1"),
                        "reads **Findings:** 1, and the count of numbered findings below the "
                        "first kind heading is 2"),
        "zero as a number": (good.replace("**Findings:** none", "**Findings:** 0"),
                             "reads **Findings:** 0 — write **Findings:** none"),
        "none with a finding": (two.replace("**Findings:** 2", "**Findings:** none"),
                                "reads **Findings:** none, and the count"),
        "unreadable value": (good.replace("**Findings:** none", "**Findings:** many"),
                             "reads **Findings:** many — write none"),
        "gap": (two.replace("### 2. two", "### 3. two"), "numbers its findings 1, 3"),
        "repeat": (two.replace("### 2. two", "### 1. two"), "numbers its findings 1, 1"),
        "kind missing": (good.replace("## Contradicted\n\nNone.\n\n", ""),
                         "has no ## Contradicted heading"),
        "kind with nothing": (good.replace("## Contradicted\n\nNone.", "## Contradicted\n\nwords"),
                              "## Contradicted holds neither a finding nor None."),
    }
    return cases[name]


FAILING = ["head differs", "no findings line", "one for two", "zero as a number",
           "none with a finding", "unreadable value", "gap", "repeat", "kind missing",
           "kind with nothing"]


@pytest.mark.parametrize("name", FAILING)
def test_verify_fails_naming_what_to_fix(name, capsys):
    tree, _, _ = world("trail")
    files = FakeFiles(tree)
    plan = check_plan(files)
    text, words = failing_review(name, plan)
    put_review(files, plan, text)
    assert run(run_args("verify"), files) == 1
    out, err = capsys.readouterr()
    assert out == "" and words in err


def test_verify_fails_when_the_review_is_not_in_the_folder(capsys):
    tree, _, _ = world("trail")
    assert run(run_args("verify"), FakeFiles(tree)) == 1
    assert "spec-review.md is not in the change folder" in capsys.readouterr().err


def test_verify_fails_when_another_file_in_the_folder_changed(capsys):
    tree, folder, _ = world("trail", extra={"change_design.md": "d\n"})
    git = checked_git(changes=[review.Change(" M", folder / "change_design.md")])
    files = FakeFiles(tree)
    plan = check_plan(files, git)
    put_review(files, plan, valid_review(plan))
    assert run(run_args("verify"), files, git) == 1
    assert "change_design.md in the change folder has changed" in capsys.readouterr().err


@pytest.mark.parametrize("name,path", [
    ("project.md", ROOT / "system" / "projects" / PROJECT / "project.md"),
    ("docs/fdr.md", ROOT / ".claude" / "docs" / "fdr.md"),
    ("deferred_decisions.md", PLACES["trail"][0] / "deferred_decisions.md"),
])
def test_verify_fails_when_a_read_file_changed_since_its_commit(name, path, capsys):
    tree, _, _ = world("trail", extra={
        "deferred_decisions.md": "p\n", **records(ROOT / ".claude", "fdr.md")})
    git = checked_git(changes=[review.Change(" M", path)])
    files = FakeFiles(tree)
    plan = check_plan(files, git)
    put_review(files, plan, valid_review(plan))
    assert run(run_args("verify"), files, git) == 1
    assert f"{name} has changed since its commit" in capsys.readouterr().err


def test_several_failures_print_one_line_each(capsys):
    tree, _, _ = world("trail")
    files = FakeFiles(tree)
    plan = check_plan(files)
    text = valid_review(plan).replace("**Findings:** none", "**Findings:** 0").replace(
        "## Contradicted\n\nNone.\n\n", "")
    put_review(files, plan, text)
    assert run(run_args("verify"), files) == 1
    assert capsys.readouterr().err.count("\n") == 2


def test_an_existing_committed_review_does_not_refuse_check_and_a_modified_one_passes_verify():
    tree, folder, _ = world("trail", extra={"spec-review.md": "an earlier review\n"})
    files = FakeFiles(tree)
    plan = check_plan(files)
    assert plan.folder == folder
    modified = checked_git(changes=[review.Change(" M", folder / "spec-review.md")])
    put_review(files, plan, valid_review(plan))
    assert verify_lines(files, modified) == []
    untracked = checked_git(changes=[review.Change("??", folder / "spec-review.md")])
    assert verify_lines(files, untracked) == []


def scenarios():
    good, _, _ = world("trail")
    return [(good, checked_git(), "check"), (good, checked_git(), "verify"),
            (good, checked_git(branch="main"), "check"),
            (good, checked_git(branch="main"), "verify"),
            ({}, checked_git(), "check"),
            (world("trail", drop=("change_spec.md",))[0], checked_git(), "verify")]


@pytest.mark.parametrize("index", range(6))
def test_the_ports_are_asked_to_read_and_never_to_write_after_check_or_verify(index):
    tree, git, command = scenarios()[index]
    files = FakeFiles(tree)
    run(run_args(command), files, git)
    assert set(files.calls) <= FILE_PORT_METHODS
    assert asked(git) <= GIT_PORT_METHODS
    assert files.tree == FakeFiles(tree).tree


def test_the_real_ports_offer_no_write_and_the_file_fake_offers_what_its_port_does():
    def public(cls):
        return {name for name, _ in inspect.getmembers(cls, inspect.isfunction)
                if not name.startswith("_")}
    assert public(review.Git) == GIT_PORT_METHODS
    assert public(review.Files) == FILE_PORT_METHODS == public(FakeFiles)
    for name in FILE_PORT_METHODS:
        real_params = list(inspect.signature(getattr(review.Files, name)).parameters)[1:]
        fake_params = list(inspect.signature(getattr(FakeFiles, name)).parameters)[1:]
        assert real_params == fake_params, name


@pytest.mark.parametrize("argv", [[], ["inspect", PROJECT, KEY], ["check", PROJECT],
                                  ["verify"], ["check", PROJECT, KEY, "--root"],
                                  ["check", PROJECT, KEY, "extra"]])
def test_a_usage_error_exits_64(argv, capsys):
    assert run(argv, FakeFiles({})) == 64
    out, err = capsys.readouterr()
    assert out == "" and err == "usage: review.py check|verify <project> <key> [--root <checkout>]\n"


def git_in(repo, *args):
    return subprocess.run(
        ["git", "-c", "user.name=t", "-c", "user.email=t@t", "-c", "commit.gpgsign=false",
         "-c", "core.hooksPath=/dev/null", "-C", str(repo), *args],
        check=True, capture_output=True, text=True).stdout


def sealed_repository(base, branch):
    repo = base / branch
    repo.mkdir()
    git_in(repo, "init", "-q", "-b", branch)
    folder = repo / FOLDER_UNDER / "trail" / KEY
    folder.mkdir(parents=True)
    (folder / "change_request.md").write_text("the request\n", encoding="utf-8")
    (folder / "change_spec.md").write_bytes(b"a\r\nthe spec, no final newline")
    (folder / "change_design.md").write_text("a later step\n", encoding="utf-8")
    (repo / FOLDER_UNDER.parent.parent / "project.md").write_text(
        "# card\n\n**Product path:** .claude\n", encoding="utf-8")
    git_in(repo, "add", ".")
    git_in(repo, "commit", "-q", "-m", "sealed")
    return repo, folder


def test_check_and_verify_on_a_real_repository(tmp_path, capsys):
    repo, folder = sealed_repository(tmp_path, "work")
    assert review.main(["check", PROJECT, KEY, "--root", str(repo)]) == 0
    answer = json.loads(capsys.readouterr().out)
    spec = (folder / "change_spec.md").read_bytes().decode("utf-8")
    assert answer["head"].endswith(f"**Spec digest:** {seed_route.document_digest(spec)}")
    assert answer["read"][:2] == [str(folder / "change_request.md"), str(folder / "change_spec.md")]
    assert Path(answer["repo"]).resolve() == repo.resolve()
    before = git_in(repo, "status", "--porcelain")
    (folder / "spec-review.md").write_text(
        answer["head"] + "\n\n**Findings:** none\n\n" + "\n\n".join(
            f"## {kind}\n\nNone." for kind in KINDS) + "\n", encoding="utf-8")
    assert review.main(["verify", PROJECT, KEY, "--root", str(repo)]) == 0
    assert capsys.readouterr() == ("", "")
    listed = git_in(repo, "status", "--porcelain", "--untracked-files=all").splitlines()
    assert before == "" and [line.split()[-1] for line in listed] == [
        f"{FOLDER_UNDER.as_posix()}/trail/{KEY}/spec-review.md"]
    (folder / "change_design.md").write_text("changed\n", encoding="utf-8")
    assert review.main(["verify", PROJECT, KEY, "--root", str(repo)]) == 1
    assert "change_design.md in the change folder has changed" in capsys.readouterr().err


def test_check_on_main_in_a_real_repository_refuses_and_leaves_the_tree_alone(tmp_path, capsys):
    repo, _ = sealed_repository(tmp_path, "main")
    assert review.main(["check", PROJECT, KEY, "--root", str(repo)]) == 1
    out, err = capsys.readouterr()
    assert out == "" and "main checked out" in err
    assert git_in(repo, "status", "--porcelain", "--untracked-files=all") == ""


SKILL_FOLDER = Path(__file__).resolve().parent.parent


def skill_file(name):
    """One of the skill's own files, read at its real path beside this test."""
    return (SKILL_FOLDER / name).read_text(encoding="utf-8")


def between(text, start, end):
    """The text from the line `start` begins up to the line `end` begins."""
    return text.split(start, 1)[1].split(end, 1)[0]


def test_the_skill_makes_its_close_the_whole_of_the_runs_last_message():
    skill = skill_file("SKILL.md")
    anchor = "the whole of the run's last message"
    assert anchor in between(skill, "### Step 7", "\n## ")
    assert anchor in between(skill, "\n## Messages", "\n## Outputs")


def test_the_reviews_shape_keeps_the_blank_lines_the_head_and_verify_hold():
    layout = between(skill_file("prompts/rich.md"), "```markdown\n", "\n```")
    assert f"<the digest check printed>{review.HEAD_BREAK}**Findings:**" in layout
    assert f"`docs/adr/<record>.md`{review.HEAD_BREAK}**Spec digest:**" in layout
    assert "after one blank line" in between(skill_file("SKILL.md"), "### Step 4", "### Step 5")


def test_the_reviews_shape_sets_every_line_of_its_opening_apart_as_the_head_does():
    layout = between(skill_file("prompts/rich.md"), "```markdown\n", "\n```")
    opening = layout.split("\n## ", 1)[0].rstrip("\n").split(review.HEAD_BREAK)
    starts = ["# Spec review:", "Read at ", "**Read:**", "**Spec digest:**",
              seed_route.FINDINGS_LABEL]
    assert len(opening) == len(starts)
    for line, start in zip(opening, starts):
        assert line.startswith(start) and "\n" not in line, line


class FilesPortContract:
    """What the file port answers, stated once and run against the real port and the fake.

    Not collected itself: its name does not start with `Test`. Each subclass's `make` builds a
    tree of exact bytes under `tmp_path` and returns the port over it."""

    def make(self, tmp_path, tree):
        raise NotImplementedError

    def test_read_text_returns_every_character_as_it_is(self, tmp_path):
        texts = {"crlf.md": "a\r\nb\r\n", "open.md": "no final newline", "accent.md": "é\n\n"}
        files = self.make(tmp_path, {name: text.encode("utf-8") for name, text in texts.items()})
        assert {name: files.read_text(tmp_path / name) for name in texts} == texts

    def test_read_text_answers_none_for_a_missing_file_and_for_bytes_that_are_not_utf8(
            self, tmp_path):
        files = self.make(tmp_path, {"latin.md": b"caf\xe9\n"})
        assert files.read_text(tmp_path / "latin.md") is None
        assert files.read_text(tmp_path / "absent.md") is None

    def test_is_file_and_is_dir_tell_a_file_from_a_folder_and_from_nothing(self, tmp_path):
        files = self.make(tmp_path, {"docs/fdr.md": b"f\n"})
        assert files.is_file(tmp_path / "docs" / "fdr.md")
        assert not files.is_file(tmp_path / "docs") and not files.is_file(tmp_path / "absent.md")
        assert files.is_dir(tmp_path / "docs")
        assert not files.is_dir(tmp_path / "docs" / "fdr.md")
        assert not files.is_dir(tmp_path / "absent")

    def test_entries_are_a_folders_children_sorted_and_none_for_a_missing_folder(self, tmp_path):
        files = self.make(tmp_path, {"docs/b.md": b"b\n", "docs/a.md": b"a\n",
                                     "docs/adr/0001-x.md": b"x\n"})
        docs = tmp_path / "docs"
        assert files.entries(docs) == [docs / "a.md", docs / "adr", docs / "b.md"]
        assert files.entries(tmp_path / "absent") == []


class TestTheRealFilesPortKeepsTheContract(FilesPortContract):
    def make(self, tmp_path, tree):
        for name, data in tree.items():
            (tmp_path / name).parent.mkdir(parents=True, exist_ok=True)
            (tmp_path / name).write_bytes(data)
        return review.Files()


class TestTheFakeFilesPortKeepsTheContract(FilesPortContract):
    def make(self, tmp_path, tree):
        def text(data):
            try:
                return data.decode("utf-8")
            except UnicodeDecodeError:
                return None
        return FakeFiles({tmp_path / name: text(data) for name, data in tree.items()})
