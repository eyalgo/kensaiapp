#!/usr/bin/env bash
#
# launcher.sh (product-skeleton) — the owner-run command that gives a product its skeleton,
# deterministically, from its project card and, where the product has one, its SDD. No AI runs
# here.
#
# Version: 2.7.1 — the commit builder moves to the entrypoints layer
# Version: 2.7.0 — apply one rule for instance-root and refuse stray launcher arguments
# Version: 2.6.0 — code-quality measurement for every supported language
# Version: 2.5.1 — The product skeleton launcher's header now says only what its refusals do
# Version: 2.5.0 — the product skeleton refuses a Rust crate unit at the product root and a unit cell ending in a dot segment, and writes nothing
# Version: 2.4.0 — the product skeleton refuses a Rust binary crate unit at the product root and writes nothing
# Version: 2.3.0 — the product skeleton places a Rust binary crate for a units table that names one
# Version: 2.2.1 — seal: a product's shell gets a unit tier and the skeleton launcher places a Shell frame
# Version: 2.2.0 — the product-skeleton launcher refuses a Product path: naming a file when it is written with trailing slashes
# Version: 2.1.0 — the product-skeleton launcher's refusals say what stands in the way
# Version: 2.0.0 — the skeleton launcher builds a product with no SDD from its card alone, moves under core/tools/kensai/, and gives a product in its own repository the changelog union rule
# Version: 1.11.0 — the Definition of Done becomes the finish line
# Version: 1.10.0 — Agari becomes Definition of Done (DoD)
# Version: 1.9.2 — launchers run on the locked Python
# Version: 1.9.1 — the idea cut reads the owner's words, not its own — a checked brief, a report beside it, back in the Principal PM group, no launcher
# Version: 1.9.0 — re-running the card leaves a built product's code alone — the skeleton places a frame whole or not at all
# Version: 1.8.3 — each prompt one skill reads moves under that skill as prompts/rich.md
# Version: 1.8.2 — the neutrality check reads fixtures and .claude/, declares platform names, and repairs fixture hits itself; the ratify launcher is deleted
# Version: 1.8.1 — seeds-from-product-docs launches through the skill launcher from its launcher.md, and its dedicated launcher is removed
# Version: 1.8.0 — the skeleton launcher anchors ignore patterns as git does; two tree-doc contradictions the Swift run found are closed
# Version: 1.7.2 — Swift joins the language family — a packet under the registry and a starter tree the skeleton launcher copies, twice blind-audited
# Version: 1.7.1 — the first refactor sweep of core/launchers: four behaviour-neutral packets and its report
# Version: 1.7.0 — a run keeps the version it started on — every launcher enters a pin of core/, .claude/ and skills/
# Version: 1.6.0 — product-skeleton builds each unit from the SDD's language and kind
# Version: 1.5.0 — a launcher may live nested under core/launchers/development/, and its reach resolves <CORE> from its own location instead of counting folders
# Version: 1.4.0 — the setup step exists: a product's settled documents write its card and README, then the skeleton lands where the card says
# Version: 1.3.1 — the vendored layer names no product, and the rule that licensed it is gone
# Version: 1.3.0 — the run commits what it wrote, through the one builder
#   <CORE>/tools/kensai/entrypoints/product-skeleton/. It moved here from the owner-run launcher
#   folder, <CORE>/launchers/, where its folder had the same name, by rule 1 of
#   <CORE>/tools/unmoved_modules.md: a module leaves that queue by moving under
#   <CORE>/tools/kensai/ or <CORE>/tools/testing/, with nothing left at the old path. The folder
#   keeps the name, so every start-of-run check that keys on `product-skeleton` still finds it.
#
# THE MODEL, AND THE ONE PLACE THIS DIVERGES FROM EVERY SIBLING
#   The argument surface and card resolution follow the shape the `seeds-from-product-docs`
#   launcher had until it was removed on 2026-09-25, the skill launching through
#   `core/launchers/skill/`: one positional that is a PROJECT
#   NAME (a path is refused, the exact inverse of the bare-word rule the `seeds-from-idea`
#   launcher held until it was removed on 2026-10-24),
#   `--instance-root <dir>` accepted first, `--dry-run`, the project card resolved through
#   `system/projects/<project>/project.md`, and its `Product path:` line read through the trailing
#   HTML comment exactly as every sibling reads it.
#
#   THE DIVERGENCE, AND IT IS THE WHOLE DESIGN DIFFERENCE: every sibling launcher SPAWNS A MODEL —
#   a fixed `claude --bg` prompt, an `--agent` seat, a completion watcher. This one spawns nothing.
#   It is a copier: it reads the project's card and, where the product has one, its settled SDD,
#   copies the language trees `core/templates/skeleton-templates/` already carries, materializes
#   each unit the SDD's § 3 names according to its Language and Kind, commits that through
#   `<CORE>/tools/kensai/entrypoints/commit_builder/commit_builder.py`, and exits. A pre-units SDD retains the original
#   one-directory-per-part behavior. A product with no SDD gets its language frames from the card
#   alone, and no part directory. No `claude`, no `--agent`, no `--permission-mode`, no prompt, and
#   therefore no completion watcher and no `--keep-awake` — the commit is the one thing it does that
#   a sibling's agent would have done for itself, and it carries `Surface: product-skeleton` with no
#   `Co-Authored-By:` to say so.
#
# WHY A LAUNCHER, EVEN WITH NO MODEL BEHIND IT
#   The owner's own ruling (2026-09-02): "after `foundation` is done, I run a launcher that creates
#   the skeleton. no AI." The job is the same for every product — copy the language frame, lay out
#   the parts the SDD already named — so it belongs to a deterministic command the owner runs, not
#   to a seat's judgment. `skills/principal-pm/.claude/skills/seeds-from-product-docs/prompts/rich.md` § *Before you cut — the
#   skeleton is not yours* already sends the owner here.
#
# WHERE THE THREE INPUTS LIVE
#   - The project card (`system/projects/<project>/project.md`) supplies `Languages:` (which trees
#     to copy) and `Package slug:` (the `__PROJECT__` substitution value, except for a tree placed
#     at an SDD unit below the product root, where the value is the unit's last path segment; at a
#     `binary crate` unit `__PROJECT__-app` takes that segment and `__PROJECT__` stays the slug). A
#     `package` unit at the empty Unit cell takes the slug. A Rust `crate` or `binary crate` unit at
#     the product root is refused before anything is written, and so is a `crate`, `binary crate` or
#     `package` unit whose Unit cell ends in a `.` segment (below). So every crate or package placed
#     at a unit below the root is named for a real path segment.
#   - The product's `docs/SDD.md` § 3, when the product has one, supplies the parts and units
#     tables — each unit's path, language and kind say what the launcher creates.
#     `sdd_template.md` § 3 states explicitly: "Both tables are read by a
#     tool, not only by a person... That is why the shape below is fixed rather than left to the
#     run."
#   - `core/templates/skeleton-templates/<language>/` supplies the tree itself, matched with the
#     card's spelling LOWERCASED — the trees are lowercase and a card spells the language in prose.
#     Each of the six language folders holds a tree. A language folder holding only its own
#     `README.md` is still skipped, and the skip is reported, rather than copied or refused.
#
# A PRODUCT WITH NO SDD IS BUILT FROM THE CARD ALONE
#   When nothing sits at the product's `docs/SDD.md`, there is no § 3 to read, and the card decides
#   by itself. Each declared language's frame goes at the folder the card's `Language roots:` names
#   for that language, or at the product root where the card names none. No part directory is
#   made, because only an SDD names parts. Every rule below holds the same way: nothing is
#   overwritten, a frame is placed whole or not at all, and `.gitignore` is combined.
#
#   ONLY "NOTHING IS THERE" READS AS NO SDD. A directory, a link that leads to nothing or loops, a
#   `docs` that is not a folder, or a folder on the way that cannot be searched is refused with the
#   path named, never read as a missing SDD. A `Product path:` that names no folder is refused too,
#   because building would create the folder wherever the card points.
#
# IT NEVER OVERWRITES
#   A file or directory the launcher would create that already exists in the product is left alone
#   and reported. Re-running against a product that already has its skeleton is safe. The same
#   guarantee holds BETWEEN two declared languages: five of the six trees carry a `.gitignore` of
#   their own, so on a multi-language product the first language on the card places the shared path
#   and every later one is skipped and reported — never a silent replacement of what this same run
#   has just written.
#
#   AND A FRAME IS PLACED WHOLE OR NOT AT ALL AGAINST WHAT THE PRODUCT ALREADY HOLDS. Each tree
#   placed at one spot (a language root, a unit of the SDD's units table, or a language's
#   product-level tree) is one frame. When any of its files other than a `.gitkeep` already sits at
#   its destination, the frame was placed before or code was built over it, so none of its files
#   are placed and the frame is reported as already built. A `.gitkeep` does not count, because
#   trees share them. Within one run, two trees claiming the same path still follow the rule below:
#   the first wins. A per-file guard is not enough: measured
#   2026-10-14 on a built product, it placed `src/main.rs` beside a library crate's `src/lib.rs`,
#   which made the crate a binary and failed the build, and placed Swift sources for targets the
#   package did not declare. A unit the SDD adds later still gets its frame, because nothing of it
#   is there yet.
#
#   ONE FILE IS EXEMPT, AND IT IS THE ONLY ONE: `.gitignore`. It is not a frame the product might
#   already have its own version of — it is the list of what a language's toolchain generates, so a
#   product that declares the language needs every entry of it whether or not a file already sits at
#   that path. Skipping it is correct by the rule above and wrong in fact: measured 2026-09-03 on
#   the first two live runs, one product gained Rust and was left with no `/target`, the other
#   gained JavaScript and was left with no `node_modules/`, and both files were skipped exactly as
#   designed.
#   The same loss hit a product with NO `.gitignore`, where the first tree placed its file and every
#   later tree's was dropped as a collision.
#
#   SO IT IS COMBINED, NOT REPLACED. The product's own file is kept whole and leads, byte for byte;
#   each declared language's missing entries follow in card order under a block naming where they
#   came from. An entry already present contributes nothing, so a re-run leaves the file byte for
#   byte as it was, and a comment in a tree's file does not travel — it describes that tree, not the
#   product's file. Nothing is ever removed or reordered. The owner's call, 2026-09-03.
#
# A PRODUCT THAT IS ITS OWN REPOSITORY GETS THE UNION RULE FOR ITS CHANGELOG
#   Every changelog merges by union, so that a merge keeps both sides' entries rather than
#   stopping on a conflict (`<CORE>/doctrine/setup/kensaiapp_structure.md`
#   § *The changelog*). A product inside the instance's repository is covered by the instance
#   root's own `.gitattributes`, so it gets none from here. A product whose folder is the top of a git repository other than the instance
#   root's is out of that file's reach, because git reads attributes only from the repository a
#   file belongs to. On such a product every real run that is not refused leaves the folder's
#   `.gitattributes` holding `CHANGELOG.md merge=union`, whether or not any frame was placed. A
#   folder below the top of another repository, or in no repository at all, gets none: it is not a
#   repository of its own.
#
#   IT IS COMBINED, LIKE .gitignore, AND FOR THE SAME REASON. The product's lines are its own, and
#   the rule is one line every external product needs whatever else the file holds. So the
#   product's file is kept whole and first, and a comment line and the rule follow it. A file that
#   already holds the rule is left byte for byte as it was, so a re-run changes nothing. Its output
#   lines begin with neither `file:` nor `dir:`, so `product-card`, which runs the real skeleton
#   only when the dry run lists such a line, decides exactly as it did before.
#
# A PART DIRECTORY CARRIES A .gitkeep, BECAUSE GIT HOLDS NO EMPTY DIRECTORY
#   A part is named in the SDD before any of its code exists, so every directory this launcher
#   creates from § 3 is empty by construction — and git stores no empty directory. Without a file
#   in it, the whole point of reading § 3 evaporates at the owner's first `git add`: measured
#   2026-09-03 on the first two live runs, where 20 of 21 part directories were invisible to
#   `git status --untracked-files=all` across the two products. The language trees already answer
#   this the same way — seven `.gitkeep` files between them — so the parts take the tree's answer
#   rather than a second one.
#
#   ONLY WHERE IT IS NEEDED. A part directory that already holds something is tracked by that
#   content and gets no marker; one this run is about to write a file into gets none either. An
#   existing but empty part directory DOES get one, so a product whose skeleton predates this
#   behaviour is repaired by re-running rather than by hand.
#
# THE THREE REFUSALS THAT FIRE BEFORE ANYTHING IS WRITTEN
#   No `Languages:` line, a `docs/SDD.md` that cannot be read as the SDD, or an SDD whose § 3 has no
#   parts table — each is a refusal, never a partial write. This launcher extends the same guarantee
#   to every other refusal it can raise (an unregistered language, a malformed part slug, a `Lives
#   in` cell that is not a path, a Rust `binary crate` unit at the product root, a Rust `crate` unit
#   at the product root, a `crate`, `binary crate` or `package` unit whose Unit cell ends in a `.`
#   segment, a `Product path:` that names a file, a product folder that is not there on a product
#   with no SDD, and, on a product that is its own repository, a `.gitattributes` path that is not a
#   file, or a `.gitattributes` file the run cannot read, or cannot write when it would write it):
#   everything is validated and planned before the first byte is written, real run or `--dry-run`
#   alike.
#
#   A RUST CRATE OR BINARY CRATE UNIT AT THE PRODUCT ROOT IS REFUSED, NOT PLACED. A unit is at the
#   product root when its Unit cell, with any leading or trailing `/` dropped, is empty or made only
#   of `.` segments. The Rust tree makes the root `Cargo.toml` the workspace's virtual manifest, a
#   `[workspace]` table and no `[package]` table. A crate at the root would need its `[package]`
#   table in that same file, so no placement there can be whole. The run exits non-zero and writes
#   nothing. A table that names a Rust `binary crate` unit at the product root does not get the root
#   `crate` refusal above or the `.`-segment refusal below. Its own refusal comes after the table's
#   other checks, so a table that fails one of those first, such as one with a `Lives in` cell `x y`
#   or one that names no Rust `crate` unit, gets that refusal instead.
#
#   A CRATE, BINARY CRATE OR PACKAGE UNIT WHOSE UNIT CELL ENDS IN A `.` SEGMENT IS REFUSED TOO, IN
#   ANY LANGUAGE. A cell ends in a `.` segment when its last `/`-separated segment, with any
#   trailing `/` dropped, is `.`, as `app/.` and `./.` do. The launcher names the package it places
#   at a unit after that last segment, and `.` is not a name. The run exits non-zero and writes
#   nothing. A table holding both kinds of fault gets the root refusal above, unless a check that
#   runs ahead of that refusal fails first. A `module root` or `directory` unit names no package, so
#   at such a cell it is placed as at the cell without the `.`. In a table that passes the run's
#   other checks, a Rust `crate` unit below the root, under `crates/` or outside it, at a cell that
#   does not end in a `.` segment, takes its frame at its own path. So does a Rust `binary crate`
#   unit there when the table also names a Rust `crate` unit. With none, the run refuses the
#   `binary crate` unit and writes nothing.
#
# IT DOES NOT INSPECT WHAT IT COPIES, AND THAT IS DELIBERATE
#   It substitutes tokens and copies the rest byte for byte; the one other rewrite is the library
#   dependency line of a `binary crate` unit's manifest. It used to also scan each copied
#   file for a placeholder-shaped token it did not know and refuse the run — but the trees are
#   OURS, vendored under `<CORE>/templates/skeleton-templates/`, so that scan checked our own
#   artifacts on the owner's machine at copy time, which is the last moment anything can be done
#   about it and long after the bad tree shipped. It is now a test over the trees themselves
#   (`<CORE>/tools/test_skeleton_trees.py`), which runs in CI, knows which files are code and
#   which are markup, and cannot refuse anyone's `Vec<String>`, `<head>` or `__name__`.
#
# TEMPLATES ROOT, AND WHY IT IS OVERRIDABLE
#   This script lives under `<CORE>/tools/kensai/entrypoints/product-skeleton/`, shared across
#   every instance that binds `<CORE>` — so it resolves the
#   templates root from ITS OWN location via CORE_DIR (a prefix strip at the `/tools/kensai/`
#   boundary, not a fixed number of parent steps), never from the caller's instance root, which
#   may not be the instance this exact file was vendored into.
#   `LAUNCH_PRODUCT_SKELETON_TEMPLATES_ROOT` overrides it — unlike `<CORE>` itself, a suite that
#   builds its own fake trees (rather than reading the real, ever-changing ones) needs a seam to
#   stand a fixture tree in the real one's place, the same reason `$WATCHER` is overridable on every
#   sibling launcher that spawns one.
#
# USAGE
#   <CORE>/tools/kensai/entrypoints/product-skeleton/launcher.sh <project> [--dry-run]
#            (run from the instance root)
#     <project>     a project under system/projects/<project>/ — a NAME, never a path.
#     --dry-run     print everything the run would create (every file, every directory) and create
#                   nothing; every refusal still fires under it.
#     --instance-root <dir>   override the instance root (default: cwd); must come first
#   The one positional is required. Anything after it that is not a known flag is REFUSED, never
#   silently ignored, and every refusal happens before anything is created.
#
set -euo pipefail

