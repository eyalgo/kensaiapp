"""Select each tracked source once and make every omitted candidate visible."""
from __future__ import annotations

from fnmatch import fnmatchcase
import json
from pathlib import PurePosixPath
from types import MappingProxyType

from kensai.domain.code_quality.model import (
    ExcludedSource, Population, QualityConfig, ScopeError, SizeBudget, SourceFile,
    SourceSelection,
)
from kensai.ports.code_quality import Inventory


EXTENSIONS = MappingProxyType({
    "JavaScript": (".js", ".mjs", ".cjs"),
    "Python": (".py",),
    "Rust": (".rs",),
    "Shell": (".sh",),
    "Swift": (".swift",),
    "TypeScript": (".ts", ".tsx", ".mts", ".cts"),
})

# Every test file the six languages' conventions.md § File and function budget defines, bare
# and under any folder, as the fnmatch patterns a configuration's test_patterns hold.
_TEST_FILE_NAMES = ("test_*.py", "conftest.py", "tests.rs", "*.test.js", "*.test.mjs",
                    "*.test.cjs", "*.test.ts", "*.spec.ts", "*.test.tsx", "*.spec.tsx")
TEST_PATTERNS = ("tests/**", "Tests/**", "**/tests/**", "**/Tests/**",
                 *(pattern for name in _TEST_FILE_NAMES for pattern in (name, "**/" + name)))


def _validate_path(path: str, *, root: bool = False) -> None:
    if root and path == ".":
        return
    if (not path or path.startswith("/") or "\\" in path or "\0" in path
            or any(part in ("", ".", "..") for part in path.split("/"))):
        raise ScopeError(f"invalid scope path: {path!r}")


def _validate_config(config: QualityConfig) -> None:
    seen = set()
    for language, roots in config.language_roots:
        if language not in EXTENSIONS:
            raise ScopeError(f"unsupported language: {language}")
        if language in seen:
            raise ScopeError(f"ambiguous scope: repeated language {language}")
        seen.add(language)
        for root in roots:
            _validate_path(root, root=True)
    for pattern in (*config.exclusions, *config.production_patterns, *config.test_patterns):
        _validate_path(pattern.removeprefix("!"))


def _matches(path: str, patterns: tuple[str, ...]) -> bool:
    positive = any(
        fnmatchcase(path, pattern) for pattern in patterns if not pattern.startswith("!")
    )
    excluded = any(
        fnmatchcase(path, pattern[1:]) for pattern in patterns if pattern.startswith("!")
    )
    return positive and not excluded


def _population(path: str, config: QualityConfig) -> Population:
    production = _matches(path, config.production_patterns)
    test = _matches(path, config.test_patterns)
    if production == test:
        raise ScopeError(f"ambiguous or missing source classification: {path}")
    return Population.PRODUCTION if production else Population.TEST


def _language(path: str) -> str | None:
    return next((name for name, extensions in EXTENSIONS.items()
                 if PurePosixPath(path).suffix in extensions), None)


def _exclusion(path: str, config: QualityConfig) -> str | None:
    return next((pattern for pattern in config.exclusions if fnmatchcase(path, pattern)), None)


def classify(path: str, config: QualityConfig) -> tuple[str, Population] | None:
    """The language and population of a path; None for no language or an excluded path.

    Language roots are not applied: a caller that sizes what a run touched wants it wherever it
    sits.
    """
    language = _language(path)
    if language is None or _exclusion(path, config) is not None:
        return None
    return language, _population(path, config)


def _size_budget(raw: dict) -> SizeBudget | None:
    if "size_budget" not in raw:
        return None
    try:
        return SizeBudget(raw["size_budget"])
    except ValueError:
        raise ScopeError(
            f'the "size_budget" setting is {json.dumps(raw["size_budget"])}, which is neither '
            '"fail" nor "report". Set it to "fail" to make a production file over its size '
            'budget fail the measurement, or to "report" to list such files without failing.'
        ) from None


def config_from_json(raw: dict) -> QualityConfig:
    """Read a code-quality.json document into the configuration the step measures by."""
    return QualityConfig(
        tuple((language, tuple(roots))
              for language, roots in sorted(raw["language_roots"].items())),
        tuple(raw["exclusions"]), tuple(raw["production_patterns"]),
        tuple(raw["test_patterns"]), raw["tools_manifest"], _size_budget(raw))


def select_sources(config: QualityConfig, inventory: Inventory) -> SourceSelection:
    """Validate before reading, and never let a symlink change roots or population."""
    _validate_config(config)
    files = []
    excluded = []
    languages = dict(config.language_roots)
    for path in sorted(set(inventory.tracked_files())):
        _validate_path(path)
        language = _language(path)
        if language is None:
            continue
        roots = languages.get(language, ())
        if not any(root == "." or path.startswith(f"{root}/") or path == root for root in roots):
            excluded.append(ExcludedSource(path, "outside configured roots"))
            continue
        pattern = _exclusion(path, config)
        if pattern is not None:
            excluded.append(ExcludedSource(path, f"excluded by {pattern}"))
            continue
        try:
            canonical = inventory.canonical_path(path)
            _validate_path(canonical)
            if canonical != path:
                raise ScopeError(f"source scope contains an alias: {path} -> {canonical}")
            population = _population(path, config)
            content = inventory.read_source(path)
        except OSError as exc:
            raise ScopeError(f"cannot read source scope {path}: {exc}") from exc
        files.append(SourceFile(path, language, population, content))
    present = {source.language for source in files}
    return SourceSelection(tuple(files), tuple(excluded), tuple(sorted(set(languages) - present)))
