#!/usr/bin/env python3
"""seed_route.py — whether a picked seed's route is cut, reviewed blind and folded, read off the
seed and its review, which of the three moves is owed before a station opens, the digest of a
whole document's text, and the mark that says a review was folded into a document.

WHY THIS EXISTS
    A seed reaches the seedbed root carrying the checklist its cutter proposed, and the loop owes
    three PM moves before its first station opens (`<CORE>/docs/michi_agari.md` § *How we work*,
    step 1): `stations-from-seed` re-cuts it into the route that will be walked,
    `stations-blind-review` reads that route as a fresh run, and `stations-from-seed` runs again to
    fix what the review found. A proposed checklist and a cut route are the same section of the
    same file, so nothing could tell them apart, and a walk opened a station on a route no PM had
    cut. Each move now leaves a mark in a file, never a commit — the owner's call of 2026-11-19 —
    and this module writes the seed's mark and reads both. The walk (`chain_development.py`), the
    queue (`build_idea.py`) and `shukuba-open`'s script read the owed move here, so the rule has
    one owner.

THE ROUTE AND ITS DIGEST
    The route is the seed's section whose heading begins `## Stations`. Its items are read as
    `kensai/domain/seed_items.py` reads them. The digest covers each item whose tick is open or
    ticked: the item's first line with its tick read as open, then its following lines up to its
    first blank line, each with trailing whitespace dropped and any `**Route:**` line skipped. So
    ticking or unticking an item, writing or moving the mark, editing an item's note or a line
    outside every item, and adding, editing or removing an item that is withdrawn or whose brackets
    hold another character change nothing, except adding or removing one among the lines the digest
    covers for another item. An item added there takes over the covered lines below it, so the
    digest stops covering them and changes. An item removed from there leaves the lines below it to
    the item above, so the digest covers them and changes. Adding, removing or withdrawing an open
    or ticked item, or editing a line the digest covers, changes it.

THE MARKS
    The seed: one line directly under the route's heading, written by `stations-from-seed`
    through `mark` — never by hand, so its form is always this one:

        **Route:** cut <YYYY-MM-DD> — <digest>
        **Route:** cut <YYYY-MM-DD> — review folded <review-hash> — <digest>

    The last digest is the route's as the cut left it. A mark whose digest is not the route's now
    was made for another route — someone edited the stations after the cut — and reads as no mark:
    the route is a proposal again. A proposal never carries the line. The folded form names the
    review it folded by a hash of that review file's whole text (`review_hash`), and `mark --folded`
    refuses a review that carries no `**Route digest:**` line; a folded mark counts only while the
    review on disk is that same text, so a fold with no review behind it, or one whose review has
    since been written again — even of the same route — is a cut whose review is owed.

    The review: `system/projects/<project>/docs/stations-blind-review/<seed-name>_review.md`,
    written by `stations-blind-review`, carrying two lines under its title:

        **Route digest:** <digest>
        **Findings:** none | <n>

    the digest of the route it read, which this module prints (`digest`), and the number of
    findings under its five finding headings. `0` reads as `none`. A review whose digest is not
    the route's now — written before a re-cut, or carrying no digest — describes a route that is
    gone and is no review. `stations-from-seed` reads a review by the same rule, through
    `current`, so the walk never asks it to fold a review it would decline.

THE ORDER
    `owed` answers the first move whose mark is missing, or `None`:

    - a ticked station item → nothing: the route is being walked, and its later stations are the
      route-refine's (`shukuba-refine`), not a cut's;
    - no mark for the route as it stands → `CUT`;
    - a mark that says `review folded`, of the review on disk → nothing;
    - no review that describes the route → `REVIEW`;
    - a review whose `**Findings:**` line is not `none` or `0` → `FOLD`. A review with no such
      line, or one that cannot be read as a number, reads as findings, because folding a review
      that found nothing costs one run and skipping one that found something opens a station on
      a route the review refused;
    - otherwise nothing.

    An open station or change, a station of the seed parked under `shukuba/parked/`
    (`parked_of_seed`) on a seed with no `**Route:**` line, or a seedbed root that holds no seed or
    more than one, owes none of the three: the route is being walked, or there is nothing to route. The caller reads its folders
    for those; this module reads one seed, one review and one station's text.

THE WHOLE-DOCUMENT DIGEST
    `document_digest` is the digest of a document's whole text, every character of it. A labelled
    line, a `- [x]` read against a `- [ ]`, a blank line and the final newline each change it, and
    the empty text has one too. Where the route's digest reads a seed's station items alone, this
    one reads everything. It takes the route digest's form, 16 characters of `0-9a-f`.
    `change-blind-review` writes it on a spec review's `**Spec digest:**` line, for the
    `change_spec.md` the review read. `review_hash` is this digest of a review file, so the tool
    computes a document's digest in one place. The command line does not print it, and a caller
    reaches it by a Python call.

THE WHOLE-DOCUMENT MARK
    A change's `spec-review.md` names the spec it read by that spec's `document_digest`, on its
    `**Spec digest:**` line, and `development-specs` folds the review into the spec. The fold
    leaves one line in the spec's head, written through `mark_folded` and never by hand:

        **Review folded:** <review-hash>

    `<review-hash>` is `review_hash` of the review's whole text. `mark_folded` refuses a review
    whose `**Spec digest:**` is missing, or is not the digest of the spec as the fold found it,
    before any edit the fold makes (`check_review`, which raises `ReviewMismatch`). A second mark
    replaces the first, so a spec carries one.

    The folded spec still names the review it folded, though its own digest has moved. The
    review's `**Spec digest:**` is the digest of the spec the review read, which is the spec the
    fold found. The fold then edits that spec, with its fixes and with the mark line itself, so
    the folded spec's `document_digest` is no longer the review's `**Spec digest:**`. The mark
    therefore names the review and not the spec: `review_hash` of the review's whole text, which
    the fold leaves unchanged because it never edits the review. `document_folded` compares that
    hash with the review on disk. It never compares the spec's digest with the review's
    `**Spec digest:**`. A review written again, by one character, reads as not folded, and an
    edit to the spec's other lines after the mark leaves the answer as it was.

THE SPEC'S OWED MOVE
    A change's spec owes two moves after `development-specs` writes it. `change-blind-review`
    reviews it blind, and `development-specs`'s fold run folds a review that raised findings.
    `spec_owed` reads which of the two is owed, off the spec's whole text and its `spec-review.md`'s
    (`None` when the change folder holds no review), and the change walk (`chain_development.py`)
    launches its `spec-review` and `spec-fold` steps on that answer alone. `SpecMove` names the two
    moves, in the order they are owed. `spec_owed` answers the first of these that holds:

    - no review → `REVIEW`;
    - a spec whose `**Review folded:**` line names the review given (`document_folded`) →
      nothing. The fold moved the spec's own digest, so this is read before the review's digest;
    - a review whose `**Spec digest:**` is missing, is not 16 characters of `0-9a-f`, or is not
      the spec's `document_digest` → `REVIEW`. A review of another text vouches for nothing about
      this spec, and `mark_folded` would refuse to fold it;
    - a review whose `**Findings:**` line reads as 0, as `findings` reads it → nothing;
    - otherwise → `FOLD`. A review with no `**Findings:**` line, or one that cannot be read as a
      number, reads as findings, for the reason § THE ORDER gives for the route's review.

    The fold is one round. A folded spec owes nothing, so `spec_owed` never sends it back to its
    review. The seed's moves, `RouteMove` and `owed`, and the route's marks are not read here.

THE COMMAND LINE
    `seed_route.py mark <seed-file> [--folded <review-file>]` writes the seed's mark for the route
    as it stands, with today's date, replacing any mark there; it refuses a seed with no route
    section, and `--folded` refuses a review with no `**Route digest:**` line.
    `seed_route.py digest <seed-file>` prints the route's digest, for the review to write.
    `seed_route.py current <seed-file> <review-file>` exits 0 when the review describes the route
    as it stands and 1 when it does not.
    `seed_route.py owed <seed-file> [<review-file>]` prints the owed move, or `none`.
"""

