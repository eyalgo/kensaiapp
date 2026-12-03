#!/usr/bin/env python3
"""A test reads nothing of the machine it runs on — the commit-time half of that rule.

**The rule** is `core/doctrine/engineering/testing_doctrine.md` § *A test reads nothing of the
machine it runs on*: a test reads only what is committed beside it or what it makes itself. This
file is one of the two places that hold it. The other is guard 7 of `pytest_guardrails.py`, which
gives every Python test an empty home while it runs. This one reads the test files a commit carries,
in any language, and refuses the commit when one names the machine.

**This file also holds a second rule, for kensaiapp's own Python tests**: a test does not patch the
code it tests, and below end-to-end it builds no bare mock. That rule is
`core/doctrine/engineering/testing_doctrine.md` § *Below end-to-end, a test's double is the
language's checked library mock*, with the bullet in the same file *Reach a collaborator through a
seam; never patch the subject*. The `patch` and `bare-mock` kinds below are its hits.

**Why a check and not a note.** The rule was first written down only as a note to the model, and
it was broken again (the owner's call, 2026-10-29). A rule with no surface does not fire; this is
the surface. It runs from `core/githooks/pre-commit`,
which every instance on this host and every pinned run routes its commits through, whichever repo
the commit lands in.

**What counts as a hit — six kinds, a line reported once.**

- `home-path`: the home folder of the machine running the check, written out — in code, a comment
  or recorded data alike, since the path itself is the owner's. Read off the machine at run time,
  so the check names no one's home itself and catches whoever's is running it. A *made-up* home
  (`/Users/someone/.env`, the input of a test of a guard that refuses home reads) is not a hit:
  measured 2026-10-29, such lines outnumber real leaks across this host, its satellites and their
  products, and every committer's own home is checked by their own commit.
- `home-lookup`: code asking for the home — `Path.home()`, `expanduser(`, `expandvars(`, a read of
  `HOME` or `USERPROFILE` from the environment, and the same in JavaScript, Rust, Go and Swift. In
  a shell test, `$HOME` and a leading `~/` are reads too, unless the file sets `HOME` itself. A
  test that sets `HOME` to a folder it made is not a hit: the patterns match reads, not writes.
- `private-project`: a `system/projects/<name>/…` path that is on disk in the committing repo,
  where `<name>` is one of its projects, from a test outside `system/`. A test under `system/` is
  the instance's own check of its own tree and reads what is committed beside it; a test anywhere
  else — a vendored one under `core/`, `skills/` or `.claude/`, which a satellite runs without this
  instance's projects — that names a real path there depends on a folder no other copy has, even
  when it only parses the text. A made-up path under a real project's name (`…/x.md`) is not on
  disk and is not a hit.
- `commit`: a hex token that names a real commit of the committing repo, in a code file. A test
  that hands a commit to git passes only in a clone that carries that history; a made-up SHA names
  no commit. Recorded data (`.json`, `.txt` and the like) that carries the commit a capture was
  taken at reads nothing, and is not a hit.
- `patch`: code that patches a name, putting a double in its place. It is the `patch` of
  `unittest.mock`, or of the `mock` package, in any form (`patch`, `patch.object`, `patch.dict`,
  `patch.multiple`), as a call, a decorator or a reference, whatever it is aimed at. The import line
  that binds a name to that `patch` is a hit too. So is `monkeypatch.setattr` or
  `monkeypatch.delattr` aimed at a module outside `testing/`. Such a call's target is read off how
  the file binds its leading name: a dotted string names its module, and an imported name names the
  module its import statement names. A target the file's text does not settle is read as outside
  `testing/`. A name the file defines, a fixture or argument the test receives, `self` or a builtin
  is not a module, and a call aimed at one is not a hit. No other method of `monkeypatch` is a hit,
  so `monkeypatch.setenv` still sets the environment a process inherits.
- `bare-mock`: a call to `Mock` or `MagicMock` of `unittest.mock`, or of the `mock` package, with no
  spec. A call has a spec when it passes a first positional argument that is not unpacked with `*`
  or `**`, or a `spec` or `spec_set` keyword. `create_autospec(…)` is never a hit. The hit is the
  line the class's name stands on.

**Comments and Python docstrings are not read for `home-lookup`, `private-project` and `commit`.**
A comment that cites a commit, a project's record or `Path.home()` reads none of them. `$HOME` and
`~/` in a Python or JavaScript string are text, not reads — tests of path expansion and of the
guards that refuse home reads carry them as data — so they are left to the run-time guards, which
see the difference.

**The last two kinds read only kensaiapp's own Python tests in the host.** The host is a repository
whose top level holds the folder `core/tools/testing/`. In it, `patch` and `bare-mock` read a test
file whose name ends in `.py` and whose path sits under `core/`, `.claude/`, `skills/` or
`system/`. Any other test file is read by the first four kinds alone: one under `products/`, one in
a repository that is not the host (a satellite's or a product's own included), or one in another
language. The two kinds read the file's parsed code, so a form written in a comment, a docstring or
a string literal is not a hit. Where Python cannot parse the file, they read instead each line that
is not a whole-line comment, as text, and read no target or argument there. The line excuse below
clears them as it clears the first four.

**What is a test file.** A path under a `test/`, `tests/`, `__tests__/` or `spec/` folder, or a file
named as a test in the languages the packets cover: `test_*`, `*_test.*`, `*.test.*`, `*.spec.*`,
`conftest.py`, `*Test.swift`, `*Tests.swift`, `*.bats`, and a helper shared by tests,
`*test_support*`.

**The whole staged file is read, not only the lines the commit changes** — the ratchet
`written_forward.py` already applies: a file is clean once whoever stages it next cleans it. The
refusal says so, and says how a line is excused, because the person it stops may not have written
the line it names.

**An exception is written on the line it excuses, with its reason**: `test-isolation: allowed —
<reason>`, in the line's own comment syntax. A line whose home lookup is the *text* a test feeds to
a checker, or a test whose subject is the home guard itself, reads nothing of the machine; the
marker says so where a reader of that line sees it. It is not a central list, as
`check_vendor_neutrality.py`'s is, because this check reads every repository a commit lands in —
a product's own repo included — and a list in `core/` naming a product's files is the leak that
check exists to stop. A marker with no reason excuses nothing.
"""

