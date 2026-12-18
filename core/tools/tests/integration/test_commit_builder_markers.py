"""Tests of `commit_builder.py`: a merge's bump, and the `markers` operation."""

from __future__ import annotations

import subprocess
from pathlib import Path

from kensai.entrypoints.commit_builder import commit_builder
from kensai.domain.commit_builder.marker_location import locate_marker

from test_commit_builder_support import (
    _READ_TEXT,
    _branch_with_edit,
    _merge_with_bump,
    _python_module,
    _shell_script,
)


def test_merge_bump_of_a_plugin_moves_its_own_version_not_a_nested_one(tmp_path):
    manifest = tmp_path / "core/plugin.json"
    manifest.parent.mkdir()
    manifest.write_text(
        '{"dependencies": {"version": "1.0.0"}, "version": "1.0.0", "name": "m"}\n'
    )
    main_branch = _branch_with_edit(
        tmp_path, "core/plugin.json", lambda: manifest.write_text(
            manifest.read_text().replace('"m"', '"m2"')
        ),
    )

    assert _merge_with_bump(tmp_path, main_branch, "core/plugin.json=patch") == 0
    assert manifest.read_text() == (
        '{"dependencies": {"version": "1.0.0"}, "version": "1.0.1", "name": "m2"}\n'
    )


def test_merge_bump_prepends_a_shell_entry_and_keeps_the_old_one(tmp_path):
    script = tmp_path / "core/script.sh"
    _shell_script(script, [("1.4.0", "the previous change")])
    before_line = "# Version: 1.4.0 — the previous change"
    main_branch = _branch_with_edit(
        tmp_path, "core/script.sh", lambda: script.write_text(
            script.read_text().replace('echo "hi"', 'echo "hello"')
        ),
    )

    assert _merge_with_bump(
        tmp_path, main_branch, "core/script.sh=minor",
        description="the greeting is spelled out",
    ) == 0
    lines = script.read_text().splitlines()
    # The new entry sits directly above the old one, and carries the merge's
    # own description — never the old entry's, which belongs to 1.4.0.
    assert "# Version: 1.5.0 — the greeting is spelled out" in lines
    assert before_line in lines, "the previous entry was rewritten, not kept"
    assert lines.index("# Version: 1.5.0 — the greeting is spelled out") == (
        lines.index(before_line) - 1
    )
    assert 'echo "hello"' in script.read_text()


def test_a_shell_bump_leaves_the_change_name_out_of_the_version_note(tmp_path):
    # The 2026-10-26 hooks merge: the seal's description ended in the change's key, and the
    # shell form copied it into two `core/githooks/` headers. The merge subject keeps the whole
    # description; the note in the file drops every segment the neutrality check would report.
    description = "hooks run on the locked python — tools change 2026-10-26_hooks-run-on-the-locked-python"
    script = tmp_path / "core/script.sh"
    _shell_script(script, [("1.2.0", "the previous change")])
    main_branch = _branch_with_edit(
        tmp_path, "core/script.sh", lambda: script.write_text(
            script.read_text().replace('echo "hi"', 'echo "hello"')
        ),
    )

    assert _merge_with_bump(
        tmp_path, main_branch, "core/script.sh=minor", description=description,
    ) == 0
    lines = script.read_text().splitlines()
    assert "# Version: 1.3.0 — hooks run on the locked python" in lines
    assert "2026-10-26_hooks-run-on-the-locked-python" not in script.read_text()
    subject = subprocess.run(
        ["git", "-C", str(tmp_path), "log", "-1", "--format=%s"],
        capture_output=True, text=True, check=True,
    ).stdout
    assert description in subject


def test_a_non_shell_bump_is_untouched_by_the_description(tmp_path):
    # Only the shell form writes the description into the file; the other four move a bare
    # value in place, so a dated stem in the description lands nowhere it could be reported.
    tool = tmp_path / "core/tool.py"
    _python_module(tool, "1.0.0")
    main_branch = _branch_with_edit(
        tmp_path, "core/tool.py",
        lambda: _python_module(tool, "1.0.0", preamble="\n# an added behaviour\n"),
    )

    assert _merge_with_bump(
        tmp_path, main_branch, "core/tool.py=patch",
        description="tools change 2026-10-26_hooks-run-on-the-locked-python",
    ) == 0
    assert '__version__ = "1.0.1"' in tool.read_text()


def test_a_shell_bump_folds_a_multiline_description_onto_one_line(tmp_path):
    # A comment line is one line. A description carrying a newline would break
    # the file it is written into, so whitespace is collapsed rather than
    # refused — the merge's `--description` is specified as one line, and this
    # is the guard for when it is not.
    script = tmp_path / "core/script.sh"
    _shell_script(script, [("1.0.0", "first")])
    main_branch = _branch_with_edit(
        tmp_path, "core/script.sh", lambda: script.write_text(
            script.read_text() + 'echo "more"\n'
        ),
    )

    assert _merge_with_bump(
        tmp_path, main_branch, "core/script.sh=patch",
        description="two lines\nbecome one",
    ) == 0
    assert "# Version: 1.0.1 — two lines become one" in script.read_text().splitlines()


