"""A Claude run log's file activity and times, read from its JSON lines."""
import json

from kensai.domain.run_sizes.claude_log import claude_activity


def use(name, **input_):
    return json.dumps({"type": "assistant", "timestamp": "2026-12-09T10:00:01.000Z",
                       "message": {"content": [{"type": "tool_use", "name": name,
                                                "input": input_}]}})


def test_read_and_changed_are_kept_apart():
    activity = claude_activity([use("Read", file_path="/r/a.py"),
                                use("Edit", file_path="/r/b.py"),
                                use("Write", file_path="/r/c.py")])
    assert activity.read == ("/r/a.py",)
    assert activity.changed == ("/r/b.py", "/r/c.py")


def test_a_file_read_then_edited_is_in_both():
    activity = claude_activity([use("Read", file_path="/r/a.py"), use("Edit", file_path="/r/a.py")])
    assert activity.read == ("/r/a.py",) and activity.changed == ("/r/a.py",)


def test_multi_edit_and_notebook_edit_are_changes():
    activity = claude_activity([use("MultiEdit", file_path="/r/m.py"),
                                use("NotebookEdit", notebook_path="/r/n.ipynb")])
    assert activity.changed == ("/r/m.py", "/r/n.ipynb") and activity.read == ()


def test_a_path_named_twice_is_listed_once():
    activity = claude_activity([use("Read", file_path="/r/a.py"), use("Read", file_path="/r/b.py"),
                                use("Read", file_path="/r/a.py")])
    assert activity.read == ("/r/a.py", "/r/b.py")


def test_began_and_ended_are_the_first_and_last_times():
    lines = [json.dumps({"type": "system", "written_at": "2026-12-09T10:00:00.000Z"}),
             use("Read", file_path="/r/a.py"),
             json.dumps({"type": "result", "written_at": "2026-12-09T10:09:00.000Z"})]
    activity = claude_activity(lines)
    assert (activity.began, activity.ended) == ("2026-12-09T10:00:00.000Z",
                                                "2026-12-09T10:09:00.000Z")


def test_an_unreadable_line_is_skipped_and_counted():
    activity = claude_activity(["{not json", "", use("Read", file_path="/r/a.py"), "[1]"])
    assert activity.read == ("/r/a.py",) and activity.skipped_lines == 2
