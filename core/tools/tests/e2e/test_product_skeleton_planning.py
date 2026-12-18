"""Contract tests for `core/tools/kensai/entrypoints/product-skeleton/launcher.sh`.

**The model was the `seeds-from-product-docs` launcher**, read 2026-09-02 and removed 2026-09-25, for
the argument surface and card resolution this launcher shares with every sibling: `--instance-root`
first, one positional that is a PROJECT NAME (never a path — the shape check is the exact inverse
of the bare-word rule the `seeds-from-idea` launcher held until it was removed on 2026-10-24),
the project resolved through
`system/projects/<project>/project.md`, and its `Product path:` line read through the trailing HTML
comment exactly as every sibling reads it.

**The one design difference is the whole plan**
(`docs/proposals/product-skeleton-launcher/ad_hoc_plan.md`): every sibling launcher spawns a model
behind a fixed `claude --bg` prompt. This one spawns nothing. It reads the project's card and,
where the product has one, its settled `docs/SDD.md`, copies the language-and-kind trees under
`core/templates/skeleton-templates/` for the units the SDD's own § 3 table names, and exits. A
pre-units SDD retains the original language-root and part-directory behavior. No `claude`, no
`--agent`, no `--permission-mode`, no prompt, no completion watcher, no `--keep-awake`.

**A product with no `docs/SDD.md` is built from the card alone.** Each declared language's frame
lands at the folder the card's `Language roots:` names for it, or at the product root, and no part
directory is made. Only "nothing is at that path" counts as no SDD, and anything else there that
is not a file is refused.

**A product that is its own repository gets `CHANGELOG.md merge=union` in its root
`.gitattributes`.** A product inside the instance gets none, because the instance root's own
`.gitattributes` covers it.

**The templates root is overridable** via `LAUNCH_PRODUCT_SKELETON_TEMPLATES_ROOT` — the same reason
`$WATCHER` is overridable on every sibling that spawns one: this suite builds its own fake trees
(the plan's own instruction, so the suite does not break every time a real tree changes) except in
the cases that read a real tree through the pin.

Isolation: the real script at its real location, an independent `tmp_path` tree standing in for a
whole instance (and its own fake skeleton-templates root, except in the cases that read a real tree
through the session pin).
"""


from __future__ import annotations
import ast
import hashlib
import io
import itertools
import json
import os
import re
import shlex
import subprocess
import tokenize
import tomllib
from pathlib import Path
import pytest
from test_support_python3_stub import python3_calls_outside_uv, python3_that_only_fails

from test_product_skeleton import (
    _SCRIPT,
    run,
)
from test_product_skeleton_manifest import (
    _bash_code_lines,
    _python_tree,
)
from test_product_skeleton_model_calls import (
    _house_imports,
)



# --- the Python half plans through the house modules ------------------------------------------


def test_the_python_half_plans_through_the_planner_and_the_disk_sources():
    tree, _ = _python_tree()
    defined = {node.name for node in ast.walk(tree) if isinstance(node, ast.FunctionDef)}

    assert not defined & {"plan_tree", "kind_tree_for", "reanchor_gitignore"}
    assert {"kensai.domain.skeleton_plan", "kensai.adapters.skeleton_sources"} <= _house_imports(
        tree
    )


def test_every_function_in_the_python_half_is_annotated():
    tree, _ = _python_tree()
    unannotated = []
    for node in ast.walk(tree):
        if not isinstance(node, ast.FunctionDef):
            continue
        signature = node.args
        parameters = [
            *signature.posonlyargs,
            *signature.args,
            *signature.kwonlyargs,
            *filter(None, (signature.vararg, signature.kwarg)),
        ]
        if node.returns is None or any(parameter.annotation is None for parameter in parameters):
            unannotated.append(node.name)

    assert not unannotated


@pytest.mark.parametrize("shadow", ["kensai/__init__.py", "dataclasses.py", "re.py"])
def test_the_imports_come_from_the_handed_core(run, shadow):
    """The Python half runs from the instance root, whose own files must answer for none of its
    imports."""
    run.happy("example-product", lang="pylang")
    module = run.root / shadow
    module.parent.mkdir(parents=True, exist_ok=True)
    module.write_text(f"raise RuntimeError('imported the instance root {shadow}')\n")

    result = run("example-product")

    assert result.returncode == 0, result.stderr
    assert (run.product_root() / "main.py").is_file()


def test_the_bash_half_names_no_model_and_holds_no_way_to_detach_one():
    """A spawn needs two things a rule can see: the name of something to run, and — for a
    watcher — a way to leave it running. `claude` is word-bounded rather than flag-bounded, so
    `claude --print`, `claude -p` and a bare `claude` are all caught, which the six-string
    blocklist above (kept, and now subsumed) was not: audit mutation M13 inserted
    `MODEL_CMD="claude --print"` and a live `nohup ... &` and stayed green at 58 passed."""
    detachers = re.compile(
        r"\b(nohup|setsid|disown|coproc|caffeinate|osascript|screen|tmux|launchctl|crontab)\b"
    )
    background = re.compile(r"(?<![&>0-9])&(?!&)")
    agent_flags = re.compile(r"--(agent|permission-mode|keep-awake|bg)\b")

    offenders = []
    for lineno, line in _bash_code_lines():
        for what, pattern in (
            ("names `claude`", re.compile(r"\bclaude\b")),
            ("detaches a process", detachers),
            ("backgrounds a command", background),
            ("carries an agent/permission flag", agent_flags),
        ):
            if pattern.search(line):
                offenders.append((lineno, what, line.strip()))

    assert not offenders, f"the bash half can spawn a model: {offenders}"


