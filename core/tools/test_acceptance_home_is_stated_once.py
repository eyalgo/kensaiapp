"""Layer 6 — the acceptance records' home is written in one Markdown document under `core/`.

The home's place is stated once, in `core/tools/acceptance_records.md`; every other document under
`core/` that refers to the home names that document and writes no path of it. Code and tests are not
documents, so this test reaches the home through the code's own `ACCEPTANCE_HOME` and is no second
place. It walks the tree, so a document added later is held to the rule the day it lands.
"""

from __future__ import annotations

from pathlib import Path

from kensai.domain.acceptance_record import ACCEPTANCE_HOME

CORE = Path(__file__).resolve().parents[1]
STATING = "tools/acceptance_records.md"


def test_one_markdown_document_under_core_writes_the_records_home():
    writing = sorted(
        path.relative_to(CORE).as_posix()
        for path in CORE.rglob("*.md")
        if ACCEPTANCE_HOME in path.read_text(encoding="utf-8", errors="replace")
    )

    assert writing == [STATING]
