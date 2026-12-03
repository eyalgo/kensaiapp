"""The work-tree listing, run over index files git wrote and a tree kept in memory.

Every case hands `work_tree_listing` a `FakeTreeReader`, or a checked mock of the port that answers
from one. The index bytes are the samples `test_git_index.py` records the making of, and the tree's
files are the paths of the sample in use. Nothing here starts git.
"""

from __future__ import annotations

from collections.abc import Callable, Iterable, Mapping
from pathlib import Path
from unittest.mock import call, create_autospec

import pytest

from kensai.domain.git_ignore import UntranslatablePattern
from kensai.domain.git_index import UnreadableIndex, index_paths
from kensai.domain.work_tree_listing import ListingUnavailable, work_tree_listing
from kensai.ports.tree_reader import TreeReader
from testing.fakes.tree_reader import FakeTreeReader

SAMPLES = Path(__file__).parent / "test_data" / "git_index"
INDEX = (SAMPLES / "v2.index").read_bytes()

TOP = Path("/work/top")
NAMES = ("core", ".claude", "skills", ".python-version", "pyproject.toml", "uv.lock")
LINK = ".claude/link"
# The sample's paths under `NAMES`. It also tracks `README.md`, `core-extra/sibling.txt` and
# `docs/outside.md`.
TRACKED = [
    LINK,
    ".claude/settings.json",
    ".python-version",
    "core/a.py",
    "core/tools/b.py",
    "pyproject.toml",
    "skills/café/ñ.md",
    "skills/x/SKILL.md",
]


def checkout(
    extra: Mapping[str, str] | None = None, *, without: Iterable[str] = ()
) -> dict[Path, bytes]:
    """The files of a work tree whose index is the sample: every tracked file, the index, and
    `extra`, each named relative to the top. `without` takes files off the disk again."""
    files = {TOP / path: path.encode() for path in index_paths(INDEX) if path != LINK}
    files[TOP / ".git/index"] = INDEX
    for relpath, text in (extra or {}).items():
        files[TOP / relpath] = text.encode()
    for relpath in without:
        del files[TOP / relpath]
    return files


def tree(
    files: Mapping[Path, bytes],
    *,
    links: Mapping[str, str] | None = None,
    directories: Iterable[str] = (),
    others: Iterable[str] = (),
) -> FakeTreeReader:
    seeded_links = {TOP / path: target for path, target in (links or {}).items()}
    if TOP / LINK not in files:
        seeded_links.setdefault(TOP / LINK, "../core")
    return FakeTreeReader(
        files=files,
        links=seeded_links,
        directories=[TOP / path for path in directories],
        others=[TOP / path for path in others],
    )


def checked(fake: FakeTreeReader):
    """A checked mock of the port that answers as `fake` does and records what it was asked."""
    mock = create_autospec(TreeReader, spec_set=True, instance=True)
    mock.entries.side_effect = fake.entries
    mock.kind.side_effect = fake.kind
    mock.read_bytes.side_effect = fake.read_bytes
    return mock


def listed(reader: TreeReader) -> list[str]:
    """The listing, sorted, after holding that no path is in it twice."""
    paths = work_tree_listing(TOP, names=NAMES, reader=reader)
    assert len(paths) == len(set(paths))
    return sorted(paths)


def tracked_and(*paths: str) -> list[str]:
    return sorted([*TRACKED, *paths])


@pytest.mark.parametrize("text", ["core/a.py", "edited since it was added"])
def test_tracked_paths_are_listed_once_edited_or_not(text):
    assert listed(tree(checkout({"core/a.py": text}))) == tracked_and()


def test_a_tracked_path_gone_from_disk_is_still_listed():
    files = checkout(without=("core/a.py", "skills/x/SKILL.md", "pyproject.toml"))

    assert listed(tree(files)) == tracked_and()


def test_an_untracked_unignored_file_is_listed():
    new = ("core/new.py", "core/tools/new.py", "skills/y/deep/er/new.md", ".claude/.hidden")

    assert listed(tree(checkout(dict.fromkeys(new, "")))) == tracked_and(*new)


def test_an_ignored_file_is_left_out():
    files = checkout({".gitignore": "*.log\n", "core/x.log": "", "skills/x/y.log": ""})

    assert listed(tree(files)) == tracked_and()


