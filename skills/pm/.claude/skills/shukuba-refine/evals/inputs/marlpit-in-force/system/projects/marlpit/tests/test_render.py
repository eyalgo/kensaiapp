"""One test for the export writer, so the product's gate has a tests folder."""

from pathlib import Path

from marlpit.export.render import render


def test_render_writes_the_body_under_the_report_name(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    target = render("weekly", "one line")
    assert target == Path("exports") / "weekly.txt"
    assert (tmp_path / target).read_text(encoding="utf-8") == "one line"
