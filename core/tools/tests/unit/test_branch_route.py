"""Whether a branch the commit checks refuse goes back to the developer, or halts."""
import pytest

from kensai.domain import branch_route
from kensai.domain.branch_route import Move, Point

SIZE = "core/a.py is refused: 410 counted lines at the base and 412 on the branch."
MOVED = "core/b.py moved `piece` and test_piece in tests/test_b.py still names it."


@pytest.mark.parametrize("point", list(Point))
def test_a_refusal_at_an_unspent_point_routes_to_the_developer(point):
    assert branch_route.decide([SIZE], point=point, spent=False).move is Move.ROUTE


@pytest.mark.parametrize("point", list(Point))
def test_a_refusal_at_a_spent_point_halts_naming_each_line(point):
    decision = branch_route.decide([SIZE, MOVED], point=point, spent=True)
    assert decision.move is Move.HALT
    assert decision.words == f"branch-refused — {SIZE} {MOVED}"


@pytest.mark.parametrize("spent", [False, True])
def test_no_refusal_goes_on(spent):
    assert branch_route.decide([], point=Point.CLOSE, spent=spent).move is Move.GO_ON


@pytest.mark.parametrize("point, after_seal, opening", [
    (Point.CODE_QUALITY, False, "code-quality found the branch refused"),
    (Point.CLOSE, False, "close found the branch refused"),
    (Point.CLOSE, True, "seal ended without sealing, and close found the branch refused"),
])
def test_the_history_line_and_the_message_carry_each_refusal_line(point, after_seal, opening):
    decision = branch_route.decide([SIZE, MOVED], point=point, spent=False,
                                   after_seal=after_seal)
    assert decision.words == f"{opening} — {SIZE} {MOVED} — running implementation again"


def test_an_unreadable_branch_is_worded_with_the_checks_message():
    assert branch_route.unavailable("no main.") == "branch-check-unavailable — no main."
