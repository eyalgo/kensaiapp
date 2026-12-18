"""The walk tests of the setup seed's re-check: what the engine does to the seed across a walk.

WHY THIS FILE LOOKS LIKE THIS
    It is run twice: on the branch, and against the code the change started from, where neither
    `setup_seed` nor `setup_seed_test_support` exists and `chain.Chain` takes no `setup_seed`. So
    it imports nothing at module level that the base lacks, and hands `setup_seed=` in only when
    the engine's constructor takes it. That is how the cases that need the re-check fail there on
    their assertions, and the guards that need none pass there, rather than every test failing
    to collect. The engine's other ports are `test_chain.py`'s fakes.
"""

from __future__ import annotations

import inspect
import json
import os
from dataclasses import dataclass
from types import SimpleNamespace

import chain
from test_chain import (CORE, INSTANCE, PRODUCT, PROJECT, STATE, FakeFiles, FakeIdSource,
                        FakeNotifier, FakeProcesses, FakeReports, ThreadLock, launcher_tree,
                        start, through_skill)
from test_chain_development import FakeCheckout, FakeProcessTable
from test_providers import provider_files

TAKES_A_SETUP_SEED = "setup_seed" in inspect.signature(chain.Chain.__init__).parameters

SEEDBED = f"{INSTANCE}/system/projects/{PROJECT}/journey/nemawashi"
SEED_RELATIVE = f"system/projects/{PROJECT}/journey/nemawashi/2026-11-17_define-the-product.md"
SEED_PATH = f"{INSTANCE}/{SEED_RELATIVE}"
TICKED, UNTICKED = "x", " "
RETIRE = through_skill("nemawashi-retire")


def station(box: str, skill: str, *, indent: str = "") -> str:
    return f"{indent}- [{box}] 1. **{skill}** — text"


def seed_text(boxes: dict[str, str], *, experience: str = UNTICKED,
              design_run: str = UNTICKED) -> str:
    """The full setup seed's shape, each document line's box taken from `boxes` (default
    unticked)."""
    def box(skill: str) -> str:
        return boxes.get(skill, UNTICKED)
    return "\n".join([
        "# Seed", "", "## Stations", "",
        station(box("product-prd"), "product-prd"),
        station(box("project-finish-line"), "project-finish-line"),
        station(box("product-srs"), "product-srs"),
        station(experience, "EXPERIENCE"), "",
        station(box("product-uxd"), "product-uxd", indent="  "),
        station(box("product-design"), "product-design", indent="  "),
        station(box("product-content"), "product-content", indent="  "),
        station(design_run, "design run", indent="  "), "",
        station(box("product-sdd"), "product-sdd"),
        station(box("product-fdr"), "product-fdr"),
        station(box("product-architecture"), "product-architecture"), "",
    ])


def box_of(text: str, name: str) -> str:
    """The box of the checklist line whose bold name is `name`."""
    for text_line in text.split("\n"):
        if f"**{name}**" in text_line and text_line.lstrip().startswith("- ["):
            return text_line.lstrip()[3]
    raise AssertionError(f"no line for {name} in {text!r}")


# What each document looks like on the disk the engine reads.
PRODUCT_DOCUMENTS = {
    "PRD": f"{PRODUCT}/docs/prd.md", "SRS": f"{PRODUCT}/docs/srs.md",
    "UXD": f"{PRODUCT}/docs/uxd.md", "DESIGN": f"{PRODUCT}/docs/design.md",
    "CONTENT": f"{PRODUCT}/docs/content.md", "SDD": f"{PRODUCT}/docs/sdd.md",
    "FDR": f"{PRODUCT}/docs/fdr.md", "ADR": f"{PRODUCT}/docs/adr/0001-record.md",
    "NFDR": f"{PRODUCT}/docs/nfdr.md",
    "FINISH_LINE": f"{INSTANCE}/system/projects/{PROJECT}/finish_line.md",
}
COMPANIONS = {
    "PRD": f"{PRODUCT}/docs/prd_open_issues.md", "SRS": f"{PRODUCT}/docs/srs_open_issues.md",
    "FINISH_LINE": f"{INSTANCE}/system/projects/{PROJECT}/finish_line_open_issues.md",
}


class SnapshottingProcesses(FakeProcesses):
    """The process port, taking a copy of the seed's text at each call: what a launched run
    would find in the seed. It also reads the state file at each call, so a test can see what
    the walk had written when the command was started: `ended` and the file's whole text."""

    def __init__(self, seed_disk, codes=None, attempts=None, state_files=None):
        super().__init__(codes=codes, attempts=attempts)
        self.seed_disk = seed_disk
        self.state_files = state_files
        self.seeds: list[str | None] = []
        self.ended: list[str | None] = []
        self.states: list[str | None] = []

    def _snapshot(self) -> None:
        self.seeds.append(self.seed_disk.files.get(SEED_PATH))
        text = None if self.state_files is None else self.state_files.read_text(STATE)
        self.states.append(text)
        self.ended.append(None if text is None else json.loads(text).get("ended"))

    def run(self, argv, **kwargs) -> int:
        self._snapshot()
        return super().run(argv, **kwargs)

    def attempt(self, argv, **kwargs):
        self._snapshot()
        return super().attempt(argv, **kwargs)


