"""Layer-1 tests of `kensai.domain.commit_builder.refused_put_back_text`."""

import re
import shlex
from pathlib import Path

import pytest

from kensai.domain.commit_builder.refused_put_back_text import refused_put_back_message

ROOT = Path("/work/repo")
PROGRAM = "/core/tools/kensai/entrypoints/commit_builder/commit_builder.py"
COMMAND = ("/core/tools/locked_python.sh", PROGRAM, "--repo", ".", "commit")
READ_BACK_HEAD = (
    "commit_builder: no commit was made, and this call could not put back its own staging. "
    "These paths still hold what this call staged:"
)
NOT_READ_BACK_HEAD = (
    "commit_builder: no commit was made, and this call could not put back its own staging, "
    "because it could not read this repository's index back. It is not known which of the paths "
    "below still hold what this call staged. They are the paths this call declared with --rm and "
    "--add:"
)
UNSTAGE_SENTENCE = (
    "To unstage the listed paths, run this command. It changes no file in the working tree, so a "
    "file this call removed stays removed."
)
LIMIT = "only once whatever stopped this call no longer stops it"
COMMIT_SENTENCE = (
    f"To commit the listed paths, run these two commands, which commit them {LIMIT}. The first "
    "unstages them, and the second runs this call again, which meets the same guards and hooks "
    "as this call did."
)
LEAVE_THE_FILES = (
    "The second command stages the listed paths from the working tree, so leave those files as "
    "they are until it finishes."
)
FOLLOW_A_WAY = (
    "Once git can read and write this repository's index again, follow one of the two ways above "
    "before anything else commits in this repository."
)
READ_BACK_WARNING = (
    "Until one is followed, a commit that takes the whole index of this repository takes the "
    "listed paths too."
)
NOT_READ_BACK_WARNING = (
    "Until one is followed, a commit that takes the whole index of this repository can take what "
    "this call staged for any of the listed paths."
)
RUN_FROM = "Run each command from the folder this call ran in."


def _message(
    paths=("own.txt",), root=ROOT, git_refusal="fatal: locked\n", command=COMMAND, index_read=True
):
    return refused_put_back_message(paths, root, git_refusal, command, index_read=index_read)


def _unstage_tokens(*paths, root=ROOT):
    return ["git", "--literal-pathspecs", "-C", str(root), "reset", "-q", "--", *paths]


def _quoting_is_closed(text):
    try:
        shlex.split(text)
    except ValueError:
        return False
    return True


def _commands_after(message, sentence, count):
    """The `count` commands printed after `sentence`, each ending where its quoting closes."""
    lines = iter(message.split("\n"))
    assert sentence in lines
    commands = []
    for _ in range(count):
        command = next(lines)
        while not _quoting_is_closed(command):
            command += "\n" + next(lines)
        commands.append(command)
    return commands


def _whole_message(head, warning):
    unstage = "git --literal-pathspecs -C /work/repo reset -q -- own.txt gone.txt"
    return "\n".join([
        head,
        "  own.txt",
        "  gone.txt",
        "git refused the put-back with: fatal: locked",
        UNSTAGE_SENTENCE,
        unstage,
        COMMIT_SENTENCE,
        unstage,
        f"/core/tools/locked_python.sh {PROGRAM} --repo . commit",
        LEAVE_THE_FILES,
        FOLLOW_A_WAY,
        warning,
        RUN_FROM,
    ])


def test_the_whole_message_for_two_paths():
    message = _message(("own.txt", "gone.txt"), index_read=True)

    assert message == _whole_message(READ_BACK_HEAD, READ_BACK_WARNING)


def test_the_whole_message_when_the_index_was_not_read_back():
    paths = ("own.txt", "gone.txt")

    message = _message(paths, index_read=False)

    assert message == _whole_message(NOT_READ_BACK_HEAD, NOT_READ_BACK_WARNING)
    assert message != _message(paths, index_read=True)
    assert "It is not known which of the paths below still hold" in message
    assert "the paths this call declared with --rm and --add" in message
    assert "These paths still hold what this call staged" not in message
    assert len(_commands_after(message, UNSTAGE_SENTENCE, 1)) == 1
    assert len(_commands_after(message, COMMIT_SENTENCE, 2)) == 2