from __future__ import annotations

import argparse
import ast
import io
import re
import subprocess
import tokenize
import sys
import warnings
from collections.abc import Callable, Iterable
from dataclasses import dataclass
from pathlib import Path

__version__ = "1.4.1"

EXCUSE = re.compile(r"test-isolation: allowed (—|--|-) *\S")

TEST_FILE = re.compile(
    r"(^|/)(tests?|__tests__|spec)/"
    r"|(^|/)test_[^/]*$"
    r"|_test\.[A-Za-z]+$"
    r"|\.(test|spec)\.[A-Za-z]+$"
    r"|(^|/)conftest\.py$"
    r"|test_support[^/]*$"
    r"|Tests?\.swift$"
    r"|\.bats$"
)

HOME_LOOKUP = re.compile(
    r"Path\.home\(\)"
    r"|expanduser\("
    r"|environ\.get\(\s*[\"']HOME[\"']"
    r"|environ\[\s*[\"']HOME[\"']\s*\](?!\s*=[^=])"
    r"|getenv\(\s*[\"']HOME[\"']"
    r"|environ\.get\(\s*[\"']USERPROFILE[\"']"
    r"|environ\[\s*[\"']USERPROFILE[\"']\s*\](?!\s*=[^=])"
    r"|getenv\(\s*[\"']USERPROFILE[\"']"
    r"|expandvars\("
    r"|process\.env\.(HOME|USERPROFILE)\b"
    r"|process\.env\[\s*[\"'](HOME|USERPROFILE)[\"']\s*\](?!\s*=[^=])"
    r"|homedir\(\)"
    r"|home_dir\(\)"
    r"|env::var(_os)?\(\s*\"HOME\""
    r"|UserHomeDir\(\)"
    r"|homeDirectoryForCurrentUser"
    r"|NSHomeDirectory\(\)"
)

SHELL_FILE = re.compile(r"\.(sh|bash|bats)$")
SHELL_HOME_READ = re.compile(r"\$\{?HOME\b|(^|[\s=:\"'(])~/")
SHELL_SETS_HOME = re.compile(r"(^|[\s;])(export\s+)?HOME=", re.MULTILINE)

# The files a commit ID could be handed to git from. Anything else under a test folder is recorded
# data, and a commit in it records where a capture was taken.
CODE_FILE = re.compile(r"\.(py|sh|bash|bats|js|mjs|cjs|jsx|ts|tsx|rs|swift|go|rb)$")

