<!-- Batch file: cases that continue on a later day or at a later clock time. The writer fills it; the orchestrator copies each line into the due items of HANDOVER.md, because timers die with the session. -->

# PHASE-PLAN — batch `<batch>`

Environment: `<environment name>` · Phase state file: `<path>`

A phase case is done only when its last phase is green. Until then its persons stay reserved:
list them, so that no other agent locks them.

| Earliest start                                            | Why not earlier                                            | What                    | Exact command                                       | Persons reserved (keys) | Expected | Done                                     |
| --------------------------------------------------------- | ---------------------------------------------------------- | ----------------------- | --------------------------------------------------- | ----------------------- | -------- | ---------------------------------------- |
| `<date rule and clock time, for example D+1 after 12:30>` | `<the nightly job, the expiry, the midnight it waits for>` | case `<id>` phase `<n>` | `<one-case runner command with phase and run name>` | `<keys>`                | `<GREEN  | PRODUCT at step … (see QUESTIONS Q<n>)>` | `<run name, result | open>` |

## State handed from phase to phase

| Case | What phase 1 left (object, day, id key in the phase state file) | Undo if phase 2 never runs |
| ---- | --------------------------------------------------------------- | -------------------------- |
