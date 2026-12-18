# Phase 4 — Harness and pilot (Builder lane)

Read this when you run the pilot, and again whenever you build or change a part of the harness.

## Contents

1. What the pilot is for
2. Run the pilot
3. What a pilot typically finds
4. The contract between tests and environment
5. Harness building blocks
6. The fixed failure classification
7. Recurring test-code rules
8. Exit: Simplify pass and STOP gate

## 1. What the pilot is for

Take about ten cases of one area through the whole chain in one go: environment, data needs, tests,
seeding, run, triage, fix, re-run. Time every step.

The pilot has two jobs:

- **It invents the contract** between test code and seeded data (section 4). Every later batch
  depends on that contract, so it must come from a real run and not from a design document.
- **It finds wrong assumptions while they are cheap.** A wrong assumption found on ten cases costs
  an afternoon. The same assumption found after three hundred tests were written costs a rewrite.

Do not design the framework for a thousand cases first. Build only what these ten cases need, then
let section 5 tell you what the next batches will ask for.

## 2. Run the pilot

### Roles

| Role         | Lane    | Does                                                                                                             | Does not                                    |
| ------------ | ------- | ---------------------------------------------------------------------------------------------------------------- | ------------------------------------------- |
| Orchestrator | Builder | Owns the shared framework files, the environment and every decision; keeps the timeline                          | Write the ten tests itself                  |
| Writer (one) | Builder | Reads the cases and the product code, writes DATA-NEEDS, writes the tests, fixes by class                        | Edit framework files, seed for other actors |
| Seeder (one) | Builder | Brings the environment to the state DATA-NEEDS asks for; writes the facts file and the secrets file; proves both | Destroy, recreate or resize the environment |
| Runner (one) | Runner  | Runs the cases one at a time, copies the class, reports                                                          | Fix, edit, retry, interpret                 |

Briefs: `assets/brief-spec-writer.md`, `assets/brief-seeder.md`, `assets/brief-runner.md`, each on
top of the common brief (`briefs/common.md`, filled in from `assets/brief-common.md`).

### Procedure

1. **Pick about ten cases of one area** that share a flow and a small set of actors. Leave out
   cases that need a wrong password, a stage-wide switch or a companion client: they need
   machinery the pilot has not built yet.
2. **Open a timeline file** in the pilot's batch folder. Write the start and end of every step from
   the clock. Times written from memory drifted by up to two hours in one effort.
3. **Get one environment** on the owner's word. Run the readiness checks and write down every
   repair it needed: these are the first entries of the seed catalogue
   (`references/06-environments-and-seed.md`).
4. **Writer, offline**: read the cases and the code, write `DATA-NEEDS.md` with every key the
   tests will read, write one test file per case, then compile and list the tests against an
   example facts file. Nothing touches the environment yet.
5. **Orchestrator, in parallel**: build the framework skeleton (section 5). When it is usable,
   tell the writer "framework ready". The writer runs nothing live before that message.
6. **Seeder**: seed exactly what DATA-NEEDS asks for, write the facts file and the secrets file,
   verify each seeded state from every side the tests will look at, and run the preflight until
   it passes.
7. **Runner**: run the ten cases one at a time with the one-case runner and write the report.
8. **Triage every red** by its class (section 6), find the root cause, fix it at the right place
   (test, seed, facts or case text), and re-run with a re-run brief that says what the re-run is
   meant to prove (`assets/brief-rerun.md`).
9. **Stop when every case has a final state** (vocabulary in
   `references/05-automation-waves.md`). Then go to section 8.

### What it costs (one real pilot)

| Step                                    | Measured                                            |
| --------------------------------------- | --------------------------------------------------- |
| Environment creation                    | 74 min                                              |
| Writing 10 cases (14 tests, one writer) | 36 min                                              |
| Seeding                                 | four rounds, about 75 min                           |
| First run                               | 4 of 10 green                                       |
| All 10 green                            | same day, about 9.5 h wall clock                    |
| Idle, waiting for a human               | 64 min, for a step that turned out to be scriptable |

