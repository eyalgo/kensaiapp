"""setup_seed.py — keeps the setup seed's checklist true to what is on disk.

WHY THIS EXISTS
    `project-stamp` plants a setup seed at a project's seedbed root, and the definition chain
    settles the documents it lists, but nothing ticked the seed's boxes, so the panel showed an
    unstarted route while the documents landed. This module re-checks the seed's route from the
    disk: a document's line reads `[x]` when the chain would launch nothing for that document,
    and `[ ]` otherwise. It runs no model and starts no launcher. The one process it may start
    is its own commit.

    It also answers whether the seed is finished: at least one item under its `## Stations`
    heading counts, every counted item reads ticked, and the file on disk is the same as the
    checked-out commit. The items are read as `kensai/domain/seed_items.py` reads them.
    Withdrawn items do not count. The design-run item does not count either, whatever its
    brackets hold. Any other item whose brackets hold anything but a space, `x` or `~`, `X` among
    them, counts and reads as not ticked. The answer whether the seed is finished only reads. What
    to do with it, the chain's start of the Scrum Master's retire, is the engine's, and this
    module still starts no launcher.

    It knows nothing of the engine. The engine works out which skills are settled, with the
    same `locate` and `cycle_entry` decision that makes it pass a document, and hands the answer
    in, so a ticked line and the chain's own decision can never disagree.
"""

from __future__ import annotations

import os
import re
import stat
import subprocess
from collections.abc import Collection, Mapping

from kensai.domain.indented_block import indented_children
from kensai.domain.seed_items import SeedItem, Tick, parse_items, with_box
from kensai.entrypoints.commit_builder.program_path import builder_command

__version__ = "1.3.1"

EXPERIENCE_NAME = "EXPERIENCE"
DESIGN_RUN_NAME = "design run"

_BOLD_MARK = "**"
# The re-check writes only over a box that already reads one of these.
_SETTABLE_TICKS = (Tick.OPEN, Tick.TICKED)

# The setup seed is the one seed at the seedbed root, named as `project-stamp` names it.
_SETUP_SEED_STEM = re.compile(r"^\d{4}-\d{2}-\d{2}_define-the-product$")
_NOT_AT_THE_ROOT = frozenset({"unpicked", "trail", "drop"})
_SEED_FILE_IN_A_FOLDER = "seed.md"
_README = "README.md"

# The commit is made through the shared builder, under the Scrum Master's role, on the surface
# that names this engine: no model wrote it.
_COMMIT_ACTOR = "scrum-master"
_COMMIT_SURFACE = "definition-chain"
_COMMIT_TIMEOUT_SECONDS = 120


def _bold_name(line: str) -> str | None:
    """The text between the first two `**` on the line, or `None` when it has fewer than two."""
    opening = line.find(_BOLD_MARK)
    if opening == -1:
        return None
    closing = line.find(_BOLD_MARK, opening + len(_BOLD_MARK))
    if closing == -1:
        return None
    return line[opening + len(_BOLD_MARK):closing]


def recheck_text(text: str, settled: Mapping[str, bool]) -> str:
    """Set every recognized route item's box in `text` from `settled`; return a text that differs
    from `text` in box characters only. An item that reads neither open nor ticked is left as it
    is.

    The keys of `settled` are the document skills, and only they make an item a document item.
    A document item reads `[x]` when its skill is settled and `[ ]` otherwise, the design-run
    item is written `[x]`, and each EXPERIENCE parent is then set from its document-bearing
    children. A parent with no document-bearing child is left as it is. Lines are split on
    `"\\n"` alone, so a `\\r` stays at the end of its line and the end of the file is kept."""
    lines = text.split("\n")
    settable = {item.line - 1: item for item in parse_items(text) if item.tick in _SETTABLE_TICKS}
    box_of_document: dict[int, str] = {}
    for index, item in settable.items():
        name = _bold_name(lines[index])
        if name in settled:
            box = Tick.TICKED.value if settled[name] else Tick.OPEN.value
            box_of_document[index] = box
            lines[index] = with_box(item, box)
        elif name == DESIGN_RUN_NAME:
            lines[index] = with_box(item, Tick.TICKED.value)
    for index, item in settable.items():
        if _bold_name(lines[index]) != EXPERIENCE_NAME:
            continue
        child_boxes = [box_of_document[child] for child in indented_children(lines, index)
                       if child in box_of_document]
        if child_boxes:
            all_ticked = all(box == Tick.TICKED.value for box in child_boxes)
            lines[index] = with_box(item, (Tick.TICKED if all_ticked else Tick.OPEN).value)
    return "\n".join(lines)


