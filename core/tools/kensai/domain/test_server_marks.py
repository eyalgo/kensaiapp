"""Layer 1 — the judgment of the five marks over the index, and the reader that feeds it.

`check_staged` is handed a checked mock of `Git`. Every refusal line is written out here in full,
so a reworded one fails.

The check these tests cover judges this file too, so every planted text is built from single-line
string literals: no line of this file begins as an import of the server's package.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from pathlib import Path
from unittest.mock import call, create_autospec

import pytest

from kensai.domain.server_marks import check_staged
from kensai.ports.git import Git, GitError, TreeEntry

REPO = Path("/r")
KENSAI = "core/tools/kensai"
PLANTED = "core/tools/kensai/domain/planted.py"
SERVER_JOURNEY = "core/mcp/kensai_mcp/ports/journey.py"


def git_holding(
    index: Mapping[str, str] | Iterable[str], *, committed: Iterable[str] = ()
) -> Git:
    """A checked mock of `Git` whose index holds `index` and whose last commit holds `committed`.

    `index` is the paths the index holds, or a mapping of each path to the text of its file.
    """
    texts = dict(index) if isinstance(index, Mapping) else dict.fromkeys(index, "")
    git = create_autospec(Git, spec_set=True, instance=True)
    git.staged_entries.return_value = {
        path: TreeEntry("100644", f"id of {path}") for path in texts
    }
    git.head.return_value = "abc"
    git.tree_entries.return_value = {
        path: TreeEntry("100644", f"id of {path} at the commit") for path in committed
    }
    by_id = {f"id of {path}": text for path, text in texts.items()}
    git.blob_text.side_effect = lambda repo, object_id: by_id[object_id]
    return git


def refusals(
    index: Mapping[str, str] | Iterable[str], *, committed: Iterable[str] = ()
) -> list[str]:
    return check_staged(REPO, git=git_holding(index, committed=committed))


@pytest.mark.parametrize(
    ("path", "line"),
    [
        (
            "core/tools/kensai/entrypoints/kensaiapp/deep/er/x.py",
            "core/tools/kensai/entrypoints/kensaiapp/deep/er/x.py: "
            "sits in core/tools/kensai/entrypoints/kensaiapp/",
        ),
        (
            "core/tools/kensai/domain/journey/notes.md",
            "core/tools/kensai/domain/journey/notes.md: "
            "sits in core/tools/kensai/domain/journey/",
        ),
    ],
)
def test_a_file_below_a_server_folder_is_refused(path, line):
    assert refusals([path]) == [line]


@pytest.mark.parametrize(
    "path",
    [
        "core/tools/kensai/entrypoints/kensaiapp_journey/x.py",
        "core/tools/kensai/domain/journey",
    ],
)
def test_a_path_that_only_begins_like_a_server_folder_passes(path):
    assert refusals([path]) == []


@pytest.mark.parametrize("folder", ["ports", "adapters"])
@pytest.mark.parametrize("name", ["journey.py", "test_journey.py"])
def test_a_server_port_or_adapter_name_is_refused(folder, name):
    path = f"core/tools/kensai/{folder}/sub/{name}"

    assert refusals([path]) == [f"{path}: is {name} below core/tools/kensai/{folder}/"]


@pytest.mark.parametrize(
    "path",
    ["core/tools/kensai/domain/journey.py", "core/tools/kensai/ports/Journey.py"],
)
def test_the_port_or_adapter_mark_stays_below_ports_and_adapters(path):
    assert refusals([path]) == []


def test_a_name_a_server_module_bears_is_refused():
    server = "core/mcp/kensai_mcp/domain/journey/mcp_stdio.py"

    assert refusals(["core/tools/kensai/domain/mcp_stdio.py", server]) == [
        "core/tools/kensai/domain/mcp_stdio.py: "
        "shares its name with core/mcp/kensai_mcp/domain/journey/mcp_stdio.py"
    ]


@pytest.mark.parametrize(
    "server",
    ["core/mcp/tests/e2e/test_walks.py", "core/mcp/tests/server_test_support.py"],
)
def test_a_name_a_server_test_or_support_file_bears_is_refused(server):
    path = f"core/tools/kensai/domain/{server.rsplit('/', 1)[1]}"

    assert refusals([path, server]) == [f"{path}: shares its name with {server}"]


def test_the_server_path_named_is_the_first_in_path_order():
    index = [
        "core/tools/kensai/adapters/test_server.py",
        "core/mcp/tests/zz/test_server.py",
        "core/mcp/tests/unit/test_server.py",
    ]

    assert refusals(index, committed=["core/mcp/tests/zzz/test_server.py"]) == [
        "core/tools/kensai/adapters/test_server.py: "
        "shares its name with core/mcp/tests/unit/test_server.py"
    ]


def test_a_name_differing_only_in_case_passes():
    assert refusals(["core/tools/kensai/domain/Journey.py", SERVER_JOURNEY]) == []


@pytest.mark.parametrize("name", ["__init__.py", "__main__.py"])
def test_init_and_main_are_never_the_name_mark(name):
    server = f"core/mcp/kensai_mcp/{name}"

    assert refusals([f"core/tools/kensai/domain/{name}", server], committed=[server]) == []
    assert refusals([f"core/tools/kensai/domain/journey/{name}", server]) == [
        f"core/tools/kensai/domain/journey/{name}: sits in core/tools/kensai/domain/journey/"
    ]


def test_a_name_borne_only_directly_in_core_mcp_passes():
    path = "core/tools/kensai/adapters/conftest.py"
    below = "core/mcp/tests/unit/conftest.py"

    assert refusals([path, "core/mcp/conftest.py"], committed=["core/mcp/conftest.py"]) == []
    assert refusals([path, "core/mcp/conftest.py", below]) == [
        f"{path}: shares its name with {below}"
    ]


def test_a_name_only_the_last_commit_holds_is_refused():
    """The `git mv` back: one commit removes the server's file and adds it below `kensai/`."""
    server = "core/mcp/kensai_mcp/domain/journey/launcher_call.py"

    assert refusals(["core/tools/kensai/domain/launcher_call.py"], committed=[server]) == [
        "core/tools/kensai/domain/launcher_call.py: "
        "shares its name with core/mcp/kensai_mcp/domain/journey/launcher_call.py"
    ]


