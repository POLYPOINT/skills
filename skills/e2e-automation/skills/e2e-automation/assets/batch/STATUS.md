<!-- Batch file: the state of every case of this batch. The writer updates the row after every case, not at the end. The orchestrator reads it instead of asking. -->

# STATUS — batch `<batch>`

Environment: `<environment name>` · Writer: `<agent>` · Updated: `<date time from the clock>`

Counts: GREEN `<n>` · PRODUCT `<n>` · ENV-DATA `<n>` · NEEDS-OPS `<n>` · PHASE `<n>` ·
NOT-AUTOMATABLE `<n>` · BLOCKED-`<reason>` `<n>` · TODO `<n>` · total `<n>`

| Case   | Key     | State              | Last run     | Class   | Fix rounds | Need / note                                      |
| ------ | ------- | ------------------ | ------------ | ------- | ---------- | ------------------------------------------------ |
| `<id>` | `<key>` | GREEN              | `<run name>` | —       | 0          | cleanup clean                                    |
| `<id>` | `<key>` | PRODUCT            | `<run name>` | PRODUCT | 1          | `<what differs>`; `<file:line>`                  |
| `<id>` | `<key>` | ENV-DATA           | `<run name>` | ENV     | 0          | `<exact data need>`; can seed: `<who>`           |
| `<id>` | `<key>` | NEEDS-OPS          | —            | —       | 0          | `<flag = value>`, line added to the window sheet |
| `<id>` | `<key>` | PHASE              | `<run name>` | —       | 0          | phase 2 from `<date rule, time>`; see PHASE-PLAN |
| `<id>` | `<key>` | NOT-AUTOMATABLE    | —            | —       | 0          | `<why>`                                          |
| `<id>` | `<key>` | BLOCKED-`<reason>` | —            | —       | 0          | `<what blocks>`; unblock: `<who>`                |
| `<id>` | `<key>` | TODO               | —            | —       | 0          | `<what is done, what is missing>`                |

## What each state needs written next to it

| State              | Required in "Need / note"                                                                      |
| ------------------ | ---------------------------------------------------------------------------------------------- |
| `GREEN`            | The run name in "Last run". Latest run passed every test, cleanup clean, nothing changed since |
| `PRODUCT`          | What differs, and the code reference (file and line)                                           |
| `ENV-DATA`         | The exact data need, and who can seed it                                                       |
| `NEEDS-OPS`        | The exact flag and value, or the exact admin step                                              |
| `PHASE`            | The earliest start and the exact command (also in `PHASE-PLAN.md`)                             |
| `NOT-AUTOMATABLE`  | Why, and what would make it possible                                                           |
| `BLOCKED-<reason>` | What blocks it, and who can unblock it                                                         |
| `TODO`             | Only when the session ended early: what is done, what is missing                               |

## Not confirmed yet

Greens that must not be marked automated, with the reason (cleanup failed, a helper changed
after the run, only one phase green, someone else's run, pending case-text change, lucky green
on a race, parked feature).

| Case | Reason | What clears it |
| ---- | ------ | -------------- |
