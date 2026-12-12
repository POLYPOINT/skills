<!-- Report of one run or rehearsal, written by the orchestrator (or a triage agent) after triage. One file per run under pipeline/, next to the rehearsal reports. Every red gets a root-cause tag from the key, and every fix says where it takes effect. -->

# Run report — `<run name>` (`<rehearsal | real run | release proof>`)

| Item                                     | Value                                                       |
| ---------------------------------------- | ----------------------------------------------------------- |
| Run day                                  | `<date>` (`<weekday>`)                                      |
| Started – ended                          | `<time>` – `<time>` (`<duration>`)                          |
| Profiles                                 | `<profiles>`                                                |
| Build under test                         | `<version or commit of the system under test>` on `<stage>` |
| Harness commit                           | `<commit>`                                                  |
| Template revision                        | `<revision>` built `<date>` from seed `<commit or hash>`    |
| Compared with                            | `<previous run of the same profile>`                        |
| Results sent to the test-management tool | `<no                                                        | yes, run <id>>` |

## Totals

| Profile     | Cases | Passed | Failed | Not run | Excluded | NEW   | SAME  | CHANGED | KNOWN |
| ----------- | ----- | ------ | ------ | ------- | -------- | ----- | ----- | ------- | ----- |
| `<profile>` | `<n>` | `<n>`  | `<n>`  | `<n>`   | `<n>`    | `<n>` | `<n>` | `<n>`   | `<n>` |

Regressions (label `NEW` with outcome failed): `<n>` — `<case ids with their tag, or none>`

## Tag key

| Tag       | Meaning                                                 |
| --------- | ------------------------------------------------------- |
| `PRODUCT` | The product differs from the case; code reference given |
| `TEST`    | Selector, timing or harness problem                     |
| `SEED`    | Data the seed should have provided                      |
| `ENV`     | Stage outage, slowness, network, redeploy               |
| `PROFILE` | By design not on this profile or build                  |
| `RUN-DAY` | True only for this run's calendar day                   |
| `KNOWN`   | Ticketed, or an accepted deviation                      |

Takes effect: **run** = next run on the new harness commit · **clone** = next clone ·
**template** = only after the next template build, and only if the run uses the new revision.

## Blocks (one cause, many cases)

| Cause | Cases (count, ids) | Tag | Evidence | Fix | Takes effect |
| ----- | ------------------ | --- | -------- | --- | ------------ |

## Single reds

| Case   | Result   | Class     | Label     | Tag | Failing step | First error line | Screenshot | Fix              | Takes effect |
| ------ | -------- | --------- | --------- | --- | ------------ | ---------------- | ---------- | ---------------- | ------------ |
| `<id>` | `<failed | not run>` | `<BLOCKED | ENV | TEST         | PRODUCT>`        | `<NEW      | SAME, streak <n> | CHANGED      | KNOWN <ticket>>` | `<tag>` | `<step>` | `<line>` | `<path>` | `<fix, or draft reference>` | `<run | clone | template | —>` |

## Unexplained

| Case | What was checked |
| ---- | ---------------- |

## Stage outages during the run

Not reds of the suite. Kept apart so that a pattern becomes visible.

| Time | What the run showed | What it really was | Cases affected | Evidence |
| ---- | ------------------- | ------------------ | -------------- | -------- |

## Slow calls (for the optimisation backlog)

| Endpoint | Timings | Data size | Cases affected | Our seed ruled out? |
| -------- | ------- | --------- | -------------- | ------------------- |

## Newly green

`<case ids, with the fix that made them green>`

## Fixes from the previous report: did they take effect?

| Fix | Was due at | In this run? (commit, revision) | Result |
| --- | ---------- | ------------------------------- | ------ |

## Leftovers and cleanup

`<What teardown removed, what is still on the shared stage or the environment, and the undo.>`

## Decisions needed from the owner

1. `<question answerable with yes/no or a choice; recommended default>`

## Next

1. `<fixes handed out, by area>`
2. `<template rebuild needed: yes/no, why>`
3. `<next run: when, which profiles; outside the stage's redeploy window>`
