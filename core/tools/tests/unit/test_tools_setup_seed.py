"""What the commit the setup-seed re-check makes says of the boxes it set.

The name carries the folder because `test_setup_seed.py` is taken, and `change_spec.md` CP-2662
keeps new cases out of that file. The body is read off the commit the orchestrator asks its
repository for, through the fakes it is handed.
"""

from __future__ import annotations

import re
from unittest.mock import create_autospec

import chain
import setup_seed
from setup_seed_test_support import FakeSeedFiles, FakeSeedRepository

_INSTANCE = "/instance"
_RELATIVE = "system/projects/demo/journey/nemawashi/2026-11-17_define-the-product.md"
_OPEN = "# seed\n\n## Stations\n\n- [ ] 1. **product-prd** — text\n"


def _committed_body() -> str:
    files = FakeSeedFiles({f"{_INSTANCE}/{_RELATIVE}": _OPEN})
    repository = FakeSeedRepository(files, {_RELATIVE: _OPEN})
    notifier = create_autospec(chain.Notifier, spec_set=True, instance=True)
    setup_seed.SetupSeed(files=files, repository=repository, notifier=notifier).recheck(
        instance_root=_INSTANCE, project="demo", core_dir="/core", headline="chain · demo",
        settled={"product-prd": True})
    (commit,) = repository.commits
    return commit["body"]


def test_the_body_claims_nothing_of_every_box_of_the_seed():
    sentences = re.split(r"(?<=\.) ", _committed_body())

    assert not [s for s in sentences
                if re.search(r"\b(each|every|all)\b", s, re.IGNORECASE) and "box" in s]
    assert "was set from what is on disk" not in _committed_body()


def test_the_body_names_the_project_the_seed_and_why_the_design_run_line_is_ticked():
    body = _committed_body()

    assert "project demo" in body and _RELATIVE in body
    assert ("the design run line is written [x], because the setup does not wait on the design "
            "run") in body