class SnapshottingNotifier(FakeNotifier):
    """The owner's channel, taking a copy of the seed's text with each message."""

    def __init__(self, seed_disk):
        super().__init__()
        self.seed_disk = seed_disk
        self.seeds: list[str | None] = []

    def send(self, message: str) -> bool:
        self.seeds.append(self.seed_disk.files.get(SEED_PATH))
        return super().send(message)


class SnapshottingCheckout(FakeCheckout):
    """The product checkout's port, taking a copy of the seed's text at each reading."""

    def __init__(self, seed_disk):
        super().__init__()
        self.seed_disk = seed_disk
        self.seeds: list[str | None] = []

    def entries(self, path: str):
        self.seeds.append(self.seed_disk.files.get(SEED_PATH))
        return super().entries(path)


@dataclass
class Walk:
    engine: chain.Chain
    files: FakeFiles
    processes: SnapshottingProcesses
    notifier: SnapshottingNotifier
    checkout: SnapshottingCheckout
    seed_disk: object
    repository: object | None

    def seed(self) -> str | None:
        return self.seed_disk.files.get(SEED_PATH)

    def leave(self, *documents: str, companions: tuple[str, ...] = ()) -> None:
        """What a run's end leaves on the disk: these documents, and these companions."""
        for name in documents:
            self.files.files[PRODUCT_DOCUMENTS[name]] = f"# {name}"
        for name in companions:
            self.files.files[COMPANIONS[name]] = "# open"

    def take_away(self, *documents: str) -> None:
        for name in documents:
            self.files.files.pop(PRODUCT_DOCUMENTS[name], None)

    def finish(self, outcome: str = "completed"):
        pending = self.engine.store.load().pending
        return self.engine.advance(outcome, launch=(pending or {}).get("launch"))


class UnlistableFiles(FakeFiles):
    """The engine's disk, where one folder cannot be listed: what the real port raises for a
    path that is a file rather than a folder, or one it may not read."""

    def __init__(self, files: dict[str, str], unlistable: str):
        super().__init__(files)
        self.unlistable = os.path.normpath(unlistable)

    def list_dir(self, path: str) -> list[str]:
        if os.path.normpath(path) == self.unlistable:
            raise NotADirectoryError(f"not a folder: {path}")
        return super().list_dir(path)


# The ADR's record folder: a document neither a PRD-and-finish-line walk nor its seed names.
ADR_FOLDER = f"{PRODUCT}/docs/adr"


def walk(*, seed: str | None, present: tuple[str, ...] = (), head: str | None = None,
         companions: tuple[str, ...] = (), reports: FakeReports | None = None,
         codes: list[int] | None = None, unlistable: str | None = None,
         attempts: list[tuple[int | None, str]] | None = None,
         environ: dict | None = None) -> Walk:
    """An engine over `test_chain.py`'s fakes and, where it takes one, a `SetupSeed` over fakes.
    `seed` is the seed's text at the seedbed root (`None` for no seed), `head` what the
    checked-out commit holds of it (the seed's own text unless given), and `unlistable` a folder
    of the engine's disk whose listing raises."""
    files = (FakeFiles(launcher_tree()) if unlistable is None
             else UnlistableFiles(launcher_tree(), unlistable))
    for name in present:
        files.files[PRODUCT_DOCUMENTS[name]] = f"# {name}"
    for name in companions:
        files.files[COMPANIONS[name]] = "# open"
    seed_files = {} if seed is None else {SEED_PATH: seed}
    repository = None
    if TAKES_A_SETUP_SEED:
        import setup_seed
        from setup_seed_test_support import FakeSeedFiles, FakeSeedRepository
        seed_disk = FakeSeedFiles(seed_files)
        notifier = SnapshottingNotifier(seed_disk)
        repository = FakeSeedRepository(
            seed_disk, {} if seed is None else {SEED_RELATIVE: seed if head is None else head})
        extra = {"setup_seed": setup_seed.SetupSeed(files=seed_disk, repository=repository,
                                                    notifier=notifier)}
    else:
        seed_disk = SimpleNamespace(files=dict(seed_files))
        notifier = SnapshottingNotifier(seed_disk)
        extra = {}
    processes = SnapshottingProcesses(seed_disk, codes=codes, attempts=attempts,
                                      state_files=files)
    checkout = SnapshottingCheckout(seed_disk)
    engine = chain.Chain(
        lock=ThreadLock(), store=chain.StateStore(files, STATE),
        files=files, processes=processes, reports=reports or FakeReports(), notifier=notifier,
        id_source=FakeIdSource(), engine_path="/pinned/chain.py",
        environ=environ or {"PATH": "/usr/bin"}, providers=provider_files(port=None),
        process_table=FakeProcessTable(), checkout=checkout, **extra)
    return Walk(engine, files, processes, notifier, checkout, seed_disk, repository)


