# Lessons — the trap catalogue

Read this before a design decision, and when something fails in a way that looks new. Each item starts with the
symptom as you would meet it, then the cause that was found, then the rule that follows (after "→"). Search by
symptom. The numbers come from real efforts and are there to show scale. The detail of a rule lives in the phase
reference named in `SKILL.md`; the owner-side rules live in `references/operating-rules.md`.

Contents: **1** analysis and case texts · **2** identity and data · **3** sign-in and sessions · **4** environment
and stage · **5** harness and browser automation · **6** pipeline and runs · **7** shell and tooling ·
**8** orchestration and agents · **9** process · **10** what was abandoned and what replaced it

## 1. Analysis and case texts

- **An existing automated suite looks like coverage.** No pipeline had run it for months (154 dormant tests in one
  effort). → Ask the owner what is really executed today. Dormant suites are building blocks, not coverage.
- **An export of past test rounds shows rows without a result.** The export had lost the rendered status icons. →
  State the fidelity of every extracted source. Never infer "not tested" from a lossy export.
- **The plan covers less than today's manual practice and nobody decided that.** The reviewer found a silent
  narrowing (several client versions became one; an area was dropped although its last manual round had found 8
  bugs). → Every narrowing is an explicit decision with the counter-evidence next to it.
- **An area agent leaves out items its area needs.** The brief's exclusion wording was too broad. → The
  orchestrator's scoping words go verbatim into the cases: check batch notes against the research before launch.
- **Cases for an embedded screen lack their twin in the host application.** A batch note stated from memory that the
  screens were not embedded. → Derive such facts from the code (bridge calls, entry menus), never from memory.
- **A bulk write to the test-management tool fails as a whole, or cases lose their examples.** One case shape hit a
  tool quirk. → Probe one case of each shape with write and read-back first. Update the common brief at once for
  running and queued agents.
- **A search right after a bulk write returns fewer cases than written** (832 of 1,016). The search index lags. →
  Read back through plain listing with paging.
- **The coverage checker reports hundreds of errors that are not real** (207). Its allowed values predated later
  lifecycle states. → Version the coverage contract with the lifecycle, or the gate stops gating.
- **An expected result is a guess.** → Write the case anyway, list the guess under uncertain coverage with an owner,
  let an expert or the first run settle it, then mark it confirmed.
- **An expert's answer contradicts the code** (3 of 18 answers). → Check every answer against the code before a case
  changes. A contradiction becomes a ticket or a question back.
- **A case rewritten after a run duplicates a sibling case.** → Search for cases with the same behaviour first.
- **A drafted bug describes code that does not exist.** The case was wrong, not the product. → A second agent
  confirms every "the product is wrong" claim in the code before it becomes a ticket.
- **A case can never be set up.** Its Given described a state the product makes impossible. → Write preconditions
  only as states the product's rules allow; check the server's display rules when combining conditions.
- **A step quotes a label the screen does not show.** The label came from the legacy documentation. → Take labels
  from the current translation files and the component that renders them.
- **Rows of an out-of-scope client survive in examples tables.** → When scope changes, sweep the tables too.
- **Legacy rows that belong to another area vanish between parallel batches.** → Verdict `OTHER-AREA` with the
  target, one shared file of foreign rows, and a final audit that resolves each one.
- **A suspicion from code reading is handled like a confirmed defect.** One was never reproduced: the product
  corrected the state within 20 seconds. → Register each suspicion with the scenario that confirms or clears it, and
  keep a "not defects" list.
- **Half of the security tickets come back "won't do"** (4 of 8). Code-level findings that only exist on internal
  stages are often accepted risk. → Verify on the current main branch, hold the doubtful ones, file after approval.
- **Proposed corrections to the legacy documentation are never applied.** → Name an owner and a date per page.
- **A retired case still runs and produces a ticket.** → Read the case for a "retired" note before filing; a
  retired case leaves the run lists.

## 2. Identity and data

- **Half of the pilot cases fail with "not found" for a person who exists** (5 of 10; 155 minutes of diagnosis). The
  facts file held one of two similar identifiers. → DATA-NEEDS says for every key which identifier it holds.
- **After an environment rebuild persons are gone, renamed, or spelled differently.** The provisioner's generated
  identities change. → Own named base persons, read through symbolic references. Removing hard-coded identities
  later touched about 2,000 lines in 441 files.
- **"Nothing exists" fails for a shared user.** Other batches left notifications and memberships. → Never assert
  emptiness for a shared user; give each case its own cast.
- **Days that must be free are busy** (about 75 reds). Each cast copy inherited its base person's whole
  schedule. → Generate the free days explicitly after copying.
