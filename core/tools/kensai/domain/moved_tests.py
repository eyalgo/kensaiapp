"""The moved-tests judgment: a piece moved out of a production file takes its tests with it.

A commit moves a piece when a top-level definition a production file holds at the base and in the
last commit is gone from it in the commit, and a production file of the same language that the
base does not hold defines it. Its tests are the places the old file's test file names it
(`testing_doctrine.md`, "A moved piece's tests move with it"). A refusal names each test that
holds such a place, read from the test file's text: Python's own parser for Python, matched
brackets for the other languages. Nothing here reaches the machine but through the
`StagedChange` handed in.
"""

from __future__ import annotations

import ast
import re
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from pathlib import PurePosixPath
from types import MappingProxyType

from kensai.domain.code_quality.model import Population
from kensai.domain.mirror_tests import is_mirror_test, mirror_test_names
from kensai.domain.size_guard import Reading
from kensai.domain.staged_change import ChangedSource, StagedChange
from kensai.domain.top_level_names import defined_names, names_in_source_order

__all__ = ["judge"]

__version__ = "1.1.0"

_MOVE = "{old_file}: this {judged} moves {moved} out of this file into {new_file}."
_STILL_NAMES = "{old_test_file} still names {still_named} in {tests}."
_NAMED_AT_BASE = "{old_test_file} named {moved} at the base in {tests}."
_INTO_THE_TEST_FILE = (
    "Those tests move, every assertion unchanged, into the test file named {new_test_names}."
)
_INTO_NO_TEST_FILE = (
    "Those tests move, every assertion unchanged, into a test file named {new_test_names}, which "
    "this {judged} neither creates nor changes."
)
# A file that stands for its folder, so the module is imported by the folder's name.
_FOLDER_MODULES = frozenset({"__init__", "index", "mod"})
_SCRIPT_STRINGS = r""""(?:\\.|[^"\\\n])*"|'(?:\\.|[^'\\\n])*'|`(?:\\.|[^`\\])*`"""
_COMMENTS = r"//[^\n]*|/\*[\s\S]*?\*/"
# What may hold a bracket that closes nothing. A Rust `'` opens one character or a lifetime.
_SCRIPT_OPAQUE = re.compile(f"{_COMMENTS}|{_SCRIPT_STRINGS}")
_RUST_OPAQUE = re.compile(
    _COMMENTS + r"""|r(#*)"[\s\S]*?"\1|"(?:\\.|[^"\\])*"|'(?:\\[^'\n]+|[^'\\\n])'""")
_SWIFT_OPAQUE = re.compile(_COMMENTS + r'|"""[\s\S]*?"""|"(?:\\.|[^"\\\n])*"')
_SCRIPT_TEST = re.compile(
    r"(?<![\w$.])(?:it|test)(?:\.(?:only|skip|concurrent|failing|todo))*[ \t]*(?P<open>\()\s*"
    r"""(?P<quote>['"`])(?P<name>(?:\\.|(?!(?P=quote))[^\\\n])*)(?P=quote)""")
_RUST_TEST = re.compile(
    r"#\[(?:\w+::)*test\b[^\]]*\]\s*(?:#\[[^\]]*\]\s*)*(?:pub(?:\([^)]*\))?\s+)?"
    r"(?:async\s+)?fn\s+(?P<name>\w+)[^{;]*(?P<open>\{)")
_SWIFT_TEST = re.compile(
    r"(?:@Test\b(?:\([^)]*\))?\s+(?:\w+\s+)*func\s+(?P<marked>\w+)|\bfunc\s+(?P<name>test\w*))"
    r"[^{;]*(?P<open>\{)")
_BRACKET_TESTS = MappingProxyType({
    "JavaScript": (_SCRIPT_TEST, _SCRIPT_OPAQUE),
    "TypeScript": (_SCRIPT_TEST, _SCRIPT_OPAQUE),
    "Rust": (_RUST_TEST, _RUST_OPAQUE),
    "Swift": (_SWIFT_TEST, _SWIFT_OPAQUE),
})
_CLOSERS = MappingProxyType({"(": ")", "{": "}"})


@dataclass(frozen=True)
class _Move:
    """The names that left `old` for `new`, in the order `old` defined them at the base."""

    old: ChangedSource
    new: ChangedSource
    names: tuple[str, ...]


@dataclass(frozen=True)
class _Naming:
    """A test file's text, and where it names each moved piece it names."""

    path: str
    text: str
    places: Mapping[str, list[int]]


