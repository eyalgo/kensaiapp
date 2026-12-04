"""Layer 5 — the register command run against real git repositories.

Each test builds its repositories under its own `tmp_path`, with a git environment of its own, and
runs the script as a child process, so nothing is read from the machine's git settings and nothing
is written inside the checkout the tests run in.
"""

from __future__ import annotations

import io
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

from kensai.adapters.git import CommandLineGit
from kensai.adapters.process_runner import SubprocessRunner
from kensai.adapters.tree_reader import DiskTreeReader
from kensai.domain.acceptance_record import ACCEPTANCE_HOME
from kensai.entrypoints.security_register import run

SCRIPT = Path(__file__).resolve().parent / "security_register.py"
CATALOGUE = SCRIPT.with_name("ssdf_catalogue.toml")
PACKAGE = SCRIPT.parents[1]
GIT = shutil.which("git")

SUMMARY = "Found no known vulnerabilities and no adverse project statuses in 10 packages"
GITLEAKS_CLEAN = "- gitleaks: 8.30.1 — found nothing"


def report(*scanner_lines: str, audit: str = "", extra: str = "") -> str:
    parts = ["# Security report", "", "Security: clean", ""]
    if scanner_lines:
        parts += ["## Scanners", "", *scanner_lines, ""]
    if audit:
        parts += ["## Dependency audit", "", audit, ""]
    return "\n".join(parts) + extra


@pytest.fixture
def environment(tmp_path):
    """The whole environment of every git and every run of the command in one test."""
    config = tmp_path / "empty-git-config"
    config.write_bytes(b"")
    identity = {
        f"GIT_{role}_{field}": value
        for role in ("AUTHOR", "COMMITTER")
        for field, value in (
            ("NAME", "A Tester"),
            ("EMAIL", "tester@example.invalid"),
            ("DATE", "2026-01-01T00:00:00+00:00"),
        )
    }
    return {
        "PATH": os.environ["PATH"],
        "HOME": str(tmp_path),
        "GIT_CONFIG_NOSYSTEM": "1",
        "GIT_CONFIG_GLOBAL": str(config),
        "GIT_CEILING_DIRECTORIES": str(tmp_path.resolve()),
        **identity,
    }


class Repository:
    """A git repository under `tmp_path`, built and changed through the real git."""

    def __init__(self, path: Path, environment: dict[str, str]) -> None:
        self.path = path
        self.environment = environment

    def git(self, *arguments: str) -> str:
        completed = subprocess.run(
            [GIT, *arguments],
            cwd=self.path,
            env=self.environment,
            capture_output=True,
            check=True,
        )
        return completed.stdout.decode("utf-8").strip()

    def write(self, path: str, content: str | bytes) -> None:
        file = self.path / path
        file.parent.mkdir(parents=True, exist_ok=True)
        file.write_bytes(content.encode() if isinstance(content, str) else content)

    def commit(self, files: dict[str, str | bytes] | None = None) -> str:
        for path, content in (files or {}).items():
            self.write(path, content)
        self.git("add", "--all")
        self.git("commit", "--quiet", "--allow-empty", "--message", "a commit")
        return self.git("rev-parse", "HEAD")


@pytest.fixture
def repository(tmp_path, environment):
    path = tmp_path / "repository"
    path.mkdir()
    made = Repository(path, environment)
    made.git("init", "--quiet", "--initial-branch=main")
    return made


def command(
    *arguments: str, cwd: Path, environment: dict[str, str], script: Path = SCRIPT
) -> subprocess.CompletedProcess[bytes]:
    return subprocess.run(
        [sys.executable, str(script), *arguments], cwd=cwd, env=environment, capture_output=True
    )


def register_of(repository: Repository, revision: str = "main") -> str:
    completed = command(revision, cwd=repository.path, environment=repository.environment)
    assert (completed.returncode, completed.stderr) == (0, b"")
    return completed.stdout.decode("utf-8")


def listed(register: str, heading: str) -> list[str]:
    """The `- ` and `none` lines of the block whose heading starts `## <heading>`."""
    body = register.split(f"\n## {heading}", 1)[1].split("\n## ", 1)[0]
    return [line for line in body.split("\n") if line == "none" or line.startswith("- ")]


