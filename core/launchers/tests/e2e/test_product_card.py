"""The setup step's launcher: the card half, then the skeleton half, in that order.

Layer 5 throughout (`<CORE>/doctrine/engineering/languages/shell/testing.md` § The layers) — the real
script through its real entry point, with the outside world stubbed. Two things are stubbed and
nothing else: a fake `claude` on `PATH` that records the argv it was handed, in the shape
`core/launchers/tests/e2e/test_launch_eval_fix.py` uses one; and the skeleton launcher, reached through
`LAUNCH_PRODUCT_CARD_SKELETON`, which records its own argv and replays a scripted stdout so a test
can say what its dry run found.

No case pays for a model run.
"""


from __future__ import annotations
import os
import re
import shlex
import subprocess
from pathlib import Path
import pytest
import test_support_instance_root
from test_support_python3_stub import python3_calls_outside_uv, python3_that_only_fails
import launcher_telemetry_test_support as support
from kensaiapp_launchers_conftest import _plugin_skills
from path_test_support import path_without_caffeinate
from provenance_test_support import (
    assert_provenance_stamped,
    REFUSED_OWN_INTELLIGENCE,
    place_own_skill,
    place_refused_own_skill,
)
from test_skill_launcher_telemetry import install_telemetry_command



_SCRIPT = (Path(__file__).resolve().parents[2] / 'product-card') / "launcher.sh"
# The delivered provider file: the tracked template at the instance root, copied into the instance
# a case runs for. No suite leans on a live `.providers.toml`, which is untracked.
_PROVIDER_EXAMPLE = Path(__file__).resolve().parents[4] / ".providers.toml.example"

CLAUDE_STUB = """#!/usr/bin/env bash
printf '%s\\n' "$@" >> "$CLAUDE_ARGV_LOG"
exit "${CLAUDE_STUB_EXIT:-0}"
"""

# Records one line per invocation — the whole argv, tab-joined — so a test can count invocations as
# well as read them. The dry-run reply is scripted per test: SKELETON_DRY_STDOUT is what the first
# (dry) invocation prints, and the launcher's read of it is what task 5 turns on.
# caffeinate is stubbed for the same reason claude is: `--keep-awake` wraps the card half, so an
# unstubbed one would hold the real machine awake for the length of the suite.
CAFFEINATE_STUB = """#!/usr/bin/env bash
printf '%s\\n' "$*" >> "$CAFFEINATE_ARGV_LOG"
# Real caffeinate takes its own flags, then the command it wraps. Drop the flags before exec'ing,
# or the command inherits them — which is what the wrapper form means and what this stub must model.
while [ $# -gt 0 ]; do
  case "$1" in
    -*) shift ;;
    *)  break ;;
  esac
done
exec "$@"
"""

SKELETON_STUB = """#!/usr/bin/env bash
printf '%s\\n' "$*" >> "$SKELETON_ARGV_LOG"
case "$*" in
  *--dry-run*) printf '%s\\n' "${SKELETON_DRY_STDOUT:-DRY RUN — would create:}" ;;
  *)           printf 'Wrote the skeleton.\\n' ;;
esac
exit "${SKELETON_STUB_EXIT:-0}"
"""


@pytest.fixture
def run(tmp_path):
    """`run(*argv, use_env=None) -> CompletedProcess`, with `tmp_path` standing in for the instance
    root. Helpers hang off the callable: `run.project(...)` writes a project card,
    `run.claude_argv()` / `run.skeleton_argv()` return what each stub recorded."""
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    claude_stub = bin_dir / "claude"
    claude_stub.write_text(CLAUDE_STUB)
    claude_stub.chmod(0o755)

    caffeinate_stub = bin_dir / "caffeinate"
    caffeinate_stub.write_text(CAFFEINATE_STUB)
    caffeinate_stub.chmod(0o755)

    skeleton_stub = tmp_path / "skeleton_stub.sh"
    skeleton_stub.write_text(SKELETON_STUB)
    skeleton_stub.chmod(0o755)

    claude_log = tmp_path / "claude_argv.log"
    skeleton_log = tmp_path / "skeleton_argv.log"
    caffeinate_log = tmp_path / "caffeinate_argv.log"

    env = dict(os.environ)
    # The instance's own provider file: an unforced launch reads it at the instance root.
    (tmp_path / ".providers.toml").write_text(_PROVIDER_EXAMPLE.read_text(encoding="utf-8"))
    env["HOME"] = str(tmp_path / "home")
    env["PATH"] = f"{bin_dir}{os.pathsep}{env['PATH']}"
    env["CLAUDE_ARGV_LOG"] = str(claude_log)
    env["SKELETON_ARGV_LOG"] = str(skeleton_log)
    env["CAFFEINATE_ARGV_LOG"] = str(caffeinate_log)
    env["LAUNCH_PRODUCT_CARD_SKELETON"] = str(skeleton_stub)
    # The skills are looked up under the host root; here the host and the instance are one tree.
    env["LAUNCH_PRODUCT_CARD_SKILLS_ROOT"] = str(tmp_path)
    # Points at a path nothing occupies, so this fixture never reads this machine's real
    # published telemetry endpoint (`a-launcher-tags-its-own-run`) — a launcher's own suite is
    # isolated from real machine state exactly like the skeleton and the two stubs above.
    env["INSTRUMENT_RUN_ENDPOINT_FILE"] = str(tmp_path / "no-instrument-endpoint")
    # Explicitly unconfigured: absent would let the source host's own setting answer, and a case
    # that is not about the telemetry command must not depend on this machine's package.
    env[support.COMMAND_VARIABLE] = ""

    def _run(*argv, use_env=None):
        return subprocess.run(
            [str(_SCRIPT), *argv],
            cwd=str(tmp_path),
            capture_output=True,
            text=True,
            env=use_env if use_env is not None else env,
        )

    def _project(name="example-product", product_path="products/thing", card=None, languages="pylang"):
        project_dir = tmp_path / "system" / "projects" / name
        project_dir.mkdir(parents=True, exist_ok=True)
        if card is None:
            lines = [f"# {name}", "", f"**Product path:** {product_path}"]
            if languages is not None:
                lines.append(f"**Languages:** {languages}")
            card = "\n".join(lines) + "\n"
        (project_dir / "project.md").write_text(card)
        product = Path(product_path)
        (product if product.is_absolute() else tmp_path / product_path).mkdir(
            parents=True, exist_ok=True
        )
        return project_dir

    _run.root = tmp_path
    _run.env = env
    _run.project = _project
    _run.claude_argv = lambda: claude_log.read_text().splitlines() if claude_log.exists() else []
    _run.skeleton_argv = lambda: (
        skeleton_log.read_text().splitlines() if skeleton_log.exists() else []
    )
    _run.caffeinate_argv = lambda: (
        caffeinate_log.read_text().splitlines() if caffeinate_log.exists() else []
    )
    return _run
