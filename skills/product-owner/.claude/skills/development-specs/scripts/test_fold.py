"""fold.py's checks, through the git port, file port and home it is handed. One case runs real git
on a repository it makes in its own temporary folder; no other touches one."""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path
from unittest.mock import create_autospec

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))
import fold  # noqa: E402
from fakes import FakeFiles  # noqa: E402

sys.path.insert(0, str(Path(__file__).resolve().parents[6] / "core" / "tools"))
import seed_route  # noqa: E402

PROJECT = "demo"
KEY = "2026-11-19_a-change"
ROOT = Path("/repo")
HOME = "/home/nobody"
USAGE = "usage: fold.py check|mark|verify <project> <key> [--root <checkout>]\n"
GIT_PORT_METHODS = {"toplevel", "branch", "changes", "head_text", "rule_numbers"}
FILE_PORT_METHODS = {"read_text", "write_text", "is_file", "is_dir", "entries"}

WORKTREE_REPO = ROOT / ".worktrees" / KEY
FOLDER_UNDER = Path("system") / "projects" / PROJECT / "journey" / "tobiishi"
PLACES = {
    "worktree": (WORKTREE_REPO / FOLDER_UNDER / KEY, WORKTREE_REPO),
    "open": (ROOT / FOLDER_UNDER / KEY, ROOT),
    "trail": (ROOT / FOLDER_UNDER / "trail" / KEY, ROOT),
}
SPEC = "# Change Spec\n\n**Date:** d\n\n## Rules\n\n- **CP-7:** a rule\n"


def make_review(spec, findings=(), read=("change_request.md", "change_spec.md", "project.md"),
                digest=None, findings_line=None):
    """A review of `spec`: `findings` is a list of `(kind, heading)`, numbered on in order."""
    stated = findings_line or (str(len(findings)) if findings else "none")
    head = ["# Spec review: x", "Read at abc1234."]
    if read is not None:
        head.append("**Read:** " + ", ".join(f"`{name}`" for name in read))
    if digest != "":
        head.append(f"**Spec digest:** {digest or seed_route.document_digest(spec)}")
    parts = ["\n\n".join(head), f"**Findings:** {stated}",
             "## Coverage map\n\n### 1. a map row, not a finding"]
    number = 0
    for kind in ("Not carried", "Contradicted", "Not checkable"):
        mine = []
        for found_kind, heading in findings:
            if found_kind == kind:
                number += 1
                mine.append(f"### {number}. {heading}\n\nwords")
        parts.append(f"## {kind}\n\n" + ("\n\n".join(mine) if mine else "None."))
    return "\n\n".join(parts) + "\n"


def checked_git(branch="work", changes=(), heads=None, numbers=(), by_directory=None,
                toplevels=None):
    """The git port as `unittest.mock`'s checked mock: it refuses a method or an argument
    `fold.Git` lacks, and records every call it gets."""
    git = create_autospec(fold.Git, spec_set=True, instance=True)
    git.toplevel.side_effect = lambda path: (toplevels or {}).get(path, ROOT)
    git.branch.return_value = branch
    listed = list(changes)
    git.changes.side_effect = lambda path: [
        c for c in listed if c.path == path or path in c.path.parents]
    git.head_text.side_effect = lambda repo, path: (heads or {}).get(path)
    git.rule_numbers.side_effect = lambda directory, paths, exclude: list(
        (by_directory or {}).get(directory, numbers))
    return git


def asked(git):
    return {name for name, _, _ in git.mock_calls}


def world(where="trail", *, spec=SPEC, review=None, product=".claude", extra=None, drop=(),
          findings=()):
    """The tree for a change folder at `where` (a key of PLACES), its folder and its repo."""
    folder, repo = PLACES[where]
    card = repo / "system" / "projects" / PROJECT / "project.md"
    tree = {
        folder / "change_request.md": "the request\n",
        folder / "change_spec.md": spec,
        folder / "spec-review.md": review if review is not None else make_review(spec, findings),
        card: f"# card\n\n**Product path:** {product}\n",
    }
    tree.update({Path(k) if str(k).startswith("/") else folder / k: v
                 for k, v in (extra or {}).items()})
    for gone in drop:
        tree.pop(folder / gone, None)
    return tree, folder, repo


def head_of(folder, spec=SPEC):
    return {folder / "change_spec.md": spec}


def run(argv, files, git=None, default_root=ROOT):
    return fold.run_command(argv, git=git or checked_git(), files=files, home=HOME,
                            default_root=default_root)