def test_an_ignored_directory_is_not_descended_and_its_tracked_file_stays():
    reader = checked(tree(checkout({".gitignore": "tools/\n", "core/tools/untracked.py": ""})))

    assert listed(reader) == tracked_and()
    assert call(TOP / "core/tools") not in reader.entries.call_args_list


def test_a_negation_below_an_ignored_directory_re_includes_nothing():
    files = checkout(
        {
            ".gitignore": "core/cache/\n!core/cache/keep.txt\n",
            "core/cache/.gitignore": "!keep.txt\n",
            "core/cache/keep.txt": "",
        }
    )

    assert listed(tree(files)) == tracked_and()


def test_info_exclude_applies_and_a_deeper_gitignore_overrides():
    files = checkout(
        {
            ".git/info/exclude": "*.tmp\n*.bak\n",
            ".gitignore": "*.dat\n!top.bak\n",
            "core/.gitignore": "!kept.dat\n/anchored\n",
            "core/lost.tmp": "",
            "core/top.bak": "",
            "core/lost.dat": "",
            "core/kept.dat": "",
            "core/anchored": "",
            "core/tools/anchored": "",
            # `core/.gitignore` says nothing about a sibling folder.
            "skills/kept.dat": "",
        }
    )

    assert listed(tree(files)) == tracked_and(
        "core/.gitignore", "core/top.bak", "core/kept.dat", "core/tools/anchored"
    )


@pytest.mark.parametrize("shape", ["link", "directory"])
def test_a_gitignore_or_info_exclude_that_is_not_a_file_is_not_read(shape):
    places = (".gitignore", "core/.gitignore", ".git/info/exclude")
    files = checkout({"core/new.py": "", "rules": "*\n"})
    if shape == "link":
        reader = tree(files, links={place: str(TOP / "rules") for place in places})
        also = ("core/.gitignore",)
    else:
        reader = tree(files, directories=places)
        also = ()

    assert listed(reader) == tracked_and("core/new.py", *also)


def test_an_ignore_file_that_is_not_utf_8_is_read():
    files = checkout({"core/new.py": "", "core/x.log": ""})
    files[TOP / ".gitignore"] = b"# caf\xe9\n*.log\n"

    assert listed(tree(files)) == tracked_and("core/new.py")


def test_a_link_is_listed_once_and_never_descended():
    fake = tree(
        checkout({".gitignore": "dirlink/\n"}),
        links={"core/dirlink": "../skills", "core/dangling": "nowhere"},
    )
    reader = checked(fake)

    assert listed(reader) == tracked_and("core/dirlink", "core/dangling")
    assert call(TOP / "core/dirlink") not in reader.entries.call_args_list


def test_an_ignored_link_is_left_out():
    reader = tree(checkout({".gitignore": "dirlink\n"}), links={"core/dirlink": "../skills"})

    assert listed(reader) == tracked_and()


@pytest.mark.parametrize(
    ("files", "directories"),
    [
        pytest.param(
            {"core/nested/.git/HEAD": ""},
            ("core/nested/.git/objects", "core/nested/.git/refs"),
            id="git-folder",
        ),
        pytest.param(
            {"core/nested/.git": "gitdir: ../../elsewhere\n", "elsewhere/HEAD": ""},
            (),
            id="relative-gitdir-file",
        ),
        pytest.param(
            {"core/nested/.git": f"gitdir: {TOP}/elsewhere\r\n", "elsewhere/HEAD": ""},
            (),
            id="absolute-gitdir-file",
        ),
    ],
)
def test_a_nested_repository_is_not_descended(files, directories):
    files = {**files, "core/nested/file.py": "", "core/nested/deep/file.py": ""}

    assert listed(tree(checkout(files), directories=directories)) == tracked_and()


def test_a_name_that_is_itself_a_nested_repository_and_untracked_is_not_descended():
    reader = FakeTreeReader(
        files={TOP / "core/.git/HEAD": b"", TOP / "core/file.py": b""},
        links={},
        directories=[TOP / ".git", TOP / "core/.git/objects", TOP / "core/.git/refs"],
        others=[],
    )

    assert listed(reader) == []


