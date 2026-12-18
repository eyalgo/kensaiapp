# PRD open issues — onboarding

> Companion to `PRD.md`. Answer inline, commit this file, then re-run `product-prd`.
> The producing run preserves answered companions in `trail/prd/` before folding them;
> absence of this companion is the done signal.
>
> No producing run wrote this companion. An interactive session opened it on 2026-12-18, after the
> 0.8.0 release fixes merged to `main` at `c7eade45c` and changed onboarding's doctor, setup script
> and install list in ways the PRD does not describe.

## 1. Open issues — product-defining questions with no answer yet

None.

## 2. Choices to confirm — the CPO drafted a best-effort answer; confirm or override

None.

## 3. Directives — an external action the owner confirms as a gate

None.

## 4. Raised from downstream — an item from a seat that did not write the PRD

### 4.1 The doctor's fourth group, and the analyzers the setup and the install list now carry

- **Raised by:** an interactive session, at the owner's direction — 2026-12-18.
- **Tracked by:** the 0.8.0 release fixes, merged at `c7eade45c` (presence's finding
  `docs/findings/2026-12-18_the-0-8-0-cut-stops-on-the-code-quality-step-the-name-scan-and-a-red-suite.md`, § 2).
- **What it blocks:** a PRD that states what onboarding is. The release's front door describes
  setup and the doctor, and the PRD now says less than the product does.
- **Where it shows:** § Core Features, **The three groups** (`PRD.md:L165`), names Required,
  Needed by the product and Optional only; **The install list** (`PRD.md:L247-L249`) installs
  only the required tools and the ones needed by the product; the doctor's output "reads as three
  labelled groups" (`PRD.md:L303`); Scope (In) sorts the doctor "into the three groups"
  (`PRD.md:L310`); and § The full ambition (`PRD.md:L104-L106`), user flows 1 and 3
  (`PRD.md:L148`, `L152-L154`) and the edge case **A tool too old** (`PRD.md:L283`) repeat the
  three groups. The product on `main` has four:
  - `onboarding/doctor.sh:L4-L8` — "sorted into four groups: Required …, Needed by the product …,
    Needed by the code-quality step (the five analyzers a walk's `code-quality` step runs, each at
    exactly the version core pins) and Optional …". A quality entry's number "is not a minimum but
    the one version the code-quality step accepts" (`L50-L51`), so the doctor reports such a tool
    present, missing or at the wrong version; the verdict still fails only for a required tool.
  - `onboarding/Brewfile` installs `scc` and `shellcheck`.
  - `onboarding/setup_tool_offers.sh`, `setup_quality_tools`: setup offers Homebrew for a missing
    scc or shellcheck, names the install command for jscpd, Lizard and rust-code-analysis, which
    Homebrew does not carry at their pins, names an analyzer at another version with its pin, and
    does not stop the setup when Homebrew installs an optional analyzer past its pin
    (`onboarding/setup.sh`, `setup_brew_install`). Declining one is a finished setup.
- **If a document has to be written:** none — `product-prd` folds this into the PRD. The finish
  line is the CPO's to check for the same three-group wording.
- **Answer:** The owner, 2026-12-18, verbatim: "if the onboarding requirement is maintained here,
  then update it." Fold the fourth group, *Needed by the code-quality step*, into every place the
  PRD states the groups, the doctor's states for it (present, missing, wrong version against an
  exact pin), the install list's scc and shellcheck, and the setup's analyzer offer, as the product
  on `main` at `c7eade45c` has them. This records what was built; it adds no wanted behaviour and
  leaves the fresh-clone success bar as it is. The exact analyzers are a fact about the
  code-quality step, which the owner has ruled to rework (one tool per language, a seed in
  product-development), so the PRD names the group and its rule (the analyzers the code-quality
  step pins, at exactly those versions) rather than freezing the five names.

**How it closes.** `product-prd` folds the answer on its next run and clears this companion when
nothing remains unresolved.