def refused(completed: subprocess.CompletedProcess[bytes], status: int = 1) -> str:
    assert (completed.returncode, completed.stdout) == (status, b"")
    lines = completed.stderr.decode("utf-8").splitlines()
    assert len(lines) == 1
    return lines[0]


# --- what is listed ------------------------------------------------------------------------------


def test_main_with_one_report_prints_the_register_and_exits_0(repository):
    head = repository.commit({"a/b/c/security-report.md": report(GITLEAKS_CLEAN)})

    register = register_of(repository)

    assert register.startswith(
        "# Security evidence register — NIST SSDF\n\n"
        f"Commit read: `{head}`\n"
        "Catalogue: NIST SP 800-218, Version 1.1\n"
        "Reports: 1 tracked, 0 could not be read\n\n"
    )
    assert listed(register, "PW.7.2") == ["- `a/b/c/security-report.md` — gitleaks"]
    assert register.endswith(
        "## Reports that could not be read\n\nnone\n\n"
        "## Left for the PM\n\n"
        "Judged on: 2026-01-01 — the committer date of the commit read, in UTC\n"
        "Lines: 0 left, 0 accepted, 0 lapsed, 0 not accepted\n"
        "Acceptance records: 0 read, 0 not taken\n\n"
        "none\n\n"
        "## Acceptance records not taken\n\n"
        "none\n"
    )
    from_below = command(
        "main", cwd=repository.path / "a" / "b", environment=repository.environment
    )
    assert from_below.stdout.decode("utf-8") == register


def test_a_report_with_the_evidence_is_listed_and_one_without_is_not(repository):
    repository.commit(
        {
            "a/security-report.md": report(GITLEAKS_CLEAN),
            "b/security-report.md": report("- gitleaks: did not run — no binary"),
            "c/security-report.md": "# Security report\n",
        }
    )

    register = register_of(repository)

    assert listed(register, "PW.7.2") == ["- `a/security-report.md` — gitleaks"]
    assert listed(register, "PW.4.4") == ["none"]
    assert "Reports: 3 tracked, 0 could not be read\n" in register


def test_a_check_the_report_says_did_not_run_is_not_listed(repository):
    semgrep = "- Semgrep CE: 1.182.0 — found nothing"
    ran = report(GITLEAKS_CLEAN, semgrep)
    repository.commit(
        {
            "own/security-report.md": report("- gitleaks: did not run — no binary", semgrep),
            "left/security-report.md": ran + "## Left for the PM\n\ngitleaks did not run: x\n",
            "unchecked/security-report.md": ran + "## Not checked\n\n- gitleaks was not run\n",
            "elsewhere/security-report.md": ran + "## Holes in the code\n\ngitleaks skipped\n",
        }
    )

    register = register_of(repository)

    assert listed(register, "PW.7.2") == [
        f"- `{folder}/security-report.md` — Semgrep CE"
        for folder in ("elsewhere", "left", "own", "unchecked")
    ]


def test_a_not_checked_mention_without_did_not_run_stays_listed(repository):
    mention = "## Not checked\n\n- gitleaks is not a substitute for the audit\n"
    repository.commit({"a/security-report.md": report(GITLEAKS_CLEAN, extra=mention)})

    assert listed(register_of(repository), "PW.7.2") == ["- `a/security-report.md` — gitleaks"]


def test_a_report_without_a_scanners_section_is_read_and_listed_through_the_audit_only(
    repository,
):
    prose = "## Holes in the code\n\nSemgrep CE ran and found nothing\n"
    repository.commit({"a/security-report.md": report(audit=SUMMARY, extra=prose)})

    register = register_of(repository)

    assert listed(register, "PW.4.4") == ["- `a/security-report.md` — dependency audit"]
    assert listed(register, "PW.7.2") == ["none"]
    assert listed(register, "Reports that could not be read") == ["none"]


def test_a_non_utf8_report_is_named_unreadable_and_under_no_control(repository):
    content = b"\xff\xfe\n" + report(GITLEAKS_CLEAN).encode()
    repository.commit({"a/security-report.md": content})

    register = register_of(repository)

    assert "Reports: 1 tracked, 1 could not be read\n" in register
    assert listed(register, "Reports that could not be read") == [
        "- `a/security-report.md` — not UTF-8 text"
    ]
    for control in ("PW.4.4", "PW.7.2", "RV.1.1"):
        assert listed(register, control) == ["none"]


