"""A Codex run log's file activity, times and token use, read from its JSON lines."""
import json

from kensai.domain.run_sizes.codex_log import codex_activity, codex_cost
from kensai.domain.run_sizes.model import CostGap


def note(method, params, at=1_793_646_836_900):
    return json.dumps({"type": "kensai.codex.notification",
                       "event": {"method": method, "params": params, "emittedAtMs": at}})


def command(path, method="item/started"):
    item = {"type": "commandExecution", "commandActions": [
        {"type": "read", "command": f"cat {path}", "name": "x", "path": path}]}
    return note(method, {"item": item})


def change(*paths, method="item/started", item_id="i1"):
    item = {"type": "fileChange", "id": item_id,
            "changes": [{"path": path, "kind": {"type": "update"}} for path in paths]}
    return note(method, {"item": item})


def usage(total, last):
    keys = ("totalTokens", "inputTokens", "cachedInputTokens", "cacheWriteInputTokens",
            "outputTokens", "reasoningOutputTokens")
    return note("thread/tokenUsage/updated", {"tokenUsage": {
        "total": dict(zip(keys, total)), "last": dict(zip(keys, last))}})


def test_read_items_are_reads():
    activity = codex_activity([command("/r/a.py"), command("/r/b.py"), command("/r/a.py")])
    assert activity.read == ("/r/a.py", "/r/b.py") and activity.changed == ()


def test_file_change_paths_are_changes():
    activity = codex_activity([change("/r/a.py", "/r/b.py"),
                               change("/r/a.py", "/r/b.py", method="item/completed")])
    assert activity.changed == ("/r/a.py", "/r/b.py")


def test_times_come_from_emitted_at():
    activity = codex_activity([note("x", {}, at=1_793_646_836_900),
                               note("y", {}, at=1_793_646_900_000)])
    assert activity.began == "2026-11-02T19:13:56.900000+00:00"
    assert activity.ended == "2026-11-02T19:15:00+00:00"


def test_an_unreadable_line_is_skipped_and_counted():
    assert codex_activity(["not json", command("/r/a.py")]).skipped_lines == 1


def test_cost_is_the_last_total_by_class():
    cost = codex_cost([usage((10, 8, 2, 0, 2, 0), (10, 8, 2, 0, 2, 0)),
                       usage((40, 30, 12, 1, 10, 3), (30, 22, 10, 1, 8, 3))], "gpt-6.1-sol")
    assert cost.classes == (("gpt-6.1-sol", "input", 30), ("gpt-6.1-sol", "cached_input", 12),
                            ("gpt-6.1-sol", "cache_write_input", 1),
                            ("gpt-6.1-sol", "output", 10), ("gpt-6.1-sol", "reasoning_output", 3))
    assert cost.gap is None


def test_peak_is_the_largest_last_input():
    updates = [usage((1,) * 6, (0, 120_000, 0, 0, 0, 0)), usage((1,) * 6, (0, 260_000, 0, 0, 0, 0)),
               usage((1,) * 6, (0, 90_000, 0, 0, 0, 0))]
    cost = codex_cost(updates, "m")
    assert cost.peak_context == 260_000 and cost.over_cap is True


def test_no_token_report_is_a_gap():
    cost = codex_cost([note("x", {})], "m")
    assert cost.gap is CostGap.NO_USAGE and cost.classes == () and cost.peak_context is None
