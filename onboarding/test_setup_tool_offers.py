"""The code-quality analyzers' offer, setup_tool_offers.sh's first stage: an analyzer whose stated
install is `brew install` is asked about, and every other missing or wrong-version analyzer is
named with the command that installs it. Every required tool is present, `brew` is on the stub
PATH, and the clone's own settings are answered, so the first question is the stage's."""

from __future__ import annotations

from pathlib import Path

from test_setup_support import (
    after_report,
    brew_installing,
    cues,
    floor_of,
    log_lines,
    make_brew,
    product_clone,
    question_count,
    run_setup,
)


class TestQualityTools:
    """The analyzers' offer, in the doctor's order."""

    def test_a_missing_brewed_analyzer_is_asked_and_installed_with_brew(self, tmp_path: Path) -> None:
        scratch = product_clone(tmp_path, "scc")
        brew_installing(scratch, "scc")

        result = run_setup(scratch, "y\n")

        text = after_report(result.stdout)
        assert question_count(text) == 1
        assert "code-quality step" in text.split(cues()[0])[0]
        assert log_lines(scratch, "brew") == ["install scc"]
        assert result.returncode == 0

    def test_an_analyzer_brew_does_not_carry_is_named_with_its_install_and_not_asked(
        self, tmp_path: Path
    ) -> None:
        scratch = product_clone(tmp_path, "lizard", "rust-code-analysis-cli")

        result = run_setup(scratch, "y\n")

        text = after_report(result.stdout)
        assert question_count(text) == 0
        assert f"uv tool install lizard=={floor_of('lizard')}" in text
        assert "cargo install rust-code-analysis-cli" in text
        assert log_lines(scratch, "brew") == []

    def test_an_analyzer_at_another_version_is_named_with_its_pin_and_not_asked(
        self, tmp_path: Path
    ) -> None:
        scratch = product_clone(tmp_path, versions={"shellcheck": "0.11.0"})

        result = run_setup(scratch, "y\n")

        text = after_report(result.stdout)
        assert question_count(text) == 0
        assert "shellcheck 0.11.0" in text and f"exactly {floor_of('shellcheck')}" in text
        assert log_lines(scratch, "brew") == []

    def test_a_brewed_analyzer_past_its_pin_is_named_and_the_setup_goes_on(
        self, tmp_path: Path
    ) -> None:
        scratch = product_clone(tmp_path, "scc")
        make_brew(scratch, installs={"scc": ("scc", "9.9.9")})

        result = run_setup(scratch, "y\n")

        text = after_report(result.stdout)
        assert log_lines(scratch, "brew") == ["install scc"]
        assert "Setup stopped" not in text
        assert "scc 9.9.9" in text and f"exactly {floor_of('scc')}" in text
        assert result.returncode == 0