def test_a_symbolic_link_and_a_submodule_are_named_with_their_reasons(repository):
    pinned = repository.commit({"target.md": report(GITLEAKS_CLEAN)})
    (repository.path / "a").mkdir()
    (repository.path / "a" / "security-report.md").symlink_to("../target.md")
    repository.git("add", "--all")
    repository.git("update-index", "--add", "--cacheinfo", f"160000,{pinned},b/security-report.md")
    repository.git("commit", "--quiet", "--message", "a link and a submodule")

    register = register_of(repository)

    assert listed(register, "Reports that could not be read") == [
        "- `a/security-report.md` — a symbolic link",
        "- `b/security-report.md` — a submodule",
    ]
    assert listed(register, "PW.7.2") == ["none"]


# --- what the answer depends on ------------------------------------------------------------------


def test_the_working_tree_changes_nothing(repository):
    commit = repository.commit(
        {
            "a/security-report.md": report(GITLEAKS_CLEAN),
            "b/security-report.md": report(GITLEAKS_CLEAN),
        }
    )
    before = register_of(repository, commit)
    repository.git("checkout", "--quiet", "-b", "other")
    repository.commit({"c/security-report.md": report(GITLEAKS_CLEAN)})
    (repository.path / "a" / "security-report.md").unlink()
    repository.write("b/security-report.md", "# Security report\n")
    repository.write("d/security-report.md", report(GITLEAKS_CLEAN))

    assert register_of(repository, commit) == before
    assert len(listed(before, "PW.7.2")) == 2


def test_a_replace_ref_changes_nothing(repository):
    first = repository.commit({"a/security-report.md": report(GITLEAKS_CLEAN)})
    before = register_of(repository, first)
    second = repository.commit({"a/security-report.md": "# Security report\n"})
    repository.git("replace", first, second)

    assert register_of(repository, first) == before


def test_a_run_leaves_the_repository_unchanged(repository):
    repository.commit({"a/security-report.md": report(GITLEAKS_CLEAN)})
    repository.write("untracked.md", "x\n")
    repository.write("a/security-report.md", "edited\n")

    def state() -> tuple[str, str, str]:
        return (
            repository.git("status", "--porcelain"),
            repository.git("rev-parse", "HEAD"),
            repository.git("for-each-ref"),
        )

    before = state()

    register_of(repository)

    assert state() == before


def test_a_run_writes_no_bytecode_beside_its_modules(repository, tmp_path):
    repository.commit({"a/security-report.md": report(GITLEAKS_CLEAN)})
    copy = tmp_path / "copy"
    shutil.copytree(PACKAGE, copy / "kensai", ignore=shutil.ignore_patterns("__pycache__"))
    assert "PYTHONDONTWRITEBYTECODE" not in repository.environment

    completed = command(
        "main",
        cwd=repository.path,
        environment=repository.environment,
        script=copy / "kensai" / "entrypoints" / SCRIPT.name,
    )

    assert (completed.returncode, completed.stderr) == (0, b"")
    assert list(copy.rglob("__pycache__")) == []


def test_two_clones_under_different_zones_and_locales_print_identical_bytes(
    repository, tmp_path
):
    commit = repository.commit(
        {
            "é/security-report.md": report(GITLEAKS_CLEAN),
            "z/security-report.md": report(audit=SUMMARY),
        }
    )
    outputs = []
    for name, zone, locale in (("one", "UTC", "C"), ("two", "Asia/Tokyo", "en_US.UTF-8")):
        repository.git("clone", "--quiet", str(repository.path), str(tmp_path / name))
        completed = command(
            commit,
            cwd=tmp_path / name,
            environment={**repository.environment, "TZ": zone, "LC_ALL": locale},
        )
        assert (completed.returncode, completed.stderr) == (0, b"")
        outputs.append(completed.stdout)

    assert outputs[0] == outputs[1]
    assert "- `é/security-report.md` — gitleaks".encode() in outputs[0]


