"""Swift eligibility and native metrics, using captured Swift 6.4.2/Lizard 1.26.1 data."""
from __future__ import annotations

import csv
from unittest.mock import call, create_autospec

import pytest

from kensai.adapters.code_quality.lizard import Lizard
from kensai.domain.code_quality.effects import Files
from kensai.ports.code_quality import Processes, ProcessResult, Stage, AnalysisError
from kensai.domain.code_quality.model import (
    FunctionMetric, InvalidOutput, Population, SourceFile,
)


PROTOCOL_SOURCE = (
    'protocol P {\n    func requirement()\n    init(value: Int)\n}\n'
)

PROTOCOL_TREE = (
    '(source_file "source000000.swift"\n  (protocol range=[source000000.'
    'swift:1:1 - line:4:1] "P" uncomputed_requirement_signature\n    (fu'
    'nc_decl range=[source000000.swift:2:5 - line:2:22] "requirement()"'
    '\n      (parameter "self" ) thrown_type="<null>"\n      (parameter_l'
    'ist range=[source000000.swift:2:21 - line:2:22]))\n    (constructor'
    '_decl range=[source000000.swift:3:5 - line:3:20] "init(value:)" de'
    'signated\n      (parameter "self" ) thrown_type="<null>"\n      (par'
    'ameter_list range=[source000000.swift:3:9 - line:3:20]\n        (pa'
    'rameter "value" apiName="value")))))'
)

PROTOCOL_CSV = (
    ''
)

EXTENSION_SOURCE = (
    'protocol P {\n    func requirement()\n    init(value: Int)\n}\nextensi'
    'on P {\n    func implementation() {}\n}\n'
)

EXTENSION_TREE = (
    '(source_file "source000000.swift"\n  (protocol range=[source000000.'
    'swift:1:1 - line:4:1] "P" uncomputed_requirement_signature\n    (fu'
    'nc_decl range=[source000000.swift:2:5 - line:2:22] "requirement()"'
    '\n      (parameter "self" ) thrown_type="<null>"\n      (parameter_l'
    'ist range=[source000000.swift:2:21 - line:2:22]))\n    (constructor'
    '_decl range=[source000000.swift:3:5 - line:3:20] "init(value:)" de'
    'signated\n      (parameter "self" ) thrown_type="<null>"\n      (par'
    'ameter_list range=[source000000.swift:3:9 - line:3:20]\n        (pa'
    'rameter "value" apiName="value"))))\n  (extension_decl range=[sourc'
    'e000000.swift:5:1 - line:7:1] unbound "P"\n    (func_decl range=[so'
    'urce000000.swift:6:5 - line:6:28] "implementation()"\n      (parame'
    'ter "self" ) thrown_type="<null>"\n      (parameter_list range=[sou'
    'rce000000.swift:6:24 - line:6:25])\n      (brace_stmt range=[source'
    '000000.swift:6:27 - line:6:28]))))'
)

EXTENSION_CSV = (
    '1,1,6,0,1,"implementation@6-6@source000000.swift","source000000.sw'
    'ift","implementation","implementation",6,6\n'
)

DEFER_SOURCE = (
    'protocol P {\n    func requirement(_ action: () -> Void)\n    init(v'
    'alue: Int)\n}\nextension P {\n    func implementation() {}\n}\nclass Ex'
    'ample {\n    init(value: Int) {}\n    deinit {}\n    func outer() {\n '
    '       defer {\n            func local() {}\n            local()\n   '
    '     }\n        func inner() {}\n        inner()\n    }\n}\n'
)