The idle hour gives a rule: before you park work on the owner, check whether the step can be
scripted with rights the owner has already granted.

## 3. What a pilot typically finds

Expect findings of these kinds. None of them is a failure of the pilot: they are its product.

| Finding                                          | What happened in one effort                                                                                                         | Rule that comes out of it                                                                                                                                       |
| ------------------------------------------------ | ----------------------------------------------------------------------------------------------------------------------------------- | --------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| Two similar identifiers confused                 | The facts file held one identifier of a person where the interface wanted another. 5 of 10 cases failed; the diagnosis took 155 min | DATA-NEEDS says for every key which identifier it holds, in the product's own words                                                                             |
| A product time window hides data                 | The product synchronised only a few months ahead, and later months stayed hidden until a separate step in the product released them | Write such visibility rules into DATA-NEEDS; the helper that picks a day asserts that the day is inside the window                                              |
| A dialog changed since the case was written      | The case described a dialog the product no longer shows                                                                             | The test keeps asserting the case and the difference goes to the owner. If the case is outdated, the Analyst lane changes the text first, then the test follows |
| The environment was delivered incomplete         | Services were down on a "ready" environment; seeding was blocked twice                                                              | One scripted repair step with a check-only mode, run on every new environment                                                                                   |
| A script used a command one machine did not have | A runner ended with "command not found"                                                                                             | Harness scripts use only what every machine that runs them offers; run them once on each                                                                        |
| Real product defects                             | Two in ten cases                                                                                                                    | Keep the assertion, record the difference (`references/05-automation-waves.md`, product differences)                                                            |

## 4. The contract between tests and environment

Tests never contain an identity, a date, a host or a secret. They read all of them from files the
seeding step writes. This is what lets the same test run on any environment and on any day.

| Part                          | Rule                                                                                                                                                       | Why                                                                                               |
| ----------------------------- | ---------------------------------------------------------------------------------------------------------------------------------------------------------- | ------------------------------------------------------------------------------------------------- |
| **Facts file**                | One per environment, written by the seeding step. No secrets. Holds ids, sign-in names without passwords, and the realised day of every date rule per case | Tests stay free of literals; the file can be read, diffed and attached to a report                |
| **Per-batch overlays**        | Each batch adds its own facts file, merged at load. A key that exists twice is an `[ENV]` error                                                            | Two batches that silently overwrite one key give one of them wrong data, with no error to show it |
| **Secrets file**              | Outside the E2E root, readable only by the user. Read at run time through one function; never printed, logged or copied                                    | A secret that exists in one place can be rotated and cannot leak through a commit or a trace      |
| **Keys come from the writer** | The writer defines every key in `DATA-NEEDS.md` before any seeding, with the identifier type it holds                                                      | The seeder then has an exact target, and a missing key is a seeding gap, not a guess              |
| **Symbolic references**       | Tests and facts point into the seed output by name (a slot of a person, a named unit), never by a literal identity the environment provisioner generated   | Generated identities change between builds. One effort had to remap 2,024 lines in 441 files      |
| **A missing fact throws**     | Reading an unknown key or reference throws `[ENV] missing fact <key>`. There is no default value                                                           | A silent default makes the test run against the wrong data and report a product bug               |

Resolve date rules lazily, per case. An eager loader once failed every case because one rule named
a day that the current month did not have. The date-rule grammar itself is in
`references/06-environments-and-seed.md`.

## 5. Harness building blocks

Build a block when a case needs it. The table says what each block is for, so that you can decide
whether a new problem is already solved.