- **One call times out after 30 seconds, only on test environments.** The seed gave every manager rights on every
  unit (more than a thousand approvers per lookup). → Seed realistic volumes and scopes, not "everyone may do everything".
- **Cases of parallel profiles fail with "not a member" or "not a user"** (124 reds at once). Every clone kept the
  template builder's mail domain, the identity provider routes by domain, and the last seeded clone took all
  sign-ins. → A sign-in identifier per clone, and a check after each sign-in that the token's tenant is the
  environment.
- **A created object does not appear in an admin list.** The list loads only the oldest 100 entries, and leftovers
  of dead tenants had filled it. → One shared object per clone, named after the run; clean up dead tenants' objects.
- **Every case fails while loading facts, in a short month.** An eager loader resolved a day that month does not
  have. → Resolve date rules lazily, per case.
- **A date read from a week label is a year off around new year.** The label carries the year of its last day. →
  Parse dates from the screen with week-crossing years in mind.
- **A week-relative day lands in the previous month early in the month.** → Use `M` rules for month-bound behaviour.
- **A run on another weekday dies in preflight.** Date rules assumed one weekday; 644 rules had to be classified and
  converted. → Design every date rule weekday-independent from day one.
- **A seeded later month shows no data.** The product shows only a range (today plus three months; later months stay
  hidden until a separate step releases them). → Record such visibility rules in DATA-NEEDS and assert them in the helper.
- **A role changed in the database stays invisible.** The identity provider caches users, and stored sessions keep
  old roles. → Clear the cache after role seeds, set the stored session aside, sign in fresh once.
- **A change on one side never reaches the other** (1,403 messages held for a week). A lock row was missing in a
  fresh install. → Probe the message queues as part of environment health.
- **Reds look like product bugs on an incomplete install** (46 of 48 database triggers missing). → Check install
  completeness before classifying `PRODUCT`.
- **Data written straight into the database is not visible in the other application.** Direct writes bypass the
  product's change events. → Seeds enqueue the product's events; verify each seed from both sides.
- **A case is green by coincidence.** Cast copies kept the base person's identity subject and internal ids. →
  Rewrite references per copy. Helpers resolve persons through the cast, never through base ids.
- **All copies of one person show up as candidates in a flow** (109 on one unit), and one pool of 169 members makes a
  call time out. → Put copies on their own units: many small groups, one small pool per group.
- **An update keeps re-sending the first chunk.** The read-back parsed a field under another spelling than the write
  used. → Test read-back parsing against a real response.
- **A feature switch is set but the application ignores it.** It was written under a configuration group the client
  never loads. → Window scripts set only keys the client really loads; add a check that refuses others.
- **Leftover objects of one case break the next case on that day.** → A LEFTOVERS file: what, left by which case,
  what it blocks, who can remove it. No further runs of that kind until it is cleared.

## 3. Sign-in and sessions

- **A user and the machine's address are locked, with no expiry.** Repeated wrong passwords. → At most one
  submission per user and run; the sign-in block marker; the owner decides.
- **A whole run stops on a sign-in error although every password is right** (69 cases). A gateway stalled. → Only
  credential-class failures stop a run; the rest end one case as not run with `[ENV]`.
- **"Account disabled" for an account that works.** A two-second network reconnect; the provider maps every
  downstream error to that message. → Read the technical detail before assuming a credential problem.
- **Every profile stops on sign-in within the same half hour at night, and teardown cannot connect.** The shared
  stage redeploys nightly (28 services restarted). → Tests and teardown end before that window or start after it.
- **A blank or maintenance page appears after the password was typed.** A deployment. → `[ENV]`, not the marker.
- **Tutorials and consent dialogs appear at unpredictable moments.** → One settle helper, used by every entry point.
- **An admin session expires in the middle of a run** (after 55 to 85 minutes). → Treat it as a resource with an
  expiry: sign in again per job, before the serial admin pass.
- **A second actor in a test is silently signed in as the first.** The new browser context inherited the stored
  sign-in state. → Create a really empty context for a second actor.
- **An actor fails in the middle of a test.** The setup signs in only actors the case declares. → Declare them all.
- **Later steps of a script answer "unauthorised".** A token minted once in an early step had a lifetime of about a
  minute. → Mint per step, or mint again after 40 seconds.
- **Pre-signing-in every cast copy takes hours** (2.4 minutes per group, 301 groups). → Sign in during provisioning,
  several at a time, with a fast path for users known to be invalid.