from __future__ import annotations

import datetime
import hashlib
import itertools
import re
import sys
from enum import Enum
from pathlib import Path

from kensai.adapters.filesystem import DiskFileSystem
from kensai.domain.labelled_line import bare_line, labelled_value
from kensai.domain.seed_items import Tick, parse_items, with_box
from kensai.ports.filesystem import FileSystem

__version__ = "1.5.1"

ROUTE_LABEL = "**Route:**"
FINDINGS_LABEL = "**Findings:**"
DIGEST_LABEL = "**Route digest:**"
SPEC_DIGEST_LABEL = "**Spec digest:**"
FOLDED_LABEL = "**Review folded:**"
CUT_WORD = "cut"
FOLDED = "review folded"
NO_FINDINGS = "none"
REVIEW_FOLDER = "stations-blind-review"
REVIEW_SUFFIX = "_review.md"
SEPARATOR = " — "

_STATIONS = "## Stations"
_DIGEST = re.compile(r"^[0-9a-f]{16}$")


class RouteMove(Enum):
    """The three moves between a pick and a station-open, in the order they are owed."""

    CUT = "cut"
    REVIEW = "review"
    FOLD = "fold"

    @property
    def order(self) -> int:
        return list(RouteMove).index(self)


class SpecMove(Enum):
    """The two moves a change's spec owes after it is written, in the order they are owed."""

    REVIEW = "review"
    FOLD = "fold"

    @property
    def order(self) -> int:
        return list(SpecMove).index(self)


