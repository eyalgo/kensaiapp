"""Tests for journey_moves: the move set, what each skill declares, and judging one call."""

from __future__ import annotations

from pathlib import Path
from unittest.mock import call, create_autospec

from kensai_mcp.domain.journey.journey_moves import (
    MOVES,
    Argument,
    LeftOutReason,
    Move,
    MoveAsker,
    MoveDeclaration,
    MoveRefused,
    RefusalReason,
    declared_moves,
)
from kensai_mcp.domain.journey.launcher_call import LauncherEnding
from kensai_mcp.domain.journey.launcher_call import LauncherProcess
from kensai_mcp.ports.journey import LauncherDeclarations
from server_test_support import _launcher_md

SEATS = {"pm", "principal-pm", "scrum-master"}
PM_MOVE = Move(skill="tobiishi-drop", seat="pm")


def _declarations(by_skill: dict[str, object]):
    """A checked mock of the port: `read` answers per skill, or raises the exception given."""
    declarations = create_autospec(LauncherDeclarations, spec_set=True, instance=True)

    def read(skill: str):
        answer = by_skill[skill]
        if isinstance(answer, Exception):
            raise answer
        return answer

    declarations.read.side_effect = read
    return declarations


def _declared_one(text: str | None | Exception, move: Move = PM_MOVE):
    return declared_moves(_declarations({move.skill: text}), (move,))


# --- MOVES ---------------------------------------------------------------------------------


def test_every_seat_in_the_move_set_is_one_of_the_three_and_no_skill_repeats():
    skills = [move.skill for move in MOVES]

    assert {move.seat for move in MOVES} <= SEATS
    assert len(skills) == len(set(skills)) == 12
    assert Move("product-fdr", "principal-pm") in MOVES
    assert "development-design" not in skills


def test_the_move_set_is_the_base_eleven_in_order_then_product_fdr():
    assert MOVES == (
        Move("seed-pick", "pm"),
        Move("stations-from-seed", "pm"),
        Move("stations-blind-review", "pm"),
        Move("shukuba-open", "pm"),
        Move("tobiishi-open", "pm"),
        Move("shukuba-refine", "pm"),
        Move("tobiishi-drop", "pm"),
        Move("shukuba-retire", "scrum-master"),
        Move("nemawashi-retire", "scrum-master"),
        Move("nemawashi-refine", "principal-pm"),
        Move("seeds-from-product-docs", "principal-pm"),
        Move("product-fdr", "principal-pm"),
    )


# --- declared_moves ------------------------------------------------------------------------


def test_declared_moves_makes_one_read_per_move_in_order():
    moves = (Move("seed-pick", "pm"), Move("shukuba-retire", "scrum-master"))
    declarations = _declarations({"seed-pick": None, "shukuba-retire": None})

    declared_moves(declarations, moves)

    assert declarations.mock_calls == [call.read("seed-pick"), call.read("shukuba-retire")]


def test_an_agent_and_an_arguments_line_make_a_declaration_with_required_and_optional_marked():
    result = _declared_one(_launcher_md("pm", "<project> [<unit-key>]"))

    (declaration,) = result.moves
    assert declaration.skill == "tobiishi-drop"
    assert declaration.seat == "pm"
    assert declaration.arguments == (Argument("project", True), Argument("unit-key", False))
    assert result.left_out == ()


def test_a_trailing_comment_on_either_field_is_ignored():
    text = _launcher_md("pm <!-- the seat -->", "<project> [<station>] <!-- one more -->")

    (declaration,) = _declared_one(text).moves

    assert declaration.arguments == (Argument("project", True), Argument("station", False))


def test_a_label_inside_a_later_line_is_not_the_field():
    text = (
        "# skill\n\n**Agent:** pm\n"
        "A sentence that holds **Agent:** architect inside it.\n"
        "**Agent:** architect\n"
        "**Arguments:** <project>\n"
    )

    result = _declared_one(text)

    assert [declaration.seat for declaration in result.moves] == ["pm"]


