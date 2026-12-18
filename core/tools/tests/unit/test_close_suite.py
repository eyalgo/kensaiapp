"""The close's reading of one whole-suite run: what failed, and the refusal that stops the walk."""

from __future__ import annotations

from kensai.domain import close_suite

PROJECT = "tracker"
KEY = "2026-09-15_add-due-dates"
CLOSE_TIP = "1a2b3c4" + "d" * 33
CLOSE_SHORT = "1a2b3c4"
SUITE_COMMAND = "pytest tests/"
SUITE_ENVIRONMENT = ("Environment: owners-mac — no CI",)


def suite_run(status: int = 0, *, issued: bool = True, lines: tuple = SUITE_ENVIRONMENT,
              first_error: str = "") -> close_suite.SuiteRun:
    return close_suite.SuiteRun(issued=issued, status=status, environment_lines=lines,
                                first_error_line=first_error, command=SUITE_COMMAND)


# A real pytest red, as `pytest -q` printed it: a test whose captured output holds lines shaped
# like summary lines, and a parametrized id with a space in it.
PYTEST_RED_OUTPUT = (
    "FFE.                                                                     [100%]\n"
    "==================================== ERRORS ====================================\n"
    "_________________________ ERROR at setup of test_two __________________________\n"
    "E       RuntimeError: boom\n"
    "=================================== FAILURES ===================================\n"
    "_________________________________ test_x[a b] __________________________________\n"
    ">       assert False\n"
    "E       assert False\n"
    "----------------------------- Captured stdout call -----------------------------\n"
    "ERROR boom\n"
    "FAILED fake::id\n"
    "=========================== short test summary info ============================\n"
    "FAILED tests/test_a.py::test_x[a b] - assert False\n"
    "FAILED tests/test_a.py::test_x[c]\n"
    "ERROR tests/test_b.py::test_two - RuntimeError: boom\n"
    "2 failed, 1 passed, 1 error in 0.12s\n")
FAILING_IDS = ("tests/test_a.py::test_x[a b]", "tests/test_a.py::test_x[c]",
               "tests/test_b.py::test_two")
CLOSE_LOG = f"system/logs/close-suite-{PROJECT}-{KEY}.log"


def test_close_suite_refusal_reads_in_order():
    def refusal(run):
        return close_suite.close_suite_refusal(run, command=SUITE_COMMAND, commit=CLOSE_TIP)

    lines = ("Environment: container — a", "Environment: not-ready — b — the install failed",
             "Environment: not-ready — c — no uv")
    first = f"environment-not-ready — {lines[1]}"
    assert refusal(suite_run(127, lines=lines)) == first
    assert refusal(suite_run(0, lines=lines)) == first
    assert refusal(suite_run(2, issued=False, lines=lines, first_error="why")) == first
    mention = ("Environment: container — a not-ready mirror",)
    assert refusal(suite_run(0, lines=mention)) is None
    assert refusal(suite_run(2, issued=False, first_error="gate_suite: refused")) == (
        "suite-unavailable — gate_suite: refused")
    assert refusal(suite_run(0, issued=False)) == (
        "suite-unavailable — the gate tool issued no command and wrote nothing to standard error")
    assert refusal(suite_run(-9)) == (
        f"close-suite-red — {SUITE_COMMAND} exited without a status at {CLOSE_SHORT}")
    assert refusal(suite_run(5)) == (
        f"close-suite-red — {SUITE_COMMAND} exited 5 at {CLOSE_SHORT}")
    assert refusal(suite_run(0)) is None


def test_a_red_close_names_its_failing_tests_and_where_the_output_is():
    run = close_suite.SuiteRun(issued=True, status=1, environment_lines=SUITE_ENVIRONMENT,
                      first_error_line="", command=SUITE_COMMAND,
                      failures=("tests/test_a.py::test_one", "tests/test_b.py::test_two"),
                      last_line="1 failed, 6 passed, 1 error in 0.12s", log=CLOSE_LOG)

    assert close_suite.close_suite_refusal(run, command=SUITE_COMMAND, commit=CLOSE_TIP) == (
        f"close-suite-red — {SUITE_COMMAND} exited 1 at {CLOSE_SHORT} — failing: "
        "tests/test_a.py::test_one, tests/test_b.py::test_two — the full output is in "
        f"{CLOSE_LOG}")


def test_a_red_close_with_no_named_failure_quotes_the_runs_last_line():
    run = close_suite.SuiteRun(issued=True, status=2, environment_lines=SUITE_ENVIRONMENT,
                      first_error_line="", command=SUITE_COMMAND,
                      last_line="Tests: 3 failed, 9 total", log=CLOSE_LOG)

    assert close_suite.close_suite_refusal(run, command=SUITE_COMMAND, commit=CLOSE_TIP) == (
        f"close-suite-red — {SUITE_COMMAND} exited 2 at {CLOSE_SHORT} — its last line: "
        f"Tests: 3 failed, 9 total — the full output is in {CLOSE_LOG}")


def test_a_red_close_names_ten_failures_and_counts_the_rest():
    failures = tuple(f"t.py::test_{n}" for n in range(13))
    run = close_suite.SuiteRun(issued=True, status=1, environment_lines=(), first_error_line="",
                      command=SUITE_COMMAND, failures=failures)

    assert close_suite.close_suite_refusal(run, command=SUITE_COMMAND, commit=CLOSE_TIP) == (
        f"close-suite-red — {SUITE_COMMAND} exited 1 at {CLOSE_SHORT} — failing: "
        f"{', '.join(failures[:10])} and 3 more")


def test_failures_are_read_from_pytests_summary_lines():
    assert close_suite.suite_failures(PYTEST_RED_OUTPUT) == FAILING_IDS
    header = "=== short test summary info ===\n"
    assert close_suite.suite_failures(f"{header}FAILED t.py::a\n{header}FAILED t.py::a\n") == ("t.py::a",)
    # Summary-shaped lines outside a summary are a test's own output.
    assert close_suite.suite_failures("FAILED t.py::a\nERROR boom\n") == ()
    assert close_suite.suite_failures(f"{header}1 failed\nFAILED t.py::late\n") == ()
    assert close_suite.suite_last_line("a\nlast one\n\n  \n") == "last one"
    assert close_suite.suite_last_line("") == ""
    assert close_suite.suite_last_line("3 failed\nEnvironment: owners-mac — no CI\n") == "3 failed"
    # A matrix ends with the gate's line per cell, which is not the run's.
    assert close_suite.suite_last_line("Tests: 3 failed\ngate_suite: the run in a failed with exit "
                              "status 1.\ngate_suite: the run in b passed.\n") == "Tests: 3 failed"


def test_a_red_close_that_printed_only_on_standard_error_quotes_its_first_line():
    run = close_suite.SuiteRun(issued=True, status=1, environment_lines=SUITE_ENVIRONMENT,
                      first_error_line="error: the lockfile needs to be updated",
                      command=SUITE_COMMAND, log=CLOSE_LOG)

    assert close_suite.close_suite_refusal(run, command=SUITE_COMMAND, commit=CLOSE_TIP) == (
        f"close-suite-red — {SUITE_COMMAND} exited 1 at {CLOSE_SHORT} — its first line on "
        "standard error: error: the lockfile needs to be updated — the full output is in "
        f"{CLOSE_LOG}")