| Block                                                                                                                                                                                                                                                                                                                                         | Problem it solves                                                                                   | The lesson behind it                                                                                                                                                                                                                                                                                 |
| --------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- | --------------------------------------------------------------------------------------------------- | ---------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| **One test file per case**; the case id in the file name, the title and the tags; every examples row is a separate test                                                                                                                                                                                                                       | Results link to the case of record without a mapping table; one row can fail alone                  | A mapping table drifts. With the id in three places every tool finds the case by a plain search                                                                                                                                                                                                      |
| **Steps named after the case lines** (each Given / When / Then is a named step; helper steps in parentheses)                                                                                                                                                                                                                                  | A failure names the case line that broke                                                            | The classification in section 6 is only possible because the runner knows which kind of step failed                                                                                                                                                                                                  |
| **Case registry**: per case the id, key, actors, test file, number of tests, flags such as read-only or serial                                                                                                                                                                                                                                | Runner, preflight and pipeline know what a case touches without parsing test code                   | The sign-in setup signs in only the actors the registry lists; an undeclared actor fails at run time                                                                                                                                                                                                 |
| **Actors and stored sign-in state**: a setup step signs each actor in once and stores the session; tests reuse it. Actors marked fresh sign in inside the test                                                                                                                                                                                | Sign-in is slow and risky; first-login and consent cases need a user nobody has used                | Every avoidable password submission is a lockout risk (ground rule 3)                                                                                                                                                                                                                                |
| **Explicitly empty session state for a second actor** inside a test                                                                                                                                                                                                                                                                           | A second browser session must not start signed in                                                   | A new session inherited the file's stored state, and the identity provider silently signed the "fresh" actor in as the first user. The test passed steps as the wrong person                                                                                                                         |
| **Sign-in block marker**: a credential-class failure writes a marker file; while it exists every run stops; only the owner removes it                                                                                                                                                                                                         | Identity providers lock the account and the address after wrong passwords, sometimes without expiry | Credential-class only: the password form came back, the provider returned an explicit error, the identifier was asked again, or a submitted password was never accepted. Anything else ends that case as not run with `[ENV]`. Before this limit, one gateway stall stopped 69 cases                 |
| **Preconditions checked, not assumed**: every Given reads the seeded state through the application's own interface and throws `[ENV] <exact need>` before any write or password                                                                                                                                                               | Tells a data problem from a product bug; keeps a test harmless when its need is not met             | The message names the need and the seed step to run, so the fix needs no investigation                                                                                                                                                                                                               |
| **Cleanup registry**: a test registers what it may create before creating it; teardown deletes, verifies that nothing is left and writes a cleanup result; a leftover ends the next case that meets it as not run, with `[ENV]`                                                                                                               | Tests stay re-runnable on a long-lived environment                                                  | A create that timed out may still have created the record, so cleanup looks the record up instead of trusting the response. "Nothing to clean" because the feature is switched off is reported as such, not as clean                                                                                 |
| **Guards in code**: a host allow-list; refusal of production-like names; refusal of reset, wipe and cache-reset endpoints; default-deny for writes to shared admin interfaces, allowed only for objects that carry our own names, compared after path normalisation; a check after every sign-in that the session belongs to this environment | Neither an agent nor a pipeline can reach production or another team's data                         | Prose rules get skipped under pressure. Guards apply to direct calls and to requests the browser makes. The session check exists because sign-ins once landed in a sibling environment: 124 false reds                                                                                               |
| **Trace hygiene**: discard the trace of any test that types a secret or injects a session; mask tokens in logs; traces are not published by default                                                                                                                                                                                           | Traces store typed values and page snapshots                                                        | The helper that types a secret refuses to type when it cannot guarantee the trace will be discarded                                                                                                                                                                                                  |
| **Deviation annotation**: a non-failing note inside the test for every intentional difference between case wording and automation                                                                                                                                                                                                             | The report shows where the automation takes another path than the words                             | Without it a reviewer cannot tell a shortcut from a mistake                                                                                                                                                                                                                                          |
| **`settle` helper**: walks first-login tours and consent dialogs; every entry point calls it                                                                                                                                                                                                                                                  | Such dialogs appear at unpredictable moments                                                        | Handled per test, a tour that appears one page later than usual is a red                                                                                                                                                                                                                             |
| **Issue screenshot**: one picture per failed test, with the failing element outlined or the failing data path highlighted, and a caption giving step, expected and actual                                                                                                                                                                     | Triage without opening a trace                                                                      | The orchestrator opens each picture once; a picture of a spinner, a tour or a sign-in page is sent back                                                                                                                                                                                              |
| **Per-case summary file**: status, class, failing step, first error lines, evidence paths, cleanup result, deviations, one verdict line                                                                                                                                                                                                       | Agents read one small file instead of the full report                                               | Reading a full report costs context on every case and invites interpretation                                                                                                                                                                                                                         |
| **One-case runner** with the fixed classification (section 6)                                                                                                                                                                                                                                                                                 | Runner agents execute and copy; they do not judge                                                   | One command per case, in the foreground, with exit codes that tell passed, failed, stopped and "the tool itself crashed" apart                                                                                                                                                                       |
| **Preflight** (offline): tool versions, facts valid, guards active, listed tests equal the registry count, every resolved day still usable, secrets file mode and key names, no block marker                                                                                                                                                  | A run fails before it touches the environment                                                       | It prints one OK line. Only a failed day check allows a partial run, and then only for the other cases                                                                                                                                                                                               |
| **Offline self-checks** for every guard and every generator: fake endpoints, dry runs, listing, compiling                                                                                                                                                                                                                                     | Most work happens with no environment at hand                                                       | A guard without a test is a guard that the next refactor removes                                                                                                                                                                                                                                     |
| **Admin session as an expiring resource**: stored with its creation time and an expired flag; refreshed before each serial admin pass; never stored inside a version-controlled folder                                                                                                                                                        | Admin sessions expire (55 to 85 min in one effort) and interactive sign-ins cannot run unattended   | Expired admin sessions caused 10 to 13 reds per run before this. An unattended sign-in of a test account submits exactly once                                                                                                                                                                        |
| **Companion-client driver**: one helper that drives the non-browser client through an element-level automation interface (never by screen coordinates), with the same step names and typed errors as the browser tests; cases with runner `companion` run in one serial pass                                                                  | Flows that start or end in the companion client are otherwise tested by a person or not at all      | The client is usually a single-session resource: give it its own lock. Build the driver last, once the browser cases are stable; until then these cases are `NOT-AUTOMATABLE` with the need "companion driver". Prove it on a workstation before the pipeline switches these cases on (reference 07) |
| **Order chains**: a dependent case creates the one object it needs when the earlier case did not leave it, and records a deviation                                                                                                                                                                                                            | One red at the start of a lifecycle chain no longer turns every later step red                      | The dependent case never rewrites the earlier result; an offline check verifies the order in the run lists                                                                                                                                                                                           |
| **Results export**: one verdict per case, the worst of its tests (passed, failed, not run for `[ENV]`, excluded), in the shape `scripts/failure_signature.py` reads (outcome `passed`, `failed`, `env`, `blocked`, `skipped`; example: `assets/results.example.json`); evidence paths relative to the run folder                              | The CI system and the test-management tool get case verdicts, not framework internals               | Absolute paths broke as soon as artifacts were downloaded elsewhere. Evidence upload is off by default because it holds session data                                                                                                                                                                 |
| **Locks and exclusive window support**                                                                                                                                                                                                                                                                                                        | Single-user resources and stage-wide switches                                                       | Procedure in `references/05-automation-waves.md`                                                                                                                                                                                                                                                     |
| **Casts, date rules, phases over several days**                                                                                                                                                                                                                                                                                               | Isolation and time                                                                                  | `references/06-environments-and-seed.md`, `references/07-pipeline.md`                                                                                                                                                                                                                                |

