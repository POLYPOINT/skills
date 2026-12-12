<!-- Role brief for a Phase 3 case-writer agent, one per batch (Analyst lane). The orchestrator fills the <placeholders>, checks the batch notes against the analysis, and saves it under briefs/. -->

Read first: briefs/common.md (all its rules apply).

# Brief — write the cases of batch <batch>

## Goal

Turn the scenarios of this batch into test cases of record, in a local batch file that passes the
coverage contract. The file is the source of truth; the test-management tool is a target.

## Inputs

- Case standard: <link to the governing guide, or "the default standard: section 2"> plus the rules in
  sections 3, 4 and 6 of `<path to the cases reference>`.
- Scenarios: <id range> in `analysis/synthesis/catalogue.json`; details in `analysis/areas/<area>/`.
- Legacy rows of the batch: `analysis/areas/<area>/rows.md` and `analysis.md` (<n> rows).
- Suite tree: `cases/tree.json`. Folders of this batch: <areas and flows>. Placement exceptions: <list or "none">.
- Screens of this batch that a companion client embeds, derived from the code: <list or "none">.
- Batch file shape: `<path to the batch example>`. Checker: `<path to the checker>` (read its `--help`),
  run as `--config cases/checker.json cases/<batch>.json`.
- Writing to the tool: <"not allowed: stop when the checker passes" | "allowed, container <name>, after the probe">.

## Work loop

1. Read the scenarios, the rows and the verdicts. Read the code where an expectation is not exact enough
   to write a Then. Take labels from the current label files, not from the legacy pages.
2. Write `cases/<batch>.json`:
   - `cases`: one case per behaviour; variants of one behaviour as one outline case with an examples table;
   - `checks`: one entry per expectation of every scenario, with the cases that verify it;
   - `legacy_rows`: every row of the batch exactly once, with its cases or with exactly one of
     `OBSOLETE: <reason>`, `DUPLICATE of <row>`, `OTHER SCENARIO <id>`, `DROPPED: <reason>`;
   - `twins`: one decision per behaviour of an embedded screen (unsure counts as host-dependent);
   - `not_written`: active scenarios of the batch that get no case, with the reason.
3. Run the checker until it passes. Do not weaken a case to pass it; fix the gap it shows. A WARN is
   fixed too, or explained in the report.
4. Write `cases/<batch>-report.md`: counts, placement exceptions, deviations from the analysis, and
   "Uncertain coverage" with one line per guess.
5. Only if writing is allowed: write one case of each shape the batch has (plain, outline, manual,
   API-layer), read each back and compare every field; fix in place by id. Then bulk calls of at most 25, saving the
   returned ids into the batch file after each call. On an error or timeout, list the folder and create
   only what is missing. Run the checker again in written mode.

## Rules

- Never create a second copy of a case. Never delete. Never touch a folder or a case you did not create.
- Rows that belong to a scenario of another batch: mark `OTHER SCENARIO <id>` and list them in your
  final message, so they can be handed over.
- A guess is allowed when it is listed under "Uncertain coverage". A hidden guess is not.
- A new suspected defect goes into the report, not into the requirements tracker.

## Output (write only here)

`cases/<batch>.json`, `cases/<batch>-report.md`.

## Final message

Scenarios, cases (by runner, layer, outlines, smoke), checks, rows by outcome, twin decisions; the
checker's last line; tool id range and calls made (or "not written"); rows for other batches; the
uncertain lines; new suspected defects; any blocked action.