- **A password is typed twice into a companion client.** A submit had not happened and a retry followed. → Clear the
  field, read back the masked length, submit exactly once.
- **A case needs a session older than an hour** (66 minutes). → Age the session during provisioning and start long
  waits first.

## 4. Environment and stage

- **The provisioner says "done" but services are dead.** → A scripted repair with a check-only mode, run on every
  new environment. "Done" is not "healthy".
- **A service shows "running" while it crash-loops.** → Trust the health checks, not the scheduler's state.
- **A block of cases fails together.** → Check stage health first: deployments, memory restarts, queues.
- **Out-of-memory restarts on the stage look like flaky tests.** A runtime upgrade had shifted memory use outside
  the limit's headroom. → Look at restart counts before blaming tests.
- **Database steps time out from one network only.** An office network blocked the proxy port. → Print the route
  log and a hint on failure; record in the profile which network the runner needs.
- **Parallel jobs fail to open a tunnel.** Fixed local ports collided. → Allocate ports per job.
- **CI deployments of other teams hang and answer 503.** A scale-up for a clone run starved a shared cluster (8
  failed builds elsewhere). → Tell others before scaling; make deploy steps print scheduling failures and fail fast.
- **Fresh tokens are rejected and calls answer a bare 500.** Clocks of two services were 88 seconds apart. →
  Compare the clocks when a fresh token is "not valid yet".
- **A seed change is invisible.** The product caches reference data (up to 7 days in one case); a flag takes minutes
  to arrive. → A named gate after such a change: refresh, then poll a fresh read.
- **A template is reused with old data after a seed change.** The reuse check could not see the seed bundle. → Force
  a rebuild after seed changes.
- **A template "older than six days" is rebuilt only every other week.** Ages were counted in whole days. → Simulate
  cadence rules offline before scheduling them.
- **A failed template build leaves a failed revision and a builder environment.** → Clean both on failure and on
  cancel. Never retry a builder in place.
- **A template build fails on an external package feed.** → At most one automatic rebuild; record the outage.
- **Every clone inherits stale queued messages.** The template was sealed with messages still queued (127 in one
  case). → Empty the queues before sealing.
- **A cancelled run leaves clones nobody can delete.** Only the creating identity may delete. → Teardown waits for
  the destroy; the pipeline sweeps its own orphans at the start of each run.
- **Parallel clones wait for quota.** The limit was 2 per owner and had to become 9. → Plan quota and cost per
  profile before the first full run.
- **Every build on a small self-hosted CI machine is killed.** Several job slots shared 16 GB. → One job per small
  machine; cap the memory of child processes explicitly.
- **A job waits a day for an agent** (25 hours). Agent containers stayed down after a host reboot. → Give them a
  restart policy and check them after every reboot. Plan a cleanup of caches too: agent disks fill.
- **A test fails only on slower runners.** It was a real race. → Validate on an idle runner before blaming load.

## 5. Harness and browser automation

- **A locator matches an element of a page that is no longer shown.** Hidden pages stay in the document. → Filter
  to visible elements.
- **An option in an overlay is not found.** Overlays render outside their container, and the option's accessible
  name included an icon's alternative text. → Scope to the overlay; match by role and by the label.
- **A value read during a transition is wrong.** → Poll for the state instead of reading once.
- **A trace contains typed passwords and cookies.** → Discard traces of tests that type secrets; mask tokens in
  logs; do not publish sign-in pages.
- **A retried Given hides the real error behind a queued call.** → No retries inside preconditions.
- **The runner stops a pass for a sign-in error that never happened.** Its pattern matched a source code frame in
  the error text. → Classification patterns ignore code frames.
- **One red turns every later case of a chain red.** → Each dependent case seeds its own precondition (recorded as a
  deviation), or the list enforces the order and an offline check verifies it.
- **A create times out although the server made the record; cleanup then finds "nothing".** → Cleanup looks the
  record up. "Nothing to clean" and "feature is off" are different answers.
- **Tests break after product changes that did not change behaviour** (a renamed banner, "-03:15" against "-3:15").
  → Prefer semantic checks (minutes, not text); re-run automated cases after product merges.
- **Parallel slots corrupt a shared temporary file.** → One temporary file per slot.
- **Triage of a red needs the trace every time.** → An issue screenshot per failure: step, expected, actual, and the
  element outlined.
- **A guard silently does nothing.** It read a claim under the wrong name. → An inactive guard writes a visible log
  line, and preflight checks that guards are active.
- **A row that does not apply on this stage or version can only pass or fail.** → Gate it and skip with the exact
  need.