DEFER_TREE = (
    '(source_file "source000000.swift"\n  (protocol range=[source000000.'
    'swift:1:1 - line:4:1] "P" uncomputed_requirement_signature\n    (fu'
    'nc_decl range=[source000000.swift:2:5 - line:2:42] "requirement(_:'
    ')"\n      (parameter "self" ) thrown_type="<null>"\n      (parameter'
    '_list range=[source000000.swift:2:21 - line:2:42]\n        (paramet'
    'er "action" )))\n    (constructor_decl range=[source000000.swift:3:'
    '5 - line:3:20] "init(value:)" designated\n      (parameter "self" )'
    ' thrown_type="<null>"\n      (parameter_list range=[source000000.sw'
    'ift:3:9 - line:3:20]\n        (parameter "value" apiName="value")))'
    ')\n  (extension_decl range=[source000000.swift:5:1 - line:7:1] unbo'
    'und "P"\n    (func_decl range=[source000000.swift:6:5 - line:6:28] '
    '"implementation()"\n      (parameter "self" ) thrown_type="<null>"\n'
    '      (parameter_list range=[source000000.swift:6:24 - line:6:25])'
    '\n      (brace_stmt range=[source000000.swift:6:27 - line:6:28])))\n'
    '  (class_decl range=[source000000.swift:8:1 - line:19:1] "Example"'
    '\n    (constructor_decl range=[source000000.swift:9:5 - line:9:23] '
    '"init(value:)" designated\n      (parameter "self" ) thrown_type="<'
    'null>"\n      (parameter_list range=[source000000.swift:9:9 - line:'
    '9:20]\n        (parameter "value" apiName="value"))\n      (brace_st'
    'mt range=[source000000.swift:9:22 - line:9:23]))\n    (destructor_d'
    'ecl range=[source000000.swift:10:5 - line:10:13] "deinit"\n      (p'
    'arameter "self" ) thrown_type="<null>"\n      (parameter_list)\n    '
    '  (brace_stmt range=[source000000.swift:10:12 - line:10:13]))\n    '
    '(func_decl range=[source000000.swift:11:5 - line:18:5] "outer()"\n '
    '     (parameter "self" ) thrown_type="<null>"\n      (parameter_lis'
    't range=[source000000.swift:11:15 - line:11:16])\n      (brace_stmt'
    ' range=[source000000.swift:11:18 - line:18:5]\n        (defer_stmt '
    'range=[source000000.swift:12:9 - line:15:9]\n          (func_decl i'
    'mplicit range=[source000000.swift:12:9 - line:15:9] "$defer()" res'
    'ult="()" thrown_type="<null>"\n            (parameter_list)\n       '
    '     (brace_stmt range=[source000000.swift:12:15 - line:15:9]\n    '
    '          (func_decl range=[source000000.swift:13:13 - line:13:27]'
    ' "local()" thrown_type="<null>"\n                (parameter_list ra'
    'nge=[source000000.swift:13:23 - line:13:24])\n                (brac'
    'e_stmt range=[source000000.swift:13:26 - line:13:27]))\n           '
    '   (call_expr type="<null>" isolation_crossing="none"\n            '
    '    (unresolved_decl_ref_expr type="<null>" name="local" function_'
    'ref=unapplied)\n                (argument_list))))\n          (call_'
    'expr implicit type="<null>" isolation_crossing="none"\n            '
    '(declref_expr implicit type="<null>" decl="source000000.(file).Exa'
    'mple.outer().$defer()@source000000.swift:12:9" direct_to_storage f'
    'unction_ref=unapplied)\n            (argument_list implicit)))\n    '
    '    (func_decl range=[source000000.swift:16:9 - line:16:23] "inner'
    '()" thrown_type="<null>"\n          (parameter_list range=[source00'
    '0000.swift:16:19 - line:16:20])\n          (brace_stmt range=[sourc'
    'e000000.swift:16:22 - line:16:23]))\n        (call_expr type="<null'
    '>" isolation_crossing="none"\n          (unresolved_decl_ref_expr t'
    'ype="<null>" name="inner" function_ref=unapplied)\n          (argum'
    'ent_list))))))'
)

DEFER_CSV = (
    '1,1,6,0,1,"implementation@6-6@source000000.swift","source000000.sw'
    'ift","implementation","implementation",6,6\n1,1,8,1,1,"init@9-9@sou'
    'rce000000.swift","source000000.swift","init","init value : Int",9,'
    '9\n1,1,2,0,1,"deinit@10-10@source000000.swift","source000000.swift"'
    ',"deinit","deinit",10,10\n1,1,6,0,1,"local@13-13@source000000.swift'
    '","source000000.swift","local","local",13,13\n1,1,6,0,1,"inner@16-1'
    '6@source000000.swift","source000000.swift","inner","inner",16,16\n8'
    ',1,17,0,8,"outer@11-18@source000000.swift","source000000.swift","o'
    'uter","outer",11,18\n'
)

NESTED_SOURCE = (
    'func outer(_ x: Int) -> Int {\n    func inner(_ y: Int) -> Int {\n  '
    '      if y > 0 { return y }\n        return 0\n    }\n    return inne'
    'r(x)\n}\n'
)