@pytest.mark.parametrize(
    ("files", "directories"),
    [
        pytest.param({}, ("core/odd/.git",), id="empty-git-folder"),
        pytest.param({"core/odd/.git/HEAD": ""}, ("core/odd/.git/objects",), id="no-refs"),
        pytest.param({"core/odd/.git/HEAD": ""}, ("core/odd/.git/refs",), id="no-objects"),
        pytest.param(
            {}, ("core/odd/.git/objects", "core/odd/.git/refs"), id="no-head"
        ),
        pytest.param({"core/odd/.git": "gitdir: /nowhere\n"}, (), id="gitdir-names-nothing"),
        pytest.param(
            {"core/odd/.git": "gitdir: ../../elsewhere\n"},
            ("elsewhere",),
            id="gitdir-without-head",
        ),
        pytest.param(
            {"core/odd/.git": "../../elsewhere\n", "elsewhere/HEAD": ""},
            (),
            id="no-gitdir-line",
        ),
        pytest.param({"core/odd/.git": "gitdir: \n", "core/odd/HEAD": ""}, (), id="empty-gitdir"),
    ],
)
def test_a_directory_whose_git_entry_is_no_repository_is_listed(files, directories):
    extra = {**files, "core/odd/file.py": ""}
    inside = [path for path in extra if path.startswith("core/odd/") and "/.git" not in path]

    assert listed(tree(checkout(extra), directories=directories)) == tracked_and(*inside)


def test_a_directory_holding_tracked_files_is_descended_whatever_it_holds():
    files = checkout({"core/tools/.git/HEAD": "", "core/tools/new.py": ""})
    reader = tree(files, directories=("core/tools/.git/objects", "core/tools/.git/refs"))

    assert listed(reader) == tracked_and("core/tools/new.py")


def test_an_other_entry_is_skipped():
    reader = tree(checkout(), others=("core/fifo", "uv.lock"))

    assert listed(reader) == tracked_and()


def test_a_missing_index_lists_untracked_files_only():
    files = checkout(
        {".gitignore": "a.py\n"},
        without=(".git/index", "skills/x/SKILL.md"),
    )
    reader = tree(files, directories=(".git",))

    assert listed(reader) == sorted(set(TRACKED) - {"core/a.py", "skills/x/SKILL.md"})


def test_a_name_absent_from_disk_gives_its_tracked_paths():
    files = checkout(without=("skills/x/SKILL.md", "skills/café/ñ.md", ".python-version"))

    assert listed(tree(files)) == tracked_and()


def test_nothing_outside_the_names_is_listed():
    outside = ("docs/new.md", "core-extra/new.txt", "corex", "uv.lock.bak", "new.md")

    assert listed(tree(checkout(dict.fromkeys(outside, "")))) == tracked_and()


@pytest.mark.parametrize(
    ("extra", "also"),
    [
        pytest.param({"uv.lock": ""}, ("uv.lock",), id="untracked"),
        pytest.param({"uv.lock": "", ".gitignore": "uv.lock\n"}, (), id="ignored"),
        pytest.param({".gitignore": ".python-version\n"}, (), id="tracked-though-ignored"),
    ],
)
def test_a_root_file_tracked_untracked_or_ignored(extra, also):
    assert listed(tree(checkout(extra))) == tracked_and(*also)


def test_an_ignored_name_gives_only_its_tracked_paths():
    reader = checked(tree(checkout({".gitignore": "/skills\n", "skills/new.md": ""})))

    assert listed(reader) == tracked_and()
    assert call(TOP / "skills") not in reader.entries.call_args_list


ELSEWHERE = Path("/repo/.git")
RELATIVE = Path("/work/repo.git")


def linked(
    gitfile: str, *, git_dir: Path, common: Path, commondir: str | None
) -> dict[Path, bytes]:
    """The files of a work tree whose `.git` is a file naming `git_dir`."""
    files = checkout(without=(".git/index",))
    files[TOP / ".git"] = gitfile.encode()
    files[git_dir / "index"] = INDEX
    files[common / "info/exclude"] = b"*.tmp\n"
    if commondir is not None:
        files[git_dir / "commondir"] = commondir.encode()
    return files


