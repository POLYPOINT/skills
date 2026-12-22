---
name: e2e-automation
description: Use when the user wants to start, plan, continue, resume or check the status of an end-to-end (E2E) or regression test automation effort for a software project, even when they name only one step of it — inventory what a project should test, turn manual regression tests into automated ones, write or review test cases in bulk for the test-management tool, automate test cases, design test-data seeding or throw-away test environments, build or rehearse an E2E pipeline, or triage, fix and speed up a red E2E run. Complete playbook from an untested project to a pipeline that runs every case — code analysis, cases written to the organisation's standard, automation, seeded environments, CI pipeline, triage — with the toolchain bound as roles per project. Also for `/e2e-automation setup` and `/e2e-automation status`. Do NOT use for unit or integration tests of a single change, for fixing one ticket, or for a one-off manual check in a browser.
metadata:
  version: 0.1.0
---

# E2E automation — from an untested project to a pipeline that runs every case

This skill takes a project from "regression is done by hand, or not at all" to
"every behaviour is a test case of record, automated, and executed by a pipeline
on fresh, seeded environments". It is distilled from a real effort of that size
(about a thousand cases, six weeks), including everything that went wrong.

It is project-agnostic on purpose. It never names a product, a framework or a
language: every concrete tool is a **role** that the project profile binds to
what the project really uses.

The work has hard checkpoints, marked **STOP**, where you wait for the owner.
Between checkpoints you work autonomously.

## The six ideas everything else follows from

1. **Agents write and repair tests; the pipeline runs them.** An agent in the
   run loop costs tokens on every run and gives different answers on different
   days. A scripted test gives the same answer every time. Agents come back only
   to triage what the pipeline reports.
2. **The test-management tool holds the case of record.** A case exists there
   first, in words the product owner can read. The automated test links to it by
   id. Nothing is "covered" because a test file exists.
3. **Coverage is proven mechanically, not argued.** Every behaviour found in the
   analysis maps to a case, or to a written reason why not. A checker enforces
   this before anything is written to the tool.
4. **Prove one thin slice end to end before scaling anything.** Ten cases taken
   through write → seed → run → triage teach more than a framework designed for
   a thousand. Most early assumptions are wrong, and the pilot finds them cheaply.
5. **Test data is code, and it is cheap.** Every seed is recorded, scripted,
   relative to the run day, and isolated per case. In real runs about 80 % of
   early reds came from seed data, not from the product or the tests.
6. **A result counts only when someone else's run confirms it.** A writer's own
   green, an agent's "tests pass", an expert's answer about how the product
   behaves: each is a claim until a clean run or the code confirms it.

## Roles in the toolchain

Use these words everywhere (briefs, notes, case texts). The profile says which
concrete tool plays each role.

| Role                          | What it is                                                                      |
| ----------------------------- | ------------------------------------------------------------------------------- |
| **Owner**                     | The human who owns the effort and makes every decision marked STOP              |
| **System under test**         | The product, with all its applications and services                             |
| **Test-management tool**      | Holds suites, cases, runs and results. The case of record lives here            |
| **Requirements tracker**      | Stories and bugs. Cases link to stories; bugs are filed here                    |
| **Legacy test documentation** | Whatever describes today's manual regression: pages, sheets, session records    |
| **Automation framework**      | Drives a browser (and APIs) and reports results per test                        |
| **Companion client**          | Any non-browser client that takes part in a flow (desktop, mobile, third-party) |
| **Environment provisioner**   | Creates and destroys throw-away environments of the system under test           |
| **Shared stage**              | A long-lived test environment that other people also use                        |
| **CI system**                 | Runs the pipeline on schedule and keeps the artifacts                           |

## Project profile — derive, ask, remember

Never hard-code a path, a host, a tool name or a convention. Resolve them in
this order:

1. **From the project**: agent docs, build files, pipeline definitions, existing
   tests, git history, the organisation's test-writing guide.
2. **From memory**: a note named `e2e-automation-<project>` from an earlier
   session, and the profile file it points to.
3. **Ask the owner**, only for what you could not derive and only when the phase
   at hand needs it. Do not open with a questionnaire.