NESTED_TREE = (
    '(source_file "source000000.swift"\n  (func_decl range=[source000000'
    '.swift:1:1 - line:7:1] "outer(_:)"\n    (result=type_unqualified_id'
    'ent id="Int" unbound) thrown_type="<null>"\n    (parameter_list ran'
    'ge=[source000000.swift:1:11 - line:1:20]\n      (parameter "x" ))\n '
    '   (brace_stmt range=[source000000.swift:1:29 - line:7:1]\n      (f'
    'unc_decl range=[source000000.swift:2:5 - line:5:5] "inner(_:)"\n   '
    '     (result=type_unqualified_ident id="Int" unbound) thrown_type='
    '"<null>"\n        (parameter_list range=[source000000.swift:2:15 - '
    'line:2:24]\n          (parameter "y" ))\n        (brace_stmt range=['
    'source000000.swift:2:33 - line:5:5]\n          (if_stmt range=[sour'
    'ce000000.swift:3:9 - line:3:29]\n            (conditions=array\n    '
    '          (sequence_expr type="<null>"\n                (unresolved'
    '_decl_ref_expr type="<null>" name="y" function_ref=unapplied)\n    '
    '            (unresolved_decl_ref_expr type="<null>" name=">" funct'
    'ion_ref=unapplied)\n                (integer_literal_expr type="<nu'
    'll>" value="0" builtin_initializer="**NULL**" initializer="**NULL*'
    '*")))\n            (brace_stmt range=[source000000.swift:3:18 - lin'
    'e:3:29]\n              (return_stmt range=[source000000.swift:3:20 '
    '- line:3:27]\n                (unresolved_decl_ref_expr type="<null'
    '>" name="y" function_ref=unapplied))))\n          (return_stmt rang'
    'e=[source000000.swift:4:9 - line:4:16]\n            (integer_litera'
    'l_expr type="<null>" value="0" builtin_initializer="**NULL**" init'
    'ializer="**NULL**"))))\n      (return_stmt range=[source000000.swif'
    't:6:5 - line:6:19]\n        (call_expr type="<null>" isolation_cros'
    'sing="none"\n          (unresolved_decl_ref_expr type="<null>" name'
    '="inner" function_ref=unapplied)\n          (argument_list\n        '
    '    (argument\n              (unresolved_decl_ref_expr type="<null>'
    '" name="x" function_ref=unapplied))))))))'
)

NESTED_CSV = (
    '4,2,22,1,4,"inner@2-5@source000000.swift","source000000.swift","in'
    'ner","inner _ y : Int",2,5\n4,1,18,1,7,"outer@1-7@source000000.swif'
    't","source000000.swift","outer","outer _ x : Int",1,7\n'
)

ASYNC_SOURCE = (
    'func outer(_ values: [Int]) async -> [Int] {\n    return values.map'
    ' { value in\n        if value > 0 { return value }\n        return 0'
    '\n    }\n}\n'
)

ASYNC_TREE = (
    '(source_file "source000000.swift"\n  (func_decl range=[source000000'
    '.swift:1:1 - line:6:1] "outer(_:)"\n    (result=type_array\n      (t'
    'ype_unqualified_ident id="Int" unbound)) thrown_type="<null>"\n    '
    '(parameter_list range=[source000000.swift:1:11 - line:1:27]\n      '
    '(parameter "values" ))\n    (brace_stmt range=[source000000.swift:1'
    ':44 - line:6:1]\n      (return_stmt range=[source000000.swift:2:5 -'
    ' line:5:5]\n        (call_expr type="<null>" isolation_crossing="no'
    'ne"\n          (unresolved_dot_expr type="<null>" field="map" funct'
    'ion_ref=unapplied\n            (unresolved_decl_ref_expr type="<nul'
    'l>" name="values" function_ref=unapplied))\n          (argument_lis'
    't\n            (argument\n              (closure_expr type="<null>" '
    'discriminator=65535 unspecified_isolation\n                (paramet'
    'er_list range=[source000000.swift:2:25 - line:2:25]\n              '
    '    (parameter "value" ))\n                (brace_stmt range=[sourc'
    'e000000.swift:2:23 - line:5:5]\n                  (if_stmt range=[s'
    'ource000000.swift:3:9 - line:3:37]\n                    (conditions'
    '=array\n                      (sequence_expr type="<null>"\n        '
    '                (unresolved_decl_ref_expr type="<null>" name="valu'
    'e" function_ref=unapplied)\n                        (unresolved_dec'
    'l_ref_expr type="<null>" name=">" function_ref=unapplied)\n        '
    '                (integer_literal_expr type="<null>" value="0" buil'
    'tin_initializer="**NULL**" initializer="**NULL**")))\n             '
    '       (brace_stmt range=[source000000.swift:3:22 - line:3:37]\n   '
    '                   (return_stmt range=[source000000.swift:3:24 - l'
    'ine:3:31]\n                        (unresolved_decl_ref_expr type="'
    '<null>" name="value" function_ref=unapplied))))\n                  '
    '(return_stmt range=[source000000.swift:4:9 - line:4:16]\n          '
    '          (integer_literal_expr type="<null>" value="0" builtin_in'
    'itializer="**NULL**" initializer="**NULL**")))))))))))'
)

