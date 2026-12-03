"""The judgment of the five marks of the kensaiapp server over the index, and its reader.

Pure: it reaches git only through the `Git` it is handed.
"""

from __future__ import annotations

import re
from collections.abc import Collection, Iterable, Mapping
from pathlib import Path

from kensai.ports.git import Git, GitError

# The folder whose files are judged, and the folders whose files give the server's names.
_JUDGED_ROOT = "core/tools/kensai"
_SERVER_ROOTS = ("core/mcp/kensai_mcp", "core/mcp/tests")
_SERVER_FOLDERS = (
    f"{_JUDGED_ROOT}/entrypoints/kensaiapp/",
    f"{_JUDGED_ROOT}/domain/journey/",
)
# The mode of a gitlink, whose entry names a commit of another repository and no blob.
_GITLINK_MODE = "160000"

_PORT_FOLDERS = ("ports", "adapters")
_PORT_NAMES = frozenset({"journey.py", "test_journey.py"})
# Names every package bears, so sharing one says nothing about a file.
_UNMARKING_NAMES = frozenset({"__init__.py", "__main__.py"})

_SITS_IN = "sits in {folder}"
_PORT_NAME = "is {name} below {root}/{folder}/"
_SHARES_NAME = "shares its name with {server_path}"
_IMPORTS = "imports {package} at line {number}"

_SERVER_PACKAGE = "kensai_mcp"
# What ends the statement a line opens with.
_STATEMENT_END = re.compile(r"[#;]")
# The whitespace Python allows between the words of a statement.
_GAP = r"[ \t\f]"
_MODULE = r"(?P<module>\w+(?:\.\w+)*)"
_FROM_IMPORT = re.compile(rf"from{_GAP}+{_MODULE}{_GAP}+import\b")
_IMPORT = re.compile(rf"import{_GAP}+(?P<items>.+)")
_IMPORT_ITEM = re.compile(rf"{_GAP}*{_MODULE}(?:{_GAP}+as{_GAP}+\w+)?{_GAP}*")
# What a line carried onto the next one may leave to be finished there: a comma or an `as`.
_UNFINISHED_END = re.compile(rf"(?:,|{_GAP}as)?{_GAP}*$")
# A `from` line carried onto the next one may leave its `import` to be written there.
_CARRIED_FROM = re.compile(rf"from{_GAP}+{_MODULE}")


def judge(
    judged: Iterable[str], texts: Mapping[str, str], server_paths: Collection[str]
) -> list[str]:
    """Return one `<path>: <mark>` line for each mark each judged file carries.

    `judged` is the paths below `core/tools/kensai/`, `texts` the content of each of them whose
    imports are read, and `server_paths` the paths of the server's files. The lines come in path
    order, and one file's lines in the order of the marks. Empty when nothing is refused.
    """
    by_name = _first_path_by_name(server_paths)
    return [
        f"{path}: {mark}"
        for path in sorted(judged)
        for mark in _marks(path, texts.get(path, ""), by_name)
    ]


def check_staged(repo: Path, *, git: Git) -> list[str]:
    """Return every line that refuses what the index of `repo` holds; empty when nothing is.

    A `GitError` from a read reaches the caller, except from `head`, where it means the branch
    holds no commit yet.
    """
    staged = git.staged_entries(repo, under=(_JUDGED_ROOT, *_SERVER_ROOTS))
    judged = _below(staged, (_JUDGED_ROOT,))
    server_paths = {*_below(staged, _SERVER_ROOTS), *_last_commit_paths(repo, git=git)}
    texts = {
        path: git.blob_text(repo, staged[path].object_id)
        for path in judged
        if path.endswith(".py") and staged[path].mode != _GITLINK_MODE
    }
    return judge(judged, texts, server_paths)


def _below(paths: Iterable[str], folders: tuple[str, ...]) -> list[str]:
    """The paths at any depth inside one of `folders`."""
    prefixes = tuple(f"{folder}/" for folder in folders)
    return [path for path in paths if path.startswith(prefixes)]


def _last_commit_paths(repo: Path, *, git: Git) -> list[str]:
    """The server's paths in the commit at `HEAD`; none on a branch with no commit yet."""
    try:
        commit = git.head(repo)
    except GitError:
        return []
    return _below(git.tree_entries(repo, commit, under=_SERVER_ROOTS), _SERVER_ROOTS)


def _marks(path: str, text: str, server_path_by_name: Mapping[str, str]) -> list[str]:
    name = _name_of(path)
    marks = [
        _SITS_IN.format(folder=folder) for folder in _SERVER_FOLDERS if path.startswith(folder)
    ]
    if name in _PORT_NAMES:
        marks += [
            _PORT_NAME.format(name=name, root=_JUDGED_ROOT, folder=folder)
            for folder in _PORT_FOLDERS
            if path.startswith(f"{_JUDGED_ROOT}/{folder}/")
        ]
    if name in server_path_by_name and name not in _UNMARKING_NAMES:
        marks.append(_SHARES_NAME.format(server_path=server_path_by_name[name]))
    number = _first_import_line(text)
    if number is not None:
        marks.append(_IMPORTS.format(package=_SERVER_PACKAGE, number=number))
    return marks


def _first_import_line(text: str) -> int | None:
    """The number, from 1, of the first line that imports the server's package; else `None`.

    The text is read line by line and never parsed, so a line inside a string counts and a file
    that does not parse is still judged. A byte order mark is no part of the first line.
    """
    # Split on the newline alone: `splitlines` also splits on a form feed, which would shift
    # every later number. A carriage return left at a line's end is stripped with the statement.
    lines = enumerate(text.removeprefix("\ufeff").split("\n"), start=1)
    return next((number for number, line in lines if _imports_the_server(line)), None)


def _imports_the_server(line: str) -> bool:
    """True when the statement that `line` opens imports the server's package or a module of it."""
    opening = _STATEMENT_END.split(line.lstrip(" \t"), maxsplit=1)[0]
    statement = opening.rstrip()
    # A trailing backslash carries the statement onto the next line.
    if statement.endswith("\\"):
        statement = _UNFINISHED_END.sub("", statement.removesuffix("\\"))
        if carried_from := _CARRIED_FROM.fullmatch(statement):
            return _is_the_server(carried_from["module"])
    return any(_is_the_server(module) for module in _imported_modules(statement))


def _is_the_server(module: str) -> bool:
    """True when `module` is the server's package or a module inside it."""
    return module == _SERVER_PACKAGE or module.startswith(f"{_SERVER_PACKAGE}.")


def _imported_modules(statement: str) -> list[str]:
    """The modules `statement` names as imported; none when it is no import statement.

    A relative module opens with a dot, which no module here may, so it names none.
    """
    if from_import := _FROM_IMPORT.match(statement):
        return [from_import["module"]]
    if plain_import := _IMPORT.match(statement):
        parts = plain_import["items"].split(",")
        items = [_IMPORT_ITEM.fullmatch(part) for part in parts]
        # One item that names no module makes the line prose, whatever the others name.
        return [item["module"] for item in items] if all(items) else []
    return []


def _first_path_by_name(paths: Iterable[str]) -> dict[str, str]:
    """For each file name among `paths`, the first path in path order that bears it."""
    return {_name_of(path): path for path in sorted(paths, reverse=True)}


def _name_of(path: str) -> str:
    """The file's own name: the last part of its path."""
    return path.rsplit("/", 1)[-1]
