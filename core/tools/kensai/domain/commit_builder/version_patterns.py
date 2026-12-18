"""version_patterns.py — the four line forms a version is written in, each stated once.

The trailers read two of them and the marker code reads all four. How a reader splits a file into
lines is its own and is not shared: the trailers split one way and the marker code another, and a
form feed or a Unicode line separator inside a line moves a line number in one and not the other.
"""

from __future__ import annotations

import re

__all__ = ["FRONTMATTER_VERSION", "PYTHON_VERSION", "SHELL_VERSION", "WORKFLOW_VERSION"]

# Matches the `  version: "X.Y.Z"` line inside a `---` frontmatter block — a SKILL.md's (for
# `Skill-Version:`) or a doctrine file's (for `--bump`) block — a plain line scan, stdlib only, no
# YAML dependency. Both the trailer and the bump read this one pattern.
FRONTMATTER_VERSION = re.compile(r'^\s*version:\s*"([^"]+)"\s*$')

# A saved Workflow script's marker: a `// Version: x.y.z` comment, which `versioning.md` requires
# to sit BELOW the `meta` block. Anchored to a whole line so a mention inside prose or a string
# cannot match.
WORKFLOW_VERSION = re.compile(r"^\s*//\s*Version:\s*(\d+\.\d+\.\d+)\s*$")

# Two more of the marker forms `versioning.md` § Where the test lands names. Both are anchored at
# column 0, which is where every one of them sits on disk: an indented lookalike is a mention, not
# a marker. The shell form alone allows trailing text, because 20 of the 22 files carrying it write
# `# Version: x.y.z — what that version changed`.
PYTHON_VERSION = re.compile(r'^__version__ = "(\d+\.\d+\.\d+)"\s*$')
SHELL_VERSION = re.compile(r"^# Version: (\d+\.\d+\.\d+)(?:\s|$)")
