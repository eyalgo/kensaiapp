"""Contract tests for `core/tools/kensai/entrypoints/product-skeleton/launcher.sh`.

**The model was the `seeds-from-product-docs` launcher**, read 2026-09-02 and removed 2026-09-25, for
the argument surface and card resolution this launcher shares with every sibling: `--instance-root`
first, one positional that is a PROJECT NAME (never a path — the shape check is the exact inverse
of the bare-word rule the `seeds-from-idea` launcher held until it was removed on 2026-10-24),
the project resolved through
`system/projects/<project>/project.md`, and its `Product path:` line read through the trailing HTML
comment exactly as every sibling reads it.

**The one design difference is the whole plan**
(`docs/proposals/product-skeleton-launcher/ad_hoc_plan.md`): every sibling launcher spawns a model
behind a fixed `claude --bg` prompt. This one spawns nothing. It reads the project's card and,
where the product has one, its settled `docs/SDD.md`, copies the language-and-kind trees under
`core/templates/skeleton-templates/` for the units the SDD's own § 3 table names, and exits. A
pre-units SDD retains the original language-root and part-directory behavior. No `claude`, no
`--agent`, no `--permission-mode`, no prompt, no completion watcher, no `--keep-awake`.

**A product with no `docs/SDD.md` is built from the card alone.** Each declared language's frame
lands at the folder the card's `Language roots:` names for it, or at the product root, and no part
directory is made. Only "nothing is at that path" counts as no SDD, and anything else there that
is not a file is refused.

**A product that is its own repository gets `CHANGELOG.md merge=union` in its root
`.gitattributes`.** A product inside the instance gets none, because the instance root's own
`.gitattributes` covers it.

**The templates root is overridable** via `LAUNCH_PRODUCT_SKELETON_TEMPLATES_ROOT` — the same reason
`$WATCHER` is overridable on every sibling that spawns one: this suite builds its own fake trees
(the plan's own instruction, so the suite does not break every time a real tree changes) except in
the cases that read a real tree through the pin.

Isolation: the real script at its real location, an independent `tmp_path` tree standing in for a
whole instance (and its own fake skeleton-templates root, except in the cases that read a real tree
through the session pin).
"""


from __future__ import annotations
import ast
import hashlib
import io
import itertools
import json
import os
import re
import shlex
import subprocess
import tokenize
import tomllib
from pathlib import Path
import pytest
from test_support_python3_stub import python3_calls_outside_uv, python3_that_only_fails

from test_product_skeleton_manifest import (
    _bash_code_lines,
    _die_calls,
    _enclosing_loops,
    _in_function,
    _python_tree,
    _python_write_sites,
)
from test_product_skeleton import (
    _files_under,
    run,
)



# --- Absolute 1 — it creates nothing when it refuses ---------------------------------------
#
# THE RULE. The launcher's own header
# (`<CORE>/tools/kensai/entrypoints/product-skeleton/launcher.sh` § THE THREE REFUSALS THAT FIRE
# BEFORE ANYTHING IS WRITTEN) states it for every refusal, not only the three the plan named:
# "everything is validated and planned before the first byte is written". In a straight-line script
# that is a statement about source order, and source order is checkable: if every `die` sits above
# every write, and neither is hidden inside a function that could be called out of order, then no
# refusal can fire after a byte has been written — for the refusals that exist today and for any
# added later. That is the layer-6 half.


