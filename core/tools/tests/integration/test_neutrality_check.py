"""Layer-2 tests of `VendorNeutralityCheck`, over the real vendor-neutrality check."""

from __future__ import annotations

import pytest

from kensai.adapters.neutrality_check import VendorNeutralityCheck
from kensai.ports.neutrality_check import NeutralityCheck

DATED_NAME = "2026-12-17_some-change"


def test_the_adapter_is_a_neutrality_check_port():
    assert isinstance(VendorNeutralityCheck(), NeutralityCheck)


@pytest.mark.parametrize("path", ["core/tools/x.py", ".claude/hooks/x.py", "skills/cdo/x.md"])
def test_scans_is_true_for_a_path_in_each_scanned_folder(path):
    assert VendorNeutralityCheck().scans(path) is True


@pytest.mark.parametrize(
    "path", ["docs/x.md", "system/projects/x.md", "products/demo/x.py", "x.py"]
)
def test_scans_is_false_for_a_path_outside_the_scanned_folders(path):
    assert VendorNeutralityCheck().scans(path) is False


def test_project_names_lists_the_project_folders_of_a_real_tree(tmp_path):
    projects = tmp_path / "system" / "projects"
    (projects / "alpha").mkdir(parents=True)
    (projects / "beta").mkdir()
    (projects / ".hidden").mkdir()
    (projects / "loose.txt").write_text("a file, not a project\n")

    assert VendorNeutralityCheck().project_names(tmp_path) == {"alpha", "beta"}


def test_project_names_is_empty_where_there_is_no_system_projects_folder(tmp_path):
    assert VendorNeutralityCheck().project_names(tmp_path) == set()


def test_reports_a_dated_change_name():
    check = VendorNeutralityCheck()

    assert check.reports("core/x.md", f"built by {DATED_NAME}", set()) is True
    assert check.reports("core/x.md", "built by hand", set()) is False


def test_reports_a_path_into_a_project_that_is_there_and_not_one_into_a_project_that_is_not():
    check = VendorNeutralityCheck()
    text = "see system/projects/alpha/journey"

    assert check.reports("core/x.md", text, {"alpha"}) is True
    assert check.reports("core/x.md", text, {"beta"}) is False


def test_without_names_takes_out_a_path_into_a_project_and_a_dated_name():
    text = f"see system/projects/alpha/journey and {DATED_NAME} here"

    assert VendorNeutralityCheck().without_names(text) == "see /journey and  here"


def test_without_names_is_wider_than_what_reports_finds():
    text = "see system/projects/alpha/journey"

    assert VendorNeutralityCheck().reports("core/x.md", text, set()) is False
    assert VendorNeutralityCheck().without_names(text) == "see /journey"
