"""The vendor-neutrality check's `NeutralityCheck` — each operation is the old check's own rule.

The folders it scans, the project folders it reads, the lines it reports, and the two patterns it
takes names out with are `core/tools/check_vendor_neutrality.py`'s; none is written a second time.
"""

from __future__ import annotations

from pathlib import Path

import check_vendor_neutrality
from kensai.ports.neutrality_check import NeutralityCheck

__all__ = ["VendorNeutralityCheck"]


class VendorNeutralityCheck(NeutralityCheck):
    """The marker code's questions, answered by `check_vendor_neutrality`."""

    def scans(self, path: str) -> bool:
        return path.startswith(check_vendor_neutrality.ROOTS)

    def project_names(self, root: Path) -> set[str]:
        return check_vendor_neutrality._real_project_names(root)

    def reports(self, path: str, text: str, project_names: set[str]) -> bool:
        return bool(check_vendor_neutrality.scan_text(path, text, project_names))

    def without_names(self, text: str) -> str:
        for pattern in (check_vendor_neutrality.HOST_PATH, check_vendor_neutrality.JOURNEY_STEM):
            text = pattern.sub("", text)
        return text