def check_plan(files, git=None):
    return fold.check(ROOT, PROJECT, KEY, git=git or checked_git(), files=files, home=HOME)


def args(command):
    return [command, PROJECT, KEY]


def refusal_of(argv, files, git, capsys):
    """Run `argv`, assert it is a refusal with nothing on stdout, and return the one line."""
    assert run(argv, files, git) == 1
    out, err = capsys.readouterr()
    assert out == "" and err.startswith("REFUSED: ") and err.count("\n") == 1
    return err[len("REFUSED: "):-1]


def test_the_worktree_folder_is_found_before_the_open_one_and_the_open_before_trail():
    for where, others in (("worktree", ("open", "trail")), ("open", ("trail",)),
                          ("trail", ())):
        tree, folder, repo = world(where)
        for other in others:
            other_folder, _ = PLACES[other]
            tree[other_folder / "change_spec.md"] = "decoy\n"
        plan = check_plan(FakeFiles(tree), checked_git(heads=head_of(folder)))
        assert (plan.folder, plan.repo) == (folder, repo)


def test_a_sealed_trail_folder_is_found_and_repo_is_the_checkout_root():
    tree, folder, _ = world("trail")
    plan = check_plan(FakeFiles(tree), checked_git(heads=head_of(folder)))
    assert plan.folder == folder and plan.repo == ROOT
    assert plan.spec == folder / "change_spec.md" and plan.review == folder / "spec-review.md"


def test_no_change_folder_is_refused_naming_the_places_looked(capsys):
    reason = refusal_of(args("check"), FakeFiles({}), checked_git(), capsys)
    assert reason == (
        f"no change folder {KEY} in project {PROJECT} — looked in "
        f"{PLACES['worktree'][0]}, {PLACES['open'][0]} and {PLACES['trail'][0]}")


def test_the_read_set_is_the_review_then_the_documents_it_names_and_none_of_the_later_files():
    adr = ROOT / ".claude" / "docs" / "adr" / "0001-x.md"
    tree, folder, _ = world("trail", extra={
        "change_design.md": "d\n", "tl_instruction.md": "t\n", "code-integrity-report.md": "r\n",
        adr: "adr\n"},
        review=make_review(SPEC, read=("change_request.md", "change_spec.md", "project.md",
                                       "docs/adr/0001-x.md")))
    plan = check_plan(FakeFiles(tree), checked_git(heads=head_of(folder)))
    card = ROOT / "system" / "projects" / PROJECT / "project.md"
    assert plan.read == [folder / "spec-review.md", folder / "change_request.md",
                         folder / "change_spec.md", card, adr]
    assert plan.missing == []


def test_a_read_name_that_resolves_to_no_file_is_listed_not_refused(capsys):
    tree, folder, _ = world("trail", review=make_review(
        SPEC, read=("change_request.md", "change_spec.md", "docs/gone.md",
                    "deferred_decisions.md")))
    files, git = FakeFiles(tree), checked_git(heads=head_of(folder))
    assert run(args("check"), files, git) == 0
    answer = json.loads(capsys.readouterr().out)
    assert answer["missing"] == ["docs/gone.md", "deferred_decisions.md"]
    assert str(folder / "change_request.md") in answer["read"]


def test_a_read_line_that_does_not_name_the_spec_still_holds_the_spec():
    tree, folder, _ = world("trail", review=make_review(SPEC, read=("change_request.md",)))
    plan = check_plan(FakeFiles(tree), checked_git(heads=head_of(folder)))
    assert plan.read == [folder / "spec-review.md", folder / "change_spec.md",
                         folder / "change_request.md"]
    tree, folder, _ = world("trail", review=make_review(SPEC, read=None))
    plan = check_plan(FakeFiles(tree), checked_git(heads=head_of(folder)))
    assert plan.read == [folder / "spec-review.md", folder / "change_spec.md"]


def test_findings_are_the_numbered_headings_outside_the_coverage_map():
    tree, folder, _ = world("trail", findings=[("Not carried", "one thing"),
                                                ("Contradicted", "another thing")])
    plan = check_plan(FakeFiles(tree), checked_git(heads=head_of(folder)))
    assert plan.findings == [fold.Finding(1, "one thing"), fold.Finding(2, "another thing")]


def test_the_findings_line_decides_nothing():
    two = [("Not carried", "a"), ("Not carried", "b")]
    tree, folder, _ = world("trail", review=make_review(SPEC, two, findings_line="1"))
    plan = check_plan(FakeFiles(tree), checked_git(heads=head_of(folder)))
    assert [finding.number for finding in plan.findings] == [1, 2]
    tree, folder, _ = world("trail", review=make_review(SPEC, (), findings_line="none"))
    assert check_plan(FakeFiles(tree), checked_git(heads=head_of(folder))).findings == []