- **Evidence paths break when artifacts are downloaded elsewhere.** → Reporters write paths relative to the run
  folder.
- **After a restart, a companion client opens on another period or unit.** → Read back what is open after every
  reopen. Never confirm a "save" dialog you did not ask for.

## 6. Pipeline and runs

- **Night phases never start.** Session timers died with the agent session. → Stages scheduled by the CI system,
  with time checks.
- **More parallel lanes make a slow call worse** (36 timeouts became 47). → Measure the endpoint before
  parallelising; the cause was data volume.
- **A report step drops a whole run.** A quiet text search ended a pipe under strict failure mode. → Test report
  scripts with real artifacts.
- **A failed stage cannot be retried while later stages of the run wait.** → Queue a new run with that profile only.
- **A fix pushed during a run changes nothing.** A run uses the code as it was when queued. → Say in the run report
  where each fix takes effect: next run, next clone, next template build.
- **A weekday run holds half of the shared CI slots for hours** (3 of 6). → Default to quiet days, but a run on any
  weekday must still work.
- **The same run is queued twice.** → Check the queue before queueing.
- **The first pipeline run is mostly red** (71 of 257 passed; most reds were seed). → Expect it; send nothing to the
  test-management tool until a run has no seed or environment reds.
- **One failed seed step skips far more cases than it should** (121). The block was applied per step, not per case
  that needs the missing data. → Test the runner's skip logic with a failed step.
- **Residue stays on the shared stage after a cancelled run.** Cleanup credentials existed only inside the pipeline.
  → Give the pipeline a cleanup-only mode.
- **A few cases take most of the wall-clock time** (26 cases over 3 minutes; one waits 31 minutes for a lock). →
  Start long waits in an early lane. "Nothing can be done" is an acceptable finding for a slow case.
- **Uploaded screenshots and traces contain session data.** → Send paths only; upload is opt-in.
- **A full phase with later time slots takes about a day** (23 hours). → Destroy environments as soon as no later
  stage needs them.
- **Known reds raise new defects on every run.** → Signatures and the labels `NEW`, `SAME`, `CHANGED`, `KNOWN`.

## 7. Shell and tooling

- **A helper exits with "command not found" for `timeout`.** Not every system has it. → Helpers bound themselves.
- **One lock file is named after two keys.** The shell did not split an unquoted variable into words. → A tested
  lock helper, one copy per agent.
- **An agent's background or compound command is refused.** → Run the one-case runner in the foreground, as one
  plain command.
- **A remote shell hangs when a script is sent on standard input, and exact matches fail on its output.** It waited
  for a trailing blank line and answered with carriage returns. → Send files (one second more per call, no hangs);
  strip carriage returns.
- **A failing remote database script looks finished.** The wrapper returned no exit code and continued on errors. →
  Return the real exit code; treat error prefixes in the output as failure.
- **A scheduled job never runs** (exit 126). The launcher refuses scripts in some user folders. → Keep pipeline
  scripts in a normal path.
- **A shared dependency folder is suddenly empty.** A symlink to it had been committed, and a later install step
  followed it. → Never commit symlinked folders or tool caches.
- **Hand edits in run lists disappear.** A generator rewrote them. → Edit by hand, or make the generator merge.
- **Pasted commands arrive cut.** Terminal copy drops text in wrapped lines. → Lines of at most about 75 characters.
- **Ledger times are up to two hours off.** They were written from memory. → Take the time from the clock.
- **Scripts and state are gone.** They lived in a session scratch folder, or in the skill's own folder, which was
  deleted during a run. → All state in the E2E root.

## 8. Orchestration and agents

- **An agent repeats a blocked action under a new file name.** → Ground rule 6, in every brief.
- **An agent cannot save its output file.** The host refuses some writes by agents. → It returns the content as an
  appendix; the orchestrator saves it.
- **An agent cannot reach the test-management tool.** Connectors often do not work inside agents. → Queue the
  writes in a file; apply from the main session.
- **A resumed session uses the wrong models.** It followed a lane plan from an old hand-over. → Lanes come from
  `SKILL.md`.
- **A usage limit stops a phase or a reviewer halfway.** → Keep ledger and resume steps current at every hand-back;
  continue the interrupted agent by message.
- **An agent uses an actor reserved for another, or overwrites the shared lock helper.** → Actors are named in the
  brief; each agent has its own copy of the helper.
- **Two branches fix the same cases in different ways.** → One branch per fix area per wave; compare overlapping
  files before merging; port each harness fix once.
- **Writers' greens fall in a clean run (5 to 15 %), and some `PRODUCT` reds are test errors.** → Separate running
  from writing; audit `PRODUCT` reds against the code.