def test_merge_bump_of_a_python_module_leaves_a_matching_string_alone(tmp_path):
    # The old `apply_bumps` did a whole-file `text.replace('"<current>"', …, 1)`
    # — safe for frontmatter, which is always first, and wrong for a module
    # whose docstring quotes the same value above the marker. The rewrite is
    # line-targeted, on the line the reader matched.
    tool = tmp_path / "core/tool.py"
    _python_module(tool, "1.0.0", preamble='\nEXAMPLE = "1.0.0"  # not the marker\n')
    main_branch = _branch_with_edit(
        tmp_path, "core/tool.py", lambda: tool.write_text(
            tool.read_text().replace("return 1", "return 2")
        ),
    )

    assert _merge_with_bump(tmp_path, main_branch, "core/tool.py=major") == 0
    text = tool.read_text()
    assert 'EXAMPLE = "1.0.0"  # not the marker' in text
    assert '__version__ = "2.0.0"' in text


def test_bump_refusal_names_every_form_it_looked_for(tmp_path, capsys):
    # A file carrying no marker of ANY form still refuses, before the merge
    # runs — and the refusal says which five forms were looked for, so the
    # caller can tell "wrong path" from "this file carries no marker".
    plain = tmp_path / "core/plain.md"
    plain.parent.mkdir()
    plain.write_text("no marker of any kind\n")
    main_branch = _branch_with_edit(
        tmp_path, "core/plain.md",
        lambda: plain.write_text("no marker of any kind, edited\n"),
    )

    def git(*args: str) -> str:
        return subprocess.run(
            ["git", "-C", str(tmp_path), *args],
            capture_output=True, text=True, check=True,
        ).stdout.strip()

    before = git("rev-parse", "HEAD")

    assert _merge_with_bump(tmp_path, main_branch, "core/plain.md=minor") != 0
    err = capsys.readouterr().err
    for form in ("version:", "__version__", "// Version:", "# Version:", "plugin.json"):
        assert form in err, f"the refusal never names the {form!r} form"
    assert git("rev-parse", "HEAD") == before


# ── `markers` subcommand — a third op beside `commit` and `merge`, printing
#    each path's version marker straight out of `locate_marker` — never a
#    second lookup (station `2026-09-08_the-builder-answers-a-files-marker`,
#    Reached-when 1-3) ─────────────────────────────────────────────────────

def test_markers_reports_one_path_form_line_and_semver(tmp_path, capsys):
    target = tmp_path / "a.md"
    target.write_text('---\nversion: "1.2.3"\n---\n# Title\n')

    exit_code = commit_builder.main(["markers", str(target)])

    assert exit_code == 0
    out = capsys.readouterr().out
    form, index, semver = locate_marker(target, read_marker_text=_READ_TEXT)
    assert form == "frontmatter"
    assert semver == "1.2.3"
    assert str(target) in out
    assert form in out
    assert semver in out
    # The REPORTED line is 1-based — what `grep -n`, an editor, and every
    # `path:line` citation in the doctrine mean. `locate_marker` returns a
    # 0-based index (its own docstring says "line index"), so the report adds
    # one. Asserting `str(index) in out` instead would pass by accident here:
    # index is 1 and "1" occurs inside the semver "1.2.3".
    assert f"line {index + 1}" in out


def test_markers_with_no_path_and_no_base_is_refused(capsys):
    exit_code = commit_builder.main(["markers"])

    captured = capsys.readouterr()
    assert exit_code == 1
    assert captured.out == ""
    assert captured.err == "commit_builder: markers needs --base <ref> or at least one path\n"


def test_markers_reads_a_crlf_frontmatter_files_marker(tmp_path, capsys):
    """The real reader translates `\\r\\n` to `\\n`, so a frontmatter block whose
    lines end `\\r\\n` still closes on `---` and its marker is found. A reader
    that kept the `\\r` would stop `lines.index("---", 1)` matching and answer
    "no marker"."""
    target = tmp_path / "crlf.md"
    target.write_bytes(b'---\r\nversion: "1.2.3"\r\n---\r\n# Title\r\n')

    exit_code = commit_builder.main(["markers", str(target)])

    assert exit_code == 0
    out = capsys.readouterr().out.strip("\n")
    assert out == f"{target}: frontmatter line 2 semver 1.2.3"


