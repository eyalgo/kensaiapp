"""The skill-server port — ask the journey server one request, and end the connection.

`SkillServer.request` sends one JSON-RPC request and returns its reply's `result`. It raises
`SkillServerError` for an error reply, a closed stream, a reply that is not a JSON object, or no
reply within the limit. `SkillServer.close` ends the connection. `SkillServer` is a plain class,
never a structural interface: the real adapter subclasses it, and a fake satisfies it by
subclassing it. `agent_run.main` is the code that turns a `SkillServerError` into the runner's exit.

Nothing here reaches the machine, so a unit that is handed a server starts no process and opens no
pipe.
"""

from __future__ import annotations

__all__ = ["SkillServer", "SkillServerError"]


class SkillServerError(Exception):
    """The journey server did not give a usable reply. The message says which request and what
    went wrong, in one line.
    """


class SkillServer:
    def request(self, method: str, params: dict) -> dict:
        raise NotImplementedError

    def close(self) -> None:
        raise NotImplementedError