def test_a_finding_heading_with_no_text_after_the_number_is_still_a_finding():
    review = make_review(SPEC, [("Not carried", "x")]).replace("### 1. x", "### 1.")
    tree, folder, _ = world("trail", review=review)
    plan = check_plan(FakeFiles(tree), checked_git(heads=head_of(folder)))
    assert plan.findings == [fold.Finding(1, "")]


def test_next_rule_is_one_above_the_highest_cp_number_in_the_record():
    tree, folder, _ = world("trail")
    heads = head_of(folder)
    assert check_plan(FakeFiles(tree), checked_git(heads=heads, numbers=[3, 41, 7])
                      ).next_rule == 42
    assert check_plan(FakeFiles(tree), checked_git(heads=heads, numbers=[])).next_rule == 1
    product = Path("/elsewhere/product")
    tree, folder, _ = world("trail", product=str(product), extra={product / "docs" / "x.md": "x\n"})
    git = checked_git(heads=head_of(folder), toplevels={product: product},
                      by_directory={ROOT: [5], product: [90]})
    assert check_plan(FakeFiles(tree), git).next_rule == 91
    assert {call.args[0] for call in git.rule_numbers.call_args_list} == {ROOT, product}


def test_check_refuses_the_checkout_on_main_naming_main(capsys):
    tree, folder, _ = world("trail")
    files = FakeFiles(tree)
    reason = refusal_of(args("check"), files, checked_git(branch="main"), capsys)
    assert "main checked out" in reason and KEY in reason
    assert files.writes == []


def test_check_refuses_a_detached_head(capsys):
    tree, _, _ = world("trail")
    reason = refusal_of(args("check"), FakeFiles(tree), checked_git(branch=""), capsys)
    assert "no branch checked out" in reason


def test_check_refuses_a_missing_review_a_missing_spec_and_both_naming_which(capsys):
    cases = {("spec-review.md",): "holds no spec-review.md",
             ("change_spec.md",): "holds no change_spec.md",
             ("spec-review.md", "change_spec.md"):
                 "holds neither spec-review.md nor change_spec.md"}
    for dropped, message in cases.items():
        tree, _, _ = world("trail", drop=dropped)
        assert message in refusal_of(args("check"), FakeFiles(tree), checked_git(), capsys)


def test_check_refuses_an_uncommitted_spec_an_uncommitted_review_and_any_other_untracked_folder_file_naming_the_file(capsys):
    tree, folder, _ = world("trail", extra={"notes.md": "n\n"})
    for name, expected in (("change_spec.md", "change_spec.md is not committed as it stands"),
                           ("spec-review.md", "spec-review.md is not committed as it stands"),
                           ("notes.md", "notes.md in the change folder is not committed")):
        git = checked_git(heads=head_of(folder), changes=[fold.Change("??", folder / name)])
        assert expected in refusal_of(args("check"), FakeFiles(tree), git, capsys)


def test_check_refuses_a_read_set_record_with_uncommitted_changes(capsys):
    adr = ROOT / ".claude" / "docs" / "adr" / "0001-x.md"
    card = ROOT / "system" / "projects" / PROJECT / "project.md"
    tree, folder, _ = world("trail", extra={adr: "adr\n"}, review=make_review(
        SPEC, read=("change_spec.md", "project.md", "docs/adr/0001-x.md")))
    for path, name in ((adr, "docs/adr/0001-x.md"), (card, "project.md")):
        git = checked_git(heads=head_of(folder), changes=[fold.Change(" M", path)])
        reason = refusal_of(args("check"), FakeFiles(tree), git, capsys)
        assert reason.startswith(f"{name}, which the review read, is not committed as it stands")


def test_check_refuses_a_card_with_no_product_path(capsys):
    tree, folder, repo = world("trail")
    tree[repo / "system" / "projects" / PROJECT / "project.md"] = "# card, no path\n"
    reason = refusal_of(args("check"), FakeFiles(tree), checked_git(heads=head_of(folder)), capsys)
    assert reason.startswith("project.md gives no usable Product path — ")
    tree.pop(repo / "system" / "projects" / PROJECT / "project.md")
    reason = refusal_of(args("check"), FakeFiles(tree), checked_git(heads=head_of(folder)), capsys)
    assert reason == f"project.md gives no usable Product path — the card is not in {repo}"


