# Phase 5 — Automation in waves (Builder lane)

Read this when you plan batches, brief writers and runners, or mark cases automated.

## Contents

1. Batches and the backlog
2. Roles and their briefs
3. The writer's work loop
4. Final states of a case
5. Tests that are ready to run before their need is met
6. Offline work versus live runs
7. Locks
8. What "green" means, and when a case is marked automated
9. Clean runs and the triage of old reds
10. Questions for the owner
11. Product differences
12. Wave review and Simplify pass
13. Realistic numbers

## 1. Batches and the backlog

1. **Cut the backlog into batches of 10–25 cases by flow.** A batch is what one writer can bring
   to final states in one session, and one flow shares actors, data and helpers.
2. **Write the backlog table** (`assets/batch/BACKLOG.md`) with two dependency columns: which
   batch must run first, and which exclusive window or stage-wide switch a batch must wait for.
   A batch that runs while another batch has a switch turned produces reds nobody can explain.
3. **Give every batch the same folder**, `batches/<batch>/`. A finished batch folder is the model
   you hand to the next writers. Templates are in `assets/batch/`.

| File            | What it is for                                                                                 | Who writes it                                                                |
| --------------- | ---------------------------------------------------------------------------------------------- | ---------------------------------------------------------------------------- |
| `CASES.md`      | The case texts of the batch, copied from `cases/`. Read-only                                   | Orchestrator                                                                 |
| `DATA-NEEDS.md` | Per case: actors, data state, flags expected, and every facts key with the identifier it holds | Writer, before any seeding                                                   |
| `SEED.md`       | Every change made on the environment, **logged before it is made**, with its undo              | Whoever makes the change                                                     |
| `STATUS.md`     | One row per case: state, last run, class, exact need                                           | Writer, after every case                                                     |
| `QUESTIONS.md`  | Decisions needed from the owner                                                                | Writer; the owner's answers are added by the orchestrator                    |
| `PHASE-PLAN.md` | Cases that continue on a later day or at a later clock time, with the exact command            | Writer                                                                       |
| `LEFTOVERS.md`  | Data the product would not let us remove, and what it blocks                                   | Writer; the orchestrator, when a runner reports a cleanup that was not clean |

Seeds also go into the seed catalogue the day they are first done; see
`references/06-environments-and-seed.md`.

**Leftovers.** When the product refuses to delete what a test created, write it into
`LEFTOVERS.md` at once: person, day, object, the case and run that left it, what it blocks, and
what would unblock it. Until it is removed, run no case that adds another one: each run leaves
one more and breaks the next case on that day. Removing leftovers of shared objects needs the
owner's word.

## 2. Roles and their briefs

Every brief is the common brief plus a role brief plus a short delta (SKILL.md, Orchestration).
The delta of a wave says: today's new facts, what is unblocked, what is still blocked, what the
owner dropped, reserved actors with their time slots, the notes folder, and the run-name prefix.

| Role          | Lane     | Brief                                                     | Owns                                                                                                         | Never                                                  |
| ------------- | -------- | --------------------------------------------------------- | ------------------------------------------------------------------------------------------------------------ | ------------------------------------------------------ |
| Orchestrator  | Builder  | —                                                         | Shared framework files, run lists, locks of stopped agents, every write to a tool, every talk with the owner | Leave a slot empty while it does bookkeeping           |
| Writer        | Builder  | `assets/brief-spec-writer.md`                             | One batch: its folder, its test files, helper files prefixed with the batch name                             | Change what a case means; touch another batch's actors |
| Seeder        | Builder  | `assets/brief-seeder.md`                                  | Seeding from a DATA-NEEDS file; the facts overlay                                                            | Destroy or recreate an environment                     |
| Runner        | Runner   | `assets/brief-runner.md`                                  | Executing a fixed list, copying the class, reporting                                                         | Fix, edit, retry on its own, interpret                 |
| Wave reviewer | Simplify | `assets/brief-wave-review.md`, `assets/brief-simplify.md` | The review of a wave's tests against the case texts; the behaviour-preserving pass                           | Change behaviour or assertions                         |

