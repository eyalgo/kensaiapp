#!/usr/bin/env python3
"""The bookkeeping of a dependency-security run, as seven subcommands.

WHY THIS EXISTS: the Senior Engineer's security review and dependency repair kept the exception
record, the lapse dates and the upkeep register by hand, and a hand-written entry is how a
`window` key got into a record that was measured to hold none. This tool computes and records;
it decides nothing. It names no provider, model or agent, and behaves the same under every one.

Everything the domain reaches the machine through arrives handed in: `Files`, `Advisories` and
`Clock` are plain classes whose bodies are the real adapters, and `build_bookkeeping()` is the
one place they are built.
"""

from __future__ import annotations

import sys
from pathlib import Path

# The script runs by its path, which puts only its own folder on the import path under `-I`
# and leaves it off there. The folder that holds `kensai` is put first from the file's own
# place, so the repository's core and a pinned copy of it each import their own.
_TOOLS_ROOT = str(Path(__file__).resolve().parent)
if _TOOLS_ROOT not in sys.path:
    sys.path.insert(0, _TOOLS_ROOT)

# Callers import every name bound below from this module, so each stays bound here although the
# script itself reads only `main`.
from kensai.adapters.security_bookkeeping import Advisories, Clock, Files  # noqa: E402,F401
from kensai.domain.bookkeeping_jobs import Bookkeeping  # noqa: E402,F401
from kensai.domain.bookkeeping_shared import NORMALISED_KEYS, BookkeepingRefusal  # noqa: E402,F401
from kensai.domain.uv_audit_reading import parse_audit  # noqa: E402,F401
from kensai.entrypoints.security_bookkeeping import (  # noqa: E402,F401
    SUBCOMMANDS,
    TOOL_DESCRIPTION,
    build_bookkeeping,
    main,
    run,
)
from kensai.ports.security_bookkeeping import AdvisoryDataError, FileAccessError  # noqa: E402,F401

__version__ = "1.2.0"


if __name__ == "__main__":
    sys.exit(main())