def test_check_refuses_a_review_of_another_text_with_both_digests(capsys):
    review = make_review(SPEC, digest="0123456789abcdef")
    tree, folder, _ = world("trail", review=review)
    reason = refusal_of(args("check"), FakeFiles(tree), checked_git(heads=head_of(folder)), capsys)
    assert reason.startswith("the review does not describe the spec — ")
    assert "0123456789abcdef" in reason and seed_route.document_digest(SPEC) in reason


def test_check_refuses_a_review_with_no_spec_digest_line(capsys):
    tree, folder, _ = world("trail", review=make_review(SPEC, digest=""))
    reason = refusal_of(args("check"), FakeFiles(tree), checked_git(heads=head_of(folder)), capsys)
    assert "carries no **Spec digest:** line" in reason
    assert seed_route.document_digest(SPEC) in reason


def test_check_leaves_the_file_port_with_no_write_even_on_a_refusal(capsys):
    tree, folder, _ = world("trail", review=make_review(SPEC, digest="0123456789abcdef"))
    files = FakeFiles(tree)
    assert run(args("check"), files, checked_git(heads=head_of(folder))) == 1
    assert files.writes == []
    tree, folder, _ = world("trail")
    files = FakeFiles(tree)
    assert run(args("check"), files, checked_git(heads=head_of(folder))) == 0
    assert "write_text" not in files.calls and files.writes == []
    assert "{" in capsys.readouterr().out


def test_check_prints_one_json_object_with_every_key(capsys):
    tree, folder, _ = world("trail", findings=[("Not carried", "one")])
    assert run(args("check"), FakeFiles(tree), checked_git(heads=head_of(folder), numbers=[9])) == 0
    out, err = capsys.readouterr()
    answer = json.loads(out)
    assert err == "" and out.count("\n") == 1
    assert answer == {
        "folder": str(folder), "repo": str(ROOT), "spec": str(folder / "change_spec.md"),
        "review": str(folder / "spec-review.md"),
        "read": [str(folder / name) for name in ("spec-review.md", "change_request.md",
                                                 "change_spec.md")]
                + [str(ROOT / "system" / "projects" / PROJECT / "project.md")],
        "missing": [], "findings": [{"number": 1, "heading": "one"}], "next_rule": 10,
        "found_digest": seed_route.document_digest(SPEC)}


@pytest.mark.parametrize("argv", [[], ["inspect", PROJECT, KEY], ["check", PROJECT],
                                  ["verify"], ["mark", PROJECT, KEY, "--root"],
                                  ["check", PROJECT, KEY, "--root", "relative/path"],
                                  ["check", PROJECT, KEY, "extra"]])
def test_a_usage_error_exits_sixty_four(argv, capsys):
    assert run(argv, FakeFiles({})) == 64
    out, err = capsys.readouterr()
    assert out == "" and err == USAGE


def test_main_reads_no_checkout_when_the_run_is_in_none(capsys):
    assert run(args("check"), FakeFiles({}), default_root=None) == 1
    assert capsys.readouterr().err == (
        "REFUSED: no checkout to read — run from inside one, or pass --root <checkout>\n")


def test_git_failing_is_a_refusal_naming_git(capsys):
    tree, folder, _ = world("trail")
    git = checked_git(heads=head_of(folder))
    git.branch.side_effect = fold.GitError("fatal: boom")
    assert refusal_of(args("check"), FakeFiles(tree), git, capsys) == (
        "git could not answer — fatal: boom")


def test_the_ports_the_tests_double_are_the_ports_the_program_has():
    assert {name for name in dir(fold.Git) if not name.startswith("_")} == GIT_PORT_METHODS
    assert {name for name in dir(fold.Files) if not name.startswith("_")} == FILE_PORT_METHODS


SPEC_PATH = PLACES["trail"][0] / "change_spec.md"
REVIEW_PATH = PLACES["trail"][0] / "spec-review.md"
CARD = ROOT / "system" / "projects" / PROJECT / "project.md"
TWO = [("Not carried", "first thing"), ("Contradicted", "second thing")]
EDITED = SPEC + "- **CP-8:** a new rule\n"
TWO_LINES = "1. first thing — fixed: CP-8\n2. second thing — stands: it is by design\n"


def mark_line(review):
    return f"{seed_route.FOLDED_LABEL} {seed_route.review_hash(review)}"


