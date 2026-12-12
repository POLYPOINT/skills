# Phase 7 — Pipeline and rehearsals

Read this when you design, rehearse or change the pipeline, and when the CI infrastructure misbehaves. Phase 7
runs on the Builder lane. Its files live in `pipeline/`. It needs the provisioning entry point, the profiles
and the template of `references/06-environments-and-seed.md`.

The orchestrator owns the design document, starts every rehearsal and keeps the two owner switches. Builder
agents build one piece each (definition, run scripts, report scripts) from the design document, with the
common brief plus a delta. The review before publishing is done by a Builder agent that wrote none of it,
after the Simplify pass.

## Contents

1. Design offline, prove bottom-up
2. Stages
3. Inside a run job
4. Parameters
5. Where the logic lives
6. Parallelism
7. Retries and stop policies
8. Rehearsals
9. Publishing and the two owner switches
10. Running it in practice
11. CI infrastructure lessons
12. Realistic numbers
13. Before the STOP

## 1. Design offline, prove bottom-up

1. **Write the design document first** (`assets/pipeline-design.md`), from real run data: the measured
   duration of every case, the step manifest, the profiles. Simulate the job timeline from median durations
   before you fix any list or lane; a simulation costs minutes, a wrong lane layout costs a rehearsal.
2. **Mark every unverified platform behaviour `NEEDS EVIDENCE`**: how the CI system retries a stage, what a
   cancel does to a running step, whether the provisioner's hook reports on a timeout. Each mark is closed by
   a proof and a date, or stays visible.
3. **Prove the pieces bottom-up.** Each proof is small enough to repeat the same day:

| Proof                                   | What it shows                                                                                 |
| --------------------------------------- | --------------------------------------------------------------------------------------------- |
| Seed bundle on one environment, by hand | The bundle runs green in one go, and how long it takes                                        |
| Template build with the hook            | Pause, bundle, exit code back, seal, publish                                                  |
| Clone of the template                   | Per-clone steps, readiness checks, the companion client starts                                |
| Workstation driver                      | The pipeline's own scripts with the same arguments: one profile, one clone, nothing published |
| Rehearsal in the CI system              | Agents, checkout, artifacts, with time gates switched off (section 8)                         |
| Real run                                | Time gates, all profiles, results                                                             |

Expect each proof to fail first. In one effort the first bundle proof failed on a gap in the seeded
calendar, the second measured the cast seeding (half an hour for 865 persons), and the hook needed three
rehearsals; one builder was lost to an outside package source that was down.

4. **Keep the schedule switched off until one manual run is green.** A scheduled run that fails every time
   teaches nothing and uses environments, quota and shared CI slots.

## 2. Stages

Validate → template revision → clones → run → later time-gated stages → report → teardown.

| Stage                              | What it must do                                                                                                                                                                                                                                                                                                                                                                                                                       |
| ---------------------------------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| **Validate**                       | Compute the run day in the product's time zone (empty parameter = today). For a real run, require run day = today. Check the id pattern and length of every environment name, the prerequisites (files, tool versions, secret names present, pinned revision), the quota for the number of profiles, the template's anchor against the run day, and that no sign-in block marker exists. Sweep the orphans of the pipeline's identity |
| **Template revision**              | Reuse the newest valid revision or rebuild, by the rules of reference 06. Refuse a revision whose calendar proof failed or whose bundle commit differs from the pinned test repository                                                                                                                                                                                                                                                |
| **Clones**                         | One clone per profile, in parallel. Run the per-clone seeds on the environment and on the shared stage, the readiness checks and the pre-sign-in. Generate the facts file. In skip-gaps mode, write the list of blocked cases                                                                                                                                                                                                         |
| **Run** (run day)                  | Execute the profile's list (section 3)                                                                                                                                                                                                                                                                                                                                                                                                |
| **Same evening**, **next morning** | Run the second phase of multi-day cases after the scheduled job or expiry they wait for. The phase state of each case is handed over as a file                                                                                                                                                                                                                                                                                        |
| **Report**                         | Build the results file (one entry per test), the verdicts file (one entry per case: the worst of its tests), the regression report with failure signatures (`references/08-triage-and-speed.md`) and the payload for the test-management tool                                                                                                                                                                                         |
| **Teardown** (always)              | Shared-stage cleanup per environment, destroy, poll until gone (reference 06, section 11)                                                                                                                                                                                                                                                                                                                                             |