ASYNC_CSV = (
    '6,2,35,1,6,"outer@1-6@source000000.swift","source000000.swift","ou'
    'ter","outer _ values : [ Int ]",1,6\n'
)

EMPTY_SOURCE = (
    '// func fake() {}\nlet text = "func string() {}"\n'
)

EMPTY_TREE = (
    '(source_file "source000000.swift"\n  (top_level_code_decl range=[so'
    'urce000000.swift:2:1 - line:2:12]\n    (brace_stmt implicit range=['
    'source000000.swift:2:1 - line:2:12]\n      (pattern_binding_decl ra'
    'nge=[source000000.swift:2:1 - line:2:12]\n        (pattern_entry\n  '
    '        (pattern_named "text")\n          (original_init=string_lit'
    'eral_expr type="<null>" encoding=utf8 value="func string() {}" bui'
    'ltin_initializer="**NULL**" initializer="**NULL**")\n          (pro'
    'cessed_init=string_literal_expr type="<null>" encoding=utf8 value='
    '"func string() {}" builtin_initializer="**NULL**" initializer="**N'
    'ULL**")))))\n  (var_decl range=[source000000.swift:2:5 - line:2:5] '
    '"text" let top_level_global))'
)

EMPTY_CSV = (
    ''
)

BROKEN_SOURCE = (
    'func broken( {\n'
)

BROKEN_TREE = (
    '(source_file "source000000.swift"\n  (func_decl range=[source000000'
    '.swift:1:1 - line:1:14] "broken()" thrown_type="<null>"\n    (param'
    'eter_list range=[source000000.swift:1:12 - line:1:14])))'
)

BROKEN_CSV = (
    ''
)

QUOTED_SOURCE = (
    'func implicit(_ action: () -> (() -> Void)) {}\n'
)

QUOTED_TREE = (
    '(source_file "source000000.swift"\n  (func_decl range=[source000000'
    '.swift:1:1 - line:1:46] "implicit(_:)" thrown_type="<null>"\n    (p'
    'arameter_list range=[source000000.swift:1:14 - line:1:43]\n      (p'
    'arameter "action" ))\n    (brace_stmt range=[source000000.swift:1:4'
    '5 - line:1:46])))'
)

QUOTED_CSV = (
    '1,1,18,1,1,"implicit@1-1@source000000.swift","source000000.swift",'
    '"implicit","implicit _ action : -> -> Void",1,1\n'
)


def analyzer(tree, csv_output="", *, parser_error=None):
    process = create_autospec(Processes, instance=True, spec_set=True)
    files = create_autospec(Files, instance=True, spec_set=True)
    files.stage.return_value = Stage("/stage", (("source000000.swift", "a.swift"),))
    process.run.side_effect = [ProcessResult(0, "1.26.1", ""),
        ProcessResult(0, "Apple Swift version 6.4.2 (build)", ""),
        ProcessResult(1 if parser_error else 0, tree, parser_error or ""),
        ProcessResult(0, csv_output, "")]
    subject = Lizard(process=process, files=files, command=("lizard",), version="1.26.1",
                     parser=("swiftc",), parser_version="6.4.2")
    return subject, process, files


def source(content):
    return SourceFile("a.swift", "Swift", Population.PRODUCTION, content.encode())


def metrics(rows):
    return [(row.name, row.start, row.end, row.size, row.cyclomatic) for row in rows]


def test_real_functions_cover_all_five_languages_and_extensions():
    subject, _, _ = analyzer(NESTED_TREE, NESTED_CSV)
    assert metrics(subject.analyze((source(NESTED_SOURCE),))) == [
        ("outer", 1, 7, 4, 1), ("inner", 2, 5, 4, 2)]


