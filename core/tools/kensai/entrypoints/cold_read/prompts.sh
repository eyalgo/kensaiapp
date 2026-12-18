#!/usr/bin/env bash
#
# prompts.sh (cold_read) — composes the fixed prompts a cold-read's readers are handed: one for
# each file under judgment and one for the seam reader, each ending with the same commit
# instruction and retry rule. Sourced by <CORE>/launchers/cold-read/launcher.sh, never run. A
# sourced library sets no shell options, and its functions read the launcher's own variables
# ($CORE_DIR, $INSTANCE_ROOT, $SKILLS_ROOT, $skill, $skill_rel, $station_slug, $with_seam,
# $substance_count and the `substance` array).
# Version: 1.0.1 — the commit builder moves to the entrypoints layer
# Version: 1.0.0 — split out of core/launchers/cold-read/launcher.sh, which was over its file budget
#
# WHY THIS EXISTS
#   core/launchers/cold-read/launcher.sh was 695 lines against the shell budget of 400
#   (core/doctrine/engineering/languages/shell/conventions.md § File and function budget). What a
#   reader is told is one job, apart from deriving the readers and launching them.

# --- the three fixed prompts ------------------------------------------------------------
#   Names the job, the subject, the scope adaptation, where the report goes, and how it commits.
#   Never restates the lens or the contract (the kensaiapp-auditor agent loads both itself) and
#   never asks for a fix — the hard constraint this whole launcher exists to hold
#   (ad_hoc_plan.md § Hard constraint). Every interpolated value below is Task 1's own derived or
#   validated output; no caller argv reaches either template.
#
# The commit instruction + retry rule are identical in both templates but for the --add path and
# --subject wording, so they are built once and appended to whichever body calls for them.
_commit_and_retry_block() {
  # arg: <report-path> <subject-topic>
  local report_path="$1" topic="$2"
  cat <<COMMIT_EOF
Then commit that ONE file, and nothing else, through the builder:
    "$CORE_DIR/tools/locked_python.sh" "$CORE_DIR/tools/kensai/entrypoints/commit_builder/commit_builder.py" --repo "$INSTANCE_ROOT" commit --add "$report_path" --actor kensaiapp-auditor --directional "Shukuba: $station_slug — progress: <one line of your own, about what you found>" --subject "<a short subject line you write, about $topic>" --body "<a short body you write>" --surface "Claude Code" --co-authored-by "Claude <noreply@anthropic.com>"
Compose the --subject, the --body, and the text after "progress:" yourself, in your own words, about your own read. Everything else in that command is fixed exactly as shown.

Other readers may be committing to this same repo at this same moment. If that command is refused, and the refusal names a path that is not $report_path, that means another reader staged in between — this is expected, not an error. Re-run the IDENTICAL command again, unchanged. A refusal makes no commit and unstages what that command staged. Your report file stays on disk exactly as you wrote it, so retrying is safe. Wait a different number of seconds before each retry — never the same interval twice, and never immediately — and retry at most 5 times total. Never add any extra flag to that command, especially not one that would skip the check keeping your commit scoped to your own report: the builder calls that check the staged-set guard, and its --take-index flag is exactly the waiver for it — do not pass it, ever. If all 5 attempts are refused, report the last refusal's text verbatim and stop.

Then stop.
COMMIT_EOF
}

