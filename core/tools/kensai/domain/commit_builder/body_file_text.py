"""Word what the builder says about a body file it refused or could not remove."""

from __future__ import annotations

_BODY_FILE_NOT_STAGED = "Nothing was staged and no commit was made."


def body_file_conflict_refusal(path: str) -> str:
    return "\n".join([
        "commit_builder: refusing to commit — --body and --body-file were both given.",
        "A commit takes its body from one of the two, so the builder will not guess which one "
        "you meant.",
        f"{_BODY_FILE_NOT_STAGED} The body file '{path}' is left in place.",
        'Ways out: pass only one of the two. An empty --body "" still counts as given.',
    ])


def body_file_missing_refusal(path: str) -> str:
    return "\n".join([
        f"commit_builder: refusing to commit — the body file '{path}' does not exist.",
        _BODY_FILE_NOT_STAGED,
        "Ways out: check the path given to --body-file. The builder removes a body file once "
        "its commit lands, so if this path was already used for a commit, write the body to a "
        "new file from mktemp.",
    ])


def body_file_unreadable_refusal(path: str, reason: str) -> str:
    return "\n".join([
        f"commit_builder: refusing to commit — the body file '{path}' cannot be read: "
        f"{reason}.",
        f"{_BODY_FILE_NOT_STAGED} The body file is left in place.",
        "Ways out: make the file readable as text, or write the body to a new file from mktemp.",
    ])


def body_file_not_removed_notice(path: str, reason: str) -> str:
    return "\n".join([
        f"commit_builder: the commit landed, but the body file '{path}' could not be removed: "
        f"{reason}.",
        "Remove it by hand. It holds the body of the commit that just landed and is not needed "
        "again.",
    ])
