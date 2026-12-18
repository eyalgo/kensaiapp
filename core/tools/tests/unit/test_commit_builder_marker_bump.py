"""Layer-1 tests of `marker_bump`: the bump arithmetic has no collaborator.

The file's name carries its subject's folder because pytest allows one file named
`test_marker_bump.py` in a run, and the integration one has it.
"""

from __future__ import annotations

from pathlib import Path
from unittest.mock import create_autospec

import pytest

from kensai.domain.commit_builder.marker_bump import apply_bumps, _bumped
from kensai.ports.git import Git
from kensai.ports.marker_files import MarkerFiles
from kensai.ports.neutrality_check import NeutralityCheck
from kensai.ports.process_runner import Completed


@pytest.mark.parametrize(
    "current,level,expected",
    [
        ("1.42.0", "patch", "1.42.1"),
        ("1.42.0", "minor", "1.43.0"),
        ("1.42.0", "major", "2.0.0"),
        ("4.1.9", "minor", "4.2.0"),
    ],
)
def test_bump_levels(current, level, expected):
    assert _bumped(current, level) == expected


def test_apply_bumps_returns_the_run_git_gave_a_refused_one_included_and_stages_every_named_path():
    """Git's refusal is handed back, not raised: the caller shows it and undoes the bump (I-11)."""
    git = create_autospec(Git, spec_set=True, instance=True)
    git.repo_prefix.return_value = ""
    refused = Completed(exit_code=1, stdout="", stderr="the path is ignored")
    git.stage_additions.return_value = refused
    files = create_autospec(MarkerFiles, spec_set=True, instance=True)
    files.read_text.return_value = '__version__ = "1.0.0"\n'
    neutrality = create_autospec(NeutralityCheck, spec_set=True, instance=True)
    neutrality.scans.return_value = False

    returned = apply_bumps(
        "repo", ["core/a.py=patch", "core/b.py=minor"], "a change",
        git=git, files=files, neutrality=neutrality,
    )

    assert returned is refused
    git.stage_additions.assert_called_once_with(Path("repo"), ["core/a.py", "core/b.py"])
    written = {call.args[0]: call.args[1] for call in files.write_text.call_args_list}
    assert written == {
        Path("repo/core/a.py"): '__version__ = "1.0.1"\n',
        Path("repo/core/b.py"): '__version__ = "1.1.0"\n',
    }
