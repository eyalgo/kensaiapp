"""Sizing a touched path at the revision its run saw, over a fake git history."""
from dataclasses import dataclass, field
import json
from pathlib import Path
from unittest.mock import create_autospec

from kensai.domain.code_quality.model import Population
from kensai.domain.run_sizes.claude_log import RunActivity
from kensai.domain.run_sizes.launches import Launch
from kensai.domain.run_sizes.model import Access, NotSized
from kensai.domain.run_sizes.sizing import Roots, Sizer, counted_lines
from kensai.ports.git import Git, GitError, TreeEntry

CONFIG = json.dumps({
    "language_roots": {"Python": ["."]}, "exclusions": [],
    "production_patterns": ["*", "!**/test_*.py"],
    "test_patterns": ["**/test_*.py"], "tools_manifest": "tools.json"}).encode()
ROOTS = Roots(instance=Path("/inst"), pins=Path("/pins"))


def lines(count: int) -> bytes:
    return b"x\n" * count


@dataclass
class Commit:
    parents: tuple[str, ...]
    time: str
    subject: str
    files: dict[str, bytes] = field(default_factory=dict)


def history(commits: dict[str, Commit], branches: dict[str, str]):
    """A checked `Git` mock answering `log`, `rev_parse`, `tree_listing` and `blob_bytes`."""
    def reachable(tip):
        seen, todo = [], [tip]
        while todo:
            sha = todo.pop()
            if sha not in seen:
                seen.append(sha)
                todo.extend(commits[sha].parents)
        return seen

    def log(repo, revisions, *, format):
        first, _, second = revisions.partition("..")
        tip = branches.get(second or first, second or first)
        excluded = set(reachable(branches.get(first, first))) if second else set()
        order = sorted((sha for sha in reachable(tip) if sha not in excluded),
                       key=lambda sha: commits[sha].time, reverse=True)
        return [f"{sha}|{' '.join(commits[sha].parents)}|{commits[sha].time}|{commits[sha].subject}"
                for sha in order]

    def rev_parse(repo, name):
        if name in branches:
            return branches[name]
        raise GitError(128, f"unknown revision {name}")

    git = create_autospec(Git, spec_set=True, instance=True)
    git.log.side_effect = log
    git.rev_parse.side_effect = rev_parse
    git.tree_listing.side_effect = lambda repo, rev: {
        path: TreeEntry("100644", f"{rev}:{path}") for path in commits[rev].files}
    git.blob_bytes.side_effect = lambda repo, oid: commits[oid.split(":", 1)[0]].files[
        oid.split(":", 1)[1]]
    return git


def base_commits(**overrides):
    files = {"code-quality.json": CONFIG, "core/a.py": lines(10)}
    commits = {
        "m1": Commit((), "2026-12-09T09:00:00+00:00", "one", dict(files)),
        "m2": Commit(("m1",), "2026-12-09T09:30:00+00:00", "two", dict(files)),
        "b1": Commit(("m2",), "2026-12-09T10:00:00+00:00", "b1",
                     {**files, "core/a.py": lines(20), "core/b.py": lines(5)}),
        "b2": Commit(("b1",), "2026-12-09T11:00:00+00:00", "b2",
                     {**files, "core/a.py": lines(500), "core/b.py": lines(5)}),
    }
    commits.update(overrides)
    return commits


def launch(**changes):
    return Launch(run_id="r1", walk_id=None, project="p", key="k", skill="s", provider="claude",
                  model=None, product_path="/inst/.claude", session_id=None, log_path=None) \
        if not changes else Launch(**{**launch().__dict__, **changes})


def activity(read=(), changed=(), began="2026-12-09T10:30:00+00:00",
             ended="2026-12-09T12:00:00+00:00"):
    return RunActivity(tuple(read), tuple(changed), began, ended)


def size_one(git, path, **kwargs):
    sized = Sizer(git, ROOTS).size(activity(read=[path], **kwargs), launch())
    return sized.files[0] if sized.files else None


def test_counted_lines_follow_the_budget():
    assert [counted_lines(c) for c in (b"", b"a", b"a\n", b"a\n\nb", b"\n")] == [0, 1, 1, 3, 1]


def test_a_worktree_path_is_sized_on_the_change_line_at_the_start():
    git = history(base_commits(), {"main": "m2", "k": "b2"})
    size = size_one(git, "/inst/.worktrees/k/core/a.py")
    assert (size.lines, size.language, size.population, size.access) == (
        20, "Python", Population.PRODUCTION, Access.READ)


