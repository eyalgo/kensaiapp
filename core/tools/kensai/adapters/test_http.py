"""Tests of the `Http` port and of its real adapter, `UrllibHttp`.

The port is read off its classes: its shape is inspected, its one method is called to show it
raises, and its source is parsed to show it names no `http` or `urllib` module. The adapter is built
over the checked mock of `urllib.request.OpenerDirector`, so no test here opens a connection,
starts a process or reads a file.

The import and name checks parse source with `ast`, so a statement inside a body or under an `if`
is found, and they run over the real modules and over planted source strings that are never
written to disk.
"""

from __future__ import annotations

import abc
import ast
import dataclasses
import http.client
import inspect
import io
import typing
import urllib.error
import urllib.request
from collections.abc import Mapping
from types import ModuleType
from unittest.mock import call, create_autospec

import pytest

from kensai.adapters import http as http_adapter
from kensai.adapters.http import UrllibHttp
from kensai.ports import http as http_port
from kensai.ports.http import Http, NoResponse, Request, Response

POSITIONAL = inspect.Parameter.POSITIONAL_OR_KEYWORD
KEYWORD_ONLY = inspect.Parameter.KEYWORD_ONLY
PORT_PACKAGE = "kensai.ports"
ADAPTER_PACKAGE = "kensai.adapters"
GET_X = Request(method="GET", url="http://h/x", headers={"Accept": "a/b"}, body=None, timeout=2.0)

ALLOWED_ADAPTER_IMPORTS = frozenset(
    {
        "__future__",
        "contextlib",
        "http.client",
        "urllib.error",
        "urllib.request",
        "kensai.ports.http",
    }
)
CALLED_FROM_URLLIB_REQUEST = frozenset({"Request"})
NAMED_FROM_URLLIB_REQUEST = frozenset({"Request", "OpenerDirector"})


def _public_classes_defined_in(module: ModuleType) -> set[str]:
    return {
        name
        for name, member in inspect.getmembers(module, inspect.isclass)
        if not name.startswith("_") and member.__module__ == module.__name__
    }


def _imported_modules(tree: ast.AST, package: str) -> set[str]:
    """The dotted modules every import statement in `tree` names, wherever the statement stands.

    A relative `from` is resolved against `package`, the package the source lives in.
    """
    modules: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            modules.update(alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom):
            if node.level == 0:
                modules.add(node.module or "")
            else:
                parts = package.split(".")
                base = parts[: len(parts) - (node.level - 1)]
                modules.add(".".join([*base, *([node.module] if node.module else [])]))
    return modules


def _bindings(tree: ast.AST, package: str) -> dict[str, str]:
    """What each name an import statement binds stands for, as a dotted path.

    `import a.b as c` binds `c` to `a.b`; `import a.b` binds `a` to `a`; `from m import n as k`
    binds `k` to `m.n`.
    """
    bindings: dict[str, str] = {}
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                if alias.asname:
                    bindings[alias.asname] = alias.name
                else:
                    bindings[alias.name.split(".")[0]] = alias.name.split(".")[0]
        elif isinstance(node, ast.ImportFrom):
            (module,) = _imported_modules(ast.Module(body=[node], type_ignores=[]), package)
            for alias in node.names:
                bindings[alias.asname or alias.name] = f"{module}.{alias.name}"
    return bindings


def _resolved(node: ast.expr, bindings: Mapping[str, str]) -> str | None:
    """The dotted path an attribute chain or a name stands for, through the import bindings."""
    parts: list[str] = []
    while isinstance(node, ast.Attribute):
        parts.append(node.attr)
        node = node.value
    if not isinstance(node, ast.Name):
        return None
    parts.append(bindings.get(node.id, node.id))
    return ".".join(reversed(parts))


def _names_reached_in(source: str, module: str, package: str) -> set[str]:
    """The names of `module` the source reaches, as `<module>.<name>` or by `from … import`."""
    tree = ast.parse(source)
    bindings = _bindings(tree, package)
    prefix = module + "."
    reached: set[str] = set()
    for node in ast.walk(tree):
        dotted = _resolved(node, bindings) if isinstance(node, ast.Attribute) else None
        if isinstance(node, ast.ImportFrom):
            (named_module,) = _imported_modules(ast.Module(body=[node], type_ignores=[]), package)
            if named_module == module:
                reached.update(alias.name for alias in node.names)
        elif dotted is not None and dotted.startswith(prefix) and "." not in dotted[len(prefix) :]:
            reached.add(dotted[len(prefix) :])
    return reached


