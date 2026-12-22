# Phase 8 — Operate: triage, fix, speed up (Builder lane)

Read this after any run with reds, and before any speed work.

## Contents

1. The triage loop after every run
2. Root-cause tags and what is done with each
3. When a whole block turns red at once
4. Failure signatures
5. Where a fix takes effect
6. Shared-stage trouble that looks like something else
7. Run-day artefacts
8. Product slowness
9. Speed work, in order of payoff
10. Keeping the suite alive
11. Realistic numbers

## 1. The triage loop after every run

Triage is the one place where agents come back into the run loop. Keep it a fixed procedure, so
that two runs are judged the same way.

1. **Wait for the run to end.** Collect the run folder: per-case summary files, the results
   export, the issue screenshots, the seed and teardown logs.
2. **Start from the runner's classes** (`BLOCKED`, `ENV`, `TEST`, `PRODUCT`). Count them. Do not
   re-derive them: they are the same on every run, and that is their value.
3. **Handle a `BLOCKED` stop first.** Find out why the marker was written (section 6). Nothing is
   run again until the owner has decided.
4. **Label every red against the previous run of the same profile** with the signature script
   (section 4): `NEW`, `SAME`, `CHANGED`, `KNOWN`.
5. **Look for blocks before single cases** (section 3). One cause behind fifty reds is found in
   minutes when you look at the fifty together, and never when you open them one by one.
6. **Do the root-cause pass** on what remains, `NEW` and `CHANGED` first: open the summary and the
   issue screenshot, read the code, and give the red exactly one tag from section 2 with the
   evidence. A `SAME` red keeps its tag; check only whether its fix could have taken effect
   (section 5). For a large run, hand this pass to one Builder agent per profile
   (`assets/brief-triage.md`).
7. **List what you cannot explain as unexplained**, with what you checked. Do not force a tag,
   and do not file it.
8. **Write the run report** (`assets/run-report.md`): totals, the table of reds with tag, fix and
   where the fix takes effect, stage outages, slow calls, decisions needed.
9. **Hand out the fixes** by area to Builder agents (a writer or seeder brief plus a delta that
   names the cases and their triage rows; one working branch per fix area per run, merged by the
   orchestrator). Fixes are made offline and prove themselves offline: compile, unchanged test
   count, self-checks.
10. **Queue the next run** only after checking that it will really contain the fixes (section 5).

**The root-cause pass comes before anything is filed.** The runner's `PRODUCT` class says "an
assertion failed after the When". It does not say the product is wrong. In the first run of one
effort, six reds were real product defects and all the others were wrong expected values or seed
gaps. In the first pipeline rehearsals of another, 126 of 156 non-passing cases of one profile
were caused by the seed.

## 2. Root-cause tags and what is done with each

| Tag       | Meaning                                                                                                                    | What is done                                                                                                                                                   |
| --------- | -------------------------------------------------------------------------------------------------------------------------- | -------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `PRODUCT` | The product differs from the case, with a code reference                                                                   | Keep the assertion. Independent audit, then a bug draft that is held for the owner (`references/05-automation-waves.md`, product differences)                  |
| `TEST`    | Selector, timing or harness problem                                                                                        | Fix the test, run it again; the last run must be green. The usual fixes are in `references/04-harness-and-pilot.md`, section 7                                 |
| `SEED`    | Data the seed should have provided                                                                                         | Fix the seed script and the catalogue entry. Choose the proper seeding fix over a workaround in the test: test data is cheap. Write where the fix takes effect |
| `ENV`     | Stage outage, slowness, network blip, redeploy; not our seed                                                               | No code change. Record the outage (section 6). The affected cases count as not run                                                                             |
| `PROFILE` | By design not on this profile: the case needs a global setting, or a feature, that this environment or build does not have | Move the case to the right profile's list, or gate it with the exact need (`references/06-environments-and-seed.md`)                                           |
| `RUN-DAY` | The red exists only because of today's calendar                                                                            | The case ends as not run with the reason (section 7)                                                                                                           |
| `KNOWN`   | Already ticketed, or an accepted deviation                                                                                 | Stays linked to its ticket. No new defect. Remove it from the known-reds list when the ticket is fixed                                                         |

Rules for the pass:

- **Without a code reference a red is not `PRODUCT`.** Check that the environment was installed
  completely before you tag one. Missing database triggers on one environment produced reds that
  looked exactly like product bugs.
