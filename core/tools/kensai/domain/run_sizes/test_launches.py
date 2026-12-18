"""Launch blocks read out of a chain log's text, in the shape the chain writes them."""
from kensai.domain.run_sizes.launches import Launch, launches


def block(*, skill="development-implementation", key="2026-11-04_x", provider="claude",
          model="claude-sonnet-5-5", run_id="r1", walk="w1", product="/repo/.claude",
          log_path="/repo/system/logs/claude-x.jsonl", session="s1", telemetry=None):
    telemetry = telemetry if telemetry is not None else (
        f"kensai.arm=skill,kensai.run_id={run_id},kensai.skill={skill},"
        f"kensai.project=product-development,kensai.product=.claude,kensai.provider={provider},"
        f"kensai.model={model},kensai.walk_id={walk},kensai.chain=change")
    lines = ["Pin: /pins/a (inherited)", f"Provider:  {provider}", f"Skill:     {skill}",
             "Launcher:  /pins/a/launcher.md", "Argument:  <project> product-development"]
    if key:
        lines.append(f"Argument:  <key> {key}")
    lines += [f"Product:   {product}", "Reporter:  generic",
              f"          Telemetry:    {telemetry} → http://localhost:4318",
              f"Launching {skill} run through {provider} (background)…"]
    if log_path:
        lines.append('{"log_path": "%s", "owner": "process", "pid": 1, "provider": "%s", '
                     '"session_id": %s}' % (log_path, provider,
                                            f'"{session}"' if session else "null"))
        lines.append(f"Launched. Run log: {log_path}")
    return "\n".join(lines) + "\n"


def test_a_claude_block_gives_every_field():
    assert launches(block()) == (Launch(
        run_id="r1", walk_id="w1", project="product-development", key="2026-11-04_x",
        skill="development-implementation", provider="claude", model="claude-sonnet-5-5",
        product_path="/repo/.claude", session_id="s1",
        log_path="/repo/system/logs/claude-x.jsonl"),)


def test_a_codex_block_is_read_the_same_way():
    [launch] = launches(block(provider="codex", model="gpt-6.1-sol", session=None))
    assert (launch.provider, launch.model, launch.session_id) == ("codex", "gpt-6.1-sol", None)


def test_a_block_with_no_key_argument_has_no_key():
    [launch] = launches(block(key=None))
    assert launch.key is None


def test_a_block_with_no_json_line_has_no_run_log():
    [launch] = launches(block(log_path=None))
    assert launch.log_path is None and launch.run_id == "r1"


def test_percent_encoded_values_are_decoded():
    telemetry = "kensai.run_id=r1,kensai.model=50%000025,kensai.provider=claude"
    [launch] = launches(block(telemetry=telemetry))
    assert launch.model == "50%"


def test_lines_between_blocks_are_ignored():
    text = ("chain_development: acted=True ended=None\n" + block(run_id="a", log_path=None)
            + "chain_development: acted=True ended=None\n" + block(run_id="b"))
    assert [launch.run_id for launch in launches(text)] == ["a", "b"]
    assert launches("chain_development: acted=True ended=None\n") == ()