No block retries a failed sign-in, and no block widens a guard to make a case pass. A case that
needs either is `NEEDS-OPS` or `BLOCKED-<reason>` until the owner decides.

## 6. The fixed failure classification

The one-case runner assigns exactly one class to a failed case. It applies these rules in this
order and stops at the first that matches.

| Order | Class     | Rule                                                                                                                                        | What happens next                                                                     |
| ----- | --------- | ------------------------------------------------------------------------------------------------------------------------------------------- | ------------------------------------------------------------------------------------- |
| 1     | `BLOCKED` | The error text contains `[SIGN-IN]` or `[GUARD]`, or the setup failed with one of them                                                      | Stop the whole session. Report. Run nothing more until the owner decides              |
| 2     | `ENV`     | The error text contains `[ENV]`, or the setup failed with it, or the error matches a listed environment signature                           | The case ends as not run. Continue with the next case                                 |
| 3     | `TEST`    | The test timed out; or the failure is in a Given or When step (or an And before the When) without `[ENV]`; or the error is not an assertion | The automation could not drive the product as written. Fix the test                   |
| 4     | `PRODUCT` | An assertion failed in a Then step, or in an And after the When                                                                             | The product differs from the case. Confirm in the code, keep the assertion, record it |

Why the order matters: a sign-in problem must never be read as a product bug, and a data problem
must never reach a developer as a defect. The most protective class is tested first.

