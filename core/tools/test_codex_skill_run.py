"""Native protocol contract; the server is the external boundary."""
from pathlib import Path

import pytest

import agent_run


def test_codex_skill_uses_native_runner_and_preserves_selected_pin(tmp_path):
    skill = tmp_path / 'pins' / 'renewed' / '.claude' / 'skills' / 'example' / 'SKILL.md'
    skill.parent.mkdir(parents=True)
    skill.write_text('---\nname: example\ndescription: example\n---\nbody\n')
    request = agent_run.RunRequest(prompt='task', skill_name='example', skill_path=skill)
    command = agent_run.CodexAdapter().background_command(request)
    assert Path(command[1]).name == 'codex_skill_run.py'
    assert command[command.index('--skill-path') + 1] == str(skill.resolve())


def test_native_turn_discovers_then_loads_canonical_skill_and_preserves_permissions(tmp_path):
    from codex_skill_run import run_skill
    skill = tmp_path / 'pin' / '.claude' / 'skills' / 'example' / 'SKILL.md'
    calls = []
    events = []
    class Server:
        def request(self, method, params):
            calls.append((method, params))
            if method == 'skills/list':
                return {'data': [{'cwd': str(tmp_path), 'skills': [{'name': 'example', 'path': str(skill.resolve()), 'enabled': True}], 'errors': []}]}
            if method == 'thread/start':
                return {'thread': {'id': 'thread'}}
            if method == 'turn/start':
                return {'turn': {'id': 'turn'}}
            return {}
        def receive(self):
            return {'method': 'turn/completed', 'params': {'threadId': 'thread', 'turn': {'id': 'turn', 'status': 'completed', 'error': None}}}
    assert run_skill(Server(), cwd=tmp_path, name='example', path=skill, roots=[skill.parent.parent], execution_context="Execution instructions.", prompt='task', model='chosen-model', effort='high', add_dirs=['/product'], emit=events.append) == 0
    methods = [method for method, _ in calls]
    assert methods.index('skills/extraRoots/set') < methods.index('thread/start') < methods.index('turn/start')
    thread = dict(calls)['thread/start']
    assert thread['sandbox'] == 'workspace-write'
    assert thread['approvalPolicy'] == 'on-request'
    assert thread['approvalsReviewer'] == 'auto_review'
    assert thread['config']['sandbox_workspace_write']['writable_roots'] == ['/product']
    turn = dict(calls)['turn/start']
    assert turn["input"][0] == {"type": "text", "text": "Execution instructions."}
    assert turn["input"][1] == {"type": "text", "text": "task"}
    assert {'type': 'skill', 'name': 'example', 'path': str(skill.resolve())} in turn['input']
    assert turn['effort'] == 'high'
    assert events[-1]['type'] == 'turn.completed'


def test_native_turn_refuses_missing_skill_before_start(tmp_path):
    from codex_skill_run import run_skill, ProtocolError
    class Server:
        def request(self, method, params):
            assert method not in ('thread/start', 'turn/start')
            return {'data': []} if method == 'skills/list' else {}
    with pytest.raises(ProtocolError, match='not discovered'):
        run_skill(Server(), cwd=tmp_path, name='missing', path=tmp_path/'SKILL.md', roots=[tmp_path], execution_context="Execution instructions.", prompt='task', model=None, effort=None, add_dirs=[], emit=lambda event: None)


def test_stdio_keeps_notifications_arriving_before_response():
    import io
    import json
    from codex_skill_run import StdioServer
    notification = {'method': 'turn/completed', 'params': {'threadId': 'thread'}}
    reader = io.StringIO(json.dumps(notification) + '\n' + json.dumps({'id': 1, 'result': {'ok': True}}) + '\n')
    writer = io.StringIO()
    server = StdioServer(reader, writer)
    assert server.request('test', {}) == {'ok': True}
    assert server.receive() == notification
    assert json.loads(writer.getvalue()) == {'id': 1, 'method': 'test', 'params': {}}


@pytest.mark.parametrize('response', ['', '{"id":1,"error":{"message":"unsupported"}}\n'])
def test_stdio_reports_early_exit_and_protocol_refusal(response):
    import io
    from codex_skill_run import StdioServer, ProtocolError
    with pytest.raises(ProtocolError):
        StdioServer(io.StringIO(response), io.StringIO()).request('skills/extraRoots/set', {})


@pytest.mark.parametrize("method", [
    "item/commandExecution/requestApproval",
    "item/fileChange/requestApproval",
    "item/permissions/requestApproval",
])
def test_stdio_does_not_accept_interactive_approval(method):
    import io
    import json
    from codex_skill_run import StdioServer, ProtocolError
    writer = io.StringIO()
    server = StdioServer(io.StringIO(json.dumps({"id": 9, "method": method}) + "\n"), writer)
    with pytest.raises(ProtocolError, match="interactive-approval-required"):
        server.receive()
    assert 'error' in json.loads(writer.getvalue())