class TestTheSeedFollowsWhatIsOnDisk:
    def test_a_runs_end_that_leaves_the_prd_with_no_companion_ticks_its_line(self):
        world = walk(seed=seed_text({}))
        start(world.engine, "PRD,FINISH_LINE")
        world.leave("PRD")

        world.finish()

        assert box_of(world.seed(), "product-prd") == TICKED

    def test_a_ticked_line_unticks_once_a_runs_end_leaves_the_companion(self):
        world = walk(seed=seed_text({"product-prd": TICKED}), present=("PRD",))
        start(world.engine, "PRD,FINISH_LINE")
        world.leave(companions=("PRD",))

        world.finish()

        assert box_of(world.seed(), "product-prd") == UNTICKED

    def test_a_ticked_line_unticks_when_its_document_is_absent(self):
        world = walk(seed=seed_text({"product-prd": TICKED}))
        start(world.engine, "PRD,FINISH_LINE")

        assert box_of(world.seed(), "product-prd") == UNTICKED

    def test_the_experience_parent_ticks_once_uxd_design_and_content_are_settled(self):
        world = walk(seed=seed_text({}, design_run=UNTICKED),
                     present=("UXD", "DESIGN", "CONTENT"))

        start(world.engine, "UXD,DESIGN,CONTENT,SDD")

        assert box_of(world.processes.seeds[0], "EXPERIENCE") == TICKED

    def test_the_experience_parent_stays_unticked_while_one_child_is_unsettled(self):
        world = walk(seed=seed_text({}, experience=TICKED, design_run=TICKED),
                     present=("UXD", "DESIGN"))

        start(world.engine, "UXD,DESIGN,CONTENT,SDD")

        assert box_of(world.processes.seeds[0], "EXPERIENCE") == UNTICKED

    def test_the_design_run_line_reads_ticked_after_a_recheck_and_no_unticked_box_remains_once_every_document_line_reads_ticked(self):
        world = walk(seed=seed_text({}), present=tuple(PRODUCT_DOCUMENTS))

        start(world.engine, "PRD,FINISH_LINE,SRS,UXD,DESIGN,CONTENT,SDD,FDR,ADR,NFDR")

        assert [argv for argv in world.processes.launched if argv != RETIRE] == []
        assert world.processes.launched.count(RETIRE) <= 1
        assert world.engine.store.load().launches == 0
        assert box_of(world.seed(), "design run") == TICKED
        assert "- [ ]" not in world.seed()

    def test_a_walk_started_afresh_over_a_settled_prd_and_finish_line_ticks_both_before_its_first_launch(self):
        world = walk(seed=seed_text({}), present=("PRD", "FINISH_LINE"))

        start(world.engine, "PRD,FINISH_LINE,SRS")

        assert world.processes.launched == [through_skill("product-srs")]
        assert box_of(world.processes.seeds[0], "product-prd") == TICKED
        assert box_of(world.processes.seeds[0], "project-finish-line") == TICKED

    def test_a_hand_relaunch_after_a_halted_walk_ticks_what_was_settled_in_between(self):
        world = walk(seed=seed_text({}))
        start(world.engine, "PRD,FINISH_LINE,SRS")
        world.finish("failed")
        world.leave("PRD")
        world.files.files[PRODUCT_DOCUMENTS["FINISH_LINE"]] = "# finish line"
        first_walk_launches = len(world.processes.launched)

        start(world.engine, "PRD,FINISH_LINE,SRS")

        assert world.processes.launched[first_walk_launches:] == [through_skill("product-srs")]
        relaunch_seed = world.processes.seeds[first_walk_launches]
        assert box_of(relaunch_seed, "product-prd") == TICKED
        assert box_of(relaunch_seed, "project-finish-line") == TICKED

    def test_the_prd_line_reads_ticked_at_the_finish_line_producers_launch(self):
        world = walk(seed=seed_text({}))
        start(world.engine, "PRD,FINISH_LINE")
        world.leave("PRD")

        world.finish()

        assert world.processes.launched == [through_skill("product-prd"),
                                            through_skill("project-finish-line")]
        assert box_of(world.processes.seeds[1], "product-prd") == TICKED

    def test_the_srs_line_reads_unticked_at_the_answer_steps_launch(self):
        world = walk(seed=seed_text({"product-srs": TICKED}))
        start(world.engine, "SRS")
        world.leave("SRS", companions=("SRS",))

        world.finish()

        assert world.processes.launched[-1][-1] == "SRS"
        assert box_of(world.processes.seeds[-1], "product-srs") == UNTICKED

    def test_a_walk_halting_machinery_rechecks_before_its_end_message(self):
        world = walk(seed=seed_text({}))
        start(world.engine, "PRD,FINISH_LINE")
        world.leave("PRD")

        world.finish("failed")

        assert world.engine.store.load().ended == chain.CycleEnd.MACHINERY.value
        assert box_of(world.notifier.seeds[-1], "product-prd") == TICKED

    def test_no_recheck_runs_between_a_launch_and_the_reading_of_its_end(self):
        world = walk(seed=seed_text({}))
        start(world.engine, "PRD,FINISH_LINE")
        world.leave("PRD")

        world.finish()

        launch_reading, end_reading = world.checkout.seeds[0], world.checkout.seeds[1]
        assert launch_reading == world.processes.seeds[0]
        assert end_reading == launch_reading

    def test_product_architecture_ticks_only_when_both_the_adr_and_the_nfdr_are_settled(self):
        one = walk(seed=seed_text({"product-architecture": TICKED}), present=("ADR",))
        both = walk(seed=seed_text({}), present=("ADR", "NFDR"))

        start(one.engine, "ADR,NFDR,SDD")
        start(both.engine, "ADR,NFDR,SDD")

        assert box_of(one.seed(), "product-architecture") == UNTICKED
        assert box_of(both.seed(), "product-architecture") == TICKED


