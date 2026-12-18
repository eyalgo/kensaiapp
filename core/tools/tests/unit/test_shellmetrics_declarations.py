"""Independent pretty-stream eligibility, never inferred from measured CSV."""
from __future__ import annotations

import pytest

from kensai.adapters.code_quality.shellmetrics_declarations import declarations
from kensai.domain.code_quality.model import Population, SourceFile
from kensai.ports.code_quality import AnalysisError, PORTABLE_MODULES


SOURCE = SourceFile("a.sh", "Shell", Population.PRODUCTION, b":\n" * 40)


def pretty(body):
    return "shellmetrics_wrapper ()\n{\n" + body + "\n}\n"


@pytest.mark.parametrize("opening,closing", [("'", "'"), ('"', '"'), ("$'", "'")])
@pytest.mark.parametrize("indent", ["", "    ", "        "])
def test_header_shaped_literals_do_not_declare_functions(opening, closing, indent):
    output = pretty(f"    printf %s {opening}text\n{indent}function fake_L2 ()\n{closing}\n"
                    "    function real_L8 ()\n    { :; }")
    assert declarations(output, SOURCE) == {("real", 8)}


def test_quoted_heredoc_headers_are_data():
    output = pretty("    cat <<'END'\n    function fake_L2 ()\nEND\n"
                    "    function real_L8 ()\n    { :; }")
    assert declarations(output, SOURCE) == {("real", 8)}


def test_quoted_wrapper_text_cannot_change_the_real_wrapper():
    output = pretty("    printf %s 'text\n                shellmetrics_wrapper ()\n'\n"
                    "    function real_L8 ()\n    { :; }")
    assert declarations(output, SOURCE) == {("real", 8)}
    with pytest.raises(AnalysisError, match="wrapper"):
        declarations("printf %s 'text\nshellmetrics_wrapper ()\n'\n", SOURCE)


@pytest.mark.parametrize("prefix", ["    printf %s 'a'\"b\";\n", "    printf %s \"a\\\"b\";\n",
                                    "    printf %s 'a\n' ; :\n"])
def test_real_declarations_resume_after_literals_and_substitutions(prefix):
    output = pretty(prefix + '    value="$(\n        function nested_L3 ()\n'
                    '        { :; }\n    )";\n    function real_L8 ()\n    { :; }')
    assert declarations(output, SOURCE) == {("nested", 3), ("real", 8)}


@pytest.mark.parametrize("output", ["", "not a wrapper\n", pretty("    function bad_L0 ()"),
    pretty("    function bad_L41 ()"), pretty("    function bad_Lx ()"),
    pretty("    function f_L2 ()\n    function f_L2 ()"), "shellmetrics_wrapper (\n"])
def test_invalid_declaration_markers_are_refused(output):
    with pytest.raises(AnalysisError):
        declarations(output, SOURCE)


@pytest.mark.parametrize("content", [b"", b"# comment\n\n"])
def test_empty_and_comment_only_sources_allow_empty_pretty(content):
    assert declarations("", SourceFile("a.sh", "Shell", Population.PRODUCTION, content)) == set()


def test_escaped_newline_cannot_begin_a_declaration():
    output = pretty("    printf %s \\\n    function fake_L2 ()\n    function real_L8 ()\n    { :; }")
    assert declarations(output, SOURCE) == {("real", 8)}


def test_portable_inventory_includes_the_declaration_reader():
    assert "kensai/adapters/code_quality/shellmetrics_declarations.py" in PORTABLE_MODULES


def test_parser_keyword_wrapper_is_not_an_unmarked_source_function():
    output = pretty("    function shellmetrics_wrapper ()\n    {\n"
                    "        function real_L8 ()\n        { :; }\n    }")
    assert declarations(output, SOURCE) == {("real", 8)}


def test_original_substitution_indentation_and_inline_body_are_retained():
    output = pretty('    function outer_L1 ()\n    {\n        value="$(\n'
                    '  nested_L3() { :; }\n  nested\n)"\n    }')
    assert declarations(output, SOURCE) == {("outer", 1), ("nested", 3)}


def test_parser_can_put_a_nested_header_on_the_substitution_opening_line():
    output = pretty('    function outer_L1 ()\n    {\n'
                    '        value="$(function nested_L3 ()\n{\n    :\n}\nnested)"\n    }')
    assert declarations(output, SOURCE) == {("outer", 1), ("nested", 3)}


def test_arithmetic_shifts_do_not_start_heredoc_data():
    output = pretty('    function before_L1 ()\n    {\n'
                    '        value=$(((1 << 2) + 1))\n'
                    '        (( value = value << 1 ))\n    }\n'
                    '    function after_L8 ()\n    { :; }')
    assert declarations(output, SOURCE) == {("before", 1), ("after", 8)}


def test_here_string_data_does_not_start_a_heredoc():
    output = pretty('    function before_L1 ()\n    {\n'
                    '        read value <<< literal\n    }\n'
                    '    function after_L8 ()\n    { :; }')
    assert declarations(output, SOURCE) == {("before", 1), ("after", 8)}


@pytest.mark.parametrize("delimiter", ["END-DATA", "END DATA", ""])
def test_quoted_heredoc_delimiter_preserves_its_whole_literal_value(delimiter):
    output = pretty(f"    cat <<'{delimiter}'\n    function fake_L2 ()\n{delimiter}\n"
                    "    function real_L8 ()\n    { :; }")
    assert declarations(output, SOURCE) == {("real", 8)}