_SPAWN_SHIMS = (
    "claude", "caffeinate", "nohup", "setsid", "osascript", "screen", "tmux", "launchctl", "open",
)


def _with_spawn_shims(run):
    """A PATH whose front holds a fake `claude` (and every detacher a watcher would use), each
    of which records that it ran. Catches a spawn by any spelling that resolves through PATH —
    which a source blocklist structurally cannot."""
    shim_dir = run.root / "spawn-shims"
    shim_dir.mkdir(exist_ok=True)
    marker = run.root / "spawn-marker.txt"
    for name in _SPAWN_SHIMS:
        script = shim_dir / name
        script.write_text(f'#!/bin/sh\necho "$0 $@" >> "{marker}"\n')
        script.chmod(0o755)
    env = dict(run.env)
    env["PATH"] = f"{shim_dir}{os.pathsep}{env.get('PATH', '')}"
    return env, marker


def _fixture_for_mode(run, mode):
    if mode == "refusal":
        run.project("example-product", languages="ghostlang", slug="examplepkg")
        run.sdd("products/thing")
        return ("example-product",)
    run.happy("example-product", lang="pylang")
    return ("example-product", "--dry-run") if mode == "dry_run" else ("example-product",)


@pytest.mark.parametrize("mode", ["real_run", "dry_run", "refusal"])
def test_no_run_reaches_a_model_or_a_detacher_on_PATH(run, mode):
    """The `proof` run first is not ceremony: a shim that is never reached looks exactly like a
    launcher that never spawns, so the test proves the trap is armed before trusting it empty."""
    argv = _fixture_for_mode(run, mode)
    env, marker = _with_spawn_shims(run)

    proof = subprocess.run(
        ["sh", "-c", "claude --print hello; nohup true"],
        cwd=str(run.root), env=env, capture_output=True, text=True,
    )
    assert marker.exists(), (
        f"the shims are not on the launcher's PATH, so this test proves nothing: {proof.stderr}"
    )
    marker.unlink()

    run(*argv, use_env=env)

    assert not marker.exists(), (
        f"the launcher invoked something it must never invoke:\n{marker.read_text()}"
    )


def _survivors_after(argv, env, cwd, tmp) -> tuple[subprocess.CompletedProcess, bool]:
    """Run in its own process group and ask, the moment the launcher itself exits, whether
    anything is still alive in that group. A detached watcher stays in the group it inherited,
    so this catches a spawn by any spelling at all — including one the PATH shim never sees
    because it was invoked by absolute path.

    Output goes to FILES, not pipes, and the wait is on the launcher alone. With pipes, a
    background child inherits them and `communicate()` blocks until that child exits — so the
    probe would find the group empty every time and report clean over a live spawn. Measured:
    it reported clean over a plain `sleep 2 &` before this was changed."""
    out_path, err_path = tmp / "run.out", tmp / "run.err"
    with open(out_path, "w") as out_fh, open(err_path, "w") as err_fh:
        proc = subprocess.Popen(
            argv, cwd=str(cwd), env=env, stdout=out_fh, stderr=err_fh, start_new_session=True,
        )
        proc.wait(timeout=120)
    try:
        os.killpg(proc.pid, 0)
        survivors = True
    except ProcessLookupError:
        survivors = False
    except PermissionError:
        survivors = True
    return (
        subprocess.CompletedProcess(argv, proc.returncode, out_path.read_text(), err_path.read_text()),
        survivors,
    )


@pytest.mark.parametrize("spawner_line", ["sleep 5 &", "nohup sleep 5 >/dev/null 2>&1 &"])
def test_the_process_group_probe_would_catch_a_detached_child(
    tmp_path, warm_executables, spawner_line
):
    """Same guard, for the probe below: prove it reports True for a script that does background
    something — both the naive spelling that inherits the caller's file descriptors and the
    detached one — so a False from the launcher means what it says. The two scripts come from
    `warm_executables` so the probe's `wait(timeout=120)` holds no first exec of either."""
    spawner = warm_executables.link(
        tmp_path / "spawner.sh", f"#!/bin/sh\n{spawner_line}\necho done\n")
    quiet = warm_executables.link(tmp_path / "quiet.sh", "#!/bin/sh\necho done\n")

    _, spawner_survivors = _survivors_after([str(spawner)], dict(os.environ), tmp_path, tmp_path)
    _, quiet_survivors = _survivors_after([str(quiet)], dict(os.environ), tmp_path, tmp_path)

    assert spawner_survivors, "the probe cannot see a backgrounded child — it proves nothing"
    assert not quiet_survivors, "the probe reports survivors for a script that spawns nothing"


@pytest.mark.parametrize("mode", ["real_run", "dry_run", "refusal"])
def test_the_launcher_leaves_no_process_behind(run, mode, tmp_path_factory):
    argv = _fixture_for_mode(run, mode)
    scratch = tmp_path_factory.mktemp("probe")

    result, survivors = _survivors_after([str(_SCRIPT), *argv], run.env, run.root, scratch)

    assert not survivors, (
        "something the launcher started is still running after it exited — every sibling "
        f"launcher detaches a watcher, and this one must not.\nstderr: {result.stderr}"
    )
