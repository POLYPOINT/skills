<!-- Report of one rehearsal (or one real run seen as a pipeline test). One file per rehearsal in pipeline/. The Builder writes it when the run has ended; the owner reads the first block. Case-level triage of the reds goes into the run report of reference 08, not here. -->

# Rehearsal `<n>` — `<date>` — `<one line: what this rehearsal was meant to prove>`

**Verdict:** `<proved it / did not prove it: why>` · **Pipeline result:** `<green / red: infrastructure / red: regression>`
**Next:** `<the one change before the next rehearsal, and where it takes effect: next run / next clone / next template build>`

## Setup

| Item                            | Value                                                                                                                   |
| ------------------------------- | ----------------------------------------------------------------------------------------------------------------------- |
| CI run                          | `<id or link>`; queued `<time>`, ended `<time>` (from the clock)                                                        |
| Parameters                      | rehearsal `<on/off>`, run day `<date, weekday>`, profiles `<names>`, keep environments `<yes/no>`, send results `<off>` |
| Test repository revision        | `<id>` (pinned at queue time)                                                                                           |
| Template revision               | `<id>`, built `<date>`, bundle commit `<id>`, anchor `<Monday>`; rebuilt for this run: `<yes/no, why>`                  |
| Product version                 | `<version on the clones>`                                                                                               |
| Changed since rehearsal `<n-1>` | `<one line per change>`                                                                                                 |

## Stages

| Stage                       | Result                                                    | Minutes | Note                                         |
| --------------------------- | --------------------------------------------------------- | ------- | -------------------------------------------- |
| Validate                    | `<ok / failed: check>`                                    |         |                                              |
| Template revision           | `<reused / rebuilt / failed>`                             |         |                                              |
| Clones                      | `<ok per profile / failed step id>`                       |         | gaps skipped: `<ids>` → `<n>` cases left out |
| Run                         | `<ended / stopped at <case>: reason>`                     |         | slots `<n>`                                  |
| Same evening / next morning | `<ran / skipped: rehearsal / skipped: main lane stopped>` |         |                                              |
| Report                      | `<ok / failed>`                                           |         |                                              |
| Teardown                    | `<clean / left: what>`                                    |         |                                              |

## Results per profile

| Profile  | Cases | Passed | Failed | Not run `[ENV]` | Skipped (gap, version, profile) | vs previous rehearsal                                         |
| -------- | ----- | ------ | ------ | --------------- | ------------------------------- | ------------------------------------------------------------- |
| `<name>` | `<n>` | `<n>`  | `<n>`  | `<n>`           | `<n>`                           | `<passed +n / −n; NEW <n>, SAME <n>, CHANGED <n>, KNOWN <n>>` |

Reds by root cause: `PRODUCT <n>` · `TEST <n>` · `SEED <n>` · `ENV <n>` · `PROFILE <n>` · `RUN-DAY <n>` · `KNOWN <n>`

## What the pipeline itself got wrong

One entry per pipeline or infrastructure defect. Seed and test defects are only counted above.

| #   | What happened          | Evidence (path, relative to the artifact) | Cause                         | Fix                | Takes effect                                    |
| --- | ---------------------- | ----------------------------------------- | ----------------------------- | ------------------ | ----------------------------------------------- |
| 1   | `<symptom, with time>` | `<path>`                                  | `<cause, or "not yet known">` | `<change, commit>` | `<next run / next clone / next template build>` |

## Checks

- [ ] Every stop published its marker and a screenshot.
- [ ] Run folders were collected for every profile, also where the main lane never started.
- [ ] Every sign-in stayed in its own clone (count of guard lines: `<n>`, mismatches: `<n>`).
- [ ] No test ran, and no teardown step fell, inside the shared stage's deployment window.
- [ ] Nothing of this run is left: environments `<none / ids>`, shared-stage objects `<none / list>`.
- [ ] "Needs evidence" lines closed by this rehearsal: `<numbers in the design document>`.

## Left behind and due

| What                      | Where                   | Why it is still there                | Who may remove it            | How                 |
| ------------------------- | ----------------------- | ------------------------------------ | ---------------------------- | ------------------- |
| `<object or environment>` | `<stage / provisioner>` | `<kept on purpose / cleanup failed>` | `<owner / next run's sweep>` | `<command or step>` |

## For the owner

- Decisions needed: `<numbered, each with a recommended default>`
- Slowness seen in the product (for the optimisation backlog): `<endpoint or screen, timing, data size>`