Keep the answers in `profile.md` at the E2E root (template:
`assets/profile.md`). It never holds a secret, only where secrets are kept.

### `/e2e-automation setup`

Run the profile interview in one pass: derive what you can, show it, ask for the
gaps, write `profile.md`, save the memory pointer, and say what was stored. The
profile covers: the applications in scope, the toolchain binding, the
organisation's test-writing standard (a link, or "use the default in
`references/03-cases.md`"), the E2E root, the shared stages and their hazards,
who may approve what, the standing OKs, and the model lanes.

### `/e2e-automation status`

Rebuild the state from `PLAN.md`, `HANDOVER.md`, the memory note and git history
only. Report where things stand and what is waiting on whom. Do not probe
environments, clusters or tools for a status report: live checks belong to a
concrete next step.

## The E2E root

One durable folder holds all state. Default: a dedicated test repository. Never
use a session scratch folder (it gets purged) and never the skill's own folder
(live state there was once deleted mid-run).

```
<e2e-root>/
  PLAN.md          goal, scope, decisions, append-only ledger, resume point
  profile.md       project profile (no secrets)
  HANDOVER.md      newest state on top; first line = the resume prompt
  analysis/        sources/  inventory/  areas/<area>/  synthesis/  review/
  cases/           tree, one JSON file per case batch (source of truth), checker config, AUDIT.md
  harness/         the automation project: framework, one test file per case, case
                   registry, facts files (no secrets)
  batches/         BACKLOG, the window sheet; per automation batch a folder <batch>/
                   with DATA-NEEDS, SEED, STATUS, QUESTIONS, PHASE-PLAN, LEFTOVERS
                   and the notes of its wave review
  seed-catalogue/  every seed: scripts, profiles, cast, step manifest, gap register
  pipeline/        pipeline definition, run lists, known-reds list, run and
                   rehearsal reports with their triage notes
  drafts/          questions for the owner, bug drafts, case-text changes, queued
                   tool writes (the "automated" queue), the optimisation backlog,
                   the owner file
  briefs/          common.md (copied from assets/brief-common.md and filled in
                   at setup) and every brief given to an agent
  runs/            run output (never committed)
```

Secrets live outside the root in files only the user can read. The profile
records the path, never the content.

"Batch" has two meanings, kept apart by their folder. A **case batch**
(`cases/`, Phase 3) is one file of cases, usually one functional area. An
**automation batch** (`batches/`, Phase 5) is 10–25 of those cases that share a
flow and are automated together.

## Model lanes

The quality of everything downstream is decided by the analysis and by the case
texts. A missed behaviour is never tested; a vague case produces a vague test.
So the most capable model does that part, and a cheaper strong model takes over
once the cases are written.

| Lane         | Model today             | Owns                                                                                                                                                                 | Never                                                                                    |
| ------------ | ----------------------- | -------------------------------------------------------------------------------------------------------------------------------------------------------------------- | ---------------------------------------------------------------------------------------- |
| **Analyst**  | most capable (Fable)    | Phases 0–3: scope, discovery, inventories, reconciliation, scenarios, case texts, coverage contract, the independent review. Later: every change to what a case says | babysitting long mechanical runs                                                         |
| **Builder**  | strong workhorse (Opus) | Phases 4–8: harness, test code, seeds, environments, pipeline, triage, fixes                                                                                         | changing the meaning of a case                                                           |
| **Runner**   | cheap (Sonnet)          | executing fixed lists and reporting by fixed rules                                                                                                                   | fixing, editing, interpreting                                                            |
| **Simplify** | most capable (Fable)    | a behaviour-preserving pass over a whole diff, and the review of a wave's tests against the case texts                                                               | changing behaviour or assertions: a review finding that needs one goes back to a Builder |

Rules that hold in every phase:

- **Phases 0–3 run on the Analyst lane, orchestrator and agents alike.** If the
  session itself is not on the most capable model when one of these phases
  starts, say so and **STOP**: the owner switches the model, or accepts the
  difference explicitly (record it in `PLAN.md`).
- **Pass the model explicitly on every agent you start.** An agent without one
  inherits the session's model, which silently breaks the lane rule after the
  hand-over.
