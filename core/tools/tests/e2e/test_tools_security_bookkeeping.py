"""Layer 5: `security_bookkeeping.py` started as a script in a process of its own.
"""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

TOOLS_ROOT = Path(__file__).resolve().parents[2]


def test_the_tool_runs_as_a_script(tmp_path):
    report = tmp_path / "report.md"
    report.write_text("# Security report\n\nSecurity: fixed\n", encoding="utf-8")
    script = TOOLS_ROOT / "security_bookkeeping.py"
    finished = subprocess.run(
        [sys.executable, "-I", str(script), "check-verdict", "--report", str(report)],
        capture_output=True, text=True, check=False,
    )
    assert (finished.returncode, finished.stdout, finished.stderr) == (0, "Security: fixed\n", "")
