"""The journey server's licence bar and its dead-reference bar, each a function over files and text
handed to it, checked on trees written in `tmp_path`.

The walk over the server's real files, from its start file, and the reads of git are in
`integration/test_server_bars_integration.py`.
"""

from __future__ import annotations

import subprocess
from pathlib import Path
from unittest.mock import call, create_autospec

import pytest
from server_test_support import (
    ENTRY,
    HEADER_SOURCE,
    LAYERED,
    PACKAGE_PATH,
    GitIgnore,
    GitIgnoreError,
    PathOutcome,
    header,
    licence_problems,
    path_report,
    server_files,
    _dead,
    _tokens,
)

STANDARD_LIBRARY_ENTRY = "    standard library: Python Software Foundation License (PSF-2.0)"
PROJECT_FOLDER = "system/projects/tools"  # test-isolation: allowed — a tracked folder, the base


def _core_folder(root: Path, files: dict[str, str]) -> Path:
    core = root / "core"
    for name, source in files.items():
        (core / name).parent.mkdir(parents=True, exist_ok=True)
        (core / name).write_text(source, encoding="utf-8")
    return core


def _header(*entries: str) -> str:
    return "Prose.\n\nLicences:\n\nProse.\n\n" + "\n".join(entries) + "\n"


def _licence_problems_of(root: Path, files: dict[str, str], header: str) -> list[str]:
    core = _core_folder(root, files)
    return licence_problems(server_files(core / ENTRY), header)


def test_an_import_of_a_package_the_header_does_not_name_fails_naming_the_file_and_the_import(
    tmp_path,
):
    problems = _licence_problems_of(
        tmp_path,
        {ENTRY: "import requests\n"},
        _header(STANDARD_LIBRARY_ENTRY),
    )

    assert any(
        "kensaiapp_server.py" in problem
        and "requests" in problem
        and "neither the standard library nor a package the header names" in problem
        for problem in problems
    )


def test_a_named_package_under_gpl_3_0_fails_naming_it_and_the_licence(tmp_path):
    problems = _licence_problems_of(
        tmp_path,
        {ENTRY: "import requests\n"},
        _header(STANDARD_LIBRARY_ENTRY, "    requests: GNU General Public License (GPL-3.0)"),
    )

    assert any("requests" in problem and "GPL-3.0" in problem for problem in problems)
    assert any(
        problem.startswith("kensaiapp_server.py:")
        and "requests" in problem
        and "GPL-3.0" in problem
        for problem in problems
    ), "the import itself is reported, and not only the entry"


def test_a_header_with_no_licences_section_fails(tmp_path):
    problems = _licence_problems_of(
        tmp_path, {ENTRY: "import json\n"}, "Prose, and no licence passage.\n"
    )

    assert any("no Licences: section" in problem for problem in problems)


def test_a_standard_library_entry_under_gpl_3_0_fails_naming_the_standard_library_and_the_licence(
    tmp_path,
):
    problems = _licence_problems_of(
        tmp_path,
        {ENTRY: "import json\n"},
        _header("    standard library: GNU General Public License (GPL-3.0)"),
    )

    assert any("standard library" in problem and "GPL-3.0" in problem for problem in problems)


def test_a_header_naming_another_package_but_not_the_standard_library_fails(tmp_path):
    problems = _licence_problems_of(
        tmp_path,
        {ENTRY: "import json\nimport requests\n"},
        _header("    requests: Apache Licence 2.0 (Apache-2.0)"),
    )

    assert any("standard library" in problem and "no entry" in problem for problem in problems)
    assert not any("requests" in problem for problem in problems)


def test_an_import_inside_a_function_body_is_listed(tmp_path):
    problems = _licence_problems_of(
        tmp_path,
        {ENTRY: "def serve():\n    import requests\n"},
        _header(STANDARD_LIBRARY_ENTRY),
    )

    assert any("requests" in problem for problem in problems)


def test_an_import_of_a_server_file_passes_without_an_entry(tmp_path):
    problems = _licence_problems_of(
        tmp_path,
        {
            ENTRY: "from kensai_mcp.domain.journey.mcp_stdio import StdioServer\n",
            f"mcp/{LAYERED}/domain/journey/mcp_stdio.py": "import json\n",
        },
        _header(STANDARD_LIBRARY_ENTRY),
    )

    assert problems == []