def _names_called_in(source: str, module: str, package: str) -> set[str]:
    """The names of `module` the source calls, however the name was reached."""
    tree = ast.parse(source)
    bindings = _bindings(tree, package)
    prefix = module + "."
    called: set[str] = set()
    for node in ast.walk(tree):
        if not isinstance(node, ast.Call):
            continue
        dotted = _resolved(node.func, bindings)
        if dotted is not None and dotted.startswith(prefix) and "." not in dotted[len(prefix) :]:
            called.add(dotted[len(prefix) :])
    return called


def _http_or_urllib_imports(source: str, package: str) -> list[str]:
    modules = _imported_modules(ast.parse(source), package)
    return sorted(m for m in modules if m.split(".")[0] in {"http", "urllib"})


def _is_an_http_exception(name: str) -> bool:
    member = getattr(http.client, name, None)
    return inspect.isclass(member) and issubclass(member, http.client.HTTPException)


def _closed_set_findings(source: str, package: str) -> list[str]:
    """Every way the source steps outside what an adapter sending through a handed opener may use.

    The three sets are closed: the modules an import names, the names called from
    `urllib.request`, and the names taken from `http.client`, each judged by what the real
    standard library holds rather than by a list of what is forbidden.
    """
    imported = _imported_modules(ast.parse(source), package)
    findings = [
        f"imports {module}" for module in sorted(imported - ALLOWED_ADAPTER_IMPORTS)
    ]
    findings += [
        f"calls urllib.request.{name}"
        for name in sorted(
            _names_called_in(source, "urllib.request", package) - CALLED_FROM_URLLIB_REQUEST
        )
    ]
    findings += [
        f"names urllib.request.{name}"
        for name in sorted(
            _names_reached_in(source, "urllib.request", package) - NAMED_FROM_URLLIB_REQUEST
        )
    ]
    findings += [
        f"names http.client.{name}"
        for name in sorted(_names_reached_in(source, "http.client", package))
        if not _is_an_http_exception(name)
    ]
    return findings


def _opener_double() -> typing.Any:
    return create_autospec(urllib.request.OpenerDirector, spec_set=True, instance=True)


def _reply_double(status: int, body: bytes) -> typing.Any:
    """The checked mock of what `open` returns for an `http:` URL.

    Not `spec_set`: `HTTPResponse` sets `status` in its `__init__`, so the class carries none and
    a `spec_set` mock refuses both setting and reading it. The spec alone still refuses a misspelt
    method and a wrong argument.
    """
    reply = create_autospec(http.client.HTTPResponse, instance=True)
    reply.status = status
    reply.read.return_value = body
    return reply


def _opener_answering(reply: typing.Any) -> typing.Any:
    opener = _opener_double()
    opener.open.return_value = reply
    return opener


def test_port_module_public_classes_are_exactly_the_four() -> None:
    assert _public_classes_defined_in(http_port) == {"Http", "NoResponse", "Request", "Response"}


def test_http_is_a_plain_class() -> None:
    assert type(Http) is type
    assert not issubclass(Http, typing.Protocol)
    assert not issubclass(Http, abc.ABC)
    assert issubclass(NoResponse, Exception)


def test_http_has_exactly_one_public_method_send() -> None:
    public_functions = {
        name for name, _ in inspect.getmembers(Http, inspect.isfunction) if not name.startswith("_")
    }

    assert public_functions == {"send"}


def test_http_send_raises_not_implemented() -> None:
    with pytest.raises(NotImplementedError):
        Http().send(GET_X)


def test_port_source_imports_no_http_or_urllib_module() -> None:
    source = inspect.getsource(http_port)

    assert _http_or_urllib_imports(source, PORT_PACKAGE) == []


@pytest.mark.parametrize(
    "source",
    [
        pytest.param("def f():\n    import urllib.parse\n", id="import-in-a-function-body"),
        pytest.param("from http import HTTPStatus\n", id="from-import-at-module-level"),
        pytest.param("if True:\n    import http.client\n", id="import-under-an-if"),
    ],
)
def test_port_import_predicate_reports_each_planted_source(source: str) -> None:
    assert _http_or_urllib_imports(source, PORT_PACKAGE) != []