ALL_DOCUMENTS = tuple(PRODUCT_DOCUMENTS)
THE_WHOLE_SPINE = "PRD,FINISH_LINE,SRS,UXD,DESIGN,CONTENT,SDD,FDR,ADR,NFDR"


def settled_seed(*lines: str) -> str:
    """A seed whose recognized lines already read what the disk gives them, design run `[x]`."""
    return "\n".join(["# Seed", "", "## Stations", "", *lines, station(TICKED, "design run"), ""])


class TestTheGuards:
    """What the re-check must leave alone. Each passes on the base's code too, because the base
    reads and writes no seed: the change keeps these true, it does not make them so."""

    def test_a_document_with_no_matching_line_is_passed_over_and_the_seed_bytes_are_unchanged(
            self):
        seed = settled_seed(station(TICKED, "product-fdr"), station(TICKED, "product-architecture"))
        world = walk(seed=seed, present=("FDR", "ADR", "NFDR", "SDD"))
        without = walk(seed=None, present=("FDR", "ADR", "NFDR", "SDD"))

        start(world.engine, "FDR,ADR,NFDR,SDD")
        start(without.engine, "FDR,ADR,NFDR,SDD")

        assert world.seed() == seed
        assert [argv for argv in world.processes.launched if argv != RETIRE] == []
        assert world.processes.launched.count(RETIRE) <= 1
        assert without.processes.launched == []
        assert world.engine.store.load().launches == without.engine.store.load().launches == 0
        assert world.engine.store.load().ended == without.engine.store.load().ended
        assert world.notifier.messages == without.notifier.messages

    def test_a_line_edited_out_of_recognition_is_left_byte_for_byte_and_the_walk_does_not_fail(
            self):
        seed = settled_seed("- [ ] FDR — done by hand", station(TICKED, "product-architecture"))
        world = walk(seed=seed, present=("FDR", "ADR", "NFDR"))
        without = walk(seed=None, present=("FDR", "ADR", "NFDR"))

        start(world.engine, "FDR,ADR,NFDR")
        start(without.engine, "FDR,ADR,NFDR")

        assert world.seed() == seed
        assert world.engine.store.load().ended == without.engine.store.load().ended
        assert world.notifier.messages == without.notifier.messages

    def test_a_line_the_owner_deleted_is_left_alone_and_the_walk_does_not_fail(self):
        seed = settled_seed(station(TICKED, "product-architecture"))
        world = walk(seed=seed, present=("FDR", "ADR", "NFDR"))
        without = walk(seed=None, present=("FDR", "ADR", "NFDR"))

        start(world.engine, "FDR,ADR,NFDR")
        start(without.engine, "FDR,ADR,NFDR")

        assert world.seed() == seed
        assert world.engine.store.load().ended == without.engine.store.load().ended
        assert world.notifier.messages == without.notifier.messages

    def test_with_no_setup_seed_nothing_under_journey_is_written_and_no_commit_is_made(self):
        world = walk(seed=None, present=("FDR",))

        start(world.engine, "FDR,ADR,NFDR")

        journey = f"{INSTANCE}/system/projects/{PROJECT}/journey"
        assert [path for path, _ in world.files.writes if path.startswith(journey)] == []
        assert world.seed_disk.files == {}
        assert getattr(world.repository, "commits", []) == []

    def test_the_walks_launches_in_kind_order_and_number_equal_those_over_the_same_disk_with_no_seed(
            self):
        with_seed = walk(seed=seed_text({}))
        without = walk(seed=None)
        for world in (with_seed, without):
            start(world.engine, "PRD,FINISH_LINE,SRS")
            world.leave("PRD")
            world.finish()
            world.files.files[PRODUCT_DOCUMENTS["FINISH_LINE"]] = "# finish line"
            world.finish()
            world.leave("SRS")
            world.finish()

        assert with_seed.processes.launched == without.processes.launched
        assert len(with_seed.processes.launched) == 3
        assert with_seed.engine.store.load().launches == without.engine.store.load().launches

    def test_one_nemawashi_retire_is_started_and_the_seed_stays_at_the_root_when_every_box_reads_ticked(
            self):
        every_box = {skill: TICKED for skill in (
            "product-prd", "project-finish-line", "product-srs", "product-uxd", "product-design",
            "product-content", "product-sdd", "product-fdr", "product-architecture")}
        world = walk(seed=seed_text(every_box, experience=TICKED, design_run=TICKED),
                     present=ALL_DOCUMENTS)

        start(world.engine, THE_WHOLE_SPINE)

        assert world.engine.store.load().ended == chain.CycleEnd.SETTLED.value
        assert world.processes.launched == [RETIRE]
        assert world.seed_disk.files.get(SEED_PATH) is not None
        assert [path for path in world.seed_disk.files if "/trail/" in path] == []