def test_a_merged_change_is_found_by_its_merge_commit():
    commits = base_commits(mg=Commit(("m2", "b2"), "2026-12-09T12:30:00+00:00", "merge: k → main"))
    git = history(commits, {"main": "mg"})
    assert size_one(git, "/inst/.worktrees/k/core/a.py").lines == 20


def test_a_merge_commit_carrying_the_change_title_is_found():
    """The seal writes `merge: <key> → main — <title>`, which is the subject real history holds."""
    subject = "merge: k → main — each run records the size of the files it touched"
    commits = base_commits(mg=Commit(("m2", "b2"), "2026-12-09T12:30:00+00:00", subject))
    git = history(commits, {"main": "mg"})
    assert size_one(git, "/inst/.worktrees/k/core/a.py").lines == 20


def test_another_changes_merge_commit_is_not_this_ones():
    """A change whose key begins with this one's, and an audit branch merged into it, are not it."""
    subjects = ("merge: k2 → main — another change", "merge: k__audit-x → k — audit findings")
    commits = base_commits(mg=Commit(("m2", "b2"), "2026-12-09T12:30:00+00:00", subjects[0]))
    git = history(commits, {"main": "mg"})
    assert size_one(git, "/inst/.worktrees/k/core/a.py").not_sized == NotSized.NO_REVISION


def test_a_run_before_the_first_change_commit_uses_the_base():
    git = history(base_commits(), {"main": "m2", "k": "b2"})
    assert size_one(git, "/inst/.worktrees/k/core/a.py", began="2026-12-09T09:45:00+00:00",
                    ended="2026-12-09T09:50:00+00:00").lines == 10


def test_a_file_created_by_the_run_is_sized_at_the_end():
    git = history(base_commits(), {"main": "m2", "k": "b2"})
    size = size_one(git, "/inst/.worktrees/k/core/b.py", began="2026-12-09T09:45:00+00:00")
    assert size.lines == 5


def test_a_deleted_file_is_not_in_the_revision():
    git = history(base_commits(), {"main": "m2", "k": "b2"})
    size = size_one(git, "/inst/.worktrees/k/core/gone.py")
    assert (size.lines, size.not_sized) == (None, NotSized.NOT_IN_REVISION)


def test_a_main_checkout_path_is_sized_on_main_first_parent():
    commits = base_commits(mg=Commit(("m2", "b2"), "2026-12-09T12:30:00+00:00", "merge: k → main"))
    git = history(commits, {"main": "mg"})
    assert size_one(git, "/inst/core/a.py").lines == 10


def test_a_path_through_a_pin_is_sized_on_main():
    git = history(base_commits(), {"main": "m2"})
    assert size_one(git, "/pins/20261209T000000Z-abc/core/a.py").lines == 10


def test_a_path_outside_the_repositories_is_not_sized():
    git = history(base_commits(), {"main": "m2"})
    size = size_one(git, "/elsewhere/tool.py")
    assert (size.path, size.not_sized, size.lines) == ("/elsewhere/tool.py", NotSized.OUTSIDE, None)


def test_no_configuration_leaves_files_unsized():
    commits = {name: Commit(c.parents, c.time, c.subject, {"core/a.py": lines(3)})
               for name, c in base_commits().items()}
    git = history(commits, {"main": "m2"})
    assert size_one(git, "/inst/core/a.py").not_sized is NotSized.NO_CONFIG


def test_no_line_found_is_revision_not_found():
    git = history(base_commits(), {"main": "m2"})
    size = size_one(git, "/inst/.worktrees/other/core/a.py")
    assert size.not_sized is NotSized.NO_REVISION
    no_start = Sizer(git, ROOTS).size(activity(read=["/inst/core/a.py"], began=None), launch())
    assert no_start.files[0].not_sized is NotSized.NO_REVISION


def test_markdown_is_counted_as_uncounted_not_listed():
    git = history(base_commits(), {"main": "m2"})
    sized = Sizer(git, ROOTS).size(
        activity(read=["/inst/README.md", "/inst/core/a.py"], changed=["/inst/notes.md"]), launch())
    assert [f.path for f in sized.files] == ["core/a.py"]
    assert (sized.uncounted_read, sized.uncounted_changed) == (1, 1)


def test_production_and_test_are_kept_apart():
    files = {"code-quality.json": CONFIG, "core/a.py": lines(2), "core/test_a.py": lines(3)}
    git = history({"m1": Commit((), "2026-12-09T09:00:00+00:00", "one", files)}, {"main": "m1"})
    sized = Sizer(git, ROOTS).size(activity(read=["/inst/core/a.py", "/inst/core/test_a.py"]),
                                   launch())
    assert [(f.path, f.population) for f in sized.files] == [
        ("core/a.py", Population.PRODUCTION), ("core/test_a.py", Population.TEST)]