def every_line_ticked(text: str) -> bool:
    """True when at least one route item counts and every counted one reads ticked. Every route
    item counts, recognized or not, except the design-run item and withdrawn items: an
    EXPERIENCE parent, an indented child, an item the owner added, one edited out of
    recognition."""
    ticks = [item.tick for item in parse_items(text)
             if item.tick is not Tick.WITHDRAWN and _bold_name(item.lines[0]) != DESIGN_RUN_NAME]
    return bool(ticks) and all(tick is Tick.TICKED for tick in ticks)


def _known_items(text: str, skills: Collection[str]) -> dict[int, SeedItem]:
    """The route items the re-check knows by bold name, whatever their boxes hold, each under
    the index of its first line."""
    known = {*skills, EXPERIENCE_NAME, DESIGN_RUN_NAME}
    return {item.line - 1: item for item in parse_items(text)
            if _bold_name(item.lines[0]) in known}


def only_boxes_differ(before: str, after: str, skills: Collection[str]) -> bool:
    """True when the two texts have the same number of lines and every differing line is the
    first line of a known route item in both, differing only in its box character."""
    before_lines = before.split("\n")
    after_lines = after.split("\n")
    if len(before_lines) != len(after_lines):
        return False
    old_items = _known_items(before, skills)
    new_items = _known_items(after, skills)
    for index, (old, new) in enumerate(zip(before_lines, after_lines)):
        if old == new:
            continue
        if index not in old_items or index not in new_items:
            return False
        if (with_box(old_items[index], Tick.OPEN.value)
                != with_box(new_items[index], Tick.OPEN.value)):
            return False
    return True


# --- the file port, and finding the seed ---------------------------------------------------


class SeedFiles:
    """The disk the seed lives on: the port and its adapter in one. A text is read and written
    with no newline translation, so a CRLF seed comes back with the bytes it had."""

    def list_dir(self, path: str) -> list[str]:
        """The sorted names in `path`; `[]` when it is missing or is no folder."""
        try:
            return sorted(os.listdir(path))
        except (FileNotFoundError, NotADirectoryError):
            return []

    def is_file(self, path: str) -> bool:
        return os.path.isfile(path)

    def is_dir(self, path: str) -> bool:
        return os.path.isdir(path)

    def read(self, path: str) -> str | None:
        """The file's text, or `None` when it cannot be read as UTF-8."""
        try:
            with open(path, encoding="utf-8", newline="") as handle:
                return handle.read()
        except (OSError, UnicodeDecodeError):
            return None

    def write(self, path: str, text: str) -> None:
        """Replace the file with `text`, through a staged sibling, so a reader never sees half
        a file. The file keeps the mode it had. An `OSError` goes out to the caller."""
        staging = os.path.join(os.path.dirname(path), f".{os.path.basename(path)}.staging")
        try:
            with open(staging, "w", encoding="utf-8", newline="") as handle:
                handle.write(text)
            if os.path.exists(path):
                os.chmod(staging, stat.S_IMODE(os.stat(path).st_mode))
            os.replace(staging, path)
        except OSError:
            if os.path.exists(staging):
                os.remove(staging)
            raise


def _seed_entries(files: SeedFiles, seedbed: str) -> list[str]:
    """The names at the seedbed root that are a seed: a `.md` file other than `README.md`, or a
    folder holding `seed.md`. `unpicked/`, `trail/` and `drop/` do not count."""
    seeds = []
    for name in files.list_dir(seedbed):
        path = os.path.join(seedbed, name)
        if name in _NOT_AT_THE_ROOT or name == _README:
            continue
        if files.is_file(path) and name.endswith(".md"):
            seeds.append(name)
        elif files.is_dir(path) and files.is_file(os.path.join(path, _SEED_FILE_IN_A_FOLDER)):
            seeds.append(name)
    return seeds


def find_seed(files: SeedFiles, instance_root: str, project: str) -> str | None:
    """The path of the file to read and write, or `None` when the project has no setup seed.

    The setup seed is the one seed at the root of the project's seedbed, and only when its stem
    is `<date>_define-the-product`. A folder seed gives its `seed.md`. Called again on every
    re-check, so a seed moved or retired while a walk runs is not written after it has gone."""
    seedbed = os.path.join(instance_root, "system", "projects", project, "journey", "nemawashi")
    seeds = _seed_entries(files, seedbed)
    if len(seeds) != 1:
        return None
    name = seeds[0]
    path = os.path.join(seedbed, name)
    if files.is_dir(path):
        return (os.path.join(path, _SEED_FILE_IN_A_FOLDER)
                if _SETUP_SEED_STEM.match(name) else None)
    return path if _SETUP_SEED_STEM.match(name[: -len(".md")]) else None


# --- the repository port ---------------------------------------------------------------------


class SeedRepositoryError(Exception):
    """Git could not answer. The message says what failed."""