@dataclass(frozen=True)
class _Span:
    """The lines one test takes up, first and last, counted from 1."""

    first: int
    last: int
    name: str


def judge(change: StagedChange, reading: Reading = Reading.COMMIT) -> list[str]:
    """Return one line for each refused move of the commit's own, by old file then new file.

    `reading` words the lines for a commit or for a branch, whose every move is its own.

    A move is refused when the old file's test file named a moved piece at the base and still
    names it in the commit, or when the commit creates or changes no test file of the new file.
    The line names the tests to move.
    `ConfigurationError` and `GitError` as `change` raises them.
    """
    changed_tests = _changed_tests(change)
    lines = (_refusal(change, move, changed_tests, reading) for move in _moves(change))
    return [line for line in lines if line]


def _moves(change: StagedChange) -> Iterable[_Move]:
    production = [s for s in change.sources if s.population is Population.PRODUCTION]
    created = [s for s in production if s.path not in change.base_paths]
    if not created:
        return
    added = {s.path: defined_names(s.language, change.text(s.path)) for s in created}
    for old in production:
        held_by = change.base_paths & change.last_paths & change.paths
        if old.path not in held_by:
            continue
        kept = defined_names(old.language, change.text(old.path))
        held_last = defined_names(old.language, change.last_text(old.path))
        gone = [
            name for name in names_in_source_order(old.language, change.base_text(old.path))
            if name in held_last and name not in kept
        ]
        for new in created:
            names = tuple(name for name in gone if name in added[new.path])
            if new.language == old.language and names:
                yield _Move(old, new, names)


def _changed_tests(change: StagedChange) -> list[str]:
    """The test files the commit creates or changes, one moved byte for byte among them."""
    changed = {source.path for source in change.sources} | (change.paths - change.base_paths)
    return [path for path in sorted(changed & change.paths) if _is_test(change, path)]


def _is_test(change: StagedChange, path: str) -> bool:
    source = change.classify(path)
    return source is not None and source.population is Population.TEST


def _old_tests(change: StagedChange, old: ChangedSource) -> list[str]:
    """The base's test files that mirror the old file.

    Where one carries the folder's name too, the plain name was taken by another module's test
    file, so only the ones with the folder's name are this file's.
    """
    mirrors = [
        path for path in sorted(change.base_paths)
        if is_mirror_test(path, old.path, old.language) and _is_test(change, path)
    ]
    if old.language != "Python":
        return mirrors
    subject = PurePosixPath(old.path)
    with_folder = f"test_{subject.parent.name}_{subject.stem}.py"
    return [path for path in mirrors if PurePosixPath(path).name == with_folder] or mirrors


def _refusal(
    change: StagedChange, move: _Move, changed_tests: Sequence[str], reading: Reading
) -> str | None:
    """The line that refuses the move; None when it is not refused."""
    module = _module_name(move.old.path)
    at_base: list[_Naming] = []
    left: list[_Naming] = []
    for path in _old_tests(change, move.old):
        before = _naming(path, change.base_text(path), move.names, module)
        if not before.places:
            continue
        at_base.append(before)
        now = _naming(path, change.text(path) or "", tuple(before.places), module)
        if now.places:
            left.append(now)
    if not at_base:
        return None
    has_new_test = any(
        is_mirror_test(path, move.new.path, move.new.language) for path in changed_tests
    )
    if has_new_test and not left:
        return None
    moved = [name for name in move.names if any(name in naming.places for naming in at_base)]
    closing = _INTO_THE_TEST_FILE if has_new_test else _INTO_NO_TEST_FILE
    return " ".join((
        _MOVE.format(
            old_file=move.old.path, judged=reading.value, moved=", ".join(moved),
            new_file=move.new.path,
        ),
        *_test_file_sentences(move, left, at_base),
        closing.format(new_test_names=_new_test_names(move.new), judged=reading.value),
    ))


def _test_file_sentences(
    move: _Move, left: Sequence[_Naming], at_base: Sequence[_Naming]
) -> Iterable[str]:
    """One sentence for each old test file holding the tests: as it is, else as it was."""
    words = _STILL_NAMES if left else _NAMED_AT_BASE
    for naming in left or at_base:
        pieces = ", ".join(name for name in move.names if name in naming.places)
        yield words.format(
            old_test_file=naming.path, still_named=pieces, moved=pieces,
            tests=", ".join(_tests_naming(move.old.language, naming)),
        )