class TestAReadTheReCheckCannotMakeNeverFailsTheWalk:
    """CP-1942 and CP-1945: working out which documents are settled is part of the re-check, so a
    folder the engine cannot list fails the re-check alone, never the walk."""

    def test_with_no_setup_seed_an_unreadable_document_the_walk_never_reaches_changes_nothing(
            self):
        world = walk(seed=None, unlistable=ADR_FOLDER)
        readable = walk(seed=None)

        start(world.engine, "PRD,FINISH_LINE")
        start(readable.engine, "PRD,FINISH_LINE")

        assert world.processes.launched == readable.processes.launched == [
            through_skill("product-prd")]
        assert world.notifier.messages == readable.notifier.messages
        assert world.engine.store.load().ended == readable.engine.store.load().ended

    def test_with_a_setup_seed_an_unreadable_document_tells_the_owner_and_the_walk_goes_on(self):
        world = walk(seed=seed_text({}), unlistable=ADR_FOLDER)
        without = walk(seed=None, unlistable=ADR_FOLDER)

        start(world.engine, "PRD,FINISH_LINE")
        start(without.engine, "PRD,FINISH_LINE")

        assert world.processes.launched == without.processes.launched == [
            through_skill("product-prd")]
        assert world.engine.store.load().ended == without.engine.store.load().ended
        told = [message for message in world.notifier.messages
                if message not in without.notifier.messages]
        assert told and all("the setup seed's checklist re-check failed" in message
                            for message in told)

    def test_the_engines_settled_mapping_reads_the_disk_only_for_a_skill_asked_and_once(self):
        asked: list[str] = []

        def is_settled(skill: str) -> bool:
            asked.append(skill)
            return skill == "product-prd"

        settled = chain.SettledOnDisk(["product-prd", "product-srs", "product-prd"], is_settled)

        assert "product-srs" in settled and "product-uxd" not in settled
        assert list(settled) == ["product-prd", "product-srs"] and asked == []
        assert settled["product-prd"] is True and settled["product-prd"] is True
        assert asked == ["product-prd"]


# --- the retire start (CP-1956 to CP-1964, CP-1969, CP-1970) ---------------------------------


def prd_and_finish_line_seed(*extra_lines: str) -> str:
    """The PRD-and-finish-line shape, both lines unticked, the design-run line ticked."""
    return settled_seed(station(UNTICKED, "product-prd"), station(UNTICKED, "project-finish-line"),
                        *extra_lines)


def ticked_prd_and_finish_line_seed() -> str:
    return settled_seed(station(TICKED, "product-prd"), station(TICKED, "project-finish-line"))


# A full seed stamped before 2026-11-26, when the template still ended at the SDD: no FDR, ADR
# or NFDR line. Such seeds stand in projects stamped earlier.
FULL_TEMPLATE_SEED = "\n".join([
    "# Seed", "", "## Stations", "",
    station(UNTICKED, "product-prd"), station(UNTICKED, "project-finish-line"),
    station(UNTICKED, "product-srs"), station(UNTICKED, "EXPERIENCE"), "",
    station(UNTICKED, "product-uxd", indent="  "), station(UNTICKED, "product-design", indent="  "),
    station(UNTICKED, "product-content", indent="  "), station(TICKED, "design run", indent="  "),
    "", station(UNTICKED, "product-sdd"), ""])
# The full template's shape, as `setup_seed_template.md` stamps it: stations 6 and 7 carry the
# foundation step, so the seed is finished only once the NFDR has settled.
FULL_SEED_WITH_THE_FOUNDATION = FULL_TEMPLATE_SEED + "\n".join([
    station(UNTICKED, "product-fdr"), station(UNTICKED, "product-architecture"), ""])
DOCUMENTS_THROUGH_THE_SDD = ("PRD", "FINISH_LINE", "SRS", "UXD", "DESIGN", "CONTENT", "SDD")
FDR_COMPANION = f"{PRODUCT}/docs/fdr_open_issues.md"
HEADLINE = f"chain product-docs · {PROJECT}"
STOPPED_AT = "2026-11-23T10:00:00"
ENVIRONMENT = {
    "PATH": "/usr/bin", "DETACH_WATCHER_ON_COMPLETE": "/shim.sh",
    "DETACHED_RUN_IDENTITY_FILE": "/identity", "INSTRUMENT_RUN_WALK_ID": "a-walk",
    "INSTRUMENT_RUN_CHAIN": "product-docs", "KENSAIAPP_AGENT_PROVIDER": "claude"}
THE_WALKS_OWN_VARIABLES = ("DETACH_WATCHER_ON_COMPLETE", "DETACHED_RUN_IDENTITY_FILE",
                           "INSTRUMENT_RUN_WALK_ID", "INSTRUMENT_RUN_CHAIN")


def retire_calls(world: Walk) -> list[dict]:
    return [call for call in world.processes.calls if call["argv"] == RETIRE]


def walked_out(world: Walk, documents: tuple[str, ...]) -> None:
    """Start the walk over `documents` and let each run leave its document, one by one."""
    start(world.engine, ",".join(documents))
    for document in documents:
        world.leave(document)
        world.finish()