Why it lives in the runner and not in a brief:

- **Runner agents copy the class; they never reinterpret it.** A cheap model that judges failures
  gives a different answer on different days, and a strong model is too expensive to sit in the
  run loop.
- **The class is a first sorting, not the root cause.** A writer or a triage agent may re-classify
  with evidence (`references/08-triage-and-speed.md`). They write the new class and the evidence;
  they do not edit the runner's output.
- **Classification patterns must ignore quoted source code.** An error report often quotes the
  lines of the test around the failure. A pattern that looked for the sign-in prefix once matched
  such a quoted line and stopped a whole pass. Match the error message only.
- **A listed environment signature carries its reason.** When a known slow call of the environment
  produces a timeout, the runner classifies it `ENV` and puts the reason in front of the message.
  The list is short, reviewed, and each entry names where the slowness is tracked.

## 7. Recurring test-code rules

Most `TEST` fixes are one of these. Apply them when writing, not only when repairing.

- **No retries inside a test or a precondition.** A Given that retried after a timeout hid the real
  error behind a second, queued call. A retry also turns a product race into a green.
- **Poll for a state; do not read once.** A value read in the middle of a transition is a red that
  disappears on the next run. Wait until the title, label or counter has the expected state.
- **Locate only what is visible.** Single-page applications keep earlier pages in the document. A
  locator without a visibility filter finds the hidden copy.
- **Scope overlay content to the overlay.** Menus and dialogs render outside the usual container.
  Find the pane first, then the option by role and accessible name.
- **Check what the accessible name really is.** An option's name once included the text
  alternative of its icon, so the label alone never matched.
- **Compare meanings, not rendered strings.** Compare minutes, amounts and dates as values. A
  duration rendered with and without a leading zero is the same duration.
- **Parse dates from the screen with care.** A week label that crosses the year end carried the
  year of its last day.
- **Declare every actor in the registry**, including the second actor of a test.
- **One temporary file per parallel slot.** Slots that shared one temporary file raced on its
  rename.
- **Never weaken an assertion to get a green.** If the product is right and the case is wrong, the
  Analyst lane changes the case (ground rule 7).

## 8. Exit: Simplify pass and STOP gate

1. **Freeze the pilot**: every case has a final state, the timeline is complete, the seed
   catalogue holds every seed and repair that was done.
2. **Run a Simplify pass over the harness** (`assets/brief-simplify.md`), before the harness
   becomes the base of every writer. A duplicate helper removed now is removed once; later it is
   removed from thirty batches.
3. **Prove that behaviour is preserved**: it compiles, the number of listed tests is unchanged, the
   offline self-checks pass, and every green test that uses a changed helper is run again and is
   still green.
4. **STOP — present the pilot to the owner and wait for the go before scaling.** Present:
   - the timings per step, and where the time really went;
   - each assumption that was wrong, and the rule that replaces it;
   - the product findings, each with its code reference (drafts only, nothing filed);
   - the contract: the keys of the facts file, where the secrets file lives;
   - the harness: the blocks that exist, and the blocks the next batches will need;
   - the first seed-catalogue entries and the repairs every new environment needs;
   - a proposal for the first wave: batches, number of writers (start with at most three), what
     needs the owner.