class NoRoute(ValueError):
    """A seed with no section whose heading begins `## Stations`, so no route to mark."""


class ReviewMismatch(ValueError):
    """A review that does not describe the document a fold found. `review_digest` is the review's
    `**Spec digest:**` value, `None` when the review has no such line in the digest's form;
    `found_digest` is the digest of the found text. The message says which of the two it is."""

    def __init__(self, review_digest: str | None, found_digest: str) -> None:
        self.review_digest = review_digest
        self.found_digest = found_digest
        if review_digest is None:
            detail = (f"spec-review.md carries no {SPEC_DIGEST_LABEL} line of 16 characters of "
                      f"0-9a-f, and the digest of change_spec.md as the fold found it is "
                      f"{found_digest}")
        else:
            detail = (f"spec-review.md reads {SPEC_DIGEST_LABEL} {review_digest}, and the digest "
                      f"of change_spec.md as the fold found it is {found_digest}")
        super().__init__(f"the review does not describe the spec — {detail}, so review this "
                         "spec again with change-blind-review before folding")


def _route_bounds(lines: list[str]) -> tuple[int, int] | None:
    """The route section's heading index and the index just past its last line, or `None`."""
    start = next((i for i, line in enumerate(lines) if line.startswith(_STATIONS)), None)
    if start is None:
        return None
    end = next((i for i in range(start + 1, len(lines)) if lines[i].startswith("## ")), len(lines))
    return start, end


def _route_lines(seed_text: str) -> list[str]:
    lines = seed_text.splitlines()
    bounds = _route_bounds(lines)
    return [] if bounds is None else lines[bounds[0] + 1:bounds[1]]


def route_line(seed_text: str) -> str | None:
    """The value of the route section's `**Route:**` line, or `None` when it carries none."""
    return labelled_value(_route_lines(seed_text), ROUTE_LABEL)


def route_digest(seed_text: str) -> str:
    """The route's digest (§ THE ROUTE AND ITS DIGEST)."""
    # The mark goes before the parse: at column 0 inside an item it would end that item.
    unmarked = "\n".join(
        line for line in seed_text.split("\n") if not bare_line(line).startswith(ROUTE_LABEL))
    kept = []
    for item in parse_items(unmarked):
        if item.tick in (Tick.OPEN, Tick.TICKED):
            paragraph = itertools.takewhile(str.strip, item.lines[1:])
            kept += [line.rstrip() for line in (with_box(item, Tick.OPEN.value), *paragraph)]
    return document_digest("\n".join(kept))


