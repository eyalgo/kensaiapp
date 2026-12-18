"""Name the test file that mirrors a production file, by its name and never by its imports."""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import PurePosixPath
from types import MappingProxyType

__version__ = "1.0.0"


@dataclass(frozen=True)
class MirrorNames:
    """The file names a test file may have in any folder, or the one path Rust gives it."""
    names: tuple[str, ...]
    rust_path: str | None


def _python(subject: PurePosixPath) -> MirrorNames:
    folder = subject.parent.name
    taken = (f"test_{folder}_{subject.stem}.py",) if folder else ()
    return MirrorNames((f"test_{subject.stem}.py", *taken), None)


def _suffixed(*endings: str):
    return lambda subject: MirrorNames(
        tuple(f"{subject.stem}{ending}" for ending in endings), None)


def _rust(subject: PurePosixPath) -> MirrorNames:
    folder = subject.parent if subject.name == "mod.rs" else subject.parent / subject.stem
    return MirrorNames((), str(folder / "tests.rs"))


# No Shell test file is named for one production file (`shell/testing.md`).
_MIRRORS = MappingProxyType({
    "JavaScript": _suffixed(".test.js", ".test.mjs", ".test.cjs"),
    "Python": _python,
    "Rust": _rust,
    "Shell": None,
    "Swift": _suffixed("Tests.swift"),
    "TypeScript": _suffixed(".test.ts", ".test.tsx"),
})


def mirror_test_names(path: str, language: str) -> MirrorNames | None:
    """What the test file of the production file at `path` is called; None for Shell."""
    if language not in _MIRRORS:
        raise ValueError(f"{language} is not a registered language")
    name_for = _MIRRORS[language]
    return None if name_for is None else name_for(PurePosixPath(path))


def is_mirror_test(test_path: str, of: str, language: str) -> bool:
    """Whether the test file at `test_path` mirrors the production file at `of`."""
    mirror = mirror_test_names(of, language)
    if mirror is None:
        return False
    return PurePosixPath(test_path).name in mirror.names or test_path == mirror.rust_path