- **A green can be wrong too.** After a seed defect is found, look for cases that passed by
  coincidence on the wrong data. One run had 7 such greens next to 91 affected cases.
- **Before a ticket**: read the case for a retired note and search the requirements tracker for an
  existing ticket. Many candidates of one run already had one.
- **Results go to the test-management tool only when a whole run has no `SEED` or `ENV` red**
  (`references/07-pipeline.md`). Until then a red in the tool would not mean "finding".

## 3. When a whole block turns red at once

Suspect the environment and the seed first, the tests second, the product last. A product
change rarely breaks forty unrelated cases in the same minute.

Make these checks, in this order, before opening a single test:

1. **Group the reds.** By signature, by clock time, by actor or unit, by the seed step their data
   comes from. A block shares at least one of these.
2. **Stage health.** Were the stage's services up for the whole run? Compare the time of the
   first red of the block with restart and deployment times.
3. **The technical detail behind an authentication error.** Read what the identity provider or
   the gateway really answered. The text on the screen is a summary, and often a wrong one
   (section 6).
4. **The seed logs.** Did a seed step fail, or was it skipped? One failed step for a shared pool
   once left 121 cases without their data.
5. **The session check.** Do the sessions belong to this environment? See the guard in
   `references/04-harness-and-pilot.md`.
6. **The revisions.** Did the run use the harness commit and the template revision you think it
   used (section 5)?

Systemic false reds found this way in one effort:

| Reds     | Real cause                                                                                                |
| -------- | --------------------------------------------------------------------------------------------------------- |
| 124      | Every clone shared one mail domain; the identity provider sent sign-ins to the clone that was seeded last |
| about 75 | Every copy of a person inherited the full schedule of the original, so days that had to be free were busy |
| 69       | One gateway stall during a sign-in was treated as a credential failure and stopped the run                |
| 36–47    | One slow call, made slow by our own seed (section 8)                                                      |

## 4. Failure signatures

A signature tells a new failure from the same old red, across runs and without reading anything.

**How a signature is built**

1. Take the failing step, the first line of the error, and the locator if there is one.
2. Normalise: remove environment and run names, ids, dates, times, durations, numbers and paths.
   What is left is the shape of the failure, the same on every environment and every day.
3. Hash it together with the outcome (`failed`, or `env` or `blocked` for not run). A case that
   moves from failed to not run therefore changes its signature.

**Labels**, against the previous run of the same profile:

| Label     | Meaning                                                                           | What it triggers                                                     |
| --------- | --------------------------------------------------------------------------------- | -------------------------------------------------------------------- |
| `NEW`     | The case passed in the previous run or was not in it, or there is no previous run | Root-cause pass. **A regression is a `NEW` red with outcome failed** |
| `SAME`    | Same signature as before; the report shows for how many runs (the streak)         | Check that its fix was due to take effect                            |
| `CHANGED` | Red before and now, with another signature                                        | Root-cause pass: a fix may have uncovered the next problem           |
| `KNOWN`   | It matches the known-reds list. This label wins over the others                   | Nothing new is raised                                                |

**The known-reds list** is a small table kept with the run lists: case, ticket, and an optional
pattern that the error must match. With a pattern, a known case that fails in a different way is
not hidden behind its ticket. A known red raises no new defect; when results are sent to the
test-management tool, the label line is added to the result comment.

Compare only runs of the same profile: another profile has other data and other reds.

The script is `scripts/failure_signature.py`. Run it with `--help` for its inputs and outputs;
examples are `assets/results.example.json` and `assets/known-reds.example.tsv`. Pass the same
`--mask` on every run: a run name masked in one run and not in the next changes every signature.

## 5. Where a fix takes effect

Write one of these three classes next to **every** fix in the run report.

| Takes effect            | Kind of fix                                                                             | Visible when                                                                                    |
| ----------------------- | --------------------------------------------------------------------------------------- | ----------------------------------------------------------------------------------------------- |
| **Next run**            | Test code, helpers, run lists, classification rules, seed steps executed at run time    | The next run that uses the new harness commit. A run pinned to an older commit does not have it |
| **Next clone**          | Per-clone seed steps, per-clone identifiers, what a clone registers on the shared stage | The next clone that is created                                                                  |
| **Next template build** | Everything baked into the template: base persons, casts, schedules, rights, pools       | Only after the template is rebuilt **and** the run really uses the new revision                 |

A template-level fix is invisible until then. Two traps:

- **The reuse check.** A pipeline that reuses a template when it is "fresh enough" will silently
  run the old seed after a seed change. After any change to a baked-in seed, force a rebuild
  before the next run (`references/07-pipeline.md`).
