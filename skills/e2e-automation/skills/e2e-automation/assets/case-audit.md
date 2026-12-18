<!-- Template for cases/AUDIT.md: the plain-language audit of all written cases (end of Phase 3). Filled by the audit agent; the orchestrator presents it to the owner and keeps the "answered / applied" notes current. -->

# Audit of the test cases — <effort name>, <date>

## Result in short

<Three to five sentences: how many cases, whether tool and files agree, what is unsure, what the owner must decide.>

## Totals

| Area   | Browser | Companion | Manual | Total |
| ------ | ------- | --------- | ------ | ----- |
| <area> | <n>     | <n>       | <n>    | <n>   |

Layer: <n> E2E, <n> API. Outlines: <n>. Severity: <counts>. Priority: <counts>. Regression flag on: <n>.
Checks (expectation → case): <n>. Twin decisions: <n> (<n> twins, <n> "not host-dependent" with a reason).

## Smoke set (priority High)

| Area   | Case       | Title   |
| ------ | ---------- | ------- |
| <area> | <case key> | <title> |

## A. Structure check

<Checker result, last line quoted. Scenarios placed, merged, dropped. Row counts per batch against the analysis.>

## B. Rows between batches

| Row             | From batch | Belongs to    | Settled how                                                                  |
| --------------- | ---------- | ------------- | ---------------------------------------------------------------------------- |
| <source id>#<n> | <batch>    | <scenario id> | <already covered by <case> / examples row added to <case> / new case <case>> |

## C. Read-back from the tool

<How the cases were read (plain listing, pages of <n>). Cases read: <n>. Mismatches: <n>. Duplicates per folder: <n>. Examples tables present: <n> of <n>.>

## D. Requirement links (prepared only)

<n> stories and epics, <n> links over <n> cases, in <file>. Skipped: <n> bugs and <n> other keys. No link was created.

## Uncertain coverage

| Case       | Tool id | What is unsure                                                    | Who can answer                                                         |
| ---------- | ------- | ----------------------------------------------------------------- | ---------------------------------------------------------------------- |
| <case key> | <id>    | <the question in plain language, answerable without reading code> | <product owner / legacy-system team / developers / QA / the first run> |

## New suspected defects and observations

| Case       | What was seen    | Evidence         | Proposed next step                                 |
| ---------- | ---------------- | ---------------- | -------------------------------------------------- |
| <case key> | <plain language> | `<file>:<lines>` | <question / ticket draft / wait for the first run> |

## Follow-ups applied

<Empty at first. Later: date, what was answered, what was changed, with a link to the write log.>

## Actions not taken

- <Blocked actions, or "No action was blocked.">
- Not done, on purpose: <no requirement link created; no case deleted; nothing outside the container touched; no environment accessed>.
