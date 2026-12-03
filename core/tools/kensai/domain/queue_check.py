"""The judgment of a commit against the queue of unmoved modules, and the reader that feeds it.

`judge` compares the tree a commit records with the tree of the last commit and returns one line
for every reason to refuse it. `read_staged_commit` builds both trees through the `Git` it is
handed, and `check_staged` composes the two. A repository where neither side holds the queue is
judged by nothing. A listed module may be changed in place. A listed module whose path is emptied
while a file the commit adds or changes carries its content off the queue is refused. A module
with a permitted destination outside the layer folders is not refused where that one file is all
that carries it off.

Pure: it reaches git only through that `Git`.
"""

from __future__ import annotations

from collections import Counter
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, replace
from pathlib import Path
from types import MappingProxyType

from kensai.domain.unmoved_modules import (
    LAYER_FOLDERS,
    MODULE_ROOTS,
    QUEUE_PATH,
    Queue,
    is_module,
    parse_queue,
)
from kensai.ports.git import Git, GitError, TreeEntry

# The folder that names the whole repository to the port's two listings.
_TOP_LEVEL = (".",)
# What the path of a file under one of `MODULE_ROOTS` starts with.
_UNDER_MODULE_ROOTS = tuple(f"{root}/" for root in MODULE_ROOTS)
# The mode of a gitlink, whose entry names a commit of another repository and no blob.
_GITLINK_MODE = "160000"
# Each listed module that may also leave the queue for one file outside the layer folders, with that
# file's path as git records it. The listed path is composed from its root and its name, so that a
# search for the path finds no mention here once the module has moved.
_PERMITTED_DESTINATIONS = MappingProxyType({f"{MODULE_ROOTS[0]}/doctor.sh": "onboarding/doctor.sh"})

_MISSING_QUEUE = (
    "{queue}: the last commit holds the queue of unmoved modules, and this commit removes it. "
    "Restore it at this path."
)
_UNLISTED = (
    "{path}: this module sits outside core/tools/kensai/ and core/tools/testing/, "
    "and the queue does not list it."
)
_NO_MODULE = "{path}: the queue lists this path, and this commit holds no module there."
_TOTAL_ROSE = (
    "{queue}: the number of entries rises from {last} at the last commit to {judged} "
    "in this commit. The queue only shrinks."
)
_JOINED = (
    "{path}: the queue lists this path, and the last commit's queue does not. "
    "No module joins the queue."
)
_TAKEN_OFF = (
    "{path}: this commit takes a listed module off the queue without moving it under "
    "core/tools/kensai/ or core/tools/testing/."
)
_TAKEN_OFF_ELSEWHERE = (
    "{path}: this commit takes a listed module off the queue. A file outside "
    "core/tools/kensai/ and core/tools/testing/ that is not {destination} carries the module. "
    "The module may leave the queue by moving under one of those two folders, or by moving to "
    "{destination} with no other file carrying it."
)


@dataclass(frozen=True)
class Tree:
    """One side of the judgment: what a commit, or the commit being made, holds."""

    entries: Mapping[str, TreeEntry]
    """Every path under `MODULE_ROOTS`, or every path of the repository where the reader widened
    the listing."""
    texts: Mapping[str, str]
    """The queue's text where this side holds it. Where a listed path is gone, also the last
    side's text of each such path, and the judged side's text of each file that could carry one
    off the queue."""


def judge(judged: Tree, last: Tree | None) -> list[str]:
    """Return every line that refuses the commit recording `judged`; empty when it passes.

    `last` is the tree of the commit it is made on, or `None` on an unborn branch. The lines
    come in the order of the rules, each rule's lines sorted by path, none of them twice.
    """
    last_queue = None
    if last is not None and QUEUE_PATH in last.entries:
        last_queue = parse_queue(last.texts[QUEUE_PATH])
    lines: list[str] = []
    if QUEUE_PATH in judged.entries:
        queue = parse_queue(judged.texts[QUEUE_PATH])
        lines += queue.findings
        lines += _unlisted_modules(judged, queue)
        lines += _entries_without_a_module(judged, queue)
        if last_queue is not None:
            lines += _risen_total(queue, last_queue)
            lines += _joined_entries(queue, last_queue)
    elif last_queue is not None:
        lines.append(_MISSING_QUEUE.format(queue=QUEUE_PATH))
    if last is not None and last_queue is not None:
        lines += _taken_off_the_queue(judged, last, last_queue)
    return list(dict.fromkeys(lines))


