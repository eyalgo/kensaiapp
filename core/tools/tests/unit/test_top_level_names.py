"""Unit contracts for the names a source file defines at its top level."""
import textwrap

import pytest

from kensai.domain.top_level_names import defined_names, names_in_source_order


def _source(text):
    return textwrap.dedent(text)


def test_python_definitions_at_column_zero_are_named():
    text = _source("""\
        def plain():
            pass
        async def awaited():
            pass
        class Shape:
            pass
        LIMIT = 3
        COUNT: int = 4
        """)
    assert defined_names("Python", text) == {"plain", "awaited", "Shape", "LIMIT", "COUNT"}


def test_a_python_method_or_nested_function_is_not_top_level():
    text = _source("""\
        class Shape:
            def area(self):
                def helper():
                    pass
                inner = 1
        if True:
            def conditional():
                pass
        """)
    assert defined_names("Python", text) == {"Shape"}


def test_a_re_export_assignment_is_not_a_definition():
    text = _source("""\
        moved = other.moved
        Shape = package.module.Shape  # kept importable
        alias = other.moved
        """)
    assert defined_names("Python", text) == {"alias"}


def test_a_keyword_line_or_a_comparison_names_nothing():
    text = _source("""\
        try:
            pass
        finally: done = 1
        else: other = 2
        value == 3
        total += 1
        annotated: int
        """)
    assert defined_names("Python", text) == frozenset()


def test_javascript_definitions_with_and_without_export_are_named():
    text = _source("""\
        function plain() {}
        export function shared() {}
        export default async function main() {}
        function* generate() {}
        class Shape {}
        export class Square {}
        const A = 1
        export let b = 2
        var $c = 3
          const nested = 4
        """)
    assert defined_names("JavaScript", text) == {
        "plain", "shared", "main", "generate", "Shape", "Square", "A", "b", "$c"}


def test_typescript_adds_interface_type_enum_and_abstract_class():
    text = _source("""\
        export interface Port {}
        type Row = string
        enum Colour {}
        export const enum Flag {}
        export abstract class Base {}
        export function plain() {}
        """)
    assert defined_names("TypeScript", text) == {
        "Port", "Row", "Colour", "Flag", "Base", "plain"}


def test_rust_items_with_any_visibility_are_named():
    text = _source("""\
        fn plain() {}
        pub fn shared() {}
        pub(crate) struct Row;
        async fn awaited() {}
        pub unsafe fn raw() {}
        const fn fixed() {}
        enum Kind {}
        pub trait Port {}
        type Alias = u8;
        const LIMIT: u8 = 1;
        static mut COUNT: u8 = 0;
        mod parse;
        union Bits { a: u8 }
        impl Row {
            fn method(&self) {}
        }
        """)
    assert defined_names("Rust", text) == {
        "plain", "shared", "Row", "awaited", "raw", "fixed", "Kind", "Port", "Alias", "LIMIT",
        "COUNT", "parse", "Bits"}


def test_swift_declarations_with_modifiers_are_named():
    text = _source("""\
        func plain() {}
        public final class Shape {}
        private struct Row {}
        fileprivate enum Kind {}
        open protocol Port {}
        internal actor Worker {}
        typealias Alias = Int
        public private(set) var count = 0
        let limit = 1
            func method() {}
        """)
    assert defined_names("Swift", text) == {
        "plain", "Shape", "Row", "Kind", "Port", "Worker", "Alias", "count", "limit"}


def test_the_names_come_in_the_order_the_source_defines_them():
    text = "def zeta():\n    pass\nALPHA = 1\nclass Middle:\n    pass\ndef zeta():\n    pass\n"
    assert names_in_source_order("Python", text) == ("zeta", "ALPHA", "Middle")


def test_shell_defines_nothing_the_check_judges():
    assert defined_names("Shell", "run() {\n  true\n}\n") == frozenset()


def test_an_unregistered_language_is_refused():
    with pytest.raises(ValueError, match="Cobol"):
        defined_names("Cobol", "")