def test_an_edited_catalogue_changes_the_register_and_not_the_reports_read(repository, tmp_path):
    repository.commit({"a/security-report.md": report(GITLEAKS_CLEAN)})
    catalogue = tmp_path / "catalogue.toml"
    catalogue.write_bytes(CATALOGUE.read_bytes())

    def read() -> tuple[int, str, str]:
        stdout, stderr = io.BytesIO(), io.StringIO()
        status = run(
            ["main"],
            git=CommandLineGit(
                runner=SubprocessRunner(), program=Path(GIT), env=repository.environment
            ),
            tree_reader=DiskTreeReader(),
            cwd=repository.path,
            catalogue=catalogue,
            stdout=stdout,
            stderr=stderr,
        )
        return status, stdout.getvalue().decode("utf-8"), stderr.getvalue()

    _, before, _ = read()
    catalogue.write_bytes(CATALOGUE.read_bytes().replace(b'"PW.7.2"', b'"PW.7"'))
    _, after, _ = read()

    assert after == before.replace("## PW.7.2 — ", "## PW.7 — ")
    assert after != before
    assert "Reports: 1 tracked, 0 could not be read\n" in after

    catalogue.unlink()
    status, printed, error = read()

    assert (status, printed) == (1, "")
    assert str(catalogue) in error
    assert len(error.splitlines()) == 1


def test_a_commit_named_by_its_message_is_read(repository):
    repository.commit({"a/security-report.md": report(GITLEAKS_CLEAN)})

    assert register_of(repository, ":/a commit") == register_of(repository)


# --- left lines and acceptance records -----------------------------------------------------------

REPORT_PATH = "p/security-report.md"
LEFT = "- the audit of 2026-11-30 did not read /abs/path"
LEAVING = report() + f"## Left for the PM\n\n{LEFT}\n"
LEFT_NUMBER = LEAVING.split("\n").index(LEFT) + 1


def acceptance(**changes: str | None) -> str:
    values = {
        "who": "A Person",
        "when": "2026-01-01",
        "until": "2027-03-01",
        "report": REPORT_PATH,
        "line": str(LEFT_NUMBER),
        **changes,
    }
    return "".join(f"{key}: {value}\n" for key, value in values.items() if value is not None)


def new_part(register: str) -> str:
    return register.split("\n## Left for the PM\n", 1)[1]


def test_the_judged_date_follows_the_commit_in_every_zone(repository):
    repository.environment["GIT_COMMITTER_DATE"] = "2026-12-31T23:30:00-02:00"
    commit = repository.commit({REPORT_PATH: LEAVING})
    outputs = []
    for zone in ("UTC", "Pacific/Kiritimati"):
        completed = command(
            commit, cwd=repository.path, environment={**repository.environment, "TZ": zone}
        )
        assert (completed.returncode, completed.stderr) == (0, b"")
        outputs.append(completed.stdout)

    assert outputs[0] == outputs[1]
    assert "\nJudged on: 2027-01-01 — the committer date".encode() in outputs[0]


def test_a_signed_commit_is_judged_alike_where_git_shows_signatures(repository, tmp_path):
    # CP-2421: one commit is judged on one date on every machine, and one whose git settings show
    # a commit's signature in its log is such a machine. The commit carries a signature header,
    # and the program git asks to verify it is one this test wrote, so no key is needed.
    repository.environment["GIT_COMMITTER_DATE"] = "2026-12-31T23:30:00-02:00"
    unsigned = repository.git("cat-file", "commit", repository.commit({REPORT_PATH: LEAVING}))
    committer_end = unsigned.index("\n", unsigned.index("\ncommitter ") + 1)
    signature = (
        "\ngpgsig -----BEGIN PGP SIGNATURE-----\n \n abc\n -----END PGP SIGNATURE-----"
    )
    signed_object = tmp_path / "signed-commit"
    signed_object.write_text(
        unsigned[:committer_end] + signature + unsigned[committer_end:] + "\n"
    )
    signed = repository.git("hash-object", "-t", "commit", "-w", str(signed_object))
    before = command(signed, cwd=repository.path, environment=repository.environment)
    verifier = tmp_path / "signature-verifier"
    verifier.write_text(
        f"#!{sys.executable}\nimport sys\n"
        "sys.stderr.write('gpg: Signature made by nobody\\n')\nsys.exit(1)\n"
    )
    verifier.chmod(0o755)
    Path(repository.environment["GIT_CONFIG_GLOBAL"]).write_text(
        f"[log]\n\tshowSignature = true\n[gpg]\n\tprogram = {verifier}\n"
    )

    after = command(signed, cwd=repository.path, environment=repository.environment)

    assert (after.returncode, after.stderr) == (0, b"")
    assert after.stdout == before.stdout
    assert "\nJudged on: 2027-01-01 — the committer date".encode() in after.stdout