def _mark_parts(seed_text: str) -> list[str] | None:
    """The mark's parts when it is a mark for the route as it stands, else `None`."""
    value = route_line(seed_text)
    if value is None:
        return None
    parts = value.split(SEPARATOR)
    head = parts[0].split()
    if len(head) != 2 or head[0] != CUT_WORD or not _DIGEST.match(parts[-1]):
        return None
    return parts if parts[-1] == route_digest(seed_text) else None


def is_cut(seed_text: str) -> bool:
    """Whether the seed carries `stations-from-seed`'s mark for the route as it stands."""
    return _mark_parts(seed_text) is not None


def document_digest(text: str) -> str:
    """The digest of a document's whole text (§ THE WHOLE-DOCUMENT DIGEST)."""
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:16]


def review_hash(review_text: str) -> str:
    """The hash a folded mark names its review by: the review file's whole text."""
    return document_digest(review_text)


def folded_review(seed_text: str) -> str | None:
    """The hash of the review the mark says was folded, or `None`."""
    parts = _mark_parts(seed_text)
    if parts is None:
        return None
    for part in parts[1:-1]:
        words = part.split()
        if words[:2] == FOLDED.split() and len(words) == 3 and _DIGEST.match(words[2]):
            return words[2]
    return None


def is_folded(seed_text: str, review_text: str | None) -> bool:
    """Whether the mark says a blind review was folded into the route, and that review is the one
    on disk: its text hashes to the one the mark names."""
    named = folded_review(seed_text)
    return named is not None and review_text is not None and review_hash(review_text) == named


def review_digest(review_text: str) -> str | None:
    """The review's `**Route digest:**`, when it is one."""
    value = labelled_value(review_text.splitlines(), DIGEST_LABEL)
    return value if value is not None and _DIGEST.match(value) else None


def mark(seed_text: str, today: datetime.date, *, folded: str | None = None) -> str:
    """`seed_text` with the route's mark for the route as it stands, directly under the route's
    heading, in place of any `**Route:**` line the section carried. `folded` is the folded review's
    `review_hash`. Raises `NoRoute` on a seed with no route section."""
    lines = seed_text.splitlines(keepends=True)
    bounds = _route_bounds([line.rstrip("\r\n") for line in lines])
    if bounds is None:
        raise NoRoute("the seed has no section whose heading begins ## Stations")
    start, end = bounds
    words = [f"{CUT_WORD} {today.isoformat()}"] + ([f"{FOLDED} {folded}"] if folded else [])
    line = f"{ROUTE_LABEL} {SEPARATOR.join(words + [route_digest(seed_text)])}\n"
    body = [kept for kept in lines[start + 1:end] if not bare_line(kept).startswith(ROUTE_LABEL)]
    while body and not body[0].strip():
        body.pop(0)
    return "".join(lines[:start + 1] + ["\n", line, "\n"] + body + lines[end:])


def _spec_digest(review_text: str) -> str | None:
    """The review's `**Spec digest:**`, when it is one."""
    value = labelled_value(review_text.splitlines(), SPEC_DIGEST_LABEL)
    return value if value is not None and _DIGEST.match(value) else None


def check_review(review_text: str, found: str) -> None:
    """Return when the review's `**Spec digest:**` is the digest of `found`, the document as the
    fold found it; raise `ReviewMismatch` when the line is missing or is another text's."""
    found_digest = document_digest(found)
    review_digest = _spec_digest(review_text)
    if review_digest != found_digest:
        raise ReviewMismatch(review_digest, found_digest)


def _is_mark(line: str) -> bool:
    """Whether the line carries the folded label, read past indent, a dash and backticks."""
    return bare_line(line).startswith(FOLDED_LABEL)