Rules that hold across stages:

- **Validate fails early and cheaply.** Everything it checks would otherwise fail an hour later, after clones
  exist and cost money.
- **The report stage survives partial attempts.** It skips run folders without cases and, for the regression
  comparison, falls back to the last run that has a verdicts file. Test the report scripts with real
  artifacts: a quiet text search under a strict pipe-failure setting once dropped a whole run's report.
- **Later stages are gates, not sleeps.** The evening and next-morning stages wait on the CI system's own
  time checks. Together with them one full run spans about 23 hours.
- **After a change to a baked-in seed, force a template rebuild before the next run.** The reuse check cannot
  see the change and would silently run the old data (reference 06, section 10).
- **Delete environments early** when no later stage needs them: it saves cost and quota.

## 3. Inside a run job

The runner executes one list per profile. The list is data; the runner enforces it.

| Element                                                                               | Meaning                                                                        | Why                                                                                                |
| ------------------------------------------------------------------------------------- | ------------------------------------------------------------------------------ | -------------------------------------------------------------------------------------------------- |
| **Stages as barriers** (setup, admin, main, same-day, tails, next-day, last)          | Nothing of a later stage starts before the earlier one ended                   | Setup must finish before anything depends on it; tails change global state                         |
| **Lanes**                                                                             | Lines of one lane run in order; lanes run in parallel up to the slot count     | Keeps chains ordered without making everything serial                                              |
| **`needs` sets** (a person, tenant-edit, the single-session companion client, serial) | The runner holds a line until every resource it names is free                  | A real shared resource must be enforced by the runner, never by the hope that lines do not overlap |
| **Exclusive blocks**                                                                  | Open the window, wait for caches, run only the block's lines, close, read back | A tenant-wide switch breaks every other case running meanwhile                                     |
| **Per-line settings from an allow-list**                                              | A line may set only named variables (phase, row, window)                       | A free-form setting on a line can redirect a case to another host or switch off a guard            |
| **Early lines**                                                                       | Cases with long built-in waits start at time zero in their own slot            | Long waits dominate the critical path (see reference 08)                                           |

Three passes are kept apart:

- **Admin cases run as one serial pass with one managed session.** Admin sessions expire (after roughly an
  hour in one effort) and interactive sign-in cannot happen in CI. Sign in unattended once per job, right
  before the pass, with a per-run admin account that carries the run id and is deleted at teardown. Creating
  such an account needs the owner's approval once.
- **Cases on external identities run as a separate pass after the main one.** A sign-in stop there then costs
  only that pass, not the main lane.
- **Order chains stay whole.** When a pass is split out of the list, a chain moves as one block; an offline
  check verifies chain order after every list change.

Generate the lists from the case registry and the profiles. If lists are also edited by hand, make the
generator merge: a plain regeneration once overwrote hand edits in the lists and the cast manifest.

## 4. Parameters

Expose these, each with a safe default. Start with one profile selected.