# --- resolve this script's own location and the shared CORE via CORE_DIR -----------
#   Under <CORE>/tools/kensai/entrypoints/product-skeleton/ — the templates root this launcher
#   reads lives at <CORE>/templates/skeleton-templates: CORE_DIR resolves it from this folder's own
#   location, cut at the /tools/kensai/ boundary, never through the instance root.
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"   # <CORE>/tools/kensai/entrypoints/product-skeleton
CORE_DIR="${SCRIPT_DIR%/tools/kensai/*}"
[ "$CORE_DIR" != "$SCRIPT_DIR" ] || { echo "product-skeleton: no /tools/kensai/ ancestor above $SCRIPT_DIR — refusing to guess <CORE>" >&2; exit 1; }
SCRIPT_PATH="$SCRIPT_DIR/$(basename "${BASH_SOURCE[0]}")"
# shellcheck source=/dev/null
source "$CORE_DIR/tools/pin_run.sh"
pin_enter "$CORE_DIR" "$SCRIPT_PATH" "$@" || exit $?
TEMPLATES_ROOT="${LAUNCH_PRODUCT_SKELETON_TEMPLATES_ROOT:-$CORE_DIR/templates/skeleton-templates}"
GIT="${LAUNCH_PRODUCT_SKELETON_GIT:-git}"

