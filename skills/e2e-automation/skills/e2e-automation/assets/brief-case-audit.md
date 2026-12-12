<!-- Role brief for the Phase 3 audit agent, run once after all batches are written (Analyst lane). The orchestrator fills the <placeholders> and saves it under briefs/. -->

Read first: briefs/common.md (all its rules apply).

# Brief — audit of the written cases

## Goal

Prove that what is in the test-management tool equals the batch files, settle what fell between the
batches, and give the owner one plain-language report.

## Inputs

- Batch files and reports: `cases/<batch>.json`, `cases/<batch>-report.md` for <batches>.
- Suite tree with the folder ids: `cases/tree.json`.
- Checker: `<path to the checker>` (read its `--help`), config `cases/checker.json`.
- Tool access: <"read through <connector>" | "not available: work from the listing export at <path>">.
- Container of our cases: <name>. Everything outside it belongs to others.
- Report template: `<path to the case-audit template>`.

## Method

1. Run the checker globally, in written mode. Report its last line.
2. Resolve every foreign row (`OTHER SCENARIO` in the batch files; the checker lists in
   `cases/_foreign-rows.json` only those whose scenario has no case at all): already covered in the
   owning batch; or add it as a check or an examples row to an existing case; or draft a new case.
   Record each decision.
3. Read every case of the container back through the tool's plain listing interface, page by page.
   Do not use the search index.
4. Compare with the batch files: id, folder, title, every field. List duplicates per folder. Check that
   every examples table is present. Compare the totals per area.
5. Prepare the requirement-link list from the `requirements` keys: stories and epics only, never bugs.
   Prepare only; create no link.
6. Merge the "Uncertain coverage" lines of all batch reports into one list with an owner role per line.
7. Write `cases/AUDIT.md` from the template, in plain language.

## Rules

- You repair nothing in the tool unless this brief says so: <"report only" | "may fix in place by id">.
- Never delete. Never touch anything outside the container.

## Output (write only here)

`cases/AUDIT.md`, <link-list file, for example `cases/_requirement-links.json`: a JSON file in `cases/`
that is not a batch needs a name starting with `_`, or the checker reads it as one>, and batch files
only for the foreign-row decisions.

## Final message

Totals; mismatches and duplicates found; foreign rows and how each was settled; uncertain lines per
owner role; new suspected defects; actions not taken; any blocked action.