| Parameter                                 | Default                      | Purpose                                                              |
| ----------------------------------------- | ---------------------------- | -------------------------------------------------------------------- |
| Profile selection                         | one profile                  | Run a subset; re-run one profile in a new run                        |
| Run day                                   | empty = today                | A rehearsal may name another day                                     |
| Rehearsal                                 | off; on for every rehearsal  | No time gates, nothing sent (section 8)                              |
| Template name, maximum age, force rebuild | the shared template          | Use a private template for hook proofs; force after a seed change    |
| Product version                           | current development build    | One version for the whole run; version-gated cases follow it         |
| Timeouts per stage                        | measured value plus a margin | A hung stage must end itself                                         |
| Time-to-live of clones                    | a few days                   | Safety net only; teardown destroys                                   |
| Companion-client cases                    | off                          | Switch on once the client is proven in CI                            |
| Send results                              | **off**                      | Owner switch (section 9)                                             |
| Fail on regression                        | on                           | A new failure turns the pipeline red                                 |
| Keep environments                         | off                          | Debugging on a kept clone; it then needs an explicit destroy request |
| Publish traces                            | **off**                      | Traces hold typed values and session data                            |

## 5. Where the logic lives

- **A thin entry definition in the CI system**: parameters, schedule, the reference to the test repository,
  the stage skeleton. It may live in another CI project than the code.
- **All logic in the test repository**, referenced at a pinned revision. The revision is fixed when the run
  is queued: a fix pushed afterwards is not in that run, and the template records which revision built it.
- **Time gates and cross-run exclusivity come from the CI system's own checks** (allowed hours, an exclusive
  lock on the shared stage), never from timers in an agent session. Session timers die with the session and
  a night of gated stages is lost. Check the defaults: an "allowed hours" check may exclude weekend days.
- Design for the end state from the start (thin entry plus templates in the repository), even while
  everything still runs from one project for testing.

## 6. Parallelism

- **Slots per profile.** Four parallel cases per environment were proven; raise the number only with
  measurements. Profiles run in parallel on separate environments and separate CI agents.
- **One browser per case**, and every case on its own cast, so most cases are parallel. Serial only where a
  real shared resource exists.
- **Isolated state per job when several agents share one machine**: the sign-in store (a private folder;
  refuse a linked folder), locks, run folders, the admin session state, temporary files, and local ports.
  Fixed local ports once collided between two parallel jobs: take the next free port.
- **More slots do not fix a slow server.** Measure first (`references/08-triage-and-speed.md`).

## 7. Retries and stop policies

| Situation                                                                                                                                  | Policy                                                                                                                                                                                                                                                                              | Reason                                                                                                |
| ------------------------------------------------------------------------------------------------------------------------------------------ | ----------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- | ----------------------------------------------------------------------------------------------------- |
| A test fails                                                                                                                               | No retry                                                                                                                                                                                                                                                                            | A retry hides timing defects and doubles the load; a red must mean something                          |
| An infrastructure call fails (token mint, manifest fetch, a provisioner poll answering a server error, a clone in a known transient error) | Bounded, logged retries with a pause; a "busy" answer is waited out                                                                                                                                                                                                                 | One fetch failing once should not cost a two-hour run. The log line keeps the retry visible           |
| A template build fails                                                                                                                     | One rebuild, then skip the run                                                                                                                                                                                                                                                      | Each attempt costs about two hours                                                                    |
| A credential-class sign-in failure, or a tripped guard (`[SIGN-IN]`, `[GUARD]`)                                                            | Stop that profile's job, surface it as a CI error, publish the marker and a screenshot. The other profiles use other identities and continue. Keep the marker where it survives the job, so that Validate stops the next run of that profile. The pipeline never deletes the marker | Further attempts can lock accounts (ground rule 3; marker rules in reference 04)                      |
| Any other sign-in trouble (gateway error, slow consent, stage unreachable)                                                                 | That case ends not run with `[ENV]`; the run continues                                                                                                                                                                                                                              | One gateway stall once stopped 69 cases                                                               |
| The main lane stopped, or no profile ran the run day cleanly                                                                               | Skip the later gated stages                                                                                                                                                                                                                                                         | Otherwise teardown waits a day for gates that have nothing to check                                   |
| A signal arrives inside an exclusive block                                                                                                 | Close the window, then release the locks                                                                                                                                                                                                                                            | An open tenant-wide switch outlives the run                                                           |
| A stage failed while later stages of the same run are waiting                                                                              | Start a new run with only that profile                                                                                                                                                                                                                                              | The CI system may refuse to retry a stage while later ones are active. The new run gets a fresh clone |
| A stage failed for a known cause, nothing else waiting                                                                                     | Retry it once on the same clone                                                                                                                                                                                                                                                     | Saves the clone time                                                                                  |

