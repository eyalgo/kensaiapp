"""Tests for ports: the journey server's ports in `kensai_mcp/ports/journey.py`, each a plain class
that names its methods and holds no logic, checked here without reading a file.

The tests that read the source of that file and of the server's other modules are in
`integration/test_ports_journey_integration.py`.
"""

from __future__ import annotations

from kensai_mcp.ports import journey as ports
from server_test_support import PORT_METHODS


def test_calling_a_port_method_raises_not_implemented():
    for name, methods in PORT_METHODS.items():
        port = getattr(ports, name)()
        for method in methods:
            arguments = getattr(ports, name).__dict__[method].__code__.co_argcount - 1
            try:
                getattr(port, method)(*([None] * arguments))
            except NotImplementedError:
                continue
            raise AssertionError(f"{name}.{method} did not raise NotImplementedError")
