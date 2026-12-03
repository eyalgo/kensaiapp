#!/usr/bin/env python3
"""The journey server's start file: `core/tools/locked_python.sh core/mcp/kensaiapp_server.py`
starts the server over stdio, and it serves until its standard input closes.

Python puts the folder a script sits in first on `sys.path`, and may resolve a link on the way.
This file replaces that entry with its own folder, `core/mcp/`, where the `kensai_mcp` package
sits, and puts `core/tools/` second, so that the server's imports of `seat` and `skill_path`
resolve. Both folders are made absolute, never resolved: a `core/` reached through a link stays the
`core/` the server derives its launcher and skills root from. The server runs only when this file
is run as a program, and the file exits with the server's status. Importing the file or parsing it
starts nothing.

The add lines in the header of `kensai_mcp/entrypoints/kensaiapp/server.py` name this file.
"""

from __future__ import annotations

import sys
from pathlib import Path

__version__ = "1.0.0"

if __name__ == "__main__":
    server_home = Path(__file__).absolute().parent
    sys.path[0] = str(server_home)
    sys.path.insert(1, str(server_home.parent / "tools"))

    from kensai_mcp.entrypoints.kensaiapp.server import main

    sys.exit(main())