# ---- the path check -----------------------------------------------------------------------------


def _path_report(
    root: Path,
    files: dict[str, str],
    header: str = "Prose, and no path.\n",
    ignored: frozenset[str] = frozenset(),
):
    """The path check over a tree written in `root`, with a GitIgnore that answers from a set."""
    _core_folder(
        root,
        {
            ENTRY: "from kensai_mcp.entrypoints.kensaiapp.server import main\n",
            f"{PACKAGE_PATH}/server.py": "import json\n",
        },
    )
    for relative, text in files.items():
        (root / relative).parent.mkdir(parents=True, exist_ok=True)
        (root / relative).write_text(text, encoding="utf-8")
    ignore = create_autospec(GitIgnore, spec_set=True, instance=True)
    ignore.ignores.side_effect = lambda relative_path: relative_path in ignored
    return path_report(root, header, ignore, PROJECT_FOLDER)


def test_a_passage_naming_a_path_that_does_not_exist_fails_naming_the_path_and_the_passage(
    tmp_path,
):
    report = _path_report(
        tmp_path,
        {"core/docs/a.md": "The server server.py reads core/tools/journey_serve.py.\n"},
    )

    [dead] = _dead(report)
    assert dead.token == "core/tools/journey_serve.py"
    assert dead.source == "core/docs/a.md"
    assert dead.passage == "The server server.py reads core/tools/journey_serve.py."
    for named in (dead.token, dead.source, dead.passage):
        assert named in dead.message


def test_tools_list_and_launcher_md_are_not_listed_as_paths(tmp_path):
    text = "server.py answers tools/list and reads launcher.md.\n"
    report = _path_report(tmp_path, {"core/docs/a.md": text})

    assert "tools/list" not in _tokens(report)
    assert "launcher.md" not in _tokens(report)


def test_a_path_in_a_separate_paragraph_that_names_no_server_file_is_not_listed(tmp_path):
    text = "A paragraph naming server.py.\n\nAnother, core/tools/chain_board.py.\n"
    report = _path_report(tmp_path, {"core/docs/a.md": text})

    assert "core/tools/chain_board.py" not in _tokens(report)
    assert _dead(report) == []


def test_a_nested_line_of_a_list_entry_belongs_to_the_entry_s_passage(tmp_path):
    text = "- The entry names server.py,\n  - and a nested line names core/tools/gone.py.\n"
    report = _path_report(tmp_path, {"core/docs/a.md": text})

    assert [entry.token for entry in _dead(report)] == ["core/tools/gone.py"]


def test_a_path_under_an_ignored_folder_that_does_not_exist_passes_as_run_time(tmp_path):
    text = "server.py writes system/logs/ and system/logs/deeper/state.json.\n"
    report = _path_report(tmp_path, {"core/docs/a.md": text}, ignored=frozenset({"system/logs/"}))

    assert _dead(report) == []
    assert {(entry.token, entry.outcome) for entry in report} >= {
        ("system/logs/", PathOutcome.RUN_TIME),
        ("system/logs/deeper/state.json", PathOutcome.RUN_TIME),
    }


def test_a_path_holding_a_placeholder_is_listed_and_not_tested(tmp_path):
    text = "server.py keeps system/logs/chain-<project>-state.json, core/tools/*.py.\n"
    report = _path_report(tmp_path, {"core/docs/a.md": text})

    assert {(entry.token, entry.outcome) for entry in report} >= {
        ("system/logs/chain-<project>-state.json", PathOutcome.PLACEHOLDER),
        ("core/tools/*.py", PathOutcome.PLACEHOLDER),
    }
    assert _dead(report) == []


def test_a_path_holding_a_shell_variable_is_listed_as_a_placeholder(tmp_path):
    text = "server.py reads core/tools/$NAME.json when it starts.\n"
    report = _path_report(tmp_path, {"core/docs/a.md": text})

    assert ("core/tools/$NAME.json", PathOutcome.PLACEHOLDER) in {
        (entry.token, entry.outcome) for entry in report
    }
    assert _dead(report) == []