def folded_spec(review, body, rules=EDITED):
    """The spec as a finished fold leaves it on disk: edited, marked, and `## Review fold` last."""
    marked = seed_route.mark_folded(rules, review, found=SPEC)
    return marked if body is None else marked + "\n## Review fold\n\n" + body


def verify_world(findings=TWO, body=TWO_LINES, rules=EDITED, review=None):
    review = review if review is not None else make_review(SPEC, findings)
    tree, folder, _ = world("trail", spec=folded_spec(review, body, rules), review=review)
    return tree, folder, review


def failures_of(files, git, capsys):
    assert run(args("verify"), files, git) == 1
    out, err = capsys.readouterr()
    assert out == ""
    return err.splitlines()


def test_mark_writes_the_mark_folded_text_and_prints_the_mark_line(capsys):
    review = make_review(SPEC, TWO)
    tree, folder, _ = world("trail", spec=EDITED, review=review)
    files = FakeFiles(tree)
    assert run(args("mark"), files, checked_git(heads=head_of(folder))) == 0
    out, err = capsys.readouterr()
    assert files.tree[SPEC_PATH] == seed_route.mark_folded(EDITED, review, found=SPEC)
    assert out == mark_line(review) + "\n" and err == ""
    assert seed_route.document_folded(files.tree[SPEC_PATH], review)


def test_mark_run_twice_leaves_one_mark(capsys):
    review = make_review(SPEC, TWO)
    tree, folder, _ = world("trail", spec=EDITED, review=review)
    files, git = FakeFiles(tree), checked_git(heads=head_of(folder))
    assert run(args("mark"), files, git) == 0 and run(args("mark"), files, git) == 0
    lines = files.tree[SPEC_PATH].splitlines()
    assert [line for line in lines if line.startswith(seed_route.FOLDED_LABEL)] == [
        mark_line(review)]
    assert files.tree[SPEC_PATH] == seed_route.mark_folded(EDITED, review, found=SPEC)


def test_mark_writes_no_path_but_the_spec(capsys):
    tree, folder, _ = world("trail", spec=EDITED, review=make_review(SPEC, TWO))
    files = FakeFiles(tree)
    assert run(args("mark"), files, checked_git(heads=head_of(folder))) == 0
    assert files.writes == [SPEC_PATH]


def test_mark_refuses_a_review_whose_digest_is_not_the_head_specs_and_writes_nothing(capsys):
    tree, folder, _ = world("trail", spec=EDITED, review=make_review(SPEC, TWO))
    files = FakeFiles(tree)
    git = checked_git(heads=head_of(folder, spec="the spec the review never read\n"))
    reason = refusal_of(args("mark"), files, git, capsys)
    assert reason.startswith("the review does not describe the spec — ")
    assert files.writes == [] and files.tree[SPEC_PATH] == EDITED


def test_mark_refuses_an_uncommitted_review_and_writes_nothing(capsys):
    tree, folder, _ = world("trail", spec=EDITED, review=make_review(SPEC, TWO))
    files = FakeFiles(tree)
    git = checked_git(heads=head_of(folder), changes=[fold.Change(" M", REVIEW_PATH)])
    assert refusal_of(args("mark"), files, git, capsys).startswith(
        "spec-review.md is not committed as it stands")
    assert files.writes == []


def test_mark_refuses_on_main_with_no_branch_and_with_a_file_missing(capsys):
    for kind in ("main", "detached", "no review", "no spec", "none"):
        tree, folder, _ = world(
            "trail", spec=EDITED, review=make_review(SPEC, TWO),
            drop={"no review": ("spec-review.md",), "no spec": ("change_spec.md",),
                  "none": ("spec-review.md", "change_spec.md")}.get(kind, ()))
        files = FakeFiles(tree)
        git = checked_git(branch={"main": "main", "detached": ""}.get(kind, "work"),
                          heads=head_of(folder))
        refusal_of(args("mark"), files, git, capsys)
        assert files.writes == [], kind


def test_mark_refuses_a_spec_with_no_commit_and_writes_nothing(capsys):
    tree, _, _ = world("trail", spec=EDITED, review=make_review(SPEC, TWO))
    files = FakeFiles(tree)
    reason = refusal_of(args("mark"), files, checked_git(), capsys)
    assert reason.startswith("change_spec.md is not committed as it stands")
    assert files.writes == []


def test_verify_holds_for_a_marked_spec_with_a_fold_line_for_every_finding(capsys):
    tree, folder, _ = verify_world()
    git = checked_git(heads=head_of(folder), numbers=[7],
                      changes=[fold.Change(" M", SPEC_PATH)])
    assert run(args("verify"), FakeFiles(tree), git) == 0
    assert capsys.readouterr() == ("", "")