- **Reading the next run too early.** Before you judge whether a fix worked, check the harness
  commit and the template revision the run used. A `SAME` red whose fix was not in the run tells
  you nothing.

## 6. Shared-stage trouble that looks like something else

A shared stage restarts, redeploys and loses connections. Most of this surfaces as a failed
sign-in, which is the most dangerous place for it to surface: it writes the block marker.

| What the run showed                                                    | What it really was                                                                                                                              | How to tell                                                                                             |
| ---------------------------------------------------------------------- | ----------------------------------------------------------------------------------------------------------------------------------------------- | ------------------------------------------------------------------------------------------------------- |
| A generic authentication error on many sign-ins                        | A gateway service restarting because it ran out of memory                                                                                       | The provider's log shows a refused connection, not a rejected password; the service has recent restarts |
| "Account disabled" for an account that works                           | A network reconnect of about two seconds between the environment and the stage; the provider maps any bad answer of the gateway to that message | The password was never checked; the gateway log shows no healthy connection in that second              |
| Every profile stops on sign-in within half an hour; teardown fails too | The stage's own redeploy (nightly in one effort)                                                                                                | Deployment start times of the stage's services match the first red                                      |
| A timeout on the token call                                            | The environment's gateway answered late                                                                                                         | No credential was involved; 140 cases were not run by the stop policy                                   |
| A blank or maintenance page after the password was typed               | A deploy in progress                                                                                                                            | The page is the stage's maintenance page, not the provider's form                                       |

Rules that follow:

- **Read the technical detail before you assume a password problem**, and before anyone touches a
  password.
- **Only credential-class failures write the marker** (`references/04-harness-and-pilot.md`).
  Everything in the table above ends the case as not run with `[ENV]`.
- **Check the stage's deployment times before calling a stop a credential failure**, even when the
  error arrived as an explicit provider error.
- **Do not run across the stage's redeploy window.** Start runs so that tests and teardown end
  before it, or start after it. Prefer daytime.
- **Record stage outages separately**, in their own section of the run report: time, what was
  seen, what it really was, cases affected. They are not reds of the suite, and a list makes a
  pattern visible.
- **An outage investigation is a separate, read-only side task** with a self-contained prompt:
  since when, only this stage, what changed. Reading a stage's logs may itself need the owner's
  word: check the profile.

## 7. Run-day artefacts

Some cases cannot hold their intent on a given weekday or date: a case about a working day on a
weekend run, a "seven days ago" that falls into the previous month at the start of a month.

- Such a case ends as **not run with `[ENV]` and the reason**, and gets the tag `RUN-DAY`.
- **Nothing is bent**: no faked date, no changed clock, no weakened assertion.
- The owner decides what happens next: another date rule, a skip rule for those days, or a
  changed case (Analyst lane).

The goal remains a suite that runs on any weekday. Each `RUN-DAY` red is a date rule to improve
(`references/06-environments-and-seed.md`).

## 8. Product slowness

When a call of the product is slow enough to fail tests:

1. **Measure the call itself**, read-only, outside the tests: endpoint, duration, how often.
2. **Find what it iterates over** and compare that with our seed. In one effort a lookup took
   over 30 s because the seed had given 1,170 of 1,180 users rights on every unit. Real
   installations have at most about fifty. The fix was in the seed, and a drafted change request
   to the product was withdrawn.
3. **If the product is slow on realistic data, write an entry in the optimisation backlog**:
   endpoint, timings, run, data size. It is not fixed inside this effort.
4. **No bigger timeout and no retry** to hide it (ground rule 10). The E2E side may only adapt
   scheduling, for example fewer slots for the heavy block.
5. **While it lasts, list its signature in the runner** so that the case is classified `ENV` with
   the reason in front. Remove the entry when the cause is gone, or the rule will hide the next
   real timeout.

## 9. Speed work, in order of payoff

Start with one case per command, one worker and no retries: correctness first. Then work down
this list. Most of the mechanics are in `references/06-environments-and-seed.md` and
`references/07-pipeline.md`.

1. **Remove actor contention with a cast per case.** Cases that share no person need no lock and
   run in parallel. This was the largest gain.
2. **Keep pools and permission scopes small**: many small groups in separate units. Copies
   multiply whatever the product iterates over. 109 copies of one person in one unit were all
   real candidates of every list; one pool of 169 members timed out on creation.
