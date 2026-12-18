<!-- The backlog of one area, cut into batches. Written by the orchestrator when planning Phase 5; kept directly under batches/ (one file per area when there are several). Writers read it; only the orchestrator edits it. -->

# BACKLOG — `<area>`

Cases: `<n>` in `<m>` batches · Updated: `<date time from the clock>`

## Batches

Cut by flow, 10–25 cases each. "Depends on" = a batch whose data or tests must exist first.
"Waits on" = an exclusive window or a stage-wide switch during which this batch must not run.

| Batch     | Flow                       | Cases (ids) | Count | Depends on | Waits on | Writer                     | State |
| --------- | -------------------------- | ----------- | ----- | ---------- | -------- | -------------------------- | ----- |
| `<batch>` | `<flow in business words>` | `<ids>`     | `<n>` | `<batch    | —>`      | `<not while <switch> is on | —>`   | `<agent | —>` | `<planned | writing | running | done, with the counts per state>` |

## Shared resources

| Resource                                                              | Who may use it | Lock          |
| --------------------------------------------------------------------- | -------------- | ------------- |
| `<person → actor keys>`                                               | `<batches>`    | `<lock name>` |
| `<singleton: companion client, privileged session, tenant-wide edit>` | orchestrator   | `<lock name>` |

## Exclusive window per switch

| Switch | Cases that need it | Value | Who runs it | Line in the window sheet |
| ------ | ------------------ | ----- | ----------- | ------------------------ |

## Not in any batch

| Case | Why (retired, out of scope, not automatable) | Decided by |
| ---- | -------------------------------------------- | ---------- |

## Lessons carried into the next batches

One line each: what happened → the rule. Move the general ones into the common brief.

-
