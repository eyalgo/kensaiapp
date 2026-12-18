# Changelog — `core/mcp`

Each entry records a change to what a user of a fresh clone installs, runs, types or reads in `core/mcp/`. It names the project the change was made under and cites the commits that made it. The format follows [Keep a Changelog 1.1.0](https://keepachangelog.com/en/1.1.0/).

## [Unreleased]

### Upgrading

- **mcp** — The kensaiapp server now starts from its start file, `core/mcp/kensaiapp_server.py`, and `core/tools/kensai/entrypoints/kensaiapp/` is gone. Remove the server you added (`claude mcp remove kensaiapp`, with the `--scope` you added it at, or `codex mcp remove kensaiapp`) and add it again with an add line from the header of `core/mcp/kensai_mcp/entrypoints/kensaiapp/server.py`, such as `claude mcp add kensaiapp -- core/tools/locked_python.sh core/mcp/kensaiapp_server.py`, run from the instance root. Until then the server fails to start. Its name, its tools and the skills it serves are unchanged. (`55d2dfabf`, `81db740c9`)

### Changed

- **mcp** — The server has a second client: before the change chain's plan step, the agent runner starts it with `--role tech-lead` and no seat stamp, fetches the Tech Lead's two skills and closes the connection, so a server that fails to start now stops the plan step. The header of `core/mcp/kensai_mcp/entrypoints/kensaiapp/server.py` says so. (`4d03d1630`)

### Fixed

- **mcp** — `read_journey` now reads a picked seed's stations by kensaiapp's checklist item grammar, the reading the commit checks use. A station is an open or ticked item in the seed's `## Stations` section, named by its slug, or by its name where it has no slug. So a station's name no longer ends in a stray dash, an item wrapped onto two lines is one station, and a withdrawn item, an item whose box holds any other mark and a box line outside that section are no station. The tool's description in the server's tool list says so. (`a37287fcd`, `03c472288`, `948f9318d`, `7ee46024a`)
- **mcp** — The header of `core/mcp/kensai_mcp/entrypoints/kensaiapp/server.py` now names `product-card` among the skills a seat owns that the server's moves leave out. (`6055b65a3`)
