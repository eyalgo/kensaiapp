"""Layer 5 — the seal's removal of the audit worktrees a change joined, run through `seal_audits.py`.

WHY THIS FILE EXISTS: these tests sat in `test_tobiishi_seal_delivery.py`, a file over its test file
budget, which the rename of the commit builder had to touch. The four tests moved here with every
assertion unchanged, and with the two helpers only they use. `remove_audits`, which tests that stayed
also use, stays in `test_tobiishi_seal_delivery.py`, and this file imports it from there.
"""
from __future__ import annotations

import json
import shutil

import pytest

from test_deliver_change import KEY, Scenario, git
from test_tobiishi_seal_delivery import remove_audits


def audit_fixture(tmp_path, nested):
    scenario = Scenario(tmp_path)
    repo = scenario.repos["instance"]
    parent = repo / ".worktrees" / "outer branch" if nested else tmp_path
    audits = []
    for name in ["design", "implementation", "untouched"]:
        branch = KEY + "__audit-" + name
        path = parent / (name + " audit ; literal")
        git(repo, "worktree", "add", "-qb", branch, str(path), "main")
        audits.append((branch, path))
    return repo, audits


def run_audit_cleanup(tmp_path, repo, branches):
    """Run the tool's removal on a join report and a proved outcome, as the seal's Step 4 does."""
    report, outcome = tmp_path / "audit-join.json", tmp_path / "delivery-outcome.json"
    report.write_text(json.dumps({"key": KEY, "joined": branches}))
    outcome.write_text(json.dumps({"status": "ok", "audit_cleanup_eligible": True, "key": KEY}))
    return remove_audits(repo, report, outcome, cwd=tmp_path)


@pytest.mark.parametrize("nested", [False, True])
def test_audit_cleanup_removes_only_explicit_joined_registered_paths(tmp_path, nested):
    repo, audits = audit_fixture(tmp_path, nested)
    before = git(repo, "rev-parse", "main").stdout
    result = run_audit_cleanup(tmp_path, repo, [branch for branch, _ in audits[:2]])
    assert result.returncode == 0, result.stderr
    for branch, path in audits[:2]:
        assert not path.exists()
        assert str(path) not in git(repo, "worktree", "list", "--porcelain").stdout
        assert git(repo, "show-ref", "--verify", "--quiet", "refs/heads/" + branch,
                   check=False).returncode == 1
    assert audits[2][1].is_dir()
    assert git(repo, "show-ref", "--verify", "refs/heads/" + audits[2][0]).returncode == 0
    assert git(repo, "rev-parse", "main").stdout == before


@pytest.mark.parametrize("fault", ["missing", "mismatch", "dirty", "unmerged", "locked",
                                   "foreign", "duplicate"])
def test_audit_cleanup_rejects_entire_invalid_set_before_mutation(tmp_path, fault):
    repo, audits = audit_fixture(tmp_path, True)
    branch, path = audits[1]
    branches = [audits[0][0], branch]
    if fault == "missing":
        git(repo, "worktree", "remove", str(path))
    elif fault == "mismatch":
        git(path, "switch", "--detach")
    elif fault == "dirty":
        (path / "retained").write_text("uncommitted")
    elif fault == "unmerged":
        (path / "new").write_text("unmerged")
        git(path, "add", "new")
        git(path, "commit", "-qm", "unmerged audit")
    elif fault == "locked":
        git(repo, "worktree", "lock", str(path))
    elif fault == "foreign":
        branches[1] = "unrelated"
    else:
        branches.append(branch)
    before = (git(repo, "show-ref").stdout, git(repo, "worktree", "list", "--porcelain").stdout)
    result = run_audit_cleanup(tmp_path, repo, branches)
    assert result.returncode == 1
    assert "teardown-failed" in result.stderr
    assert audits[0][1].is_dir()
    assert (git(repo, "show-ref").stdout,
            git(repo, "worktree", "list", "--porcelain").stdout) == before


def test_audit_cleanup_empty_joined_set_leaves_all_worktrees(tmp_path):
    repo, audits = audit_fixture(tmp_path, True)
    result = run_audit_cleanup(tmp_path, repo, [])
    assert result.returncode == 0, result.stderr
    assert all(path.is_dir() for _, path in audits)


@pytest.mark.parametrize("fault", ["target-branch", "missing-directory", "wrong-audit-branch"])
def test_audit_cleanup_preserves_all_state_when_registered_identity_is_unusable(tmp_path, fault):
    repo, audits = audit_fixture(tmp_path, True)
    branch, path = audits[1]
    if fault == "target-branch":
        git(repo, "switch", "-c", "other-target")
    elif fault == "missing-directory":
        shutil.rmtree(path)
    else:
        git(path, "switch", "-c", "other-audit")
    before = (git(repo, "show-ref").stdout,
              git(repo, "worktree", "list", "--porcelain", "-z").stdout,
              git(repo, "rev-parse", "HEAD").stdout)
    result = run_audit_cleanup(tmp_path, repo, [audits[0][0], branch])
    assert result.returncode == 1
    assert "error: teardown-failed" in result.stderr
    assert audits[0][1].is_dir()
    assert audits[2][1].is_dir()
    assert path.exists() is (fault != "missing-directory")
    assert (git(repo, "show-ref").stdout,
            git(repo, "worktree", "list", "--porcelain", "-z").stdout,
            git(repo, "rev-parse", "HEAD").stdout) == before