PROJECT_PATH = re.compile(r"system/projects/([A-Za-z0-9_.-]+)((?:/[A-Za-z0-9_.@-]+)*)")

# Seven to forty hex characters holding a digit and a letter: a SHA, full or abbreviated. Read on
# code with its comments removed, so a citation in a comment is never seen. Whether it names a
# commit is asked of the repo, never guessed from the shape.
HEX_TOKEN = re.compile(
    r"(?<![0-9A-Za-z_`])(?=[0-9a-f]*[a-f])(?=[0-9a-f]*[0-9])[0-9a-f]{7,40}(?![0-9A-Za-z_`])"
)
# Where a SHA is handed to git rather than cited in a sentence: the whole of a string
# (`BASE = "<sha>"`), or touching a revision operator or an option's `=` (`"<sha>..HEAD"`,
# `"--base=<sha>"`, `"<sha>^"`, `"<sha>:path"`), or on a line that runs git. A SHA in the middle of a
# prose string — an expected message citing where a change landed — reads nothing.
def _handed_to_git(line: str, token: str) -> bool:
    for match in re.finditer(rf"(?<![0-9A-Za-z_`]){token}(?![0-9A-Za-z_`])", line):
        before, after = line[: match.start()], line[match.end():]
        if before[-1:] in "\"'" and after[:1] in "\"'":
            return True
        if before.endswith(("=", "..", "@", "~")) or after.startswith(("..", "^", "~", ":", "@")):
            return True
    return bool(re.search(r"\bgit\b", line))
FULL_LINE_COMMENT = re.compile(r"^\s*(#|//|/\*|\*|--)")


@dataclass(frozen=True)
class Hit:
    path: str
    line: int
    kind: str
    text: str


def is_test_file(relative: str) -> bool:
    return bool(TEST_FILE.search(relative))


def _ends_a_line(char: str) -> bool:
    """Whether `str.splitlines` ends a line at `char`."""
    return char.splitlines() == [""]


def _python_code(text: str) -> list[str] | None:
    """`text`'s lines with every comment and docstring blanked, or `None` when it does not
    tokenize. A docstring is a string standing alone as a statement."""
    blank: list[tuple[tuple[int, int], tuple[int, int]]] = []
    try:
        tokens = list(tokenize.generate_tokens(io.StringIO(text).readline))
    except (tokenize.TokenError, SyntaxError, IndentationError):
        return None
    starts = {tokenize.NEWLINE, tokenize.INDENT, tokenize.DEDENT, tokenize.ENCODING}
    skip = {tokenize.NL, tokenize.COMMENT}
    significant = [t for t in tokens if t.type not in skip]
    for index, token in enumerate(significant):
        if token.type == tokenize.STRING:
            before = significant[index - 1].type if index else tokenize.NEWLINE
            after = significant[index + 1].type if index + 1 < len(significant) else tokenize.NEWLINE
            if before in starts and after in (tokenize.NEWLINE, tokenize.ENDMARKER):
                blank.append((token.start, token.end))
    blank.extend((t.start, t.end) for t in tokens if t.type == tokenize.COMMENT)
    # Cut at `\n`, `\r\n` and `\r`, where a token's row ends for every text the checker reads: both
    # of its reads turn a lone `\r` into `\n`, and `tokenize` here would not end a row at one.
    # `splitlines` also ends a line at a form feed or `\u2028`, among others, so it cuts only the
    # blanked result.
    out = [list(line) for line in io.StringIO(text, newline="")]
    for (row, col), (end_row, end_col) in blank:
        for r in range(row, end_row + 1):
            if r - 1 >= len(out):
                break
            first = col if r == row else 0
            last = end_col if r == end_row else len(out[r - 1])
            for c in range(first, min(last, len(out[r - 1]))):
                if not _ends_a_line(out[r - 1][c]):
                    out[r - 1][c] = " "
    return "".join("".join(chars) for chars in out).splitlines()


def code_lines(path: str, text: str) -> list[str]:
    """The lines of `text` as code: comments (and, in Python, docstrings) blanked, so what is
    matched is what runs. Line numbers are kept."""
    lines = text.splitlines()
    if path.endswith(".py"):
        lines = _python_code(text) or lines
    # A whole-line comment is blanked after the Python pass too: a script a test holds in a string
    # (a shell stub, a hook) carries its own comments, and they read nothing either.
    return ["" if FULL_LINE_COMMENT.match(line) else line for line in lines]