def test_port_import_predicate_reports_nothing_for_a_dataclasses_import() -> None:
    assert _http_or_urllib_imports("from dataclasses import dataclass\n", PORT_PACKAGE) == []


def test_request_and_response_fields_in_order_with_types() -> None:
    request_fields = [field.name for field in dataclasses.fields(Request)]
    response_fields = [field.name for field in dataclasses.fields(Response)]

    assert request_fields == ["method", "url", "headers", "body", "timeout"]
    assert list(inspect.get_annotations(Request, eval_str=True).items()) == [
        ("method", str),
        ("url", str),
        ("headers", Mapping[str, str]),
        ("body", bytes | None),
        ("timeout", float),
    ]
    assert response_fields == ["status", "body"]
    assert list(inspect.get_annotations(Response, eval_str=True).items()) == [
        ("status", int),
        ("body", bytes),
    ]


_REQUEST_FIELDS: dict[str, typing.Any] = {
    "method": "GET",
    "url": "http://h/x",
    "headers": {},
    "body": None,
    "timeout": 2.0,
}
_RESPONSE_FIELDS: dict[str, typing.Any] = {"status": 200, "body": b""}


_ONE_FIELD_LEFT_OUT = [
    pytest.param(Request, _REQUEST_FIELDS, name, id=f"request-no-{name}")
    for name in _REQUEST_FIELDS
] + [
    pytest.param(Response, _RESPONSE_FIELDS, name, id=f"response-no-{name}")
    for name in _RESPONSE_FIELDS
]


@pytest.mark.parametrize(("value_class", "fields", "left_out"), _ONE_FIELD_LEFT_OUT)
def test_building_a_value_with_a_field_missing_raises_type_error(
    value_class: type, fields: dict[str, typing.Any], left_out: str
) -> None:
    given = {name: value for name, value in fields.items() if name != left_out}

    with pytest.raises(TypeError):
        value_class(**given)


def test_assigning_a_field_raises_attribute_error() -> None:
    request = Request(**_REQUEST_FIELDS)
    response = Response(**_RESPONSE_FIELDS)

    with pytest.raises(AttributeError):
        request.url = "y"  # type: ignore[misc]
    with pytest.raises(AttributeError):
        response.status = 1  # type: ignore[misc]


def test_equal_fields_compare_equal() -> None:
    assert Request(**_REQUEST_FIELDS) == Request(**_REQUEST_FIELDS)
    assert Response(**_RESPONSE_FIELDS) == Response(**_RESPONSE_FIELDS)


def test_send_parameters_on_the_port() -> None:
    parameters = [(p.name, p.kind) for p in inspect.signature(Http.send).parameters.values()]

    assert parameters == [("self", POSITIONAL), ("request", POSITIONAL)]
    assert inspect.get_annotations(Http.send, eval_str=True) == {
        "request": Request,
        "return": Response,
    }


def test_port_checked_mock_receives_the_one_call() -> None:
    double = create_autospec(Http, spec_set=True, instance=True)

    double.send(GET_X)

    assert double.mock_calls == [call.send(GET_X)]


@pytest.mark.parametrize("subject", [Http, UrllibHttp])
def test_send_parameters_on_the_adapter(subject: type) -> None:
    parameters = [(p.name, p.kind) for p in inspect.signature(subject.send).parameters.values()]

    assert parameters == [("self", POSITIONAL), ("request", POSITIONAL)]
    assert inspect.get_annotations(subject.send, eval_str=True) == {
        "request": Request,
        "return": Response,
    }


def test_adapter_module_has_one_public_class_subclassing_http() -> None:
    constructor = inspect.signature(UrllibHttp.__init__)
    parameters = list(constructor.parameters.values())[1:]

    assert _public_classes_defined_in(http_adapter) == {"UrllibHttp"}
    assert issubclass(UrllibHttp, Http)
    assert [p.name for p in parameters] == ["opener"]
    assert all(p.kind is KEYWORD_ONLY for p in parameters)
    assert all(p.default is inspect.Parameter.empty for p in parameters)
    assert (
        inspect.get_annotations(UrllibHttp.__init__, eval_str=True)["opener"]
        is urllib.request.OpenerDirector
    )