def test_markers_reported_line_agrees_with_grep_n(tmp_path, capsys):
    """The whole point of the subcommand is that a session stops grepping and
    asks the builder instead. If the two disagree about the line, there are
    still two answers standing — the defect the seed set out to remove. Marker
    sits on file line 5, deep enough that no off-by-one reads as plausible."""
    target = tmp_path / "deep.md"
    target.write_text('---\ntitle: x\nkind: y\nnote: z\nversion: "4.5.6"\n---\n# Body\n')

    exit_code = commit_builder.main(["markers", str(target)])

    assert exit_code == 0
    out = capsys.readouterr().out
    grep_n = next(
        i for i, line in enumerate(target.read_text().splitlines(), start=1)
        if line.startswith("version:")
    )
    assert grep_n == 5
    assert f"line {grep_n}" in out


def test_markers_reports_several_paths_one_row_each_in_order(tmp_path, capsys):
    first = tmp_path / "a.py"
    first.write_text('__version__ = "1.0.0"\n')
    second = tmp_path / "b.py"
    second.write_text('__version__ = "2.0.0"\n')

    exit_code = commit_builder.main(["markers", str(first), str(second)])

    assert exit_code == 0
    lines = capsys.readouterr().out.strip("\n").split("\n")
    assert len(lines) == 2
    assert str(first) in lines[0] and "1.0.0" in lines[0]
    assert str(second) in lines[1] and "2.0.0" in lines[1]


def test_markers_values_come_from_locate_marker_not_rederived(tmp_path, capsys):
    """A shell-form marker is the sharpest case: `locate_marker` walks a
    changelog stack and returns the *topmost* entry, per its own docstring
    (`core/tools/kensai/domain/commit_builder/marker_location.py`). A CLI that
    re-scanned the file with its own logic could easily pick a different
    entry; asserting byte-equality against the resolver's own return value is
    what pins that it never does."""
    target = tmp_path / "run.sh"
    target.write_text(
        "#!/bin/sh\n# Version: 2.0.0 — second\n# Version: 1.0.0 — first\necho hi\n"
    )

    exit_code = commit_builder.main(["markers", str(target)])

    assert exit_code == 0
    form, index, semver = locate_marker(target, read_marker_text=_READ_TEXT)
    assert form == "shell"
    out = capsys.readouterr().out.strip("\n")
    assert out == f"{target}: {form} line {index + 1} semver {semver}"


def test_markers_reports_the_workflow_form(tmp_path, capsys):
    """The fourth of `MARKER_FORMS` — the other three (frontmatter, python,
    shell) are covered above, and reached-when 1 asks for the form of any
    marker the resolver reads. A saved Workflow script carries a
    `// Version: x.y.z` comment below its `meta` block."""
    target = tmp_path / "flow.js"
    target.write_text("const meta = {};\n// Version: 1.4.0\nrun();\n")

    exit_code = commit_builder.main(["markers", str(target)])

    assert exit_code == 0
    located = locate_marker(target, read_marker_text=_READ_TEXT)
    assert located == ("workflow", 1, "1.4.0")
    form, index, semver = located
    out = capsys.readouterr().out.strip("\n")
    assert out == f"{target}: {form} line {index + 1} semver {semver}"


def test_markers_resolves_what_the_obvious_grep_cannot(capsys):
    """Reached-when 2, as the plan states it: **the subcommand's own** count
    equals the indented-anchor count and exceeds the `^version:` one. A
    skill's marker sits indented inside its frontmatter, so
    `grep -l '^version:'` misses every one of them.

    The two relations are asserted against the rows the subcommand printed,
    never grep against grep — a comparison between two greps is a property of
    the tree that holds whatever `markers` prints, so it would stay green
    against a subcommand that resolved nothing at all. No absolute number is
    pinned either: the plan calls the count "a property of the tree" that
    "may move"."""
    repo = Path(__file__).resolve().parents[4]
    # Both layouts: the flat `.claude/skills/` root holds almost nothing once the groups moved out,
    # so reading it alone would leave this comparison standing on one file.
    paths = sorted(
        str(p)
        for pattern in (".claude/skills/*/SKILL.md", "skills/*/.claude/skills/*/SKILL.md")
        for p in repo.glob(pattern)
    )
    assert paths, "no SKILL.md files found under either skills layout — fixture drift"

    exit_code = commit_builder.main(["markers", *paths])

    assert exit_code == 0
    rows = capsys.readouterr().out.strip("\n").split("\n")
    assert len(rows) == len(paths)
    resolved = sorted(
        row.split(": ", 1)[0] for row in rows if not row.endswith(": no marker")
    )
    indented = sorted(subprocess.run(
        ["grep", "-l", "^  version:", *paths],
        capture_output=True, text=True,
    ).stdout.splitlines())
    obvious = subprocess.run(
        ["grep", "-l", "^version:", *paths],
        capture_output=True, text=True,
    ).stdout.splitlines()
    assert resolved == indented
    assert len(resolved) > len(obvious)
