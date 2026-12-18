"""Stripping the metadata comments a core template carries before it is stamped into an instance.

WHY THIS EXISTS: the satellite spawner stamped role files from templates whose leading HTML
comments are metadata for the template's maintainer, and the piece sat in a file over its size
budget. It is lifted out unchanged so that file can shrink before the command it runs is renamed.
The spawner imports both names back.

Pure: it reads only the text it is handed.
"""

from __future__ import annotations

import re

_HTML_COMMENT_RE = re.compile(r"<!--.*?-->", re.DOTALL)


def _strip_template_metadata(body: str) -> str:
    """Strip every leading HTML comment block (template metadata — the line-4 convention every
    core template follows) and normalize the blank-line runs their removal leaves behind. The
    stamped file carries none of this — only the content a reader of the instance should see."""
    body = _HTML_COMMENT_RE.sub("", body)
    body = body.lstrip("\n")
    body = re.sub(r"\n{3,}", "\n\n", body)
    return body
