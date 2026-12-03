"""The index parser, run over index files git itself wrote.

The samples under `test_data/git_index/` were made once, with git 2.54.0, by the shell script
below, run as `sh make.sh <scratch>` where `<scratch>` is a new folder under `/private/tmp` (never
under a home folder: the untracked-cache extension stores the work tree's absolute path). Each
`.index` file is a copy of the scratch repository's `.git/index`.

    scratch=$1; out=$scratch/out; mkdir -p "$out"
    g() { env -i PATH=/usr/bin:/bin:/opt/homebrew/bin HOME="$scratch" \\
          GIT_CONFIG_GLOBAL=/dev/null GIT_CONFIG_NOSYSTEM=1 \\
          GIT_AUTHOR_NAME=sample GIT_AUTHOR_EMAIL=sample@example.invalid \\
          GIT_COMMITTER_NAME=sample GIT_COMMITTER_EMAIL=sample@example.invalid \\
          git -C "$scratch/repo" "$@"; }
    w() { mkdir -p "$(dirname "$scratch/repo/$1")"; printf '%s\\n' "$1" > "$scratch/repo/$1"; }
    new() { rm -rf "$scratch/repo"; mkdir "$scratch/repo"; g init -q -b main; }
    base() {
      w .claude/settings.json; w .python-version; w README.md; w core-extra/sibling.txt
      w core/a.py; w core/tools/b.py; w docs/outside.md; w pyproject.toml
      w 'skills/café/ñ.md'; w skills/x/SKILL.md
      chmod +x "$scratch/repo/core/tools/b.py"
      ln -s ../core "$scratch/repo/.claude/link"
      g add -A
    }
    new; base; cp "$scratch/repo/.git/index" "$out/v2.index"
    new; base; w skills/x/intended.md; g add -N skills/x/intended.md
      cp "$scratch/repo/.git/index" "$out/v3-intent-to-add.index"
    new; base; w "core/$(printf 'a%.0s' $(seq 1 200))"; g add -A
      g update-index --index-version 4; cp "$scratch/repo/.git/index" "$out/v4.index"
    new; base; g commit -qm base; g update-index --untracked-cache; g status --short
      g status --short; cp "$scratch/repo/.git/index" "$out/tree-and-untracked-cache.index"
    new; g config index.skipHash true; base; cp "$scratch/repo/.git/index" "$out/skip-hash.index"
    new; base; g commit -qm base; g update-index --split-index; w core/later.py
      g add core/later.py; cp "$scratch/repo/.git/index" "$out/split.index"
    new; base; g commit -qm base; g checkout -q -b other
      echo other > "$scratch/repo/core/a.py"; g commit -qam other; g checkout -q main
      echo main > "$scratch/repo/core/a.py"; g commit -qam main
      g merge -q other || true; cp "$scratch/repo/.git/index" "$out/conflict.index"
"""

from __future__ import annotations

import hashlib
import struct
from pathlib import Path

import pytest

from kensai.domain.git_index import UnreadableIndex, index_paths

SAMPLES = Path(__file__).parent / "test_data" / "git_index"

# What `git ls-files` printed for the tree every sample starts from, in index order.
BASE = [
    ".claude/link",
    ".claude/settings.json",
    ".python-version",
    "README.md",
    "core-extra/sibling.txt",
    "core/a.py",
    "core/tools/b.py",
    "docs/outside.md",
    "pyproject.toml",
    "skills/café/ñ.md",
    "skills/x/SKILL.md",
]
LONG = "core/" + "a" * 200
V4 = [*BASE[:6], LONG, *BASE[6:]]

HEADER = 12
CHECKSUM = 20
# Within an entry: where its mode word and its flags start, and where a version 2 path starts.
MODE_AT = 24
FLAGS_AT = 60
PATH_AT = 62
EXTENDED = 0x4000


def sample(name: str) -> bytes:
    return (SAMPLES / f"{name}.index").read_bytes()


def sealed(body: bytes) -> bytes:
    """`body` with a checksum that is right for it, so the checksum is not what refuses it."""
    return body + hashlib.sha1(body).digest()


def body_of(name: str) -> bytes:
    return sample(name)[:-CHECKSUM]


def changed(body: bytes, at: int, replacement: bytes) -> bytes:
    return body[:at] + replacement + body[at + len(replacement) :]


def extension(signature: bytes, content: bytes) -> bytes:
    return signature + struct.pack(">I", len(content)) + content


def with_mode(mode: int) -> bytes:
    return sealed(changed(body_of("v2"), HEADER + MODE_AT, struct.pack(">I", mode)))


@pytest.mark.parametrize(
    ("name", "paths"),
    [
        ("v2", BASE),
        ("v3-intent-to-add", [*BASE, "skills/x/intended.md"]),
        ("v4", V4),
        ("tree-and-untracked-cache", BASE),
        ("skip-hash", BASE),
    ],
)
def test_each_committed_index_gives_its_paths(name, paths):
    assert index_paths(sample(name)) == paths


