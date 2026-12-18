"""The chain sends a branch the commit checks refuse back to the developer, once at each point."""
from unittest.mock import create_autospec

from kensai.ports.git import GitError
from test_chain_development import (KEY, MARKER, MARKER_BODY, Walk, build, fake_quality, land,
                                    start)

REFUSED = "core/a.py is refused: 410 counted lines at the base and 412 on the branch."
MOVED = "core/b.py moved `piece` and test_piece in tests/test_b.py still names it."
DEVELOPER = "development-implementation"


def branch_check(repo: str, branch: str) -> list[str]:
    """The shape of the collaborator the chain is handed."""
    raise NotImplementedError


def checks(*answers):
    """A branch check giving `answers` in turn, then passing for ever."""
    queue = list(answers)

    def answer(repo, branch):
        given = queue.pop(0) if queue else []
        if isinstance(given, Exception):
            raise given
        return given

    check = create_autospec(branch_check)
    check.side_effect = answer
    return check


class RoutedWalk(Walk):
    def __init__(self, through, check):
        self.check = check
        self.quality = fake_quality()
        super().__init__(through=through)

    def engine(self):
        return build(self.files, git=self.git, processes=self.processes, notifier=self.notifier,
                     lock=self.lock, provider_port=self.provider_port, process_table=self.table,
                     checkout=self.checkout, environment_check=self.environment_check,
                     behave=self.behave, places=self._places, worktrees=self.worktrees,
                     whole_suite=self.whole_suite, quality=self.quality, branch_check=self.check)

    def finish_code_integrity(self):
        land(self.files, self.git, "code-integrity")
        self.advance("code-integrity")

    def developer_lands_again(self, sha="d4e5f6"):
        self.git.commits[KEY].insert(0, (sha, MARKER[1]))
        self.git.bodies[sha] = MARKER_BODY
        self.advance("implementation")
        self.advance("changelog")


def assert_back_with_the_developer(walk):
    assert walk.state["ended"] is None
    assert walk.skills_launched[-1] == DEVELOPER
    assert list(walk.state["pending"]) == ["implementation"]


def test_the_close_relaunches_implementation_on_a_refusal():
    walk = RoutedWalk("security", checks([REFUSED]))

    assert_back_with_the_developer(walk)
    assert walk.skills_launched == [DEVELOPER]
    walk.whole_suite.run.assert_not_called()
    line = f"close found the branch refused — {REFUSED} — running implementation again"
    assert line in walk.state["history"]
    assert walk.notifier.messages[-1].endswith(f" — {line}")
    assert walk.state["close_passed"] is False


def test_the_code_quality_step_relaunches_implementation_before_measuring():
    walk = RoutedWalk("changelog", checks([REFUSED]))

    walk.finish_code_integrity()

    assert_back_with_the_developer(walk)
    walk.quality.run.assert_not_called()
    assert (f"code-quality found the branch refused — {REFUSED} — running implementation again"
            in walk.state["history"])
    assert walk.check.call_args.args[1] == KEY


def test_each_point_has_its_own_repair():
    walk = RoutedWalk("changelog", checks([REFUSED], [], [REFUSED]))
    walk.finish_code_integrity()
    walk.developer_lands_again()
    walk.finish_code_integrity()
    land(walk.files, walk.git, "security")

    walk.advance("security")

    assert_back_with_the_developer(walk)
    assert walk.state["branch_repairs"] == ["code-quality", "close"]


def test_a_second_refusal_at_the_close_halts_there():
    walk = RoutedWalk("security", checks([REFUSED], [], [REFUSED, MOVED]))
    walk.developer_lands_again()
    walk.finish_code_integrity()
    land(walk.files, walk.git, "security")

    walk.advance("security")

    assert walk.state["ended"] == "halted"
    assert walk.state["ended_reason"] == f"stopped at close: branch-refused — {REFUSED} {MOVED}"


def test_a_seal_ended_unsealed_on_a_refused_branch_goes_back_through_the_close():
    walk = RoutedWalk("audit", checks([], [REFUSED]))

    walk.advance("seal")

    assert_back_with_the_developer(walk)
    assert walk.state["branch_repairs"] == ["close"]
    assert walk.state["close_passed"] is False
    assert (f"seal ended without sealing, and close found the branch refused — {REFUSED} — "
            "running implementation again") in walk.state["history"]


def test_a_seal_ended_unsealed_after_the_close_spent_its_repair_halts():
    walk = RoutedWalk("audit", checks([], [REFUSED], [], [REFUSED]))
    walk.advance("seal")
    walk.developer_lands_again()
    walk.finish_code_integrity()
    land(walk.files, walk.git, "security")

    walk.advance("security")

    assert walk.state["ended"] == "halted"
    assert walk.state["ended_reason"] == f"stopped at close: branch-refused — {REFUSED}"


def test_a_seal_ended_unsealed_on_a_branch_the_checks_pass_halts_as_before():
    walk = RoutedWalk("audit", checks())

    walk.advance("seal")

    assert walk.state["ended"] == "halted"
    assert f"trail/{KEY}" in walk.state["ended_reason"]


def test_a_moved_tests_refusal_routes_like_a_size_refusal():
    walk = RoutedWalk("security", checks([MOVED]))

    assert_back_with_the_developer(walk)
    assert walk.state["branch_repairs"] == ["close"]


def test_an_unreadable_branch_halts_branch_check_unavailable():
    walk = RoutedWalk("security", checks(GitError(128, "no main")))

    assert walk.state["ended"] == "halted"
    assert walk.state["ended_reason"].startswith("stopped at close: branch-check-unavailable — ")
    assert "no main" in walk.state["ended_reason"]
    assert walk.skills_launched == []


def test_a_branch_the_check_passes_walks_on_as_before():
    walk = RoutedWalk("security", checks())

    assert walk.state["ended"] is None
    assert set(walk.skills_launched) == {"development-audit"}
    assert walk.state["branch_repairs"] == []


def test_a_second_refusal_in_front_of_code_quality_halts_there():
    walk = RoutedWalk("changelog", checks([REFUSED], [REFUSED]))
    walk.finish_code_integrity()
    walk.developer_lands_again()

    walk.finish_code_integrity()

    assert walk.state["ended"] == "halted"
    assert walk.state["ended_reason"] == f"stopped at code-quality: branch-refused — {REFUSED}"
    walk.quality.run.assert_not_called()


def test_a_fresh_start_after_a_branch_halt_has_both_repairs_again():
    walk = RoutedWalk("changelog", checks([REFUSED], [], [REFUSED], [], [REFUSED]))
    walk.finish_code_integrity()
    walk.developer_lands_again()
    walk.finish_code_integrity()
    land(walk.files, walk.git, "security")
    walk.advance("security")
    walk.developer_lands_again(sha="e5f6a7")
    walk.finish_code_integrity()
    land(walk.files, walk.git, "security")
    walk.advance("security")
    assert walk.state["ended_reason"] == f"stopped at close: branch-refused — {REFUSED}"
    walk.check.side_effect = checks([REFUSED]).side_effect

    start(walk.engine())

    assert_back_with_the_developer(walk)
    assert walk.state["branch_repairs"] == ["close"]