def test_no_arguments_line_and_an_empty_one_declare_no_argument():
    for arguments in (None, ""):
        (declaration,) = _declared_one(_launcher_md("pm", arguments)).moves

        assert declaration.arguments == ()


def test_a_missing_launcher_md_leaves_the_move_out_as_no_launcher_md():
    result = _declared_one(None)

    assert result.moves == ()
    (left_out,) = result.left_out
    assert left_out.skill == "tobiishi-drop"
    assert left_out.reason is LeftOutReason.NO_LAUNCHER_MD


def test_a_launcher_md_that_cannot_be_read_leaves_the_move_out_as_unreadable():
    moves = (Move("seed-pick", "pm"), Move("tobiishi-drop", "pm"))
    declarations = _declarations(
        {"seed-pick": PermissionError("denied"), "tobiishi-drop": _launcher_md()}
    )

    result = declared_moves(declarations, moves)

    assert [left.reason for left in result.left_out] == [LeftOutReason.UNREADABLE_LAUNCHER_MD]
    assert [declaration.skill for declaration in result.moves] == ["tobiishi-drop"]


def test_a_launcher_md_that_cannot_be_decoded_leaves_the_move_out_as_unreadable():
    error = UnicodeDecodeError("utf-8", b"\xff", 0, 1, "invalid start byte")

    result = _declared_one(error)

    assert [left.reason for left in result.left_out] == [LeftOutReason.UNREADABLE_LAUNCHER_MD]


def test_another_agent_leaves_the_move_out_naming_the_agent_found():
    result = _declared_one(_launcher_md("architect"))

    assert result.moves == ()
    (left_out,) = result.left_out
    assert left_out.reason is LeftOutReason.ANOTHER_AGENT
    assert "architect" in left_out.detail


def test_a_launcher_md_with_no_agent_line_is_left_out_as_another_agent():
    result = _declared_one(_launcher_md(None))

    (left_out,) = result.left_out
    assert left_out.reason is LeftOutReason.ANOTHER_AGENT


def test_an_unbracketed_token_a_required_after_an_optional_or_a_repeated_name_is_unreadable():
    for arguments in ("project", "[<a>] <b>", "<a> <a>"):
        result = _declared_one(_launcher_md("pm", arguments))

        assert result.moves == (), arguments
        (left_out,) = result.left_out
        assert left_out.reason is LeftOutReason.UNREADABLE_ARGUMENTS, arguments


def test_an_arguments_name_with_a_capital_or_a_leading_dash_is_unreadable():
    for arguments in ("<Project>", "<-x>"):
        result = _declared_one(_launcher_md("pm", arguments))

        (left_out,) = result.left_out
        assert left_out.reason is LeftOutReason.UNREADABLE_ARGUMENTS, arguments


# --- MoveAsker.ask -------------------------------------------------------------------------

LAUNCHER = Path("/core/launchers/skill/launcher.sh")
ROOT = Path("/some/instance")
LAUNCHER_FLAGS = ("--dry-run", "--provider", "--model-tier", "--keep-awake")
STARTED = LauncherEnding(
    exit_status=0, signal=None, stdout="Provider:  claude\n", stderr="", launch_error=None
)


def _process():
    """A checked mock of the process port: it refuses a call the real class would refuse."""
    process = create_autospec(LauncherProcess, spec_set=True, instance=True)
    process.run.return_value = STARTED
    return process


def _drop() -> MoveDeclaration:
    return MoveDeclaration(
        "tobiishi-drop",
        "pm",
        (Argument("project", True), Argument("key", True), Argument("reason", True)),
    )


def _two_optionals() -> MoveDeclaration:
    return MoveDeclaration(
        "a-move", "pm", (Argument("first", False), Argument("second", False))
    )


def _ask(process, move: MoveDeclaration, values: dict, root: Path = ROOT):
    return MoveAsker(process, LAUNCHER).ask(move, root, values)