def test_no_functions_is_a_measured_empty_collection():
    subject, _, _ = analyzer(EMPTY_TREE, EMPTY_CSV)
    assert subject.analyze((source(EMPTY_SOURCE),)) == ()


def test_real_parse_errors_fail_before_lizard():
    subject, process, _ = analyzer(BROKEN_TREE, parser_error="expected parameter name")
    with pytest.raises(AnalysisError, match="Swift parser failed"):
        subject.analyze((source(BROKEN_SOURCE),))
    assert process.run.call_args_list == [
        call(("lizard", "--version"), "/stage"),
        call(("swiftc", "--version"), "/stage"),
        call(("swiftc", "-frontend", "-dump-parse", "source000000.swift"), "/stage")]


def test_async_closure_branches_follow_lizards_native_definition():
    subject, _, _ = analyzer(ASYNC_TREE, ASYNC_CSV)
    assert metrics(subject.analyze((source(ASYNC_SOURCE),))) == [("outer", 1, 6, 6, 2)]


def test_protocol_requirements_need_no_function_rows():
    subject, _, _ = analyzer(PROTOCOL_TREE, PROTOCOL_CSV)
    assert subject.analyze((source(PROTOCOL_SOURCE),)) == ()


def test_extension_implementation_beside_requirements_is_measured():
    subject, _, _ = analyzer(EXTENSION_TREE, EXTENSION_CSV)
    assert metrics(subject.analyze((source(EXTENSION_SOURCE),))) == [
        ("implementation", 6, 6, 1, 1)]


def test_explicit_declarations_inside_defer_remain_eligible():
    subject, _, _ = analyzer(DEFER_TREE, DEFER_CSV)
    assert metrics(subject.analyze((source(DEFER_SOURCE),))) == [
        ("implementation", 6, 6, 1, 1), ("init", 9, 9, 1, 1),
        ("deinit", 10, 10, 1, 1), ("outer", 11, 18, 8, 1),
        ("local", 13, 13, 1, 1), ("inner", 16, 16, 1, 1)]


@pytest.mark.parametrize("container", ["parameter_list", "closure_expr", "func_decl"])
def test_body_ownership_is_immediate(container):
    tree = (
        '(source_file "x"\n'
        '  (func_decl range=[x:1:1 - line:1:9] "requirement()"\n'
        f'    ({container}\n'
        '      (brace_stmt)))\n'
        '  (func_decl range=[x:2:1 - line:2:11] "f()"\n'
        '    (brace_stmt)))'
    )
    subject, _, _ = analyzer(tree, _row("f", 1, 1, 2, 2, "source000000.swift"))
    assert metrics(subject.analyze((source("func f() {}"),))) == [("f", 2, 2, 1, 1)]


@pytest.mark.parametrize("nested", [False, True])
def test_excluded_nodes_do_not_prune_explicit_descendants(nested):
    tree = (
        '(source_file "x"\n'
        '  (func_decl implicit range=[x:1:1 - line:4:1] "$defer()"\n'
        '    (brace_stmt\n'
        '      (closure_expr\n'
    )
    if nested:
        tree += ('        (func_decl range=[x:3:1 - line:3:11] "f()"\n'
                 '          (brace_stmt))')
    subject, _, _ = analyzer(tree + '))))',
        _row("f", 1, 1, 3, 3, "source000000.swift") if nested else "")
    assert metrics(subject.analyze((source(""),))) == ([("f", 3, 3, 1, 1)] if nested else [])


def test_quoted_names_and_signatures_are_tree_data():
    subject, _, _ = analyzer(QUOTED_TREE, QUOTED_CSV)
    assert metrics(subject.analyze((source(QUOTED_SOURCE),))) == [("implicit", 1, 1, 1, 1)]
    tree = ('(source_file "x"\n'
            '  (func_decl range=[x:1:1 - line:1:9] "implicit(() -> ())"\n'
            '    (parameter_list "implicit (brace_stmt)")\n'
            '    (brace_stmt)))')
    subject, _, _ = analyzer(tree, _row("implicit", 1, 1, 1, 1, "source000000.swift"))
    assert metrics(subject.analyze((source(QUOTED_SOURCE),))) == [("implicit", 1, 1, 1, 1)]


