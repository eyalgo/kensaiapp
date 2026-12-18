"""The commit check is never looser than what `shukuba-open`'s `open.py` can read."""

from __future__ import annotations

import importlib.util
import subprocess
import sys
from pathlib import Path

from kensai.domain.seed_item_judgment import judge_seed, stamped_items
from kensai.domain.seed_items import parse_items
from kensai.domain.seed_positions import SEEDBED_FOLDERS, seed_name
from kensai.entrypoints.check_seed_items import SETUP_TEMPLATES
from testing.seed_item_lines import SHARED_ITEMS

REPO = Path(__file__).resolve().parents[4]
OPEN_PY = REPO / "skills/pm/.claude/skills/shukuba-open/scripts/open.py"


def _load_open():
    spec = importlib.util.spec_from_file_location("shukuba_open_under_comparison", OPEN_PY)
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


def _texts():
    listed = subprocess.run(
        ["git", "-C", str(REPO), "ls-files", "-z", "--", *SEEDBED_FOLDERS],
        capture_output=True, check=True,
    ).stdout.decode("utf-8")
    paths = [path for path in listed.split("\0") if seed_name(path) is not None]
    templates = [f"core/{path}" for path in SETUP_TEMPLATES]
    for path in (*paths, *templates):
        yield (REPO / path).read_bytes().decode("utf-8")
    for shared in SHARED_ITEMS:
        yield f"## Stations\n{shared.text}\n"


def test_the_readable_form_is_never_looser_than_open():
    opened = _load_open()
    no_stamp = stamped_items([])
    first_lines = {item.lines[0] for text in _texts() for item in parse_items(text)}
    passed, looser = 0, []

    for line in sorted(first_lines):
        text = f"## Stations\n{line}\n"
        if any(refused.unreadable_by_open for refused in judge_seed(text, [], no_stamp)):
            continue
        passed += 1
        (item,) = parse_items(text)
        # `open.py` splits with `splitlines`, so what it sees of the line is the first piece.
        box = opened._ITEM.match(line.splitlines()[0])
        slug = opened._SLUG.match(box[2]) if box else None
        if slug is None or item.slug not in (None, slug[1]):
            looser.append(line)

    assert passed, "no first line passed the form, so nothing would be proved"
    assert looser == []