@pytest.mark.parametrize(
    "index_read, head",
    [
        (True, "commit_builder: no commit was made."),
        (
            False,
            "commit_builder: no commit was made, and this call could not read this repository's "
            "index back.",
        ),
    ],
)
def test_with_no_path_listed_the_message_prints_no_command(index_read, head):
    message = _message((), index_read=index_read)

    assert message == f"{head}\ngit refused the put-back with: fatal: locked"
    assert not [line for line in message.split("\n") if line.startswith("  ")]
    assert "still" not in message
    assert "reset" not in message
    assert shlex.join(COMMAND) not in message


def _prose(paths, root, command):
    """The message with every listed entry and every offered command blanked out."""
    message = _message(paths, root=root, command=command)
    values = [
        shlex.join(_unstage_tokens(*paths, root=root)),
        shlex.join(command),
        *(f"  {path}" for path in paths),
    ]
    for value in values:
        message = message.replace(value, "<value>")
    return message


@pytest.mark.parametrize(
    "paths, root, command",
    [
        pytest.param(("own.txt",), ROOT, (*COMMAND, "--body", "line one\nline two"), id="body"),
        pytest.param(("own.txt",), ROOT, (*COMMAND, "--subject", "one\ntwo"), id="subject"),
        pytest.param(("own.txt",), ROOT, (*COMMAND, "--directional", "one\ntwo"), id="direction"),
        pytest.param(("two\nlines.txt",), ROOT, COMMAND, id="listed-path"),
        pytest.param(("own.txt",), Path("/work/two\nlines"), COMMAND, id="root"),
    ],
)
def test_a_command_spanning_printed_lines_reads_as_one_command(paths, root, command):
    message = _message(paths, root=root, command=command)

    [alone] = _commands_after(message, UNSTAGE_SENTENCE, 1)
    first, second = _commands_after(message, COMMIT_SENTENCE, 2)

    unstage = _unstage_tokens(*paths, root=root)
    assert shlex.split(alone) == unstage
    assert shlex.split(first) == unstage
    assert shlex.split(second) == list(command)
    for phrase in ("run this line", "run these two lines", "The second line", "Run each line"):
        assert phrase not in message
    assert _prose(paths, root, command) == _prose(("own.txt",), ROOT, COMMAND)


@pytest.mark.parametrize("index_read", [True, False])
def test_every_sentence_saying_the_way_commits_states_its_limit(index_read):
    message = _message(index_read=index_read)

    sentences = re.split(r"(?<=\.)\s+", message)
    saying = [s for s in sentences if "To commit" in s or "commit them" in s]

    assert saying
    assert all(LIMIT in sentence for sentence in saying)


def test_the_leave_out_line_passes_each_path_as_one_argument():
    paths = ("a b's $x.txt", "-y.txt")

    [command] = _commands_after(_message(paths), UNSTAGE_SENTENCE, 1)

    assert shlex.split(command) == _unstage_tokens(*paths)


def test_a_root_holding_a_space_stays_one_argument():
    root = Path("/work/my repo")

    [command] = _commands_after(_message(root=root), UNSTAGE_SENTENCE, 1)

    assert shlex.split(command) == _unstage_tokens("own.txt", root=root)


def test_a_path_holding_a_newline_stays_one_argument():
    line = shlex.join(_unstage_tokens("two\nlines.txt"))

    assert line in _message(("two\nlines.txt",), index_read=True)
    assert shlex.split(line)[-1] == "two\nlines.txt"


def test_the_commit_way_is_the_leave_out_line_then_the_calls_command():
    command = (*COMMAND, "--add=-y.txt", "--subject", "it's $HOME")

    message = _message(("-y.txt",), command=command)

    unstage, call = _commands_after(message, COMMIT_SENTENCE, 2)
    assert shlex.split(unstage) == _unstage_tokens("-y.txt")
    assert shlex.split(call) == list(command)


@pytest.mark.parametrize("index_read", [True, False])
def test_the_message_offers_no_commit_that_drops_trailers_or_hooks(index_read):
    message = _message(("own.txt", "gone.txt"), index_read=index_read)

    for banned in ("git commit", "--no-verify", "re-run the identical command"):
        assert banned not in message


def test_only_one_trailing_newline_is_removed_from_gits_refusal():
    message = _message(git_refusal="fatal: locked\n\n", index_read=True)

    assert f"git refused the put-back with: fatal: locked\n\n{UNSTAGE_SENTENCE}" in message