def test_every_refusal_in_the_python_half_sits_above_every_write_it_could_reach():
    """The two-phase guarantee, as a property of the source rather than of the cases below.

    Three clauses, and all three are load-bearing — source order only implies execution order
    when nothing jumps: a write hidden in a helper can run before a later refusal, and a write
    inside a loop that also refuses runs before the NEXT iteration's refusal even though it sits
    below it in the file. That last one is how the audit's mutation M6 (an eager write at the
    foot of phase 1's per-language loop) survives a plain line-order rule."""
    tree, parents = _python_tree()
    dies = _die_calls(tree)
    writes = _python_write_sites(tree)

    # Not vacuous: a scan that has stopped seeing either half would otherwise pass silently. The
    # floor exists to catch an extractor that has stopped working, so it stays below the real count.
    assert len(dies) >= 7, f"only {len(dies)} refusals found — the `die` scan has stopped working"
    assert len(writes) >= 3, f"only {len(writes)} writes found — the write scan has stopped working"

    misplaced_dies = [(n.lineno, _in_function(n, parents)) for n in dies if _in_function(n, parents)]
    assert not misplaced_dies, (
        f"a refusal is raised inside a function ({misplaced_dies}) — source order no longer "
        "implies execution order, so the rule below cannot be trusted. Keep refusals at module "
        "level, or replace this rule with one that follows the call graph."
    )
    misplaced_writes = [
        (line, what, _in_function(node, parents))
        for line, what, node in writes
        if _in_function(node, parents)
    ]
    assert not misplaced_writes, (
        f"a write is hidden inside a function ({misplaced_writes}) — a phase-1 helper could then "
        "write before a later refusal fires, which is exactly what this rule exists to forbid."
    )

    writes_in_a_refusing_loop = [
        (line, what, loop.lineno)
        for line, what, node in writes
        for loop in _enclosing_loops(node, parents)
        if any(die in ast.walk(loop) for die in dies)
    ]
    assert not writes_in_a_refusing_loop, (
        f"a write shares a loop with a refusal ({writes_in_a_refusing_loop} — write line, what, "
        "loop line). Line order says nothing here: the loop's next iteration can refuse after "
        "this iteration has already written, which is the multi-language half-written skeleton "
        "the launcher's header exists to forbid."
    )

    last_refusal = max(n.lineno for n in dies)
    first_write = min(line for line, _what, _node in writes)
    assert last_refusal < first_write, (
        f"a write at heredoc line {first_write} precedes the last refusal at heredoc line "
        f"{last_refusal} — a refusal after that write leaves a half-written skeleton, which the "
        "launcher's header calls worse than none."
    )


def test_the_bash_half_creates_nothing_before_the_python_half_is_reached():
    """The other half of the same rule: every write in this launcher lives in the Python half,
    so the bash half — which is where the first five refusals fire — must touch nothing at all."""
    forbidden_commands = re.compile(r"\b(mkdir|touch|cp|mv|ln|rm|rmdir|tee|dd|install|rsync)\b")
    # `>&2` is not a file and neither is `/dev/null` — this rule is about creating something.
    to_a_device = re.compile(r">>?\s*/dev/\w+")
    file_redirect = re.compile(r"(?:^|\s|\s\d)>>?(?!&)")

    offenders = []
    for lineno, line in _bash_code_lines():
        if forbidden_commands.search(line) or file_redirect.search(to_a_device.sub("", line)):
            offenders.append((lineno, line.strip()))

    assert not offenders, (
        f"the bash half writes to the filesystem: {offenders}. Every refusal in the bash half "
        "fires before the Python half runs, so anything it creates is created before the run "
        "has decided whether to proceed."
    )


# THE SWEEP, and the rule that keeps it complete. The sweep is layer 5 — one case per refusal,
# each asserting the whole fixture world is byte-identical afterwards. What makes it more than
# "two more tests that pass" is the coverage rule below it, which reads the refusals out of
# launcher.sh: a refusal with no case here is a failing test, not a silent gap.


def _fix_card_without_product_path(run):
    run.project("example-product", card="# example-product\n\n**Languages:** pylang\n**Package slug:** thing\n**Behave:** none — a test card\n")


def _fix_nothing(run):
    return None


def _fix_no_languages(run):
    run.project("example-product", languages=None)
    run.sdd("products/thing")


def _card_with_no_sdd(run, **card):
    """A product folder with no `docs/`, a card and one language tree that would place a file."""
    run.project("example-product", **{"slug": "examplepkg", **card})
    run.tree("pylang", files={"main.py": "print(1)\n"})
    product = run.product_root()
    product.mkdir(parents=True, exist_ok=True)
    return product