3. **Clone a prepared template** instead of building an environment per run: from 1–1.5 h of
   build plus 30 min of repairs down to a clone of 15–42 min.
4. **Do the sign-ins during provisioning.** First-login tours and sign-in latency leave the timed
   run. The pre-sign-in itself needed tuning: four groups at a time, and a fast path for users
   that cannot sign in.
5. **Start long waits first, in their own slot.** A case that needs a session over an hour old,
   or waits half an hour for a lock to expire, decides the critical path. Age the session during
   provisioning, or start the case before everything else.
6. **Split a waiting case** into an early setup and a late check, with other cases in between.
7. **Simulate the job timeline from recorded durations before you change the lists.** Moving
   cases between slots by feeling produces a different bottleneck, not a shorter run.
8. **Let one agent examine the slowest cases** (in one effort, the 26 cases over three minutes).
   Tell it that "nothing can be done" is an accepted answer, or it will invent a shortcut that
   weakens the test.

**What did not work: extra parallel lanes for a slow call.** Two more lanes for cases that
depended on one slow call raised the timeouts from 36 to 47, and the lanes were removed. More
slots add load; they do not fix slowness on the server. Measure before you parallelise.

Prefer a reliable tool call over a fast one: a transport that cost one more second per call and
never hung beat a faster one that sometimes did.

## 10. Keeping the suite alive

- **Selector drift after product changes.** Renamed banners, a removed element, a duration
  rendered in another format. Prefer semantic checks (the value, the role, the accessible name),
  fall back to navigation when a deep link is not available on every build, and re-run the
  automated cases as a sweep after product merges.
- **New and changed behaviour.** New features get cases through the Analyst lane (Phases 1–3 in
  small). The Builder never edits what a case means.
- **Retired cases leave the run lists** the day they are retired, and are marked as not for the
  pipeline. A retired case that keeps running produces a red that somebody will file.
- **Generated lists and hand edits.** Regenerating the run lists once overwrote edits made by
  hand. Either the generator merges, or the lists are edited by hand only.
- **Two branches fixing the same tests.** Before merging either, diff the overlapping test files
  and port each harness fix once. Within one triage round: one branch per fix area, merged by
  the orchestrator.
- **Reusing the suite to check a release branch on another stage.** Do a proof run, fix the
  harness, re-run. Every red is explained with evidence and a screenshot. A verdict is always
  against one build. Do not claim a regression without proof that it belongs to that release:
  the same red on the main line means it does not. Rows that exist on one stage only are gated
  on the stage and tagged `PROFILE`. One such proof: 71 cases, 37 green, every red explained,
  no product regression.

## 11. Realistic numbers

One profile (about 260 cases at first, more later), across about ten rehearsals:

| Rehearsal                | Passed             | Failed | Not run (environment) | Main cause, or what changed                                      |
| ------------------------ | ------------------ | ------ | --------------------- | ---------------------------------------------------------------- |
| First pipeline run       | 71                 | 181    | —                     | Copies of persons still pointed at the originals                 |
| Middle four              | 149, 152, 163, 164 | —      | 117 → 97              | Small fixes after each rehearsal                                 |
| Before the seed redesign | 189                | 51     | 41                    | —                                                                |
| After the seed redesign  | 228                | 29     | 20                    | Free days for copies, small pools, per-run accounts, pre-sign-in |
| Two days later, daytime  | 238                | 32     | 10                    | Fix branches per profile; 0 regressions                          |
| A night run in between   | 151                | 15     | 118                   | The stage's nightly redeploy                                     |

After six weeks, one run over three profiles: 882 cases, 164 red signatures, about 81 % not red.
The remaining reds of one profile sorted into roughly half `PRODUCT`, 40 % `SEED`, the rest
`TEST` and unexplained.

Typical durations:

| What                                                      | Duration                                      |
| --------------------------------------------------------- | --------------------------------------------- |
| One case                                                  | Median 19 s, 90th percentile 81 s             |
| One profile of about 260 cases, 4 slots                   | 80 min in an early run, 64 min in a later one |
| The serial pass of privileged cases                       | About 110 min                                 |
| A full rehearsal of one profile                           | About 2 h 15                                  |
| A real run with an evening stage and a next-morning stage | About 23 h wall clock                         |
| Template rebuild                                          | About 2 h                                     |
| Clone                                                     | 15–42 min                                     |

Progress is not monotonic and not fast: expect several rehearsals in which the count moves by a
handful, then one seed fix that moves it by forty.
