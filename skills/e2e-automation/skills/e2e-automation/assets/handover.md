<!-- HANDOVER.md skeleton. The orchestrator rewrites the file when a session ends, when its tools change, or at once when work is interrupted. Delete this comment: line 1 of the real file is the resume prompt. Newest state on top. -->

Resume with: "Resume the E2E automation of <project> from <e2e-root>/HANDOVER.md."

# Hand-over — <project> E2E, state <date hh:mm> (<normal end | INTERRUPTED: <why>; everything stopped>)

Read first: this file, the memory note `e2e-automation-<project>`, the tail of `PLAN.md` (from <date>).
Lanes and rules come from the skill file, not from this note. Do <first task> first, then the due items.

## Stopped mid-work, check first

<Only for an interrupted session; otherwise write "nothing". Check these before starting anything new.>

| Agent or task | Was doing (approved?)                                  | Its notes | May be half done                    | Lock it may still hold |
| ------------- | ------------------------------------------------------ | --------- | ----------------------------------- | ---------------------- |
| <agent id>    | <building … for <tool id> (<case key>, <short title>)> | <path>    | <what to verify on the environment> | <lock name, or none>   |

Timers and waiters that were cancelled, and due runs that did not happen: <list with the exact commands>.

## Where things are

- E2E root: <path>, commit <hash>, work branch <branch>. Not published yet: <what, or "nothing">.
- Working copies of agents: <paths and branches, or none>.
- Secrets: <path only>.
- Test-management tool: container <name>; connector <working | down since …>; queued writes in <file> (<n> pending).

| Environment | Purpose                           | Time-to-live ends | Owned by   | Destroyed on whose word |
| ----------- | --------------------------------- | ----------------- | ---------- | ----------------------- |
| <id>        | <pilot, template, clone of run …> | <date>            | <identity> | <owner                  | pipeline> |

## Numbers

Cases: <total>. `GREEN` <n> · `PRODUCT` <n> · `ENV-DATA` <n> · `NEEDS-OPS` <n> · `PHASE` <n> · `NOT-AUTOMATABLE` <n> ·
`BLOCKED-<reason>` <n> · `TODO` <n>. Marked automated in the tool: <n>. Last run: <name>, <passed/failed/not run>.

## Open, waiting for the owner

1. <question, yes or no> — default: <…> — blocks: <…>

## Environment changes still in place

| Change                        | Where                  | Made by (case, run) | Undo                                      |
| ----------------------------- | ---------------------- | ------------------- | ----------------------------------------- |
| <what was changed, old → new> | <environment or stage> | <tool id, run name> | <command, or the SEED file that holds it> |

## Rules that still hold

- Standing OKs are only these: <list from the profile>. Everything else is asked each time.
- <Rule specific to this effort, with its reason.>

## Due items

| Earliest start                    | What                                             | Lock                | Exact command | Undo              |
| --------------------------------- | ------------------------------------------------ | ------------------- | ------------- | ----------------- |
| <date hh:mm, and why not earlier> | <tool id> (<case key>, <short title>), phase <n> | <actor or resource> | `<command>`   | <command or file> |

## Approved (do not re-ask)

- <decision> (<date>)

## Facts learned (keep)

- <fact about the product, the stage or a tool that cost time to find>

## Paused on purpose

- <what> — because <why> — resume when <condition>

## Older states (history)

<Previous "state" blocks, newest first. Do not act on them.>