# Project cards resolve under the instance root selected by pin_instance_root.
source "$CORE_DIR/tools/kensai/domain/pin_arguments.sh"
pin_instance_root product-skeleton "$@" || exit 1   # sets INSTANCE_ROOT, absolute, and stands in it
shift "$PIN_INSTANCE_ROOT_TAKEN"

die() { echo "product-skeleton: $*" >&2; exit 1; }

usage="usage: <CORE>/tools/kensai/entrypoints/product-skeleton/launcher.sh <project> [--dry-run]"

# --- args --------------------------------------------------------------------------
#   One positional: the project name. Everything after it that is not a known flag is REFUSED,
#   never silently ignored — a caller cannot append prose to what this run acts on.
project="${1:-}"
case "$project" in
  ""|--*) die "$usage
    <project> is required — a project under system/projects/<project>/" ;;
esac
shift

# A path-shaped positional is refused outright — this launcher takes a PROJECT NAME, and every
# file it reads is derived from it (system/projects/<project>/project.md), never typed directly.
case "$project" in
  */*|.*) die "'$project' looks like a path — this launcher takes a PROJECT NAME, and the files it
    reads are derived from it (system/projects/<project>/project.md), never typed directly. $usage" ;;
esac

dry_run=""
for arg in "$@"; do
  case "$arg" in
    --dry-run) dry_run=1 ;;
    *) die "unknown argument: $arg - this launcher takes only the project name and --dry-run. $usage" ;;
  esac
done

# --- the project must resolve --------------------------------------------------------
project_md="$INSTANCE_ROOT/system/projects/$project/project.md"
[ -f "$project_md" ] || die "no project card at $project_md (is '$project' a real project?)"

# --- resolve the Product path (strip the '**Product path:**' label + trailing comment) ----------
#   A card with no Product path: line is a refusal, and so is a line whose value is empty. The line
#   is the only place the card names the product's folder, which is where the skeleton lands. The
#   two cases get their own words, because a card that has the line must not be told it has none. A
#   value that is only a trailing HTML comment counts as empty.
grep -qE '^\*\*Product path:\*\*' "$project_md" \
  || die "no 'Product path:' line in $project_md — the product's folder, where the skeleton lands, is named only by that line, so this run cannot proceed without one"
raw_path="$(grep -m1 -E '^\*\*Product path:\*\*' "$project_md" \
  | sed -E 's/^\*\*Product path:\*\*[[:space:]]*//; s/[[:space:]]*<!--.*$//; s/[[:space:]]*$//' || true)"
[ -n "$raw_path" ] || die "the 'Product path:' line in $project_md is empty — the product's folder, where the skeleton lands, is named only by that line, so this run cannot proceed without a value"