@pytest.mark.parametrize(("name", "version"), [("v2", 2), ("v3-intent-to-add", 3), ("v4", 4)])
def test_each_versioned_sample_is_of_the_version_it_is_named_for(name, version):
    assert struct.unpack(">I", sample(name)[4:8]) == (version,)


def test_the_samples_hold_what_they_are_named_for():
    assert b"TREE" in sample("tree-and-untracked-cache")
    assert b"UNTR" in sample("tree-and-untracked-cache")
    assert sample("skip-hash")[-CHECKSUM:] == bytes(CHECKSUM)


def test_an_intent_to_add_entry_is_listed():
    assert "skills/x/intended.md" in index_paths(sample("v3-intent-to-add"))


def test_a_conflicted_path_appears_once():
    paths = index_paths(sample("conflict"))

    assert struct.unpack(">I", sample("conflict")[8:12]) == (len(BASE) + 2,)
    assert paths == BASE


def test_a_version_4_strip_count_above_127_decodes():
    paths = index_paths(sample("v4"))

    after_the_long_one = paths[paths.index(LONG) + 1]
    assert after_the_long_one == "core/tools/b.py"


def test_a_non_ascii_path_comes_back_as_written():
    assert "skills/café/ñ.md" in index_paths(sample("v2"))


def test_a_path_that_is_not_utf_8_keeps_its_bytes():
    body = body_of("v2")
    at = body.index(b"README.md")

    paths = index_paths(sealed(changed(body, at, b"\xff")))

    assert paths[3] == "\udcffEADME.md"
    assert paths[3].encode("utf-8", "surrogateescape") == b"\xffEADME.md"


def test_a_split_index_is_unreadable():
    with pytest.raises(UnreadableIndex):
        index_paths(sample("split"))


def _altered() -> dict[str, bytes]:
    v2 = body_of("v2")
    v4 = body_of("v4")
    first_path_end = v2.index(b"\0", HEADER + PATH_AT)
    flags = struct.unpack_from(">H", v2, HEADER + FLAGS_AT)[0]
    return {
        "wrong-signature": sealed(changed(v2, 0, b"CRID")),
        "version-1": sealed(changed(v2, 4, struct.pack(">I", 1))),
        "version-5": sealed(changed(v2, 4, struct.pack(">I", 5))),
        "truncated-entry": sealed(v2[: HEADER + PATH_AT + 3]),
        "truncated-stat-data": sealed(v2[: HEADER + 10]),
        "one-entry-too-many": sealed(changed(v2, 8, struct.pack(">I", len(BASE) + 1))),
        "path-with-no-nul": sealed(v2[: HEADER + PATH_AT + 5]),
        "padding-not-nul": sealed(changed(v2, first_path_end + 1, b"x")),
        "extended-flag-in-version-2": sealed(
            changed(v2, HEADER + FLAGS_AT, struct.pack(">H", flags | EXTENDED))
        ),
        "version-4-strips-more-than-there-is": sealed(
            changed(v4, HEADER + PATH_AT, b"\x05")
        ),
        "version-4-ends-in-the-strip-count": sealed(v4[: HEADER + PATH_AT] + b"\x80"),
        "ends-before-the-trailer": sample("v2")[:-1],
        "ends-after-the-trailer": sample("v2") + b"\0",
        "bytes-after-the-zero-trailer": sample("skip-hash") + bytes(8),
        "extension-header-cut-short": sealed(v2 + b"ZZZZ\0\0"),
        "extension-overruns": sealed(v2 + b"ZZZZ" + struct.pack(">I", 99)),
        "wrong-checksum": v2 + b"\x01" * CHECKSUM,
        "sparse-index": sealed(v2 + extension(b"sdir", b"")),
        "unknown-mandatory-extension": sealed(v2 + extension(b"zzzz", b"data")),
        "extension-starting-with-a-digit": sealed(v2 + extension(b"1ABC", b"data")),
        "gitlink": with_mode(0o160000),
        "directory": with_mode(0o040000),
        "a-mode-of-no-known-type": with_mode(0o010644),
        "empty": b"",
        "header-alone": v2[:HEADER],
    }


@pytest.mark.parametrize("case", sorted(_altered()))
def test_altered_bytes_are_unreadable(case):
    with pytest.raises(UnreadableIndex):
        index_paths(_altered()[case])


def test_an_unknown_optional_extension_is_skipped():
    data = sealed(body_of("v2") + extension(b"ZZZZ", b"whatever") + extension(b"AAAA", b""))

    assert index_paths(data) == BASE


def test_an_index_with_no_entries_has_no_paths():
    assert index_paths(sealed(b"DIRC" + struct.pack(">II", 2, 0))) == []


@pytest.mark.parametrize("name", ["v2", "v4"])
def test_a_path_with_no_end_is_refused_as_such(name):
    # Later checks would also stumble on such bytes by luck, so the reason is what is held here.
    data = sealed(body_of(name)[: HEADER + PATH_AT + 5])

    with pytest.raises(UnreadableIndex, match="a path runs past the end"):
        index_paths(data)