- **At the end of Phase 3, tell the owner the session can move to the Builder
  lane.** From there the Analyst model appears only as an agent: for case-text
  changes and for simplify passes.
- **Case meaning stays with the Analyst lane forever.** When a run shows that a
  case is wrong, unclear or obsolete, the Builder drafts nothing: an Analyst
  agent proposes the new text, the owner approves it, and only then does the
  test change.
- **Simplify passes happen at fixed points** and whenever the owner asks: after
  the pilot (before the harness becomes everyone's base), after each wave of
  parallel writers (before publishing), before the pipeline goes for review, and
  after a seed redesign. Proof that behaviour is preserved: it compiles, the
  number of tests listed is unchanged, the offline self-checks pass, and every
  green test that uses a changed helper is run again.
- **Only the owner changes a lane.** When usage runs low, pause and resume after
  the reset. Never downgrade a lane, merge briefs or cut scope to finish sooner.
- **The most capable model never waits on a long run.** It starts the run,
  records how to tell that it ended, and ends its turn; a waiter wakes it for
  judgement.

## Orchestration

You are the orchestrator: you plan, hand out work, verify what comes back, talk
to the owner and own every shared file. Agents do the volume.

- **One brief per agent = common brief + role brief + a short delta.** The
  common brief carries the hard rules: fill in `assets/brief-common.md` once
  and keep it as `briefs/common.md`, which every role brief tells the agent to
  read first. The delta says what is new today. Later deltas start with "read first: …; all their rules
  apply", so rules accumulate without being rewritten.
- **An agent writes only inside the output paths its brief names**, and ends
  with a short final message: what it produced, key numbers, the main findings,
  questions, and anything that was blocked.
- **Keep the slots full.** Start the next agent in the same turn one hands back,
  before bookkeeping. Start with at most 3 in parallel; raise the number only
  once ownership of data and files is proven disjoint.
- **Agents never start agents**, and never touch git, the test-management tool,
  the requirements tracker or shared files unless the brief says so. Connectors
  to those tools often do not work inside an agent anyway: queue the writes in a
  file and apply them from the main session.
- **Verify, don't trust.** Re-run the gates yourself. Spot-check findings in the
  code before acting on them.
- **Write the ledger line when an agent hands back**, with the time taken from
  the clock, not from memory.

## Ground rules

Each of these exists because breaking it cost real time or caused real damage.
The detail and the reasons are in `references/operating-rules.md`.

1. **Never production.** If it is unclear whether an environment is production,
   it is. The harness refuses production hosts in code, not only in prose.
2. **A shared stage belongs to others too.** It may send real messages: seed
   only test users on dead addresses. Never call an endpoint that resets or
   wipes shared data. Change stage-wide state only in a short, named window the
   owner agreed to, then read it back and restore it.
3. **Sign-in is a scarce resource.** Never submit a password you are not sure
   of, and never retry a failed sign-in: identity providers lock accounts and
   addresses. A credential failure writes a marker that stops every run
   using those identities until the owner removes it.
4. **Secrets stay in their file.** Never print, copy or commit one. Scan the
   staged diff before every commit. Discard the trace of any test that types a
   secret.
5. **Nothing leaves the machine without the owner's word**: commits, pushes,
   pull requests, writes to the test-management tool, tickets, documentation
   edits. Standing OKs are listed narrowly in the profile; everything else is
   asked each time.
6. **On a permission block, stop that action and report it.** Never retry it
   renamed, wrapped in a script or through another tool. Put this sentence in
   every brief.
7. **Never bend a test.** When the product and the case disagree, the test keeps
   asserting the case, the difference is recorded, and the owner decides which
   one is wrong.
8. **Environments are created, extended, shared and destroyed on the owner's
   word**, except the clones a pipeline owns and removes itself.
9. **Do not block on a question.** Write it to the questions file with a
   recommended default, and continue with work that does not depend on it.
10. **Do not hide slowness.** A slow call in the product is written to an
    optimisation backlog with evidence. It is not fixed inside this effort and
    not covered up with longer timeouts or more retries.

## Phase 0 — Scope and setup

Detail: `assets/profile.md`, `assets/plan.md`.

1. Resolve the profile (above). Check the lane (above).
2. Write `PLAN.md`: the goal in one sentence, the inputs, the scope boundary,
   the phases, an empty ledger.
3. Fix what counts as today's coverage. Ask the owner what is really executed
   today. A test suite that no pipeline has run for months is a pile of building
   blocks, not coverage.
4. Name what is out of scope and why, and what other work already covers. Every
   narrowing of today's practice is an explicit decision with the
   counter-evidence written next to it.

**STOP — present goal, scope boundary, toolchain binding and lanes. Wait for
agreement before any agent starts.**

## Phase 1 — Discovery (Analyst lane)

Detail: `references/01-discovery.md`.

Three inventories, built in parallel, read-only:

- **What is tested by hand today.** Map the legacy test documentation
  mechanically (every node, classified). Read the records of past regression
  rounds to learn which flows were really executed: the flows run in most rounds
  are the core regression set.
- **What the product does.** One feature inventory per application, built from
  the code: routes → screens → client calls → server endpoints → services. Each
  entry carries roles, rules and error codes with file and line, flags,
  dependencies, the data it needs and a risk rating from change activity.
  Completeness is argued with machine-extracted lists (every endpoint, every
  client call, every flag): each item must be reachable from an entry.
- **What already exists.** Existing automated tests and their real health, what
  the mocks can and cannot do, what the environment provisioner offers, and the
  hazards of each shared stage (real messages, wipe endpoints, stage-wide
  switches).

Output: `analysis/sources/`, `analysis/inventory/`, a proposed split into
functional areas of comparable size.

## Phase 2 — Scenario catalogue (Analyst lane)

Detail: `references/02-scenarios.md`.

1. **One agent per functional area** reconciles the legacy rows with today's
   code. Every row gets a verdict (current, outdated, obsolete, unverifiable,
   duplicate, belongs elsewhere) with evidence, and maps to a scenario or is
   dropped with a reason.
2. Each area lists its **gaps**: features no manual test touches, with a risk
   rating.
3. Each area writes **scenarios**: fewer and sharper than the manual click
   lists, each with preconditions, steps, expectations and a **concrete
   oracle**. "Looks right" is not an oracle.
4. **Synthesis**: one catalogue with stable ids, one list of open questions
   (each with a recommended default and what it blocks), one register of
   suspected defects (each with the scenario that will confirm or clear it), and
   proposed corrections to the legacy documentation (never applied by agents).
5. **Independent review** by an agent that took no part and is given the
   material, not your conclusions. It re-derives a sample of verdicts and
   expectations from the code and ends with a numbered decision list.

**STOP — give the owner the decision list and the open questions. Work may
continue on the recommended defaults; what an answer blocks stays blocked.**

## Phase 3 — Test cases of record (Analyst lane)

Detail: `references/03-cases.md`, `scripts/check_cases.py`.

1. Read the organisation's test-writing standard. If there is none, use the
   default in the reference. The standard wins over this skill.
2. **Design the suite tree** by functional area, in business words, inside one
   dedicated container so nothing collides with other people's cases.
   **STOP — the owner approves the tree before anything is created in the tool.**
3. **Write the cases as local files first**, one JSON file per batch. The file
   is the source of truth; the tool is a target. One behaviour per case; data
   variants are one case with an examples table; preconditions describe a state,
   never a technique.
4. **The coverage contract gates every write.** The checker refuses to pass
   until every scenario has cases, every expectation is verified by a case,
   every legacy row is covered or classified, and every case meets the format
   rules.
5. **Write to the tool carefully**: probe one case of each shape and read it
   back, then write in small bulk calls, saving the returned ids into the files
   after each call. Never delete, never create a second copy.
6. **Audit**: read every case back from the tool and compare it with the files.
   Collect what is unsure into one list with an owner per line.
7. **Close the loop with the people who know the product.** Publish the
   questions, collect answers, check every answer that changes an expected
   result against the code, then draft exact old → new texts.

**STOP — present the audit: counts, what is unsure, the questions. After the
owner's OK the session may move to the Builder lane.**

## Phase 4 — Pilot (Builder lane)

Detail: `references/04-harness-and-pilot.md`.

Take about ten cases of one area through the whole chain in one go, timing each
step: environment, data needs, tests, seeding, run, triage, fix, re-run.

The pilot produces the things every later batch depends on:

- **The contract between tests and environment**: a facts file without secrets
  (ids, logins, the realised day of each case) and a secrets file, with keys
  defined by the test writer before any seeding.
- **The harness skeleton**: one test file per case carrying the case id; steps
  named after the case lines; preconditions checked, not assumed; typed error
  prefixes; a cleanup registry; guards; an issue screenshot per failure; a
  one-case runner that classifies failures by fixed rules.
- **The first entries of the seed catalogue** and the first repairs every new
  environment needs.

Then run a Simplify pass over the harness.

**STOP — present the pilot: timings, what was wrong in the assumptions, the
product findings, the harness. Wait for the go before scaling.**

## Phase 5 — Automation in waves (Builder lane)

Detail: `references/05-automation-waves.md`.

1. Cut the backlog into **batches** of 10–25 cases by flow, with their
   dependencies. Each batch owns a folder with the same files.
2. **Writer agents** each own one batch: read the cases and the code, write the
   data needs, write the tests, and bring every case to a final state with a
   class and an exact need. Never "unknown".
3. **Separate writing from running.** Writing, compiling and listing are offline
   and parallel. Running against an environment is serialised by locks and
   windows.
4. **Runner agents** confirm the writers' greens with a clean run, one case at a
   time, without fixing anything. Expect 5–15 % of self-reported greens to fall.
5. **Green means**: the latest run passed, cleanup passed, and nothing the test
   uses changed since. Only then, and only when the code is published, is the
   case marked automated in the test-management tool, with each write read back.
   One exception: a case that is red for a product bug confirmed by an
   independent audit may be marked automated too, because its automation is
   proven. A case that is red for the environment may not.
6. **Simplify and review each wave** against the case texts before publishing:
   every expectation asserted, checks before writes, cleanup after failure.
7. Product differences become **bug drafts** in plain language, held until the
   owner has reviewed them. Case-text doubts go to the Analyst lane.

Report to the owner after each wave: counts per final state, what is waiting on
whom. The phase is done when no case in scope is left without a final state,
every case that is not green names its exact need and who can meet it, and a
clean run by a separate runner has confirmed the greens.

## Phase 6 — Environments and seed data as code (Builder lane)

Detail: `references/06-environments-and-seed.md`.

Starts with the first seed of the pilot and runs alongside Phase 5.

- **Record every seed** in the catalogue the day it is first done: layer,
  script (or "gap: done by hand"), cases that need it, undo, static or per run.
  The goal: no environment change by an agent or a human at run time.
- **Own your test persons.** Never rely on identities the provisioner generates:
  they change. Create named base persons, and a dedicated copy (a **cast**) per
  case or per group of cases that must share state, so cases run in parallel and
  never see each other's data.
- **All dates are rules relative to the run day**, never calendar dates, and a
  run must work on any weekday. The grammar: `D±n` (run day ± n days), `W±n`
  (Monday of the run day's week ± n weeks, with an optional weekday such as
  `W+1.tue`), `M±n.dd` (day dd of the month ± n months, or `.last`). The
  reference resolver is `scripts/date_rules.py`.
- **Group cases into profiles** by the fixed global settings they need; one
  environment per profile and run.
- **Build a template environment on a schedule and clone it per run.** Bake in
  everything that is the same for every run; keep per-clone and run-day steps
  for the pipeline.
- **Seed realistic shapes.** Many small groups in separate units beat one large
  one: oversized groups and "everyone may do everything" rights made the product
  time out and looked like flaky tests.

## Phase 7 — Pipeline and rehearsals (Builder lane)

Detail: `references/07-pipeline.md`.

1. Design the pipeline offline from real run data; mark every unverified
   platform behaviour as needing evidence.
2. Prove it bottom-up: seed bundle on one environment → template build → clone →
   a run from a workstation with the pipeline's own scripts → a rehearsal in the
   CI system → a real run.
3. Stages: validate → template → clones → run → later time windows → report →
   teardown (always).
4. **No automatic test retries.** Bounded, logged retries for infrastructure
   calls only. Only a credential failure or a tripped guard stops anything,
   and it stops that profile's job, not the other profiles; everything else
   ends one case as not run and the job continues.
5. Simplify pass, then review, before the pipeline is published.

**STOP — two switches stay with the owner: enabling the schedule (only after one
manual run is green) and sending results to the test-management tool (only once
a whole run has no seed or environment reds, so that every red is a real
finding).**

## Phase 8 — Operate: triage, fix, speed up (Builder lane)

Detail: `references/08-triage-and-speed.md`,
`scripts/failure_signature.py`.

- **Classify every red** by fixed rules first (blocked, environment or data,
  test code, product), then find the root cause. When a whole block turns red at
  once, suspect the environment and the seed before the product.
- **Give every red a signature** and label it against the previous run: new,
  same, changed, known. A regression is a new failure; a known red stays linked
  to its ticket and raises nothing new.
- **Say where each fix takes effect**: next run, next clone, or only after the
  next template build. A seed fix that waits for a template rebuild is invisible
  until then.
- **Speed comes from data and structure, not from more parallel lanes**:
  isolated casts, small pools, a prepared template, sign-ins done during
  provisioning, long waits started first.
- When the product changes, cases change: new features get cases through the
  Analyst lane (Phases 1–3 in small), retired cases leave the run lists.

## State and resume

- **`PLAN.md`** is the plan plus an append-only ledger: one dated line per agent
  hand-back or decision, and a "resume point" with numbered next steps at every
  break.
- **`HANDOVER.md`** is rewritten whenever a session ends or its tools change.
  Template: `assets/handover.md`. It lists what is on the environment and how to
  undo it, what the owner approved ("do not re-ask"), and every time-dependent
  follow-up with its earliest start and exact command.
- **A memory note** `e2e-automation-<project>` points to the E2E root and holds
  the owner's standing decisions.
- **To resume**: read the three, then the git history. Lanes and rules come from
  this file, never from an old hand-over. Check for anything recorded as
  "stopped mid-work" before starting something new.
- **Timers, connectors and background waiters die with the session.** Anything
  that must happen later is written down as a due item. For unattended
  stretches see `references/operating-rules.md`.

## Reference map

| File                                     | Read it when                                                                                                                                                                                                                                                                                                                   |
| ---------------------------------------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------ |
| `references/01-discovery.md`             | starting Phase 1; briefing inventory agents                                                                                                                                                                                                                                                                                    |
| `references/02-scenarios.md`             | starting Phase 2; briefing area agents and the reviewer                                                                                                                                                                                                                                                                        |
| `references/03-cases.md`                 | writing or changing any case text; the default case standard; the coverage contract                                                                                                                                                                                                                                            |
| `references/04-harness-and-pilot.md`     | building or changing the harness; running the pilot                                                                                                                                                                                                                                                                            |
| `references/05-automation-waves.md`      | planning batches; briefing writers and runners; marking cases automated                                                                                                                                                                                                                                                        |
| `references/06-environments-and-seed.md` | any seed, cast, date rule, profile, template or clone work                                                                                                                                                                                                                                                                     |
| `references/07-pipeline.md`              | designing, rehearsing or changing the pipeline; CI infrastructure trouble                                                                                                                                                                                                                                                      |
| `references/08-triage-and-speed.md`      | after any run with reds; speed work                                                                                                                                                                                                                                                                                            |
| `references/operating-rules.md`          | working with the owner; secrets; hand-overs; nights and weekends alone                                                                                                                                                                                                                                                         |
| `references/lessons.md`                  | before a design decision; when something fails in a way that looks new                                                                                                                                                                                                                                                         |
| `references/toolchain-notes.md`          | once the profile names concrete tools: known quirks per tool                                                                                                                                                                                                                                                                   |
| `assets/`                                | templates for the profile, plan, hand-over, briefs, batch files, drafts                                                                                                                                                                                                                                                        |
| `scripts/`                               | `check_cases.py` (coverage contract), `scan_staged.py` (secret scan before commit), `failure_signature.py` (label reds across runs), `date_rules.py` (resolve run-day-relative dates). Each has `--help` and `--selftest`; `scripts/README.md` shows one example command each, run on the example data in `assets/*.example.*` |