def _sdd_path(run):
    return run.product_root() / "docs" / "SDD.md"


def _template_line(card: str, label: str) -> str:
    return next(line for line in card.splitlines() if line.startswith(f"**{label}:**"))


def test_a_card_from_the_template_with_its_language_roots_line_untouched_places_the_frame_at_the_root(
    run,
):
    committed = Path(__file__).resolve().parents[3] / "templates" / "project_template.md"
    template = committed.read_text(encoding="utf-8")
    filled = {
        "products/<product-dir>   ": "products/thing   ",
        "**Package slug:** <slug>": "**Package slug:** examplepkg",
        "**Languages:** <blank>": "**Languages:** pylang",
        "**Behave:** behave | none — <reason>": "**Behave:** none — a test card",
    }
    card = template
    for stamped, value in filled.items():
        assert stamped in card, stamped
        card = card.replace(stamped, value, 1)
    assert _template_line(card, "Language roots") == _template_line(template, "Language roots")
    run.project("example-product", card=card)
    run.tree("pylang", files={"main.py": "print(1)\n"})
    product = run.product_root()
    product.mkdir(parents=True, exist_ok=True)

    result = run("example-product")

    assert result.returncode == 0, result.stderr
    assert (product / "main.py").read_text() == "print(1)\n"


@pytest.mark.parametrize("placeholder", ["<blank>", "none"])
def test_a_placeholder_language_roots_value_is_refused_on_a_card_with_no_sdd(run, placeholder):
    product = _card_with_no_sdd(run, roots=placeholder)

    result = run("example-product")

    assert result.returncode == 1, result.stderr
    assert "not a `<language>=<path>` pair" in result.stderr
    assert _files_under(product) == set()


def _fix_sdd_is_a_directory(run):
    _card_with_no_sdd(run)
    _sdd_path(run).mkdir(parents=True)


def _fix_sdd_is_a_dangling_link(run):
    _card_with_no_sdd(run)
    _sdd_path(run).parent.mkdir()
    _sdd_path(run).symlink_to("nowhere.md")


def _fix_sdd_is_a_link_through_a_file(run):
    product = _card_with_no_sdd(run)
    (product / "notes").write_text("a file\n")
    _sdd_path(run).parent.mkdir()
    _sdd_path(run).symlink_to("../notes/SDD.md")


def _fix_sdd_is_a_looping_link(run):
    _card_with_no_sdd(run)
    _sdd_path(run).parent.mkdir()
    _sdd_path(run).symlink_to("SDD.md")


def _fix_docs_is_a_file(run):
    product = _card_with_no_sdd(run)
    (product / "docs").write_text("a file\n")


def _fix_docs_is_a_dangling_link(run):
    product = _card_with_no_sdd(run)
    (product / "docs").symlink_to("nowhere")


def _fix_docs_is_a_looping_link(run):
    product = _card_with_no_sdd(run)
    (product / "docs").symlink_to("docs")


def _fix_docs_is_a_link_through_a_file(run):
    product = _card_with_no_sdd(run)
    (product / "notes").write_text("a file\n")
    (product / "docs").symlink_to("notes/docs")


def _fix_docs_is_a_link_to_a_file(run):
    product = _card_with_no_sdd(run)
    (product / "notes").write_text("a file\n")
    (product / "docs").symlink_to("notes")


def _fix_docs_is_a_pipe(run):
    os.mkfifo(_card_with_no_sdd(run) / "docs")


def _fix_docs_is_a_link_to_a_pipe(run):
    product = _card_with_no_sdd(run)
    os.mkfifo(product / "pipe")
    (product / "docs").symlink_to("pipe")


def _fix_docs_is_a_link_to_a_device(run):
    (_card_with_no_sdd(run) / "docs").symlink_to(os.devnull)