# The libraries whose `patch` and mock classes the patching kinds read: the standard library's
# `unittest.mock` and the `mock` package that backports it.
MOCK_MODULES = ("unittest.mock", "mock")
# The mock classes whose call with no spec is a `bare-mock` hit.
MOCK_CLASSES = ("Mock", "MagicMock")
# Where Python cannot parse the file, the text spellings of a `patch` hit, and the pattern of a
# `bare-mock` hit: `Mock(` or `MagicMock(` where the character before it does not continue a name.
PATCH_SPELLINGS = ("mock.patch", "patch.object", "monkeypatch.setattr(", "monkeypatch.delattr(")
BARE_MOCK_TEXT = re.compile(r"(?<![A-Za-z0-9_])(Mock|MagicMock)\(")
WHOLE_LINE_COMMENT = re.compile(r"^\s*#")
# The patching kinds read only kensaiapp's own Python tests, in the host: the repository whose top
# level holds this folder.
HOST_FOLDER = "core/tools/testing"
PATCHING_ROOTS = ("core/", ".claude/", "skills/", "system/")


def _parse(text: str) -> ast.Module | None:
    """`text` as Python code, or `None` when it does not parse. Parsing a file that holds an invalid
    escape sequence makes Python write a `SyntaxWarning` to stderr, which a refusal must not carry."""
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        try:
            return ast.parse(text)
        except (SyntaxError, ValueError):  # ValueError: a null byte
            return None


def _dotted(node: ast.expr) -> str:
    """`a.b.c` for a chain of names and attributes, and `""` for anything else."""
    parts: list[str] = []
    while isinstance(node, ast.Attribute):
        parts.append(node.attr)
        node = node.value
    if not isinstance(node, ast.Name):
        return ""
    return ".".join([node.id, *reversed(parts)])


@dataclass
class _Bindings:
    """What the file's import statements bind, read by name across the whole file and not by scope."""

    patch_names: set[str]  # names bound to the `patch` of `unittest.mock` or `mock`
    mock_names: set[str]  # names bound to the `unittest.mock` or `mock` module
    class_names: set[str]  # names bound to `Mock` or `MagicMock` of that module
    alias_at: set[tuple[int, int]]  # where each import alias that binds `patch` stands
    modules: dict[str, str]  # every import-bound name, to the module its statement names


def _bindings(tree: ast.Module) -> _Bindings:
    found = _Bindings(
        patch_names=set(), mock_names=set(), class_names=set(), alias_at=set(), modules={}
    )
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                # `import a.b as x` binds `x` to `a.b`; `import a.b` binds `a` to `a`.
                found.modules[alias.asname or alias.name.split(".")[0]] = (
                    alias.name if alias.asname else alias.name.split(".")[0]
                )
                if alias.name in MOCK_MODULES:
                    found.mock_names.add(alias.asname or alias.name)
        elif isinstance(node, ast.ImportFrom):
            # A relative import's module is its dots and name: text that never names `testing`.
            module = "." * node.level + (node.module or "")
            for alias in node.names:
                bound = alias.asname or alias.name
                if alias.name != "*":
                    found.modules[bound] = module
                if node.level:
                    continue
                if node.module in MOCK_MODULES and alias.name == "patch":
                    found.patch_names.add(bound)
                    found.alias_at.add((alias.lineno, alias.col_offset))
                elif node.module in MOCK_MODULES and alias.name in MOCK_CLASSES:
                    found.class_names.add(bound)
                elif node.module in MOCK_MODULES and alias.name == "*":
                    found.patch_names.add("patch")
                    found.class_names.update(MOCK_CLASSES)
                elif f"{node.module}.{alias.name}" in MOCK_MODULES:  # `from unittest import mock`
                    found.mock_names.add(bound)
    return found


