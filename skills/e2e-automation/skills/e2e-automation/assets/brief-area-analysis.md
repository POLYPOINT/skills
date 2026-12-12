<!-- Role brief for a Phase 2 area agent, one per functional area (Analyst lane). One template for all areas: the orchestrator fills only the <placeholders> and saves it under briefs/. -->

Read first: briefs/common.md (all its rules apply).

# Brief — area analysis: <area>

## Goal

Reconcile the manual tests of this area with today's code, and turn the result into scenarios that a
machine can check.

## Inputs

- Legacy pages of the area: <page ids>, exported in `analysis/sources/pages/`. For a page that is missing
  there: <how to read the documentation tool, read-only | "no access: list the missing pages">.
- Inventory entries of the area: <feature ids or files> in `analysis/inventory/`.
- Core regression set: `analysis/sources/core-set.md`. Stage hazards: `analysis/inventory/automation/stage-hazards.md`.
- Scenario-id prefix: `<PREFIX>`. Code at commit <commit>.
- Notes for this area: <what is covered elsewhere, known decisions, embedded screens>.
- Templates: `<path to scenario template>`, `<path to doc-corrections template>`.

## Produce, in this order

1. `pages/`: export any page or child page with steps that is not exported yet (redacted, with header).
2. `rows.md`: one row per test step or check on the pages. Id `<source id>#<n>`. Columns: id, title,
   steps (short), expected, roles or users, environment named, prerequisites.
3. `analysis.md`: verdict counts first; then the key facts from the code (numbered, cited); then per
   page: row → verdict: reason (evidence) → scenario id. Verdicts: `CURRENT`, `OUTDATED` (what changed,
   corrected steps and expectation), `OBSOLETE` (evidence), `UNVERIFIABLE` (what is not visible, who
   could tell), `DUPLICATE` (of which row), `OTHER-AREA` (which area). End the file with two lists, each
   entry with a local id: suspected defects (with the scenario that will confirm or clear each one) and
   open questions (with your recommended default).
4. `doc-corrections.md`: concrete edits per page. Proposals only; edit nothing.
5. `gaps.md`: features of the area that no row touches. Columns: gap id, feature ids, what is
   untested, risk and why, recommendation (E2E or lower-level test, with the reason).
6. `scenarios.md` and `scenarios.json`: the scenarios and their JSON records, in the template's format.
7. `data-plan.md`: per scenario the actors by role, the objects (and dates, where data is dated) it owns,
   and the state it changes that others can see. Say which scenarios cannot run side by side.
8. `manual-only.md`: scenarios no automation can execute (they stay in `scenarios.md` with run mode
   `human`), each with the reason and the closest automatable substitute.

If the area is larger than your budget: core regression set first, then high-risk gaps, then the rest.
List what you did not reach.

## Output (write only here)

`analysis/areas/<area>/`.

## Quality bar

- Every row has exactly one verdict with evidence, and maps to a scenario or is dropped with a reason.
  The verdict counts add up to the row count.
- Every scenario has a concrete oracle. "Looks right" is not an oracle.
- Expectations come from the code and the current label files; a legacy page is the source of the intent only.
- No scenario triggers a stage hazard.
- A suspected defect does not bend an expectation: the scenario states the correct behaviour, and the
  suspicion is listed with the scenario that will confirm or clear it.
- A test that no pipeline runs today is not coverage and never justifies dropping a row.

## Final message

Rows by verdict; gaps by risk; scenarios by run mode; rows handed to other areas; the three to five
most important findings; suspected defects (security ones marked); open questions, each with your
recommended default; what you did not reach; any blocked action.
