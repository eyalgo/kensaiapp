"""Read a `--directional` line: which referent it names, and whether it names none where it must.

The shape alone decides both answers. Nothing here looks at a tree.
"""

from __future__ import annotations

import re

# The directional trailer's own grammar (a --directional caller supplies as
# one line): a form name anchored at the line's start (leading whitespace
# tolerated), a colon, and the first whitespace-delimited token after it —
# `commit_format.md` § Directional trailer names the three legal forms.
_DIRECTIONAL_FORM_RE = re.compile(r"^\s*(Shukuba|Finish-line|Michi):\s*(\S*)")

# Tokens that are readings, not referents — `commit_format.md`'s `progress:`
# (Shukuba/Finish-line) and `serves:`/`aside:` (Michi/Shukuba/Finish-line) — compared
# lowercased so `Progress`/`PROGRESS` are caught the same way. Named at
# module level so a test can pin the set directly.
_DIRECTIONAL_SKIP_TOKENS = frozenset({"progress", "aside", "serves"})


def directional_referent(directional: str) -> tuple[str, str] | None:
    """Turn a `--directional` line into the one referent that has to
    resolve, or `None` ("nothing to check here"). Pure — no filesystem, no
    git; the resolvers that actually check existence are their own
    functions, called only when this returns a referent.

    `None` on: a line that does not open with `Shukuba:`/`Finish-line:`/`Michi:`
    at its start (leading whitespace tolerated); no token after the colon;
    a token of `none` (the project/instance hasn't reached this referent
    yet — `commit_format.md` §Directional trailer); a token ending `:`
    (a bare `progress:`/`aside:`/`serves:` with no slug — on `Shukuba:` and
    `Finish-line:` a malformed line `unnamed_referent_refusal` refuses); or a token lowercasing to
    one of `_DIRECTIONAL_SKIP_TOKENS` (a reading word with no colon, e.g.
    `Shukuba: progress — x`). Otherwise `(form, token)`, the token returned
    verbatim as the first whitespace-delimited word after the colon — a
    dated station stem (`YYYY-MM-DD_migrate-scripts-to-tools`) comes back
    whole, unsplit."""
    match = _DIRECTIONAL_FORM_RE.match(directional)
    if match is None:
        return None
    form, token = match.group(1), match.group(2)
    if not token or token == "none" or token.endswith(":"):
        return None
    if token.lower() in _DIRECTIONAL_SKIP_TOKENS:
        return None
    return (form, token)


def unnamed_referent_refusal(directional: str) -> str | None:
    """The refusal for a `Shukuba:`/`Finish-line:` line that puts a reading where
    its station or project belongs, or `None`. Pure — the shape alone
    decides it."""
    match = _DIRECTIONAL_FORM_RE.match(directional)
    if match is None or match.group(1) == "Michi":
        return None
    form, token = match.group(1), match.group(2)
    if token.rstrip(":").lower() not in _DIRECTIONAL_SKIP_TOKENS:
        return None
    referent = "station" if form == "Shukuba" else "project"
    shape = "<YYYY-MM-DD>_<slug>" if form == "Shukuba" else "<project>"
    lines = [
        f"commit_builder: refusing to commit — {form}: names no {referent}: "
        f"{directional.strip()!r}.",
        f"Write {form}: {shape} — progress: <how>, or — aside: <why>.",
    ]
    if form == "Shukuba":
        lines.append(
            "With no station open, write Finish-line: <project> — progress: <how>, "
            "or — aside: <why>, instead."
        )
    return "\n".join(lines)
