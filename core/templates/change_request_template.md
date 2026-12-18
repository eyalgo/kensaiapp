# Change request — <key>

*The PM-minted intake for one **飛び石 Tobiishi** — the single change the chain
(`core/launchers/change/launcher.sh <project>` → `core/tools/chain_development.py`) carries
through the pipeline. Lives at `system/projects/<name>/journey/tobiishi/<key>/change_request.md` (`<key>` =
`<YYYY-MM-DD>_<slug>`). The PM writes this when opening the Tobiishi, through `tobiishi-open`; `development-specs`
reads it as the pipeline's first input — it does **not** coin the key or scan a queue. **No `Project:`
field** — the project is implied by which project's `journey/tobiishi/` this sits in.*

---

**Request:** <casual natural-language description of the change to make>
**Category:** <feature | bug | refactor | nfdr>   <!-- set by the PM; refactor only when Behaviour is preserving, feature only when it is changing -->
**Behaviour:** <preserving | changing>   <!-- set by the PM; changing if the FDR-level contract (the behaviours the suite pins, or for a product with no code what its documents state), any public name, or what one accepts or returns changes or is added to; touching nothing existing does not make a change preserving — and, for nfdr, if what an enforcement command reports changes: a check that gains a rule, a new check, or a new CI job is changing even where no product behaviour moves -->
**Lane:** <small | full>   <!-- set by the PM at open: small only when all six clauses of `<CORE>/doctrine/flow/development_flow.md` § The small lane hold together, full otherwise; the chain reads the first word, and every value but small walks the full lane -->
**Classified because:** <the station or request line the two labels rest on>
**Size:** <fits | does not fit | not shown> — <the largest piece that must land whole, and why; for not shown, what is missing, the estimated files and the sealed change they were set beside>   <!-- set by the PM at open, by `<CORE>/prompts/pm_right_size.md` § The PM's size check; a record for later readers, which no step halts on -->

---

> **PLACEHOLDER — the PM fills this when opening the Tobiishi.** One change = one `change_request.md`.
> The chain finds the single active `journey/tobiishi/<key>/` and carries it. On the full lane: specs → spec-review → spec-fold → red-behaviour → design → plan (only when the design's `Needs a plan:` line reads `yes`) → content →
> implementation → changelog → code-integrity → security → close → audit → seal. On the small lane (`**Lane:** small`): red-behaviour and content passed with no launch, then
> implementation → changelog → code-integrity → security → close → seal. Either way the change is sealed to `journey/tobiishi/trail/` on merge.