**Shared framework files belong to the orchestrator.** In the first waves a writer who needs a
change sends the exact diff and the orchestrator applies it. Two writers editing one helper at
the same time break each other's green runs without noticing.

Once the framework is stable you may relax this in the delta brief, with all four conditions:
edit only for a fix your own case needs; keep every other caller working; run one other green
case that uses the helper; write the diff and the reason into your notes.

## 3. The writer's work loop

The writer follows these steps in order. They are written out in `assets/brief-spec-writer.md`.

1. **Read** the batch's cases and the product code behind them. For each case decide: automatable
   now, needs data that can be seeded, or blocked (and by what).
2. **Write `DATA-NEEDS.md`**: per case the actors, the data state, the flags it expects, the keys
   it will read from the facts file, and what you will seed yourself.
3. **Write the tests**, one file per case, with the conventions of
   `references/04-harness-and-pilot.md`. Helpers go into new files prefixed with the batch name.
4. **Compile and list offline** against the example facts file. The number of listed tests must
   equal the number of cases plus the extra examples rows. Fix until it does.
5. **Wait for "framework ready"** from the orchestrator. Until that message arrives, run nothing
   against the environment: the framework under you is still changing.
6. **Seed** what your own actors need, each change logged in `SEED.md` before it is made. A
   change that other users can see needs the orchestrator's OK first: ask, and work on other
   cases meanwhile.
7. **Run one case at a time** with the one-case runner, in the foreground, as one plain command.
   Take the locks first (section 7). Read the summary file, not the full report.
8. **Fix by class**:

   | Class     | What you do                                                                |
   | --------- | -------------------------------------------------------------------------- |
   | `TEST`    | Fix the test. Back the file up first (a copy next to it)                   |
   | `ENV`     | Fix your seed or your facts. If you cannot, write the exact need           |
   | `PRODUCT` | Do not touch the assertion. Confirm in the code and record it (section 11) |
   | `BLOCKED` | Stop every run. Report to the orchestrator. Never remove the marker        |

9. **At most three fix rounds per case.** After the third, give the case its state with what you
   tried. A fourth round usually means the problem is not in the test.
10. **Update `STATUS.md` after every case**, not at the end. A session that hits its limit leaves
    exactly what the file says.
11. **Finish** when every case has a final state, or when a limit is near (then write STATUS
    first). Leave no running process and no lock. Send the final message of the brief.

A passing run counts only if nothing changed after it. After any fix, run the case again.

## 4. Final states of a case

Every case ends with one of these words in `STATUS.md`. "Unknown" is not a state: a case nobody
can classify is a case nobody can unblock.

| State              | Meaning                                                                            | What must be written next to it                                   |
| ------------------ | ---------------------------------------------------------------------------------- | ----------------------------------------------------------------- |
| `GREEN`            | The latest run passed every test, cleanup passed, nothing changed since            | The name of that run                                              |
| `PRODUCT`          | The product differs from the case; the test asserts the case and fails             | What differs, and the code reference (file and line)              |
| `ENV-DATA`         | The test is ready; the data it needs is not on the environment                     | The exact data need, and who can seed it                          |
| `NEEDS-OPS`        | It needs an admin step or a switch the writer may not touch                        | The exact flag and value, or the exact admin step                 |
| `PHASE`            | One phase is done; the next runs on a later day or hour                            | The earliest start as a date rule and time, and the exact command |
| `NOT-AUTOMATABLE`  | The automation framework cannot do it (a companion client gesture, a real mailbox) | Why, and what would make it possible                              |
| `BLOCKED-<reason>` | Something outside the batch blocks it                                              | What blocks it, and who can unblock it                            |
| `TODO`             | Not finished. Allowed only when the session ended early                            | What is done and what is missing                                  |

Red and blocked tests stay in the harness on purpose. A test that asserts the case and fails as
`PRODUCT` is a finished automation, not a failure of its writer.

## 5. Tests that are ready to run before their need is met