def _is_outside_testing(call: ast.Call, bound: _Bindings) -> bool:
    """Whether a `monkeypatch.setattr` or `monkeypatch.delattr` call is aimed outside `testing/`. A
    target the file's text does not settle is outside; a name that is no module is aimed at nothing."""
    keywords = {k.arg: k.value for k in call.keywords}
    if any(isinstance(a, ast.Starred) for a in call.args) or None in keywords:
        return True
    # pytest's own signatures: `setattr(target, name, value=notset)` and `delattr(target, name=notset)`.
    # With the last argument left out the target is a dotted string, which a variable can hold.
    if call.func.attr == "setattr":
        string_form = len(call.args) <= 2 and "value" not in keywords
    else:
        string_form = len(call.args) <= 1 and "name" not in keywords
    target = call.args[0] if call.args else keywords.get("target")
    if target is None or isinstance(target, ast.JoinedStr):
        return True
    if isinstance(target, ast.Constant) and isinstance(target.value, str):
        return target.value.split(".")[0] != "testing"
    if string_form:
        return True
    while isinstance(target, (ast.Attribute, ast.Subscript)):
        target = target.value
    if not isinstance(target, ast.Name):
        return True
    if target.id == "testing":
        return False
    module = bound.modules.get(target.id)
    return module is not None and module.split(".")[0] != "testing"


_Number = Callable[[int, int], int]
# What ends a line for `str.splitlines`, by which `scan_text` reports a hit, and not for Python.
_SPLITLINES_ONLY = re.compile(rb"[\x0b\x0c\x1c-\x1e]|\xc2\x85|\xe2\x80[\xa8\xa9]")


def _line_numbers(text: str) -> _Number:
    """Maps a position `ast` gives, a line and a UTF-8 byte offset, to its `splitlines` line."""
    data = text.encode("utf-8")
    starts = [0, *(match.end() for match in re.finditer(rb"\r\n|\r|\n", data))]
    return lambda line, at: line + len(_SPLITLINES_ONLY.findall(data, 0, starts[line - 1] + at))


def _monkeypatch_lines(tree: ast.Module, bound: _Bindings, number: _Number) -> set[int]:
    """The lines where `monkeypatch.setattr` or `monkeypatch.delattr` is called on a target outside `testing/`."""
    return {
        number(node.func.value.lineno, node.func.value.col_offset)
        for node in ast.walk(tree)
        if isinstance(node, ast.Call)
        and isinstance(node.func, ast.Attribute)
        and node.func.attr in ("setattr", "delattr")
        and isinstance(node.func.value, ast.Name)
        and node.func.value.id == "monkeypatch"
        and _is_outside_testing(node, bound)
    }


def _of_mock(node: ast.Attribute, bound: _Bindings) -> bool:
    """Whether the attribute is read off the `unittest.mock` or `mock` module: a dotted name that
    has `mock` before the attribute, or an attribute of a name an import binds to the module."""
    parent = _dotted(node.value)
    return parent == "mock" or parent.endswith(".mock") or parent in bound.mock_names


def _patch_lines(tree: ast.Module, bound: _Bindings, number: _Number) -> set[int]:
    """The lines whose code reaches the `patch` of `unittest.mock` or `mock`."""
    lines = {number(*at) for at in bound.alias_at}
    for node in ast.walk(tree):
        if isinstance(node, ast.Name) and node.id in bound.patch_names:
            lines.add(number(node.lineno, node.col_offset))
        elif isinstance(node, ast.Attribute):
            if node.attr == "patch" and _of_mock(node, bound):
                lines.add(number(node.end_lineno, node.end_col_offset - len(node.attr)))
            elif node.attr == "object" and isinstance(node.value, ast.Name) and node.value.id == "patch":
                lines.add(number(node.value.lineno, node.value.col_offset))
    return lines


def _bare_mock_lines(tree: ast.Module, bound: _Bindings, number: _Number) -> set[int]:
    """The lines where `Mock` or `MagicMock` of `unittest.mock` or `mock` is called with no spec: no
    first positional argument that is not unpacked, and no `spec` or `spec_set` keyword."""
    lines: set[int] = set()
    for node in ast.walk(tree):
        if not isinstance(node, ast.Call):
            continue
        func = node.func
        if isinstance(func, ast.Name) and func.id in bound.class_names:
            line = number(func.lineno, func.col_offset)
        elif isinstance(func, ast.Attribute) and func.attr in MOCK_CLASSES and _of_mock(func, bound):
            line = number(func.end_lineno, func.end_col_offset - len(func.attr))
        else:
            continue
        has_spec = (node.args and not isinstance(node.args[0], ast.Starred)) or any(
            k.arg in ("spec", "spec_set") for k in node.keywords
        )
        if not has_spec:
            lines.add(line)
    return lines


