"""Recognize declarations independently of the analyzer's measurement stream."""
from __future__ import annotations

from dataclasses import dataclass
from enum import Enum, auto
import re
import shlex

from kensai.domain.code_quality.model import SourceFile
from kensai.ports.code_quality import AnalysisError


_WRAPPER = re.compile(r"^( *)(?:function )?shellmetrics_wrapper \(\)\s*$")
_FUNCTION = re.compile(r"^( *)(?:function )?([^\s()]+)_L([0-9]+)\s*\(\)(?:\s*\{.*)?\s*$")
_HEADER = re.compile(r"^ *(?:function )?[^\s]+ \(\)\s*$")
_HEREDOC = re.compile(
    r'''<<(-?)[ \t]*((?:'[^']*'|"(?:\\.|[^"\\])*"|\\.|[^ \t;&|()<>\\'"])+)''')


class _Quote(Enum):
    NONE = auto()
    SINGLE = auto()
    DOUBLE = auto()
    ANSI = auto()


@dataclass(frozen=True)
class _Frame:
    quote: _Quote
    depth: int
    arithmetic: bool
    arithmetic_end: int | None


class _Syntax:
    def __init__(self) -> None:
        self.quote = _Quote.NONE
        self.substitutions: list[_Frame] = []
        self.depth = 0
        self.arithmetic = False
        self.arithmetic_end: int | None = None
        self.heredocs: list[tuple[str, bool]] = []
        self.continued = False

    def _substitution(self, arithmetic: bool) -> None:
        self.substitutions.append(_Frame(
            self.quote, self.depth, self.arithmetic, self.arithmetic_end))
        self.depth, self.quote = 0, _Quote.NONE
        self.arithmetic, self.arithmetic_end = arithmetic, None

    def _parenthesis(self, char: str, line: str, index: int) -> str:
        if char == ")" and self.substitutions and self.depth == 0:
            frame = self.substitutions.pop()
            self.quote, self.depth = frame.quote, frame.depth
            self.arithmetic, self.arithmetic_end = frame.arithmetic, frame.arithmetic_end
            return " "
        if char == "(":
            if line.startswith("((", index) and not self.arithmetic:
                self.arithmetic, self.arithmetic_end = True, self.depth
            self.depth += 1
        elif char == ")":
            self.depth -= 1
            if self.depth == self.arithmetic_end:
                self.arithmetic, self.arithmetic_end = False, None
        return char

    def line(self, line: str) -> str:
        """Mask literal bytes, retaining syntax inside real command substitutions."""
        if self.heredocs:
            delimiter, tabs = self.heredocs[0]
            if (line.lstrip("\t") if tabs else line) == delimiter:
                self.heredocs.pop(0)
            return ""
        result = [" "] * len(line)
        continued, self.continued = self.continued, False
        index = 0
        while index < len(line):
            char = line[index]
            if char == "\\" and self.quote is not _Quote.SINGLE:
                if index + 1 == len(line):
                    self.continued = True
                index += 2
                continue
            if self.quote in (_Quote.SINGLE, _Quote.ANSI):
                if char == "'":
                    self.quote = _Quote.NONE
            elif line.startswith("$(", index):
                result[index] = "\n"
                self._substitution(line.startswith("$((", index))
                index += 2
                continue
            elif self.quote is _Quote.DOUBLE:
                if char == '"':
                    self.quote = _Quote.NONE
            elif char in "'\"":
                self.quote = _Quote.SINGLE if char == "'" else _Quote.DOUBLE
            elif line.startswith("$'", index):
                self.quote = _Quote.ANSI
                index += 2
                continue
            elif char == "#" and (index == 0 or line[index - 1].isspace()):
                break
            elif (not self.arithmetic and (index == 0 or line[index - 1] != "<")
                  and (match := _HEREDOC.match(line, index))):
                self.heredocs.append((shlex.split(match[2])[0], bool(match[1])))
                index = match.end()
                continue
            else:
                result[index] = self._parenthesis(char, line, index)
            index += 1
        return "" if continued else "".join(result)


def declarations(output: str, source: SourceFile) -> set[tuple[str, int]]:
    """Return real marked headers; refuse missing wrappers and impossible declaration markers."""
    syntax = _Syntax()
    lines = []
    for line in output.splitlines():
        substitution = bool(syntax.substitutions)
        segments = syntax.line(line).split("\n")
        lines.extend((segment, substitution or len(segments) > 1) for segment in segments)
    wrappers = [len(match[1]) for line, _ in lines if (match := _WRAPPER.fullmatch(line))]
    if not wrappers:
        if not output.strip() and all(not line.strip() or line.lstrip().startswith(b"#")
                                     for line in source.content.splitlines()):
            return set()
        raise AnalysisError("ShellMetrics omitted parsed source wrappers")
    baseline = max(wrappers) + 4
    locations: set[tuple[str, int]] = set()
    for line, substitution in lines:
        if not substitution and len(line) - len(line.lstrip()) < baseline:
            continue
        match = _FUNCTION.fullmatch(line)
        if match:
            location = (match[2], int(match[3]))
            if not 1 <= location[1] <= len(source.content.splitlines()) or location in locations:
                raise AnalysisError("ShellMetrics returned invalid parsed function headers")
            locations.add(location)
        elif _HEADER.fullmatch(line):
            raise AnalysisError("ShellMetrics returned invalid parsed function headers")
    return locations