def test_verify_holds_for_a_review_with_no_finding_when_the_section_reads_none(capsys):
    tree, folder, _ = verify_world(findings=(), body="None.\n", rules=SPEC)
    assert run(args("verify"), FakeFiles(tree), checked_git(heads=head_of(folder))) == 0
    assert capsys.readouterr() == ("", "")


def test_verify_holds_for_a_new_rule_numbered_next_rule(capsys):
    tree, folder, _ = verify_world(rules=EDITED + "- **CP-9:** another new rule\n")
    git = checked_git(heads=head_of(folder), numbers=[7])
    assert run(args("verify"), FakeFiles(tree), git) == 0
    assert capsys.readouterr() == ("", "")


def test_verify_fails_with_the_fix_for_no_mark_a_mark_of_another_review_and_a_review_changed_by_one_character(
        capsys):
    review = make_review(SPEC, TWO)
    expected = ("change_spec.md is not marked folded against spec-review.md as it stands — "
                "run fold.py mark, and never write the mark by hand")
    other = make_review(SPEC, TWO, read=("change_spec.md",))
    for spec, on_disk in ((EDITED + "\n## Review fold\n\n" + TWO_LINES, review),
                          (folded_spec(other, TWO_LINES), review),
                          (folded_spec(review, TWO_LINES), review + "x")):
        tree, folder, _ = world("trail", spec=spec, review=on_disk)
        git = checked_git(heads=head_of(folder), numbers=[7])
        assert failures_of(FakeFiles(tree), git, capsys) == [expected]


def test_verify_fails_for_no_review_fold_heading_and_for_two_of_them(capsys):
    tree, folder, _ = verify_world(body=None)
    git = checked_git(heads=head_of(folder), numbers=[7])
    assert failures_of(FakeFiles(tree), git, capsys) == [
        "change_spec.md has no ## Review fold section — write it as the spec's last section, one "
        "line per finding in the review's order, or None. when the review lists no numbered "
        "finding"]
    review = make_review(SPEC, TWO)
    tree, folder, _ = world("trail", review=review, spec=folded_spec(
        review, TWO_LINES) + "\n## Review fold\n\n" + TWO_LINES)
    git = checked_git(heads=head_of(folder), numbers=[7])
    assert failures_of(FakeFiles(tree), git, capsys) == [
        "change_spec.md has 2 ## Review fold sections — keep one, as the spec's last section"]


def test_verify_fails_for_a_finding_missing_out_of_order_renamed_or_with_an_empty_reason(capsys):
    cases = {
        "1. first thing — fixed: CP-8\n": [
            '## Review fold has no line for finding 2, "second thing" — add 2. second thing — '
            'fixed: <the rules or sections changed>, or 2. second thing — stands: <why>, in the '
            "review's order"],
        "2. second thing — stands: why\n1. first thing — fixed: CP-8\n": [
            '## Review fold line 1 reads "2. second thing — stands: why", and finding 1 is '
            '"first thing" — write it as 1. first thing — fixed: <the rules or sections '
            'changed>, or as 1. first thing — stands: <why>',
            '## Review fold line 2 reads "1. first thing — fixed: CP-8", and finding 2 is '
            '"second thing" — write it as 2. second thing — fixed: <the rules or sections '
            'changed>, or as 2. second thing — stands: <why>'],
        "1. another name — fixed: CP-8\n2. second thing — stands: why\n": [
            '## Review fold line 1 reads "1. another name — fixed: CP-8", and finding 1 is '
            '"first thing" — write it as 1. first thing — fixed: <the rules or sections '
            'changed>, or as 1. first thing — stands: <why>'],
        "1. first thing — fixed: CP-8\n2. second thing — stands:   \n": [
            '## Review fold line 2 reads "2. second thing — stands:", and finding 2 is '
            '"second thing" — write it as 2. second thing — fixed: <the rules or sections '
            'changed>, or as 2. second thing — stands: <why>'],
        TWO_LINES + "3. a third — stands: why\n": [
            '## Review fold line 3 reads "3. a third — stands: why", and no finding of '
            "spec-review.md is left for it — take the line out"],
    }
    for body, expected in cases.items():
        tree, folder, _ = verify_world(body=body)
        git = checked_git(heads=head_of(folder), numbers=[7])
        assert failures_of(FakeFiles(tree), git, capsys) == expected