@pytest.mark.parametrize(
    "files",
    [
        pytest.param(checkout({".git/info/exclude": "*.tmp\n"}), id="folder"),
        pytest.param(
            linked(
                "gitdir: ../repo.git\n", git_dir=RELATIVE, common=RELATIVE, commondir=None
            ),
            id="relative-gitdir",
        ),
        pytest.param(
            linked(
                f"gitdir: {ELSEWHERE}\n", git_dir=ELSEWHERE, common=ELSEWHERE, commondir=None
            ),
            id="absolute-gitdir",
        ),
        pytest.param(
            linked(
                f"gitdir: {ELSEWHERE}/worktrees/top\n",
                git_dir=ELSEWHERE / "worktrees/top",
                common=ELSEWHERE,
                commondir="../..\n",
            ),
            id="relative-commondir",
        ),
        pytest.param(
            linked(
                f"gitdir: {ELSEWHERE}\n",
                git_dir=ELSEWHERE,
                common=RELATIVE,
                commondir=f"{RELATIVE}\n",
            ),
            id="absolute-commondir",
        ),
    ],
)
def test_each_git_dir_form_is_followed(files):
    files = {**files, TOP / "core/x.tmp": b"", TOP / "core/new.py": b""}

    assert listed(tree(files)) == tracked_and("core/new.py")


def _gitfile(content: str, extra: Mapping[Path, bytes] | None = None) -> FakeTreeReader:
    files = checkout(without=(".git/index",))
    files[TOP / ".git"] = content.encode()
    files.update(extra or {})
    return tree(files)


def _worktree(commondir: str, config: str) -> FakeTreeReader:
    git_dir = ELSEWHERE / "worktrees/top"
    files = linked(f"gitdir: {git_dir}\n", git_dir=git_dir, common=ELSEWHERE, commondir=commondir)
    files[ELSEWHERE / "config"] = config.encode()
    return tree(files)


def _refusing(place: Path) -> TreeReader:
    """A reader whose read of `place`, a file that is there, the system refuses."""
    fake = tree(
        checkout(
            {
                ".git/commondir": ".\n",
                ".git/config": "",
                ".git/info/exclude": "",
                ".gitignore": "",
                "core/.gitignore": "",
            }
        )
    )
    mock = checked(fake)

    def read_bytes(path: Path) -> bytes:
        if path == place:
            raise PermissionError(13, "Permission denied", str(path))
        return fake.read_bytes(path)

    mock.read_bytes.side_effect = read_bytes
    return mock


def _no_git() -> FakeTreeReader:
    return tree({path: data for path, data in checkout().items() if ".git" not in path.parts})


def _git_as(kind: str) -> FakeTreeReader:
    files = checkout(without=(".git/index",))
    if kind == "link":
        return tree(files, links={".git": "elsewhere"})
    return tree(files, others=(".git",))


def _checkout_with(extra: Mapping[str, str]) -> FakeTreeReader:
    return tree(checkout(extra))


def _not_a_file(name: str, shape: str) -> FakeTreeReader:
    files = checkout(without=(".git/index",) if name == "index" else ())
    place = f".git/{name}"
    if shape == "directory":
        return tree(files, directories=(place,))
    if shape == "link":
        return tree(files, links={place: "elsewhere"})
    return tree(files, others=(place,))