class TestTheCases:
    """CP-1969: each fails on the base's code."""

    def test_a_walk_whose_last_run_leaves_every_document_ticks_the_seed_and_starts_exactly_one_retire_after_the_end(
            self):
        world = walk(seed=prd_and_finish_line_seed())

        walked_out(world, ("PRD", "FINISH_LINE"))

        assert world.engine.store.load().ended == chain.CycleEnd.SETTLED.value
        assert world.processes.launched == [
            through_skill("product-prd"), through_skill("project-finish-line"), RETIRE]
        assert world.processes.ended == [None, None, chain.CycleEnd.SETTLED.value]
        assert world.seed_disk.files.get(SEED_PATH) is not None

    def test_a_seed_all_ticked_at_the_sdd_starts_no_retire_until_the_walk_has_ended(self):
        world = walk(seed=FULL_TEMPLATE_SEED)
        documents = tuple(THE_WHOLE_SPINE.split(","))

        walked_out(world, documents)

        launched = world.processes.launched
        assert len(launched) == len(documents) + 1
        assert launched[-1] == RETIRE and launched.count(RETIRE) == 1
        fdr_launch = documents.index("FDR")
        assert "- [ ]" not in world.processes.seeds[fdr_launch]
        assert world.processes.ended[:-1] == [None] * len(documents)
        assert world.processes.ended[-1] == chain.CycleEnd.SETTLED.value

    def test_a_full_seed_with_the_foundation_lines_is_unticked_until_the_nfdr_settles(self):
        world = walk(seed=FULL_SEED_WITH_THE_FOUNDATION)
        documents = tuple(THE_WHOLE_SPINE.split(","))

        walked_out(world, documents)

        seeds = world.processes.seeds
        for document in ("FDR", "ADR", "NFDR"):
            assert "- [ ]" in seeds[documents.index(document)], document
        assert box_of(world.seed(), "product-fdr") == TICKED
        assert box_of(world.seed(), "product-architecture") == TICKED
        launched = world.processes.launched
        assert launched[-1] == RETIRE and launched.count(RETIRE) == 1

    def test_a_hand_relaunch_over_documents_settled_by_hand_starts_exactly_one_retire(self):
        world = walk(seed=prd_and_finish_line_seed())
        start(world.engine, "PRD,FINISH_LINE")
        world.leave("PRD")
        world.finish()
        world.finish("failed")
        assert world.engine.store.load().ended == chain.CycleEnd.MACHINERY.value
        assert box_of(world.seed(), "project-finish-line") == UNTICKED
        assert RETIRE not in world.processes.launched
        launched_before = len(world.processes.launched)
        world.leave("PRD", "FINISH_LINE")

        start(world.engine, "PRD,FINISH_LINE")

        assert world.processes.launched[launched_before:] == [RETIRE]
        assert world.engine.store.load().ended == chain.CycleEnd.SETTLED.value


class TestTheRetireGuards:
    """CP-1970: each passes on the base's code and on the finished change."""

    def test_a_walk_ending_settled_with_a_line_other_than_the_design_run_unticked_starts_no_retire(
            self):
        world = walk(seed=prd_and_finish_line_seed(station(UNTICKED, "product-srs")),
                     present=("PRD", "FINISH_LINE"))

        start(world.engine, "PRD,FINISH_LINE")

        assert world.engine.store.load().ended == chain.CycleEnd.SETTLED.value
        assert RETIRE not in world.processes.launched

    def test_a_walk_ending_settled_with_no_setup_seed_starts_no_retire(self):
        world = walk(seed=None, present=("PRD", "FINISH_LINE"))

        start(world.engine, "PRD,FINISH_LINE")

        assert world.engine.store.load().ended == chain.CycleEnd.SETTLED.value
        assert RETIRE not in world.processes.launched


