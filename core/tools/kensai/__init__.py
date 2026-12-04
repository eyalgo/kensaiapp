"""kensai — the layered home of the ports.

Four layer packages: `domain`, `ports`, `adapters` and `entrypoints`. A port is a plain class
that names what a unit may ask of the machine; an adapter is the class that subclasses it and
touches the machine. Fakes and contract suites live beside, in the `testing` package.
"""

__version__ = "1.24.0"