def _without_marks(lines: list[str]) -> list[str]:
    """`lines` with every line that carries the folded label taken out, and the blank line it left
    doubled taken out with it."""
    kept: list[str] = []
    collapse = False
    for line in lines:
        if _is_mark(line):
            collapse = not kept or not kept[-1].strip()
        elif collapse and not line.strip():
            collapse = False
        else:
            collapse = False
            kept.append(line)
    return kept


def _ending(line: str) -> str:
    return "\r\n" if line.endswith("\r\n") else "\n"


def mark_folded(text: str, review_text: str, *, found: str) -> str:
    """`text` carrying the folded mark for `review_text` (§ THE WHOLE-DOCUMENT MARK): one line,
    directly above the first line that begins `## `, or above the `---` rule that closes the head,
    or at the end when no line begins `## `. `found` is the document as the fold found it, which
    the review must describe (`check_review`); `text` is the one to mark. Raises
    `ReviewMismatch`, returning nothing."""
    check_review(review_text, found)
    lines = _without_marks(text.splitlines(keepends=True))
    mark_line = f"{FOLDED_LABEL} {review_hash(review_text)}"
    at = next((i for i, line in enumerate(lines) if line.startswith("## ")), None)
    if at is None:
        eol = _ending(lines[-1]) if lines else "\n"
        if lines and not lines[-1].endswith(("\n", "\r")):
            lines[-1] += eol
        gap = [eol] if lines and lines[-1].strip() else []
        return "".join(lines + gap + [mark_line + eol])
    above = at
    while above > 0 and not lines[above - 1].strip():
        above -= 1
    if above > 0 and lines[above - 1].strip() == "---":
        at = above - 1
    eol = _ending(lines[at])
    gap = [eol] if at > 0 and lines[at - 1].strip() else []
    return "".join(lines[:at] + gap + [mark_line + eol, eol] + lines[at:])


def document_folded(text: str, review_text: str | None) -> bool:
    """Whether the document carries a folded mark, in its form, for the review on disk. It reads
    the mark and the review alone, never the document's own digest."""
    if review_text is None:
        return False
    named = review_hash(review_text)
    return any(labelled_value([line], FOLDED_LABEL) == named for line in text.splitlines())


def describes(seed_text: str, review_text: str | None) -> bool:
    """Whether the review describes the route as it stands: its `**Route digest:**` line is the
    route's digest now."""
    return (review_text is not None
            and labelled_value(review_text.splitlines(), DIGEST_LABEL) == route_digest(seed_text))


def findings(review_text: str) -> int | None:
    """The review's finding count: `0` for `none`, the number written, or `None` when the review
    carries no `**Findings:**` line or one that is neither."""
    value = labelled_value(review_text.splitlines(), FINDINGS_LABEL)
    if value is None:
        return None
    value = value.strip("*` ").lower()
    if value.split(maxsplit=1)[:1] == [NO_FINDINGS] or value.rstrip(".") == NO_FINDINGS:
        return 0
    return int(value) if value.isdigit() else None


def being_walked(seed_text: str) -> bool:
    """Whether the route carries a ticked station item."""
    return any(item.tick is Tick.TICKED for item in parse_items(seed_text))


def owed(seed_text: str, review_text: str | None) -> RouteMove | None:
    """The first route move still owed on this seed, or `None` (§ THE ORDER). `review_text` is the
    seed's review as it stands on disk, `None` when there is no file."""
    if being_walked(seed_text):
        return None
    if not is_cut(seed_text):
        return RouteMove.CUT
    if is_folded(seed_text, review_text):
        return None
    if not describes(seed_text, review_text):
        return RouteMove.REVIEW
    return None if findings(review_text) == 0 else RouteMove.FOLD


def spec_owed(spec_text: str, review_text: str | None) -> SpecMove | None:
    """The move a change's spec still owes, or `None` (§ THE SPEC'S OWED MOVE). `review_text` is
    the change folder's `spec-review.md` as it stands, `None` when there is no file."""
    if review_text is None:
        return SpecMove.REVIEW
    if document_folded(spec_text, review_text):
        return None
    if _spec_digest(review_text) != document_digest(spec_text):
        return SpecMove.REVIEW
    return None if findings(review_text) == 0 else SpecMove.FOLD