def read_staged_commit(repo: Path, *, git: Git) -> tuple[Tree, Tree | None]:
    """Return the tree the index of `repo` would commit, and the tree of the commit at `HEAD`.

    The second is `None` when `HEAD` names no commit. Raises `GitError` when git cannot read
    the index, that commit's tree or a blob.

    The repository is listed whole, and the trees returned cover it, when that commit's queue
    lists a path outside `MODULE_ROOTS`, or one under them that the index no longer holds. The
    texts that tell whether a file carries a listed path are read only where such a path is gone.
    """
    staged = git.staged_entries(repo, under=MODULE_ROOTS)
    try:
        commit = git.head(repo)
    except GitError:
        # An unborn branch. Any later read that fails reaches the caller.
        commit = None
    committed = None if commit is None else git.tree_entries(repo, commit, under=MODULE_ROOTS)
    paths = _paths_to_read(staged, committed)
    judged = _read_tree(repo, staged, paths, git=git)
    if committed is None:
        return judged, None
    last = _read_tree(repo, committed, paths, git=git)
    if QUEUE_PATH not in committed:
        return judged, last
    last_queue = parse_queue(last.texts[QUEUE_PATH])
    lists_outside = any(not path.startswith(_UNDER_MODULE_ROOTS) for path in last_queue.paths)
    if lists_outside or _gone_modules(judged, last, last_queue):
        judged, last = _read_the_whole_repository(
            repo, commit, judged, last, last_queue, git=git
        )
    return judged, last


def check_staged(repo: Path, *, git: Git) -> list[str]:
    """Return every line that refuses committing what the index of `repo` holds."""
    return judge(*read_staged_commit(repo, git=git))


def _paths_to_read(
    staged: Mapping[str, TreeEntry], committed: Mapping[str, TreeEntry] | None
) -> list[str]:
    """The paths whose text the judgment needs at first; none when neither side holds the queue."""
    if QUEUE_PATH not in staged and QUEUE_PATH not in (committed or {}):
        return []
    return [QUEUE_PATH]


def _read_tree(
    repo: Path, entries: Mapping[str, TreeEntry], paths: Iterable[str], *, git: Git
) -> Tree:
    held = (path for path in paths if path in entries)
    texts = {path: git.blob_text(repo, entries[path].object_id) for path in held}
    return Tree(MappingProxyType(dict(entries)), MappingProxyType(texts))


def _read_the_whole_repository(
    repo: Path, commit: str, judged: Tree, last: Tree, last_queue: Queue, *, git: Git
) -> tuple[Tree, Tree]:
    """Both sides widened to the whole repository.

    A path the last queue lists outside `MODULE_ROOTS` is seen only on the whole listings, so the
    gone paths are worked out over them, as `judge` works them out. Where a listed path is gone,
    the sides also hold the texts that tell whether a file carries it; where none is, no further
    text is read.
    """
    staged = git.staged_entries(repo, under=_TOP_LEVEL)
    committed = git.tree_entries(repo, commit, under=_TOP_LEVEL)
    whole_judged, whole_last = _relisted(judged, staged), _relisted(last, committed)
    gone = _gone_modules(whole_judged, whole_last, last_queue)
    if not gone:
        return whole_judged, whole_last
    carriers = _possible_carriers(staged, committed)
    return (
        _with_texts(repo, whole_judged, carriers, git=git),
        _with_texts(repo, whole_last, gone, git=git),
    )


def _relisted(side: Tree, entries: Mapping[str, TreeEntry]) -> Tree:
    """`side` over the listing `entries`, holding the texts it holds."""
    return replace(side, entries=MappingProxyType(dict(entries)))