## 8. Rehearsals

A rehearsal is a full pipeline run with the rehearsal parameter on: no time gates, results not sent, often
one profile, sometimes with environments kept for inspection. A real run must be queued on its run day,
because validate requires run day = today.

Write one report per rehearsal (`assets/rehearsal-report.md`) into `pipeline/`. Change one thing between two
rehearsals where you can, so a difference has one cause.

What a sequence of rehearsals typically teaches, in roughly this order:

1. **Missing dependencies in the checkout.** The CI checkout is not your workstation: tools, browser
   binaries and packages must be installed by the job.
2. **Something loaded from a temporary folder** that exists only on the machine where it was developed.
3. **Evidence lost.** A stop wrote its marker and screenshot into a temporary folder that was deleted with the
   job. Publish the marker and the screenshot on every path.
4. **Identity routing across clones.** Users of one clone signed in to another (reference 06, section 10).
5. **A one-off fetch failure** stopped a run. Add a bounded retry.
6. **Leftovers from a cancelled run** collided with the next one. Add the sweep and run-unique names.
7. **The long tail of seed reds.** The first complete run of one profile ended with 71 of 257 cases passed.
   Ten rehearsals later about 160 passed; after a seed redesign about 235 did. Plan for a double-digit number
   of rehearsals, and expect the progress to come from the seed.

Rehearsals on a shared stage load it. One daytime run was cancelled because it disturbed other teams: agree
on quiet hours with the owner before the first rehearsal with several profiles.

## 9. Publishing and the two owner switches

**Artifacts per profile**: the run folders with summaries and issue screenshots, the results file, the
verdicts file, the regression report, and the payload for the test-management tool. Never traces by default.
Collect run folders even when the main lane never started: the reason it did not start is in them. Write
evidence paths relative to the run folder, so they still resolve where the artifact is downloaded.

**Red and green.** The pipeline is red for an infrastructure failure or a regression: a case that failed now
and was not red in the previous run of the same profile (green there, or absent; with no previous run every
failure counts). It stays green for known product reds that are linked to tickets. A pipeline that is red
every week for known reasons is ignored within a month.

**Two switches stay with the owner** (SKILL.md, Phase 7 STOP):

- **The schedule**: enabled only after one manual run is green.
- **Sending results to the test-management tool**: only once a whole run has no seed or environment reds.
  Until then results stay in the artifacts. Do not offer a send after a run that still has `[ENV]` reds:
  every red in the tool must be a real finding, or people stop reading them.

## 10. Running it in practice

- **Avoid the shared stage's deployment window.** While its services restart, sign-ins fail and teardown
  cannot reach the identity provider. In one rehearsal every profile stopped on sign-in within half an hour
  and the cleanup failed too. Start runs so that tests and teardown end well before the window or begin
  after it; prefer daytime. Check the stage's rollout times before calling a sign-in stop a credential
  failure.
- **Check the network route from where the agents run.** A blocked outbound port made every database step
  time out, in seeding and in cleanup, and the message said only "timeout". Print the route and a hint on
  failure, and test the route in validate.
- **Weekday runs compete for shared CI slots.** A run once held half of the organisation's slots for hours.
  Default to quiet days, but keep any-weekday runs working (reference 06, section 9).
- **Many clones at once load shared infrastructure.** Scaling the provisioner for a nine-clone run starved a
  shared cluster and failed eight unrelated builds. Agree the capacity with the platform's owner first.
