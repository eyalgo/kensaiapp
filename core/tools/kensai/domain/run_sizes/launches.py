"""Read the launch blocks out of a chain log's text.

A block runs from its `Skill:` line to the JSON line that carries the run log's path, or to the
next `Skill:` line when the launch never printed one.
"""
from __future__ import annotations

from dataclasses import dataclass
import json
import re

_ENCODED = re.compile(r"%0000([0-9A-Fa-f]{2})")


@dataclass(frozen=True)
class Launch:
    run_id: str | None
    walk_id: str | None
    project: str | None
    key: str | None
    skill: str
    provider: str | None
    model: str | None
    product_path: str | None
    session_id: str | None
    log_path: str | None


def _decode(value: str) -> str:
    return _ENCODED.sub(lambda match: chr(int(match.group(1), 16)), value)


def _telemetry(line: str) -> dict[str, str]:
    pairs = {}
    for item in line.split("Telemetry:", 1)[1].split()[0].split(","):
        name, _, value = item.partition("=")
        pairs[name.removeprefix("kensai.")] = _decode(value)
    return pairs


def _argument(lines: list[str], name: str) -> str | None:
    prefix = f"Argument:  <{name}> "
    return next((line[len(prefix):].strip() for line in lines if line.startswith(prefix)), None)


def _run_log(lines: list[str]) -> dict:
    for line in lines:
        if line.startswith("{") and '"log_path"' in line:
            try:
                return json.loads(line)
            except json.JSONDecodeError:
                return {}
    return {}


def _launch(block: list[str]) -> Launch:
    telemetry_line = next((line for line in block if "Telemetry:" in line), None)
    telemetry = _telemetry(telemetry_line) if telemetry_line else {}
    product = next((line.removeprefix("Product:").strip() for line in block
                    if line.startswith("Product:")), None)
    run_log = _run_log(block)
    return Launch(
        run_id=telemetry.get("run_id"), walk_id=telemetry.get("walk_id"),
        project=_argument(block, "project") or telemetry.get("project"),
        key=_argument(block, "key"), skill=block[0].removeprefix("Skill:").strip(),
        provider=telemetry.get("provider") or run_log.get("provider"),
        model=telemetry.get("model"), product_path=product,
        session_id=run_log.get("session_id"), log_path=run_log.get("log_path"))


def launches(text: str) -> tuple[Launch, ...]:
    blocks: list[list[str]] = []
    for line in text.splitlines():
        if line.startswith("Skill:"):
            blocks.append([line])
        elif blocks and not _run_log(blocks[-1]):
            blocks[-1].append(line)
    return tuple(_launch(block) for block in blocks)
