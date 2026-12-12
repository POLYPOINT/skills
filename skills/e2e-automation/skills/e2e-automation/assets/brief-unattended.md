<!-- Delta brief for a night or weekend without the owner. The orchestrator fills it from what the owner stated before leaving and saves it under briefs/; every agent of the stretch reads it after the common brief. -->

# Unattended stretch <start> → <end | "until the owner says stop">

Read first: briefs/common.md; all its rules apply. This file adds to them and wins where it is stricter.

The owner is away. Goal: <for example: finish the missing tests, then bring every case to a final state>.
Stop condition: <…>. A `PRODUCT` difference is recorded and left as it is.

## What the owner stated before leaving

- Pre-approved: <for example: queueing pipeline <name>; commits and pushes on <work branch> after a clean
  `scripts/scan_staged.py`>. Nothing else.
- Branch: <work branch>. Never <long-lived branch>.
- Forbidden: <for example: cluster and cloud commands, restarting shared services, sending results to the
  test-management tool, new tickets, production>.

## Hard rules (every agent)

1. **No command that needs an approval.** Nobody is there to click, and a pending prompt stops the whole stretch
   without an error. Forbidden families: <cluster and cloud command-line tools>, any version-control write
   <except the pre-approved ones, orchestrator only>, elevated commands, every call to the test-management tool
   or the tracker, anything that asks for a secret, a password or a one-time code. If a call is blocked or
   denied: stop that line of work and report it; never try another way. When unsure, do not run it.
2. **Sign-in.** On `[SIGN-IN]`, `[GUARD]` or `BLOCKED`: stop everything and report. Never try a password twice.
3. **Never weaken an assertion.** At most <3> fix rounds per case, then classify it and move on.
4. **Log every seed before you make it**, with its undo, in <SEED file and seed catalogue>. Undo per-run seeds at
   the end of your run.
5. **Back up each file before editing it**, as a copy next to it (`<file>.bak-<prefix>`). Evidence goes to `<evidence path>`.
   `<compile check>` passes when you finish.
6. **Only the cases in your brief.** Other agents edit other tests at the same time. Shared helpers: additive
   changes only, named in your report.
7. **One agent on the environment at a time.** Your brief says whether it is you. That agent takes the lock,
   releases it at the end and leaves <single-session resource> as found: <exact state>.
8. **What needs the owner, the test-management tool or the tracker is not done.** Append a line to
   `drafts/<date>-owner.md`, in the section for its kind. Never rewrite another agent's lines.
9. **Mind the clock.** No test phase and no teardown inside <stage deployment window>. Check the queue before
   queueing a run.
10. **On a usage limit**: write your STATUS file first, then stop. Never switch to another model.
11. At the end, append one ledger line to `PLAN.md`, with the time from the clock.

## Orchestrator only: staying awake

1. **On every wake-up, start the next waiter before anything else.**
2. Waiter: `<command that polls the run and ends by itself after about 110 minutes, printing "done" or "still
running">`. Do not rely on session timers.
3. Keep <3> agents running; start the next one in the same turn one hands back.
4. Before the owner returns: fill the summary and "Decisions needed" in the owner file.

## Report of each agent

Per case: what changed, run name, final state with the reason. Seeds left in place. Files changed. Lines added
to the owner file. Every blocked or denied call.