def parked_of_seed(station_text: str, name: str) -> bool:
    """Whether a parked station was opened from seed `name`: its `*Item …*` paragraph names the
    seed whole, not as the front of a longer name (`shukuba-open`'s reading of a station)."""
    lines = station_text.splitlines()
    start = next((i for i, line in enumerate(lines) if line.startswith("*Item ")), None)
    if start is None:
        return False
    paragraph = []
    for line in lines[start:]:
        if not line.strip():
            break
        paragraph.append(line.strip())
    return re.search(rf"(?<![\w-]){re.escape(name)}(?![\w-])", " ".join(paragraph)) is not None


def review_path(project_dir: str, seed_name: str) -> str:
    """Where `stations-blind-review` writes the review of seed `seed_name`, under the project's
    folder `project_dir` (`system/projects/<project>`)."""
    return f"{project_dir.rstrip('/')}/docs/{REVIEW_FOLDER}/{seed_name}{REVIEW_SUFFIX}"


def seed_name(seed_entry: str) -> str:
    """The seed's name from its entry at the seedbed root: a file's name without `.md`, or a
    folder-seed's own name."""
    name = seed_entry.rstrip("/").rsplit("/", 1)[-1]
    return name[:-3] if name.endswith(".md") else name


def _read(files: FileSystem, path: Path) -> str | None:
    """The file's text with every line ending read as `\\n`, or `None` when it cannot be read."""
    try:
        text = files.read(path)
    except OSError:
        return None
    return text.replace("\r\n", "\n").replace("\r", "\n")


_USAGE = ("usage: seed_route.py mark <seed-file> [--folded <review-file>] | digest <seed-file> | "
          "current <seed-file> <review-file> | owed <seed-file> [<review-file>]")
_ARITY = {"mark": (2, 4), "digest": (2, 2), "current": (3, 3), "owed": (2, 3)}


def main(argv: list[str] | None = None, today: datetime.date | None = None) -> int:
    """The command on the real files, working directory and day; `today`, when given, wins."""
    files, cwd, real_day = _wiring()
    args = list(sys.argv[1:] if argv is None else argv)
    return run(args, files=files, cwd=cwd, today=today or real_day)


def run(args: list[str], *, files: FileSystem, cwd: Path, today: datetime.date) -> int:
    """§ THE COMMAND LINE. Exit 64 on a usage error, 1 on a seed it cannot read or mark."""
    arity = _ARITY.get(args[0]) if args else None
    if arity is None or not arity[0] <= len(args) <= arity[1] or (
            args[0] == "mark" and len(args) != 2 and (len(args) != 4 or args[2] != "--folded")):
        print(_USAGE, file=sys.stderr)
        return 64
    seed = _read(files, cwd / args[1])
    if seed is None:
        print(f"seed_route: cannot read {args[1]}", file=sys.stderr)
        return 1
    if args[0] == "mark":
        folded = None
        if len(args) == 4:
            review = _read(files, cwd / args[3])
            folded = (review_hash(review)
                      if review is not None and review_digest(review) is not None else None)
            if folded is None:
                print(f"seed_route: {args[3]} is no review with a {DIGEST_LABEL} line — "
                      "a fold names the review it folded", file=sys.stderr)
                return 1
        try:
            marked = mark(seed, today, folded=folded)
        except NoRoute as refused:
            print(f"seed_route: {refused}", file=sys.stderr)
            return 1
        files.write(cwd / args[1], marked)
        print(route_line(marked))
        return 0
    if args[0] == "digest":
        print(route_digest(seed))
        return 0
    review = _read(files, cwd / args[2]) if len(args) == 3 else None
    if args[0] == "current":
        return 0 if describes(seed, review) else 1
    move = owed(seed, review)
    print(move.value if move else "none")
    return 0


def _wiring() -> tuple[FileSystem, Path, datetime.date]:
    return DiskFileSystem(), Path.cwd(), datetime.date.today()


if __name__ == "__main__":
    sys.exit(main())