def test_verify_fails_for_none_written_over_findings_and_findings_written_for_none(capsys):
    tree, folder, _ = verify_world(body="None.\n")
    git = checked_git(heads=head_of(folder), numbers=[7])
    failures = failures_of(FakeFiles(tree), git, capsys)
    assert failures[0].startswith('## Review fold line 1 reads "None.", and finding 1 is')
    assert failures[1].startswith('## Review fold has no line for finding 2, "second thing"')
    none = ("spec-review.md lists no numbered finding, and ## Review fold holds a line other "
            "than None. — make None. the section's one line")
    tree, folder, _ = verify_world(findings=(), body="1. a thing — fixed: x\n", rules=SPEC)
    assert failures_of(FakeFiles(tree), checked_git(heads=head_of(folder)), capsys) == [none]


def test_verify_fails_for_a_new_rule_above_next_rule_plus_k_or_a_number_found_elsewhere_in_the_record(
        capsys):
    skipped = EDITED + "- **CP-11:** a rule that skips\n"
    tree, folder, _ = verify_world(rules=skipped)
    git = checked_git(heads=head_of(folder), numbers=[7])
    assert failures_of(FakeFiles(tree), git, capsys) == [
        "change_spec.md adds rule CP-11, and the fold's new rules take CP-9 and upward, in "
        "order — number it CP-9, and every line of the spec that cites it"]
    reused = SPEC + "- **CP-12:** a rule another spec carries\n"
    tree, folder, _ = verify_world(rules=reused)
    git = checked_git(heads=head_of(folder), numbers=[7, 12])
    assert failures_of(FakeFiles(tree), git, capsys) == [
        "change_spec.md adds rule CP-12, and CP-12 is already in use in the project's record — "
        "a number is never reused, so number it CP-13, and every line of the spec that cites it"]


def test_verify_asks_the_record_without_the_spec_for_the_numbers_found_elsewhere():
    tree, folder, _ = verify_world()
    git = checked_git(heads=head_of(folder), numbers=[7])
    fold.verify(ROOT, PROJECT, KEY, git=git, files=FakeFiles(tree), home=HOME)
    excluded = [call.args[2] for call in git.rule_numbers.call_args_list]
    assert [] in excluded and [SPEC_PATH] in excluded


def test_verify_fails_when_the_review_another_folder_file_or_a_read_set_record_changed(capsys):
    tree, folder, _ = verify_world()
    tree[folder / "notes.md"] = "n\n"
    cases = (
        (REVIEW_PATH, "spec-review.md has changed since its commit, and the fold never edits "
                      "the review — put it back as its commit holds it"),
        (folder / "notes.md", "notes.md in the change folder has changed — the fold edits "
                              "change_spec.md alone, so put notes.md back as its commit holds "
                              "it, or remove it if it has no commit"),
        (CARD, "project.md has changed since its commit, and the fold edits nothing it reads "
               "but change_spec.md — put it back as its commit holds it"))
    for path, expected in cases:
        git = checked_git(heads=head_of(folder), numbers=[7],
                          changes=[fold.Change(" M", SPEC_PATH), fold.Change(" M", path)])
        assert failures_of(FakeFiles(tree), git, capsys) == [expected]


def test_verify_refuses_no_folder_main_and_no_branch_with_a_refused_line(capsys):
    assert refusal_of(args("verify"), FakeFiles({}), checked_git(), capsys).startswith(
        "no change folder")
    tree, folder, _ = verify_world()
    for branch, words in (("main", "main checked out"), ("", "no branch checked out")):
        git = checked_git(branch=branch, heads=head_of(folder))
        assert words in refusal_of(args("verify"), FakeFiles(tree), git, capsys)


def test_check_and_verify_leave_the_file_port_with_no_write_refusals_included(capsys):
    tree, folder, _ = verify_world()
    for command, branch in (("check", "work"), ("check", "main"), ("verify", "work"),
                            ("verify", "main")):
        files = FakeFiles(tree)
        git = checked_git(branch=branch, heads=head_of(folder), numbers=[7])
        run(args(command), files, git)
        assert files.writes == [] and "write_text" not in files.calls
    tree, folder, _ = verify_world(body=None)
    files = FakeFiles(tree)
    assert run(args("verify"), files, checked_git(heads=head_of(folder))) == 1
    assert files.writes == []
    capsys.readouterr()


def test_the_programs_text_carries_no_review_folded_literal_and_uses_seed_routes_functions():
    text = Path(fold.__file__).read_text(encoding="utf-8")
    assert "Review folded" not in text
    assert "seed_route.mark_folded" in text and "seed_route.document_folded" in text