def _tests_naming(language: str, naming: _Naming) -> list[str]:
    """Each test that holds a mention, in the file's order, then each mention outside them all."""
    offsets = (offset for places in naming.places.values() for offset in places)
    lines = sorted({naming.text.count("\n", 0, offset) + 1 for offset in offsets})
    spans = sorted(_test_spans(language, naming.text), key=lambda span: span.first)
    named = [
        span.name for span in spans if any(span.first <= line <= span.last for line in lines)
    ]
    outside = [
        f"line {line}" for line in lines
        if not any(span.first <= line <= span.last for span in spans)
    ]
    return [*dict.fromkeys(named), *outside]


def _test_spans(language: str, text: str) -> list[_Span]:
    if language == "Python":
        return _python_tests(text)
    form, opaque = _BRACKET_TESTS[language]
    return _bracketed_tests(text, form, opaque)


def _python_tests(text: str) -> list[_Span]:
    """The functions and methods whose name begins `test`; none in a file Python cannot parse."""
    try:
        tree = ast.parse(text)
    except (SyntaxError, ValueError):
        return []
    return [
        _Span(
            min(item.lineno for item in (node, *node.decorator_list)), node.end_lineno, node.name)
        for node in ast.walk(tree)
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))
        and node.name.startswith("test")
    ]


def _bracketed_tests(text: str, form: re.Pattern, opaque: re.Pattern) -> list[_Span]:
    """Each test `form` opens, through the bracket that closes it."""
    # Blanked to the same length, so an offset in `bare` is one in `text`.
    bare = opaque.sub(lambda found: re.sub(r"[^\n]", " ", found.group()), text)
    spans = []
    for match in form.finditer(text):
        start = match.start("open")
        end = _closing_bracket(bare, start)
        if bare[start] == text[start] and end is not None:
            name = next(
                match.group(key) for key in ("name", "marked")
                if key in form.groupindex and match.group(key) is not None
            )
            spans.append(_Span(
                text.count("\n", 0, match.start()) + 1, text.count("\n", 0, end) + 1, name))
    return spans


def _closing_bracket(bare: str, start: int) -> int | None:
    opener = bare[start:start + 1]
    if opener not in _CLOSERS:
        return None
    depth = 0
    for offset in range(start, len(bare)):
        if bare[offset] == opener:
            depth += 1
        elif bare[offset] == _CLOSERS[opener]:
            depth -= 1
            if depth == 0:
                return offset
    return None


def _new_test_names(new: ChangedSource) -> str:
    # Never None here: only a language with a top-level form gives a move, and Shell has none.
    mirror = mirror_test_names(new.path, new.language)
    return mirror.rust_path or " or ".join(mirror.names)


def _module_name(path: str) -> str:
    subject = PurePosixPath(path)
    return subject.parent.name if subject.stem in _FOLDER_MODULES else subject.stem


def _naming(path: str, text: str, names: Sequence[str], module: str) -> _Naming:
    """Where `text` names each of `names`, bare, or through the module or an alias of it."""
    qualifiers = {module} | _aliases(text, module)
    places = {name: list(_mentions(text, name, qualifiers)) for name in names}
    return _Naming(path, text, {name: found for name, found in places.items() if found})


def _mentions(text: str, name: str, qualifiers: set[str]) -> Iterable[int]:
    for match in re.finditer(rf"(?<![\w$]){re.escape(name)}(?![\w$])", text):
        start = match.start()
        # The qualifier is looked for on the name's own line: no file needs reading back further.
        head = text[text.rfind("\n", 0, start) + 1:start]
        qualified = re.search(r"([\w$]*)(?:(?<!\.\.)\.|::)$", head)
        if qualified is None or qualified.group(1) in qualifiers:
            yield start


def _aliases(text: str, module: str) -> set[str]:
    """The names an import line of `text` binds to the module."""
    escaped = re.escape(module)
    clauses = re.findall(
        r"^[ \t]*(?:from[ \t]+[\w.]+[ \t]+)?(?:import|use)[ \t]+(\([^)]*\)|[^\n]*)",
        text, re.MULTILINE,
    )
    renamed = rf"(?<![\w$])(?:\w+(?:\.|::))*{escaped}[ \t]+as[ \t]+(\w+)"
    aliases = {alias for clause in clauses for alias in re.findall(renamed, clause)}
    namespace = (
        r"import[ \t]+\*[ \t]+as[ \t]+([\w$]+)[ \t]+from[ \t]+"
        rf"['\"](?:[^'\"]*/)?{escaped}(?:\.[cm]?[jt]sx?)?['\"]"
    )
    return aliases | set(re.findall(namespace, text))