def _non_comment_lines(text: str) -> Iterable[tuple[int, str]]:
    return (
        (number, line)
        for number, line in enumerate(text.splitlines(), start=1)
        if not WHOLE_LINE_COMMENT.match(line)
    )


def patching_kinds(text: str) -> dict[int, list[str]]:
    """The patching kinds each line of the Python file `text` carries, by line number; a line with
    none is absent. Reads the file's code, so a form in a comment, a docstring or a string is never
    a hit. Where the text does not parse, each line that is not a whole-line comment is read as text."""
    tree = _parse(text)
    if tree is None:
        patch = {n for n, line in _non_comment_lines(text) if any(s in line for s in PATCH_SPELLINGS)}
        bare = {n for n, line in _non_comment_lines(text) if BARE_MOCK_TEXT.search(line)}
    else:
        bound, number = _bindings(tree), _line_numbers(text)
        patch = _patch_lines(tree, bound, number) | _monkeypatch_lines(tree, bound, number)
        bare = _bare_mock_lines(tree, bound, number)
    return {
        number: [kind for kind, lines in (("patch", patch), ("bare-mock", bare)) if number in lines]
        for number in sorted(patch | bare)
    }


def scan_text(
    path: str,
    text: str,
    *,
    home: str,
    projects: set[str],
    exists: Callable[[str], bool],
    commits: Callable[[Iterable[str]], set[str]],
    host: bool,
) -> list[Hit]:
    """Every line of the test file `path` that names the machine, and, where `host` holds and `path`
    is a Python file under one of `PATCHING_ROOTS`, every line that patches or builds a bare mock.
    `exists` answers whether a repo-relative path is on disk; `commits` is handed every quoted
    SHA-shaped token in the file at once and answers which of them are real commits."""
    lines = text.splitlines()
    code = code_lines(path, text)
    is_code = bool(CODE_FILE.search(path))
    tokens = {token for line in code for token in HEX_TOKEN.findall(line)} if is_code else set()
    real_commits = commits(tokens) if tokens else set()
    reads_projects = not path.startswith("system/")
    shell_reads_home = bool(SHELL_FILE.search(path)) and not SHELL_SETS_HOME.search(text)
    reads_patching = host and path.endswith(".py") and path.startswith(PATCHING_ROOTS)
    patching = patching_kinds(text) if reads_patching else {}

    hits: list[Hit] = []
    for number, (line, run) in enumerate(zip(lines, code), start=1):
        kinds = []
        if home and home in line:
            kinds.append("home-path")
        if HOME_LOOKUP.search(run) or (shell_reads_home and SHELL_HOME_READ.search(run)):
            kinds.append("home-lookup")
        if reads_projects and any(
            name in projects and exists(f"system/projects/{name}{rest}")
            for name, rest in PROJECT_PATH.findall(run)
        ):
            kinds.append("private-project")
        if any(_handed_to_git(run, token) for token in real_commits.intersection(HEX_TOKEN.findall(run))):
            kinds.append("commit")
        kinds.extend(patching.get(number, ()))
        if kinds and not EXCUSE.search(line):
            hits.append(Hit(path=path, line=number, kind="+".join(kinds), text=line.strip()))
    return hits



class Repo:
    """The committing repository, read through git."""

    def __init__(self, root: Path) -> None:
        self.root = root

    def _git(self, *args: str, stdin: str | None = None) -> str:
        return subprocess.run(
            ["git", "-C", str(self.root), *args],
            input=stdin,
            capture_output=True,
            text=True,
            check=True,
        ).stdout

    def staged_files(self) -> list[str]:
        """Files added, copied or modified in the index. `--no-renames`, so a rename's new half is
        read on its own (`written_forward.py` makes the same choice)."""
        out = self._git("diff", "--cached", "--name-only", "--diff-filter=ACM", "--no-renames", "-z")
        return [p for p in out.split("\0") if p]

    def tracked_files(self) -> list[str]:
        return [p for p in self._git("ls-files", "-z").split("\0") if p]

    def staged_text(self, relative: str) -> str:
        return self._git("show", f":{relative}")

    def tree_text(self, relative: str) -> str:
        return (self.root / relative).read_text(encoding="utf-8")

    def projects(self) -> set[str]:
        folder = self.root / "system" / "projects"
        return {p.name for p in folder.iterdir() if p.is_dir()} if folder.is_dir() else set()

    def exists(self, relative: str) -> bool:
        return (self.root / relative).exists()

    def is_host(self) -> bool:
        """Whether this repository is the host: its top level holds `core/tools/testing/`."""
        return (self.root / HOST_FOLDER).is_dir()

    def commits(self, tokens: Iterable[str]) -> set[str]:
        tokens = sorted(tokens)
        out = self._git("cat-file", "--batch-check", stdin="".join(f"{t}\n" for t in tokens))
        return {
            token
            for token, answer in zip(tokens, out.splitlines())
            if answer.split()[1:2] == ["commit"]
        }