@pytest.mark.parametrize("mutation", ["missing", "duplicate", "nested-missing"])
def test_missing_or_duplicated_eligible_rows_fail(mutation):
    lines = DEFER_CSV.splitlines(keepends=True)
    if mutation == "missing":
        lines.pop(0)
    elif mutation == "duplicate":
        lines.append(lines[0])
    else:
        retained = [line for line in lines if next(csv.reader([line]))[7] != "local"]
        assert len(retained) == len(lines) - 1
        lines = retained
    subject, _, _ = analyzer(DEFER_TREE, "".join(lines))
    with pytest.raises(AnalysisError, match="omitted or duplicated"):
        subject.analyze((source(DEFER_SOURCE),))


@pytest.mark.parametrize("count", [1, 2, 3])
def test_shared_normalized_keys_preserve_declared_multiplicity(count):
    tree = ('(source_file "x"\n'
            '  (func_decl range=[x:1:1 - line:1:9] "f(a:)"\n'
            '    (brace_stmt))\n'
            '  (func_decl range=[x:1:12 - line:1:24] "f(b:)"\n'
            '    (brace_stmt)))')
    subject, _, _ = analyzer(tree, _row("f", 1, 1, 1, 1, "source000000.swift") * count)
    if count == 2:
        assert len(subject.analyze((source(""),))) == 2
    else:
        with pytest.raises(AnalysisError, match="omitted or duplicated"):
            subject.analyze((source(""),))


@pytest.mark.parametrize("output", ["bad\n", "1,1,0,0,0,,other.swift,f,f,1,1\n"])
def test_malformed_csv_fails_analysis(output):
    subject, _, _ = analyzer(QUOTED_TREE, output)
    with pytest.raises(AnalysisError, match="malformed function row"):
        subject.analyze((source(QUOTED_SOURCE),))


@pytest.mark.parametrize("index", [0, 1, 9, 10])
def test_non_integer_metrics_fail_analysis(index):
    fields = _row("implicit", 1, 1, 1, 1, "source000000.swift").strip().split(",")
    fields[index] = "bad"
    subject, _, _ = analyzer(QUOTED_TREE, ",".join(fields) + "\n")
    with pytest.raises(AnalysisError, match="invalid literal"):
        subject.analyze((source(QUOTED_SOURCE),))


def test_no_sources_has_no_effects():
    subject, process, files = analyzer("")
    assert subject.analyze(()) == ()
    assert process.mock_calls == []
    assert files.mock_calls == []


@pytest.mark.parametrize("tree,output,fails", [
    (QUOTED_TREE, QUOTED_CSV, False), (PROTOCOL_TREE, "", False),
    (QUOTED_TREE, "", True), (QUOTED_TREE, "bad", True),
])
def test_stage_is_released_on_success_and_failure(tree, output, fails):
    subject, _, files = analyzer(tree, output)
    if fails:
        with pytest.raises(AnalysisError):
            subject.analyze((source(""),))
    else:
        subject.analyze((source(""),))
    assert files.mock_calls == [call.stage((source(""),)), call.release(files.stage.return_value)]


def test_parse_errors_and_omitted_functions_fail():
    process = create_autospec(Processes, instance=True, spec_set=True)
    files = create_autospec(Files, instance=True, spec_set=True)
    files.stage.return_value = Stage("/stage", (("source000000.swift", "a.swift"),))
    process.run.side_effect = [ProcessResult(0, "1.26.1", ""),
        ProcessResult(0, "Apple Swift version 6.4.2 (build)", ""),
        ProcessResult(0, (
            "(source_file \"source000000.swift\"\n"
            " (func_decl range=[source000000.swift:1:1 - line:2:1] \"f()\"\n"
            "  (brace_stmt)))"
        ), ""),
        ProcessResult(0, "", "")]
    with pytest.raises(AnalysisError, match="omitted"):
        Lizard(process=process, files=files, command=("lizard",), version="1.26.1",
               parser=("swiftc",), parser_version="6.4.2").analyze((SourceFile(
                   "a.swift", "Swift", Population.PRODUCTION, b"func f() {}\n"),))