UNSETTLED: list[tuple[str, Callable[[], TreeReader], type[BaseException] | None]] = [
    ("no-git", _no_git, None),
    ("git-is-a-link", lambda: _git_as("link"), None),
    ("git-is-a-fifo", lambda: _git_as("other"), None),
    ("no-gitdir-line", lambda: _gitfile("somewhere\n"), None),
    # As long as `gitdir: ` and followed by a real folder, so only the prefix refuses it.
    ("another-prefix", lambda: _gitfile(f"gitdix: {TOP}/skills\n"), None),
    ("empty-gitdir", lambda: _gitfile("gitdir: \n"), None),
    ("gitdir-names-nothing", lambda: _gitfile("gitdir: /nowhere\n"), None),
    ("gitdir-names-a-file", lambda: _gitfile(f"gitdir: {TOP}/core/a.py\n"), None),
    ("commondir-names-nothing", lambda: _worktree("/nowhere\n", ""), None),
    ("empty-commondir", lambda: _worktree("\n", ""), None),
    ("sha256-in-the-common-config", lambda: _worktree("../..\n", "objectformat=sha256"), None),
    *(
        (f"config-{number}", lambda text=text: _checkout_with({".git/config": text}), None)
        for number, text in enumerate(
            [
                "[extensions]\n\tobjectformat = sha256\n",
                "[extensions]\n\tobjectFormat = SHA256\n",
                "[Extensions]\r\n\tOBJECTFORMAT=Sha256 # why\r\n",
                '[extensions] objectformat = "sha256"\n',
                "[extensions]\n\tobjectformat\n",
            ]
        )
    ),
    ("unreadable-index", lambda: _checkout_with({".git/index": "junk"}), UnreadableIndex),
    *(
        (f"{name}-is-a-{shape}", lambda n=name, s=shape: _not_a_file(n, s), OSError)
        for name in ("index", "config")
        for shape in ("directory", "link", "fifo")
    ),
    *(
        (f"untranslatable-in-{place}", lambda p=place: _checkout_with({p: "[z-a]\n"}),
         UntranslatablePattern)
        for place in (".gitignore", "core/tools/.gitignore", ".git/info/exclude")
    ),
    *(
        (f"refused-{place}", lambda p=place: _refusing(TOP / p), PermissionError)
        for place in (
            ".git/commondir",
            ".git/config",
            ".git/index",
            ".git/info/exclude",
            ".gitignore",
            "core/.gitignore",
        )
    ),
]


@pytest.mark.parametrize(
    ("build", "cause"),
    [pytest.param(build, cause, id=name) for name, build, cause in UNSETTLED],
)
def test_each_case_git_files_do_not_settle_raises(build, cause):
    reader = build()

    with pytest.raises(ListingUnavailable) as raised:
        work_tree_listing(TOP, names=NAMES, reader=reader)

    if cause is None:
        assert raised.value.__cause__ is None
    else:
        assert isinstance(raised.value.__cause__, cause)


def test_a_git_file_that_is_a_file_the_system_refuses_raises():
    fake = _gitfile("gitdir: /nowhere\n")
    reader = checked(fake)
    reader.read_bytes.side_effect = PermissionError(13, "Permission denied")

    with pytest.raises(ListingUnavailable) as raised:
        work_tree_listing(TOP, names=NAMES, reader=reader)

    assert isinstance(raised.value.__cause__, PermissionError)


@pytest.mark.parametrize(
    "config",
    [
        "[extensions]\n\tobjectformat = sha1\n",
        "[extensions]\n\tobjectFormat=SHA1\n",
        '[extensions]\n\tobjectformat = "sha1" ; why\n',
        "# objectformat = sha256\n",
        "[extensions]\n\t; objectformat = sha256\n",
        "[core]\n\tbare = false\n",
        '[alias]\n\tshow = "!echo objectformat = sha256"\n',
    ],
)
def test_a_sha1_or_commented_object_format_passes(config):
    assert listed(tree(checkout({".git/config": config}))) == tracked_and()


@pytest.mark.parametrize("gone", [FileNotFoundError, NotADirectoryError])
def test_a_directory_or_gitignore_gone_during_the_walk_is_skipped(gone):
    fake = tree(
        checkout(
            {
                "core/gone/new.py": "",
                "core/kept/.gitignore": "new.py\n",
                "core/kept/new.py": "",
                "skills/new.md": "",
            }
        )
    )
    reader = checked(fake)

    def entries(directory: Path):
        if directory == TOP / "core/gone":
            raise gone(str(directory))
        return fake.entries(directory)

    def read_bytes(path: Path) -> bytes:
        if path == TOP / "core/kept/.gitignore":
            raise FileNotFoundError(str(path))
        return fake.read_bytes(path)

    reader.entries.side_effect = entries
    reader.read_bytes.side_effect = read_bytes

    assert listed(reader) == tracked_and(
        "core/kept/.gitignore", "core/kept/new.py", "skills/new.md"
    )


def test_a_directory_the_system_refuses_to_list_is_left_out_as_git_leaves_it():
    fake = tree(checkout({"core/closed/new.py": "", "core/new.py": ""}))
    reader = checked(fake)

    def entries(directory: Path):
        if directory == TOP / "core/closed":
            raise PermissionError(13, "Permission denied", str(directory))
        return fake.entries(directory)

    reader.entries.side_effect = entries

    assert listed(reader) == tracked_and("core/new.py")