def test_stdio_preserves_automatic_review_denial():
    import io
    import json
    from codex_skill_run import StdioServer
    event = {"method": "item/autoApprovalReview/completed", "params": {
        "threadId": "thread", "review": {"status": "denied", "rationale": "outside scope"}
    }}
    writer = io.StringIO()
    server = StdioServer(io.StringIO(json.dumps(event) + "\n"), writer)
    assert server.receive() == event
    assert writer.getvalue() == ""


@pytest.mark.parametrize('fields', [{'skill_name': 'example'}, {'skill_path': Path('/pin/SKILL.md')}])
def test_codex_refuses_incomplete_skill_selection(fields):
    with pytest.raises(agent_run.UnsupportedRequest, match='both'):
        agent_run.CodexAdapter().command(agent_run.RunRequest(prompt='task', **fields))


_FAKE_CODEX = """#!{python}
\"\"\"A stand-in `codex app-server`: records its argv and the turn/start params, answers the protocol
`run_skill` speaks, and completes the turn.\"\"\"
import json
import os
import sys

record = {{"argv": sys.argv[1:]}}
skill = {skill!r}
answers = {{
    "skills/list": {{
        "data": [{{"skills": [{{"name": "example", "path": skill, "enabled": True}}]}}]
    }},
    "thread/start": {{"thread": {{"id": "thread"}}}},
    "turn/start": {{"turn": {{"id": "turn"}}}},
}}
for line in sys.stdin:
    message = json.loads(line)
    if message["method"] == "turn/start":
        record["turn"] = message["params"]
    if message["method"] == "skills/extraRoots/set":
        record["roots"] = message["params"]["extraRoots"]
    # Recorded before answering: the runner terminates the server once the turn completes.
    with open({record_file!r} + ".tmp", "w") as out:
        json.dump(record, out)
    os.replace({record_file!r} + ".tmp", {record_file!r})
    print(json.dumps({{"id": message["id"], "result": answers.get(message["method"], {{}})}}))
    if message["method"] == "turn/start":
        completed = {{"threadId": "thread", "turn": {{"id": "turn", "status": "completed"}}}}
        print(json.dumps({{"method": "turn/completed", "params": completed}}))
    sys.stdout.flush()
"""


def test_main_passes_an_otel_exporter_config_to_the_app_server_command(tmp_path, monkeypatch):
    """`main` forwards an `otel.exporter=…` `--config` to `codex app-server` unchanged, and takes
    no effort from it. `codex` on `PATH` is the external boundary, faked as a real executable."""
    import json
    import os
    import sys

    from codex_skill_run import main

    skill = tmp_path / "pin" / ".claude" / "skills" / "example" / "SKILL.md"
    skill.parent.mkdir(parents=True)
    skill.write_text("---\nname: example\ndescription: example\n---\nbody\n")
    record_file = tmp_path / "codex-record.json"
    fake_bin = tmp_path / "bin"
    fake_bin.mkdir()
    fake_codex = fake_bin / "codex"
    fake_codex.write_text(
        _FAKE_CODEX.format(
            python=sys.executable, skill=str(skill.resolve()), record_file=str(record_file)
        )
    )
    fake_codex.chmod(0o755)
    monkeypatch.setenv("PATH", f"{fake_bin}{os.pathsep}{os.environ['PATH']}")
    exporter = (
        'otel.exporter={otlp-http={endpoint="http://h:4318/v1/logs",protocol="json"}}'
    )

    exit_code = main(
        ["--skill-name", "example", "--skill-path", str(skill), "--config", exporter, "task"]
    )

    record = json.loads(record_file.read_text())
    assert exit_code == 0
    assert record["argv"] == ["app-server", "--config", exporter]
    assert record["turn"]["effort"] is None