def _fix_docs_is_a_link_with_a_name_too_long(run):
    """A link the system cannot follow for a reason that is neither absence nor a loop."""
    (_card_with_no_sdd(run) / "docs").symlink_to("x" * 300)


def _fix_sdd_is_a_pipe(run):
    _card_with_no_sdd(run)
    _sdd_path(run).parent.mkdir()
    os.mkfifo(_sdd_path(run))


def _fix_product_path_is_a_file(run):
    run.project("example-product", slug="examplepkg")
    run.tree("pylang", files={"main.py": "print(1)\n"})
    run.product_root().parent.mkdir(parents=True)
    run.product_root().write_text("a file\n")


def _fix_product_path_is_a_link_to_a_file(run):
    run.project("example-product", slug="examplepkg")
    run.tree("pylang", files={"main.py": "print(1)\n"})
    run.product_root().parent.mkdir(parents=True)
    run.product_root().with_name("notes").write_text("a file\n")
    run.product_root().symlink_to("notes")


def _fix_empty_product_path_line(run):
    run.project("example-product", product_path="")


def _fix_no_sdd_and_no_product_folder(run):
    run.project("example-product", slug="examplepkg")
    run.tree("pylang", files={"main.py": "print(1)\n"})


def _fix_no_sdd_and_no_package_slug(run):
    _card_with_no_sdd(run, slug=None)


def _fix_no_sdd_and_a_root_that_is_not_a_pair(run):
    _card_with_no_sdd(run, roots="pylang")


def _fix_no_sdd_and_a_root_for_an_undeclared_language(run):
    _card_with_no_sdd(run, roots="rustlang=x")


def _fix_no_sdd_and_a_language_without_a_tree(run):
    _card_with_no_sdd(run, languages="pylang, ghostlang")


def _fix_sdd_without_section_3(run):
    run.project("example-product", languages="pylang")
    run.sdd("products/thing", no_section=True)
    run.tree("pylang", files={"main.py": "print(1)\n"})


def _fix_sdd_section_3_without_a_table(run):
    run.project("example-product", languages="pylang")
    run.sdd("products/thing", no_table=True)
    run.tree("pylang", files={"main.py": "print(1)\n"})


def _fix_unfilled_parts_table(run):
    run.project("example-product", languages="pylang", slug="examplepkg")
    run.sdd("products/thing", rows=(("<slug>", "<the module this part belongs to>"),))
    run.tree("pylang", files={"main.py": "print(1)\n"})


def _fix_no_package_slug(run):
    run.project("example-product", languages="pylang", slug=None)
    run.sdd("products/thing")
    run.tree("pylang", files={"main.py": "print(1)\n"})


def _fix_lives_in_is_prose(run):
    run.project("example-product", languages="pylang", slug="examplepkg")
    run.sdd("products/thing", rows=(("sync-reader", "`core`, behind the **Sync port**"),))
    run.tree("pylang", files={"main.py": "print(1)\n"})


def _fix_lives_in_escapes_the_product(run):
    run.project("example-product", languages="pylang", slug="examplepkg")
    run.sdd("products/thing", rows=(("escapee", "../../elsewhere"),))
    run.tree("pylang", files={"main.py": "print(1)\n"})


def _fix_part_slug_is_not_a_slug(run):
    run.project("example-product", languages="pylang", slug="examplepkg")
    run.sdd("products/thing", rows=(("P-1", "src"),))
    run.tree("pylang", files={"main.py": "print(1)\n"})


def _fix_language_without_a_tree(run):
    run.project("example-product", languages="ghostlang", slug="examplepkg")
    run.sdd("products/thing")


def _fix_a_good_language_then_one_without_a_tree(run):
    """The mid-loop refusal M6 exposed: the first language is fully planned and would have been
    written under a write-as-you-go launcher before the second language is even looked at."""
    run.project("example-product", languages="goodlang, ghostlang", slug="examplepkg")
    run.sdd("products/thing")
    run.tree("goodlang", files={"main.py": "print(1)\n", "src/app.py": "print(2)\n"})