def test_main_is_listed_once_per_repository():
    git = history(base_commits(), {"main": "m2"})
    sizer = Sizer(git, ROOTS)
    sizer.size(activity(read=["/inst/core/a.py"]), launch())
    sizer.size(activity(read=["/inst/core/a.py"]), launch(key="other"))
    assert [c.args[1] for c in git.log.call_args_list].count("main") == 1


def config(**fields) -> bytes:
    """A `code-quality.json` document: the suite's own, with the named fields replaced."""
    return json.dumps({**json.loads(CONFIG), **fields}).encode()


def test_an_excluded_path_is_uncounted_not_listed():
    """CP-2504: a file the configuration excludes is not sized, and the record counts it."""
    files = {"code-quality.json": config(exclusions=["vendor/**"]), "core/a.py": lines(2),
             "vendor/x.py": lines(9), "vendor/y.py": lines(9)}
    git = history({"m1": Commit((), "2026-12-09T09:00:00+00:00", "one", files)}, {"main": "m1"})
    sized = Sizer(git, ROOTS).size(
        activity(read=["/inst/vendor/x.py", "/inst/core/a.py"], changed=["/inst/vendor/y.py"]),
        launch())
    assert [f.path for f in sized.files] == ["core/a.py"]
    assert (sized.uncounted_read, sized.uncounted_changed) == (1, 1)


def test_a_product_with_its_own_configuration_classifies_its_files_by_it():
    """Task 6, as `quality_step.py` reads it: a product's own `code-quality.json` classifies the
    product's files, by their paths inside the product, and a file outside the product is still
    classified by the repository's."""
    product_config = config(production_patterns=["*", "!tests/**"], test_patterns=["tests/**"])
    files = {"code-quality.json": CONFIG, "prod/code-quality.json": product_config,
             "prod/tests/a.py": lines(3), "tests/c.py": lines(4)}
    git = history({"m1": Commit((), "2026-12-09T09:00:00+00:00", "one", files)}, {"main": "m1"})
    sized = Sizer(git, ROOTS).size(activity(read=["/inst/prod/tests/a.py", "/inst/tests/c.py"]),
                                   launch(product_path="/inst/prod"))
    assert [(f.path, f.population, f.lines) for f in sized.files] == [
        ("prod/tests/a.py", Population.TEST, 3), ("tests/c.py", Population.PRODUCTION, 4)]


def test_a_product_worktree_outside_the_instance_is_sized_on_its_change_line():
    """Task 6: a path under the product's own `.worktrees/<key>/` is that repository's change
    line."""
    git = history(base_commits(), {"main": "m2", "k": "b2"})
    sized = Sizer(git, ROOTS).size(activity(read=["/ext/prod/.worktrees/k/core/a.py"]),
                                   launch(product_path="/ext/prod"))
    assert [(f.path, f.lines) for f in sized.files] == [("core/a.py", 20)]
    assert {c.args[0] for c in git.rev_parse.call_args_list} == {Path("/ext/prod")}


def test_times_in_different_offsets_are_compared_as_instants():
    """CP-2502: "when the run began" is an instant. A Claude log writes UTC with `Z`, and git
    writes the committer's own offset, so the two are compared as times, never as text."""
    commits = base_commits(
        b1=Commit(("m2",), "2026-12-09T11:00:00+01:00", "b1",
                  {"code-quality.json": CONFIG, "core/a.py": lines(20)}),
        b2=Commit(("b1",), "2026-12-09T12:00:00+01:00", "b2",
                  {"code-quality.json": CONFIG, "core/a.py": lines(500)}))
    git = history(commits, {"main": "m2", "k": "b2"})
    size = size_one(git, "/inst/.worktrees/k/core/a.py", began="2026-12-09T10:30:00.000Z")
    assert size.lines == 20


def test_a_path_the_configuration_cannot_classify_is_listed_unsized_never_zero():
    """CP-2503: a file that cannot be sized is listed with a reason and never as `0`. A path both
    pattern lists match has no population the configuration gives it."""
    files = {"code-quality.json": config(production_patterns=["*"], test_patterns=["tests/**"]),
             "tests/a.py": lines(7)}
    git = history({"m1": Commit((), "2026-12-09T09:00:00+00:00", "one", files)}, {"main": "m1"})
    size = size_one(git, "/inst/tests/a.py")
    assert (size.path, size.lines, size.not_sized) == ("tests/a.py", None, NotSized.NO_CONFIG)