def test_the_skill_names_the_programs_commands_and_the_review_fold_labels_it_checks():
    text = (Path(fold.__file__).resolve().parents[1] / "SKILL.md").read_text(encoding="utf-8")
    lines = text.splitlines()
    for command in ("check", "mark", "verify"):
        assert any('locked_python.sh" ' in line and f'fold.py" {command} ' in line
                   for line in lines), command
    assert fold._SECTION in text
    assert fold._NONE_LINE in lines


def git_in(repo, *words):
    done = subprocess.run(
        ["git", "-C", str(repo), "-c", "user.name=t", "-c", "user.email=t@t",
         "-c", "commit.gpgsign=false", "-c", "core.hooksPath=/dev/null", *words],
        capture_output=True, text=True, check=True)
    return done.stdout


def test_the_whole_fold_runs_against_a_real_git_repository(tmp_path, capsys):
    repo = tmp_path / "repo"
    folder = repo / FOLDER_UNDER / "trail" / KEY
    folder.mkdir(parents=True)
    review = make_review(SPEC, [("Not carried", "one thing")])
    for path, text in ((folder / "change_request.md", "the request\n"),
                       (folder / "change_spec.md", SPEC),
                       (folder / "change_design.md", "a design the fold never reads\n"),
                       (folder / "spec-review.md", review),
                       (repo / "system" / "projects" / PROJECT / "project.md",
                        "# card\n\n**Product path:** .claude\n")):
        path.write_bytes(text.encode("utf-8"))
    git_in(repo, "init", "-q")
    git_in(repo, "symbolic-ref", "HEAD", "refs/heads/main")
    git_in(repo, "add", "-A")
    git_in(repo, "commit", "-q", "-m", "sealed")
    git_in(repo, "checkout", "-q", "-b", "work")
    base = ["--root", str(repo)]

    def command(name):
        code = fold.main([name, PROJECT, KEY, *base])
        out, err = capsys.readouterr()
        return code, out, err

    code, out, err = command("check")
    assert (code, err) == (0, "") and json.loads(out)["findings"] == [
        {"number": 1, "heading": "one thing"}]
    assert json.loads(out)["next_rule"] == 8
    spec = folder / "change_spec.md"
    spec.write_bytes((SPEC + "- **CP-8:** a new rule\n\n## Review fold\n\n"
                      "1. one thing — fixed: CP-8\n").encode("utf-8"))
    review_bytes = (folder / "spec-review.md").read_bytes()
    code, out, err = command("mark")
    assert (code, out, err) == (0, mark_line(review) + "\n", "")
    assert command("verify") == (0, "", "")
    git_in(repo, "add", str(spec))
    git_in(repo, "commit", "-q", "-m", "fold")
    assert git_in(repo, "diff", "--name-only", "HEAD~1", "HEAD").split() == [
        spec.relative_to(repo).as_posix()]
    assert (folder / "spec-review.md").read_bytes() == review_bytes
    assert seed_route.document_folded(spec.read_text(encoding="utf-8"), review)

    def status():
        return git_in(repo, "status", "--porcelain")

    git_in(repo, "checkout", "-q", "main")
    before = status()
    code, out, err = command("check")
    assert code == 1 and out == "" and "main checked out" in err and status() == before
    git_in(repo, "checkout", "-q", "work")
    (folder / "spec-review.md").write_bytes(
        make_review(SPEC, [("Not carried", "one thing")], digest="0123456789abcdef").encode())
    git_in(repo, "add", "-A")
    git_in(repo, "commit", "-q", "-m", "a review of another text")
    spec.write_bytes(SPEC.encode("utf-8"))
    git_in(repo, "add", "-A")
    git_in(repo, "commit", "-q", "-m", "spec as found")
    before = status()
    code, out, err = command("check")
    assert code == 1 and out == "" and "does not describe the spec" in err
    assert status() == before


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

    def test_write_text_then_read_text_round_trips_every_character(self, tmp_path):
        files = self.make(tmp_path, {"spec.md": b"old\n"})
        text = "a\r\nb é\nno final newline"
        files.write_text(tmp_path / "spec.md", text)
        assert files.read_text(tmp_path / "spec.md") == text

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
        return fold.Files()


class TestTheFakeFilesPortKeepsTheContract(FilesPortContract):
    def make(self, tmp_path, tree):
        def text(data):
            try:
                return data.decode("utf-8")
            except UnicodeDecodeError:
                return None
        return FakeFiles({tmp_path / name: text(data) for name, data in tree.items()})