compose_file_prompt() {
  # args: <index 1-based> <substance-path> <report-path>
  local idx="$1" path="$2" report_path="$3"
  local seam_note="" other_reader_note=""
  if [ -n "$with_seam" ]; then
    # with_seam is set exactly when substance_count > 1, i.e. exactly when other readers exist —
    # a single-substance skill has one reader total, so there is no "other reader" to mention.
    seam_note=" — and a third reader is comparing this file against the others at the seam, if one is running for this stack"
    other_reader_note=" Do not read another reader's report, including the seam reader's if one is running — every reader in this run is blind to every other reader's report."
  fi
  cat <<FILE_PROMPT_EOF
You are doing a blind cold-read, as one of several independent readers over the '$skill' skill's producing stack — a kaizen step 2 read. Load your own contract and your own lens first, exactly as your agent instructions already tell you to; nothing here restates either of them.

YOUR SUBJECT — the ONE file under judgment, and the only file you inventory or rank findings in:
    $SKILLS_ROOT/$path
This is entry $idx of $substance_count in $skill_rel/stack.json.

READING SCOPE — hold this line exactly:
  - One file is under judgment: the path above. Any OTHER file in the instance may be opened and read AS EVIDENCE about it — to resolve a path, field or flag it references, or to name the owner of a fact it states (the lens requires this: "name the owner, or you have no finding"). Doing that is expected, not a deviation.
  - No other file is a subject. Do not inventory it, do not rank findings in it, do not judge it, and do not treat it as the ruler your subject is measured against.
  - The counterpart substance file(s) of this same stack.json are not read for content at all — existence and how they are named, nothing more. A different reader is judging each of them right now, blind to you as you are to them${seam_note}.
  - No sibling comparison: do not ask which mechanics THIS skill's stack carries that a different skill's does not — that is a separate question for a separate moment, never this round. The one allowance: once you have already named the owner of a fact, naming a further file that also carries it is ownership evidence, and that is fine.

Report what you opened: your report needs a resolution table naming every file you opened beyond your subject and what you checked in it there — that is what makes the line above auditable rather than assumed.

Open your report with a header naming: the absolute target above, with its version and line count; the lens and contract versions you loaded; the reading-scope line above, in your own words; and that no artifact, product, prior round or suspicion was supplied to you.

Do not fix anything. Do not read your subject a second time.${other_reader_note}

Write your report to exactly: $INSTANCE_ROOT/$report_path

FILE_PROMPT_EOF
  _commit_and_retry_block "$report_path" "this file's read"
}

compose_seam_prompt() {
  # arg: <seam-report-path>
  local report_path="$1"
  local subject_lines=""
  local i
  for i in "${!substance[@]}"; do
    subject_lines="${subject_lines}  - $SKILLS_ROOT/${substance[$i]}
"
  done
  cat <<SEAM_PROMPT_EOF
You are doing a blind cold-read, as the SEAM reader over the '$skill' skill's producing stack — a THIRD, DIFFERENT job from the per-file cold reads running concurrently with you right now. Your instructions here are NOT the same as theirs; do not assume they are, and do not read theirs to find out. Load your own contract and your own lens first, exactly as your agent instructions already tell you to; nothing here restates either of them.

YOUR SUBJECT SET — read together, as evidence about each other:
${subject_lines}
THE ONLY QUESTION YOU ARE ANSWERING: does anything in this stack contradict something else in it, or does one file assume a rule, field or behaviour that only a DIFFERENT file in this stack actually states? A rule one file assumes without the other stating it. A place the two disagree. That is your whole job, and nothing else is.

THE TEST for whether a finding is yours: if the finding does NOT need BOTH files to state it — if a reader holding only one of them could have found it alone — it is not yours. Leave it; a per-file reader already holds that file.

PROHIBITIONS — none of the per-file readers carry these in this form, because their job is different from yours:
  - Do not inventory either file. You are not producing a per-file finding list for either one.
  - Do not re-rank or restate anything a reader holding only one of these files would already have found alone.
  - Do not treat either file as the ruler the other is measured against, and do not treat either file as a subject in the per-file sense — your subject is the RELATIONSHIP between them, not either file itself.
  - No sibling comparison against a different skill's stack.

READING SCOPE — the same line the per-file readers hold, drawn for your job: any OTHER file in the instance may be opened and read AS EVIDENCE about the relationship between the files above — to resolve a path, field or flag one of them references, or to name the owner of a fact one of them states (the lens requires this: "name the owner, or you have no finding"). Doing that is expected, not a deviation. What it never becomes is a subject: nothing you open that way is inventoried, ranked, judged, or used as the ruler this stack is measured against.

Report what you opened: your report needs a resolution table naming every file you opened beyond the subject set above and what you checked in it there — that is what makes the line above auditable rather than assumed.

The per-file readers are reading these same files right now, one per file, blind to you and to each other. Their reports will land beside yours. Do not read either of their reports — you are blind to their findings exactly as they are to yours and to each other.

Do not fix anything. Do not re-read a file a second time once you have read it once.

Open your report with a header naming: each of the absolute targets above, with its version and line count; the lens and contract versions you loaded; that your job is the seam between them, not either file alone; and that no artifact, product, prior round or suspicion was supplied to you.

Write your report to exactly: $INSTANCE_ROOT/$report_path

SEAM_PROMPT_EOF
  _commit_and_retry_block "$report_path" "the seam"
}