def test_native_skill_forwards_inherited_git_config(tmp_path):
    """Generated CLI settings cross the native runner into the app-server argv."""
    import json
    import os
    import subprocess
    import sys

    skill = tmp_path / "example" / "SKILL.md"
    skill.parent.mkdir()
    skill.write_text("---\nname: example\ndescription: example\n---\nbody\n")
    home = tmp_path / "home"
    home.mkdir()
    fake_bin = tmp_path / "bin"
    fake_bin.mkdir()
    record_file = tmp_path / "record.json"
    fake_codex = fake_bin / "codex"
    fake_codex.write_text(_FAKE_CODEX.format(
        python=sys.executable, skill=str(skill), record_file=str(record_file),
    ))
    fake_codex.chmod(0o755)
    bundle = {"GIT_CONFIG_COUNT": "6"}
    for index, value in enumerate(("", "two words", 'a"quote', "back\\slash",
                                   "line\nbreak", "/synthetic/hooks")):
        bundle[f"GIT_CONFIG_KEY_{index}"] = "core.hooksPath" if index == 5 else "test.repeat"
        bundle[f"GIT_CONFIG_VALUE_{index}"] = value
    child_env = {"HOME": str(home), "PATH": str(fake_bin),
                 "UNRELATED_SECRET": "synthetic-only", **bundle}
    generated = subprocess.run(
        [sys.executable, "-S", str(Path(agent_run.__file__)), "--provider", "codex",
         "--prompt", "task", "--skill-name", "example", "--skill-path", str(skill),
         "--settings", '{"env":{"OTEL_SERVICE_NAME":"synthetic-service"}}', "--print-argv"],
        cwd=tmp_path, env=child_env, capture_output=True,
    )
    assert generated.returncode == 0, generated.stderr
    command = generated.stdout.decode().rstrip("\0").split("\0")
    assert command.pop(0) == "env"
    while "=" in command[0]:
        name, value = command.pop(0).split("=", 1)
        child_env[name] = value
    result = subprocess.run(command, cwd=tmp_path, env=child_env,
                            capture_output=True, text=True)
    assert result.returncode == 0, result.stdout + result.stderr

    argv = json.loads(record_file.read_text())["argv"]
    assert argv[0] == "app-server"
    entries = [value for flag, value in zip(argv, argv[1:]) if flag == "--config"]
    prefix = "shell_environment_policy.set."
    explicit = {}
    for entry in entries:
        if entry.startswith(prefix):
            name, value = entry[len(prefix):].split("=", 1)
            assert name not in explicit
            explicit[name] = json.loads(value)
    assert {key: explicit.get(key) for key in bundle} == bundle
    # A synthetic sensitive-name filter, not an assertion about the vendor's implementation.
    filtered = {key: value for key, value in child_env.items()
                if not any(word in key for word in ("KEY", "TOKEN", "SECRET"))}
    assert "GIT_CONFIG_KEY_0" not in filtered
    filtered.update(explicit)
    assert {key: filtered.get(key) for key in bundle} == bundle
    assert "UNRELATED_SECRET" not in filtered
    assert "UNRELATED_SECRET" not in explicit
    assert all(entry.startswith(prefix) for entry in entries)


@pytest.mark.parametrize("instructions", ["Instructions from the selected pin.", None, " \n"])
def test_runner_uses_its_own_pinned_instructions_or_refuses_before_thread(tmp_path, instructions):
    import json
    import os
    import shutil
    import subprocess
    import sys

    pinned_core = tmp_path / "pin" / "core"
    runner = pinned_core / "tools" / "codex_skill_run.py"
    runner.parent.mkdir(parents=True)
    shutil.copyfile(Path(__file__).with_name("codex_skill_run.py"), runner)
    if instructions is not None:
        prompt = pinned_core / "prompts" / "codex_execution.md"
        prompt.parent.mkdir()
        prompt.write_text(instructions)
    skill = tmp_path / "skills" / "example" / "SKILL.md"
    skill.parent.mkdir(parents=True)
    skill.write_text("---\nname: example\ndescription: example\n---\nPerform the task.\n")
    record_file = tmp_path / "record.json"
    fake_bin = tmp_path / "bin"
    fake_bin.mkdir()
    fake_codex = fake_bin / "codex"
    fake_codex.write_text(_FAKE_CODEX.format(
        python=sys.executable, skill=str(skill), record_file=str(record_file)
    ))
    fake_codex.chmod(0o755)
    result = subprocess.run(
        [sys.executable, str(runner), "--json", "--skill-name", "example",
         "--skill-path", str(skill), "task"],
        cwd=tmp_path, env={**os.environ, "PATH": f"{fake_bin}:{os.environ['PATH']}"},
        capture_output=True, text=True, timeout=15,
    )
    events = [json.loads(line) for line in result.stdout.splitlines()]
    if instructions and instructions.strip():
        assert result.returncode == 0, result.stderr
        inputs = json.loads(record_file.read_text())["turn"]["input"]
        assert inputs[0] == {"type": "text", "text": instructions}
        assert inputs[1] == {"type": "text", "text": "task"}
    else:
        assert result.returncode == 1
        assert events[0]["type"] == "turn.failed"
        assert "codex_execution.md" in events[0]["error"]
        assert not record_file.exists()


