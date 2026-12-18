<!-- Delta brief for a re-run of fixed cases (Runner lane). The orchestrator fills the <placeholders> and saves it under briefs/. Pattern: original brief + runbook + a short list of differences + what the re-run is meant to prove. -->

Read first: briefs/common.md and `<path to the runner brief used for the first run>`. All their
rules apply, with the differences below.

# Re-run brief — run `<run name>-rerun`

You re-run `<n>` automated tests against the seeded environment `<environment name>`, **one at a
time**, and record the results locally. You do not fix or edit anything: you execute, observe
and report faithfully.

## Context: what this re-run is meant to prove

The run `<first run name>` failed these cases because `<root cause in one or two sentences>`.
Since then `<what was changed: test, seed, facts or case text; by whom>`.

This re-run checks whether `<the exact claim, for example: the cases pass now that the facts hold
the right identifier>`. A case that still fails is a useful result: report it exactly.

## Differences from the first run

- Cases, in this order: **`<id>, <id>, <id>`**. Nothing else.
- Run name: `<run name>-rerun`. A new name, so that the evidence of the first run stays intact.
- Preflight first. If it fails, stop and report the failing check (key names only).
- `<Results are recorded locally only.>`
- `<Any difference in commands, locks or actors since the first run.>`
- `<Known notes for this machine or environment, for example a command that is not available.>`

## Final message, at most 200 words

The result table (case id → result → start–end → minutes → class, with the first error line for
each failure), for each case whether the claim above held, total wall-clock minutes, and any
blocked action.