def test_adapter_refuses_a_missing_or_positional_opener() -> None:
    with pytest.raises(TypeError):
        UrllibHttp()  # type: ignore[call-arg]
    with pytest.raises(TypeError):
        UrllibHttp(_opener_double())  # type: ignore[misc]


def test_adapter_source_meets_the_closed_sets() -> None:
    source = inspect.getsource(http_adapter)

    assert _closed_set_findings(source, ADAPTER_PACKAGE) == []


_PLANTED_BREAKS = [
    pytest.param(
        "import urllib.request\n\ndef f(u):\n    urllib.request.urlopen(u)\n", id="urlopen"
    ),
    pytest.param(
        "from urllib.request import build_opener\n\ndef f():\n    build_opener()\n",
        id="build_opener-by-name",
    ),
    pytest.param("def send():\n    import os\n", id="os-imported-in-a-body"),
    pytest.param(
        "import urllib.request\n\n"
        "def f():\n"
        "    director = urllib.request.OpenerDirector()\n"
        "    director.add_handler(urllib.request.HTTPHandler())\n",
        id="opener-built-with-a-handler",
    ),
    pytest.param(
        'import http.client\n\ndef f():\n    http.client.HTTPConnection("h")\n',
        id="http-connection",
    ),
    pytest.param(
        'from http.client import HTTPSConnection\n\ndef f():\n    HTTPSConnection("h")\n',
        id="https-connection-by-name",
    ),
    pytest.param("import ssl\n", id="ssl-imported"),
    pytest.param(
        'import urllib.request\n\ndef f():\n    urllib.request.proxy_bypass("h")\n',
        id="proxy_bypass",
    ),
    pytest.param(
        "from urllib.request import getproxies_environment\n\n"
        "def f():\n"
        "    getproxies_environment()\n",
        id="getproxies_environment-by-name",
    ),
    pytest.param(
        "import urllib.request as ur\n\ndef f(u):\n    ur.urlopen(u)\n",
        id="urlopen-through-an-alias",
    ),
]

_PLANTED_MEETING_THE_RULE = """\
import http.client
import urllib.error
import urllib.request


def f(opener: urllib.request.OpenerDirector, u):
    try:
        urllib.request.Request(u)
    except (http.client.HTTPException, urllib.error.HTTPError):
        pass
"""


@pytest.mark.parametrize("source", _PLANTED_BREAKS)
def test_closed_set_checks_report_each_planted_source(source: str) -> None:
    assert _closed_set_findings(source, ADAPTER_PACKAGE) != []


def test_closed_set_checks_report_nothing_for_the_names_the_adapter_may_use() -> None:
    assert _closed_set_findings(_PLANTED_MEETING_THE_RULE, ADAPTER_PACKAGE) == []


def test_send_makes_one_open_call_with_the_timeout() -> None:
    opener = _opener_answering(_reply_double(200, b"ok"))

    UrllibHttp(opener=opener).send(GET_X)

    outgoing = opener.open.call_args.args[0]
    assert opener.method_calls == [call.open(outgoing, timeout=2.0)]
    assert isinstance(outgoing, urllib.request.Request)
    assert outgoing.full_url == "http://h/x"
    assert outgoing.get_method() == "GET"
    assert outgoing.data is None
    assert outgoing.get_header("Accept") == "a/b"
    assert outgoing.header_items() == [("Accept", "a/b")]


def test_send_carries_method_body_and_header_of_a_post() -> None:
    opener = _opener_answering(_reply_double(200, b"ok"))
    post = Request(
        method="POST",
        url="http://h/x",
        headers={"Content-Type": "application/json"},
        body=b"{}",
        timeout=2.0,
    )

    UrllibHttp(opener=opener).send(post)

    outgoing = opener.open.call_args.args[0]
    assert outgoing.get_method() == "POST"
    assert outgoing.data == b"{}"
    assert outgoing.get_header("Content-type") == "application/json"
    assert len(outgoing.header_items()) == 1


