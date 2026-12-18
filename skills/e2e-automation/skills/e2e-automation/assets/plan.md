<!-- PLAN.md skeleton. The orchestrator creates it in Phase 0 at <e2e-root>/PLAN.md and is the only one who edits the upper part; the ledger is append-only. Back it up before a large rewrite. -->

# <project> — E2E automation plan (started <date>)

## Goal

<One sentence: what will exist at the end, and for whom.>

## Inputs

- Legacy test documentation: <where; how many pages or rows; fidelity of the export>
- Code: <repositories and the refs they are read at, read-only>
- Test-writing standard: <link | default of the skill>
- What is really executed today (the owner's answer, <date>): <which flows, how often, by whom>
- Already covered by other work: <what, where>

## Scope

In scope: <applications and functional areas>.

| Out of scope                 | Why      | Decided by, on |
| ---------------------------- | -------- | -------------- |
| <area, client, kind of test> | <reason> | <owner, date>  |

Explicit narrowings of today's practice (each one is a decision):

| Narrowing                                         | Counter-evidence (what today's practice still finds)    | Decided by, on |
| ------------------------------------------------- | ------------------------------------------------------- | -------------- |
| <for example: several client versions become one> | <for example: the last manual round found n bugs there> | <owner, date>  |

## Phases

| Phase                        | Status                  | STOP passed on                          | Notes |
| ---------------------------- | ----------------------- | --------------------------------------- | ----- |
| 0 Scope and setup            | <todo / running / done> | <date>                                  |       |
| 1 Discovery                  |                         | —                                       |       |
| 2 Scenario catalogue         |                         | <date>                                  |       |
| 3 Test cases of record       |                         | <tree: date; audit: date>               |       |
| 4 Pilot                      |                         | <date>                                  |       |
| 5 Automation in waves        |                         | —                                       |       |
| 6 Environments and seed data |                         | —                                       |       |
| 7 Pipeline and rehearsals    |                         | <schedule: date; sending results: date> |       |
| 8 Operate                    |                         | —                                       |       |

## Lanes

| Lane     | Model   | From   | Deviation accepted by the owner |
| -------- | ------- | ------ | ------------------------------- |
| Analyst  | <model> | <date> | <none>                          |
| Builder  | <model> | <date> | <none>                          |
| Runner   | <model> | <date> | <none>                          |
| Simplify | <model> | <date> | <none>                          |

Session lane now: <lane>. Agents in parallel: at most <3> (raised to <n> on <date>: <how disjoint ownership was shown>).

## Ledger (append-only; one line per hand-back or decision; time from the clock)

| When         | Who or what                   | Result, with key numbers                                | Output                      |
| ------------ | ----------------------------- | ------------------------------------------------------- | --------------------------- |
| <date hh:mm> | <agent id> (`briefs/<brief>`) | <done: n rows, n scenarios; n questions; blocked: none> | <path>                      |
| <date hh:mm> | decision (owner)              | <what was decided>                                      | <file where it is recorded> |
| <date hh:mm> | stopped by the owner          | <action>, do not redo without a new OK                  | —                           |

## Resume point (<date hh:mm>)

State: <two or three lines: what is done, what runs, what is published>.

Next steps:

1. <first thing to do, with the file or command>
2. <…>

Waiting on the owner: <numbered decisions, or "nothing">.
Stopped mid-work: <"none" | see `HANDOVER.md`, section "Stopped mid-work">.