def test_an_absolute_path_is_not_a_path(tmp_path):
    text = "server.py may keep its state in /opt/kensai/state.json on one machine.\n"
    report = _path_report(tmp_path, {"core/docs/a.md": text})

    assert [token for token in _tokens(report) if "state.json" in token] == []


def test_a_markdown_link_target_is_read_as_the_path(tmp_path):
    text = "server.py is described in [the guide](core/docs/gone_guide.md).\n"
    report = _path_report(tmp_path, {"core/docs/a.md": text})

    assert [entry.token for entry in _dead(report)] == ["core/docs/gone_guide.md"]


def test_a_url_is_not_a_path(tmp_path):
    text = "server.py is described at https://example.com/docs/guide.html here.\n"
    report = _path_report(tmp_path, {"core/docs/a.md": text})

    assert [token for token in _tokens(report) if "example.com" in token] == []


def test_a_bare_server_file_name_is_looked_for_in_core_mcp(tmp_path):
    text = "The start file kensaiapp_server.py starts the server.\n"

    report = _path_report(tmp_path, {"core/docs/a.md": text})

    assert ("kensaiapp_server.py", PathOutcome.EXISTS) in {
        (entry.token, entry.outcome) for entry in report
    }


def test_a_path_relative_to_a_folder_above_its_source_file_resolves(tmp_path):
    files = {
        "core/doctrine/setup/shared.md": "A guide.\n",
        "core/doctrine/deep/guide.md": "server.py is set up by setup/shared.md.\n",
    }
    report = _path_report(tmp_path, files)

    assert ("setup/shared.md", PathOutcome.EXISTS) in {(e.token, e.outcome) for e in report}


def test_a_path_relative_to_a_folder_the_same_passage_names_resolves(tmp_path):
    entry = "- server.py: the folder skills/one/stamp/ holds scripts/stamp.py\n"
    files = {"skills/one/stamp/scripts/stamp.py": "pass\n", "core/docs/a.md": entry}
    report = _path_report(tmp_path, files)

    assert ("scripts/stamp.py", PathOutcome.EXISTS) in {(e.token, e.outcome) for e in report}


def test_a_rooted_path_is_not_rescued_by_another_base(tmp_path):
    files = {
        "core/doctrine/core/missing.py": "pass\n",
        "core/doctrine/guide.md": "server.py and core/missing.py.\n",
    }
    report = _path_report(tmp_path, files)

    assert [entry.token for entry in _dead(report)] == ["core/missing.py"]


def test_a_changelog_entry_naming_a_path_that_no_longer_exists_is_not_a_dead_path(tmp_path):
    entry = "- The server server.py was once at core/tools/gone_server.py.\n"
    report = _path_report(tmp_path, {"core/doctrine/CHANGELOG.md": entry})

    assert "core/tools/gone_server.py" not in _tokens(report)
    assert _dead(report) == []


def test_a_dead_path_in_the_header_fails_naming_the_header(tmp_path):
    report = _path_report(tmp_path, {}, header="The server reads core/tools/gone_header.py.\n")

    [dead] = _dead(report)
    assert dead.token == "core/tools/gone_header.py"
    assert dead.source == HEADER_SOURCE


def test_git_ignore_reads_exit_0_as_ignored_exit_1_as_not_and_any_other_exit_raises(tmp_path):
    run = create_autospec(subprocess.run)
    git_ignore = GitIgnore(tmp_path, run)
    command = ["git", "-C", str(tmp_path), "check-ignore", "-q", "--", "system/logs/"]

    run.return_value = subprocess.CompletedProcess(command, 0)
    assert git_ignore.ignores("system/logs/") is True
    run.return_value = subprocess.CompletedProcess(command, 1)
    assert git_ignore.ignores("system/logs/") is False
    run.return_value = subprocess.CompletedProcess(command, 128)
    with pytest.raises(GitIgnoreError):
        git_ignore.ignores("system/logs/")

    assert run.mock_calls == [call(command, capture_output=True, text=True, check=False)] * 3