def test_an_unborn_branch_reads_names_from_the_index_alone():
    git = git_holding(["core/tools/kensai/domain/journey_x.py", "core/mcp/tests/journey_x.py"])
    git.head.side_effect = GitError(128, "fatal: Needed a single revision\n")

    assert check_staged(REPO, git=git) == [
        "core/tools/kensai/domain/journey_x.py: shares its name with core/mcp/tests/journey_x.py"
    ]
    git.tree_entries.assert_not_called()


def test_no_server_file_gives_no_name_mark():
    assert refusals(["core/tools/kensai/adapters/test_journey.py"]) == [
        "core/tools/kensai/adapters/test_journey.py: "
        "is test_journey.py below core/tools/kensai/adapters/"
    ]


@pytest.mark.parametrize(
    ("text", "line_number"),
    [
        ("import kensai_mcp\n", 1),
        ("x = 1\nimport kensai_mcp.domain.journey.reading\n", 2),
        ("import kensai_mcp.domain as journeys\n", 1),
        ("import os, kensai_mcp\n", 1),
        ("import os as system , kensai_mcp.ports as ports\n", 1),
        ("\n\nfrom kensai_mcp import x\n", 3),
        ("    from kensai_mcp.domain.journey import journey_reading\n", 1),
        ("def f():\n\tfrom kensai_mcp.domain.journey import journey_reading\n", 2),
        ("from\tkensai_mcp\timport\tx\n", 1),
        ("from kensai_mcp import*\n", 1),
        ("import kensai_mcp  # the server\n", 1),
        ("import kensai_mcp#the server\n", 1),
        ("import kensai_mcp, \\\n    os\n", 1),
        ("import kensai_mcp \\\n    as server\n", 1),
        ("import kensai_mcp as \\\n    server\n", 1),
        ("from kensai_mcp \\\n    import x\n", 1),
        ("x = 1\n    from kensai_mcp.domain.journey\\\n        import journey_reading\n", 2),
        ('"""An example:\n    import kensai_mcp\n"""\n', 2),
        ("import kensai_mcp\ndef broken(:\n", 1),
    ],
)
def test_each_import_form_is_refused_with_its_line_number(text, line_number):
    assert refusals({PLANTED: text}) == [f"{PLANTED}: imports kensai_mcp at line {line_number}"]


def test_a_parenthesised_from_import_is_refused_at_its_first_line():
    text = "x = 1\nfrom kensai_mcp.domain import (\n    journey,\n)\n"

    assert refusals({PLANTED: text}) == [f"{PLANTED}: imports kensai_mcp at line 2"]


def test_a_byte_order_mark_does_not_hide_the_first_line():
    """The mark is the file's encoding and no part of its first line, which Python reads past."""
    assert refusals({PLANTED: "\ufeffimport kensai_mcp\n"}) == [
        f"{PLANTED}: imports kensai_mcp at line 1"
    ]


def test_the_first_matching_line_is_reported():
    text = "import os\nfrom kensai_mcp import a\nimport kensai_mcp\n"

    assert refusals({PLANTED: text}) == [f"{PLANTED}: imports kensai_mcp at line 2"]