class TestTheExamples:
    def test_a_halt_at_the_fdr_with_every_line_ticked_starts_one_retire(self):
        world = walk(seed=FULL_TEMPLATE_SEED, present=DOCUMENTS_THROUGH_THE_SDD, codes=[1])

        start(world.engine, THE_WHOLE_SPINE)

        assert world.engine.store.load().ended == chain.CycleEnd.MACHINERY.value
        assert world.processes.launched == [through_skill("product-fdr"), RETIRE]

    def test_a_spine_walked_out_with_the_fdrs_companion_open_ends_left_for_the_owner_and_starts_one_retire(
            self):
        world = walk(seed=FULL_TEMPLATE_SEED, present=DOCUMENTS_THROUGH_THE_SDD + ("FDR",))
        world.files.files[FDR_COMPANION] = "# open"

        start(world.engine, "FDR")
        world.finish()

        assert world.engine.store.load().ended == chain.CycleEnd.LEFT_FOR_THE_OWNER.value
        assert world.processes.launched.count(RETIRE) == 1
        assert world.processes.launched[-1] == RETIRE

    def test_an_owners_added_unticked_line_holds_the_retire_back(self):
        world = walk(seed=prd_and_finish_line_seed("- [ ] call the client"),
                     present=("PRD", "FINISH_LINE"))

        start(world.engine, "PRD,FINISH_LINE")

        assert world.engine.store.load().ended == chain.CycleEnd.SETTLED.value
        assert RETIRE not in world.processes.launched

    def test_a_recheck_whose_commit_was_refused_because_another_path_is_staged_starts_no_retire_and_sends_the_messages_the_base_sends(
            self):
        world = walk(seed=prd_and_finish_line_seed(), present=("PRD", "FINISH_LINE"))
        world.repository.staged = ["some/other/path.md"]
        without = walk(seed=None, present=("PRD", "FINISH_LINE"))

        start(world.engine, "PRD,FINISH_LINE")
        start(without.engine, "PRD,FINISH_LINE")

        assert RETIRE not in world.processes.launched
        told = [message for message in world.notifier.messages
                if message not in without.notifier.messages]
        assert len(told) == 1 and "other paths are staged" in told[0]

    def test_an_uncommitted_edit_the_owner_made_to_the_seed_starts_no_retire(self):
        committed = ticked_prd_and_finish_line_seed()
        world = walk(seed=committed + "a note the owner added\n", head=committed,
                     present=("PRD", "FINISH_LINE"))

        start(world.engine, "PRD,FINISH_LINE")

        assert world.engine.store.load().ended == chain.CycleEnd.SETTLED.value
        assert RETIRE not in world.processes.launched

    def test_two_seeds_at_the_root_or_one_of_another_name_start_no_retire(self):
        two = walk(seed=ticked_prd_and_finish_line_seed(), present=("PRD", "FINISH_LINE"))
        two.seed_disk.files[f"{SEEDBED}/2026-11-18_define-the-product.md"] = (
            ticked_prd_and_finish_line_seed())
        another_name = walk(seed=None, present=("PRD", "FINISH_LINE"))
        another_name.seed_disk.files[f"{SEEDBED}/2026-11-17_something-else.md"] = (
            ticked_prd_and_finish_line_seed())

        for world in (two, another_name):
            start(world.engine, "PRD,FINISH_LINE")

            assert world.engine.store.load().ended == chain.CycleEnd.SETTLED.value
            assert RETIRE not in world.processes.launched

    def test_a_stop_after_a_recheck_left_every_line_ticked_and_committed_ends_stopped_with_no_recheck_and_one_retire_after_the_stop_is_written(
            self):
        world = walk(seed=prd_and_finish_line_seed(), present=("PRD", "FINISH_LINE"))
        start(world.engine, "PRD,FINISH_LINE,SRS")
        assert world.processes.launched == [through_skill("product-srs")]
        assert "- [ ]" not in world.seed()
        world.take_away("PRD")

        world.engine.stop(STOPPED_AT)

        assert world.engine.store.load().ended == "stopped"
        assert box_of(world.seed(), "product-prd") == TICKED
        assert world.processes.launched == [through_skill("product-srs"), RETIRE]
        assert world.processes.ended[-1] == "stopped"

    def test_a_stop_with_the_sdd_line_unticked_starts_no_retire(self):
        world = walk(seed=FULL_TEMPLATE_SEED, present=DOCUMENTS_THROUGH_THE_SDD[:-1])
        start(world.engine, "SDD")
        assert box_of(world.seed(), "product-sdd") == UNTICKED

        world.engine.stop(STOPPED_AT)

        assert world.engine.store.load().ended == "stopped"
        assert RETIRE not in world.processes.launched

    def test_a_late_advance_after_the_end_starts_no_retire_and_counts_the_reentry_as_the_base_does(
            self):
        world = walk(seed=prd_and_finish_line_seed(), present=("PRD", "FINISH_LINE"))
        start(world.engine, "PRD,FINISH_LINE")
        assert world.processes.launched == [RETIRE]

        result = world.engine.advance("completed")

        assert result.acted is False
        assert world.processes.launched == [RETIRE]
        assert world.engine.store.load().reentries == 1

    def test_a_retire_start_leaves_the_seed_at_the_root_and_writes_nothing_under_trail_drop_or_context_ppm_and_makes_no_commit_beyond_the_rechecks(
            self):
        world = walk(seed=prd_and_finish_line_seed(), present=("PRD", "FINISH_LINE"))

        start(world.engine, "PRD,FINISH_LINE")

        assert world.processes.launched == [RETIRE]
        assert world.seed_disk.files.get(SEED_PATH) is not None
        everywhere = [path for path, _ in world.files.writes] + list(world.seed_disk.files)
        assert [path for path in everywhere
                if "/trail/" in path or "/drop/" in path or "CONTEXT_PPM" in path] == []
        assert [commit["relative"] for commit in world.repository.commits] == [SEED_RELATIVE]

    def test_an_open_station_does_not_hold_the_retire_start_back(self):
        world = walk(seed=prd_and_finish_line_seed(), present=("PRD", "FINISH_LINE"))
        world.seed_disk.files[
            f"{INSTANCE}/system/projects/{PROJECT}/journey/shukuba/2026-11-23_an-open-one.md"] = (
            "# an open station")

        start(world.engine, "PRD,FINISH_LINE")

        assert world.processes.launched == [RETIRE]