- **A night passes with nothing done.** A permission prompt was pending, or the next waiter was never armed, or a
  timer never fired. → `references/operating-rules.md`, section E.
- **A changed rule does not reach agents that are already running.** → Update the common brief and message them.
- **A reviewer confirms what the orchestrator already believed.** It was given the conclusion. → Give a reviewer
  the material, not your reading of it.
- **A framework is complete on paper and unproven live.** An earlier design had claims, locks, heartbeats and a
  dashboard store; most helpers were still marked unverified when it was frozen. → Prove one thin slice first.
- **Results differ between runs of the same scenario.** An agent executed and judged each scenario, and every run
  paid for it again. → Agents write and repair tests; the pipeline runs them.

## 9. Process

- **An hour passes waiting for the owner** for a step that could be automated. → Check that first.
- **The owner cannot find a case you named.** Internal runner notation. → The tool's id, the case key and a title.
- **The team cannot open the links in a shared page.** Only the owner had access to the tool. → Plain text ids.
- **Tickets come back as unreadable** (15 rewritten). → Plain language; what is wrong, what to do, done when.
- **The owner is asked again about a scope already ruled out.** → Keep the ruled-out list in the profile.
- **The owner rejects live probes during a resume.** → Resume from written state.
- **A proof run on the shared stage has to be cancelled.** It disturbed other teams. → Ask before each such run.
- **A new person's hand-off costs more than it brings** (left after three days). → Budget the coordination.
- **A filed bug is reversed as intended behaviour.** → Accept it; the Analyst lane puts the case text in line.
- **A product change is requested for a problem only test data has.** Real customers never had that shape. →
  Check the real-world shape first; fix the seed.
- **A "minimal data" fix is proposed and rejected.** → Test data is cheap; recommend the proper, isolated seed.
- **The owner has to ask for the simplify pass.** → It has fixed points in `SKILL.md`.

## 10. What was abandoned and what replaced it

| Abandoned                                                                        | Replaced by                                                          | Why                                                       |
| -------------------------------------------------------------------------------- | -------------------------------------------------------------------- | --------------------------------------------------------- |
| Agents executing and judging scenarios on every run                              | Scripted tests run by a pipeline; agents write, repair and triage    | Cost per run, varying results, no scaling                 |
| A multi-person protocol to share scarce environments (claims, locks, heartbeats) | Clones per run; a cast per case                                      | Heavy to operate; the pipeline made it unnecessary        |
| One long-lived environment with a few shared users                               | Clones per profile and run; a cast per case                          | Drift, expiring dates, collisions between parallel agents |
| Calendar dates in facts and tests                                                | `D`, `W`, `M` rules from the run day                                 | Dates passed; runs moved to other weekdays                |
| One fixed weekday for the run                                                    | Any weekday, a quiet day by default                                  | Ad-hoc runs had to work as well                           |
| A full fresh install per profile in every run                                    | A template built on a schedule, cloned per run                       | Install time and provisioner quota                        |
| A separate profile for an older version                                          | Rows gated on the environment's version                              | The provisioner could not build old versions on demand    |
| Several variant profiles for flag states                                         | Flag changes inside a named window of the base clone, where possible | Fewer clones for the same coverage                        |
| Interactive admin logins by the owner                                            | Unattended login with an admin account per run                       | CI cannot log in interactively; sessions expire           |
| Session timers for night phases                                                  | CI stages with time checks                                           | Timers died with the session                              |
| Stop the run on any sign-in failure                                              | Stop only on credential-class failures                               | One gateway stall cost 69 cases                           |
| Extra parallel lanes for a slow call                                             | Realistic seed volumes                                               | The cause was data volume, not load                       |
| A product change request to speed up that call                                   | Withdrawn; the seed was fixed                                        | Real customers never have that shape                      |
| Moving the builder's mail domain to each clone                                   | A sign-in identifier per clone and a tenant check                    | The last seeded clone captured every sign-in              |
| One shared-stage object per case                                                 | One shared object per clone                                          | A list page limit; cleanup cost                           |
| Seeding dated records through the product's interface on the run day             | Replaying recorded days                                              | The write range on the run day was too short              |
| Uploading screenshots and traces to the test-management tool                     | Paths only; upload is opt-in                                         | Session data in the evidence                              |
| A hand-off package for a second developer                                        | Self-contained batch notes in the repository                         | The developer left after a few days                       |
| A read-only runner for many cases at once                                        | A pipeline runner with needs, locks, stages and exclusive blocks     | Cases that write could not run in parallel safely         |