def test_a_record_not_committed_changes_nothing(repository):
    commit = repository.commit({REPORT_PATH: LEAVING})
    before = register_of(repository, commit)
    assert "Acceptance records: 0 read, 0 not taken\n" in before

    repository.write(f"{ACCEPTANCE_HOME}/r", acceptance())
    assert register_of(repository, commit) == before
    repository.git("add", "--all")
    assert register_of(repository, commit) == before


def test_a_committed_record_missing_until_is_listed_not_taken(repository):
    repository.commit({REPORT_PATH: LEAVING, f"{ACCEPTANCE_HOME}/r": acceptance(until=None)})

    register = register_of(repository)

    assert "Acceptance records: 1 read, 1 not taken\n" in register
    assert register.endswith(
        f"## Acceptance records not taken\n\n- `{ACCEPTANCE_HOME}/r` — until is missing\n"
    )
    assert f"line {LEFT_NUMBER} — not accepted\n" in register


def test_a_committed_record_makes_its_line_accepted(repository):
    repository.commit({REPORT_PATH: LEAVING, f"{ACCEPTANCE_HOME}/a/r": acceptance()})

    register = register_of(repository)

    assert (
        f"- `{REPORT_PATH}` line {LEFT_NUMBER} — accepted by A Person on 2026-01-01, "
        f"until 2027-03-01 — `{ACCEPTANCE_HOME}/a/r`\n  > {LEFT}\n"
    ) in register
    assert "Lines: 1 left, 1 accepted, 0 lapsed, 0 not accepted\n" in register
    assert register.endswith("## Acceptance records not taken\n\nnone\n")


def test_what_a_left_line_holds_is_printed_as_held(repository):
    repository.commit({"2025-05-05_a-change/security-report.md": LEAVING})

    printed = new_part(register_of(repository))

    assert f"  > {LEFT}\n" in printed
    assert "`2025-05-05_a-change/security-report.md`" in printed
    summary = printed.split("\n- ", 1)[0]
    assert re.findall(r"\d{4}-\d{2}-\d{2}", summary) == ["2026-01-01"]
    assert "/" not in summary


def test_a_reader_that_closed_the_pipe_ends_the_run_without_a_traceback(repository):
    repository.commit({REPORT_PATH: LEAVING})
    read_end, write_end = os.pipe()
    os.close(read_end)
    try:
        completed = subprocess.run(
            [sys.executable, str(SCRIPT), "main"],
            cwd=repository.path,
            env=repository.environment,
            stdout=write_end,
            stderr=subprocess.PIPE,
        )
    finally:
        os.close(write_end)

    assert (completed.returncode, completed.stderr) == (1, b"")


# --- refusals ------------------------------------------------------------------------------------


def test_outside_any_repository_exits_1_with_one_line(tmp_path, environment):
    outside = tmp_path / "outside"
    outside.mkdir()

    line = refused(command("main", cwd=outside, environment=environment))

    assert line.startswith("security_register: git could not find a work tree holding ")
    assert "git exited with code 128" in line


def test_an_unknown_commit_exits_1_and_an_unknown_option_exits_2(repository):
    repository.commit()
    cwd, environment = repository.path, repository.environment

    assert '"no-such-ref" names no commit' in refused(
        command("no-such-ref", cwd=cwd, environment=environment)
    )
    assert "-x" in refused(command("--", "-x", cwd=cwd, environment=environment))
    assert "--since" in refused(
        command("--since", "main", cwd=cwd, environment=environment), status=2
    )


def test_no_git_on_path_exits_1_with_one_line(tmp_path, environment):
    empty = tmp_path / "no-programs"
    empty.mkdir()

    line = refused(command("main", cwd=tmp_path, environment={**environment, "PATH": str(empty)}))

    assert line == (
        "security_register: no git program was found on PATH, so no register is printed."
    )