class SeedRepository:
    """The instance repository: the port and its adapter in one. Git runs under
    `--no-optional-locks`, so a read never rewrites the shared index."""

    def _git(self, repo: str, *arguments: str) -> bytes:
        command = ["git", "--no-optional-locks", "-C", repo, *arguments]
        try:
            done = subprocess.run(command, capture_output=True, timeout=_COMMIT_TIMEOUT_SECONDS)
        except (OSError, subprocess.SubprocessError) as error:
            raise SeedRepositoryError(f"git {arguments[0]} could not run: {error}") from error
        if done.returncode != 0:
            detail = done.stderr.decode("utf-8", errors="replace").strip()
            raise SeedRepositoryError(f"git {arguments[0]} failed: {detail}")
        return done.stdout

    def committed_text(self, repo: str, relative: str) -> str | None:
        """The file's bytes at `HEAD`, decoded as UTF-8; `None` when `HEAD` holds no such path."""
        if not self._git(repo, "ls-tree", "-z", "HEAD", "--", relative):
            return None
        content = self._git(repo, "show", f"HEAD:{relative}")
        try:
            return content.decode("utf-8")
        except UnicodeDecodeError as error:
            raise SeedRepositoryError(f"{relative} at HEAD is not UTF-8: {error}") from error

    def staged_paths(self, repo: str) -> list[str]:
        """The repository-relative paths staged now."""
        listing = self._git(repo, "diff", "--cached", "--name-only", "--no-renames", "-z")
        return [path.decode("utf-8", errors="replace")
                for path in listing.split(b"\0") if path]

    def commit(self, *, repo: str, core_dir: str, relative: str, subject: str, body: str,
               directional: str) -> str | None:
        """Commit `relative` alone through the commit builder. `None` on success, else the
        refusal text: the builder's stderr, or that it could not be started."""
        command = [*builder_command(core_dir), "--repo", repo, "commit",
                   "--subject", subject, "--body", body, "--actor", _COMMIT_ACTOR,
                   "--directional", directional, "--surface", _COMMIT_SURFACE,
                   "--add", relative]
        try:
            done = subprocess.run(command, capture_output=True, text=True,
                                  timeout=_COMMIT_TIMEOUT_SECONDS)
        except (OSError, subprocess.SubprocessError) as error:
            return f"the commit builder could not be started: {error}"
        if done.returncode == 0:
            return None
        return (done.stderr.strip() or done.stdout.strip()
                or f"the commit builder exited {done.returncode}")


# --- the orchestrator ------------------------------------------------------------------------

_PROGRESS = "keeps the setup seed's checklist true to the definition documents on disk"
_COMMIT_SUBJECT = "definition-chain: re-check {project}'s setup seed checklist against the disk"
_COMMIT_BODY = (
    "Written by the definition chain, <CORE>/tools/chain.py, for project {project}. It re-checks "
    "the lines of {seed} it knows by name: the document lines, the EXPERIENCE line and the design "
    "run line. A box on one of those lines that reads neither [ ] nor [x] is left as it is. The "
    "box of any other line is left as it is too. A document's line reads [x] when the document is "
    "present with no companion open-issues file, and [ ] otherwise. The EXPERIENCE line follows "
    "its document lines, and the design run line is written [x], because the setup does not wait "
    "on the design run. No model ran. This commit holds the seed file alone, and only its boxes "
    "differ from the commit before it.")

_SEEDBED_UNREADABLE = ("{headline} — the setup seed's checklist was not re-checked: the seedbed "
                       "{seedbed} could not be read: {error}. This did not change the walk.")
_SEED_UNREADABLE = ("{headline} — the setup seed's checklist was not re-checked: {seed} could "
                    "not be read. This did not change the walk.")
_WRITE_FAILED = ("{headline} — the setup seed's checklist could not be written: {seed}: "
                 "{error}. This did not change the walk.")
_GIT_COULD_NOT_ANSWER = ("{headline} — the setup seed's re-checked checklist was not committed: "
                         "git could not answer for {seed}: {error}. The seed on disk holds the "
                         "re-checked boxes. This did not change the walk.")
_SOMETHING_ELSE_STAGED = ("{headline} — the setup seed's re-checked checklist was not committed: "
                          "other paths are staged in the instance repository: {staged}. The seed "
                          "on disk holds the re-checked boxes. The next re-check commits them "
                          "once nothing else is staged. This did not change the walk.")
_COMMIT_REFUSED = ("{headline} — the setup seed's re-checked checklist was not committed: the "
                   "commit was refused: {refusal}. The seed on disk holds the re-checked boxes. "
                   "This did not change the walk.")
_RECHECK_FAILED = ("{headline} — the setup seed's checklist re-check failed: {error}. This did "
                   "not change the walk.")