case "$raw_path" in
  "~"/*) product_path="${HOME}/${raw_path#\~/}" ;;
  /*)    product_path="$raw_path" ;;
  *)     product_path="$INSTANCE_ROOT/$raw_path" ;;
esac

echo "Project:   $project"
echo "Product:   $product_path"

# --- is the product its own repository, apart from the instance's? -------------------------------
#   Only such a product is given the changelog union rule: the instance root's own .gitattributes
#   covers what lies in the instance's repository. External means the product folder is the top of a
#   repository, and its common git directory is not the instance's, which a linked worktree of the
#   instance's repository shares. Folders are compared as files (-ef), so a link or another spelling
#   of the same folder is still that folder. A folder in no repository is an answer, never an exit.
#   These are reads, and the Python half is handed the answer because it starts no process.
external=0
product_top="$("$GIT" -C "$product_path" rev-parse --show-toplevel 2>/dev/null || true)"
if [ -n "$product_top" ] && [ "$product_top" -ef "$product_path" ]; then
  product_common="$("$GIT" -C "$product_path" rev-parse --path-format=absolute --git-common-dir 2>/dev/null || true)"
  instance_common="$("$GIT" -C "$INSTANCE_ROOT" rev-parse --path-format=absolute --git-common-dir 2>/dev/null || true)"
  [ "$product_common" -ef "$instance_common" ] || external=1
fi

# --- everything past this point is deterministic file work, no model, no process spawn ----------
#   The heredoc reads the card, parses the SDD's § 3 tables, raises the refusals, holds the
#   never-overwrite guard, writes, and lists under --dry-run. What one tree places at one spot is
#   decided by kensai.domain.skeleton_plan, which reads through kensai.adapters.skeleton_sources;
#   both are imported from the tools folder of the <CORE> this launch runs.
#   WHAT COMES BACK, AND WHY IT COMES BACK ON STDOUT. The commit below needs the exact set of paths
#   the Python half wrote. It arrives as marker-prefixed lines in the captured output rather than
#   through a temp file, because the bash half is forbidden from touching the filesystem at all
#   (test_the_bash_half_creates_nothing_before_the_python_half_is_reached) — a refusal must leave
#   nothing behind, and a scratch file created before the Python half has decided is exactly that.
{
"$CORE_DIR/tools/locked_python.sh" - "$INSTANCE_ROOT" "$product_path" "$project_md" "$TEMPLATES_ROOT" "${dry_run:-0}" "$CORE_DIR/tools" "$external" <<'PYEOF'
from __future__ import annotations

import sys

instance_root, product_path, project_md, templates_root, dry_run_flag, tools_dir = sys.argv[1:7]
dry_run = dry_run_flag == "1"
external = sys.argv[7] == "1"

# A script on stdin has the caller's folder first on the import path, and that is the instance
# root here. The handed tools folder takes its place, so no file of the instance's own answers for
# an import below.
sys.path[:] = [tools_dir, *(entry for entry in sys.path if entry)]

import errno
import os
import re
import stat
from collections.abc import Callable
from typing import NoReturn

from kensai.adapters.skeleton_sources import DiskSkeletonSources
from kensai.domain.skeleton_plan import (
    UNION_RULE,
    Frame,
    FrameOutcome,
    FramePlanner,
    FrameShapeError,
    UnitKind,
    legacy_crate_tree,
    union_rule_text,
)
from kensai.domain.skeleton_unit_paths import (
    ends_in_dot_segment,
    is_rust_unit_at_the_root,
)


def die(msg: str) -> NoReturn:
    print(f"product-skeleton: {msg}", file=sys.stderr)
    sys.exit(1)


def read_field(text: str, name: str) -> str | None:
    """`**<name>:** <value>` — strips a trailing `<!-- -->` comment, exactly as the launcher's own
    Product path: read does in the bash half above. Absent line or empty value -> None."""
    m = re.search(rf"^\*\*{re.escape(name)}:\*\*[ \t]*(.*)$", text, re.MULTILINE)
    if not m:
        return None
    val = re.sub(r"[ \t]*<!--.*$", "", m.group(1)).strip()
    return val or None


def section_three_lines(sdd_text: str) -> list[str] | None:
    """The lines of the SDD's section 3, from its heading up to the next level-two heading or the
    end of the text. None when section 3 is not found. Both table parsers read through this."""
    m = re.search(r"^## 3\.", sdd_text, re.MULTILINE)
    if not m:
        return None
    start = m.start()
    m2 = re.search(r"^## ", sdd_text[start + 1 :], re.MULTILINE)
    end = start + 1 + m2.start() if m2 else len(sdd_text)
    return sdd_text[start:end].splitlines()


def parse_parts_table(sdd_text: str) -> list[tuple[str, str]] | None:
    """`## 3. The parts, and the seams between them` — return [(part_slug, lives_in), ...] from the
    **parts** table specifically (identified by a header carrying both `Part` and `Lives in`, which
    distinguishes it from the seams table beside it). None when § 3 itself is not found."""
    lines = section_three_lines(sdd_text)
    if lines is None:
        return None
    i = 0
    while i < len(lines):
        line = lines[i].strip()
        if line.startswith("|") and "Part" in line and "Lives in" in line:
            header_cells = [c.strip() for c in line.strip("|").split("|")]
            part_idx = lives_idx = None
            for idx, cell in enumerate(header_cells):
                bare = cell.strip("`* ").lower()
                if bare == "part":
                    part_idx = idx
                if "lives in" in cell.lower():
                    lives_idx = idx
            if part_idx is None or lives_idx is None:
                i += 1
                continue
            j = i + 1
            if j < len(lines) and re.match(r"^\|[\s:|-]+\|?$", lines[j].strip()):
                j += 1
            rows = []
            while j < len(lines) and lines[j].strip().startswith("|"):
                cells = [c.strip() for c in lines[j].strip().strip("|").split("|")]
                if len(cells) > max(part_idx, lives_idx):
                    part = cells[part_idx].strip("`").strip()
                    lives = cells[lives_idx].strip("`").strip()
                    if part:
                        rows.append((part, lives))
                j += 1
            return rows
        i += 1
    return None


def parse_units_table(sdd_text: str) -> list[tuple[str, ...]] | None:
    """Return the fixed § 3 units table, or None for a pre-units SDD."""
    lines = section_three_lines(sdd_text)
    if lines is None:
        return None
    for i, raw in enumerate(lines):
        if not raw.strip().startswith("|"):
            continue
        headers = [cell.strip("`* ").lower() for cell in raw.strip().strip("|").split("|")]
        if headers != ["unit", "language", "kind"]:
            continue
        j = i + 1
        if j < len(lines) and re.match(r"^\|[\s:|-]+\|?$", lines[j].strip()):
            j += 1
        rows = []
        while j < len(lines) and lines[j].strip().startswith("|"):
            cells = [cell.strip().strip("`").strip() for cell in lines[j].strip().strip("|").split("|")]
            if len(cells) >= 3 and (cells[0] or cells[1] or cells[2]):
                rows.append(tuple(cells[:3]))
            j += 1
        return rows
    return None


def look_up_file(
    path: str,
    *,
    lstat: Callable[[str], os.stat_result],
    follow: Callable[[str], os.stat_result],
) -> tuple[bool, str | None]:
    """`(present, what_is_there)` for a path this run reads as a file. `present` is False only when
    the lookup reports no such file; `what_is_there` says what stands in the way when something is
    present that is neither a file nor a link to one."""
    try:
        entry = lstat(path)
    except FileNotFoundError:
        return False, None
    except PermissionError:
        return True, "a folder on the way to it cannot be searched"
    except OSError as error:
        return True, f"it cannot be looked up ({error.strerror})"
    if stat.S_ISLNK(entry.st_mode):
        try:
            entry = follow(path)
        except (FileNotFoundError, NotADirectoryError):
            return True, "a link is here, and it leads to nothing"
        except PermissionError:
            return True, "a folder on the way to it cannot be searched"
        except OSError as error:
            if error.errno == errno.ELOOP:
                return True, "a link is here, and it loops"
            return True, f"it cannot be looked up ({error.strerror})"
    if stat.S_ISDIR(entry.st_mode):
        return True, "a directory is here, not a file"
    if not stat.S_ISREG(entry.st_mode):
        return True, "something other than a file is here"
    return True, None


def what_stands_at_docs(
    path: str,
    *,
    lstat: Callable[[str], os.stat_result],
    follow: Callable[[str], os.stat_result],
) -> str:
    """The phrase for a `docs` that is there and is no folder. It raises no refusal."""
    entry = lstat(path)
    if stat.S_ISREG(entry.st_mode):
        return "docs is a file, not a folder"
    if stat.S_ISLNK(entry.st_mode):
        try:
            target = follow(path)
        except (FileNotFoundError, NotADirectoryError):
            return "docs is a link, and it leads to nothing"
        except OSError as error:
            if error.errno == errno.ELOOP:
                return "docs is a link, and it loops"
            # The link may well lead to a folder: nothing here established what it reaches.
            return "docs is a link, and it cannot be followed"
        if stat.S_ISREG(target.st_mode):
            return "docs is a link to a file, not a folder"
    return "docs is not a folder"


# --- the refusals, all before anything is written ---------------------------------------------
card_text = open(project_md, encoding="utf-8").read()

languages_raw = read_field(card_text, "Languages")
if not languages_raw:
    die(
        f"{project_md}: no 'Languages:' line — the skeleton launcher needs it to know which trees "
        "to copy"
    )
languages = [entry.strip() for entry in languages_raw.split(",") if entry.strip()]

# A link to a file counts. A link that leads to nothing or loops is no file, and is refused below.
# A trailing slash hides a file from isfile, so this check alone reads the path without any.
path_without_trailing_slashes = product_path.rstrip("/")
if os.path.isfile(path_without_trailing_slashes):
    die(
        f"{path_without_trailing_slashes}: a file is here, not a folder — Product path: in "
        f"{project_md} must name the product's folder. Correct it, and run again."
    )

sdd_path = os.path.join(product_path, "docs", "SDD.md")
sdd_present, sdd_obstacle = look_up_file(sdd_path, lstat=os.lstat, follow=os.stat)
# A `docs` that is there and is no folder blocks the path, and the lookup alone can report it as
# absence: a dangling `docs` link raises the same error a missing one does.
docs_path = os.path.dirname(sdd_path)
if os.path.lexists(docs_path) and not os.path.isdir(docs_path):
    sdd_present = True
    sdd_obstacle = what_stands_at_docs(docs_path, lstat=os.lstat, follow=os.stat)
if sdd_obstacle:
    die(
        f"{sdd_path}: {sdd_obstacle} — the skeleton launcher reads the SDD only from a file at "
        "this path, and builds from the card alone only when nothing is at this path"
    )
if not sdd_present and not os.path.isdir(product_path):
    die(
        f"{product_path}: not a folder — the product has no docs/SDD.md, so the skeleton launcher "
        "builds from the card inside this folder, and it creates no product folder itself. Make "
        f"the folder, or correct Product path: in {project_md}, and run again."
    )

# With no SDD there are no parts and no units table, so every language is placed as the card says.
parts = []
units = None
if sdd_present:
    sdd_text = open(sdd_path, encoding="utf-8").read()
    parts = parse_parts_table(sdd_text)
    if not parts:
        die(
            f"{sdd_path}: § 3 carries no parts table — the skeleton launcher reads it for the "
            "parts to create"
        )
    units = parse_units_table(sdd_text)

# An UNFILLED § 3 still parses. `sdd_template.md`'s own placeholder row is a well-formed table row,
# so "the table exists" is not the same question as "the table was written". Taken at face value it
# makes a directory literally named `<slug>` inside one named after a whole guidance sentence — on a
# product whose § 3 nobody has filled in. An angle-bracketed cell is the template still speaking.
#
# THIS CHECK NO LONGER DECIDES LEGALITY — IT ONLY DECIDES WHICH REFUSAL YOU GET. Both columns are
# whitelisted below (the slug immediately after this, `Lives in` further down), so anything this
# misses is still refused. What it buys is the message: "you have not filled in the template" is a
# different problem from "your slug is malformed", and it is fixed in a different place. Running
# first, it takes the rows it can name precisely and leaves the rest to the whitelist.
#
# Because it decides nothing, it matches ANYWHERE in a cell rather than over the whole of it. The
# fullmatch it used to do split the template's own row in two: `<slug>` was caught and `<slug>-unit`
# — the same unfilled row with one word typed into it — was not, and became a real directory. No
# legal value of either column can contain `<`, so widening this costs nothing it was protecting.
#
# This is the parts-table twin of the unknown-token test over the trees
# (`<CORE>/tools/test_skeleton_trees.py`): that one guards what is copied OUT of a tree, this one
# guards what is read IN from a document, and neither covers the other's ground.
placeholder_parts = [
    (slug, lives_in)
    for slug, lives_in in parts
    if re.search(r"<[^>]+>", slug) or re.search(r"<[^>]+>", lives_in or "")
]
if placeholder_parts:
    shown = ", ".join(f"`{slug}`" for slug, _ in placeholder_parts[:3])
    die(
        f"{sdd_path}: § 3's parts table still carries the template's placeholder rows ({shown}) — "
        "it parses, but nobody has filled it in. Write the product's real parts before running this, "
        "or the skeleton is named after the template rather than the design."
    )

# The part slug BECOMES A DIRECTORY NAME, verbatim, so its form is load-bearing in exactly the way
# `Lives in`'s is — and it is enforced the same way, by a stated legal shape with everything else
# refused. A blacklist here could only ever refuse the shapes someone thought to list: it caught the
# template's `<slug>` row and passed `P-1`, `the connect unit` and `Connect_Unit` straight through
# into real directories at exit 0.
#
# The shape is the template's, not this script's: `sdd_template.md` § 3 — "Lowercase letters and
# digits, single hyphens between them, and nothing else". Digits are in because the template states
# them; inventing a stricter shape than the contract states would refuse a legal SDD. What this
# CANNOT see is that a slug names a position rather than a thing — `P-1` is refused for its capital,
# but a lowercase `p-1` is a well-formed slug and passes. § 3 says so in the same paragraph: that
# half stays a rule for the author, not for this script.
#
# IT RUNS ON THE RAW CELL, AND IT SITS ABOVE THE `Package slug:` READ SO THAT IT CANNOT DO OTHERWISE
# — `substitute()` does not exist yet at this line. That asymmetry with `Lives in` (which IS checked
# substituted) is deliberate and follows the code: the part directory is built from the raw slug
# (`rel_dir = f"{lives_sub}/{slug}"`), never a substituted one, so a `__PROJECT__` in this column
# would land as a directory literally called `__PROJECT__-core`. `Lives in` may legitimately name a
# package after the product; the slug names a part, and no part is named after the whole product.
PART_SLUG_RE = re.compile(r"^[a-z0-9]+(?:-[a-z0-9]+)*$")
bad_slugs = [slug for slug, _lives_in in parts if not PART_SLUG_RE.fullmatch(slug)]
if bad_slugs:
    shown = "; ".join(repr(slug) for slug in bad_slugs[:3])
    die(
        f"{sdd_path}: § 3's `Part` column must be a slug — lowercase letters and digits in "
        f"kebab-case, single hyphens between them and nothing else. These are not ({shown}). "
        "A positional label (`P-1`, `C-3`), a capital, a space, an underscore, a dot, or a "
        "leftover `__PROJECT__` all fail here — the cell becomes a directory name exactly as "
        "written, and it is never substituted. The shape is stated in "
        "`core/templates/product-templates/sdd_template.md` § 3."
    )


# --- Package slug: supplies the __PROJECT__ substitution value -----------------------------------
package_slug = read_field(card_text, "Package slug")
if not package_slug:
    die(f"{project_md}: no 'Package slug:' line — it supplies the __PROJECT__ substitution value")


def substitute(text: str) -> str:
    return text.replace("__PROJECT__", package_slug)


# `Lives in` is JOINED TO A SLUG TO MAKE A REAL DIRECTORY, so its value form is load-bearing and
# this is the only place that can enforce it. A settled SDD written before the template fixed the
# form carries prose there — one real cell read "`app-core`, behind the **Sync port**", which
# becomes a directory of that name, punctuation and all, at exit 0. And a cell climbing out of the
# product root with `..` writes wherever it points, which is the same defect with a worse ending.
#
# A bare, product-root-relative path with no `..` and no leading `/`. Empty is fine and means the
# part sits at the product root. Anything else is refused with the cell shown, because the fix is
# in the SDD and the author needs to see what their cell actually says.
LIVES_IN_RE = re.compile(r"^[A-Za-z0-9._-]+(?:/[A-Za-z0-9._-]+)*$")


def is_bare_relative_path(path: str) -> bool:
    """True when path is one bare value relative to the product root: it matches LIVES_IN_RE and
    no segment of it is a parent reference. The one rule for Lives in, Language roots and units."""
    return bool(LIVES_IN_RE.fullmatch(path)) and ".." not in path.split("/")


malformed = [
    (slug, lives_in)
    for slug, lives_in in parts
    if substitute(lives_in or "").strip()
    and not is_bare_relative_path(substitute(lives_in).strip())
]
if malformed:
    shown = "; ".join(f"`{slug}` → {substitute(lives_in).strip()!r}" for slug, lives_in in malformed[:3])
    die(
        f"{sdd_path}: § 3's `Lives in` column must be a bare path relative to the product root — "
        f"one value, no `..`, no leading `/`, no prose and no markup. These are not ({shown}). "
        "The column is joined to the part's slug to make a directory, so anything else becomes a "
        "directory name with the punctuation in it, or writes outside the product entirely."
    )

# A PRODUCT WITH NO SDD, and a PRE-UNITS SDD, take `Language roots:`: a language not named there
# lands at the product root, preserving every product written before the units table existed. Its
# grammar is `Lives in`'s, deliberately —
# both columns place something relative to the product root under the same constraints, and a second
# grammar is a second thing for an author to get wrong. `.` is accepted and means the product root,
# so a card may state the default explicitly.
#
# IT IS REFUSED HERE, above every write, for the same reason `Lives in` is: the value is joined to a
# copied file's relative path to make a real destination, so a cell with `..` in it writes outside the
# product and a cell with prose in it makes a directory with the punctuation in the name.
#
# A language named here that the card does not declare is refused too. It is always a mistake — a
# typo, or a language removed from `Languages:` and left behind here — and silently ignoring it means
# the frame lands at the root while the card says otherwise, which is exactly the defect this field
# exists to end.
language_roots = {}
roots_raw = read_field(card_text, "Language roots")
if roots_raw and units is None:
    malformed_roots = []
    for entry in [e.strip() for e in roots_raw.split(",") if e.strip()]:
        name, sep, dest = entry.partition("=")
        name = name.strip()
        dest = dest.strip().strip("/")
        if not sep or not name:
            malformed_roots.append((entry, "not a `<language>=<path>` pair"))
            continue
        if dest in ("", "."):
            language_roots[name] = ""
            continue
        if not is_bare_relative_path(dest):
            malformed_roots.append((entry, "not a bare product-root-relative path"))
            continue
        language_roots[name] = dest
    if malformed_roots:
        shown = "; ".join(f"{entry!r} — {why}" for entry, why in malformed_roots[:3])
        die(
            f"{project_md}: `Language roots:` must be `<language>=<path>` pairs, comma-separated, "
            f"each path bare and relative to the product root with no `..` and no leading `/`. "
            f"These are not ({shown}). The value is joined to every file the language's frame "
            "carries, so anything else lands the frame somewhere the card does not say."
        )
    unknown = [name for name in language_roots if name not in languages]
    if unknown:
        die(
            f"{project_md}: `Language roots:` names {', '.join(repr(n) for n in unknown[:3])}, which "
            f"`Languages:` does not declare. A root for a language this product does not have places "
            "nothing, and is always a typo or a language removed from one line and left on the other."
        )

# A current SDD's units table is the complete build plan. A product with no SDD, and an older
# settled SDD with no such table, are placed by the card's `Language roots:` path above.
sources = DiskSkeletonSources(templates_root=templates_root, product_path=product_path)
planner = FramePlanner(sources=sources, package_slug=package_slug)
scoped_units = []
BUILDABLE_KINDS = (UnitKind.CRATE, UnitKind.BINARY_CRATE, UnitKind.PACKAGE)
UNIT_KIND_VALUES = tuple(kind.value for kind in UnitKind)
library_units = {}         # language -> its `crate` units, in table order

if units is not None:
    if not units:
        die(f"{sdd_path}: § 3's units table has no rows")
    seen_units = set()
    for raw_unit, language, kind in units:
        unit = substitute(raw_unit).strip().strip("/")
        if unit and not is_bare_relative_path(unit):
            die(f"{sdd_path}: unit path {raw_unit!r} must be bare and relative to the product root")
        if unit in seen_units:
            die(f"{sdd_path}: § 3's units table names {unit!r} more than once")
        seen_units.add(unit)
        if language != "none" and language not in languages:
            die(f"{sdd_path}: unit {unit!r} names language {language!r}, which the project card does not declare")
        if kind not in UNIT_KIND_VALUES:
            die(f"{sdd_path}: unit {unit!r} has unknown Kind {kind!r}")
        unit_kind = UnitKind(kind)
        if unit_kind in BUILDABLE_KINDS and language == "none":
            die(f"{sdd_path}: buildable unit {unit!r} has Kind {unit_kind.value!r} but no language")
        scoped_units.append((unit, language, unit_kind))
        if unit_kind is UnitKind.CRATE:
            library_units.setdefault(language, []).append(unit)

    # A table naming a Rust binary crate at the root keeps that unit's refusal, further down, and
    # gets no other of the two below, however its rows are ordered.
    root_binary_crate_named = any(
        kind is UnitKind.BINARY_CRATE and is_rust_unit_at_the_root(unit, language)
        for unit, language, kind in scoped_units
    )
    # Ahead of the `Lives in` coverage and frame checks, so the unit at fault is the one named.
    if not root_binary_crate_named:
        for unit, language, kind in scoped_units:
            if kind is UnitKind.CRATE and is_rust_unit_at_the_root(unit, language):
                die(
                    f"{sdd_path}: unit {unit!r} has Kind {kind.value!r} and sits at the product "
                    "root — the Rust tree makes the root Cargo.toml the workspace's virtual "
                    "manifest, with no [package] table, so no crate can be placed there and "
                    "nothing was written. Move the unit, and the `Lives in` cell of each part "
                    "that lives in it, to a path under crates/, and run again."
                )
        # After the loop above has run to its end: a cell that is both gets the root's reason.
        for unit, _language, kind in scoped_units:
            if kind in BUILDABLE_KINDS and ends_in_dot_segment(unit):
                die(
                    f"{sdd_path}: unit {unit!r} has Kind {kind.value!r} and its Unit cell's "
                    "last segment is '.' — the launcher names what it places at a unit after "
                    "that segment, and '.' is not a name, so the unit was refused and nothing "
                    "was written. Write the cell without its trailing '.' segments, as `app` "
                    "for `app/.` or as the empty cell for `.`, change the `Lives in` cell of "
                    "each part that lives in it to match, and run again."
                )

    lives_units = {substitute(lives or "").strip().strip("/") for _slug, lives in parts}
    missing = sorted(lives_units - seen_units)
    extra = sorted(seen_units - lives_units)
    if missing or extra:
        details = []
        if missing:
            details.append("missing units for " + ", ".join(repr(path) for path in missing))
        if extra:
            details.append("units with no `Lives in` value: " + ", ".join(repr(path) for path in extra))
        die(f"{sdd_path}: § 3 requires one unit per distinct `Lives in` value — {'; '.join(details)}")

    for unit, language, kind in scoped_units:
        if kind not in BUILDABLE_KINDS:
            continue
        kind_tree = planner.tree_for(language, kind)
        if not sources.template_is_directory(kind_tree):
            looked_for = os.path.join(templates_root, kind_tree)
            die(f"no {kind.value} skeleton for language {language!r} — looked for {looked_for}")

    # After the frame check, so a language with no binary crate frame is refused for that.
    for unit, language, kind in scoped_units:
        if kind is UnitKind.BINARY_CRATE and language not in library_units:
            die(
                f"{sdd_path}: unit {unit!r} has Kind {kind.value!r} but the units table names no "
                f"{language} {UnitKind.CRATE.value!r} unit"
            )

    # After the library crate check, so a table with no library crate keeps that refusal.
    for unit, language, kind in scoped_units:
        if kind is UnitKind.BINARY_CRATE and is_rust_unit_at_the_root(unit, language):
            die(
                f"{sdd_path}: unit {unit!r} has Kind {kind.value!r} and is at the product root — "
                "the Rust tree makes the root Cargo.toml the workspace's virtual manifest, with no "
                "[package] table, so no crate can be placed there and nothing was written. Move "
                "the unit, and the `Lives in` cell of each part that lives in it, to a path under "
                "crates/, and run again."
            )

# --- phase 1: validate + plan every write, for every language, before anything is written ------
#   `claimed_by` makes the never-overwrite guarantee hold ACROSS trees as well as against the
#   product. Two declared languages claiming the same product-root path is the ordinary
#   multi-language case, not a defect — five of the six real trees carry a `.gitignore` of their
#   own — so the first language on the card wins and the later one is reported, exactly as a file
#   already present in the product is. It is not fatal: the plan enumerates every refusal this
#   launcher raises, and a collision is not among them.
lang_reports = []          # (the frame's outcome, the language or the unit it names)
files_to_write = []        # (relpath, content)
files_skipped_existing = []
files_skipped_claimed = []  # (relpath, the language that placed it first)
frames_left_built = []      # (where the frame would land, language, the first of its files already there)
claimed_by = {}             # relpath -> that language
GITIGNORE = ".gitignore"
GITATTRIBUTES = ".gitattributes"
# Read by the bash half out of this run's captured stdout, then stripped before the owner sees it.
MARKER_PATH = "__SKELETON_PATH__"
MARKER_SUMMARY = "__SKELETON_SUMMARY__"
MARKER_SHAPE = "__SKELETON_SHAPE__"
gitignore_sources = []      # (language, that tree's .gitignore text), in card order


def fold_frame(frame: Frame, language: str, destination: str = "") -> FrameOutcome:
    """Take one planned frame into the run's plan. A built frame places no file, and its
    `.gitignore` still counts: the product declares the language."""
    if frame.gitignore is not None:
        gitignore_sources.append((language, frame.gitignore))
    if frame.outcome is FrameOutcome.BUILT:
        files_skipped_existing.extend(frame.built)
        frames_left_built.append((destination or ".", language, frame.built[0]))
    elif frame.outcome is FrameOutcome.COPY:
        for relpath, content in frame.files:
            if relpath in claimed_by:
                files_skipped_claimed.append((relpath, claimed_by[relpath]))
            else:
                claimed_by[relpath] = language
                files_to_write.append((relpath, content))
    return frame.outcome


if units is None:
    for lang in languages:
        tree = lang.lower()
        if not sources.template_is_directory(tree):
            looked_for = os.path.join(templates_root, tree)
            die(f"no skeleton tree for language '{lang}' — looked for {looked_for}")
        root = language_roots.get(lang, "")
        frame = planner.plan(tree, lang, destination=root)
        lang_reports.append((fold_frame(frame, lang, root), lang))
else:
    scoped_languages = []
    for _unit, language, _kind in scoped_units:
        if language != "none" and language not in scoped_languages:
            scoped_languages.append(language)
    for lang in scoped_languages:
        product_tree = f"{lang.lower()}/product"
        if sources.template_is_directory(product_tree):
            fold_frame(planner.plan(product_tree, lang), lang)
        elif sources.template_is_directory(legacy_crate_tree(lang)):
            fold_frame(planner.plan(lang.lower(), lang, exclude_top=("crates",)), lang)
    for unit, language, kind in scoped_units:
        if kind in BUILDABLE_KINDS:
            tree = planner.tree_for(language, kind)
            if kind is UnitKind.BINARY_CRATE:
                try:
                    frame = planner.plan_binary_crate(
                        tree, language, unit_path=unit, library_units=tuple(library_units[language])
                    )
                except FrameShapeError as error:
                    die(f"cannot place the binary crate frame — {error}")
            else:
                frame = planner.plan(tree, language, destination=unit, unit_path=unit)
            outcome = fold_frame(frame, language, unit)
            lang_reports.append((outcome, f"{language} {kind.value} at {unit}"))

# --- .gitignore: the product's own file is kept whole, and what it lacks is appended -------------
#
# Every declared language contributes. The product's file leads, byte for byte; each tree's missing
# entries follow in card order under a block that names where they came from. An entry already
# present contributes nothing, which is what makes a re-run leave the file byte-identical.
gitignore_plan = None          # (existing_text, [(lang, [entries…]), …]) or None when nothing to do
if gitignore_sources:
    gitignore_path = os.path.join(product_path, GITIGNORE)
    if os.path.exists(gitignore_path):
        # No line end is translated and no byte is lost: the product's lines are written back.
        with open(gitignore_path, encoding="utf-8", errors="surrogateescape", newline="") as fh:
            base = fh.read()
    else:
        base = ""

    def entries_of(text: str) -> list[str]:
        """The lines that are rules. A comment describes the tree it came from, not the product's
        file, so it does not travel; a blank line carries nothing."""
        out = []
        for raw in text.splitlines():
            line = raw.strip()
            if line and not line.startswith("#"):
                out.append(line)
        return out

    have = set(entries_of(base))
    additions = []
    for lang, content in gitignore_sources:
        missing = []
        for entry in entries_of(content):
            if entry not in have:
                have.add(entry)
                missing.append(entry)
        if missing:
            additions.append((lang, missing))
    if additions:
        gitignore_plan = (base, additions)

# --- legacy part directories, or current directory/module-root units -----------------------------
part_dirs_to_create = []
part_dirs_skipped_existing = []
if units is None:
    directories = [
        f"{substitute(lives_in).strip('/')}/{slug}" if substitute(lives_in).strip("/") else slug
        for slug, lives_in in parts
    ]
else:
    directory_kinds = (UnitKind.MODULE_ROOT, UnitKind.DIRECTORY)
    directories = [unit for unit, _language, kind in scoped_units if kind in directory_kinds]
for rel_dir in directories:
    if os.path.isdir(os.path.join(product_path, rel_dir)):
        part_dirs_skipped_existing.append(rel_dir)
    else:
        part_dirs_to_create.append(rel_dir)

# Git holds no empty directory, and a part directory is empty by construction — so a part gets a
# `.gitkeep`, the same answer the language trees already give their own empty directories. Only
# where it is needed: a part that already holds content is tracked by it, and a part this run is
# about to write a file into will be tracked by that.
about_to_hold = {os.path.dirname(relpath) for relpath, _content in files_to_write}
for rel_dir in part_dirs_to_create + part_dirs_skipped_existing:
    abs_dir = os.path.join(product_path, rel_dir)
    if os.path.isdir(abs_dir) and os.listdir(abs_dir):
        continue
    if rel_dir in about_to_hold:
        continue
    keep = f"{rel_dir}/.gitkeep"
    if keep in claimed_by:
        files_skipped_claimed.append((keep, claimed_by[keep]))
    else:
        claimed_by[keep] = "parts"
        files_to_write.append((keep, ""))


def ancestors(relpath: str) -> list[str]:
    out = []
    d = os.path.dirname(relpath)
    while d and d not in (".", ""):
        out.append(d)
        d = os.path.dirname(d)
    return out


dirs_needed = set()
for relpath, _content in files_to_write:
    for d in ancestors(relpath):
        if not os.path.isdir(os.path.join(product_path, d)):
            dirs_needed.add(d)
for rel_dir in part_dirs_to_create:
    if not os.path.isdir(os.path.join(product_path, rel_dir)):
        dirs_needed.add(rel_dir)
    for d in ancestors(rel_dir):
        if not os.path.isdir(os.path.join(product_path, d)):
            dirs_needed.add(d)

# --- .gitattributes: an external product keeps the changelog union rule --------------------------
# Combined like .gitignore, so it is no file of a frame and is never counted. Its refusals are the
# last ones, so a product that an older refusal stops is told that older reason.
gitattributes_path = os.path.join(product_path, GITATTRIBUTES)
gitattributes_present = False
union_text = None  # the text to write, or None when there is nothing to write
if external:
    gitattributes_present, gitattributes_obstacle = look_up_file(
        gitattributes_path, lstat=os.lstat, follow=os.stat
    )
    if gitattributes_obstacle:
        die(
            f"{gitattributes_path}: {gitattributes_obstacle} — the product is its own repository, "
            f"so the skeleton launcher keeps {UNION_RULE} in a .gitattributes file at this path, "
            "and it writes nothing while something else holds it"
        )
    held = None
    if gitattributes_present:
        try:
            with open(
                gitattributes_path, encoding="utf-8", errors="surrogateescape", newline=""
            ) as fh:
                held = fh.read()
        except OSError:
            die(
                f"{gitattributes_path}: it cannot be read — the product is its own repository, so "
                f"the skeleton launcher reads this file to keep {UNION_RULE} in it, and it writes "
                "nothing while it cannot"
            )
    union_text = union_rule_text(held)
    # Asked without opening the file, so a dry run touches nothing. A file that already holds the
    # rule needs no write, and an absent one is not asked about.
    would_rewrite = gitattributes_present and union_text is not None
    if would_rewrite and not os.access(gitattributes_path, os.W_OK):
        die(
            f"{gitattributes_path}: it cannot be written — the product is its own repository, so "
            f"the skeleton launcher keeps {UNION_RULE} in this file, and it writes nothing while "
            "it cannot"
        )

# --- language reports print in both modes -------------------------------------------------------
for kind, lang in lang_reports:
    if kind is FrameOutcome.SKIP:
        print(f"{lang}: README-only skeleton — skipped")
for where, lang, found in frames_left_built:
    print(f"{lang} frame at {where}: already built ({found} is there) — none of it is placed")

def render_gitignore(base: str, additions: list[tuple[str, list[str]]]) -> str:
    """The product's file whole, then one titled block per contributing language."""
    out = base
    if out and not out.endswith("\n"):
        out += "\n"
    for lang, entries in additions:
        out += f"\n# Added by the product-skeleton launcher — what the {lang} toolchain generates\n"
        out += "".join(f"{entry}\n" for entry in entries)
    return out


from pathlib import Path
from kensai.adapters.quality_support import LocalQualitySource, LocalQualityTarget
from kensai.domain.quality_support import QualitySupport
from kensai.domain.code_quality.scope import EXTENSIONS
from kensai.ports.quality_support import SupportCollision
quality_roots = {}
if units is None:
    for language in languages:
        if language in EXTENSIONS:
            quality_roots.setdefault(language, set()).add(language_roots.get(language, "") or ".")
else:
    for unit, language, _kind in scoped_units:
        if language in EXTENSIONS:
            quality_roots.setdefault(language, set()).add(unit or ".")
quality_service = QualitySupport(source=LocalQualitySource(core=Path(tools_dir).parent),
                                 target=LocalQualityTarget(root=Path(product_path)))
try:
    quality_plan = quality_service.plan(tuple((name, tuple(sorted(roots)))
        for name, roots in sorted(quality_roots.items()))) if quality_roots else None
except SupportCollision as exc:
    die(f"Code-quality support generation did not complete. Diagnostic: {exc}")

# --- phase 2: apply, or list under --dry-run ----------------------------------------------------
if dry_run:
    print("DRY RUN — would create:")
    if quality_plan:
        print("Planned: add one combined code-quality command, scope configuration, pinned prerequisites, instructions and CI job.")
        for path, _content in quality_plan.files:
            print(f"  file: {path}")
    for relpath, _content in sorted(files_to_write):
        print(f"  file: {relpath}")
    for rel_dir in sorted(dirs_needed):
        print(f"  dir: {rel_dir}")
    for where, _lang, _found in frames_left_built:
        print(f"  already built (skip): {where}")
    for relpath in sorted(files_skipped_existing):
        print(f"  exists (skip): {relpath}")
    for relpath, owner in sorted(files_skipped_claimed):
        print(f"  placed by the {owner} tree (skip): {relpath}")
    for rel_dir in sorted(part_dirs_skipped_existing):
        print(f"  exists (skip): {rel_dir}")
    if gitignore_plan:
        _base, additions = gitignore_plan
        verb = "would append to" if _base else "would create"
        for lang, entries in additions:
            print(f"  {verb} {GITIGNORE}: {len(entries)} from the {lang} tree: {', '.join(entries)}")
    elif gitignore_sources:
        print(f"  {GITIGNORE}: already carries every entry the declared languages need")
    if union_text is not None:
        verb = "would append to" if gitattributes_present else "would create"
        print(f"  {verb} {GITATTRIBUTES}: {UNION_RULE}")
    elif external:
        print(f"  {GITATTRIBUTES}: already carries {UNION_RULE}")
    sys.exit(0)

if quality_plan is not None:
    quality_service.apply(quality_plan)
    if quality_plan.files:
        print("Code-quality support installed. Follow the generated instructions to install prerequisites and run the measurement.")
    else:
        print("Matching code-quality support is already present. No changes were needed.")

for kind, lang in lang_reports:
    if kind is FrameOutcome.COPY:
        print(f"Copied {lang} tree.")

for relpath, content in files_to_write:
    dest = os.path.join(product_path, relpath)
    os.makedirs(os.path.dirname(dest), exist_ok=True)
    with open(dest, "w", encoding="utf-8") as fh:
        fh.write(content)
if gitignore_plan:
    base, additions = gitignore_plan
    gitignore_path = os.path.join(product_path, GITIGNORE)
    with open(gitignore_path, "w", encoding="utf-8", errors="surrogateescape", newline="") as fh:
        fh.write(render_gitignore(base, additions))
    for lang, entries in additions:
        verb = "Appended to" if base else "Wrote"
        print(f"{verb} {GITIGNORE}: {len(entries)} entry(s) from the {lang} tree: {', '.join(entries)}")
elif gitignore_sources:
    print(f"{GITIGNORE}: already carries every entry the declared languages need — untouched")
if union_text is not None:
    with open(
        gitattributes_path, "w", encoding="utf-8", errors="surrogateescape", newline=""
    ) as fh:
        fh.write(union_text)
    verb = "Appended to" if gitattributes_present else "Wrote"
    print(f"{verb} {GITATTRIBUTES}: {UNION_RULE}")
elif external:
    print(f"{GITATTRIBUTES}: already carries {UNION_RULE} — untouched")

for relpath in files_skipped_existing:
    print(f"{relpath}: already exists — skipped")
for relpath, owner in files_skipped_claimed:
    print(f"{relpath}: already placed by the {owner} tree — skipped")

for rel_dir in part_dirs_to_create:
    os.makedirs(os.path.join(product_path, rel_dir), exist_ok=True)
    print(f"Created {rel_dir}/")
for rel_dir in part_dirs_skipped_existing:
    print(f"{rel_dir}: already exists — skipped")

# --- what this run actually changed, for the commit the shell makes next ------------------------
# Paths only, one per line: every file written, plus `.gitignore` when it was combined and
# `.gitattributes` when the rule was written. A part directory needs no line of its own — the
# `.gitkeep` inside it is what git can hold, and a part that got no marker was one a written file
# already lands in.
touched = [relpath for relpath, _content in files_to_write]
if quality_plan is not None:
    touched.extend(path for path, _content in quality_plan.files)
if gitignore_plan:
    touched.append(GITIGNORE)
if union_text is not None:
    touched.append(GITATTRIBUTES)
for relpath in sorted(touched):
    print(f"{MARKER_PATH} {relpath}")

langs_copied = [lang for kind, lang in lang_reports if kind is FrameOutcome.COPY]
copied_from = ", ".join(langs_copied) if langs_copied else "no tree"
# A product with no SDD names no part, so its summary claims none.
counted = f"{len(files_to_write)} files"
if sdd_present:
    counted += f" and {len(part_dirs_to_create)} part directories"
print(f"{MARKER_SUMMARY} {counted}, from: {copied_from}")
# What the build was made from picks the commit's words, which the shell half holds. It travels as
# its own marker so the shell never reads it off the summary's wording.
print(f"{MARKER_SHAPE} {'sdd' if sdd_present else 'no-sdd'}")
PYEOF
} | {
# --- the run commits, through the one builder ----------------------------------------------------
#   Nothing else was going to. Every sibling launcher spawns an agent that commits its own work;
#   this one spawns nothing, so the tree it wrote sat uncommitted until someone remembered — which
#   is exactly what happened on the first two live runs (2026-09-03).
#
#   THROUGH THE BUILDER, NEVER `git commit`. `<CORE>/tools/kensai/entrypoints/commit_builder/commit_builder.py` is the one place a
#   commit's trailer block is constructed (`commit_format.md`), and it stages what it is told to
#   stage. Two of its values are this launcher's own: `Surface: product-skeleton`, and NO
#   `Co-Authored-By:` at all — no model authored these bytes, and the absence says so.
#
#   WHY A PIPE AND NOT `$(...)`. The Python half hands back the paths it wrote as marker-prefixed
#   lines, and bash must read them without writing a scratch file (the bash half creates nothing).
#   The obvious shape — capturing the heredoc in a command substitution — is a LANDMINE: inside
#   `$( )` or `<( )` bash keeps parsing the quoted heredoc body and chokes on an ODD number of
#   backticks in it, which the Python half's own comments carry (97 of them, 2026-09-03). It passes
#   `bash -n` and fails only at runtime, with "bad substitution: no closing )". A pipe off a brace
#   group does no such re-parse. macOS ships bash 3.2, so there is no `lastpipe` and no `mapfile`:
#   the right-hand side is a subshell, which is why the commit happens INSIDE it rather than
#   collecting paths for a parent that would never see them.
#
#   THE COMMIT NEVER COSTS THE RUN ITS TREE. Writing the skeleton is the job; committing it is
#   bookkeeping on top. A product that is not a git repo yet, or a builder that refuses because
#   someone else's work is already staged, is reported and the run still succeeds — the files are on
#   disk either way, and failing here would tell the owner nothing was written when everything was.
paths=()
summary=""
shape=""
while IFS= read -r line; do
  case "$line" in
    "__SKELETON_PATH__ "*)    paths+=("${line#__SKELETON_PATH__ }") ;;
    "__SKELETON_SUMMARY__ "*) summary="${line#__SKELETON_SUMMARY__ }" ;;
    "__SKELETON_SHAPE__ "*)   shape="${line#__SKELETON_SHAPE__ }" ;;
    *)                        printf '%s\n' "$line" ;;
  esac
done

# No markers means the Python half wrote nothing — a refusal, a --dry-run, or a re-run that found
# everything already in place. Each is silent here; the refusal's own message already went to stderr.
[ ${#paths[@]} -gt 0 ] || exit 0

if ! "$GIT" -C "$product_path" rev-parse --git-dir >/dev/null 2>&1; then
  echo "product-skeleton: $product_path is not a git repository — ${#paths[@]} paths written, not committed."
  exit 0
fi

# --- the commit claims only what the build was made from -------------------------------------
if [ "$shape" = "no-sdd" ]; then
  body="Written by <CORE>/tools/kensai/entrypoints/product-skeleton/launcher.sh, run by the owner. No model ran: language frames are copied from <CORE>/templates/skeleton-templates/. The product has no docs/SDD.md, so each frame sits at the folder the card's Language roots: names for its language, or at the product root, and no part directory is made."
  directional="Finish-line: $project — progress: the product has the frame its declared languages call for"
else
  body="Written by <CORE>/tools/kensai/entrypoints/product-skeleton/launcher.sh, run by the owner after the foundation step settled. No model ran: language frames are copied from <CORE>/templates/skeleton-templates/, and the product's own SDD section 3 determines each unit's path, language and kind."
  directional="Finish-line: $project — progress: the product has the frame its declared languages call for and a directory per part its SDD names"
fi

# One flag, every path — `--add` carries action=extend, so the whole set rides one flag.
if ! "$CORE_DIR/tools/locked_python.sh" \
        "$CORE_DIR/tools/kensai/entrypoints/commit_builder/commit_builder.py" \
    --repo "$product_path" commit \
    --add "${paths[@]}" \
    --subject "skeleton: $summary" \
    --body "$body" \
    --role "Product" \
    --directional "$directional" \
    --surface "product-skeleton"; then
  echo "product-skeleton: the tree is written; the commit did not land (see above). Nothing was lost — commit it yourself." >&2
fi
}

# The Python half's exit status, not the subshell's — a refusal must still refuse.
skeleton_status=${PIPESTATUS[0]}
[ "$skeleton_status" -eq 0 ] || exit "$skeleton_status"