def _root(folder: Path, *skills: str) -> Path:
    """A skills root at `folder` holding one skill folder per name in `skills`."""
    folder.mkdir(parents=True, exist_ok=True)
    for name in skills:
        (folder / name).mkdir()
        (folder / name / "SKILL.md").write_text(f"---\nname: {name}\n---\n")
    return folder


def _host(tmp_path: Path) -> dict[str, Path]:
    """A host whose skill roots hold the served names in two places, beside two that hold none."""
    groups = tmp_path / "host" / "skills"
    return {
        "core": tmp_path / "host" / "core",
        "flat": _root(tmp_path / "host" / ".claude" / "skills", "ad-hoc-plan", "other-flat"),
        "architect": _root(groups / "architect" / ".claude" / "skills", "development-design"),
        "developer": _root(groups / "developer" / ".claude" / "skills", "development-build"),
        "tech-lead": _root(
            groups / "tech-lead" / ".claude" / "skills", "development-plan", "ad-hoc-plan"
        ),
        "copy": _root(tmp_path / "run" / "copy", "development-plan", "ad-hoc-plan"),
    }


def test_a_served_root_leaves_out_every_root_holding_a_served_name(tmp_path):
    from codex_skill_run import skill_roots

    host = _host(tmp_path)
    # Only a folder of the served root names a skill: a file beside them drops no root.
    (host["copy"] / "notes").write_text("not a skill")
    (host["developer"] / "notes").write_text("not a skill")
    selected = host["copy"] / "development-plan" / "SKILL.md"

    roots = skill_roots(host["core"], selected, host["copy"])

    assert roots == [host[name].resolve() for name in ("copy", "architect", "developer")]


def test_a_served_root_is_registered_when_the_skill_is_selected_elsewhere(tmp_path):
    from codex_skill_run import skill_roots

    host = _host(tmp_path)
    selected = host["developer"] / "development-build" / "SKILL.md"

    roots = skill_roots(None, selected, host["copy"])

    assert roots == [host["developer"].resolve(), host["copy"].resolve()]


@pytest.mark.parametrize("linked", ["served_root", "skill_path"])
def test_a_served_root_reached_through_a_link_is_kept_once(tmp_path, linked):
    from codex_skill_run import skill_roots

    host = _host(tmp_path)
    link = tmp_path / "link"
    link.symlink_to(host["copy"], target_is_directory=True)
    served = link if linked == "served_root" else host["copy"]
    selected_root = link if linked == "skill_path" else host["copy"]

    roots = skill_roots(host["core"], selected_root / "development-plan" / "SKILL.md", served)

    assert roots.count(host["copy"].resolve()) == 1
    assert roots == [host[name].resolve() for name in ("copy", "architect", "developer")]


def test_without_a_served_root_the_roots_are_unchanged(tmp_path):
    from codex_skill_run import skill_roots

    host = _host(tmp_path)
    selected = host["copy"] / "development-plan" / "SKILL.md"

    roots = skill_roots(host["core"], selected)

    assert roots == [
        host[name].resolve()
        for name in ("copy", "flat", "architect", "developer", "tech-lead")
    ]


def test_the_command_line_hands_the_served_root_to_the_registered_roots(tmp_path):
    """The script's own command line. `codex` on `PATH` is the external boundary, faked as a real
    executable that records what it receives."""
    import json
    import os
    import subprocess
    import sys

    host = _host(tmp_path)
    selected = (host["copy"] / "development-plan" / "SKILL.md").resolve()
    record_file = tmp_path / "record.json"
    fake_bin = tmp_path / "bin"
    fake_bin.mkdir()
    fake_codex = fake_bin / "codex"
    fake_codex.write_text(
        _FAKE_CODEX.format(
            python=sys.executable, skill=str(selected), record_file=str(record_file)
        ).replace('"name": "example"', '"name": "development-plan"')
    )
    fake_codex.chmod(0o755)

    result = subprocess.run(
        [sys.executable, str(Path(__file__).with_name("codex_skill_run.py")), "--json",
         "--skill-name", "development-plan", "--skill-path", str(selected),
         "--core-dir", str(host["core"]), "--served-root", str(host["copy"]), "task"],
        cwd=tmp_path, env={**os.environ, "PATH": f"{fake_bin}{os.pathsep}{os.environ['PATH']}"},
        capture_output=True, text=True,
    )

    assert result.returncode == 0, result.stdout + result.stderr
    record = json.loads(record_file.read_text())
    assert record["roots"] == [
        str(host[name].resolve()) for name in ("copy", "architect", "developer")
    ]
    assert record["turn"]["input"][2] == {
        "type": "skill", "name": "development-plan", "path": str(selected)
    }