Write the test even when its data or its switch is missing. Its Given checks the precondition
and throws `[ENV] <exact need>` **before any write and before any password**.

- The test is harmless: it stops before it changes anything.
- The need is machine-readable: the run lists every open need, in the product's own words.
- The day the need is met, the test runs with no further work.

The wave reviewer checks that these gates are exact and that they fire first.

## 6. Offline work versus live runs

**Offline work is unlimited and parallel**: reading, writing, compiling, listing, preflight,
self-checks, analysis, run-sheet preparation. **Live runs are serialised** by locks and by the
exclusive window of each switch. Plan every wave so that most agents are offline at any moment.

| Situation                                 | Rule                                                                                                                                                                                                                                                                                    | Why                                                                                                 |
| ----------------------------------------- | --------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- | --------------------------------------------------------------------------------------------------- |
| A refactor that must not change behaviour | Proof: it compiles, preflight passes, and the number of listed tests is exactly the same as before                                                                                                                                                                                      | The count is the cheapest check that no test was lost or doubled                                    |
| A long live lane owns the environment     | Other agents work only offline. A change to framework files is a **staged patch**: copy the harness, change the copy, verify there, deliver the patch and a short apply note (order, files, risks, how to check). The orchestrator applies it after the lane ends                       | Editing files under a running lane changes the tests mid-run                                        |
| A case needs a privileged session         | The writer writes it offline from the code and adds it to a **run-sheet**: a file in the batch folder with the cases, the exact command for each and the session it needs. Only the orchestrator executes run-sheets, in a time-boxed slot, and hands the summaries back for fix rounds | Privileged sign-ins never pass through an agent; sub-agents are also refused such writes more often |
| A case needs a tenant-wide switch         | The writer appends **one line** to the window sheet (`assets/window-sheet.md`): flag, value, case, actor and locks, command, expected. The orchestrator runs one flag at a time, reverts it and reads it back                                                                           | A switch changes the product for every case running meanwhile                                       |
| Offline bulk edits                        | Keep a backup next to every edited file                                                                                                                                                                                                                                                 | A bulk edit that went wrong must be reversible without version control, which agents do not touch   |

A window may only set a key the product really reads. A flag was once set under the wrong
configuration group, the product never read it, and the case stayed red. Let the window helper
refuse unknown keys.

## 7. Locks

A lock is a file. The procedure is the same for every lock.

1. **Lock persons, not cases.** One person usually has several actor keys (one per batch). A lock
   covers every key mapped to that person. Publish the person → keys map in the brief.
2. **Create if absent.** The file holds owner, case and time. If any of your locks exists, take
   none of them.
3. **Wait, then do other work.** Check every 30 s for at most 15 min, then switch to another case
   and come back.
4. **Release right after the run, also on failure.**
5. **Never steal a lock.** A lock of a stopped agent is cleared only by the orchestrator, after
   checking that the agent is really gone and what it left half done.
6. **Lock before every run and before every seeding step** that changes a person's data.

Further rules:

- **Singleton resources have their own locks**: a single-session companion client, the privileged
  session, tenant-wide edits. Take locks in a fixed order (persons first, then the singleton,
  then any lock local to the batch) so that two agents cannot wait on each other.