@pytest.mark.parametrize("missing_parser", [False, True])
def test_collectors_not_installed_are_not_measured(missing_parser):
    from kensai.ports.code_quality import ToolNotInstalled
    process = create_autospec(Processes, instance=True, spec_set=True)
    files = create_autospec(Files, instance=True, spec_set=True)
    files.stage.return_value = Stage("/stage", (("source000000.swift", "a.swift"),))
    missing = ProcessResult(None, "", "absent", not_installed=True)
    process.run.side_effect = ([ProcessResult(0, "1.26.1", ""), missing]
                               if missing_parser else [missing])
    with pytest.raises(ToolNotInstalled):
        Lizard(process=process, files=files, command=("lizard",), version="1.26.1",
               parser=("swiftc",), parser_version="6.4.2").analyze((SourceFile(
                   "a.swift", "Swift", Population.PRODUCTION, b"func f() {}\n"),))


def _row(name, size, ccn, start, end, filename):
    return f"{size},{ccn},0,0,0,,{filename},{name},{name},{start},{end}\n"


@pytest.mark.parametrize("bad_row,defect", [
    (_row("f", 0, 1, 1, 3, "source000000.swift"), "size"),
    (_row("f", 3, 0, 1, 3, "source000000.swift"), "cyclomatic"),
    (_row("f", 3, 1, 0, 3, "source000000.swift"), "location"),
    (_row("f", 3, 1, 5, 3, "source000000.swift"), "location"),
    (_row("phantom", 3, 1, 1, 3, "source000000.swift"), "phantom"),
    (_row("f", 3, 1, 2, 3, "source000000.swift"), "line 2"),
], ids=["size-below-1", "ccn-below-1", "start-below-1", "end-before-start",
        "undeclared-name", "undeclared-line"])
def test_rejected_function_rows_mark_their_file_not_run_failure(bad_row, defect):
    process = create_autospec(Processes, instance=True, spec_set=True)
    files = create_autospec(Files, instance=True, spec_set=True)
    files.stage.return_value = Stage("/stage", (("source000000.swift", "src/bad.swift"),
                                                ("source000001.swift", "src/good.swift")))
    tree = ProcessResult(0, (
        '(source_file "x"\n (func_decl range=[x:1:1 - line:3:1] "f()"\n  (brace_stmt)))'), "")
    process.run.side_effect = [ProcessResult(0, "1.26.1", ""),
        ProcessResult(0, "Apple Swift version 6.4.2 (build)", ""),
        tree, ProcessResult(0, bad_row, ""),
        tree, ProcessResult(0, _row("f", 3, 1, 1, 3, "source000001.swift"), "")]
    sources = tuple(SourceFile(path, "Swift", Population.PRODUCTION, b"func f() {}\n")
                    for path in ("src/bad.swift", "src/good.swift"))
    result = Lizard(process=process, files=files, command=("lizard",), version="1.26.1",
                    parser=("swiftc",), parser_version="6.4.2").analyze(sources)
    invalid = [row for row in result if isinstance(row, InvalidOutput)]
    assert [(row.tool, row.version, row.path, row.measure, row.level) for row in invalid] == [
        ("Lizard", "1.26.1", "src/bad.swift", "functions", "info")]
    assert defect in invalid[0].defect
    assert [(row.path, row.name) for row in result if isinstance(row, FunctionMetric)] == [
        ("src/good.swift", "f")]


@pytest.mark.parametrize("tree,name,start", [
    (PROTOCOL_TREE, "requirement", 2), (DEFER_TREE, "$defer", 12),
])
def test_ineligible_row_is_invalid_for_only_its_file(tree, name, start):
    subject, process, files = analyzer(tree)
    files.stage.return_value = Stage("/stage", (("source000000.swift", "src/bad.swift"),
                                                ("source000001.swift", "src/good.swift")))
    process.run.side_effect = [ProcessResult(0, "1.26.1", ""),
        ProcessResult(0, "Apple Swift version 6.4.2", ""), ProcessResult(0, tree, ""),
        ProcessResult(0, _row(name, 1, 1, start, start, "source000000.swift"), ""),
        ProcessResult(0, QUOTED_TREE, ""),
        ProcessResult(0, QUOTED_CSV.replace("source000000", "source000001"), "")]
    sources = tuple(SourceFile(path, "Swift", Population.PRODUCTION, b"ignored by mocks")
                    for path in ("src/bad.swift", "src/good.swift"))
    result = subject.analyze(sources)
    invalid = [row for row in result if isinstance(row, InvalidOutput)]
    assert len(invalid) == 1
    assert invalid[0].path == "src/bad.swift"
    assert "not declared" in invalid[0].defect
    assert [(row.path, row.name) for row in result if isinstance(row, FunctionMetric)] == [
        ("src/good.swift", "implicit")]
