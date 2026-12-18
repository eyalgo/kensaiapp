"""Layer-1 tests of the merge and advance refusal texts that need a git no repository gives.

A commit that `rev-parse` resolves and `log` cannot show needs damaged objects, so the fallback is
reached here through a checked mock of the `Git` port whose `one_line_log` raises.
"""

from __future__ import annotations

from unittest.mock import create_autospec

import pytest

from kensai.domain.commit_builder.merge_text import (
    advance_foreign_merge_refusal,
    foreign_merge_refusal,
)
from kensai.ports.git import Git, GitError

FULL_ID = "0123456789abcdef0123456789abcdef01234567"


@pytest.mark.parametrize(
    "refusal",
    [
        lambda git: foreign_merge_refusal("/r", "feature", FULL_ID, git=git),
        lambda git: advance_foreign_merge_refusal("/r", "main", FULL_ID, git=git),
    ],
    ids=["merge", "advance"],
)
def test_both_foreign_merge_refusals_name_the_full_id_when_one_line_log_raises(refusal):
    git = create_autospec(Git, spec_set=True, instance=True)
    git.one_line_log.side_effect = GitError(128, "fatal: bad object")

    assert f"  MERGE_HEAD is {FULL_ID}" in refusal(git).splitlines()