_MORE_THAN_BOXES = ("{headline} — the setup seed's re-checked checklist was not committed: "
                    "{seed} holds changes other than its boxes that are not committed. The chain "
                    "commits none of those changes. The seed on disk holds the re-checked "
                    "boxes. Commit or undo those changes, and a later re-check commits any box "
                    "still not committed. This did not change the walk.")


class SetupSeed:
    """Re-checks the setup seed's checklist from what the engine says is settled, and commits
    the result when only its boxes changed."""

    def __init__(self, *, files: SeedFiles, repository: SeedRepository, notifier):
        self.files = files
        self.repository = repository
        self.notifier = notifier

    def recheck(self, *, instance_root: str, project: str, core_dir: str, headline: str,
                settled: Mapping[str, bool]) -> None:
        """Set the seed's boxes from `settled` and commit them. Best-effort: it never raises,
        and it sends the owner at most one message, whatever goes wrong on the way."""
        try:
            message = self._recheck(instance_root, project, core_dir, headline, settled)
        except Exception as error:  # best-effort: a re-check must never stop the walk
            message = _RECHECK_FAILED.format(headline=headline, error=error)
        if message is None:
            return
        try:
            self.notifier.send(message)
        except Exception:  # the owner's channel failing is not the walk's failure
            return

    def finished(self, *, instance_root: str, project: str) -> str | None:
        """The seed's path relative to `instance_root` when the project's setup seed is
        finished, else `None`. Finished means all of: a seed is named by `find_seed`; its route
        items read finished (`every_line_ticked`); and
        the checked-out commit holds the seed's text exactly as the disk does.

        Best-effort: whatever goes wrong, a seed it cannot read included, answers `None`. It
        reads the seed once, sends the owner nothing, and writes and commits nothing."""
        try:
            path = find_seed(self.files, instance_root, project)
            if path is None:
                return None
            relative = os.path.relpath(path, instance_root)
            text = self.files.read(path)
            if text is None or not every_line_ticked(text):
                return None
            if self.repository.committed_text(instance_root, relative) != text:
                return None
            return relative
        except Exception:  # best-effort: a reading that fails answers "not finished"
            return None

    def _recheck(self, instance_root: str, project: str, core_dir: str, headline: str,
                 settled: Mapping[str, bool]) -> str | None:
        """The one message the re-check owes the owner, or `None` when it owes none."""
        try:
            path = find_seed(self.files, instance_root, project)
        except OSError as error:
            seedbed = f"system/projects/{project}/journey/nemawashi/"
            return _SEEDBED_UNREADABLE.format(headline=headline, seedbed=seedbed, error=error)
        if path is None:
            return None
        relative = os.path.relpath(path, instance_root)
        text = self.files.read(path)
        if text is None:
            return _SEED_UNREADABLE.format(headline=headline, seed=relative)
        rewritten = recheck_text(text, settled)
        if rewritten != text:
            try:
                self.files.write(path, rewritten)
            except OSError as error:
                return _WRITE_FAILED.format(headline=headline, seed=relative, error=error)
        try:
            return self._commit_decision(instance_root, project, core_dir, headline, settled,
                                         relative, rewritten)
        except SeedRepositoryError as error:
            return _GIT_COULD_NOT_ANSWER.format(headline=headline, seed=relative, error=error)

    def _commit_decision(self, instance_root: str, project: str, core_dir: str, headline: str,
                         settled: Mapping[str, bool], relative: str, on_disk: str) -> str | None:
        committed = self.repository.committed_text(instance_root, relative)
        if committed == on_disk:
            return None
        if committed is None or not only_boxes_differ(committed, on_disk, settled.keys()):
            return _MORE_THAN_BOXES.format(headline=headline, seed=relative)
        others = [path for path in self.repository.staged_paths(instance_root)
                  if path != relative]
        if others:
            return _SOMETHING_ELSE_STAGED.format(headline=headline, staged=", ".join(others))
        refusal = self.repository.commit(
            repo=instance_root, core_dir=core_dir, relative=relative,
            subject=_COMMIT_SUBJECT.format(project=project),
            body=_COMMIT_BODY.format(project=project, seed=relative),
            directional=self._directional(instance_root, project))
        if refusal is None:
            return None
        return _COMMIT_REFUSED.format(headline=headline, refusal=refusal)

    def _directional(self, instance_root: str, project: str) -> str:
        """The open station when exactly one station file stands at the root of the project's
        `journey/shukuba/`, else the project's finish line."""
        shukuba = os.path.join(instance_root, "system", "projects", project, "journey", "shukuba")
        stations = [name for name in self.files.list_dir(shukuba)
                    if name.endswith(".md") and name != _README
                    and self.files.is_file(os.path.join(shukuba, name))]
        if len(stations) == 1:
            return f"Shukuba: {stations[0][: -len('.md')]} — progress: {_PROGRESS}"
        return f"Finish-line: {project} — progress: {_PROGRESS}"