@pytest.mark.parametrize(
    "text",
    [
        "import kensai_mcpx\n",
        "from kensai_mcp_tools import x\n",
        "# import kensai_mcp\n",
        "    # from kensai_mcp import x\n",
        "from . import kensai_mcp\n",
        "from .kensai_mcp import x\n",
        'importlib.import_module("kensai_mcp")\n',
        "import os  # import kensai_mcp\n",
        "import os  # os, kensai_mcp\n",
        "import os.kensai_mcp\n",
        "import os as kensai_mcp\n",
        "from os import kensai_mcp\n",
        "from kensai_mcp imports nothing\n",
        "import kensai_mcp is how the server was once reached\n",
        "import kensai_mcp, the server's package, was once here\n",
        "import os, kensai_mcp and the rest of the server\n",
        "import kensai_mcp, then call it \\\n",
        'text = "import kensai_mcp"\n',
    ],
)
def test_a_line_that_only_resembles_the_import_passes(text):
    assert refusals({PLANTED: text}) == []


def test_a_statement_ends_at_the_first_hash_or_semicolon():
    assert refusals({PLANTED: "import os; import kensai_mcp\n"}) == []
    assert refusals({PLANTED: "import kensai_mcp; x = 1\n"}) == [
        f"{PLANTED}: imports kensai_mcp at line 1"
    ]


@pytest.mark.parametrize(
    ("text", "line_number"),
    [
        ("x = 1\r\nimport kensai_mcp\r\n", 2),
        ("x = 1\n\x0c\ny = 2\x0c\nimport kensai_mcp\n", 4),
    ],
)
def test_lines_are_counted_by_newline_alone(text, line_number):
    assert refusals({PLANTED: text}) == [f"{PLANTED}: imports kensai_mcp at line {line_number}"]


def test_only_a_py_file_is_judged_for_imports():
    assert refusals({"core/tools/kensai/entrypoints/run.sh": "import kensai_mcp\n"}) == []


def test_refusals_come_in_path_order_then_mark_order():
    server = "core/tools/kensai/entrypoints/kensaiapp/server.py"
    port = "core/tools/kensai/ports/journey.py"
    index = {
        port: "from kensai_mcp import x\n",
        server: "import kensai_mcp\n",
        "core/mcp/kensai_mcp/entrypoints/kensaiapp/server.py": "",
        SERVER_JOURNEY: "",
    }

    assert refusals(index) == [
        f"{server}: sits in core/tools/kensai/entrypoints/kensaiapp/",
        f"{server}: shares its name with core/mcp/kensai_mcp/entrypoints/kensaiapp/server.py",
        f"{server}: imports kensai_mcp at line 1",
        f"{port}: is journey.py below core/tools/kensai/ports/",
        f"{port}: shares its name with core/mcp/kensai_mcp/ports/journey.py",
        f"{port}: imports kensai_mcp at line 1",
    ]


def test_an_index_with_nothing_below_the_judged_folder_passes():
    assert refusals([]) == []
    assert refusals([SERVER_JOURNEY], committed=[SERVER_JOURNEY]) == []


def test_a_file_outside_the_judged_folder_is_not_judged():
    index = {"core/tools/kensaiX/journey.py": "import kensai_mcp\n", SERVER_JOURNEY: ""}

    assert refusals(index) == []


def test_content_is_read_only_for_judged_py_files():
    gitlink = "core/tools/kensai/domain/journey/vendored.py"
    server = "core/mcp/tests/vendored.py"
    git = git_holding(
        [PLANTED, f"{KENSAI}/domain/notes.md", server, "core/tools/kensaiX/x.py", gitlink]
    )
    git.staged_entries.return_value[gitlink] = TreeEntry("160000", "a commit elsewhere")

    lines = check_staged(REPO, git=git)

    assert lines == [
        f"{gitlink}: sits in core/tools/kensai/domain/journey/",
        f"{gitlink}: shares its name with {server}",
    ]
    assert git.blob_text.mock_calls == [call(REPO, f"id of {PLANTED}")]


def test_the_listings_cover_the_named_repository_and_folders():
    git = git_holding([PLANTED])

    check_staged(REPO, git=git)

    assert git.mock_calls == [
        call.staged_entries(
            REPO, under=("core/tools/kensai", "core/mcp/kensai_mcp", "core/mcp/tests")
        ),
        call.head(REPO),
        call.tree_entries(REPO, "abc", under=("core/mcp/kensai_mcp", "core/mcp/tests")),
        call.blob_text(REPO, f"id of {PLANTED}"),
    ]


@pytest.mark.parametrize("operation", ["staged_entries", "tree_entries", "blob_text"])
def test_a_git_error_from_a_read_reaches_the_caller(operation):
    git = git_holding([PLANTED])
    error = GitError(128, "fatal: bad object\n")
    getattr(git, operation).side_effect = error

    with pytest.raises(GitError) as raised:
        check_staged(REPO, git=git)

    assert raised.value is error