- **Reserve by time for cases over several days.** A phase case owns its persons until its last
  phase. Announce every reservation in every brief of that period ("these keys are taken until
  …").
- **Use a tested lock helper, one copy per agent.** A shell that did not split a list of keys
  once wrote a single lock file named after two keys. A shared helper was once overwritten by
  one agent while others used it.
- **Record locks you could not release** in the hand-over.

Locks are a stopgap. **Contention on shared persons is a seeding gap, not a scheduling problem.**
The long-term answer is a dedicated cast per case, after which most locks disappear
(`references/06-environments-and-seed.md`).

## 8. What "green" means, and when a case is marked automated

**Green** = the latest run of the case passed every test (every examples row), cleanup passed,
and the test file, the helpers it uses and the case text are unchanged since that run.

**Marked automated** = green, and the code is published. Marking is a write to the
test-management tool and needs the owner's word, usually as a standing OK in the profile.

These hold a case back even when a run was green:

| Held back because                                                  | What clears it                                                     |
| ------------------------------------------------------------------ | ------------------------------------------------------------------ |
| Cleanup failed                                                     | A run with a clean cleanup                                         |
| A shared helper changed after the green run                        | A re-run. The owner may accept a named class of greens without one |
| Only one phase of a case over several days is green                | The other phase green                                              |
| The green is someone else's, on another machine                    | Our own run                                                        |
| A case-text change is pending (the test asserts the proposed text) | The text change applied in the tool                                |
| The green was lucky: the product has a race and this run won it    | The race decided as a product finding                              |
| The feature is parked                                              | The owner's decision                                               |

Procedure for marking:

1. **Keep a pending queue** (`assets/automated-pending.example.json`): one entry per case with
   the evidence (run name, run start) and `ok_for_automated` true or false with the reason.
   Compute "changed since" from file times against the run start, not from memory.
2. **Apply in one sitting from the main session.** Read each case live, write, read it back.
3. **Log every write** as old → new plus the read-back value, in one append-only log.
4. **Update the local mirror** of the cases, then **audit the mirror against the log**. In one
   effort the audit found 79 logged writes missing from the mirror: the real count of automated
   cases was 521, not 442.

**Later widening.** Once the product reds have been audited (section 11), a case that is red for
a confirmed product bug may be marked automated: its automation is proven, and the red is the
finding. A case that is red for the environment may not: the blocked steps never ran, so nothing
is proven. In one effort this added 166 cases in one sitting: 33 greens and 133 product reds.

Results of runs are a different switch and stay off until a whole run is clean
(`references/07-pipeline.md`).

## 9. Clean runs and the triage of old reds

**A clean run confirms the writers' greens.** A separate runner agent on the Runner lane runs
every self-reported green on the latest code, one case at a time, and only reports
(`assets/brief-runner.md`).

- Expect 5–15 % of self-reported greens to fall. Measured: 135 of 143, 105 of 113, 84 of 89.
- A green that falls goes back to its writer with the summary file. It is not marked automated.
- The runner stops early when the same `[ENV]` cause ends several cases in a row (the brief sets the
  number): the environment is not ready, and the rest would only burn time.
- A re-run of fixed cases is its own job with its own brief: the original brief, the runbook,
  a short list of differences, and what the re-run is meant to prove (`assets/brief-rerun.md`).

**Triage old reds offline from time to time.** Reds pile up while writers move on. One agent
(`assets/brief-triage.md`) reads the newest evidence of every red, without running anything, and
gives each a root-cause tag of `references/08-triage-and-speed.md` or puts it on the rerun list:

| Result     | Meaning                                       | Next                                              |
| ---------- | --------------------------------------------- | ------------------------------------------------- |
| Rerun list | The cause is gone (data seeded, helper fixed) | Re-run, with the actor and preconditions it needs |
| `TEST`     | The evidence shows a test-code problem        | Back to a writer                                  |
| `PRODUCT`  | The product differs, code reference present   | Section 11                                        |
| `SEED`     | A data need is still open                     | Seed catalogue gap                                |

In one such pass over 142 reds: 32 were already green, 18 were handled elsewhere, 58 `PRODUCT`,
26 `SEED`, 5 for the rerun list, 3 `TEST`.

## 10. Questions for the owner

**Never block on a question.** Write it down and continue with cases that do not depend on it.

1. **One entry per question in `QUESTIONS.md`** (`assets/batch/QUESTIONS.md`) with: the context in
   two sentences, the exact options with a recommended default, the side effects on other
   batches, the undo, and what it blocks.
2. **The orchestrator collects all open questions into one page** with an answer box per item.
   The owner answers in batches, often with one word.
3. **A follow-up agent on the Analyst lane turns the answers into exact payloads**
   (`assets/followup-package.md`): old text and new text of a case, the flag and value to set,
   the state of the case afterwards. An answer that changes an expected result is checked
   against the code first (`references/03-cases.md`).
4. **A short answer that can be read two ways is marked for confirmation**, not guessed.
5. **Nothing is written to any tool until the owner has seen the payloads.**
6. **Record every approval in `HANDOVER.md` as "approved, do not re-ask"**, with its scope. The
   owner should never have to make the same decision twice.

## 11. Product differences

When the product and the case disagree:

1. **Confirm in the code.** Find the place that produces the behaviour. Without a code reference
   the state is not `PRODUCT`.
2. **Keep the assertion.** The test goes on asserting what the case says (ground rule 7).
3. **Write `PRODUCT` in STATUS** with what differs and the code reference.
4. **Let an independent agent audit the `PRODUCT` reds** (Builder lane, not the writer;
   `assets/brief-triage.md` plus a delta) against the code before anything is
   drafted. In one audit of 28 such reds, several turned out to be environment, flag or
   test-code problems. Once, most of an environment's database triggers were missing and the
   reds looked exactly like product bugs: check that the environment is complete first.
5. **Draft the bug in plain language** (`assets/bug-draft.md`) and **hold it**. The owner reviews
   the drafts, often with the product owner, and files them in one batch.
6. **Keep security-relevant findings apart**, in their own file, never in the routine drafts.
7. **Before filing**, read the case for a "retired" note and search the requirements tracker for
   an existing ticket. A retired case leaves the run lists instead of getting a ticket.
8. **A doubt about the case text goes to the Analyst lane** (`references/03-cases.md`). If the
   product owner decides "works as designed", the case text is rewritten and approved first;
   only then does the assertion change, and the case is not automated in between.

## 12. Wave review and Simplify pass

After each wave and before publishing, an agent on the Simplify lane reviews every test of the
wave against the case text. Give it the code and the cases, not the writers' conclusions.

The reviewer checks:

- every Then and And of the case is asserted;
- every `[ENV]` gate is exact and fires before any write and any password;
- cleanup is registered before the create and runs after a failure;
- intentional differences carry a deviation annotation;
- no helper duplicates an existing one; no guard was widened; no retry was added;
- no assertion was weakened (compare with the backups the writers left).

The reviewer does not repair what it finds. A missing assertion or a late gate is a behaviour
change, so each finding goes back to a writer on the Builder lane with the exact line.

It then does the behaviour-preserving pass and ends with **the list of tests that must be run
again**: every green test that uses a helper the pass changed, and every test a writer has to
fix after the review. Those cases are not green until that run is done. The other proofs are in
SKILL.md (Model lanes): it compiles, the listed test count is unchanged, the offline self-checks
pass. The reviewer's notes stay in the batch folder.

**When the phase is done:** no case in scope is left in `TODO`, every case that is not `GREEN`
names its exact need and who can meet it, and a clean run has confirmed the greens.

## 13. Realistic numbers

From one effort of about a thousand cases. Use them to plan, not as targets.

| Measure                                       | Value                                                                                                                                              |
| --------------------------------------------- | -------------------------------------------------------------------------------------------------------------------------------------------------- |
| Cases per writer per session                  | About 50 looked at in one afternoon and evening (6 writers, 322 cases)                                                                             |
| Outcome of that first sprint                  | 44 % pass · 11 % product · 17 % needs an admin or flag step · 23 % needs data · 6 % other                                                          |
| Self-reported greens confirmed by a clean run | 85–95 %                                                                                                                                            |
| Agents per wave                               | 3 in the first round, 6 in the second, 7–10 once locks and rules were proven, back to 3–4 on separate working copies during seed and pipeline work |
| Clean run, serial                             | 143 cases in about 63 min                                                                                                                          |
| Case duration                                 | Median 19 s, 90th percentile 81 s, slowest about an hour (it waits for a session to age)                                                           |
| State after ten days                          | Of 917 cases: 665 green, 142 product, 20 environment, 10 test code, 74 never run, 6 retired                                                        |

The 40 % that needs data or an admin step after the first sprint is the normal result of honest
states. It is the work list of Phase 6, not a sign that the writers failed.