def test_a_call_with_every_value_makes_one_run_in_declaration_order_in_the_root():
    process = _process()
    values = {"reason": "wrong approach", "project": "widgets", "key": "2026-11-20_x"}

    _ask(process, _drop(), values)

    assert process.mock_calls == [
        call.run(
            (
                str(LAUNCHER),
                "--instance-root",
                str(ROOT),
                "tobiishi-drop",
                "widgets",
                "2026-11-20_x",
                "wrong approach",
            ),
            ROOT,
        )
    ]


def test_a_missing_required_argument_is_refused_naming_it_and_runs_nothing():
    process = _process()

    result = _ask(process, _drop(), {"project": "widgets", "reason": "because"})

    assert result == MoveRefused(RefusalReason.MISSING, "key")
    assert process.mock_calls == []


def test_an_optional_argument_left_out_is_not_refused():
    process = _process()
    move = MoveDeclaration(
        "shukuba-retire", "scrum-master", (Argument("project", True), Argument("station", False))
    )

    _ask(process, move, {"project": "widgets"})

    assert process.mock_calls == [
        call.run((str(LAUNCHER), "--instance-root", str(ROOT), "shukuba-retire", "widgets"), ROOT)
    ]


def test_a_value_given_after_an_optional_one_left_out_is_refused():
    process = _process()

    result = _ask(process, _two_optionals(), {"second": "given"})

    assert result == MoveRefused(RefusalReason.AFTER_A_MISSING_ARGUMENT, "second")
    assert process.mock_calls == []


def test_a_value_the_launcher_would_read_as_a_flag_is_refused():
    for value in ("--dry-run", "--provider", "-x"):
        process = _process()

        result = _ask(process, _drop(), {"project": value, "key": "k", "reason": "r"})

        assert result == MoveRefused(RefusalReason.LOOKS_LIKE_A_FLAG, "project"), value
        assert process.mock_calls == [], value


def test_a_value_that_begins_with_a_dash_and_holds_a_space_is_passed_on():
    for separator in (" ", "\t", "\n", "\v", "\f", "\r"):
        process = _process()
        reason = f"-{separator}blocked upstream"

        _ask(process, _drop(), {"project": "widgets", "key": "k", "reason": reason})

        assert [run.args[0][-1] for run in process.run.call_args_list] == [reason], repr(separator)


def test_a_value_that_is_not_a_string_is_refused():
    for value in (7, ["widgets"], None):
        process = _process()

        result = _ask(process, _drop(), {"project": value, "key": "k", "reason": "r"})

        assert result == MoveRefused(RefusalReason.NOT_A_STRING, "project"), repr(value)
        assert process.mock_calls == [], repr(value)


def test_a_nul_in_a_value_or_in_the_root_is_refused():
    process = _process()

    in_value = _ask(process, _drop(), {"project": "wid\0gets", "key": "k", "reason": "r"})
    values = {"project": "widgets", "key": "k", "reason": "r"}
    in_root = _ask(process, _drop(), values, Path("/some/in\0stance"))

    assert in_value == MoveRefused(RefusalReason.HOLDS_A_NUL, "project")
    assert in_root == MoveRefused(RefusalReason.HOLDS_A_NUL, "instance_root")
    assert process.mock_calls == []


def test_an_empty_string_is_passed_on_for_the_launcher_to_refuse():
    process = _process()

    _ask(process, _drop(), {"project": "", "key": "k", "reason": "r"})

    assert [run.args[0][-3:] for run in process.run.call_args_list] == [("", "k", "r")]


def test_the_ending_the_process_returns_comes_back_as_the_same_object():
    process = _process()

    result = _ask(process, _drop(), {"project": "widgets", "key": "k", "reason": "r"})

    assert result is STARTED


def test_no_argv_the_process_receives_holds_a_launcher_flag_or_an_agent_name():
    process = _process()
    for move in MOVES:
        declaration = MoveDeclaration(move.skill, move.seat, (Argument("project", True),))
        _ask(process, declaration, {"project": "widgets"})

    argvs = [run.args[0] for run in process.run.call_args_list]

    assert len(argvs) == len(MOVES)
    for argv in argvs:
        assert not set(LAUNCHER_FLAGS) & set(argv)
        assert not SEATS & set(argv)
