"""The reasoning-effort levels the commit builder admits."""

from __future__ import annotations

# The levels `--reasoning-effort` admits on `commit`, `merge` and `advance`, in the order
# `commit_format.md` § `Reasoning-Effort:` trailer names them. Stated here rather than imported
# from `agent_run.Effort`, which holds the same five: importing it would make the commit builder
# depend on the run launcher. `test_commit_builder_trailers.py` holds the two together instead,
# and `test_commit_builder_effort_levels.py` holds this tuple to the doctrine's own Shape line.
REASONING_EFFORT_LEVELS = ("low", "medium", "high", "xhigh", "max")
