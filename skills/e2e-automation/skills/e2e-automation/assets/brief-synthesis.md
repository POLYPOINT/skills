<!-- Role brief for the Phase 2 synthesis agent (Analyst lane). The orchestrator fills the <placeholders> and saves it under briefs/. -->

Read first: briefs/common.md (all its rules apply).

# Brief — synthesis of the area analyses

## Goal

Merge the area outputs into one catalogue, one list of open questions and one register of suspected
defects, without losing or renumbering anything.

## Inputs

- All area folders: `analysis/areas/<area>/` for <areas>.
- Final messages of the Phase 1 and Phase 2 agents: <where the orchestrator saved them>.
- Scenarios from earlier work to include as they are: <list or "none">.
- Templates: `<paths to the open-questions, suspected-defects and doc-corrections templates>`.

## Method

1. Build `catalogue.json` (one JSON list of all scenario records) and `catalogue.md` from every area's
   scenarios. Keep every id. Where two areas describe the same scenario, set `merged_into` on one of
   them and say why. Never renumber.
2. Confirm every scenario's run mode: `automated`, `human` or `dropped` (with the reason). Then set
   `status` on every record: `merged` when `merged_into` is set, `dropped` when the run mode is
   `dropped`, otherwise `active`. Check that every record has its `expectations` list.
3. Collect every open question from every agent (the end of each `analysis.md`, the final messages)
   into `open-questions.md`. Deduplicate. Each question
   gets: who raised it, a recommended default, and what it blocks. End with an empty "Decisions taken" section.
4. Collect every suspected defect into `suspected-defects.md`: type, severity, origin, evidence at
   file level, and the scenario that will confirm or clear it. Add a "Not defects" section for alarms
   that were checked and cleared.
5. Write `doc-corrections.md` as an index of the area proposals: page, number of edits, proposed owner.
   Apply nothing.
6. Write at the head of `catalogue.md`: the totals per area (rows by verdict, gaps by risk, scenarios
   by run mode), every `OTHER-AREA` row with the scenario it landed in, and every place where two
   areas contradict each other about the same feature.

## Output (write only here)

`analysis/synthesis/`.

## Quality bar

- Every area scenario is in the catalogue exactly once, or has `merged_into`.
- Every `OTHER-AREA` row has arrived somewhere, or is listed as unresolved.
- Every question has a default; every suspicion has a confirming scenario.
- Nothing is stated as a confirmed defect on the strength of reading code alone.

## Final message

Scenarios in total and by run mode; merges; questions and how many block something; suspected defects
by type and severity; contradictions between areas; unresolved rows; any blocked action.