def test_send_carries_every_header_and_no_other() -> None:
    opener = _opener_answering(_reply_double(200, b"ok"))
    headers = {"Accept": "a/b", "X-Trace": "t"}
    adapter = UrllibHttp(opener=opener)

    adapter.send(Request(method="GET", url="http://h/x", headers=headers, body=None, timeout=2.0))
    adapter.send(Request(method="GET", url="http://h/x", headers={}, body=None, timeout=2.0))

    with_two, with_none = (c.args[0] for c in opener.open.call_args_list)
    assert len(with_two.header_items()) == 2
    assert all(with_two.get_header(name.capitalize()) == value for name, value in headers.items())
    assert with_none.header_items() == []


def test_two_sends_make_two_open_calls_in_order() -> None:
    opener = _opener_answering(_reply_double(200, b"ok"))
    adapter = UrllibHttp(opener=opener)
    first = Request(method="GET", url="http://h/a", headers={}, body=None, timeout=2.0)
    second = Request(method="GET", url="http://h/b", headers={}, body=None, timeout=2.0)

    adapter.send(first)
    adapter.send(second)

    assert [c.args[0].full_url for c in opener.open.call_args_list] == ["http://h/a", "http://h/b"]
    assert [c[0] for c in opener.method_calls] == ["open", "open"]


@pytest.mark.parametrize(("status", "body"), [(200, b"ok"), (500, b"err")])
def test_a_reply_is_answered_as_a_response_and_closed(status: int, body: bytes) -> None:
    reply = _reply_double(status, body)

    answer = UrllibHttp(opener=_opener_answering(reply)).send(GET_X)

    assert answer == Response(status=status, body=body)
    assert reply.mock_calls == [call.read(), call.close()]


@pytest.mark.parametrize(("status", "body"), [(404, b"no"), (503, b"busy")])
def test_an_http_error_is_answered_as_a_response_and_closed(status: int, body: bytes) -> None:
    stream = io.BytesIO(body)
    opener = _opener_double()
    opener.open.side_effect = urllib.error.HTTPError("http://h/x", status, "m", {}, stream)

    answer = UrllibHttp(opener=opener).send(GET_X)

    assert answer == Response(status=status, body=body)
    assert stream.closed is True


@pytest.mark.parametrize(
    "cause",
    [
        urllib.error.URLError("down"),
        TimeoutError(),
        ConnectionResetError(),
        http.client.BadStatusLine("x"),
    ],
    ids=["url-error", "timeout", "connection-reset", "bad-status-line"],
)
def test_no_reply_from_open_raises_no_response_from_the_cause(cause: Exception) -> None:
    opener = _opener_double()
    opener.open.side_effect = cause

    with pytest.raises(NoResponse) as raised:
        UrllibHttp(opener=opener).send(GET_X)

    assert type(raised.value) is NoResponse
    assert raised.value.__cause__ is cause


def test_an_opener_that_answers_nothing_raises_no_response() -> None:
    # A real `OpenerDirector` with no handler for the request's scheme returns `None` from `open`
    # rather than raising, so no reply arrived and `send` owes `NoResponse` (CP-2101).
    opener = _opener_answering(None)

    with pytest.raises(NoResponse) as raised:
        UrllibHttp(opener=opener).send(GET_X)

    assert type(raised.value) is NoResponse
    assert [c[0] for c in opener.method_calls] == ["open"]


@pytest.mark.parametrize(
    "cause",
    [http.client.IncompleteRead(b""), TimeoutError()],
    ids=["incomplete-read", "timeout"],
)
def test_a_failed_read_raises_no_response_and_closes_the_reply(cause: Exception) -> None:
    reply = _reply_double(200, b"")
    reply.read.side_effect = cause

    with pytest.raises(NoResponse):
        UrllibHttp(opener=_opener_answering(reply)).send(GET_X)

    assert reply.mock_calls == [call.read(), call.close()]


def test_any_other_exception_from_open_reaches_the_caller_unchanged() -> None:
    opener = _opener_double()
    error = ValueError("x")
    opener.open.side_effect = error

    with pytest.raises(ValueError) as raised:
        UrllibHttp(opener=opener).send(GET_X)

    assert raised.value is error


def test_any_other_exception_from_the_reply_reaches_the_caller_and_the_reply_is_closed() -> None:
    reply = _reply_double(200, b"")
    error = ValueError("x")
    reply.read.side_effect = error

    with pytest.raises(ValueError) as raised:
        UrllibHttp(opener=_opener_answering(reply)).send(GET_X)

    assert raised.value is error
    assert reply.mock_calls == [call.read(), call.close()]
