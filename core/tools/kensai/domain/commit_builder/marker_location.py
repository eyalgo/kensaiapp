"""marker_location.py — where a file's live version marker is, in any of the five forms.

`versioning.md` § Bump semantics binds every versioned artifact to one rule — "A branch never edits
a version marker", the landing commit sets the number — and § Where the test lands gives five forms
for it, whose digits are "one set whatever the marker's form" (§ Bump semantics again).

**Read every form in that table, and add one to `MARKER_FORMS` when the table gains one.** A form
this module cannot read is a rule that reaches none of the files carrying it — while only
frontmatter was read, that was every executable in the instance: 23 Python files, 22 shell headers,
4 workflows, each either bumped on a branch against the rule or never bumped at all. Do not answer
a form this module cannot read by exempting it in doctrine instead; the digits are one set, and an
exemption makes the rule mean less than it says.

**A file with a frontmatter block is a frontmatter file, full stop.** The block is checked first and
is anchored at line 1, so a doctrine page *documenting* the `__version__` form cannot have its own
marker lost to the example in its body. Where the block exists but carries no `version:` line, the
answer is None rather than whatever a whole-file scan would turn up next.

The other three line forms are mutually exclusive by syntax and are scanned in one pass, first
whole-line match winning. For the shell form that choice is the convention itself: a header carries
its versions newest-first, so the topmost entry is the live one (the same rule
`core/launchers/tests/e2e/test_cold_read_support.py`'s `_header_version` reads by).

**A file that is not decodable UTF-8 is unreadable, so None.** None of `MARKER_FORMS` can live in
bytes that are not text, and every caller that walks a branch's diff meets whatever the branch
touched — a PNG, an `.icns`, a latin-1 fixture.

Lines are split at `\\n` alone, never with `splitlines()`: a form feed or a Unicode line separator
inside a line would start a new line and move the line number a report names.
"""

from __future__ import annotations

import json
import re
from collections.abc import Callable
from pathlib import Path

from kensai.domain.commit_builder.version_patterns import (
    FRONTMATTER_VERSION,
    PYTHON_VERSION,
    SHELL_VERSION,
    WORKFLOW_VERSION,
)

__all__ = ["MARKER_FORMS"]

MARKER_FORMS = ("frontmatter", "python", "workflow", "shell", "plugin")

# A Claude Code plugin's marker: the manifest's own top-level `"version"`,
# read only in a file named `plugin.json` — any other JSON file's `"version"`
# is that format's business, not a marker `versioning.md` names.
_PLUGIN_MANIFEST_NAME = "plugin.json"
_SEMVER = re.compile(r"\d+\.\d+\.\d+")


def plugin_version_span(text: str) -> tuple[int, int] | None:
    """The character span of a plugin manifest's top-level `"version"` value,
    its quotes excluded, or None when the manifest carries none.

    **Found by walking the manifest's own nesting, not by matching a line.**
    A `"version"` inside another key (a dependency's) can hold the very value
    the top level holds, so neither a line pattern nor a value match can tell
    the two apart; only the depth can. Layout is free: one line or many, any
    spacing around the colon. A manifest that does not parse, is not an
    object, or whose top-level `"version"` is absent or not X.Y.Z, carries
    none."""
    try:
        manifest = json.loads(text)
    except ValueError:
        return None
    if not isinstance(manifest, dict):
        return None
    version = manifest.get("version")
    if not isinstance(version, str) or not _SEMVER.fullmatch(version):
        return None
    decoder = json.JSONDecoder()
    depth = 0
    index = 0
    while index < len(text):
        char = text[index]
        if char in "{[":
            depth += 1
        elif char in "}]":
            depth -= 1
        elif char == '"':
            key, after = decoder.raw_decode(text, index)
            if depth == 1 and key == "version":
                colon = after
                while text[colon].isspace():
                    colon += 1
                if text[colon] == ":":
                    start = colon + 1
                    while text[start].isspace():
                        start += 1
                    value, end = decoder.raw_decode(text, start)
                    if value == version:
                        return start + 1, end - 1
            index = after
            continue
        index += 1
    return None


def _locate_plugin_marker(text: str) -> tuple[str, int, str] | None:
    """A plugin manifest's marker: the line holding its top-level `"version"`
    value, found by `plugin_version_span`."""
    span = plugin_version_span(text)
    if span is None:
        return None
    start, end = span
    return "plugin", text.count("\n", 0, start), text[start:end]


def locate_marker(
    path: Path, *, read_marker_text: Callable[[Path], str],
) -> tuple[str, int, str] | None:
    """`(form, line index, semver)` of a file's live version marker, or None
    when it carries none — an absent file, an unreadable one, and one with no
    marker are all "unresolvable", exactly as `frontmatter_version` in
    `core/tools/kensai/domain/commit_builder/version_source.py` treats them.

    The module docstring holds the rules: a frontmatter block decides alone,
    the other three line forms are scanned in one pass, and bytes that are not
    UTF-8 are None. **A file named `plugin.json` is a plugin manifest, read for
    its top-level `"version"` alone** (`_locate_plugin_marker`)."""
    try:
        lines = read_marker_text(path).split("\n")
    except (OSError, UnicodeDecodeError):
        return None
    if path.name == _PLUGIN_MANIFEST_NAME:
        return _locate_plugin_marker("\n".join(lines))
    if lines and lines[0].strip() == "---":
        try:
            frontmatter_end = lines.index("---", 1)
        except ValueError:
            return None
        for index, line in enumerate(lines[1:frontmatter_end], start=1):
            match = FRONTMATTER_VERSION.match(line)
            if match:
                return "frontmatter", index, match.group(1)
        return None
    for index, line in enumerate(lines):
        for form, pattern in (
            ("python", PYTHON_VERSION),
            ("workflow", WORKFLOW_VERSION),
            ("shell", SHELL_VERSION),
        ):
            match = pattern.match(line)
            if match:
                return form, index, match.group(1)
    return None


def read_marker_semver(
    path: Path, *, read_marker_text: Callable[[Path], str]
) -> tuple[str, str] | None:
    """`(form, semver)` — `locate_marker` without the line index, for callers
    that only need to know whether the marker is readable and what it says."""
    located = locate_marker(path, read_marker_text=read_marker_text)
    return None if located is None else (located[0], located[2])


def marker_pair(located: tuple[str, int, str] | None) -> tuple[str, str] | None:
    """`(form, semver)` out of `locate_marker`'s 3-tuple — the line index
    plays no part in whether a marker "moved"; only the digits and their
    form do."""
    return None if located is None else (located[0], located[2])
