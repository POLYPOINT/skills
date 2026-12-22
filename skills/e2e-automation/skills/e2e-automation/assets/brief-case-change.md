<!-- Role brief for an Analyst-lane agent that reviews queued case-text changes after Phase 3 (a run showed a case is wrong, a decision flipped a behaviour, a feature was retired). The orchestrator fills the <placeholders> and saves it under briefs/. -->

Read first: briefs/common.md (all its rules apply).

# Brief — case-text changes, queue of <date>

## Goal

For every queued doubt, decide from the code and the decisions on record whether the case, the product
or neither is wrong, and draft the exact change. You write nothing to any tool.

## Inputs

- The queue: `drafts/<queue file>`. Each entry: case id, what was seen, evidence, who raised it.
- Batch files (the case texts of record): `cases/*.json`. Decisions on record: <open-questions file, owner file>.
- Case standard and rules: `<path to the cases reference>`.
- Code at <branch or commit>: <paths>. Current label files: <paths>.
- Package template: `<path to the follow-up package template>`. Bug drafts: `<path to the bug-draft template>`.

## Method, per entry

1. Read the case in the batch file and the evidence.
2. **Search for sibling cases with the same behaviour** (same flow, same scenario, same Then). If one
   exists, the answer may be "duplicate of <case>" or "change both", never a new copy.
3. Check the behaviour in the code. Cite file and line.
4. Decide exactly one:
   - **Case wrong**: draft old → new for every changed field (title, description, preconditions, steps,
     examples, behaviour, severity). Keep one When and one Then.
   - **Product wrong**: the case stays. Draft the line `Known issue: <short text> (<ticket draft>)` and
     a bug draft. Mark the claim "needs second check": another agent re-checks it in the code before it
     becomes a ticket.
   - **Decision needed**: write the question with the options and your recommended default; propose
     `Recorded, not judged: …` for the description meanwhile.
   - **Retire or keep manual**: draft the phrase `Retired <date> (<who>): <reason>` or
     `Kept manual <date> (<who>): needs <reason>` and note that the case must leave the run lists.
5. Check that the new text passes the format rules (labels from current files, relative dates, no
   forbidden content) and say which checks and legacy rows of the batch file are affected.

## Output (write only here)

`drafts/<package folder>/`: `FOLLOWUPS.md`, `case-updates.json`, bug drafts, questions back.

## Quality bar

- Every "old" text is copied exactly from the batch file, so it can be compared with the live case.
- No expectation is changed only because a test is red.
- Every "product wrong" claim has file and line, and is marked for the second check.

## Final message

Entries by outcome (case wrong, product wrong, decision needed, retired, duplicate); the cases whose
tests must change after approval; questions for the owner; any blocked action.