def scan(
    repo: Repo,
    files: list[str],
    read: Callable[[str], str],
    *,
    home: str,
) -> list[Hit]:
    projects = repo.projects()
    host = repo.is_host()
    hits: list[Hit] = []
    for relative in files:
        if not is_test_file(relative):
            continue
        try:
            text = read(relative)
        except (UnicodeDecodeError, FileNotFoundError, subprocess.CalledProcessError):
            continue  # a binary or vanished file carries no line to read
        hits.extend(
            scan_text(
                relative,
                text,
                home=home,
                projects=projects,
                exists=repo.exists,
                commits=repo.commits,
                host=host,
            )
        )
    return hits


REMEDY = (
    "Fix these lines on this branch, then commit again — whoever sees a violation fixes it "
    "(the boy-scout rule, <CORE>/doctrine/governance/found_while_walking.md). A line named here "
    "may be older than your change; it is yours to fix all the same.\n\n"
    "How: a test reads only what is committed beside it or what it makes itself. Give it a home "
    "it made (HOME set to a temporary folder), build its input in a temporary folder, or commit "
    "the input beside the test as data. A skip when the thing is missing is not a fix. A line "
    "that reads nothing of the machine — text a test feeds to a checker, or the home guard's own "
    "subject — is excused on that line: `test-isolation: allowed — <reason>`. "
    "<CORE>/doctrine/engineering/testing_doctrine.md § A test reads nothing of the machine it "
    "runs on."
)


PATCH_REMEDY = (
    "How, for a line labelled patch or bare-mock: hand the test's double to the unit through the "
    "unit's own inputs, such as its constructor, and never put it in place of a name inside the "
    "code under test. Build a mock from the real class with "
    "`create_autospec(<class>, spec_set=True, instance=True)`, never as a `Mock()` or `MagicMock()` "
    "with no spec. Set the environment a process inherits with `monkeypatch.setenv`. A line that "
    "patches nothing of the code under test, where the doctrine below allows it, is excused on that "
    "line: `test-isolation: allowed — <reason>`. A bare mock in a test at layer 5 (end-to-end) or "
    "above is one such line, because the rule that a double is a checked mock binds only layers 1 "
    "to 4. <CORE>/doctrine/engineering/testing_doctrine.md § Below end-to-end, a test's double is "
    "the language's checked library mock, and, in the same file, the bullet Reach a collaborator "
    "through a seam; never patch the subject."
)


def main(argv: list[str] | None = None, *, home: str | None = None) -> int:
    parser = argparse.ArgumentParser(prog="check_test_isolation.py", description=__doc__.splitlines()[0])
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--staged", action="store_true", help="the index's test files; exit 1 on any hit")
    mode.add_argument("--all", action="store_true", help="every tracked test file; exit 1 on any hit")
    parser.add_argument("--repo", default=".", help="the repository to read (default: the working directory)")
    args = parser.parse_args(argv)

    repo = Repo(Path(args.repo).resolve())
    home = home if home is not None else str(Path.home())
    if args.staged:
        hits = scan(repo, repo.staged_files(), repo.staged_text, home=home)
    else:
        hits = scan(repo, repo.tracked_files(), repo.tree_text, home=home)
    if not hits:
        return 0
    for hit in sorted(hits, key=lambda h: (h.path, h.line)):
        print(f"{hit.path}:{hit.line}: [{hit.kind}] {hit.text}", file=sys.stderr)
    print(f"\n{len(hits)} lines in {len({h.path for h in hits})} test files\n\n{REMEDY}", file=sys.stderr)
    if any(kind in ("patch", "bare-mock") for hit in hits for kind in hit.kind.split("+")):
        print(f"\n{PATCH_REMEDY}", file=sys.stderr)
    return 1


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
