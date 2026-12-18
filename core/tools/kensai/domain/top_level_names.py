"""List the names a source file defines at its top level.

WHY THIS EXISTS: the moved-tests check judges a commit at the hooks, on repositories in any
registered language, with no parser for them installed. So a definition is what the language's
top-level forms declare at column 0, matched as text.
"""
from __future__ import annotations

import keyword
import re
from types import MappingProxyType

__version__ = "1.0.0"

_SCRIPT_NAME = r"([A-Za-z_$][\w$]*)"
_JAVASCRIPT_KEYWORDS = r"(?:async[ \t]+)?function(?:[ \t]*\*)?|class|const|let|var"
# `const enum` comes before `const`, which would otherwise name the definition `enum`.
_TYPESCRIPT_KEYWORDS = (
    rf"(?:const[ \t]+)?enum|abstract[ \t]+class|interface|type|{_JAVASCRIPT_KEYWORDS}")


def _script_form(keywords: str) -> str:
    return rf"^(?:export[ \t]+(?:default[ \t]+)?)?(?:{keywords})[ \t]*(?<![\w$]){_SCRIPT_NAME}"


_PYTHON_FORM = (
    r"^(?:(?:async[ \t]+def|def|class)[ \t]+(\w+)"
    # An assignment, annotated or not. `name = module.name` is a re-export, not a definition.
    r"|(\w+)[ \t]*(?::[^=\n]+)?=(?!=)(?![ \t]*(?:\w+\.)+\2[ \t]*(?:#.*)?$))")
_RUST_FORM = (
    r"^(?:pub(?:\([^)]*\))?[ \t]+)?"
    r"(?:(?:(?:async|unsafe|const|extern(?:[ \t]+\"[^\"]*\")?)[ \t]+)*fn"
    r"|(?:unsafe[ \t]+)?(?:struct|enum|trait|type|const|static|mod|union))"
    r"[ \t]+(?:mut[ \t]+)?(\w+)")
_SWIFT_FORM = (
    r"^(?:(?:public|private|internal|fileprivate|open|package|final)(?:\(set\))?[ \t]+)*"
    r"(?:func|class|struct|enum|protocol|actor|typealias|let|var)[ \t]+(\w+)")

# Shell has no form: no Shell test file is named for one production file.
_FORMS = MappingProxyType({
    language: re.compile(form, re.MULTILINE) if form else None
    for language, form in (
        ("JavaScript", _script_form(_JAVASCRIPT_KEYWORDS)),
        ("Python", _PYTHON_FORM),
        ("Rust", _RUST_FORM),
        ("Shell", None),
        ("Swift", _SWIFT_FORM),
        ("TypeScript", _script_form(_TYPESCRIPT_KEYWORDS)),
    )
})


def names_in_source_order(language: str, text: str) -> tuple[str, ...]:
    """Each name `text` defines at its top level, once, where it is first defined."""
    if language not in _FORMS:
        raise ValueError(f"{language} is not a registered language")
    form = _FORMS[language]
    if form is None:
        return ()
    names = (next(filter(None, match.groups())) for match in form.finditer(text))
    if language == "Python":
        # `else: x = 1` reads as an annotated assignment to `else`.
        names = (name for name in names if not keyword.iskeyword(name))
    return tuple(dict.fromkeys(names))


def defined_names(language: str, text: str) -> frozenset[str]:
    """The names the language's top-level definition forms declare in `text`."""
    return frozenset(names_in_source_order(language, text))