- **Check the queue before queuing.** A duplicate run was once queued by mistake.
- **A workstation that hosts CI agents must stay awake and on power**, and its network must match the route
  check above. Say in the hand-over what was changed on that machine and how to undo it.
- Working alone through a night or a weekend follows `references/operating-rules.md`.

## 11. CI infrastructure lessons

| Lesson                                                          | What happened                                                                                                     |
| --------------------------------------------------------------- | ----------------------------------------------------------------------------------------------------------------- |
| One job per small self-hosted machine                           | Several agent slots on one small machine got every concurrent job killed, whatever the per-process caps           |
| Cap child-process memory explicitly                             | Defaults scale with the host's memory times the parallelism; browsers and test runners sit outside those caps     |
| Slow runners expose real races                                  | A test failing only on the slow pool was a real race. Validate on an idle runner before blaming memory            |
| Agents must restart themselves after a host reboot              | A job waited 25 hours for an agent that had stayed down. Check the agents after every reboot                      |
| Disks fill from caches                                          | Dependency caches, work folders and leftover archives filled a disk. Plan a periodic cleanup                      |
| Shared clusters without autoscaling starve deployments          | Pending workloads surfaced as "service unavailable" in the deploy step. Print scheduling failures and fail fast   |
| Memory-starved services on the test stage look like flaky tests | Services restarted for lack of memory headroom after a runtime upgrade. Read restart reasons before blaming tests |
| Install dependencies from lock files                            | A private package feed lagged the public one by hours; fresh resolution failed on just-published versions         |
| Never print service credentials in logs                         | A shell trace setting echoes them. Keep tracing off around credential handling                                    |
| Clock skew breaks fresh tokens                                  | A token "not valid yet" surfaced as a bare server error. Compare clocks when fresh tokens fail                    |
| Never commit tool caches or linked folders                      | A linked dependency folder was committed and a later clean install emptied the shared original                    |
| Scripts must be portable                                        | A common time-limit command was missing on one platform and a runner ended with "command not found"               |

## 12. Realistic numbers

From one effort of about a thousand cases. Use them to judge a plan, not as targets.

| Item                                                            | Value                                                                                                     |
| --------------------------------------------------------------- | --------------------------------------------------------------------------------------------------------- |
| Template build (base build, seed bundle through the hook, seal) | about 2 hours; the bundle alone 30–45 minutes                                                             |
| Clone of the template                                           | 15–42 minutes                                                                                             |
| Per-clone shared-stage seeding and pre-sign-in                  | up to 50 minutes                                                                                          |
| One case                                                        | median 19 seconds, nine in ten under 81 seconds, the longest about an hour                                |
| One profile of roughly 250 cases, main lane                     | about 80 minutes at four slots                                                                            |
| Admin pass, serial                                              | nearly 2 hours                                                                                            |
| Rehearsal without time gates                                    | about 2 hours 15 minutes                                                                                  |
| Full run with evening and next-morning stages                   | about 23 hours wall clock                                                                                 |
| Environment cost                                                | single-digit currency units per environment-day                                                           |
| Provisioner quota                                               | raised from 2 to 9 environments for nine profiles                                                         |
| Profiles                                                        | 9 at first (3 base environments, 6 variants); variants later partly replaced by a flag window on the base |

## 13. Before the STOP

1. The design document has no open `NEEDS EVIDENCE` line that a real run depends on.
2. Cancel one rehearsal on purpose and confirm that teardown and the next run's sweep leave nothing behind.
   A cancelled run once left two clones that no person could delete.
3. One manual run is green in the pipeline's sense: no infrastructure failure, no regression.
4. Run a Simplify pass over the pipeline and its scripts, then a review, before it is published (SKILL.md).
5. **STOP.** Present the last rehearsal reports and the red counts by root cause. The owner decides on the
   schedule and, separately and later, on sending results.