def _with_texts(repo: Path, side: Tree, paths: Iterable[str], *, git: Git) -> Tree:
    """`side` holding the text of each of `paths` it lists as well.

    A text `side` already holds is not read again.
    """
    unread = (path for path in paths if path not in side.texts)
    more = _read_tree(repo, side.entries, unread, git=git)
    return replace(side, texts=MappingProxyType({**side.texts, **more.texts}))


def _gone_modules(judged: Tree, last: Tree, last_queue: Queue) -> list[str]:
    """The paths the last queue lists that the last commit holds and this one does not, sorted."""
    return sorted((set(last_queue.paths) & last.entries.keys()) - judged.entries.keys())


def _possible_carriers(
    judged: Mapping[str, TreeEntry], last: Mapping[str, TreeEntry]
) -> list[str]:
    """The files the commit adds or changes that could take a module off the queue, sorted.

    A file is changed when the last commit holds its path with another object id, so a change of
    mode alone is none. Each lies outside the layer folders and is no module, so nothing else
    holds it to the queue.
    """
    return sorted(
        path
        for path, entry in judged.items()
        if (path not in last or last[path].object_id != entry.object_id)
        and not path.startswith(LAYER_FOLDERS)
        and not is_module(path)
        and entry.mode != _GITLINK_MODE
    )


def _unlisted_modules(judged: Tree, queue: Queue) -> list[str]:
    listed = set(queue.paths)
    return [
        _UNLISTED.format(path=path)
        for path in sorted(judged.entries)
        if is_module(path) and path not in listed
    ]


def _entries_without_a_module(judged: Tree, queue: Queue) -> list[str]:
    return [
        _NO_MODULE.format(path=path)
        for path in sorted(queue.paths)
        if path not in judged.entries or not is_module(path)
    ]


def _risen_total(queue: Queue, last_queue: Queue) -> list[str]:
    """The totals compared are the numbers of entries, never the totals the files state."""
    judged_total, last_total = len(queue.entries), len(last_queue.entries)
    if judged_total <= last_total:
        return []
    return [_TOTAL_ROSE.format(queue=QUEUE_PATH, last=last_total, judged=judged_total)]


def _joined_entries(queue: Queue, last_queue: Queue) -> list[str]:
    joined = set(queue.paths) - set(last_queue.paths)
    return [_JOINED.format(path=path) for path in sorted(joined)]


def _taken_off_the_queue(judged: Tree, last: Tree, last_queue: Queue) -> list[str]:
    """One line for each listed module now gone that an added or changed file carries off the
    queue, in path order. A module whose permitted destination alone carries it gets none."""
    candidates = _possible_carriers(judged.entries, last.entries)
    lines: list[str] = []
    for module in _gone_modules(judged, last, last_queue):
        carriers = {path for path in candidates if _carries(judged, path, last, module)}
        if (line := _taken_off_line(module, carriers)) is not None:
            lines.append(line)
    return lines


def _taken_off_line(module: str, carriers: set[str]) -> str | None:
    """The line refusing the commit for the files that carry `module` off the queue, or `None`
    where there are none, or where the one carrier is the module's permitted destination."""
    destination = _PERMITTED_DESTINATIONS.get(module)
    if not carriers or carriers == {destination}:
        return None
    if destination is None:
        return _TAKEN_OFF.format(path=module)
    return _TAKEN_OFF_ELSEWHERE.format(path=module, destination=destination)


def _carries(judged: Tree, carrier: str, last: Tree, module: str) -> bool:
    """True when `carrier` is the module's own blob, or holds more than half of its lines.

    The lines counted are the non-blank ones. A line both files hold counts as often as the file
    that holds it fewer times holds it. So a module of the lines `a a a b c` and a file of the
    lines `a z` share one line of five, and that file does not carry the module. Git's rename
    detection is not asked, because configuration can switch it off.
    """
    if judged.entries[carrier].object_id == last.entries[module].object_id:
        return True
    ours = _non_blank_lines(last.texts[module])
    shared = ours & _non_blank_lines(judged.texts[carrier])
    return 2 * shared.total() > ours.total()


def _non_blank_lines(text: str) -> Counter[str]:
    """Each line of `text` that is not blank, without its line ending, with how often it comes."""
    return Counter(line for line in text.splitlines() if line.strip())