class TestTheRetireStartItself:
    def test_a_walk_with_a_retire_start_ends_as_the_same_walk_with_no_seed_and_the_retire_comes_before_the_on_end_command(
            self):
        world = walk(seed=prd_and_finish_line_seed(), present=("PRD", "FINISH_LINE"))
        without = walk(seed=None, present=("PRD", "FINISH_LINE"))

        start(world.engine, "PRD,FINISH_LINE", on_end="/hook")
        start(without.engine, "PRD,FINISH_LINE", on_end="/hook")

        on_end = ["/hook", chain.CycleEnd.SETTLED.value]
        assert world.processes.launched == [RETIRE, on_end]
        assert without.processes.launched == [on_end]
        assert world.processes.calls[1]["cwd"] == without.processes.calls[0]["cwd"] == INSTANCE
        with_end, without_end = world.engine.store.load(), without.engine.store.load()
        assert (with_end.ended, with_end.ended_reason) == (without_end.ended,
                                                           without_end.ended_reason)
        assert world.notifier.messages == without.notifier.messages
        assert world.processes.states[0] == world.files.files[STATE] == without.files.files[STATE]
        assert with_end.launches == without_end.launches == 0

    def test_the_retires_environment_carries_none_of_the_walks_per_run_variables(self):
        world = walk(seed=prd_and_finish_line_seed(), present=("PRD", "FINISH_LINE"),
                     environ=ENVIRONMENT)

        start(world.engine, "PRD,FINISH_LINE")

        (call,) = retire_calls(world)
        assert call["cwd"] == INSTANCE
        assert call["env"] == {"PATH": "/usr/bin"}

    def test_a_walk_started_with_a_forced_provider_starts_the_retire_on_that_provider(self):
        world = walk(seed=prd_and_finish_line_seed(), present=("PRD", "FINISH_LINE"),
                     environ=ENVIRONMENT)

        start(world.engine, "PRD,FINISH_LINE", forced_provider="codex")

        (call,) = retire_calls(world)
        assert call["env"] == {"PATH": "/usr/bin", "KENSAIAPP_AGENT_PROVIDER": "codex"}

    def test_the_engines_own_environment_is_unchanged_by_the_retire_start(self):
        world = walk(seed=prd_and_finish_line_seed(), present=("PRD", "FINISH_LINE"),
                     environ=ENVIRONMENT)

        start(world.engine, "PRD,FINISH_LINE", on_end="/hook")

        assert len(retire_calls(world)) == 1
        assert world.engine.environ == ENVIRONMENT

    def test_a_launcher_that_exits_nonzero_sends_one_message_naming_the_seed_and_exited_status_and_is_not_retried(
            self):
        world = walk(seed=prd_and_finish_line_seed(), present=("PRD", "FINISH_LINE"),
                     attempts=[(1, "")])
        without = walk(seed=None, present=("PRD", "FINISH_LINE"))

        start(world.engine, "PRD,FINISH_LINE", chain_name="product-docs")
        start(without.engine, "PRD,FINISH_LINE", chain_name="product-docs")

        assert len(retire_calls(world)) == 1
        told = [message for message in world.notifier.messages
                if message not in without.notifier.messages]
        assert len(told) == 1
        assert told[0].startswith(HEADLINE)
        assert SEED_RELATIVE in told[0] and "exited 1" in told[0]
        assert "could not be started" not in told[0]
        assert world.engine.store.load().ended == without.engine.store.load().ended

    def test_a_launcher_that_cannot_be_started_sends_one_message_naming_the_seed_could_not_be_started_and_the_errors_text(
            self):
        world = walk(seed=prd_and_finish_line_seed(), present=("PRD", "FINISH_LINE"),
                     attempts=[(None, "boom: no such file")])
        without = walk(seed=None, present=("PRD", "FINISH_LINE"))

        start(world.engine, "PRD,FINISH_LINE", chain_name="product-docs")
        start(without.engine, "PRD,FINISH_LINE", chain_name="product-docs")

        assert len(retire_calls(world)) == 1
        told = [message for message in world.notifier.messages
                if message not in without.notifier.messages]
        assert len(told) == 1
        assert told[0].startswith(HEADLINE)
        assert SEED_RELATIVE in told[0]
        assert "could not be started" in told[0] and "boom: no such file" in told[0]
        assert "exited" not in told[0]

    def test_the_failure_messages_read_as_change_text_writes_them(self):
        by_hand = (f"To start it by hand, run {CORE}/launchers/skill/launcher.sh nemawashi-retire "
                   f"{PROJECT} from the instance root. This did not change the walk.")
        opening = (f"{HEADLINE} — the Scrum Master's nemawashi-retire was not started on the "
                   f"setup seed {SEED_RELATIVE}: the skill launcher")
        for attempt, cause in (((1, ""), "exited 1."),
                               ((None, "boom: no such file"),
                                "could not be started: boom: no such file.")):
            world = walk(seed=prd_and_finish_line_seed(), present=("PRD", "FINISH_LINE"),
                         attempts=[attempt])

            start(world.engine, "PRD,FINISH_LINE", chain_name="product-docs")

            assert world.notifier.messages[-1] == f"{opening} {cause} {by_hand}"

    def test_a_retire_start_that_succeeds_sends_no_message_beyond_those_of_the_same_walk_with_no_seed(
            self):
        world = walk(seed=prd_and_finish_line_seed(), present=("PRD", "FINISH_LINE"))
        without = walk(seed=None, present=("PRD", "FINISH_LINE"))

        start(world.engine, "PRD,FINISH_LINE")
        start(without.engine, "PRD,FINISH_LINE")

        assert world.processes.launched == [RETIRE]
        assert world.notifier.messages == without.notifier.messages
